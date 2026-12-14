"""Reference slides: decks or pages the new deck should look and flow like ("copy mode").

A reference is stored next to the project, never in the repo. PDF pages and images are read as
pictures; a PPTX gives its structure (titles, words, charts, tables per slide) and, on Windows with
PowerPoint installed, pictures of its slides. The understanding call looks at both and returns the
slide types, chart kinds, density and colours to mirror. Logos and wordmarks are never copied: the
deck takes structure and palette, not artwork.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 60 * 1024 * 1024
MAX_PAGES = 16          # pages rendered and kept per reference
MODEL_PAGES = 8         # pages sent to the model per call, across all references
KINDS = {".pptx": "pptx", ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image"}


class RefError(ValueError):
    pass


def kind_of(filename: str) -> str | None:
    return KINDS.get(Path(filename).suffix.lower())


def add(root: Path, filename: str, blob: bytes) -> dict:
    kind = kind_of(filename)
    if not kind:
        raise RefError(f"{filename}: reference slides are PPTX, PDF, PNG or JPG")
    if len(blob) > MAX_BYTES:
        raise RefError(f"{filename}: {len(blob) / 1e6:.0f} MB; the limit is {MAX_BYTES // 1_000_000} MB")
    rid = secrets.token_hex(5)
    d = root / rid
    (d / "pages").mkdir(parents=True, exist_ok=True)
    src = d / f"source{Path(filename).suffix.lower()}"
    src.write_bytes(blob)
    meta = {"id": rid, "name": Path(filename).name[:120], "kind": kind, "facts": [], "pages": 0, "note": ""}
    try:
        if kind == "pdf":
            meta["pages"], meta["facts"] = _pdf(src, d / "pages")
        elif kind == "image":
            meta["pages"] = _image(blob, d / "pages" / "01.png")
            meta["facts"] = [{"n": 1}]
        else:
            meta["facts"] = facts_pptx(src)
            meta["pages"] = render_pptx(src, d / "pages", min(MAX_PAGES, len(meta["facts"])))
            if not meta["pages"]:
                meta["note"] = "structure only: slide pictures need PowerPoint or LibreOffice, or upload the deck as PDF"
    except RefError:
        raise
    except Exception as e:  # a broken file should not take the project down
        raise RefError(f"{filename}: could not read ({type(e).__name__})") from None
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def _pdf(src: Path, out: Path) -> tuple[int, list[dict]]:
    from .. import pdfread
    facts, n = [], 0
    with pdfread.open_pdf(src) as doc:
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                break
            pdfread.save_png(page, out / f"{i + 1:02d}.png", width=1280)
            text = pdfread.page_text(page)
            first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            facts.append({"n": i + 1, "title": first[:120], "words": len(re.findall(r"\w+", text)),
                          "images": pdfread.count_objects(page, "image")})
            n += 1
    return n, facts


def _image(blob: bytes, out: Path) -> int:
    from PIL import Image
    im = Image.open(io.BytesIO(blob)).convert("RGB")
    if im.width > 1600:
        im = im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS)
    im.save(out, "PNG", optimize=True)
    return 1


CHART_NAMES = {"COLUMN": "column", "BAR": "bar", "LINE": "line", "PIE": "pie", "DOUGHNUT": "donut", "AREA": "area",
               "XY_SCATTER": "scatter", "BUBBLE": "bubble", "RADAR": "radar"}


def facts_pptx(src: Path) -> list[dict]:
    """Per slide: title, word count, charts by kind, tables by size, pictures, shapes, layout name."""
    from pptx import Presentation
    from pptx.util import Emu  # noqa: F401  (keeps the import cheap to fail on a missing package)
    prs = Presentation(str(src))
    out = []
    for i, slide in enumerate(prs.slides):
        words, charts, tables, pics, groups = 0, [], [], 0, 0
        title = ""
        for sh in _walk(slide.shapes):
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                t = sh.text_frame.text or ""
                words += len(re.findall(r"\w+", t))
                if not title and sh == getattr(slide.shapes, "title", None):
                    title = t.strip()
            if getattr(sh, "has_chart", False) and sh.has_chart:
                ct = str(sh.chart.chart_type).split(".")[-1].split(" ")[0]
                charts.append(next((v for k, v in CHART_NAMES.items() if ct.startswith(k)), ct.lower()))
            if getattr(sh, "has_table", False) and sh.has_table:
                tables.append(f"{len(sh.table.rows)}x{len(sh.table.columns)}")
            if sh.shape_type == 13:  # picture
                pics += 1
            if sh.shape_type == 6:   # group
                groups += 1
        if not title:
            title = next((sh.text_frame.text.strip() for sh in slide.shapes
                          if getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip()), "")
        out.append({"n": i + 1, "title": title[:160], "words": words, "charts": charts, "tables": tables, "pictures": pics,
                    "shapes": len(slide.shapes), "groups": groups, "layout": slide.slide_layout.name[:60]})
    return out


def _walk(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == 6 and hasattr(sh, "shapes"):
            yield from _walk(sh.shapes)


PS = r"""
$ErrorActionPreference = 'Stop'
$src = '{src}'; $out = '{out}'; $limit = {limit}
$ppt = New-Object -ComObject PowerPoint.Application
$before = $ppt.Presentations.Count
$p = $ppt.Presentations.Open($src, $true, $false, $false)
$w = 1280; $h = [int](1280 * $p.PageSetup.SlideHeight / $p.PageSetup.SlideWidth)
$i = 0
foreach ($s in $p.Slides) {{ $i++; if ($i -gt $limit) {{ break }}; $s.Export((Join-Path $out ('{{0:D2}}.png' -f $i)), 'PNG', $w, $h) }}
$p.Close()
if ($before -eq 0) {{ $ppt.Quit() }}
"""


def render_pptx(src: Path, out: Path, limit: int) -> int:
    """Pictures of the first slides: PowerPoint on Windows, else LibreOffice (any OS). 0 when neither is there."""
    if os.environ.get("DECK_STUDIO_PPT_RENDER", "1") == "0" or limit <= 0:
        return 0
    n = _powerpoint(src, out, limit) if sys.platform == "win32" else 0
    return n or render_libreoffice(src, out, limit)


SOFFICE = ("soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe",
           "/Applications/LibreOffice.app/Contents/MacOS/soffice")


def soffice() -> str | None:
    import shutil
    for c in SOFFICE:
        p = shutil.which(c) or (c if Path(c).is_file() else None)
        if p:
            return p
    return None


def render_libreoffice(src: Path, out: Path, limit: int, width: int = 1280) -> int:
    """PPTX -> PDF through a headless LibreOffice (its own profile, so a running copy is not disturbed) ->
    PNG per slide. Fonts the deck names but this computer lacks are substituted, so it is a close picture,
    not PowerPoint's own."""
    import tempfile
    exe = soffice()
    if not exe or limit <= 0:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        prof = (t / "profile").resolve().as_uri()
        try:
            subprocess.run([exe, f"-env:UserInstallation={prof}", "--headless", "--norestore", "--convert-to", "pdf",
                            "--outdir", str(t), str(src)], capture_output=True, timeout=300, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return 0
        pdf = next(t.glob("*.pdf"), None)
        if not pdf:
            return 0
        from .. import pdfread
        return pdfread.save_pages(pdf, out, width=width, limit=limit)


def _powerpoint(src: Path, out: Path, limit: int) -> int:
    q = lambda p: str(p.resolve()).replace("'", "''")
    script = PS.format(src=q(src), out=q(out), limit=int(limit))
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                       capture_output=True, timeout=240, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return len(list(out.glob("*.png")))


def load(root: Path, rid: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{10}", rid or ""):
        return None
    f = root / rid / "meta.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def page_path(root: Path, rid: str, n: int) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{10}", rid or ""):
        return None
    p = root / rid / "pages" / f"{int(n):02d}.png"
    return p if p.is_file() else None


def facts_text(meta: dict) -> str:
    rows = []
    for f in meta.get("facts") or []:
        bits = [f"words {f.get('words', 0)}"]
        if f.get("charts"):
            bits.append("charts " + ", ".join(f["charts"]))
        if f.get("tables"):
            bits.append("tables " + ", ".join(f["tables"]))
        if f.get("pictures"):
            bits.append(f"pictures {f['pictures']}")
        if f.get("groups"):
            bits.append(f"groups {f['groups']}")
        rows.append(f"  {f['n']}. {f.get('title', '')[:100]!r}: " + "; ".join(bits))
    head = f"Reference `{meta['name']}` ({meta['kind']}, {len(meta.get('facts') or [])} slides):\n"
    if meta.get("kind") == "kb":   # from the team Huawei-KB: masked facts, no pictures
        head = (f"Reference `{meta['name']}` from Huawei-KB (team library, masked text, no slide pictures; "
                f"{len(meta.get('facts') or [])} slides; work type {meta.get('work_type') or '?'}; score {meta.get('score') or '?'}):\n"
                f"  palette {', '.join(meta.get('palette') or []) or 'unknown'}; fonts {', '.join(meta.get('fonts') or []) or 'unknown'}; "
                f"aspect {meta.get('aspect') or '?'}; tone {meta.get('tone') or '?'}\n")
        rows = [r + (f"; says: {f['meaning']!r}" if f.get("meaning") else "") for r, f in zip(rows, meta.get("facts") or [])]
    return head + "\n".join(rows[:40])


def model_blocks(root: Path, metas: list[dict], budget: int = MODEL_PAGES) -> list[dict]:
    """Content blocks for the model: each reference's facts, then up to `budget` slide pictures spread
    across the references (first pages and evenly spaced ones)."""
    from PIL import Image
    blocks: list[dict] = []
    per = max(1, budget // max(len(metas), 1))
    for meta in metas:
        blocks.append({"type": "text", "text": facts_text(meta)})
        n = int(meta.get("pages") or 0)
        if not n:
            continue
        idx = sorted({round(i * (n - 1) / max(per - 1, 1)) + 1 for i in range(min(per, n))})
        for k in idx:
            p = page_path(root, meta["id"], k)
            if not p:
                continue
            im = Image.open(p).convert("RGB")
            if im.width > 1280:
                im = im.resize((1280, round(im.height * 1280 / im.width)), Image.LANCZOS)
            b = io.BytesIO()
            im.save(b, "JPEG", quality=80)
            blocks.append({"type": "text", "text": f"{meta['name']}, slide {k}:"})
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.standard_b64encode(b.getvalue()).decode()}})
    return blocks
