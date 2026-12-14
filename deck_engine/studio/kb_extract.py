"""Explode a knowledge base into reusable parts: page pictures, empty templates, pictures, masked text.

Runs where the files are (the MSI laptop or the NAS), never on a cloud machine, and calls no model.
Company files stay where they are: the output folder (the "bundle") holds only what Deck Studio
needs, and it stays in the store or on the NAS too (docs/KB-BUNDLE.md).

For every page of every pptx, pdf, docx and xlsx it writes, next to the existing 49 templates:

    <out>/<set>/<item>/pNNN.json        template spec: archetype, counts, slots (role, box, char budget,
                                        size, colour, instruction), free ground, palette, fonts, source
    <out>/<set>/<item>/pNNN.page.jpg    the page as it was (for search and side by side review)
    <out>/<set>/<item>/pNNN.blank.jpg   the same page with every word lifted off, art kept
    <out>/<set>/<item>/pNNN.text.json   masked words per slot (intake/mask.py), for tone and search
    <out>/_decks/<item>-cNN.blank.pptx  the editable blank pages (shapes kept, text emptied, every slot
                                        shape named "S3 header" etc.), one file per chunk of pages
    <out>/_assets/<sha16>.<ext>         every picture once, full resolution; _assets/assets.jsonl says
                                        kind (photo, icon, logo, screenshot, art), size, palette, where used
    <out>/inventory.csv                 every file seen: hash, type, pages, size, status
    <out>/manifest.jsonl                one row per page (the database rows)
    <out>/kb.sqlite                     the same rows as tables items, pages, slots, assets, page_assets

`kb.local_catalog` reads <out> as it is, so a page is a template the moment it is written. The pptx
path keeps the page editable (`fill_native`): the blank slide is the real slide, not a picture.

    python -m deck_engine.studio.kb_extract run SRC [SRC ...] --out DIR [--set NAME] [--chunk 30]
    python -m deck_engine.studio.kb_extract index --out DIR        (manifest.jsonl + kb.sqlite again)
    python -m deck_engine.studio.kb_extract report --out DIR

Resumable: a page whose pNNN.json exists is not done again. Needs LibreOffice (soffice) and pdftoppm
for pictures; without them the specs, text and assets are still written and the pictures are logged
as missing.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from copy import deepcopy
from pathlib import Path

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"a": A, "p": P, "r": R}
EMU_PER_PT = 12700

OFFICE = {".pptx": "pptx", ".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".pptm": "pptx"}
PICS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".emf", ".wmf", ".tif", ".tiff", ".svg"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "_decks", "_assets"}
# Brand and classification marks: the shape is removed from the blank and never refilled.
BRAND = re.compile(r"华为|HUAWEI|Huawei|机密|秘密|内部公开|仅供内部|Confidential|Security Level|密级|版权所有|"
                   r"Copyright|All rights reserved|www\.|\.com\b|免费下载|模板|PPT\s*模板|第一PPT|51PPT|优品PPT", re.I)

INSTR = {
    "title": "页面标题, 约{n}字。结论先行: 主题加一句结论, 带一个关键数字。",
    "header": "模块标题, 约{n}字。并列短语, 和同级标题字数一致。",
    "kpi": "关键数字, 约{n}字。只放数据里有的数, 带单位; 没有数据就留空。",
    "label": "标签, 约{n}字。名词短语, 不写句子。",
    "body": "说明文字, 约{n}字。先写加粗关键词再写冒号和一句话, 不写空话。",
    "table": "表格, {rows}行{cols}列。表头用名词, 每格一个值, 数字带单位并右对齐。",
    "chart": "{kind}图表, {series}个系列 {points}个点。数据来自上传的表, 不手写数字。",
}


def cjk_len(s: str) -> float:
    return sum(1 if ord(c) > 0x2E80 else 0.5 for c in (s or "").strip())


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _mask(text: str) -> str:
    try:
        from intake.mask import mask
        return mask(text)[0]
    except Exception:
        try:
            from . import privacy
            return privacy.mask_text(text, privacy.scan_text(text))
        except Exception:
            return text


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------ pptx geometry
def _xfrm(el):
    x = el.find("./p:spPr/a:xfrm", NS)
    if x is None:
        x = el.find("./p:grpSpPr/a:xfrm", NS)
    if x is None:
        x = el.find("./p:xfrm", NS)
    return x


def _box(el, tf):
    """Absolute box (EMU x, y, w, h) of a shape element under the group transform tf."""
    x = _xfrm(el)
    if x is None:
        return None
    off, ext = x.find("a:off", NS), x.find("a:ext", NS)
    if off is None or ext is None:
        return None
    ox, oy, cx, cy = int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0))
    sx, sy, dx, dy = tf
    return (dx + ox * sx, dy + oy * sy, cx * sx, cy * sy)


def _group_tf(el, tf):
    x = el.find("./p:grpSpPr/a:xfrm", NS)
    if x is None:
        return tf
    off, ext, coff, cext = (x.find(f"a:{k}", NS) for k in ("off", "ext", "chOff", "chExt"))
    if None in (off, ext, coff, cext):
        return tf
    cw, ch = max(1, int(cext.get("cx", 1))), max(1, int(cext.get("cy", 1)))
    gsx, gsy = int(ext.get("cx", 0)) / cw, int(ext.get("cy", 0)) / ch
    gdx = int(off.get("x", 0)) - int(coff.get("x", 0)) * gsx
    gdy = int(off.get("y", 0)) - int(coff.get("y", 0)) * gsy
    sx, sy, dx, dy = tf
    return (sx * gsx, sy * gsy, dx + gdx * sx, dy + gdy * sy)


def walk(tree, tf=(1.0, 1.0, 0.0, 0.0)):
    """(element, box) for every shape on a slide, groups opened, in z order."""
    for el in tree:
        tag = el.tag.split("}")[-1]
        if tag == "grpSp":
            yield from walk(el, _group_tf(el, tf))
        elif tag in ("sp", "pic", "graphicFrame", "cxnSp"):
            yield el, _box(el, tf)


def _text_of(el) -> str:
    paras = []
    for p in el.iterfind(".//a:p", NS):
        paras.append("".join(t.text or "" for t in p.iterfind(".//a:t", NS)))
    return "\n".join(paras).strip()


def _run_props(el):
    """(size_pt, colour, bold) from the first run that says so."""
    size = colour = None
    bold = False
    for rp in el.iterfind(".//a:rPr", NS):
        if size is None and rp.get("sz"):
            size = int(rp.get("sz")) / 100
        if rp.get("b") == "1":
            bold = True
        if colour is None:
            c = rp.find("./a:solidFill/a:srgbClr", NS)
            if c is not None:
                colour = "#" + c.get("val").upper()
        if size and colour:
            break
    if size is None:
        d = el.find(".//a:defRPr", NS)
        if d is not None and d.get("sz"):
            size = int(d.get("sz")) / 100
    return size, colour, bold


def _ph_type(el) -> str:
    ph = el.find(".//p:nvPr/p:ph", NS)
    return "" if ph is None else (ph.get("type") or "body")


def role_of(text: str, size: float, box_n, ph: str, title_size: float, bold: bool = False) -> str:
    t = text.strip()
    digits = sum(c.isdigit() for c in t)
    n = cjk_len(t)
    if ph in ("title", "ctrTitle") or (size >= title_size * 0.98 and box_n[1] < 0.2 and n <= 40):
        return "title"
    if digits and digits / max(1, len(t.replace(" ", ""))) >= 0.45 and n <= 10 and size >= 16:
        return "kpi"
    if bold and n <= 16 and "\n" not in t:
        return "header"
    if n <= 6 and "\n" not in t:
        return "label"
    if n <= 18 and size >= 14 and "\n" not in t:
        return "header"
    return "body"


def _is_logo(box_n, area: float, seen_in: int, pages: int) -> bool:
    x0, y0, x1, y1 = box_n
    corner = (y0 < 0.14 or y1 > 0.88) and (x0 < 0.25 or x1 > 0.75)
    return area < 0.03 and (corner or (pages >= 4 and seen_in >= max(3, pages // 2)))


def _palette(img) -> list[str]:
    try:
        im = img.convert("RGB").resize((48, 48))
        q = im.quantize(colors=5)
        pal = q.getpalette()[:15]
        counts = sorted(q.getcolors(), reverse=True)
        return ["#%02X%02X%02X" % tuple(pal[i * 3:i * 3 + 3]) for _, i in counts[:5]]
    except Exception:
        return []


def _pic_kind(w: int, h: int, area: float, colours: int, logo: bool) -> str:
    if logo:
        return "logo"
    if max(w, h) <= 160 or area < 0.006:
        return "icon"
    if colours <= 24 and area > 0.15:
        return "screenshot"
    if colours <= 64:
        return "art"
    return "photo"


# ------------------------------------------------------------------ assets store
class Assets:
    def __init__(self, out: Path):
        self.dir = out / "_assets"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index_f = self.dir / "assets.jsonl"
        self.rows: dict[str, dict] = {}
        if self.index_f.exists():
            for line in self.index_f.read_text("utf-8").splitlines():
                try:
                    r = json.loads(line)
                    self.rows[r["id"]] = r
                except ValueError:
                    pass

    def add(self, blob: bytes, ext: str, used: dict, box_n, slide_area_frac: float, logo_hint: bool) -> str:
        aid = sha(blob)[:16]
        r = self.rows.get(aid)
        if r is None:
            f = self.dir / f"{aid}{ext.lower()}"
            if not f.exists():
                f.write_bytes(blob)
            w = h = 0
            colours, pal = 0, []
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(blob))
                w, h = im.size
                small = im.convert("RGB").resize((min(64, w or 1), min(64, h or 1)))
                colours = len(small.getcolors(64 * 64) or [])
                pal = _palette(im)
            except Exception:
                pass
            r = {"id": aid, "file": f.name, "ext": ext.lower(), "bytes": len(blob), "w": w, "h": h,
                 "colours": colours, "palette": pal, "kind": "", "logo_votes": 0, "used": []}
            self.rows[aid] = r
        if logo_hint:
            r["logo_votes"] += 1
        if len(r["used"]) < 50:
            r["used"].append(used)
        r["kind"] = _pic_kind(r["w"], r["h"], slide_area_frac, r["colours"], r["logo_votes"] >= 2 or (logo_hint and len(r["used"]) <= 1))
        r["reusable"] = r["kind"] != "logo"
        return aid

    def save(self):
        with self.index_f.open("w", encoding="utf-8") as f:
            for r in self.rows.values():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ rendering
def soffice() -> str | None:
    for n in ("soffice", "libreoffice"):
        p = shutil.which(n)
        if p:
            return p
    for p in (r"C:\Program Files\LibreOffice\program\soffice.exe", "/usr/local/bin/soffice", "/usr/bin/soffice"):
        if Path(p).exists():
            return p
    return None


def to_pdf(src: Path, work: Path, timeout: int = 100) -> Path | None:
    exe = soffice()
    if not exe:
        return None
    prof = work / "lo-profile"
    cmd = [exe, f"-env:UserInstallation=file://{prof.as_posix()}", "--headless", "--norestore",
           "--convert-to", "pdf", "--outdir", str(work), str(src)]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None
    pdf = work / (src.stem + ".pdf")
    return pdf if pdf.exists() else None


def pdf_pages(pdf: Path, dest_stems: list[Path], width: int = 1280) -> int:
    """Write page i of pdf to dest_stems[i] (+ suffix already in the path). Returns pages written."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return 0
    doc = pdfium.PdfDocument(str(pdf))
    n = 0
    for i, dest in enumerate(dest_stems):
        if i >= len(doc):
            break
        page = doc[i]
        scale = width / page.get_width()
        page.render(scale=scale).to_pil().convert("RGB").save(dest, quality=85)
        n += 1
    doc.close()
    return n


