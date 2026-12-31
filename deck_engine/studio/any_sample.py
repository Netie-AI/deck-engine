"""Any file as the format: what is not a .pptx, .xlsx or .docx is rebuilt as one first, then learned like every other sample.

native(name, blob, want) -> (name, blob, note). `want` is deck, sheet or doc when the person said what the new file must be.
- Old Office, WPS, OpenDocument, macro files, templates, zip and mail: `cases.formats` opens them.
- CSV and text tables: a workbook. Text, Markdown, web pages: a Word file with real headings.
- PDF: lines, sizes, colours, tables, headers and pictures are measured from the page itself, no model. Landscape pages become
  slides, upright pages a Word file.
- Pictures, screenshots, scans: a vision model reads them when one is set up; without it local tools
  (RapidOCR plus same_see) read words, places, palette, charts, tables and alignment.
The rebuilt file is only the format. Its old words never reach the new file unless the writer takes a standing phrase over, so a
misread word there does no harm. The note says what was rebuilt and what could not be."""
from __future__ import annotations

import base64
import collections
import csv
import io
import os
import re
import statistics
import tempfile
from pathlib import Path

from .. import pdfread
from .cases import formats

OFFICE = {".pptx": "deck", ".xlsx": "sheet", ".docx": "doc"}
END = {v: k for k, v in OFFICE.items()}
PICTURE = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic", ".heif", ".svg"}
SHEETS, SLIDES = {".csv", ".tsv", ".xls", ".xlsb", ".et", ".ods", ".xlsm", ".xltx", ".xltm"}, {".ppt", ".pps", ".dps", ".odp", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"}
LOOSE = PICTURE | {".pdf"}                      # what kind of file it is only shows when it is opened
ANY = set(OFFICE) | {e for e in formats.ALL if e not in (".zip", ".eml", ".msg", ".vsd", ".vsdx", ".json", ".xml", ".log", ".yaml", ".yml", ".ini", ".sql", ".mermaid")}
MAX_PAGES = 80          # engine cap; was 12. A long sample is learned in full.
VISION_BUDGET = int(os.environ.get("DECK_SAME_VISION_BUDGET", "12"))  # vision calls per sample; the rest stay local.
BULLET = re.compile(r"^\s*([\uf000-\uf0ff•●▪■◆◇○‣➢➤✓√·])\s*|^\s*([-–—*])\s+")
NUMBER = re.compile(r"^\s*(?:第[一二三四五六七八九十百\d]+[章节条部分]|[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[)）]|\d+(?:\.\d+)*[、.．]?\s)")


class AnyError(ValueError):
    pass


def kind_of(name: str) -> str:
    """deck, sheet or doc by the ending; "" when it has to be opened; None when no format can be learned from it."""
    e = Path(name).suffix.lower()
    return OFFICE.get(e) or ("sheet" if e in SHEETS else "deck" if e in SLIDES else "" if e in LOOSE else "doc" if e in ANY else None)


def looks(name: str, path: Path) -> str:
    """The same for a file on disk: a wide page is a slide, an upright one a document."""
    k = kind_of(name)
    if k != "":
        return k or ""
    try:
        if Path(name).suffix.lower() == ".pdf":
            with pdfread.open_pdf(path) as d:
                w, h = pdfread.page_size(d[0])
        else:
            from PIL import Image
            with Image.open(path) as im:
                w, h = im.size
        return "deck" if w > h * 1.2 else "doc"
    except Exception:
        return "doc"


def native(name: str, blob: bytes, want: str = "", log=lambda t: None, see=None) -> tuple[str, bytes, str]:
    """see(prompt, [png]) -> text, the vision model; None: the one that is set up, if company content may go to it."""
    try:
        parts = formats.expand(name, blob)
    except formats.FormatError as e:
        raise AnyError(str(e)) from None
    parts.sort(key=lambda p: (Path(p[0]).suffix.lower() not in OFFICE, Path(p[0]).suffix.lower() != ".pdf", -len(p[1])))
    n, b = parts[0]
    ext, stem, was = Path(n).suffix.lower(), Path(n).stem, Path(name).suffix.lower().lstrip(".").upper()
    if ext in OFFICE:
        return n, b, "" if n == name else f"样例是 {was}，先转成了 {ext}，再照着做"
    log(f"把 {Path(name).name} 重做成可以编辑的格式")
    if see is None:
        see = _see()
    if ext == ".csv":
        return stem + ".xlsx", _table_book(b.decode("utf-8", "replace"), stem), "样例是文字表，列照着做，样子用标准表格"
    if ext in (".txt", ".md", ".html", ".htm"):
        t = b.decode("utf-8", "replace")
        if ext.startswith(".htm"):
            from .connectors import html_to_md
            t = html_to_md(t)
        return stem + ".docx", word([{"blocks": _markdown(t)}]), "样例只有文字，结构照着做，样子用标准文档"
    if ext == ".pdf":
        return _pdf(stem, b, want, log, see)
    if ext in PICTURE:
        return _picture(stem, b, want, log, see)
    raise AnyError(f"{name}：这种文件学不出格式。请放 Office、WPS、PDF、图片、网页或文字文件")


def _see():
    from .cases import ai
    from . import model, provider
    if not ai.ready()[0]:
        return None
    try:
        if not provider.is_direct() or not provider.direct_config().get("vision"):
            return None
    except Exception:
        return None
    return lambda text, pics, n=12000: model.see(text, [_image_uri(p) for p in pics], max_tokens=n)[0]


def _image_uri(b: bytes) -> str:
    """A data URI whose media type matches the bytes. JPEG labelled as PNG is rejected by some shims."""
    mime = "image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/png" if b[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode()


# ------------------------------------------------------------------ what stands on a page

def _on_page(o):
    """What the groups an object stands in do to its place and size: PDFium gives both as they are inside the group."""
    m, c = None, getattr(o, "container", None)
    while c is not None:
        q = c.get_matrix()
        m, c = q if m is None else m.multiply(q), getattr(c, "container", None)
    return m


def _place(o, H: float) -> tuple[float, float, float, float]:
    m = _on_page(o)
    if m is None:
        return pdfread._top_box(o, H)
    l, b, r, t = m.on_rect(*o.get_bounds())
    return l, H - t, r, H - b


def _matrix(o):
    m = _on_page(o)
    return o.get_matrix() if m is None else o.get_matrix().multiply(m)


def _pdf_lines(page) -> list[dict]:
    """Lines of a page with size, colour, bold and place (points from the top left), as the file states them."""
    import ctypes
    import math
    raw, H = pdfread.raw, pdfread.page_size(page)[1]
    tp, runs = page.get_textpage(), []
    try:
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            t = pdfread._obj_text(o, tp)
            if not t.strip():
                continue
            sz = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(o.raw, sz)
            m = _matrix(o)
            f = raw.FPDFTextObj_GetFont(o.raw)
            font, size, box = pdfread._font_name(f), sz.value * (math.sqrt(abs(m.a * m.d - m.b * m.c)) or 1), list(_place(o, H))
            if abs(m.b) < .01 and size:                 # a comma is as high as its line: go by the baseline, not by the ink
                box[1], box[3] = H - m.f - .88 * size, H - m.f + .22 * size
            runs.append({"text": t.replace("\r", "").replace("\n", ""), "size": size, "color": pdfread._fill(o), "font": font,
                         "bold": bool(re.search(r"bold|black|heavy|semibold|simhei|黑体", font, re.I)) or raw.FPDFFont_GetWeight(f) >= 600, "box": box, "base": H - m.f, "deep": o.container is not None})
    finally:
        tp.close()
    return _lines(runs)


def _lines(runs: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for r in sorted(runs, key=lambda r: -r["size"]):                  # big letters first: small ones on their base line join them
        row = next((q for q in rows if abs(q["base"] - r["base"]) < .28 * q["size"]), None)
        if row:
            row["runs"].append(r)
        else:
            rows.append({"runs": [r], "base": r["base"], "size": r["size"]})
    out: list[dict] = []
    for row in rows:
        ln = None
        for r in sorted(row["runs"], key=lambda r: r["box"][0]):
            if ln and r["box"][0] - ln["box"][2] < 1.2 * max(r["size"], ln["size"]):
                ln["runs"].append(r)
                a, b, c, d = ln["box"]
                ln["box"] = [min(a, r["box"][0]), min(b, r["box"][1]), max(c, r["box"][2]), max(d, r["box"][3])]
            else:
                ln = {"runs": [r], "size": r["size"], "box": list(r["box"])}
                out.append(ln)
    for ln in out:
        ln["runs"].sort(key=lambda r: r["box"][0])
        t = ""
        for a, r in zip([None, *ln["runs"]], ln["runs"]):
            t += (" " if a and r["box"][0] - a["box"][2] > .18 * r["size"] and not re.search(r"[\s\u2e80-\u9fff\uff00-\uffef]$", t) and not re.match(r"[\s\u2e80-\u9fff\uff00-\uffef]", r["text"]) else "") + r["text"]
        big = max(ln["runs"], key=lambda r: len(r["text"].strip()))
        ln.update(text=t.strip(), size=max(r["size"] for r in ln["runs"]), color=big["color"], font=big["font"], bold=sum(len(r["text"]) for r in ln["runs"] if r["bold"]) > .6 * len(t))
    return sorted((x for x in out if x["text"]), key=lambda x: (round(x["box"][1]), x["box"][0]))


def _ocr_lines(png: bytes, width: float) -> list[dict]:
    """The same from the reader on this computer. width: of the page, in points."""
    import numpy as np
    from PIL import Image
    from intake import ocr
    eng, why = ocr.engine()
    if eng is None:
        raise AnyError(f"图片和扫描件要有能看图的模型，或这台电脑上的识字程序（{why}）")
    im = Image.open(io.BytesIO(png)).convert("RGB")
    a, k = np.array(im), width / im.width
    got = eng(a)
    runs = []
    for box, t, score in ocr._boxes(got[0] if isinstance(got, tuple) else got):
        if score < .5 or not str(t).strip():
            continue
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        x0, x1, y0, y1 = max(0, int(min(xs))), min(im.width, int(max(xs)) + 1), max(0, int(min(ys))), min(im.height, int(max(ys)) + 1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        cut = a[y0:y1, x0:x1].reshape(-1, 3).astype(int)
        ground = np.median(np.concatenate([a[y0, x0:x1], a[y1 - 1, x0:x1]]).astype(int), axis=0)
        far = np.abs(cut - ground).sum(axis=1)
        ink = np.median(cut[far >= max(30, np.percentile(far, 90))], axis=0) if (far > 30).any() else np.array([34, 34, 34])
        rows = np.flatnonzero((np.abs(a[y0:y1, x0:x1].astype(int) - ground).sum(axis=2) > max(60, far.max() * .4)).any(axis=1))
        high = (rows[-1] - rows[0] + 1 if len(rows) else y1 - y0) * k
        size = high / (.92 if re.search(r"[\u3400-\u9fff]", str(t)) else .95 if re.search(r"[gjpqy(),;]", str(t)) else .74)
        runs.append({"text": str(t), "size": size, "base": (y0 + (rows[-1] if len(rows) else y1 - y0)) * k - .06 * size, "color": "#%02X%02X%02X" % tuple(int(v) for v in ink), "font": "", "bold": float((far > far.max() * .5).mean()) > .3, "ground": tuple(int(v) for v in ground), "box": [x0 * k, y0 * k, x1 * k, y1 * k]})
    return _lines(runs)


def _rules(page) -> tuple[list, list, list]:
    """Ruled lines and filled boxes of a page: (across [(y, x0, x1)], down [(x, y0, y1)], fills [(box, colour)])."""
    import ctypes
    raw = pdfread.raw
    H = pdfread.page_size(page)[1]
    across, down, fills = [], [], []

    def line(x0, y0, x1, y1):
        if abs(y1 - y0) < 1.5 and abs(x1 - x0) > 6:
            across.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) < 1.5 and abs(y1 - y0) > 4:
            down.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        x0, y0, x1, y1 = _place(o, H)
        mode, stroke = ctypes.c_int(), ctypes.c_int()
        raw.FPDFPath_GetDrawMode(o.raw, mode, stroke)
        if mode.value and (x1 - x0 < 2.5 or y1 - y0 < 2.5):
            line(x0, (y0 + y1) / 2, x1, (y0 + y1) / 2) if y1 - y0 < 2.5 else line((x0 + x1) / 2, y0, (x0 + x1) / 2, y1)
            continue
        if mode.value and x1 - x0 > 8 and y1 - y0 > 6:
            c = pdfread._fill(o)
            if c != "#FFFFFF":
                fills.append(((x0, y0, x1, y1), c))
        if not stroke.value:
            continue
        m, n, at, first = _matrix(o), raw.FPDFPath_CountSegments(o.raw), None, None
        for i in range(min(n, 4000)):
            s = raw.FPDFPath_GetPathSegment(o.raw, i)
            x, y = ctypes.c_float(), ctypes.c_float()
            raw.FPDFPathSegment_GetPoint(s, x, y)
            p = (m.a * x.value + m.c * y.value + m.e, H - (m.b * x.value + m.d * y.value + m.f))
            t = raw.FPDFPathSegment_GetType(s)
            if t == raw.FPDF_SEGMENT_MOVETO:
                first = p
            elif at and t == raw.FPDF_SEGMENT_LINETO:
                line(*at, *p)
            at = p
            if raw.FPDFPathSegment_GetClose(s) and first:
                line(*p, *first)
    return across, down, fills


def _marks(v: list[float], near: float = 3) -> list[float]:
    out: list[list[float]] = []
    for x in sorted(v):
        if out and x - out[-1][-1] <= near:
            out[-1].append(x)
        else:
            out.append([x])
    return [sum(g) / len(g) for g in out]


def _tables(page, lines: list[dict]) -> list[dict]:
    """Ruled tables: cells with what they span, their fill and their words. The lines used are taken out of `lines`."""
    across, down, fills = _rules(page)
    got = []
    groups: list[dict] = []
    for a in sorted(across):                                   # lines that touch the same uprights are one table
        ups = [d for d in down if d[1] - 3 <= a[0] <= d[2] + 3 and a[1] - 3 <= d[0] <= a[2] + 3]
        if len(ups) < 2:
            continue
        g = next((g for g in groups if any(u in g["down"] for u in ups) or abs(a[0] - max(x[0] for x in g["across"])) < 4 and min(a[2], g["x1"]) - max(a[1], g["x0"]) > 20), None)
        if not g:
            g = {"across": [], "down": [], "x0": a[1], "x1": a[2]}
            groups.append(g)
        g["across"].append(a)
        g["down"] += [u for u in ups if u not in g["down"]]
        g["x0"], g["x1"] = min(g["x0"], a[1]), max(g["x1"], a[2])
    for g in groups:
        ys, xs = _marks([a[0] for a in g["across"]]), _marks([d[0] for d in g["down"]])
        R, C = len(ys) - 1, len(xs) - 1
        if R < 1 or C < 1 or R * C < 2 or R * C > 3000:
            continue
        up = lambda x, y: any(abs(d[0] - x) < 4 and d[1] - 1 <= y <= d[2] + 1 for d in g["down"])                    # noqa: E731
        flat = lambda y, x: any(abs(a[0] - y) < 4 and a[1] - 1 <= x <= a[2] + 1 for a in g["across"])                # noqa: E731
        owner, cells = {}, []
        for r in range(R):
            for c in range(C):
                if (r, c) in owner:
                    continue
                my = (ys[r] + ys[r + 1]) / 2
                c2 = c
                while c2 + 1 < C and (r, c2 + 1) not in owner and not up(xs[c2 + 1], my):
                    c2 += 1
                r2, mx = r, (xs[c] + min(xs[c + 1], xs[c] + 40)) / 2
                while r2 + 1 < R and not flat(ys[r2 + 1], mx):
                    r2 += 1
                box = (xs[c], ys[r], xs[c2 + 1], ys[r2 + 1])
                cell = {"r": r, "c": c, "r2": r2, "c2": c2, "box": box, "runs": [], "fill": ""}
                mid = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
                for f, col in fills:
                    if f[0] - 1 <= mid[0] <= f[2] + 1 and f[1] - 1 <= mid[1] <= f[3] + 1:
                        cell["fill"] = col
                for i in range(r, r2 + 1):
                    for j in range(c, c2 + 1):
                        owner[i, j] = cell
                cells.append(cell)
        inside = lambda b, x: b[0] - 2 <= (x[0] + min(x[2], x[0] + 12)) / 2 <= b[2] + 2 and b[1] - 2 <= (x[1] + x[3]) / 2 <= b[3] + 2        # noqa: E731
        for ln in list(lines):
            hit = False
            for q in ln["runs"]:
                if cell := next((c for c in cells if inside(c["box"], q["box"])), None):
                    cell["runs"].append(q)
                    hit = True
            if hit:
                lines.remove(ln)
        for c in cells:
            c["lines"] = _lines(c.pop("runs"))
        if any(c["lines"] for c in cells):
            got.append({"b": "table", "box": (xs[0], ys[0], xs[-1], ys[-1]), "rows": R, "cols": C, "cells": cells, "widths": [b - a for a, b in zip(xs, xs[1:])]})
    W, H = pdfread.page_size(page)
    for f, col in sorted(fills, key=lambda x: (x[0][3] - x[0][1]) * (x[0][2] - x[0][0])):          # a coloured box round a remark is a table of one cell
        if (f[2] - f[0]) * (f[3] - f[1]) > W * H * .4 or f[2] - f[0] < W * .3 or any(f[1] < t["box"][3] and f[3] > t["box"][1] for t in got):
            continue
        mine = [x for x in lines if inside_of(f, x["box"])]
        if mine:
            lines[:] = [x for x in lines if x not in mine]
            got.append({"b": "table", "box": f, "rows": 1, "cols": 1, "bare": True, "widths": [f[2] - f[0]], "cells": [{"r": 0, "c": 0, "r2": 0, "c2": 0, "box": f, "fill": col, "lines": mine}]})
    return got


def inside_of(b, x) -> bool:
    return b[0] - 2 <= (x[0] + x[2]) / 2 <= b[2] + 2 and b[1] - 2 <= (x[1] + x[3]) / 2 <= b[3] + 2


# ------------------------------------------------------------------ PDF

def _pdf(stem: str, blob: bytes, want: str, log, see) -> tuple[str, bytes, str]:
    try:
        doc = pdfread.open_pdf(blob)
    except Exception:
        raise AnyError(f"{stem}.pdf 打不开。如果有密码，请先去掉") from None
    with doc:
        n = len(doc)
        size = [pdfread.page_size(doc[i]) for i in range(n)]
        from .same_form import form_of
        kind = "sheet" if want == "sheet" else form_of(size, want)
        texts = [_pdf_lines(doc[i]) for i in range(min(n, 80 if kind == "doc" else MAX_PAGES if kind == "deck" else 20))]
        scan = sum(len(x["text"]) for t in texts for x in t) < 30 * len(texts)
        if kind == "deck":
            pages = [_slide_of(doc[i], texts[i]) for i in range(len(texts))]
        elif scan:
            pages = [{"png": pdfread.render_png(doc[i], width=1500), "size": size[i]} for i in range(min(n, MAX_PAGES))]
        else:
            pages = [{"lines": texts[i], "tables": _tables(doc[i], texts[i]), "pictures": _pictures(doc[i], size[i]), "size": size[i]} for i in range(len(texts))]
    cut = f"，只学了前 {len(texts)} 页（共 {n} 页）" if len(texts) < n else ""
    if kind == "deck":
        b, how = _deck(pages, log, see)
        return stem + ".pptx", b, f"样例是 PDF，先重做成胶片再照着做{cut}{how}"
    if scan:
        if kind == "sheet":
            return stem + ".xlsx", _read_book([p["png"] for p in pages], see, stem), f"样例是扫描件，表格是看图重做的{cut}"
        return stem + ".docx", _read_word(pages, see, log), f"样例是扫描件，先看图重做成 Word 再照着做{cut}"
    if kind == "sheet":
        if not any(p["tables"] for p in pages):
            raise AnyError(f"{stem}.pdf 里没有找到带框线的表格。想要文档或胶片的格式，请在卡片上改选")
        return stem + ".xlsx", _book(pages, stem), f"样例是 PDF，表格先重做成 Excel 再照着做{cut}"
    return stem + ".docx", word(_flow(pages), pages[0]["size"], _margins(pages)), f"样例是 PDF，先重做成 Word 再照着做{cut}"


def _pictures(page, size) -> list[dict]:
    W, H = size
    out = []
    for o in page.get_objects(filter=[pdfread.raw.FPDF_PAGEOBJ_IMAGE]):
        box = _place(o, H)
        if box[2] - box[0] < 12 or box[3] - box[1] < 12 or (box[2] - box[0]) * (box[3] - box[1]) > W * H * .85:
            continue
        try:
            b = io.BytesIO()
            o.get_bitmap().to_pil().convert("RGB").save(b, "PNG")
        except Exception:                               # a picture PDFium cannot decode
            continue
        out.append({"b": "picture", "png": b.getvalue(), "box": box})
    return out


def _margins(pages: list[dict]) -> tuple[float, float, float, float]:
    xs = [b for p in pages for x in [*p["lines"], *p["tables"]] for b in [x["box"]]]
    W, H = pages[0]["size"]
    if not xs:
        return 72, 72, 72, 72
    left, right = statistics.quantiles([b[0] for b in xs], n=20)[0] if len(xs) > 3 else min(b[0] for b in xs), max(b[2] for b in xs)
    return max(20, min(left, W * .25)), max(20, min(60, min(p["lines"][0]["box"][1] for p in pages if p["lines"]))) if any(p["lines"] for p in pages) else 60, max(20, min(W - right, left, W * .25)), 56


def _flow(pages: list[dict]) -> list[dict]:
    """Pages of lines into paragraphs, headings, lists, tables and pictures, with the running head and foot taken out."""
    many = len(pages)
    sig = lambda x: (re.sub(r"\d+", "#", x["text"]), round(x["box"][1] / 4))                                          # noqa: E731
    seen = collections.Counter(s for p in pages for s in {sig(x) for x in p["lines"] if x["box"][1] < p["size"][1] * .1 or x["box"][3] > p["size"][1] * .9})
    head, foot = [], []
    for p in pages:
        keep = []
        for x in p["lines"]:
            top, low = x["box"][1] < p["size"][1] * .1, x["box"][3] > p["size"][1] * .9
            if (top or low) and (many > 1 and seen[sig(x)] >= max(2, many * .5) or low and re.fullmatch(r"\W*(?:第\s*)?\d+(?:\s*页)?(?:\s*/\s*\d+)?\W*", x["text"])):
                bag = head if top else foot
                if not any(sig(x)[0] == sig(y)[0] for y in bag):
                    bag.append(x)
            else:
                keep.append(x)
        p["lines"] = keep
    every = [x for p in pages for x in p["lines"]]
    if not every and not any(p["tables"] for p in pages):
        raise AnyError("这份 PDF 里没有读到文字")
    count = collections.Counter()
    for x in every:
        count[round(x["size"] * 2) / 2] += len(x["text"])
    body = count.most_common(1)[0][0] if count else 11
    ink = collections.Counter(x["color"] for x in every if abs(x["size"] - body) < .6)
    plain = ink.most_common(1)[0][0] if ink else "#000000"
    heads = sorted({round(x["size"] * 2) / 2 for x in every if x["size"] > body * 1.1 and len(x["text"]) < 60}, reverse=True)
    title = None
    first = pages[0]["lines"][:6]
    if heads and first:
        t = max(first, key=lambda x: x["size"])
        if t["size"] > body * 1.25 and sum(abs(x["size"] - t["size"]) < .6 for x in every) <= 3:
            title = round(t["size"] * 2) / 2
            heads = [h for h in heads if h < title - .4]
    out = []
    for p in pages:
        blocks, prev = [], None
        p["lines"] = _pieces(p["lines"], p["size"][0])
        L, Rt = min((x["box"][0] for x in p["lines"]), default=0), max((x["box"][2] for x in p["lines"]), default=p["size"][0])
        for x in sorted([*p["lines"], *p["tables"], *p["pictures"]], key=lambda x: (x.get("col", 0), x["box"][1], x["box"][0])):
            if x.get("b"):
                blocks.append(x)
                prev = None
                continue
            size, t = round(x["size"] * 2) / 2, x["text"]
            a, b = x["box"][0], x["box"][2]
            mid = abs((a + b) / 2 - p["size"][0] / 2) < 8 and a > L + 20
            short = len(t) < 50 and not re.search(r"[。；;，,]$", t)
            level = 0
            if title and size >= title - .4:
                level = -1
            elif size in heads and short and heads.index(size) < 4:
                level = heads.index(size) + 1
            elif short and x["bold"] and (NUMBER.match(t) or x["color"] != plain) and not re.search(r"[：:]\s*\S", t):
                level = min(len(heads) + 1, 4)
            m = BULLET.match(t)
            y = {"b": "h" if level > 0 else "title" if level else "li" if m else "p", "level": level, "text": t[m.end():] if m else t, "size": size, "color": x["color"], "bold": x["bold"] and not (led := _lead(x)), "font": x["font"], "tabs": x.get("tabs"),
                 "align": "center" if mid else "right" if a > (L + Rt) / 2 and b > Rt - 6 else "left", "box": x["box"], "full": b > Rt - size * 2.2, "lead": led if x["bold"] else _lead(x)}
            if prev and prev["b"] == y["b"] == "title" or prev and y["b"] == "p" and prev["b"] in ("p", "li") and not x.get("tabs") and not prev["tabs"] and prev["full"] and abs(prev["size"] - size) < .6 and prev["align"] == "left" and x["box"][1] - prev["box"][3] < size * (.75 if re.search(r"[。.：:；;!！?？]$", prev["text"]) else 1.5) and (prev["b"] == "li" or a <= L + size * .8) and prev["color"] == y["color"]:
                gap = "" if re.search(r"[\u3000-\u9fff，。、；：）》”]$", prev["text"]) or re.match(r"[\u3000-\u9fff，。]", y["text"]) else " "
                prev.update(text=prev["text"] + gap + y["text"], full=y["full"], box=y["box"])
                continue
            y["indent"] = y["b"] == "p" and size * 1.4 < a - L < size * 2.8 and y["align"] == "left"
            blocks.append(y)
            prev = y
        out.append({"blocks": blocks})
    out[0].update(head=head, foot=foot, body=body, plain=plain)
    return out


def _pieces(lines: list[dict], W: float) -> list[dict]:
    """Two pieces on one line: a page in two columns is read column by column, else they are one line with a tab between."""
    rows: list[list[dict]] = []
    for x in sorted(lines, key=lambda x: ((x["box"][1] + x["box"][3]) / 2, x["box"][0])):
        q = rows[-1][0]["box"] if rows else None
        if q and min(q[3], x["box"][3]) - max(q[1], x["box"][1]) > .5 * min(q[3] - q[1], x["box"][3] - x["box"][1]):
            rows[-1].append(x)
        else:
            rows.append([x])
    right = [x for r in rows if len(r) > 1 for x in r[1:] if W * .3 < x["box"][0] < W * .7]
    if len(right) > 5 and len(right) > .35 * len(rows):
        x0 = statistics.median(x["box"][0] for x in right)
        if sum(abs(x["box"][0] - x0) < 8 for x in right) > .6 * len(right) and statistics.median(len(x["text"]) for x in right) > 12:
            for x in lines:
                x["col"] = 1 if x["box"][0] > x0 - 8 else 0
            first = min((x["box"][1] for x in lines if x["col"]), default=0)
            for x in lines:                             # what stands over both columns comes first
                if not x["col"] and x["box"][3] < first and x["box"][2] > x0:
                    x["col"] = -1
            return lines
    out = []
    for r in rows:
        r.sort(key=lambda x: x["box"][0])
        a = r[0]
        for x in r[1:]:
            a = {**a, "text": a["text"] + "\t" + x["text"], "runs": a["runs"] + x["runs"], "bold": a["bold"] and x["bold"], "lead": a["text"] if a["bold"] and not x["bold"] else "", "tabs": [*(a.get("tabs") or []), x["box"][0]], "box": [a["box"][0], min(a["box"][1], x["box"][1]), x["box"][2], max(a["box"][3], x["box"][3])]}
        out.append(a)
    return out


def _lead(x: dict) -> str:
    """Words in bold that open a line: they stay a style of their own."""
    if x.get("lead"):
        return x["lead"]
    t = ""
    for r in x["runs"]:
        if not r["bold"]:
            break
        t += r["text"]
    return t.strip() if 0 < len(t.strip()) < len(x["text"]) else ""


# ------------------------------------------------------------------ Word

def word(pages: list[dict], size: tuple[float, float] = (595.3, 841.9), margins=(80, 72, 80, 64)) -> bytes:
    """Blocks as a Word file with real styles: Title, Heading 1 to 4, lists, tables, running head and page number."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    d, first = docx.Document(), pages[0]
    body, plain = float(first.get("body") or 11), first.get("plain") or "#222222"
    zh = bool(re.search(r"[\u3400-\u9fff]", "".join(b.get("text") or "" for p in pages for b in p["blocks"])[:4000])) or any(re.search(r"[\u3400-\u9fff]", x["text"]) for p in pages for b in p["blocks"] if b["b"] == "table" for c in b["cells"] for x in c["lines"])
    side = {"left": AL.LEFT, "center": AL.CENTER, "right": AL.RIGHT}

    def face(rpr, name):
        f = rpr.get_or_add_rFonts()
        for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            f.attrib.pop(qn(k), None)
        song = bool(re.search(r"song|宋|ming|fang|times|roman|cambria|caladea|georgia|garamond|palatino|serif(?!.*sans)", name or "", re.I)) and not re.search(r"sans", name or "", re.I)
        f.set(qn("w:ascii"), "Times New Roman" if song else "Arial")
        f.set(qn("w:hAnsi"), "Times New Roman" if song else "Arial")
        if zh:
            f.set(qn("w:eastAsia"), "SimSun" if song else "Microsoft YaHei")

    def style(name, sz, color, bold, font="", before=0, after=4):
        s = d.styles[name]
        s.font.size, s.font.bold, s.font.italic, s.font.color.rgb = Pt(sz), bold, False, RGBColor.from_string(color.lstrip("#"))
        face(s.element.get_or_add_rPr(), font)
        s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(before), Pt(after)
        return s
    every = [b for p in pages for b in p["blocks"]]
    usual = collections.Counter(b.get("font") or "" for b in every if b["b"] == "p").most_common(1)
    font = usual[0][0] if usual else ""
    style("Normal", body, plain, False, font, 0, 4)
    for n in ("List Bullet", "List Number"):
        style(n, body, plain, False, font, 0, 2)
    t = next((b for b in every if b["b"] == "title"), {})
    style("Title", t.get("size") or body * 1.8, t.get("color") or plain, t.get("bold", True), t.get("font") or font, 0, 10)
    if (bd := d.styles["Title"].element.find(f"{qn('w:pPr')}/{qn('w:pBdr')}")) is not None:
        bd.getparent().remove(bd)
    for lv in range(1, 5):
        h = next((b for b in every if b["b"] == "h" and b["level"] == lv), {})
        style(f"Heading {lv}", h.get("size") or max(body, body * (1.45 - .13 * lv)), h.get("color") or plain, h.get("bold", True), h.get("font") or font, 10 if lv == 1 else 6, 4)
    s = d.sections[0]
    s.page_width, s.page_height = Pt(size[0]), Pt(size[1])
    s.left_margin, s.top_margin, s.right_margin, s.bottom_margin = (Pt(v) for v in margins)

    def say(p, b, base=None):
        lead, text = b.get("lead") or "", b["text"]
        for part, bold in ((lead, True), (text[len(lead):], b.get("bold"))) if lead and text.startswith(lead) else ((text, b.get("bold")),):
            if not part:
                continue
            r = p.add_run(part)
            if base is None:
                if abs((b.get("size") or body) - body) > .6:
                    r.font.size = Pt(b["size"])
                if (b.get("color") or plain) != plain:
                    r.font.color.rgb = RGBColor.from_string(b["color"].lstrip("#"))
                if bold:
                    r.bold = True
        if b.get("align") in ("center", "right"):
            p.alignment = side[b["align"]]
        return p
    for b in every:
        if b["b"] == "title":
            say(d.add_paragraph(style="Title"), b, 1)
        elif b["b"] == "h":
            say(d.add_paragraph(style=f"Heading {min(4, b['level'])}"), b, 1)
        elif b["b"] == "li":
            say(d.add_paragraph(style="List Bullet"), b)
        elif b["b"] == "p":
            p = say(d.add_paragraph(), b)
            for x in b.get("tabs") or []:
                if x > margins[0] + 10:
                    p.paragraph_format.tab_stops.add_tab_stop(Pt(x - margins[0]))
            if b.get("indent"):
                p.paragraph_format.first_line_indent = Pt(body * 2)
        elif b["b"] == "picture":
            p = d.add_paragraph()
            wide = size[0] - margins[0] - margins[2]
            p.add_run().add_picture(io.BytesIO(b["png"]), width=Pt(min(wide, b["box"][2] - b["box"][0])))
            if abs((b["box"][0] + b["box"][2]) / 2 - size[0] / 2) < 12:
                p.alignment = AL.CENTER
        elif b["b"] == "table":
            _word_table(d, b, body, plain, face, font, size[0] - margins[0] - margins[2], OxmlElement, qn, side, Pt, RGBColor)
    for bag, box in ((first.get("head"), s.header), (first.get("foot"), s.footer)):
        for i, x in enumerate(bag or []):
            p = box.paragraphs[0] if not i else box.add_paragraph()
            p.alignment = AL.CENTER if abs((x["box"][0] + x["box"][2]) / 2 - size[0] / 2) < 14 else AL.RIGHT if x["box"][0] > size[0] / 2 else AL.LEFT
            m = re.fullmatch(r"(\D*)(\d+)(\D*(?:/\s*\d+)?\D*)", x["text"]) if box is s.footer else None
            for part in ((m[1], None, re.sub(r"/\s*\d+", "", m[3])) if m else (x["text"],)):
                r = p.add_run(part or "")
                r.font.size, r.font.color.rgb = Pt(x["size"]), RGBColor.from_string(x["color"].lstrip("#"))
                if part is None:
                    for kind, text in (("begin", ""), ("", " PAGE "), ("end", "")):
                        e = OxmlElement("w:fldChar" if kind else "w:instrText")
                        if kind:
                            e.set(qn("w:fldCharType"), kind)
                        else:
                            e.text = text
                        r._r.append(e)
    o = io.BytesIO()
    d.save(o)
    return o.getvalue()


def _word_table(d, b, body, plain, face, font, wide, El, qn, side, Pt, RGB) -> None:
    t = d.add_table(rows=b["rows"], cols=b["cols"])
    t.style, t.autofit = "Normal Table" if b.get("bare") else "Table Grid", False
    total = sum(b["widths"]) or 1
    ws = [min(wide, total) * w / total for w in b["widths"]]
    for c, w in zip(t.columns, ws):
        c.width = Pt(w)
    for x in b["cells"]:
        cell = t.cell(x["r"], x["c"])
        if (x["r2"], x["c2"]) != (x["r"], x["c"]):
            cell = cell.merge(t.cell(x["r2"], x["c2"]))
        cell.width = Pt(sum(ws[x["c"]:x["c2"] + 1]))
        if x["fill"]:
            sh = El("w:shd")
            for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", x["fill"].lstrip("#"))):
                sh.set(qn(k), v)
            cell._tc.get_or_add_tcPr().append(sh)
        l, r = x["box"][0], x["box"][2]
        rows: list[dict] = []
        for q in x["lines"]:                                    # a wrapped line belongs to the line before it
            if rows and rows[-1]["box"][2] > r - q["size"] * 1.8 and not BULLET.match(q["text"]) and not NUMBER.match(q["text"]):
                rows[-1] = {**rows[-1], "text": rows[-1]["text"] + ("" if re.search(r"[\u3000-\u9fff]$", rows[-1]["text"]) else " ") + q["text"], "box": q["box"]}
            else:
                rows.append(dict(q))
        for i, q in enumerate(rows):
            p = cell.paragraphs[0] if not i else cell.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            u = p.add_run(q["text"])
            u.font.size, u.font.color.rgb, u.bold = Pt(round(q["size"] * 2) / 2), RGB.from_string(q["color"].lstrip("#")), q["bold"]
            a, c = q["box"][0], q["box"][2]
            p.alignment = side["center" if abs((a + c) / 2 - (l + r) / 2) < 5 and a - l > 7 else "right" if r - c < 8 and a - l > 16 else "left"]
        if not rows:
            cell.paragraphs[0].paragraph_format.space_after = Pt(0)
    d.add_paragraph().paragraph_format.space_after = Pt(0)


def _grid(rows: list[list[str]], head: int = 1, fill: str = "#D9E2F3", size: float = 10.5, ink: str = "#222222", head_ink: str = "") -> dict:
    """A plain table of words in the shape the page reader gives."""
    C = max(len(r) for r in rows)
    long = [max(4, min(30, max(sum(1.8 if ord(ch) > 255 else 1 for ch in str(r[c])) if c < len(r) else 0 for r in rows))) for c in range(C)]
    xs = [0.0]
    for w in long:
        xs.append(xs[-1] + 440 * w / sum(long))
    cells = [{"r": i, "c": c, "r2": i, "c2": c, "box": (xs[c], i * 20, xs[c + 1], i * 20 + 20), "fill": fill if i < head else "",
              "lines": [{"text": str(r[c]).strip(), "size": size, "color": (head_ink or ink) if i < head else ink, "bold": i < head, "box": [xs[c] + 5, i * 20, xs[c] + 6, i * 20 + 14]}] if c < len(r) and str(r[c]).strip() else []}
             for i, r in enumerate(rows) for c in range(C)]
    return {"b": "table", "rows": len(rows), "cols": C, "cells": cells, "widths": [b - a for a, b in zip(xs, xs[1:])], "box": (0, 0, 440, 20 * len(rows))}


def _markdown(t: str) -> list[dict]:
    out, rows, title = [], [], False
    P = lambda b, text, **k: {"b": b, "text": re.sub(r"\*\*|__|`", "", text).strip(), "align": "left", "box": (0, 0, 0, 0), **k}                       # noqa: E731

    def shut():
        body = [r for r in rows if not all(re.fullmatch(r"\s*:?-{2,}:?\s*|", c) for c in r)]
        if len(body) > 1 or body and len(body[0]) > 1:
            out.append(_grid(body))
        rows.clear()
    lines = t.replace("\r", "").split("\n")
    real = any(re.match(r"#{1,6} ", x) for x in lines)
    for i, raw in enumerate(lines):
        x = raw.strip()
        if x.startswith("|") or x.count(" | ") >= 1 and rows:
            rows.append([c.strip() for c in x.strip("|").split("|")])
            continue
        shut()
        if not x or re.fullmatch(r"[-=*_]{3,}", x):
            continue
        m, b = re.match(r"(#{1,6}) +(.+)", x), BULLET.match(x)
        if m:
            top = not title and len(m[1]) == 1
            title = title or top
            out.append(P("title" if top else "h", m[2], level=max(1, min(4, len(m[1]) - (1 if title else 0)))))
        elif b:
            out.append(P("li", x[b.end():]))
        elif not real and len(x) < 40 and not re.search(r"[。；;，,.]$", x) and (not out or NUMBER.match(x)):
            out.append(P("h" if out else "title", x, level=1))
        else:
            lead = re.match(r"\*\*(.+?)\*\*", x)
            out.append(P("p", x, lead=lead[1] if lead and len(x) > len(lead[0]) else "", bold=bool(lead and len(x) == len(lead[0]))))
    shut()
    if not out:
        raise AnyError("这个文件里没有读到文字")
    return out


# ------------------------------------------------------------------ Excel

def _table_book(text: str, name: str) -> bytes:
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)][:5000]
    if not rows:
        raise AnyError("这个表是空的")
    n = next((i for i, r in enumerate(rows[:10]) if sum(bool(c.strip()) for c in r) >= max(2, .6 * max(len(q) for q in rows[:20]))), 0)
    return _write_book([{"name": name, "rows": rows, "head": n, "fills": {}, "widths": None, "merges": []}])


def _cell(v):
    t = str(v).strip()
    m = re.fullmatch(r"([-+]?\d{1,3}(?:,\d{3})+|[-+]?\d+)(\.\d+)?(%?)", t)
    if not m or re.match(r"[-+]?0\d", t) or len(t) > 15:
        return t, None
    x = float(m[1].replace(",", "") + (m[2] or ""))
    d = len(m[2] or ".") - 1
    return (x / 100 if m[3] else int(x) if not d else x), ("#,##0" if "," in m[1] else "0") + ("." + "0" * d if d else "") + ("%" if m[3] else "")


TOTAL = re.compile(r"\W*(?:合\s*计|总\s*计|小\s*计|总\s*额|total|sub-?total|sum)\b\W*", re.I)


def _formulas(rows: list[list], head: int) -> dict:
    """A printed table shows results only. A column that is another times a third in every row, and a total under a column, calculate again."""
    from openpyxl.utils import get_column_letter as L
    num = lambda r, c: v if c < len(rows[r]) and isinstance(v := _cell(rows[r][c])[0], (int, float)) else None                 # noqa: E731
    end = next((r for r in range(head + 1, len(rows)) if TOTAL.fullmatch(next((str(c).strip() for c in rows[r] if str(c).strip()), "")) or not any(str(c).strip() for c in rows[r])), len(rows))
    body, C, out = range(head + 1, end), max(map(len, rows)), {}
    if len(body) < 2:
        return out
    for c in range(C):
        for a in range(c):
            for b in range(a + 1, c):
                if (body[0], c) not in out and all(None not in (x := num(r, a), y := num(r, b), z := num(r, c)) and z and abs(x * y - z) <= max(.011, abs(z) * 1e-6) for r in body) and len({num(r, a) for r in body} | {num(r, b) for r in body}) > 2:
                    out.update({(r, c): f"={L(a + 1)}{r + 1}*{L(b + 1)}{r + 1}" for r in body})
        if end < len(rows) and (t := num(end, c)) is not None and all(num(r, c) is not None for r in body) and abs(sum(num(r, c) for r in body) - t) <= .011 * len(body):
            out[end, c] = f"=SUM({L(c + 1)}{body[0] + 1}:{L(c + 1)}{end})"
    return out


def _write_book(sheets: list[dict]) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color="BFBFBF")
    for k, s in enumerate(sheets):
        ws = wb.create_sheet((re.sub(r"[\\/*?:\[\]]", " ", str(s.get("name") or "")).strip() or f"Sheet{k + 1}")[:31])
        rows, head = s["rows"], s["head"]
        C = max(len(r) for r in rows)
        fx = _formulas(rows, head)
        for i, r in enumerate(rows):
            for c in range(C):
                v, fmt = _cell(r[c]) if c < len(r) else ("", None)
                v = fx.get((i, c), v)
                q = ws.cell(i + 1, c + 1, v if v != "" else None)
                look = (s.get("looks") or {}).get((i, c)) or {}
                fill = look.get("fill") or ("D9E2F3" if i == head and not s.get("looks") else "")
                q.font = Font(name="Microsoft YaHei", size=look.get("size") or (14 if i < head and not look else 10.5), bold=look.get("bold", i <= head), color=look.get("color") or "222222")
                if fill:
                    q.fill = PatternFill("solid", fgColor=fill)
                if look and not look.get("free") or not s.get("looks") and i >= head:
                    q.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                q.alignment = Alignment(horizontal="center" if i == head and not s.get("looks") else look.get("align"), vertical="center", wrap_text=not look.get("free"))
                if fmt:
                    q.number_format = fmt
        for a, b, c, d in s.get("merges") or []:
            ws.merge_cells(start_row=a + 1, start_column=b + 1, end_row=c + 1, end_column=d + 1)
        for c in range(C):
            long = max((sum(1.9 if ord(ch) > 255 else 1 for ch in str(r[c])) for i, r in enumerate(rows[:200]) if c < len(r) and i >= head), default=8)
            ws.column_dimensions[L(c + 1)].width = s["widths"][c] if s.get("widths") else max(8, min(46, long + 3))
        if len(rows) - head > 12 and not s.get("looks"):
            ws.freeze_panes = ws.cell(head + 2, 1)
    o = io.BytesIO()
    wb.save(o)
    return o.getvalue()


def _book(pages: list[dict], name: str) -> bytes:
    """Pages with ruled tables as sheets: every table of a page on one set of columns, the lines round them in the cell they stand over.
    A table that goes on over the page stays one sheet."""
    out: list[dict] = []
    for p in pages:
        if not p["tables"]:
            continue
        xs = _marks([v for t in p["tables"] for c in t["cells"] for v in (c["box"][0], c["box"][2])], 5)
        at = lambda x: min(range(len(xs)), key=lambda i: abs(xs[i] - x))                                               # noqa: E731
        C, rows, looks, merges, heads, y = len(xs) - 1, [], {}, [], [], None
        look = lambda q, cell=None: {"size": round(q["size"] * 2) / 2, "bold": bool(q["bold"]), "color": q["color"].lstrip("#"), "free": cell is None}          # noqa: E731
        lines, left = [], sorted(p["lines"], key=lambda x: ((x["box"][1] + x["box"][3]) / 2, x["box"][0]))
        for x in left:
            if lines and abs((lines[-1][0]["box"][1] + lines[-1][0]["box"][3]) / 2 - (x["box"][1] + x["box"][3]) / 2) < x["size"] * .5:
                lines[-1].append(x)
            else:
                lines.append([x])
        for y0, y1, what in sorted([(t["box"][1], t["box"][3], t) for t in p["tables"]] + [(g[0]["box"][1], g[0]["box"][3], g) for g in lines], key=lambda v: v[0]):
            high = what[0]["size"] * 1.4 if isinstance(what, list) else 14
            if y is not None and y0 - y > high * .9:                # an empty row between two parts
                rows.append([""] * C)
            y = y1
            n = len(rows)
            if isinstance(what, list):
                rows.append([""] * C)
                for x in what:
                    a, b = x["box"][0], x["box"][2]
                    mid = len(what) == 1 and abs((a + b) / 2 - (xs[0] + xs[-1]) / 2) < 10 and a > xs[0] + 20
                    c = 0 if mid else max((i for i in range(C) if xs[i] <= a + 6), default=0)
                    rows[n][c] = (rows[n][c] + " " + x["text"]).strip()
                    looks[n, c] = {**look(x), "align": "center" if mid else None}
                    if mid and C > 1:
                        merges.append((n, 0, n, C - 1))
                continue
            t = what
            rows += [[""] * C for _ in range(t["rows"])]
            for x in t["cells"]:
                q = x["lines"][0] if x["lines"] else None
                a, b = at(x["box"][0]), max(at(x["box"][0]) + 1, at(x["box"][2]))
                if q:
                    rows[n + x["r"]][a] = "\n".join(v["text"] for v in x["lines"])
                    l, r = q["box"][0] - x["box"][0], x["box"][2] - q["box"][2]
                    side = "center" if abs(l - r) < 4 and l > 5 else "right" if r < 6 < l else None
                for i in range(n + x["r"], n + x["r2"] + 1):
                    for j in range(a, b):
                        looks[i, j] = {**(look(q, x) if q else {"size": 10, "bold": False, "color": "222222"}), "fill": x["fill"].lstrip("#"), "align": side if q else None}
                if (x["r2"], b - 1) != (x["r"], a):
                    merges.append((n + x["r"], a, n + x["r2"], b - 1))
            heads.append(n)
        last = out[-1] if out else None
        if last and len(p["tables"]) == 1 and not lines and len(last["pt"]) == len(xs) and all(abs(a - b) < 4 for a, b in zip(last["pt"], xs)):
            drop = 1 if rows[0] == last["rows"][last["head"]] else 0
            n = len(last["rows"]) - drop
            last["rows"] += rows[drop:]
            last["looks"].update({(i + n, j): v for (i, j), v in looks.items() if i >= drop})
            last["merges"] += [(a + n, b, c + n, d) for a, b, c, d in merges if a >= drop]
            continue
        out.append({"name": f"{name[:26]} {len(out) + 1}" if out else name, "rows": rows, "head": heads[0], "looks": looks, "merges": merges, "pt": xs, "widths": [max(3, (b - a) / 5.6) for a, b in zip(xs, xs[1:])]})
    return _write_book(out)


# ------------------------------------------------------------------ pictures and scans

KIND = """Look at the picture. Which kind of office file does it show? Answer with one JSON object: {"is": "slide"} for a presentation slide, poster or dashboard; {"is": "page"} for a page of a document, letter, form or web article; {"is": "table"} for a spreadsheet or one large table."""
PAGE = """The pictures are pages of ONE document. Write down its structure so it can be rebuilt as a Word file: every element, in order, with its words as printed. JSON only:
{"blocks": [{"b": "title|h|p|li|table", "level": 1, "text": "", "align": "left|center|right", "bold": false, "color": "#RRGGBB", "rel": 1.0, "rows": [["cell"]], "head": 1, "fill": "#RRGGBB", "head_color": "#RRGGBB"}]}
"rel" is the letter height against ordinary text (1.0). "level" 1 to 4 is for headings. "rows", "head" (header rows), "fill" (colour behind the header) and "head_color" are for tables; a cell that spans columns stands in the first one and the others stay "". A form of labels and blanks is a table. Leave out page numbers. Copy, never sum up."""
TABLE = """The picture shows a spreadsheet or table. Write down every sheet or table you see, with the cells as printed. JSON only:
{"sheets": [{"name": "", "rows": [["cell"]], "head": 0, "merges": [[r1, c1, r2, c2]], "fills": [[r, c, "#RRGGBB"]], "colors": [[r, c, "#RRGGBB"]], "bold": [[r, c]], "widths": [12]}]}
Rows and columns count from 0. "head" is the row with the column names. A title over the table is a row of its own, merged over the columns. "fills" and "colors" only where they are not white and black. "widths" in characters. Copy, never sum up."""


def _json(see, prompt: str, pics: list[bytes], need: str) -> dict:
    from . import jsonfix
    last = None
    for _ in range(2):
        try:
            o = jsonfix.json_from(see(prompt, pics))
            if isinstance(o, dict) and need in o:
                return o
            last = "no " + need
        except Exception as e:
            last = str(e)[:160]
            if not getattr(e, "again", True):
                break
    raise AnyError(f"模型没有看懂这张图（{last}）")


def _hex(v, other: str = "") -> str:
    return str(v).upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(v or "")) else other


def _png(blob: bytes, most: int = 1900) -> tuple[bytes, tuple[int, int]]:
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob))).convert("RGB")
    except Exception:
        raise AnyError("这张图片打不开") from None
    if max(im.size) > most:
        im.thumbnail((most, most), Image.LANCZOS)
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue(), im.size


def _picture(stem: str, blob: bytes, want: str, log, see) -> tuple[str, bytes, str]:
    png, (w, h) = _png(blob)
    from .same_form import FORMS, form_of
    kind = want if want in FORMS else ""
    if not kind and see:
        try:
            kind = {"slide": "deck", "page": "doc", "table": "sheet"}.get(str(_json(see, KIND, [png], "is")["is"]), "")
        except AnyError:
            pass
    kind = kind or form_of([(w, h)], want)
    if kind == "sheet":
        return stem + ".xlsx", _read_book([png], see, stem), "样例是图片，先看图重做成 Excel 再照着做"
    if kind == "doc":
        return stem + ".docx", _read_word([{"png": png, "size": (595.3, 595.3 * h / w)}], see, log), "样例是图片，先看图重做成 Word 再照着做"
    b, how = _deck([{"png": png, "size": (960, 960 * h / w), "digital": False}], log, see)
    return stem + ".pptx", b, "样例是图片，先重做成胶片再照着做" + how


def _read_word(pages: list[dict], see, log) -> bytes:
    if not see:
        got = [{"lines": _ocr_lines(p["png"], p["size"][0]), "tables": [], "pictures": [], "size": p["size"]} for p in pages]
        if not any(p["lines"] for p in got):
            raise AnyError("图里没有认出文字")
        return word(_flow(got), (595.3, 841.9), _margins(got))
    out = []
    for i in range(0, len(pages), 3):
        log(f"看样例第 {i + 1} 页")
        for b in _json(see, PAGE, [p["png"] for p in pages[i:i + 3]], "blocks")["blocks"]:
            if not isinstance(b, dict):
                continue
            if b.get("b") == "table":
                rows = [[str(c) if c is not None else "" for c in r] for r in b.get("rows") or [] if isinstance(r, list) and r]
                if rows:
                    head = b.get("head") if isinstance(b.get("head"), int) else 1
                    out.append(_span(_grid(rows, max(0, min(head, len(rows))), _hex(b.get("fill"), "#D9E2F3"), 10.5, "#222222", _hex(b.get("head_color")))))
                continue
            t = str(b.get("text") or "").strip()
            if not t:
                continue
            try:
                rel = min(3.0, max(.6, float(b.get("rel") or 1)))
            except (TypeError, ValueError):
                rel = 1.0
            kind = b.get("b") if b.get("b") in ("title", "h", "p", "li") else "p"
            lv = b.get("level") if isinstance(b.get("level"), int) else 1
            m = BULLET.match(t) if kind == "li" else None
            out.append({"b": kind, "level": max(1, min(4, lv)), "text": t[m.end():] if m else t, "align": b.get("align") if b.get("align") in ("center", "right") else "left", "bold": bool(b.get("bold")), "color": _hex(b.get("color"), "#222222"), "size": round(11 * rel * 2) / 2, "box": (0, 0, 0, 0)})
    if not out:
        raise AnyError("图里没有认出文字")
    return word([{"blocks": out, "body": 11, "plain": "#222222"}])


def _span(t: dict) -> dict:
    """A title row with words only in its first cell runs over the whole table."""
    for r in range(t["rows"]):
        row = [c for c in t["cells"] if c["r"] == r]
        if t["cols"] > 1 and row and row[0]["lines"] and not any(c["lines"] for c in row[1:]) and row[0]["fill"]:
            row[0].update(c2=t["cols"] - 1, box=(row[0]["box"][0], row[0]["box"][1], row[-1]["box"][2], row[-1]["box"][3]))
            t["cells"] = [c for c in t["cells"] if c["r"] != r or c is row[0]]
    return t


def _read_book(pngs: list[bytes], see, name: str) -> bytes:
    if not see:
        raise AnyError("把图片里的表格重做成 Excel，要先连上能看图的模型。也可以直接放 Excel 或 CSV")
    out = []
    for p in pngs:
        for s in _json(see, TABLE, [p], "sheets")["sheets"]:
            rows = [[str(c) if c is not None else "" for c in r] for r in (s.get("rows") if isinstance(s, dict) else None) or [] if isinstance(r, list) and r][:400]
            if not rows:
                continue
            R, C = len(rows), max(len(r) for r in rows)
            ints = lambda x, n: isinstance(x, list) and len(x) >= n and all(isinstance(v, int) for v in x[:n]) and 0 <= x[0] < R and 0 <= x[1] < C          # noqa: E731
            head = s.get("head") if isinstance(s.get("head"), int) and 0 <= s["head"] < R else 0
            looks = {(i, c): {"bold": i <= head, "color": "222222", "size": 10.5} for i in range(R) for c in range(C)}
            for key, to in (("fills", "fill"), ("colors", "color")):
                for x in s.get(key) or []:
                    if ints(x, 2) and len(x) > 2 and _hex(x[2]):
                        looks[x[0], x[1]][to] = x[2].lstrip("#").upper()
            for x in s.get("bold") or []:
                if ints(x, 2):
                    looks[x[0], x[1]]["bold"] = True
            taken, merges = set(), []
            for x in s.get("merges") or []:
                if ints(x, 4) and x[0] <= x[2] < R and x[1] <= x[3] < C and (x[0], x[1]) != (x[2], x[3]):
                    area = {(i, j) for i in range(x[0], x[2] + 1) for j in range(x[1], x[3] + 1)}
                    if not area & taken:
                        taken |= area
                        if x[0] < head and x[3] - x[1] >= C - 1:                # the title over the table
                            looks[x[0], x[1]]["size"] = 14
                        merges.append(tuple(x[:4]))
            end = next((r for r in range(head + 1, R) if not any(c.strip() for c in rows[r])), R)
            if head + 1 < end:
                for (i, c), v in looks.items():
                    if (i < head or i >= end) and not v.get("fill"):
                        v.update(free=True, align="center" if i < head and any(m[0] == i and m[1] == c and m[3] - m[1] >= C - 1 for m in merges) else None)
            ws = [float(v) for v in s.get("widths") or [] if isinstance(v, (int, float))]
            out.append({"name": str(s.get("name") or name)[:31], "rows": rows, "head": head, "looks": looks, "merges": merges, "widths": [max(5, min(60, v)) for v in ws] if len(ws) == C else None})
    if not out:
        raise AnyError("图里没有认出表格")
    seen: set = set()
    for i, s in enumerate(out):
        while s["name"].lower() in seen:
            s["name"] = f"{s['name'][:27]} {i + 1}"
        seen.add(s["name"].lower())
    return _write_book(out)


# ------------------------------------------------------------------ PowerPoint

CHART = """Find every drawing on this slide whose SHAPE shows data: columns, bars, lines, areas, pies, rings, waterfall (floating bars of a bridge), combination (bars plus a line), and small trend lines inside cards. Icons, arrows, timelines, tables, photos and process drawings are not such drawings. JSON only:
{"charts": [{"box": [x0, y0, x1, y1], "kind": "column|stacked|hbar|line|area|donut|spark|waterfall|combo", "unit": "", "categories": ["label"], "series": [{"name": "", "color": "#RRGGBB", "values": [1.0], "type": "line"}]}],
"diagrams": [{"box": [x0, y0, x1, y1]}]}
"diagrams": one entry for each drawing of a relation with labels on or beside it, whose number of parts is fixed by the drawing: a ring, a funnel, a pyramid, a Venn picture, a flow with arrows, a tree. Its box takes in all its labels. Cards, tiles, tables, lists and rows are no diagrams.
"box" in fractions of the picture (0 to 1, from the top left): the plot with its axis labels, value labels and legend, without the heading over it. "spark" is a small trend line or bar without labels: its box only. Read values off the labels, else estimate them. Every series has one value per category. {"charts": []} when there is none."""


def _drawn(page) -> list[dict]:
    """Charts of a page found without a model: columns or bars that start on one line, and drawn curves. Boxes in points."""
    import ctypes
    raw, H = pdfread.raw, pdfread.page_size(page)[1]
    W = pdfread.page_size(page)[0]
    across, down, boxes = _rules(page)
    tone, fills = dict(boxes), [f for f, _ in boxes if (f[2] - f[0]) * (f[3] - f[1]) < W * H * .2]
    out, used = [], set()
    for lo, hi, a, b, kind in ((3, 1, 0, 2, "column"), (0, 2, 1, 3, "hbar")):
        groups: dict = {}
        for f in fills:
            groups.setdefault((round(f[lo] / 2), round((f[b] - f[a]) / 2)), []).append(f)
        for g in groups.values():
            size = [abs(f[lo] - f[hi]) for f in g]
            g.sort(key=lambda f: f[a])
            step = [q[a] - p[a] for p, q in zip(g, g[1:])]
            if len(g) >= 3 and len({round(v / 3) for v in size}) >= 2 and not used & set(g) and max(step) - min(step) < max(3, .15 * max(step)) and min(step) > (g[0][b] - g[0][a]) * 1.02:        # evenly set and apart: houses in a drawing are not
                used |= set(g)
                out.append({"kind": kind, "box": [min(f[0] for f in g), min(f[1] for f in g), max(f[2] for f in g), max(f[3] for f in g)], "bars": g, "values": [round(abs(f[lo] - f[hi]) / max(size) * 100, 1) for f in g], "color": collections.Counter(tone[f] for f in g).most_common(1)[0][0]})
                foot = [x for x in (across if kind == "column" else down) if abs(x[0] - g[0][lo]) < 3 and x[1] <= g[0][a] + 2 and x[2] >= g[-1][b] - 2]
                if foot:                                # the axis goes with its bars
                    out[-1]["axis"] = (min(x[1] for x in foot), max(x[2] for x in foot))
    rest = [f for f in fills if f not in used]
    widths = {}
    for f in rest:                                      # waterfall: even columns whose bottoms do not share a line
        widths.setdefault(round((f[2] - f[0]) / 2), []).append(f)
    for g in widths.values():
        g.sort(key=lambda f: f[0])
        step = [q[0] - p[0] for p, q in zip(g, g[1:])]
        bottoms = [f[3] for f in g]
        if len(g) >= 4 and step and max(step) - min(step) < max(3, .2 * max(step)) and max(bottoms) - min(bottoms) > 8:
            used |= set(g)
            out.append({"kind": "waterfall", "box": [min(f[0] for f in g), min(f[1] for f in g), max(f[2] for f in g), max(f[3] for f in g)],
                        "bars": g, "values": [round(f[3] - f[1], 1) for f in g], "color": collections.Counter(tone[f] for f in g).most_common(1)[0][0]})
    for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        n = raw.FPDFPath_CountSegments(o.raw)
        if n < 5:
            continue
        x, y, pts = ctypes.c_float(), ctypes.c_float(), []
        for k in range(min(n, 400)):
            s = raw.FPDFPath_GetPathSegment(o.raw, k)
            if raw.FPDFPathSegment_GetType(s) == raw.FPDF_SEGMENT_BEZIERTO:
                break
            raw.FPDFPathSegment_GetPoint(s, x, y)
            pts.append((x.value, y.value))
        box = _place(o, H)
        if len(pts) == n and box[2] - box[0] > W * .03 and box[3] - box[1] > 3 and all(q[0] > p[0] for p, q in zip(pts[:n // 2], pts[1:n // 2])) and len({round(p[1], 1) for p in pts}) > 2:
            out.append({"kind": "spark" if box[2] - box[0] < W * .2 else "line", "box": list(box), "values": [p[1] for p in pts]})
    return out


def _charts(p: dict, see) -> tuple[list[dict], bool]:
    """(charts of a slide in points, was the page looked at by a model that can see)."""
    W, H = p["size"]
    found, seen = [dict(c) for c in p.get("drawn") or []], False
    if see:
        try:
            got = _json(see, CHART, [p["png"]], "charts")
            for c in [*got["charts"], *({"box": d["box"], "kind": "diagram"} for d in got.get("diagrams") or [] if isinstance(d, dict))]:
                b = [float(v) for v in c["box"]]
                if len(b) != 4 or not (0 <= b[0] < b[2] <= 1.02 and 0 <= b[1] < b[3] <= 1.02) or (b[2] - b[0]) * (b[3] - b[1]) > .75:
                    continue
                c["box"] = [b[0] * W, b[1] * H, b[2] * W, b[3] * H]
                if c.get("kind") == "diagram" and any(_over(c["box"], d["box"]) > .3 or _over(d["box"], c["box"]) > .3 for d in found):
                    continue
                for d in list(found):                    # what was measured lies inside what was seen: its edges are exact
                    if _over(d["box"], c["box"]) > .3:
                        c["box"] = [min(c["box"][0], d["box"][0]), min(c["box"][1], d["box"][1]), max(c["box"][2], d["box"][2]), max(c["box"][3], d["box"][3])]
                        found.remove(d)
                found.append(c)
            found = _combo_merge(found)
            seen = True
        except (AnyError, TypeError, ValueError, KeyError):
            pass
    from . import same_see as V
    if not seen:
        extra = V.bar_groups_from_fills(_fills_of(p), p["size"][0], p["size"][1])
        for g in extra:
            if not any(_over(g["box"], c["box"]) > 0.4 for c in found):
                found.append(g)
        st = p.get("local")
        if st is None:
            try:
                st = V.page(p["png"], p["size"], lines=p.get("lines") or [], fills=_fills_of(p), photos=p.get("photos"))
                p["local"] = st
            except Exception:
                st = {}
        for c in st.get("charts") or []:
            if not any(_over(c["box"], x["box"]) > 0.4 for x in found):
                found.append(c)
        found = _combo_merge(found)
    return found, seen


def _fills_of(p: dict) -> list:
    out = []
    for f in p.get("fills") or []:
        if isinstance(f, dict):
            b, c = f.get("box"), f.get("fill")
        elif isinstance(f, (list, tuple)) and len(f) == 2:
            b, c = f[0], f[1]
        else:
            continue
        if b and len(b) == 4:
            out.append((tuple(b), c))
    return out


def _combo_merge(found: list[dict]) -> list[dict]:
    """A column chart and a line on the same plot become one combo chart."""
    cols = [c for c in found if c.get("kind") in ("column", "stacked")]
    lines = [c for c in found if c.get("kind") in ("line", "area")]
    used = set()
    out = []
    for c in cols:
        partner = next((ln for ln in lines if id(ln) not in used and _over(ln["box"], c["box"]) > 0.25), None)
        if partner:
            used.add(id(partner))
            series = list(c.get("series") or [])
            if partner.get("series"):
                series += [{**s, "type": "line"} for s in partner["series"]]
            out.append({**c, "kind": "combo", "series": series,
                        "box": [min(c["box"][0], partner["box"][0]), min(c["box"][1], partner["box"][1]),
                                max(c["box"][2], partner["box"][2]), max(c["box"][3], partner["box"][3])]})
        else:
            out.append(c)
    out += [c for c in found if c not in cols and id(c) not in used]
    return out


def _over(a, b) -> float:
    """The share of a that lies in b."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h / max(1e-6, (a[2] - a[0]) * (a[3] - a[1])) if w > 0 and h > 0 else 0.0


def _native(c: dict, lines: list[dict]) -> dict | None:
    """A chart block from what was seen or measured; None for a drawing that is only taken off."""
    from . import same_see as V
    kind = c.get("kind")
    if kind in ("spark", "diagram", None):
        return None
    cats, series = [str(x)[:30] for x in c.get("categories") or []], []
    for x in c.get("series") or []:
        v = [float(q) if isinstance(q, (int, float)) and not isinstance(q, bool) else None for q in (x.get("values") or [])] if isinstance(x, dict) else []
        if cats and len(v) == len(cats) and any(q is not None for q in v):
            row = {"name": str(x.get("name") or "")[:30], "values": [q or 0 for q in v]}
            if x.get("type") == "line":
                row["type"] = "line"
            series.append(row)
    if not series and c.get("bars"):
        across = kind in ("column", "waterfall", "combo")
        bars = c["bars"]
        def _box(f):
            return f["box"] if isinstance(f, dict) and "box" in f else f
        said = [next((v for x in lines if isinstance(v := _cell(x["text"])[0], (int, float))
                      and x["box"][0] - 6 <= (_box(f)[0] + _box(f)[2]) / 2 <= x["box"][2] + 6
                      and x["box"][3] <= _box(f)[1] + 4), None) for f in bars] if across else [None]
        if not said or None in said:
            return None
        cats = []
        for n, f in enumerate(bars, 1):
            b = _box(f)
            mid = (b[0] + b[2]) / 2 if across else (b[1] + b[3]) / 2
            near = [x for x in lines if not re.match(r"^-?\d", str(x.get("text") or ""))
                    and (x["box"][0] - 4 <= mid <= x["box"][2] + 4 and 0 <= x["box"][1] - b[3] < 30 if across
                         else x["box"][1] - 4 <= mid <= x["box"][3] + 4 and 0 <= b[0] - x["box"][2] < 160)]
            if not near:
                return None
            cats.append(near[0]["text"][:30])
        unnamed = sum(t == str(n) or t == chr(64 + n) for n, t in enumerate(cats, 1)) > len(cats) / 2
        if unnamed:
            return None
        series = [{"name": "", "values": said}]
        c = {**c, "printed": True, "confidence": 1.0}
    if not series and kind == "line" and c.get("printed") and c.get("values"):
        v = c["values"][:24]
        cats, series = [str(i) for i in range(1, len(v) + 1)], [{"name": "", "values": list(v)}]
    if series and _series_short(c.get("box") or [0, 0, 0, 0], series[0].get("values") or [], lines):
        return None
    tone = [_hex(x.get("color")) for x in c.get("series") or [] if isinstance(x, dict)] or [_hex(c.get("color"))]
    for x, t in zip(series, tone):
        if t:
            x["color"] = t
    return V.native_chart({**c, "kind": kind, "categories": cats, "series": series,
                          "printed": bool(c.get("printed")), "confidence": float(c.get("confidence") or (1.0 if c.get("printed") else 0))})


def _series_short(box: list, values: list, lines: list[dict]) -> bool:
    """True when axis labels or bar values outnumber the series. Legends, titles and sources are ignored."""
    n = len(values or [])
    if n < 1 or not box or len(box) < 4:
        return False
    a, b, c, d = box[:4]
    cats, nums = [], []
    for x in lines or []:
        t = str(x.get("text") or "").strip()
        if not t:
            continue
        bx = x.get("box") or [0, 0, 0, 0]
        if bx[2] < a - 2:
            continue
        raw = t.replace(",", "").rstrip("%")
        in_plot = bx[0] < c + 4 and bx[1] < d + 4 and bx[2] > a and bx[3] > b
        on_axis = d - 4 <= bx[1] <= d + 48 and bx[0] < c + 8 and (bx[2] - bx[0]) < (c - a) * 0.4
        if re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
            v = float(raw)
            if 1900 <= v <= 2100 and v == int(v):
                continue
            if in_plot:
                nums.append(raw)
            elif on_axis:
                cats.append(raw)
        elif on_axis and re.search(r"[A-Za-z\u3400-\u9fff]", t) and len(t) <= 16:
            cats.append(t)
    return len(set(nums)) >= n + 2 or len(cats) >= n + 2


def _slide_of(page, lines: list[dict]) -> dict:
    """A page of a wide PDF: its picture, its lines, its photos, and the page without them as the background."""
    size, png = pdfread.page_size(page), pdfread.render_png(page, width=1920)
    _across, _down, fills = _rules(page)
    p = {"png": png, "size": size, "digital": sum(len(x["text"]) for x in lines) >= 12, "lines": lines, "photos": [], "drawn": _drawn(page), "fills": fills}
    if not p["digital"]:
        return p
    raw, H = pdfread.raw, size[1]
    for o in list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=1)):
        box = pdfread._top_box(o, H)
        area = (box[2] - box[0]) * (box[3] - box[1]) / (size[0] * size[1])
        if not .01 < area < .6:
            continue
        try:
            b = io.BytesIO()
            o.get_bitmap().to_pil().convert("RGB").save(b, "PNG")
            page.remove_obj(o)
            p["photos"].append({"png": b.getvalue(), "box": box})
        except Exception:
            continue
    pdfread.remove_text(page)
    page.gen_content()
    p["ground"] = pdfread.render_png(page, width=1920)
    deep = [{"runs": [r for r in x["runs"] if r["deep"]]} for x in lines]
    if any(x["runs"] for x in deep):                    # words inside a group cannot be taken off the page: they are painted over
        p["ground"] = _wipe(p["ground"], deep, size[0])
    return p


def _blocks(lines: list[dict]) -> list[dict]:
    """Lines close under each other in one look are one text box."""
    out: list[dict] = []
    for x in lines:
        a, b, c, d = x["box"]
        for q in reversed(out[-12:]):
            e, f, g, h = q["box"]
            if -.3 * x["size"] <= b - h < .9 * x["size"] and a < g and c > e and .87 <= x["size"] / q["size"] <= 1.15 and x["color"] == q["color"] and x["bold"] == q["bold"] and (abs(a - e) < x["size"] * 1.6 or abs((a + c) - (e + g)) < x["size"] * 1.6):
                q["text"] += "\n" + x["text"]
                q["box"] = [min(a, e), f, max(c, g), d]
                q["mid"] &= abs((a + c) - (e + g)) < 4
                q["edge"] &= abs(a - e) < 3
                break
        else:
            out.append({**{k: x[k] for k in ("text", "size", "color", "bold")}, "box": list(x["box"]), "mid": True, "edge": True})
    return out


def _measured(p: dict, base: Path, n: int, see=None) -> tuple[dict, int, bool]:
    """The slide as it stands on the page: every line a text box in its place, photos as pictures, charts native, the rest one background.
    Old bars never stay behind new figures: a drawing of data is cut out of the background, rebuilt or not. (slide, charts, was it seen)"""
    W, H = p["size"]
    if p["digital"]:
        lines = p.get("lines") or []
    else:
        try:
            lines = _ocr_lines(p["png"], W)
        except AnyError:
            lines = p.get("lines") or []
    try:
        from . import same_see as V
        st = V.page(p["png"], p["size"], lines=lines, fills=_fills_of(p) or None, photos=p.get("photos"))
        p["local"] = st
        if not p.get("fills"):
            p["fills"] = [(tuple(r["box"]), r.get("fill") or "#EEEEEE") for r in st.get("regions") or []]
    except Exception:
        p.setdefault("local", None)
    ground = p.get("ground") or _wipe(p["png"], lines, W)
    charts, seen = _charts(p, see)
    charts = [c for c in charts if c.get("series") or c["kind"] == "spark" or not c.get("bars") or _native(dict(c), lines)]        # measured bars without names: a drawing, it stays
    natives = []
    for c in charts:
        b = c["box"]
        if c.get("bars") and not c.get("series"):       # its labels go with it
            x = c.get("axis") or (b[0], b[2])
            b = [min(b[0], x[0]) - 4, b[1] - 16, max(b[2], x[1]) + 4, b[3] + 24] if c["kind"] == "column" else [b[0] - 4, b[1] - 4, b[2] + 40, b[3] + 4]
        c["box"] = [max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3])]
        natives.append((c["box"], _native(c, lines)))
    cut, leftover_photos = [], []
    from . import same_see as V
    for q in p.get("photos") or []:
        drawn = V.chart_from_crop(q["png"]) if q.get("png") else None
        ch = V.native_chart({**drawn, "box": q["box"]}) if drawn else None
        if ch:
            natives.append((q["box"], ch))
        else:
            leftover_photos.append(q)
    if any(c["kind"] == "diagram" for c in charts):     # a place for a drawing: the new matter gets its own, with as many parts as it has
        from PIL import Image
        full = Image.open(io.BytesIO(p["png"])).convert("RGB")
        k = full.width / W
        for c in charts:
            if c["kind"] == "diagram":
                b, o = c["box"], io.BytesIO()
                full.crop((int(b[0] * k), int(b[1] * k), int(b[2] * k), int(b[3] * k))).save(o, "PNG")
                cut.append({"png": o.getvalue(), "box": b})
                leftover_photos = [q for q in leftover_photos if _over(q["box"], b) <= .6]
    wipe = [b for b, x in natives if x] + [c["box"] for c in cut]
    if wipe:
        ground = _wipe(ground, [{"runs": [{"box": [b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2]} for b in wipe]}], W)
        lines = [x for x in lines if not any(_over(x["box"], b) > .6 for b in wipe)]
    (base / f"g{n}.png").write_bytes(ground)
    boxes = []
    for i, q in enumerate([*leftover_photos, *cut]):
        (base / f"g{n}-{i}.png").write_bytes(q["png"])
        a, b, c, d = q["box"]
        boxes.append({"x": a / W, "y": b / H, "w": (c - a) / W, "h": (d - b) / H, "image": {"src": f"g{n}-{i}.png", "licence": "own"}})
    for f, col in p.get("fills") or []:                 # native cards instead of one flattened ground, where the fill is a rectangle
        if (f[2] - f[0]) * (f[3] - f[1]) < W * H * .012 or (f[2] - f[0]) * (f[3] - f[1]) > W * H * .55:
            continue
        if any(_over(f, b) > .4 for b, x in natives if x) or any(_over(f, q["box"]) > .4 for q in leftover_photos):
            continue
        boxes.append({"x": _in(f[0] / W), "y": _in(f[1] / H), "w": _in((f[2] - f[0]) / W), "h": _in((f[3] - f[1]) / H),
                      "shape": {"kind": "rect", "fill": col}})
    for b, x in natives:
        if x:
            boxes.append({"x": _in(b[0] / W), "y": _in(b[1] / H), "w": _in((b[2] - b[0]) / W), "h": _in((b[3] - b[1]) / H), "chart": x})
    texts = _blocks(lines)
    p["rooms"] = _rooms(ground, texts, W, H, 3 if p["digital"] else 9)
    top = max((q for q in texts if q["box"][1] < H * .4), key=lambda q: q["size"], default=None)
    for q in texts[:380]:
        a, b, c, d = q["box"]
        pad = q["size"] * .3
        mid = q["mid"] and not q["edge"] or "\n" not in q["text"] and abs((a + c) / 2 - W / 2) < 6
        rows, t = q["text"].split("\n"), ""
        far = max(map(len, rows))
        for m, x in enumerate(rows):                    # a wrapped line goes on; a short line over it, a bullet and a number stand alone
            on = m and len(rows[m - 1]) >= max(16, .75 * far) and not BULLET.match(x) and not NUMBER.match(x)
            t += ("" if not m else "\n" if not on else "" if re.search(r"[\u3000-\u9fff]$", rows[m - 1]) else " ") + x
        edge = not mid and "\n" not in t and c > W * .9 and a > W * .55         # it hangs on the right margin: a longer line grows to the left
        if edge:
            near = max((o["box"][2] for o in texts if o is not q and o["box"][2] <= a and min(d, o["box"][3]) - max(b, o["box"][1]) > 2), default=0)
            a = max(near + q["size"], W * .5, a - (c - a) * 1.5)
        boxes.append({"x": _in((a - pad) / W), "y": _in((b - pad / 2) / H), "w": min(1.0, (c - a + 2.4 * pad) / W), "h": min(1.0, (d - b + pad) / H), "text": t, "size": max(8, min(400, round(q["size"] * 1920 / W, 1))),
                      "bold": bool(q["bold"]), "color": q["color"], "align": "center" if mid else "right" if edge else "left", "role": "title" if q is top else "body", "wrap": "\n" in q["text"]})
    return {"layout": "canvas", "title": (top or {"text": f"{n}"})["text"].replace("\n", " ")[:120], "original": True, "image": {"src": f"g{n}.png", "licence": "own", "fit": "fill"}, "boxes": boxes or [{"x": .05, "y": .05, "w": .5, "h": .1, "text": " ", "size": 24}]}, sum(bool(x) for _, x in natives), seen