# ------------------------------------------------------------------ pptx: one file
def _slide_fp(slide) -> tuple[str, str]:
    """(exact fingerprint, layout fingerprint): exact includes words and pictures, layout only geometry."""
    exact, layout = hashlib.sha256(), hashlib.sha256()
    for el, b in walk(slide.shapes._spTree):
        tag = el.tag.split("}")[-1]
        g = "" if b is None else ",".join(str(int(v) // 50000) for v in b)
        layout.update(f"{tag}:{g};".encode())
        exact.update(f"{tag}:{g}:{_text_of(el)};".encode())
        for blip in el.iterfind(".//a:blip", NS):
            rid = blip.get(f"{{{R}}}embed")
            try:
                exact.update(sha(slide.part.related_part(rid).blob)[:12].encode())
            except Exception:
                pass
    return exact.hexdigest()[:20], layout.hexdigest()[:16]


def _chart_info(el, slide) -> dict:
    c = el.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")
    info = {"kind": "chart", "series": 0, "points": 0}
    if c is None:
        return info
    try:
        part = slide.part.related_part(c.get(f"{{{R}}}id"))
        ch = part.chart
        info["kind"] = str(ch.chart_type).split(".")[-1].split(" ")[0].lower()
        plots = list(ch.plots)
        info["series"] = sum(len(list(p.series)) for p in plots)
        info["points"] = max((len(list(p.categories)) for p in plots), default=0)
    except Exception:
        pass
    return info


def _blank_chart(el, slide):
    """Swap the chart's numbers for a neutral shape so the blank shows no company figures."""
    try:
        from pptx.chart.data import CategoryChartData
        c = el.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")
        ch = slide.part.related_part(c.get(f"{{{R}}}id")).chart
        plots = list(ch.plots)
        n = max(2, min(12, max((len(list(p.categories)) for p in plots), default=4)))
        series = max(1, sum(len(list(p.series)) for p in plots))
        cd = CategoryChartData()
        cd.categories = [f"类别{i + 1}" for i in range(n)]
        for s in range(series):
            cd.add_series(f"系列{s + 1}", [3 + ((i * 7 + s * 3) % 5) for i in range(n)])
        ch.replace_data(cd)
    except Exception:
        pass


def _strip_masters(prs):
    """Brand marks on masters and layouts: small corner pictures and brand words go from the blank."""
    W, H = prs.slide_width, prs.slide_height
    holders = list(prs.slide_masters) + [l for m in prs.slide_masters for l in m.slide_layouts]
    removed = 0
    for h in holders:
        tree = h.shapes._spTree
        for el, b in list(walk(tree)):
            tag = el.tag.split("}")[-1]
            txt = _text_of(el)
            if b is None:
                continue
            bn = (b[0] / W, b[1] / H, (b[0] + b[2]) / W, (b[1] + b[3]) / H)
            area = (b[2] * b[3]) / max(1, W * H)
            if (tag == "pic" and area < 0.05 and (bn[1] < 0.15 or bn[3] > 0.85)) or (txt and BRAND.search(txt) and area < 0.08):
                if _ph_type(el) in ("title", "ctrTitle", "body", "subTitle"):
                    continue
                el.getparent().remove(el)
                removed += 1
    return removed


class OutOfTime(Exception):
    pass


DEADLINE: list[float] = [0.0]      # time.time() after which no new chunk starts (0: no limit)


def _check_time():
    if DEADLINE[0] and time.time() > DEADLINE[0]:
        raise OutOfTime()


def explode_pptx(src: Path, out: Path, setname: str, item: str, assets: Assets, seen_exact: dict,
                 meta_rows: dict, chunk: int = 30, render: bool = True, work: Path | None = None) -> dict:
    """Two phases, both resumable: analyse every slide once (specs, masked text, assets, shapes named by
    slot, saved as <work>/<item>.named.pptx), then render and blank chunk by chunk."""
    from pptx import Presentation
    item_dir = out / setname / item
    item_dir.mkdir(parents=True, exist_ok=True)
    decks = out / "_decks"
    decks.mkdir(exist_ok=True)
    work = work or Path(tempfile.mkdtemp(prefix="kbx-"))
    work.mkdir(parents=True, exist_ok=True)
    named = work / f"{item}.named.pptx"
    cache = work / f"{item}.analysis.json"
    if cache.exists() and named.exists():
        c = json.loads(cache.read_text("utf-8"))
        specs = {int(k): v for k, v in c["specs"].items()}
        stats = dict(c["stats"], new=0, skipped_done=0, pictures_missing=0)
        W, H = c["W"], c["H"]
        todo = [j for j in sorted(specs) if not (item_dir / f"p{j:03d}.json").exists()]
        stats["skipped_done"] = len(specs) - len(todo)
        return _render_chunks(src, named, out, item, item_dir, decks, specs, todo, W, H, chunk, render, work, stats)
    _check_time()
    prs = Presentation(str(src))
    W, H = prs.slide_width or 12192000, prs.slide_height or 6858000
    slides = list(prs.slides)
    stats = {"pages": len(slides), "new": 0, "dup": 0, "skipped_done": 0, "pictures_missing": 0}
    pic_seen: dict[str, int] = {}
    for sl in slides:
        for blip in sl.shapes._spTree.iterfind(".//a:blip", NS):
            try:
                h16 = sha(sl.part.related_part(blip.get(f"{{{R}}}embed")).blob)[:16]
            except Exception:
                continue
            pic_seen[h16] = pic_seen.get(h16, 0) + 1
    todo: list[int] = []
    specs: dict[int, dict] = {}
    for i, sl in enumerate(slides, 1):
        stem = item_dir / f"p{i:03d}"
        exact, layout = _slide_fp(sl)
        if exact in seen_exact and seen_exact[exact] != f"{setname}/{item}/p{i:03d}":
            stats["dup"] += 1
            continue
        seen_exact[exact] = f"{setname}/{item}/p{i:03d}"
        if stem.with_suffix(".json").exists() and stem.with_name(stem.name + ".blank.jpg").exists():
            stats["skipped_done"] += 1
            continue
        todo.append(i)
        els = list(walk(sl.shapes._spTree))
        sizes = [(_run_props(e)[0] or 0) for e, b in els if _text_of(e)]
        title_size = max(sizes or [0]) or 24
        slots, texts, used_assets, free = [], {}, [], []
        k = 0
        for el, b in els:
            if b is None or b[2] <= 0 or b[3] <= 0:
                continue
            tag = el.tag.split("}")[-1]
            bn = [round(max(0, b[0] / W), 4), round(max(0, b[1] / H), 4),
                  round(min(1, (b[0] + b[2]) / W), 4), round(min(1, (b[1] + b[3]) / H), 4)]
            area = (b[2] * b[3]) / (W * H)
            name = el.find(".//p:cNvPr", NS)
            if tag == "graphicFrame":
                if el.find(".//a:tbl", NS) is not None:
                    rows = el.findall(".//a:tr", NS)
                    cols = el.findall(".//a:gridCol", NS)
                    k += 1
                    sid = f"S{k}"
                    cells = [[_mask(_text_of(tc)) for tc in tr.findall("a:tc", NS)] for tr in rows]
                    sz, colour, _ = _run_props(el)
                    slots.append({"id": sid, "role": "table", "box": bn, "rows": len(rows), "cols": len(cols),
                                  "chars": round(max((cjk_len(c) for r in cells for c in r), default=4), 1),
                                  "size_pt": sz or 12, "color": colour or "#333333",
                                  "instruction": INSTR["table"].format(rows=len(rows), cols=len(cols))})
                    texts[sid] = cells
                    if name is not None:
                        name.set("name", f"{sid} table")
                elif "chart" in (el.find(".//a:graphicData", NS).get("uri", "") if el.find(".//a:graphicData", NS) is not None else ""):
                    k += 1
                    sid = f"S{k}"
                    ci = _chart_info(el, sl)
                    slots.append({"id": sid, "role": "chart", "box": bn, "chart": ci, "chars": 0, "size_pt": 12,
                                  "color": "#333333", "instruction": INSTR["chart"].format(**{**ci, "kind": ci["kind"]})})
                    if name is not None:
                        name.set("name", f"{sid} chart")
                continue
            blips = el.findall(".//a:blip", NS)
            if tag == "pic" or (blips and not _text_of(el)):
                for blip in blips:
                    rid = blip.get(f"{{{R}}}embed")
                    try:
                        part = sl.part.related_part(rid)
                    except Exception:
                        continue
                    blob = part.blob
                    aid16 = sha(blob)[:16]
                    logo = _is_logo(bn, area, pic_seen.get(aid16, 0), len(slides))
                    ext = Path(str(part.partname)).suffix or ".png"
                    aid = assets.add(blob, ext, {"set": setname, "item": item, "page": i, "box": bn}, bn, area, logo)
                    used_assets.append({"asset": aid, "box": bn, "logo": logo})
                    if logo and name is not None:
                        name.set("name", "brand (removed)")
                continue
            txt = _text_of(el)
            if not txt:
                continue
            if BRAND.search(txt) and area < 0.08 and _ph_type(el) not in ("title", "ctrTitle"):
                if name is not None:
                    name.set("name", "brand (removed)")
                continue
            size, colour, bold = _run_props(el)
            size = size or max(8.0, min(40.0, b[3] / EMU_PER_PT / max(1, txt.count("\n") + 1) * 0.7))
            role = role_of(txt, size, bn, _ph_type(el), title_size, bold)
            k += 1
            sid = f"S{k}"
            n = cjk_len(txt)
            slots.append({"id": sid, "role": role, "box": bn, "chars": round(n, 1), "lines": txt.count("\n") + 1,
                          "size_pt": round(size, 1), "color": colour or "#333333", "bold": bold,
                          "instruction": INSTR[role].format(n=max(1, round(n)))})
            texts[sid] = _mask(txt)
            if name is not None:
                name.set("name", f"{sid} {role}")
        counts: dict[str, int] = {}
        for s in slots:
            counts[s["role"]] = counts.get(s["role"], 0) + 1
        m = meta_rows.get(i, {})
        pics_area = sum((a["box"][2] - a["box"][0]) * (a["box"][3] - a["box"][1]) for a in used_assets if not a["logo"])
        specs[i] = {
            "id": f"{item}-p{i:03d}", "set": setname, "item": item, "n": i,
            "size": [1280, round(1280 * H / W)], "kind": "pptx",
            "archetype": m.get("archetype") or _archetype(counts, pics_area),
            "purpose": m.get("purpose", ""), "use_for": m.get("use_for", ""),
            "style": "dense" if sum(counts.values()) >= 12 else "light",
            "counts": counts, "slots": slots, "assets": used_assets,
            "layout_fp": layout, "exact_fp": exact,
            "residue": {"picture_area": round(pics_area, 3),
                        "note": "words inside pictures cannot be lifted" if pics_area > 0.35 else ""},
            "labels": {k2: v for k2, v in m.items() if k2 in ("function", "chart_types", "diagram", "group", "origin")},
            "score": {"total": _score(counts, pics_area)},
            "editable": {"deck": None, "slide": None},
            "source": {"file_sha": None, "slide": i},
            "tone": "", "free": [],
        }
        (item_dir / f"p{i:03d}.text.json").write_text(json.dumps(texts, ensure_ascii=False), "utf-8")
    prs.save(str(named))       # slot names set above travel with the shapes into every chunk
    del prs
    cache.write_text(json.dumps({"specs": specs, "stats": stats, "W": W, "H": H}, ensure_ascii=False), "utf-8")
    return _render_chunks(src, named, out, item, item_dir, decks, specs, todo, W, H, chunk, render, work, stats)


def _render_chunks(src, named, out, item, item_dir, decks, specs, todo, W, H, chunk, render, work, stats):
    from pptx import Presentation
    order = sorted(specs)
    if named.stat().st_size > 80e6:      # heavy decks: small chunks so one chunk fits a time box
        chunk = min(chunk, 8)
    for c0 in range(0, len(order), chunk):
        part = order[c0:c0 + chunk]
        if not set(part) & set(todo):
            continue
        _check_time()
        cname = f"{item}-p{part[0]:03d}"      # named by first page: stable whatever the chunk size
        d = Presentation(str(named))
        keep = set(part)
        sld = d.slides._sldIdLst
        for idx, sid_el in reversed(list(enumerate(list(sld), 1))):
            if idx not in keep:
                d.part.drop_rel(sid_el.get(f"{{{R}}}id"))
                sld.remove(sid_el)
        for kind in ("page", "blank"):
            if kind == "blank":
                _strip_masters(d)
                for j, s2 in zip(part, d.slides):
                    _blank_slide(s2, W, H, specs[j])
            f = work / f"{cname}.{kind}.pptx"
            d.save(str(f))
            if kind == "blank":
                shutil.copy2(f, decks / f.name)
            if render:
                pdf = to_pdf(f, work)
                dest = [item_dir / f"p{j:03d}.{kind}.jpg" for j in part]
                got = pdf_pages(pdf, dest) if pdf else 0
                if got < len(part):
                    stats["pictures_missing"] += len(part) - got
                if pdf:
                    pdf.unlink(missing_ok=True)
            f.unlink(missing_ok=True)
        for pos, j in enumerate(part, 1):
            specs[j]["editable"] = {"deck": f"_decks/{cname}.blank.pptx", "slide": pos}
            (item_dir / f"p{j:03d}.json").write_text(json.dumps(specs[j], ensure_ascii=False, indent=1), "utf-8")
            stats["new"] += 1
        log(f"  {item}: chunk {c0 // chunk + 1}/{(len(order) + chunk - 1) // chunk}")
    return stats


def _blank_slide(slide, W, H, spec):
    """Empty every slot in place (first run kept for its look), drop brand marks, neutral chart numbers."""
    for el, b in list(walk(slide.shapes._spTree)):
        nm = el.find(".//p:cNvPr", NS)
        name = nm.get("name", "") if nm is not None else ""
        if name == "brand (removed)":
            el.getparent().remove(el)
            continue
        if name.endswith(" chart"):
            _blank_chart(el, slide)
            continue
        if re.match(r"^S\d+ ", name):
            for t in el.iterfind(".//a:t", NS):
                t.text = ""


def _archetype(counts: dict, pics: float) -> str:
    if counts.get("chart"):
        return "chart-page"
    if counts.get("table"):
        return "table-page"
    if pics > 0.35:
        return "picture-page"
    n = sum(counts.values())
    if n <= 3:
        return "cover-or-divider"
    if counts.get("kpi", 0) >= 3:
        return "kpi-board"
    if counts.get("header", 0) >= 3:
        return "multi-card"
    return "text-page"


def _score(counts: dict, pics: float) -> int:
    n = sum(counts.values())
    s = 60 + min(25, n * 2) + (10 if counts.get("chart") or counts.get("table") else 0) - (25 if pics > 0.5 else 0)
    return max(20, min(100, s))


# ------------------------------------------------------------------ pdf, docx, xlsx
def _pdf_lines(page, tp, Hp):
    """Text of a pdfium page as lines: (x0, y0, x1, y1 top-down, text, size, colour). Size is the
    font size times the character's own scale, the size PDF readers report."""
    import math
    import pypdfium2.raw as pr
    out, cur = [], None

    def flush():
        if cur and cur["t"].strip():
            sizes = sorted(cur["s"])
            out.append((cur["x0"], Hp - cur["top"], cur["x1"], Hp - cur["bot"], cur["t"].strip(),
                        sizes[len(sizes) // 2], cur["rgb"]))

    m = pr.FS_MATRIX()
    R, G, B, A = pr.c_uint(), pr.c_uint(), pr.c_uint(), pr.c_uint()
    for c in range(tp.count_chars()):
        ch = chr(pr.FPDFText_GetUnicode(tp.raw, c))
        if ch in "\r\n\x02":
            flush()
            cur = None
            continue
        left, bottom, right, top = tp.get_charbox(c)
        if not ch.strip():
            if cur:
                cur["t"] += " "
            continue
        pr.FPDFText_GetMatrix(tp.raw, c, m)
        size = pr.FPDFText_GetFontSize(tp.raw, c) * math.sqrt(abs(m.a * m.d - m.b * m.c) or 1.0)
        mid = (top + bottom) / 2
        if cur and (abs(mid - cur["mid"]) > 0.5 * size or left - cur["x1"] > 1.5 * size or left < cur["x0"] - size):
            flush()
            cur = None
        if cur is None:
            rgb = (R.value, G.value, B.value) if pr.FPDFText_GetFillColor(tp.raw, c, R, G, B, A) else (51, 51, 51)
            cur = {"x0": left, "x1": right, "top": top, "bot": bottom, "mid": mid, "t": "", "s": [], "rgb": rgb}
        cur["t"] += ch
        cur["s"].append(size)
        cur["x0"], cur["x1"] = min(cur["x0"], left), max(cur["x1"], right)
        cur["top"], cur["bot"] = max(cur["top"], top), min(cur["bot"], bottom)
    flush()
    return out


def _pdf_blocks(lines):
    """Merge lines that sit under each other, overlap sideways and share a size, into blocks."""
    blocks = []
    for ln in sorted(lines, key=lambda l: (round(l[1]), l[0])):
        x0, y0, x1, y1, t, size, rgb = ln
        for b in blocks:
            bx0, by0, bx1, by1 = b["bbox"]
            near = 0 <= y0 - by1 <= 0.8 * size and min(x1, bx1) - max(x0, bx0) > 0 and abs(b["size"] - size) <= 1.5
            same = abs(y0 - by0) < 0.5 * size and 0 <= x0 - bx1 <= size and abs(b["size"] - size) <= 1.5
            if near or same:
                b["bbox"] = [min(bx0, x0), min(by0, y0), max(bx1, x1), max(by1, y1)]
                b["text"] += ("\n" if near else " ") + t
                break
        else:
            blocks.append({"bbox": [x0, y0, x1, y1], "text": t, "size": size, "rgb": rgb, "lines": [ln]})
            continue
        b["lines"].append(ln)
    return blocks


def explode_pdf(src: Path, out: Path, setname: str, item: str, assets: Assets, seen_exact: dict) -> dict:
    """Page pictures, blank pages (words painted over in the local background colour, art kept), text
    blocks as slots, embedded pictures. pypdfium2 (Apache/BSD), not PyMuPDF (AGPL)."""
    import io as _io
    import pypdfium2 as pdfium
    import pypdfium2.raw as pr
    from PIL import ImageDraw
    item_dir = out / setname / item
    item_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(src))
    stats = {"pages": len(doc), "new": 0, "dup": 0, "skipped_done": 0, "pictures_missing": 0}
    for i in range(1, len(doc) + 1):
        page = doc[i - 1]
        stem = item_dir / f"p{i:03d}"
        tp = page.get_textpage()
        txt = tp.get_text_range()
        images = list(page.get_objects(filter=[pr.FPDF_PAGEOBJ_IMAGE], max_depth=2))
        exact = sha((txt + str(len(images))).encode())[:20]
        if exact in seen_exact and seen_exact[exact] != f"{setname}/{item}/p{i:03d}":
            stats["dup"] += 1
            continue
        seen_exact[exact] = f"{setname}/{item}/p{i:03d}"
        if stem.with_suffix(".json").exists():
            stats["skipped_done"] += 1
            continue
        Wp, Hp = page.get_size()
        zoom = 1280 / Wp
        pic = page.render(scale=zoom).to_pil().convert("RGB")
        pic.save(str(item_dir / f"p{i:03d}.page.jpg"))
        for obj in images:
            try:
                left, bottom, right, top = obj.get_pos()
                x0, y0, x1, y1 = left, Hp - top, right, Hp - bottom
                bn = [round(x0 / Wp, 4), round(y0 / Hp, 4), round(x1 / Wp, 4), round(y1 / Hp, 4)]
                area = max(0.0, (x1 - x0) * (y1 - y0)) / (Wp * Hp)
                buf = _io.BytesIO()
                obj.get_bitmap(render=False).to_pil().save(buf, "PNG")
                assets.add(buf.getvalue(), ".png", {"set": setname, "item": item, "page": i, "box": bn},
                           bn, area, _is_logo(bn, area, 0, 1))
            except Exception:
                stats["pictures_missing"] += 1
        lines = _pdf_lines(page, tp, Hp)
        blocks = _pdf_blocks(lines)
        slots, texts = [], {}
        k = 0
        title_size = max([b["size"] for b in blocks] or [24])
        for bl in blocks:
            t = bl["text"].strip()
            x0, y0, x1, y1 = bl["bbox"]
            bn = [round(x0 / Wp, 4), round(y0 / Hp, 4), round(x1 / Wp, 4), round(y1 / Hp, 4)]
            if BRAND.search(t) and (x1 - x0) * (y1 - y0) / (Wp * Hp) < 0.08:
                continue
            role = role_of(t, bl["size"], bn, "", title_size)
            k += 1
            sid = f"S{k}"
            slots.append({"id": sid, "role": role, "box": bn, "chars": round(cjk_len(t), 1), "lines": t.count("\n") + 1,
                          "size_pt": round(bl["size"], 1), "color": "#%02X%02X%02X" % bl["rgb"],
                          "instruction": INSTR[role].format(n=max(1, round(cjk_len(t))))})
            texts[sid] = _mask(t)
        # blank: paint every word run over in the colour around it; pictures and vector art stay
        blank = pic.copy()
        draw = ImageDraw.Draw(blank)
        for x0, y0, x1, y1, *_ in lines:
            box = [int(x0 * zoom) - 1, int(y0 * zoom) - 1, int(x1 * zoom) + 2, int(y1 * zoom) + 2]
            ring = [pic.getpixel((min(max(x, 0), pic.width - 1), min(max(y, 0), pic.height - 1)))
                    for x in (box[0] - 2, box[2] + 2) for y in (box[1] - 2, (box[1] + box[3]) // 2, box[3] + 2)]
            fill = tuple(sorted(c[j] for c in ring)[len(ring) // 2] for j in range(3))
            draw.rectangle(box, fill=fill)
        blank.save(str(item_dir / f"p{i:03d}.blank.jpg"))
        counts: dict[str, int] = {}
        for s in slots:
            counts[s["role"]] = counts.get(s["role"], 0) + 1
        spec = {"id": f"{item}-p{i:03d}", "set": setname, "item": item, "n": i, "kind": "pdf",
                "size": [1280, round(1280 * Hp / Wp)], "archetype": _archetype(counts, 0), "purpose": "", "use_for": "",
                "style": "dense" if sum(counts.values()) >= 12 else "light", "counts": counts, "slots": slots,
                "score": {"total": _score(counts, 0)}, "editable": {"deck": None, "slide": None},
                "source": {"page": i}, "exact_fp": exact, "tone": "", "free": [], "labels": {}}
        (item_dir / f"p{i:03d}.text.json").write_text(json.dumps(texts, ensure_ascii=False), "utf-8")
        stem.with_suffix(".json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
        stats["new"] += 1
    doc.close()
    return stats


def explode_docx_xlsx(src: Path, out: Path, setname: str, item: str, assets: Assets) -> dict:
    """Words (masked) and pictures. Word and Excel pages are not templates here: their layout is styles,
    which doc_studio and the xlsx template path read straight from the file."""
    item_dir = out / setname / item
    item_dir.mkdir(parents=True, exist_ok=True)
    stats = {"pages": 0, "new": 0, "dup": 0, "skipped_done": 0, "pictures_missing": 0}
    if (item_dir / "text.json").exists():
        stats["skipped_done"] = 1
        return stats
    text = ""
    try:
        if src.suffix.lower() == ".docx":
            import docx
            d = docx.Document(str(src))
            text = "\n".join(p.text for p in d.paragraphs)
            for t in d.tables:
                text += "\n" + "\n".join(" | ".join(c.text for c in r.cells) for r in t.rows)
        else:
            import openpyxl
            wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                parts.append(f"## {ws.title}")
                for r in ws.iter_rows(max_row=200, values_only=True):
                    if any(v is not None for v in r):
                        parts.append(" | ".join("" if v is None else str(v) for v in r))
            text = "\n".join(parts)
    except Exception as e:
        text = f"[unreadable: {type(e).__name__}]"
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            if "/media/" in n and Path(n).suffix.lower() in PICS:
                blob = z.read(n)
                assets.add(blob, Path(n).suffix, {"set": setname, "item": item, "page": 0, "box": None}, None, 0.1, False)
    (item_dir / "text.json").write_text(json.dumps({"kind": src.suffix.lower()[1:], "text": _mask(text)[:200000]},
                                                   ensure_ascii=False), "utf-8")
    stats["new"] = 1
    return stats


# ------------------------------------------------------------------ the run
def _files(srcs: list[Path], work: Path) -> list[tuple[Path, str]]:
    """(file, where it came from) for every office file under the sources; zips are opened into work."""
    out = []
    for s in srcs:
        cands = [s] if s.is_file() else [p for p in s.rglob("*") if p.is_file() and not (set(p.parts) & SKIP_DIRS)]
        for p in sorted(cands):
            ext = p.suffix.lower()
            if ext == ".zip":
                dest = work / ("zip-" + file_sha(p)[:10])
                if not dest.exists():
                    try:
                        with zipfile.ZipFile(p) as z:
                            for n in z.namelist():
                                if Path(n).suffix.lower() in OFFICE and not n.endswith("/"):
                                    z.extract(n, dest)
                    except Exception as e:
                        log("zip failed", p.name, type(e).__name__)
                        continue
                for q in sorted(dest.rglob("*")):
                    if q.is_file() and q.suffix.lower() in OFFICE and not q.name.startswith("~$"):
                        out.append((q, f"{p}!{q.relative_to(dest).as_posix()}"))
            elif ext in OFFICE and not p.name.startswith("~$"):
                out.append((p, str(p)))
    return out


def _index_meta(src: Path) -> dict[int, dict]:
    """Deck-Library by-function index.csv: labels per slide of a merged file (function, chart types ...)."""
    idx = src.parent / "index.csv"
    if not idx.exists():
        return {}
    out = {}
    try:
        with idx.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("file") != src.name:
                    continue
                n = int(r.get("slide") or 0)
                fn = (r.get("function") or "").strip()
                out[n] = {"function": fn, "chart_types": r.get("chart types", ""), "diagram": r.get("diagram kind", ""),
                          "group": r.get("group", ""), "origin": r.get("origin", ""),
                          "archetype": re.sub(r"[^a-z0-9]+", "-", (r.get("diagram kind") or fn or "").lower()).strip("-"),
                          "purpose": r.get("page is for", "") or fn,
                          "use_for": r.get("what each chart is for", "")}
    except Exception:
        pass
    return out


def run(srcs: list[Path], out: Path, setname: str = "", chunk: int = 30, render: bool = True,
        work: Path | None = None, budget: float = 0) -> dict:
    """budget: seconds; no new chunk starts after it, state is saved and the next run carries on."""
    DEADLINE[0] = time.time() + budget if budget else 0.0
    out.mkdir(parents=True, exist_ok=True)
    work = work or out.parent / (out.name + "-work")
    work.mkdir(parents=True, exist_ok=True)
    assets = Assets(out)
    state_f = out / ".seen.json"
    seen_exact = json.loads(state_f.read_text("utf-8")) if state_f.exists() else {}
    inv_f = out / "inventory.csv"
    inv = {}
    if inv_f.exists():
        with inv_f.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                inv[r["sha256"]] = r
    files = _files(srcs, work)
    log(f"{len(files)} office files under {len(srcs)} sources")
    totals = {"files": len(files), "unique_files": 0, "dup_files": 0, "pages": 0, "new_pages": 0, "dup_pages": 0,
              "done_before": 0, "pictures_missing": 0, "errors": 0, "finished": True}
    seen_files: dict[str, str] = {}
    hcache_f = work / "sha-cache.json"
    hcache = json.loads(hcache_f.read_text("utf-8")) if hcache_f.exists() else {}
    for p, where in files:
        st0 = p.stat()
        key = f"{where}|{st0.st_size}|{int(st0.st_mtime)}"
        h = hcache.get(key) or file_sha(p)
        hcache[key] = h
        row = {"sha256": h, "path": where, "type": OFFICE[p.suffix.lower()], "bytes": p.stat().st_size,
               "pages": "", "status": "", "item": "", "set": ""}
        if h in seen_files:
            row.update(status="duplicate of " + seen_files[h])
            totals["dup_files"] += 1
            inv[h + ":" + where] = row
            continue
        seen_files[h] = where
        totals["unique_files"] += 1
        setname_f = setname or _set_for(where)
        item = "f" + h[:12]
        row.update(item=item, set=setname_f)
        try:
            kind = OFFICE[p.suffix.lower()]
            if kind == "pptx":
                st = explode_pptx(p, out, setname_f, item, assets, seen_exact, _index_meta(p), chunk=chunk, render=render,
                                  work=work / "pptx")
            elif kind == "pdf":
                st = explode_pdf(p, out, setname_f, item, assets, seen_exact)
            else:
                st = explode_docx_xlsx(p, out, setname_f, item, assets)
            row.update(pages=st["pages"], status=f"new {st['new']}, dup {st['dup']}, done before {st['skipped_done']}")
            totals["pages"] += st["pages"]
            totals["new_pages"] += st["new"]
            totals["dup_pages"] += st["dup"]
            totals["done_before"] += st["skipped_done"]
            totals["pictures_missing"] += st["pictures_missing"]
            meta = out / setname_f / item / "item.json"
            meta.write_text(json.dumps({"item": item, "set": setname_f, "sha256": h, "type": kind, "pages": st["pages"],
                                        "source": _mask(where)}, ensure_ascii=False), "utf-8")
        except OutOfTime:
            totals["finished"] = False
            row.update(status="in progress")
            inv[h] = row
            log("time budget used: stopping, run again to carry on")
            break
        except Exception as e:
            totals["errors"] += 1
            row.update(status=f"error {type(e).__name__}: {str(e)[:120]}")
            log("error", item, type(e).__name__, str(e)[:200])
        inv[h] = row
        log(f"{item} {row['type']} pages {row['pages']} {row['status']}")
        state_f.write_text(json.dumps(seen_exact), "utf-8")
        assets.save()
        _write_inv(inv_f, inv)
    hcache_f.write_text(json.dumps(hcache), "utf-8")
    state_f.write_text(json.dumps(seen_exact), "utf-8")
    assets.save()
    _write_inv(inv_f, inv)
    if totals["finished"]:
        index(out)
    (out / "run-report.json").write_text(json.dumps(totals, indent=1), "utf-8")
    return totals


def _set_for(where: str) -> str:
    w = where.lower()
    if "decks-made-by-engine" in w or "generated" in w:
        return "engine"
    if "by-function" in w:
        return "library"
    return "uploads"


def _write_inv(f: Path, inv: dict):
    cols = ["sha256", "path", "type", "bytes", "pages", "status", "set", "item"]
    with f.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in inv.values():
            w.writerow({k: r.get(k, "") for k in cols})


# ------------------------------------------------------------------ database rows
def index(out: Path) -> dict:
    """manifest.jsonl (one row per page) and kb.sqlite (items, pages, slots, assets, page_assets)."""
    rows = []
    for f in sorted(out.glob("*/*/p*.json")):
        if f.name.endswith(".text.json"):
            continue
        try:
            s = json.loads(f.read_text("utf-8"))
        except ValueError:
            continue
        stem = f.with_suffix("")
        rel = lambda suffix: (stem.with_name(stem.name + suffix).relative_to(out).as_posix()  # noqa: E731
                              if stem.with_name(stem.name + suffix).exists() else None)
        rows.append({"ref": f"local/{f.parent.parent.name}/{f.parent.name}/{f.stem}", "set": f.parent.parent.name,
                     "item": f.parent.name, "n": s.get("n") or int(f.stem[1:] or 1), "kind": s.get("kind", "template"),
                     "archetype": s.get("archetype", ""), "purpose": s.get("purpose", ""), "style": s.get("style") or s.get("set"),
                     "counts": s.get("counts", {}), "slots": len(s.get("slots") or []),
                     "quality": (s.get("score") or {}).get("total"), "editable": s.get("editable"),
                     "page_jpg": rel(".page.jpg"), "blank_jpg": rel(".blank.jpg"), "text": rel(".text.json"),
                     "spec": f.relative_to(out).as_posix(), "assets": [a["asset"] for a in s.get("assets") or []],
                     "layout_fp": s.get("layout_fp"), "labels": s.get("labels") or {}})
    with (out / "manifest.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    db = out / "kb.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(str(db))
    con.executescript("""
    create table items(item text primary key, kb_set text, sha256 text, type text, pages int, source text);
    create table pages(ref text primary key, kb_set text, item text, n int, kind text, archetype text, purpose text,
        style text, quality int, slots int, page_jpg text, blank_jpg text, spec text, text_json text,
        editable_deck text, editable_slide int, layout_fp text, counts text, labels text);
    create table slots(ref text, slot text, role text, x0 real, y0 real, x1 real, y1 real, chars real, size_pt real,
        color text, instruction text);
    create table assets(id text primary key, file text, kind text, w int, h int, bytes int, palette text, reusable int);
    create table page_assets(ref text, asset text);
    """)
    for it in out.glob("*/*/item.json"):
        try:
            m = json.loads(it.read_text("utf-8"))
            con.execute("insert or replace into items values(?,?,?,?,?,?)",
                        (m["item"], m["set"], m["sha256"], m["type"], m["pages"], m["source"]))
        except Exception:
            pass
    for r in rows:
        ed = r.get("editable") or {}
        con.execute("insert or replace into pages values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["ref"], r["set"], r["item"], r["n"], r["kind"], r["archetype"], r["purpose"], r["style"],
                     r["quality"], r["slots"], r["page_jpg"], r["blank_jpg"], r["spec"], r["text"], ed.get("deck"),
                     ed.get("slide"), r["layout_fp"], json.dumps(r["counts"]), json.dumps(r["labels"], ensure_ascii=False)))
        spec = json.loads((out / r["spec"]).read_text("utf-8"))
        for s in spec.get("slots") or []:
            b = s.get("box") or [0, 0, 0, 0]
            con.execute("insert into slots values(?,?,?,?,?,?,?,?,?,?,?)",
                        (r["ref"], s["id"], s["role"], *b, s.get("chars"), s.get("size_pt"), s.get("color"), s.get("instruction")))
        for a in r["assets"]:
            con.execute("insert into page_assets values(?,?)", (r["ref"], a))
    af = out / "_assets" / "assets.jsonl"
    n_assets = 0
    if af.exists():
        for line in af.read_text("utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            con.execute("insert or replace into assets values(?,?,?,?,?,?,?,?)",
                        (a["id"], a["file"], a["kind"], a["w"], a["h"], a["bytes"], json.dumps(a["palette"]), int(a.get("reusable", True))))
            n_assets += 1
    con.commit()
    con.close()
    return {"pages": len(rows), "assets": n_assets}


def report(out: Path) -> dict:
    con = sqlite3.connect(str(out / "kb.sqlite"))
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    r = {
        "items": q("select count(*) from items")[0][0],
        "pages": q("select count(*) from pages")[0][0],
        "pages_with_blank": q("select count(*) from pages where blank_jpg is not null")[0][0],
        "pages_editable": q("select count(*) from pages where editable_deck is not null")[0][0],
        "slots": q("select count(*) from slots")[0][0],
        "by_set": dict(q("select kb_set, count(*) from pages group by kb_set")),
        "by_archetype": dict(q("select archetype, count(*) from pages group by archetype order by 2 desc limit 25")),
        "assets": dict(q("select kind, count(*) from assets group by kind")),
        "layouts_distinct": q("select count(distinct layout_fp) from pages")[0][0],
    }
    inv = out / "inventory.csv"
    if inv.exists():
        with inv.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        r["files_seen"] = len(rows)
        r["files_duplicate"] = sum(1 for x in rows if x["status"].startswith("duplicate"))
        r["files_error"] = sum(1 for x in rows if x["status"].startswith("error"))
    con.close()
    return r


# ------------------------------------------------------------------ fill the real slide
def fill_native(out: Path, spec: dict, texts: dict, dest: Path, tables: dict | None = None, charts: dict | None = None) -> Path:
    """The editable blank slide with words put back into its own shapes: every font, colour and position is
    the template's own. texts: slot id -> text ('\\n' splits paragraphs). tables: slot id -> rows of cells.
    charts: slot id -> {categories, series: {name: values}}. Unused slots are emptied, not deleted."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    ed = spec.get("editable") or {}
    if not ed.get("deck"):
        raise ValueError("this template has no editable deck (picture template): use kb.fill")
    prs = Presentation(str(out / ed["deck"]))
    sld = prs.slides._sldIdLst
    for idx, el in reversed(list(enumerate(list(sld), 1))):
        if idx != ed["slide"]:
            prs.part.drop_rel(el.get(f"{{{R}}}id"))
            sld.remove(el)
    slide = prs.slides[0]
    for el, _b in walk(slide.shapes._spTree):
        nm = el.find(".//p:cNvPr", NS)
        m = re.match(r"^(S\d+) (\w+)$", nm.get("name", "") if nm is not None else "")
        if not m:
            continue
        sid, role = m.groups()
        if role == "table" and tables and sid in tables:
            trs = el.findall(".//a:tr", NS)
            for r_i, tr in enumerate(trs):
                for c_i, tc in enumerate(tr.findall("a:tc", NS)):
                    try:
                        v = str(tables[sid][r_i][c_i])
                    except (IndexError, KeyError):
                        v = ""
                    _put(tc, v)
        elif role == "chart" and charts and sid in charts:
            c = el.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")
            ch = slide.part.related_part(c.get(f"{{{R}}}id")).chart
            cd = CategoryChartData()
            cd.categories = charts[sid]["categories"]
            for name, vals in charts[sid]["series"].items():
                cd.add_series(name, vals)
            ch.replace_data(cd)
        elif role not in ("table", "chart"):
            _put(el, texts.get(sid, ""))
    dest.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(dest))
    return dest


def _put(el, value: str):
    """Write value into the paragraphs of a text body, keeping the first run's look of each paragraph."""
    from lxml import etree
    body = el.find(".//p:txBody", NS)
    if body is None:
        body = el.find(".//a:txBody", NS)
    if body is None:
        return
    paras = body.findall("a:p", NS)
    lines = (value or "").split("\n")
    while len(paras) < len(lines):
        new = deepcopy(paras[-1])
        paras[-1].addnext(new)
        paras.append(new)
    for i, p in enumerate(paras):
        ts = p.findall(".//a:t", NS)
        if i < len(lines):
            if not ts:
                r = etree.SubElement(p, f"{{{A}}}r")
                end = p.find("a:endParaRPr", NS)
                if end is not None:
                    rpr = deepcopy(end)
                    rpr.tag = f"{{{A}}}rPr"
                    r.append(rpr)
                    p.remove(r)
                    end.addprevious(r)
                t = etree.SubElement(r, f"{{{A}}}t")
                ts = [t]
            ts[0].text = lines[i]
            for t in ts[1:]:
                t.text = ""
        elif i >= max(1, len(lines)):
            body.remove(p)


# ------------------------------------------------------------------ cli
def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="kb_extract")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("src", nargs="+")
    r.add_argument("--out", required=True)
    r.add_argument("--set", default="")
    r.add_argument("--chunk", type=int, default=30)
    r.add_argument("--no-render", action="store_true")
    r.add_argument("--work")
    r.add_argument("--budget", type=float, default=0, help="seconds, then stop cleanly (run again to carry on)")
    i = sub.add_parser("index")
    i.add_argument("--out", required=True)
    rp = sub.add_parser("report")
    rp.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.cmd == "run":
        t = run([Path(s) for s in a.src], out, a.set, a.chunk, not a.no_render, Path(a.work) if a.work else None, a.budget)
        print(json.dumps(t, indent=1))
    elif a.cmd == "index":
        print(json.dumps(index(out)))
    else:
        print(json.dumps(report(out), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