def _rooms(ground: bytes, texts: list[dict], W: float, H: float, near: int) -> list[tuple]:
    """The plain area each text stands in, read off the empty page: from the text outwards until something is drawn."""
    import numpy as np
    from PIL import Image
    im = Image.open(io.BytesIO(ground)).convert("RGB")
    im = im.resize((960, max(1, round(960 * im.height / im.width))))
    a, k, out = np.asarray(im).astype(np.int16), 960 / W, []
    for q in texts:
        x0, y0, x1, y1 = (int(v * k) for v in q["box"])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(a.shape[1], x1 + 1), min(a.shape[0], y1 + 1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        tone = np.median(a[y0:y1, x0:x1].reshape(-1, 3), axis=0)
        same = np.abs(a - tone).max(axis=2) <= near
        cols, rows = same[y0:y1].mean(axis=0) > .99, None
        while x1 < a.shape[1] and cols[x1]:
            x1 += 1
        while x0 > 0 and cols[x0 - 1]:
            x0 -= 1
        rows = same[:, x0:x1].mean(axis=1) > .985
        while y1 < a.shape[0] and rows[y1]:
            y1 += 1
        while y0 > 0 and rows[y0 - 1]:
            y0 -= 1
        room = (round((x0 + 2) / k, 1), round((y0 + 1) / k, 1), round((x1 - 2) / k, 1), round((y1 - 1) / k, 1), "#%02X%02X%02X" % tuple(int(v) for v in tone))
        if .002 < (room[2] - room[0]) * (room[3] - room[1]) / (W * H) < .5 and not any(all(abs(u - v) < 6 for u, v in zip(room[:4], o[:4])) for o in out):
            out.append(room)
    return out[:80]


def _hint(blob: bytes, pages: list[dict]) -> bytes:
    """The plain areas as shapes nobody sees (1% of their own colour), right over the background: whoever fills the page knows how far a card goes."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn
    prs = Presentation(io.BytesIO(blob))
    for sl, p in zip(prs.slides, pages):
        kx, ky = prs.slide_width / p["size"][0], prs.slide_height / p["size"][1]
        for x0, y0, x1, y1, tone in p.get("rooms") or []:
            q = sl.shapes.add_shape(1, int(x0 * kx), int(y0 * ky), int((x1 - x0) * kx), int((y1 - y0) * ky))
            q.name = "area"
            q.fill.solid()
            q.fill.fore_color.rgb = RGBColor.from_string(tone[1:])
            q.fill._xPr.find(qn("a:solidFill"))[0].append(q._element.makeelement(qn("a:alpha"), {"val": "1000"}))
            q.line.fill.background()
            if (st := q._element.find(qn("p:style"))) is not None:
                q._element.remove(st)
            tree = sl.shapes._spTree
            first = next((k for k, c in enumerate(tree) if c.tag == qn("p:pic")), 1)
            tree.remove(q._element)
            tree.insert(first + 1, q._element)
    o = io.BytesIO()
    prs.save(o)
    return o.getvalue()


def _in(v: float) -> float:
    return round(max(0.0, min(1.0, v)), 4)


def _wipe(png: bytes, lines: list[dict], W: float) -> bytes:
    """The picture with its words painted over in the colour round them."""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(png)).convert("RGB")
    d, k = ImageDraw.Draw(im), im.width / W
    for ln in lines:
        for r in ln["runs"]:
            a, b, c, e = (v * k for v in r["box"])
            at = [int(max(0, a - 3)), int(max(0, b - 3)), int(min(im.width, c + 3)), int(min(im.height, e + 3))]
            if at[2] - at[0] < 2 or at[3] - at[1] < 2:
                continue
            tone = r.get("ground")
            if tone is None:
                cut = im.crop(at)
                edge = [cut.getpixel((x, y)) for x in range(cut.width) for y in (0, cut.height - 1)]
                tone = tuple(int(statistics.median(q[i] for q in edge)) for i in range(3))
            d.rectangle(at, fill=tuple(tone))
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue()


def _deck(pages: list[dict], log, see) -> tuple[bytes, str]:
    """Slides: measured page by page. from_image takes over only for a picture on a computer without a text reader."""
    from .. import engine
    from .deck_like import together
    same = len({round(w / h, 2) for w, h in (p["size"] for p in pages)}) == 1
    W, H = pages[0]["size"]
    drawn, flat, leftover = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        slots = [see if see and i < VISION_BUDGET else None for i in range(len(pages))]

        def one(i):
            p = pages[i]
            log(f"重做第 {i + 1} 页")
            try:
                got, charts, seen = _measured(p, base, i + 1, slots[i])
            except AnyError:
                got = _by_eye(p, base, i + 1, slots[i], log) if slots[i] else None
                if not got:
                    raise
                return got
            if charts:
                drawn.append(i + 1)
            local = p.get("local") or {}
            local_charts = local.get("charts") or []
            big_pic = any(q.get("kind") == "photo" for q in (local.get("pictures") or []))
            from . import same_see as V
            barish = bool(V.bar_groups_from_fills(_fills_of(p), p["size"][0], p["size"][1]))
            if not seen and not charts and (local_charts or big_pic or barish):
                leftover.append(i + 1)
            elif not seen and not p.get("digital"):
                flat.append(i + 1)
            return got
        slides = together(one, list(range(len(pages))))
        spec = {"kind": "deck", "meta": {"title": slides[0]["title"][:80] or "sample", "lang": "zh"}, "style": {"pack": "consult"}, "slides": slides}
        if same and abs(W / H - 16 / 9) > .02:
            spec["meta"]["slide_size"] = {"w": 12192000, "h": round(12192000 * H / W)}
        try:
            out = engine.render(spec, formats=("pptx",), base_dir=base)["files"]["deck.pptx"]
            out = _hint(out, pages)
        except Exception as e:
            raise AnyError(f"这份样例没能重做成胶片（{type(e).__name__}: {str(e)[:160]}）") from None
    how = ""
    if drawn:
        how += f"。第 {'、'.join(map(str, sorted(drawn)))} 页的图表重做成了能改数字的图表"
    if leftover:
        how += "。没有能看图的模型，如果样例里有图表，它还留在底图里，请检查"
    elif flat:
        how += "。没有能看图的模型，观感核对已跳过"
    return out, how


def _by_eye(p: dict, base: Path, n: int, see, log) -> dict | None:
    """One page through from_image. Its boxes are fractions of a 16:9 frame: they are put back on the page's own shape."""
    from . import from_image
    f = base / f"eye{n}" / "page.png"
    f.parent.mkdir()
    f.write_bytes(p["png"])

    def ask(text: str, img: Path) -> str:
        from . import same_see as V
        try:
            extra = V.prompt_of(V.page(p["png"], p["size"]))
            text = extra + "\n\n" + text
        except Exception:
            pass
        return see(text, [img.read_bytes()], 16000)
    ask.reads_files, ask.label = False, "see"
    try:
        r = from_image.convert(f, f.parent / "out", 2, ask, None, lambda t: log(f"第 {n} 页：{t}"))
    except Exception:
        return None
    s = r["spec"]["slides"][0]
    if s.get("layout") != "canvas" or (r.get("score") or 0) < 55:
        return None
    ratio, k = p["size"][0] / p["size"][1], 16 / 9
    for b in s.get("boxes") or []:
        if isinstance(b.get("image"), dict) and not str(b["image"].get("src", "")).startswith("data:"):
            b["image"]["src"] = f"eye{n}/{b['image']['src']}"
        x, y, w, h = (float(b.get(q) or 0) for q in "xywh")
        if ratio < k - .02:                             # bars left and right were added
            x, w = (x - (1 - ratio / k) / 2) * k / ratio, w * k / ratio
            if b.get("size"):
                b["size"] = min(400, round(float(b["size"]) * k / ratio, 1))
        elif ratio > k + .02:                           # bars above and below
            y, h = (y - (1 - k / ratio) / 2) * ratio / k, h * ratio / k
        b.update(x=_in(x), y=_in(y), w=_in(w), h=_in(h))
    s["original"] = True
    s.pop("notes", None)
    return s
