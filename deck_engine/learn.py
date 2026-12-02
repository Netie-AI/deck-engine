"""Learn from sample slides: split them into pages, measure each page, compare a render with them.

    ingest(src, name)             learned/<name>/pages/01.png ... (1920 wide) + pages.json (structure facts)
    measure(png)                  pixel facts for one page (background, palette, ink grid, bands, margins)
    style_card(pages)             tokens across a deck + a draft pack (pack-draft.json, never into packs/)
    learn(src, name)              all three; the CLI's `learn`
    compare(ref_png, gen_png)     0-100 with parts layout, palette, density, bands + plain differences
    compare_decks(ref, gen)       pairs pages, writes compare.json and a portable side-by-side HTML page

Inputs: .pptx (PowerPoint through PowerShell COM, else LibreOffice, else structure only), .pdf
(PyMuPDF), a folder of images or one image, and .html bundles with <section data-label> pages
(installed Chrome or Edge, network blocked).

learned/ is private and git-ignored. Only numbers and structure facts are stored, never slide text.
No network, no keys, no model.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from .util import mix

W, H = 1920, 1080
GX, GY = 48, 27                      # ink grid: 40 px cells on a 1920x1080 page
INK_T = 24                           # RGB distance from the background that counts as ink
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
NUM = re.compile(r"\d+(?:[.,]\d+)*")
MEASURE_V = 1                        # bump when measure() changes; cached pixel facts of another version are redone
WEIGHTS = {"layout": 0.35, "palette": 0.25, "density": 0.2, "bands": 0.2}
PARTS_HELP = {
    "layout": "where the ink sits: correlation and overlap of the two 48x27 ink grids",
    "palette": "background, top colours and accent, as Lab colour distance (CIE76)",
    "density": "how full the page is: ink share, coverage, accent share and characters when known",
    "bands": "the vertical rhythm: row-profile correlation and the title, body and footer bands",
}
CJK_FONTS = {"\u5fae\u8f6f\u96c5\u9ed1": "Microsoft YaHei", "\u9ed1\u4f53": "SimHei", "\u5b8b\u4f53": "SimSun",
             "\u7b49\u7ebf": "DengXian", "\u6977\u4f53": "KaiTi", "\u4eff\u5b8b": "FangSong",
             "\u65b9\u6b63\u5170\u4ead\u9ed1": "FZLanTingHei"}
EA_HINT = ("yahei", "simhei", "simsun", "dengxian", "kaiti", "fangsong", "harmonyos", "noto sans sc",
           "noto sans cjk", "source han", "pingfang", "hiragino", "fzlanting", "huawei sans sc", "msyh")


# ---------------------------------------------------------------- colour

def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, round(float(x))))) for x in rgb)


def _rgb(h: str):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _lab(rgb):
    """sRGB 0-255 (..., 3) -> CIE Lab (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def de(a: str, b: str) -> float:
    """CIE76 colour distance between two hex colours."""
    return float(np.linalg.norm(_lab(_rgb(a)) - _lab(_rgb(b))))


def _chroma(h: str) -> float:
    lab = _lab(_rgb(h))
    return float(math.hypot(lab[1], lab[2]))


def _light(h: str) -> float:
    return float(_lab(_rgb(h))[0])


# ---------------------------------------------------------------- pages in

def _natural(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def _norm(im: Image.Image) -> Image.Image:
    """RGB, 1920 wide; a page within 4 px of 16:9 becomes exactly 1920x1080."""
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    im = im.convert("RGB")
    w, h = im.size
    nh = round(h * W / w)
    if abs(nh - H) <= 4:
        nh = H
    if (w, h) != (W, nh):
        im = im.resize((W, nh), Image.LANCZOS)
    return im


def _save_pages(files, dest: Path, labels=None) -> list[dict]:
    dest.mkdir(parents=True, exist_ok=True)
    digits = max(2, len(str(len(files))))
    out = []
    for i, f in enumerate(files, 1):
        with Image.open(f) as im:
            im = _norm(im)
            name = f"{i:0{digits}d}.png"
            im.save(dest / name, optimize=False)
        out.append({"i": i, "png": f"pages/{name}", "source": (labels[i - 1] if labels else Path(f).name),
                    "w": im.width, "h": im.height})
    return out


def _clear(folder: Path):
    if folder.exists():
        for p in folder.iterdir():
            if p.is_file():
                p.unlink()
    folder.mkdir(parents=True, exist_ok=True)


PS_EXPORT = r"""param([string]$src, [string]$out, [int]$width = 1920)
$ErrorActionPreference = 'Stop'
$was = [bool](Get-Process POWERPNT -ErrorAction SilentlyContinue)
$app = New-Object -ComObject PowerPoint.Application
$p = $app.Presentations.Open($src, -1, 0, 0)
try {
  $h = [int][math]::Round($width * $p.PageSetup.SlideHeight / $p.PageSetup.SlideWidth)
  $d = [math]::Max(2, ([string]$p.Slides.Count).Length)
  $i = 0
  $fmt = '{0:D' + $d + '}.png'
  foreach ($s in $p.Slides) { $i++; $f = Join-Path $out ($fmt -f $i); $s.Export($f, 'PNG', $width, $h) }
  Write-Output "slides=$i"
} finally {
  $p.Close()
  if (-not $was -and $app.Presentations.Count -eq 0) { $app.Quit() }
}
"""


def _powerpoint_export(src: Path, out: Path, tries=4) -> tuple[list[Path], str]:
    """Slides to PNG through PowerPoint (COM via PowerShell). Opens a private copy, read-only."""
    if os.name != "nt" or not shutil.which("powershell"):
        return [], "PowerPoint COM needs Windows"
    tmp = Path(tempfile.mkdtemp(prefix="learn-ppt-"))
    try:
        copy = tmp / ("src" + src.suffix.lower())
        shutil.copy2(src, copy)
        script = tmp / "export.ps1"
        script.write_text(PS_EXPORT, encoding="ascii")
        shots = tmp / "png"
        err = ""
        for k in range(tries):
            _clear(shots)
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-File", str(script), "-src", str(copy), "-out", str(shots)],
                               capture_output=True, text=True, timeout=1800)
            files = sorted(shots.glob("*.png"), key=_natural)
            if r.returncode == 0 and files:
                out.mkdir(parents=True, exist_ok=True)
                moved = []
                for f in files:
                    t = out / f.name
                    shutil.move(str(f), t)
                    moved.append(t)
                return moved, ""
            text = (r.stderr or r.stdout or "no slides exported").strip()
            err = (text.splitlines() or ["PowerPoint export failed"])[0][:200]
            if not re.search(r"0x8001|busy|rejected|RPC_E|server execution failed", text, re.I):
                break                         # a real error: retrying will not help
            time.sleep(5 * (k + 1))           # PowerPoint busy (another export): wait and retry
        return [], err
    except Exception as e:                    # noqa: BLE001 - any failure falls back to the next renderer
        return [], str(e)[:200]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _soffice() -> str | None:
    for c in (shutil.which("soffice"), shutil.which("soffice.exe"),
              r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        if c and Path(c).exists():
            return c
    return None


def _libreoffice_pdf(src: Path, tmp: Path) -> Path | None:
    exe = _soffice()
    if not exe:
        return None
    r = subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(src)],
                       capture_output=True, text=True, timeout=1800)
    pdf = tmp / (src.stem + ".pdf")
    return pdf if r.returncode == 0 and pdf.exists() else None


def _pdf_render(pdf: Path, out: Path) -> list[Path]:
    import pymupdf as fitz
    out.mkdir(parents=True, exist_ok=True)
    files = []
    with fitz.open(pdf) as doc:
        digits = max(2, len(str(doc.page_count)))
        for i, page in enumerate(doc, 1):
            z = W / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
            f = out / f"{i:0{digits}d}.png"
            pix.save(str(f))
            files.append(f)
    return files


# ---------------------------------------------------------------- structure facts

def _font(name: str | None) -> str | None:
    if not name or name.startswith(("+", "Type3")):     # theme slots; unnamed Type3 fonts in Chrome PDFs
        return None
    name = name.split("+", 1)[-1] if re.match(r"^[A-Z]{6}\+", name) else name
    return CJK_FONTS.get(name, name)


def _count(text: str) -> tuple[int, int]:
    return len(re.sub(r"\s", "", text or "")), len(NUM.findall(text or ""))


def _empty_facts() -> dict:
    return {"chars": 0, "numbers": 0, "font_px": Counter(), "fonts": Counter(), "colors": Counter()}


def _finish(f: dict) -> dict:
    for k in ("font_px", "fonts", "colors"):
        f[k] = {str(a): b for a, b in sorted(f[k].items(), key=lambda kv: -kv[1])}
    return f


def _theme(prs) -> dict:
    """Theme fonts and colours of the first master (deck-level facts)."""
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    out = {"fonts": {}, "colors": {}}
    try:
        part = prs.slide_masters[0].part.part_related_by(RT.THEME)
        root = etree.fromstring(part.blob)
    except Exception:                         # noqa: BLE001 - a deck without a theme part
        return out
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for role in ("majorFont", "minorFont"):
        node = root.find(f".//{a}{role}")
        if node is not None:
            for script in ("latin", "ea"):
                x = node.find(f"{a}{script}")
                if x is not None and x.get("typeface"):
                    out["fonts"][f"{role[:5]}_{script}"] = _font(x.get("typeface"))
    scheme = root.find(f".//{a}clrScheme")
    if scheme is not None:
        for slot in scheme:
            tag = slot.tag.replace(a, "")
            v = slot.find(f"{a}srgbClr")
            s = slot.find(f"{a}sysClr")
            if v is not None:
                out["colors"][tag] = "#" + v.get("val").upper()
            elif s is not None and s.get("lastClr"):
                out["colors"][tag] = "#" + s.get("lastClr").upper()
    return out


THEME_SLOT = {"TEXT_1": "dk1", "DARK_1": "dk1", "BACKGROUND_1": "lt1", "LIGHT_1": "lt1", "TEXT_2": "dk2",
              "DARK_2": "dk2", "BACKGROUND_2": "lt2", "LIGHT_2": "lt2", "HYPERLINK": "hlink",
              "FOLLOWED_HYPERLINK": "folHlink", **{f"ACCENT_{i}": f"accent{i}" for i in range(1, 7)}}


def _color(cf, theme: dict) -> str | None:
    from pptx.enum.dml import MSO_COLOR_TYPE
    try:
        if cf.type == MSO_COLOR_TYPE.RGB:
            return "#" + str(cf.rgb).upper()
        if cf.type == MSO_COLOR_TYPE.SCHEME:
            slot = THEME_SLOT.get(str(cf.theme_color).split(" ")[0])
            return theme["colors"].get(slot)
    except Exception:                         # noqa: BLE001 - python-pptx raises on unset colours
        return None
    return None


def _pptx_facts(path) -> tuple[dict, list[dict]]:
    """Per-slide structure facts read with python-pptx (no text is kept)."""
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE, MSO_SHAPE_TYPE
    from pptx.oxml.ns import qn

    prs = Presentation(str(path))
    sw, sh = prs.slide_width, prs.slide_height
    k = W / sw                                 # px per EMU at 1920 wide
    pt_px = W / (sw / 914400 * 72)             # px per point
    theme = _theme(prs)
    tf_map = {"+mj-lt": theme["fonts"].get("major_latin"), "+mn-lt": theme["fonts"].get("minor_latin"),
              "+mj-ea": theme["fonts"].get("major_ea"), "+mn-ea": theme["fonts"].get("minor_ea")}
    deck = {"slide_in": [round(sw / 914400, 2), round(sh / 914400, 2)], "slides": len(prs.slides),
            "px_per_pt": round(pt_px, 3), "theme": theme}

    def size_of(run, para, tf):
        if run.font.size is not None:
            return run.font.size.pt
        if para.font.size is not None:
            return para.font.size.pt
        lst = tf._txBody.find(qn("a:lstStyle"))
        if lst is not None:
            d = lst.find(qn("a:lvl1pPr") + "/" + qn("a:defRPr"))
            if d is not None and d.get("sz"):
                return int(d.get("sz")) / 100
        return None

    def text(tf, f):
        for para in tf.paragraphs:
            ptext = "".join(r.text for r in para.runs)
            f["numbers"] += len(NUM.findall(ptext))
            for run in para.runs:
                n = _count(run.text)[0]
                if not n:
                    continue
                f["chars"] += n
                pt = size_of(run, para, tf)
                if pt:
                    f["font_px"][round(pt * pt_px)] += n
                else:
                    f["unsized_chars"] += n
                rpr = run._r.find(qn("a:rPr"))
                for tag in ("a:latin", "a:ea"):
                    x = rpr.find(qn(tag)) if rpr is not None else None
                    if x is not None and x.get("typeface"):
                        nm = tf_map.get(x.get("typeface")) or _font(x.get("typeface"))
                        if nm:
                            f["fonts"][nm] += n
                c = _color(run.font.color, theme)
                if c:
                    f["colors"][c] += n

    def walk(shapes, f, depth):
        for shp in shapes:
            f["shapes"] += 1
            kind = "shape"
            try:
                st = shp.shape_type
            except Exception:                 # noqa: BLE001 - unknown graphic frames
                st = None
            if st == MSO_SHAPE_TYPE.GROUP:
                f["groups"] += 1
                kind = "group"
                walk(shp.shapes, f, depth + 1)
            elif getattr(shp, "has_chart", False):
                kind = "chart"
                try:
                    f["charts"].append(str(shp.chart.chart_type).split(" ")[0])
                except Exception:             # noqa: BLE001
                    f["charts"].append("unknown")
            elif getattr(shp, "has_table", False):
                kind = "table"
                tbl = shp.table
                f["tables"].append(f"{len(tbl.rows)}x{len(tbl.columns)}")
                for row in tbl.rows:
                    for cell in row.cells:
                        text(cell.text_frame, f)
            elif st == MSO_SHAPE_TYPE.PICTURE or shp.__class__.__name__ == "PlaceholderPicture":
                kind = "picture"
                f["pictures"] += 1
            if getattr(shp, "has_text_frame", False) and shp.has_text_frame and shp.text_frame.text.strip():
                f["text_boxes"] += 1
                if kind == "shape":
                    kind = "text"
                text(shp.text_frame, f)
            try:
                if shp.fill.type == MSO_FILL.SOLID:
                    c = _color(shp.fill.fore_color, theme)
                    if c:
                        f["colors"][c] += 1
                        if kind == "text":
                            kind = "card"
            except Exception:                 # noqa: BLE001 - shapes without fill
                pass
            try:
                if st == MSO_SHAPE_TYPE.AUTO_SHAPE and shp.auto_shape_type == MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE:
                    adj = shp.adjustments[0] if len(shp.adjustments) else 0.16667
                    f["radius_px"].append(round(adj * min(shp.width, shp.height) * k))
            except Exception:                 # noqa: BLE001
                pass
            if depth == 0 and shp.left is not None and shp.width is not None:
                f["boxes"].append([kind, round(shp.left * k), round(shp.top * k), round(shp.width * k),
                                   round(shp.height * k)])

    pages = []
    for slide in prs.slides:
        f = _empty_facts()
        f.update({"shapes": 0, "text_boxes": 0, "pictures": 0, "charts": [], "tables": [], "groups": 0,
                  "unsized_chars": 0, "boxes": [], "radius_px": [], "hidden": slide._element.get("show") == "0"})
        walk(slide.shapes, f, 0)
        pages.append(_finish(f))
    return deck, pages


def _pdf_facts(pdf) -> tuple[dict, list[dict]]:
    import pymupdf as fitz
    pages = []
    with fitz.open(pdf) as doc:
        r0 = doc[0].rect if doc.page_count else None
        deck = {"slides": doc.page_count, "page_pt": [round(r0.width, 1), round(r0.height, 1)] if r0 else None}
        for page in doc:
            k = W / page.rect.width
            f = _empty_facts()
            f.update({"images": 0, "drawings": 0})
            for b in page.get_text("dict")["blocks"]:
                if b.get("type") == 1:
                    f["images"] += 1
                    continue
                for line in b.get("lines", []):
                    f["numbers"] += len(NUM.findall("".join(s["text"] for s in line["spans"])))
                    for s in line["spans"]:
                        n = _count(s["text"])[0]
                        if not n:
                            continue
                        f["chars"] += n
                        f["font_px"][round(s["size"] * k)] += n
                        nm = _font(s.get("font"))
                        if nm:
                            f["fonts"][nm] += n
                        f["colors"]["#%06X" % s.get("color", 0)] += n
            try:
                f["drawings"] = len(page.get_drawings())
            except Exception:                 # noqa: BLE001
                pass
            pages.append(_finish(f))
    return deck, pages


SECTION_FACTS = """(el) => {
  const r = el.getBoundingClientRect(), k = 1920 / Math.max(1, r.width);
  const sizes = {}, fonts = {}, colors = {};
  let chars = 0, numbers = 0, n;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  while ((n = walker.nextNode())) {
    const t = n.textContent.replace(/\\s+/g, '');
    if (!t || !n.parentElement) continue;
    const cs = getComputedStyle(n.parentElement);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    chars += t.length;
    numbers += (n.textContent.match(/\\d+(?:[.,]\\d+)*/g) || []).length;
    const fs = Math.round(parseFloat(cs.fontSize) * k);
    sizes[fs] = (sizes[fs] || 0) + t.length;
    const f = cs.fontFamily.split(',')[0].replace(/["']/g, '').trim();
    fonts[f] = (fonts[f] || 0) + t.length;
    colors[cs.color] = (colors[cs.color] || 0) + t.length;
  }
  return {chars, numbers, font_px: sizes, fonts, colors, images: el.querySelectorAll('img').length,
          svgs: el.querySelectorAll('svg').length, tables: el.querySelectorAll('table').length};
}"""


def _css_hex(c: str) -> str | None:
    m = re.match(r"rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)", c or "")
    return _hex([int(m.group(i)) for i in (1, 2, 3)]) if m else None


def _html_pages(src: Path, out: Path) -> tuple[list[Path], list[dict], str]:
    """Screenshot every <section data-label> of an HTML bundle (network blocked)."""
    from playwright.sync_api import sync_playwright
    out.mkdir(parents=True, exist_ok=True)
    files, facts = [], []
    with sync_playwright() as p:
        browser, err = None, ""
        for ch in ("chrome", "msedge"):
            try:
                browser = p.chromium.launch(channel=ch, headless=True)
                break
            except Exception as e:            # noqa: BLE001
                err = str(e)[:120]
        if browser is None:
            return [], [], f"no Chrome or Edge: {err}"
        try:
            ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:"))
                      else r.abort())
            pg = ctx.new_page()
            pg.goto(src.resolve().as_uri(), wait_until="load", timeout=120000)
            pg.wait_for_timeout(4000)
            found = []
            for sel in ("section[data-label]", "section"):
                for fr in pg.frames:
                    try:
                        n = fr.locator(sel).count()
                    except Exception:         # noqa: BLE001
                        n = 0
                    if n:
                        found.append((fr, sel, n))
                if found:
                    break
            if not found:
                f = out / "01.png"
                pg.screenshot(path=str(f))
                return [f], [None], "no sections: one viewport screenshot"
            fr, sel, n = max(found, key=lambda x: x[2])
            # a bundle may also hold scaled copies (an overview grid of thumbnails): keep full-size pages only
            widths = fr.eval_on_selector_all(sel, "els => els.map(e => e.getBoundingClientRect().width)")
            full = [i for i, wd in enumerate(widths) if wd >= 0.8 * max(widths or [0])]
            digits = max(2, len(str(len(full))))
            for k, i in enumerate(full):
                el = fr.locator(sel).nth(i)
                f = out / f"{k + 1:0{digits}d}.png"
                try:
                    el.scroll_into_view_if_needed(timeout=3000)
                    el.screenshot(path=str(f), timeout=15000)
                    x = el.evaluate(SECTION_FACTS)
                    cols = Counter()
                    for c, v in (x.pop("colors") or {}).items():
                        h = _css_hex(c)
                        if h:
                            cols[h] += v
                    x["colors"] = dict(cols.most_common())
                    x["font_px"] = dict(sorted(x["font_px"].items(), key=lambda kv: -kv[1]))
                    files.append(f)
                    facts.append(x)
                except Exception:             # noqa: BLE001 - a section that will not lay out is skipped
                    continue
        finally:
            browser.close()
    return files, facts, ""


def ingest(src, name: str, out_root="learned") -> dict:
    """Split sample slides into learned/<name>/pages/NN.png (1920 wide) and write pages.json.

    Returns the pages.json dict. Structure facts are numbers only (counts, sizes, colours, boxes).
    """
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(src)
    root = Path(out_root) / name
    pages_dir = root / "pages"
    _clear(pages_dir)
    info = {"name": name, "version": 1, "created": datetime.now().isoformat(timespec="seconds"),
            "source": {"kind": None, "file": src.name}, "rendered": False, "renderer": None, "notes": [],
            "deck": {}, "pages": []}
    tmp = Path(tempfile.mkdtemp(prefix="learn-"))
    try:
        if src.is_dir() or src.suffix.lower() in IMG_EXT:
            files = sorted([p for p in src.iterdir() if p.suffix.lower() in IMG_EXT], key=_natural) \
                if src.is_dir() else [src]
            info["source"]["kind"] = "images"
            info["pages"] = _save_pages(files, pages_dir)
            info.update(rendered=bool(files), renderer="image")
        elif src.suffix.lower() == ".pdf":
            info["source"]["kind"] = "pdf"
            info["deck"], facts = _pdf_facts(src)
            files = _pdf_render(src, tmp / "png")
            info["pages"] = _save_pages(files, pages_dir, labels=[None] * len(files))
            for p, f in zip(info["pages"], facts):
                p["structure"] = f
            info.update(rendered=True, renderer="pymupdf")
        elif src.suffix.lower() in (".pptx", ".ppt", ".pptm"):
            info["source"]["kind"] = "pptx"
            facts = []
            if src.suffix.lower() != ".ppt":
                try:
                    info["deck"], facts = _pptx_facts(src)
                except Exception as e:        # noqa: BLE001
                    info["notes"].append(f"python-pptx could not read the file: {str(e)[:120]}")
            files, err = _powerpoint_export(src, tmp / "png")
            renderer = "powerpoint" if files else None
            if not files:
                info["notes"].append(f"PowerPoint export failed: {err}")
                pdf = _libreoffice_pdf(src, tmp)
                if pdf:
                    files, renderer = _pdf_render(pdf, tmp / "png"), "libreoffice"
            if files:
                info["pages"] = _save_pages(files, pages_dir, labels=[None] * len(files))
                info.update(rendered=True, renderer=renderer)
            else:
                info["notes"].append("pages were not rendered: structure facts only")
                info["pages"] = [{"i": i + 1, "png": None, "source": None} for i in range(len(facts))]
            for p, f in zip(info["pages"], facts):
                p["structure"] = f
            if facts and files and len(facts) != len(files):
                info["notes"].append(f"{len(files)} pictures for {len(facts)} slides")
        elif src.suffix.lower() in (".html", ".htm"):
            info["source"]["kind"] = "html"
            files, facts, err = _html_pages(src, tmp / "png")
            if err:
                info["notes"].append(err)
            info["pages"] = _save_pages(files, pages_dir, labels=[None] * len(files))
            for p, f in zip(info["pages"], facts):
                if f:
                    p["structure"] = f
            info.update(rendered=bool(files), renderer="chrome" if files else None)
        else:
            raise ValueError(f"cannot learn from {src.suffix or 'this'}: use .pptx, .pdf, .html, images or a folder")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    (root / "pages.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


# ---------------------------------------------------------------- pixel facts

def _runs(v, thr: float, gap: int):
    """Runs of indexes where v > thr; gaps of `gap` or fewer are bridged."""
    runs, start, last = [], None, None
    for i, x in enumerate(v):
        if x > thr:
            if start is None:
                start = i
            elif i - last - 1 > gap:
                runs.append((start, last + 1))
                start = i
            last = i
    if start is not None:
        runs.append((start, last + 1))
    return runs


def _largest_empty(empty: np.ndarray):
    """Largest all-True rectangle in a boolean grid -> (x, y, w, h) in cells."""
    rows, cols = empty.shape
    hist = np.zeros(cols, dtype=int)
    best = (0, 0, 0, 0, 0)
    for y in range(rows):
        hist = np.where(empty[y], hist + 1, 0)
        stack = []
        for x in range(cols + 1):
            hgt = hist[x] if x < cols else 0
            start = x
            while stack and stack[-1][1] >= hgt:
                sx, sh = stack.pop()
                area = sh * (x - sx)
                if area > best[0]:
                    best = (area, sx, y - sh + 1, x - sx, sh)
                start = sx
            stack.append((start, hgt))
    return best[1:]


def measure(png) -> dict:
    """Pixel facts for one page (a path or a PIL image), at 1920 wide."""
    im = png if isinstance(png, Image.Image) else Image.open(png)
    im = _norm(im)
    a = np.asarray(im, dtype=np.uint8)
    h, w = a.shape[:2]
    n = h * w
    # 15-bit colour bins (5 bits a channel); a bin's colour is the mean of its pixels (sampled 1 in 4)
    key = ((a[..., 0] >> 3).astype(np.uint16) << 10) | ((a[..., 1] >> 3).astype(np.uint16) << 5) | (a[..., 2] >> 3)
    fk = key.ravel()
    cnt = np.bincount(fk, minlength=32768).astype(np.float64)
    ks, as_ = key[::2, ::2].ravel(), a[::2, ::2].reshape(-1, 3)
    cs = np.bincount(ks, minlength=32768).astype(np.float64)
    sums = np.stack([np.bincount(ks, weights=as_[:, i].astype(np.float64), minlength=32768) for i in range(3)], 1)
    idx = np.arange(32768)
    centre = np.stack([(idx >> 10) & 31, (idx >> 5) & 31, idx & 31], 1) * 8.0 + 4
    rgb_bin = np.where(cs[:, None] > 0, sums / np.maximum(cs, 1)[:, None], centre)
    lab_bin = _lab(rgb_bin)
    bgk = int(cnt.argmax())
    bg = rgb_bin[bgk]
    bg_lab = lab_bin[bgk]
    # ink = pixels whose colour bin (mean colour) is far enough from the background
    ink_bin = ((rgb_bin - bg) ** 2).sum(1) > INK_T * INK_T
    mask = ink_bin[key]
    frame = _strip_frame(mask)
    ink_share = float(mask.mean())

    # palette: cluster centres from flat (non-edge) ink pixels, then every ink pixel to its nearest centre
    ink_cnt = np.bincount(fk[mask.ravel()], minlength=32768).astype(np.float64)
    kk = key[:-1, :-1]
    flat = (kk == key[:-1, 1:]) & (kk == key[1:, :-1]) & mask[:-1, :-1]
    flat_cnt = np.bincount(kk[flat], minlength=32768).astype(np.float64)
    seed = flat_cnt if flat_cnt.sum() >= 0.001 * n else ink_cnt
    centres = []
    floor = max(12.0, 0.00015 * n)
    for k in np.argsort(-seed)[:400]:
        if seed[k] < floor:
            break
        lab = lab_bin[k]
        if np.linalg.norm(lab - bg_lab) < 6:
            continue
        for c in centres:
            if np.linalg.norm(c["lab"] - lab) < 13:
                c["m"].append(k)
                break
        else:
            centres.append({"lab": lab, "m": [k]})
    palette = []
    if centres:
        cl = np.array([c["lab"] for c in centres])
        bins = np.nonzero(ink_cnt)[0]
        dd = np.linalg.norm(lab_bin[bins][:, None, :] - cl[None], axis=-1)
        near, ok = dd.argmin(1), dd.min(1) < 30
        share = np.bincount(near[ok], weights=ink_cnt[bins][ok], minlength=len(cl)) / n
        for j, c in enumerate(centres):
            m = np.array(c["m"])
            wt = seed[m]
            palette.append({"hex": _hex((rgb_bin[m] * wt[:, None]).sum(0) / wt.sum()), "share": float(share[j])})
        palette = [p for p in sorted(palette, key=lambda p: -p["share"]) if p["share"] >= 0.0005][:6]
    accent = None
    pick = [p for p in palette if p["share"] >= 0.001 and _chroma(p["hex"]) >= 18]
    if pick:
        accent = max(pick, key=_chroma_of)["hex"]
    accent_share = 0.0
    if accent:
        near_acc = np.linalg.norm(lab_bin - _lab(_rgb(accent)), axis=-1) < 20
        accent_share = float(cnt[near_acc].sum() / n)

    # profiles
    m8 = Image.fromarray((mask * 255).astype(np.uint8))

    def prof(size, img=m8):
        return np.asarray(img.resize(size, Image.BOX), dtype=np.float64) / 255

    grid = prof((GX, GY))

    # edge chrome: ink islands touching the page edge (page numbers, logos, corner buttons) and thin
    # strips on the top or bottom edge (tab bars, running heads). Bands and margins are read without it.
    fine = prof((w // 10, h // 10)) > 0.02
    fh, fw = fine.shape
    chrome = np.zeros_like(fine)
    header = 0
    for comp in _components(fine):
        ys_, xs_ = np.array(comp).T
        y0, y1, x0, x1 = ys_.min(), ys_.max() + 1, xs_.min(), xs_.max() + 1
        top_e, bot_e = y0 <= 3, y1 >= fh - 3          # within 30 px of the edge
        if not (top_e or bot_e or x0 <= 3 or x1 >= fw - 3):
            continue
        small = y1 - y0 <= 8 and x1 - x0 <= 16
        strip = ((top_e and y1 <= 8) or (bot_e and y0 >= fh - 8)) and x1 - x0 <= 0.6 * fw
        if small or strip:
            chrome[ys_, xs_] = True
            if top_e:
                header = max(header, round(y1 * h / fh))
    # keep: ink in occupied cells that are not chrome (stray specks below 2 px a cell are noise)
    held = (fine & ~chrome).astype(np.uint8) * 255
    keep = mask & (np.asarray(Image.fromarray(held).resize((w, h), Image.NEAREST)) > 0)
    k8 = Image.fromarray((keep * 255).astype(np.uint8))
    rows_full = keep.mean(1)
    rows270 = prof((1, 270), k8)[:, 0]
    ry = h / 270

    bands = [{"kind": "header", "y": 0, "h": header, "ink": round(float(mask[:header].mean()), 3)}] if header else []
    runs = _runs(rows270, 0.003, 3)
    title = [r for r in runs if r[0] < 0.2 * 270 and r[1] <= 0.3 * 270]
    foot = [r for r in runs if r[0] >= 0.9 * 270 and r not in title]
    body = [r for r in runs if r not in title and r not in foot]
    for kind, rs in (("title", title), ("body", body), ("footer", foot)):
        if rs:
            y0, y1 = min(r[0] for r in rs), max(r[1] for r in rs)
            bands.append({"kind": kind, "y": round(y0 * ry), "h": round((y1 - y0) * ry),
                          "ink": round(float(rows270[y0:y1].mean()), 3)})

    # text line heights (ink rows at full resolution): the tallest title line, the typical body line
    def line_heights(band, lo, hi):
        if not band:
            return []
        seg = rows_full[band["y"]:band["y"] + band["h"]]
        base = float(np.percentile(seg, 10)) if len(seg) else 0.0   # card borders run through every row
        rs = _runs(seg - base, 0.003, 2)
        return [r[1] - r[0] for r in rs if lo <= r[1] - r[0] <= hi]

    tbd = next((b for b in bands if b["kind"] == "title"), None)
    bb = next((b for b in bands if b["kind"] == "body"), None)
    title_text_h = max(line_heights(tbd, 12, 100), default=None)
    body_lines = line_heights(bb, 8, 40)
    body_text_h = float(np.median(body_lines)) if len(body_lines) >= 3 else None

    # columns inside the body band
    columns, gutters = 0, []
    if bb and bb["h"] > 20:
        colp = keep[bb["y"]:bb["y"] + bb["h"]].mean(0)
        colp = colp[: (w // 4) * 4].reshape(-1, 4).mean(1)
        wide = [r for r in _runs(colp, 0.01, 2) if (r[1] - r[0]) * 4 >= 120]
        columns = len(wide)
        gutters = [(wide[i + 1][0] - wide[i][1]) * 4 for i in range(len(wide) - 1)]

    # margins: first and last ink column and row of the content (edge chrome left out); rules that run
    # across most of the page (a line under the title, a footer line) are counted, not used as margins
    row_rule = keep.mean(1) > 0.6
    col_rule = keep.mean(0) > 0.6
    rules = len(_runs(row_rule.astype(float), 0.5, 0)) + len(_runs(col_rule.astype(float), 0.5, 0))
    xs = np.nonzero(keep[~row_rule].sum(0) > 2)[0]
    ys = np.nonzero(keep[:, ~col_rule].sum(1) > 2)[0]
    margins = None
    if len(xs) and len(ys):
        margins = {"left": int(xs[0]), "right": int(w - 1 - xs[-1]), "top": int(ys[0]), "bottom": int(h - 1 - ys[-1])}

    ex, ey, ew, eh = _largest_empty(grid < 0.01)
    cw, ch = w / GX, h / GY
    empty = {"x": round(ex * cw), "y": round(ey * ch), "w": round(ew * cw), "h": round(eh * ch),
             "share": round(float(ew * eh) / (GX * GY), 3)}
    bg_hex = _hex(bg)
    return {
        "v": MEASURE_V, "w": w, "h": h, "bg": bg_hex, "dark": _light(bg_hex) < 45,
        "palette": [{"hex": p["hex"], "share": round(p["share"], 4)} for p in palette],
        "accent": accent, "accent_share": round(accent_share, 4), "ink_share": round(ink_share, 4),
        "coverage": round(float((grid >= 0.02).mean()), 3),
        "grid": np.round(grid, 3).tolist(),
        "rows": np.round(prof((1, 108))[:, 0], 3).tolist(),
        "cols": np.round(prof((192, 1))[0], 3).tolist(),
        "bands": bands, "columns": columns, "gutters": gutters, "margins": margins, "empty": empty,
        "title_text_h": title_text_h, "body_text_h": body_text_h, "frame": frame,
        "chrome_share": round(float(chrome.mean()), 4), "rules": rules,
    }


def _strip_frame(mask: np.ndarray, depth=6, share=0.6) -> bool:
    """Drop screenshot frame lines: edge rows or columns that are mostly ink (in place)."""
    h, w = mask.shape
    found = False
    for i in range(depth):
        for sl in (np.s_[i, :], np.s_[h - 1 - i, :], np.s_[:, i], np.s_[:, w - 1 - i]):
            if mask[sl].mean() > share:
                mask[sl] = False
                found = True
    return found


def _chroma_of(p) -> float:
    return _chroma(p["hex"])


def _hue(h: str) -> float:
    lab = _lab(_rgb(h))
    return math.degrees(math.atan2(lab[2], lab[1])) % 360


def _components(occ: np.ndarray) -> list[list[tuple[int, int]]]:
    """4-connected groups of True cells."""
    seen = np.zeros_like(occ, dtype=bool)
    rows, cols = occ.shape
    out = []
    for y in range(rows):
        for x in range(cols):
            if occ[y, x] and not seen[y, x]:
                seen[y, x] = True
                stack, comp = [(y, x)], []
                while stack:
                    cy, cx = stack.pop()
                    comp.append((cy, cx))
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < rows and 0 <= nx < cols and occ[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
                out.append(comp)
    return out


# ---------------------------------------------------------------- style card

def _median(v, default=None):
    v = [x for x in v if x is not None]
    return float(np.median(v)) if v else default


def _wq(hist: dict, q: float):
    """Weighted quantile of {value: weight}."""
    items = sorted((float(k), w) for k, w in hist.items() if w > 0)
    if not items:
        return None
    tot = sum(w for _, w in items)
    run = 0.0
    for v, wt in items:
        run += wt
        if run >= q * tot:
            return v
    return items[-1][0]


def _group(colours, radius=10.0):
    """[(hex, weight, page)] -> clusters [{hex, share, pages}] by Lab distance."""
    out = []
    for hx, wt, pg in sorted(colours, key=lambda c: -c[1]):
        for c in out:
            if de(c["hex"], hx) < radius:
                c["share"] += wt
                c["pages"].add(pg)
                break
        else:
            out.append({"hex": hx, "share": wt, "pages": {pg}})
    return out


def _is_ea(font: str) -> bool:
    f = font.lower()
    return any(x in f for x in EA_HINT) or any(ord(ch) > 0x2E80 for ch in font)


def style_card(pages: list[dict], name: str = "learned", out_dir=None) -> dict:
    """Aggregate page facts into deck tokens and a draft pack (same shape as packs/hw-report.json).

    `pages` are pages.json entries: {"pixels": measure(...), "structure": {...}} (either may be missing).
    With `out_dir`, writes style-card.json and pack-draft.json there (never into deck_engine/packs).
    """
    px = [p["pixels"] for p in pages if p.get("pixels")]
    st = [p["structure"] for p in pages if p.get("structure")]
    npg = max(1, len(px))

    # colours
    bgs = _group([(m["bg"], 1, i) for i, m in enumerate(px)], 8)
    paper = max(bgs, key=lambda c: c["share"])["hex"] if bgs else "#FFFFFF"
    dark = _light(paper) < 45
    pal = _group([(c["hex"], c["share"], i) for i, m in enumerate(px) for c in m["palette"]], 10)
    if not px and st:                         # pages not rendered: text and fill colours from the structure
        npg = len(st)
        tot = [max(1, sum((f.get("colors") or {}).values())) for f in st]
        pal = _group([(h, v / tot[i] * 0.1, i) for i, f in enumerate(st) for h, v in (f.get("colors") or {}).items()
                      if re.match(r"^#[0-9A-F]{6}$", h) and de(h, paper) > 6], 10)
    for c in pal:
        c["share"] /= npg
        c["page_frac"] = len(c["pages"]) / npg
        c["chroma"] = _chroma(c["hex"])
        c["dl"] = abs(_light(c["hex"]) - _light(paper))
    neutral = [c for c in pal if c["chroma"] < 12]
    chromatic = [c for c in pal if c["chroma"] >= 20 and c["dl"] > 8]

    strong = [c for c in neutral if c["dl"] >= 35]
    if strong:
        top = max(c["share"] for c in strong)
        ink = max((c for c in strong if c["share"] >= 0.25 * top), key=lambda c: c["dl"])["hex"]
    else:
        ink = "#F2F2F2" if dark else "#1A1A1C"
    mids = [c for c in neutral if 35 <= c["dl"] and de(c["hex"], ink) >= 12]      # text-like contrast
    muted = max(mids, key=lambda c: c["share"])["hex"] if mids else mix(ink, paper, 0.45)
    lines = [c for c in neutral if 5 <= c["dl"] < 22]
    line = max(lines, key=lambda c: c["share"])["hex"] if lines else mix(paper, ink, 0.1)
    fills = [c for c in neutral if c["chroma"] < 6 and 2 <= c["dl"] < 10]
    card = max(fills, key=lambda c: c["share"] * c["page_frac"])["hex"] if fills else mix(paper, ink, 0.04)

    accs = _group([(m["accent"], 1, i) for i, m in enumerate(px) if m.get("accent")], 15)
    accent = max(accs, key=lambda c: c["share"])["hex"] if accs else None
    if not accent and chromatic:
        accent = max(chromatic, key=lambda c: c["share"] * math.sqrt(c["page_frac"]))["hex"]
    def distinct(c):                          # a second hue, or clearly lighter or darker, not a shade of the accent
        if not accent:
            return True
        dh = abs((_hue(c["hex"]) - _hue(accent) + 180) % 360 - 180)
        return de(c["hex"], accent) >= 25 and (dh >= 30 or abs(_light(c["hex"]) - _light(accent)) >= 25)

    # secondary: a colour with some hue (slate counts), not a pale fill, used on many pages
    second = [c for c in pal if c["chroma"] >= 8 and c["dl"] > 15 and distinct(c)
              and de(c["hex"], ink) >= 12 and de(c["hex"], muted) >= 12]
    second.sort(key=lambda c: -c["share"] * c["page_frac"])
    secondary = second[0]["hex"] if second else None
    accent = accent or mix(ink, paper, 0.25)
    accent2 = secondary or muted
    series = [accent, accent2] + [c["hex"] for c in second[1:] if c["chroma"] >= 20][:2]
    for extra in (mix(accent2, paper, 0.45), mix(accent, paper, 0.45), ink, muted):
        if len(series) >= 6:
            break
        if all(de(extra, s) > 10 for s in series):
            series.append(extra)

    # geometry
    margins = {k: _median([m["margins"][k] for m in px if m.get("margins")]) for k in ("left", "right", "top", "bottom")}
    tb = [b["h"] for m in px for b in m["bands"] if b["kind"] == "title"]
    title_band = _median(tb)
    gutters = [g for m in px for g in m.get("gutters", [])]
    columns = _median([m["columns"] for m in px if m["columns"]])

    # type (structure facts when known)
    sizes = Counter()
    for f in st:
        for k, v in (f.get("font_px") or {}).items():
            sizes[float(k)] += v
    type_src = "structure" if sizes else "default"
    body = _wq(sizes, 0.5)
    small = _wq(sizes, 0.1)
    page_max = [max((float(k) for k, v in (f.get("font_px") or {}).items() if v >= 2), default=None) for f in st]
    title = _median(page_max)
    t_lines = _median([m.get("title_text_h") for m in px])
    b_lines = _median([m.get("body_text_h") for m in px])
    if body:
        body = max(14, round(body))
        small = max(13, round(small or body - 2))
        title = round(title) if title and title > body * 1.2 else round(body * 2.2)
    elif t_lines:
        # the ink of a CJK or mixed line (brackets, digits, descenders) is about 0.95 of the font size
        body = min(28, max(14, round(b_lines / 0.95))) if b_lines else 18
        small = body - 2
        title = max(body + 6, round(t_lines / 0.95))
        type_src = "pixels (text line heights)"
    else:
        title, body, small = 44, 18, 15
        type_src = "default"
    tscale = {"title": title, "subtitle": max(body + 2, round(title * 0.48)), "h3": round(body * 1.2),
              "body": body, "small": min(small, body), "foot": max(14, min(small, body) - 2),
              "kpi": round(max(title * 0.9, body * 2)), "big": round(title * 3.5)}

    fonts = Counter()
    for f in st:
        for k, v in (f.get("fonts") or {}).items():
            fonts[k] += v
    latin = [f for f, _ in fonts.most_common() if not _is_ea(f)]
    ea = [f for f, _ in fonts.most_common() if _is_ea(f)]
    stack = (latin[:1] + ea[:1]) or []
    stack += [x for x in ("Microsoft YaHei", "Segoe UI", "Arial") if x not in stack]

    radii = [r for f in st for r in (f.get("radius_px") or []) if r is not None]
    radius = round(_median(radii)) if radii else 8

    dens = {
        "chars": _median([f.get("chars") for f in st]),
        "numbers": _median([f.get("numbers") for f in st]),
        "shapes": _median([f.get("shapes") for f in st if "shapes" in f]),
        "text_boxes": _median([f.get("text_boxes") for f in st if "text_boxes" in f]),
        "ink_share": _median([m["ink_share"] for m in px]),
        "accent_share": _median([m["accent_share"] for m in px]),
        "coverage": _median([m.get("coverage") for m in px]),
        "empty_share": _median([m["empty"]["share"] for m in px]),
    }
    ch, ink_s = dens["chars"], dens["ink_share"] or 0
    if ch is not None:
        density = "packed" if ch >= 500 else "dense" if ch >= 250 or ink_s >= 0.3 else \
            "airy" if ch < 100 and ink_s < 0.12 else "standard"
    else:                                     # share of 40 px cells that carry ink
        cov = dens["coverage"] or 0
        density = "packed" if cov >= 0.75 else "dense" if cov >= 0.6 else "airy" if cov < 0.3 else "standard"

    margin = round(margins["left"]) if margins["left"] is not None else 72
    margin_y = round(margins["top"]) if margins["top"] is not None else 48
    colors = {
        "paper": paper, "ink": ink, "muted": muted, "line": line,
        "card": card, "card_line": line,
        "accent": accent, "accent_ink": "#FFFFFF" if _light(accent) < 60 else "#111418",
        "accent_soft": mix(accent, paper, 0.9), "accent2": accent2,
        "good": accent, "bad": accent2, "warn": "#A85F0F", "neutral": muted, "series": series[:6],
    }
    if dark:
        colors["dark"] = True
    pack = {
        "name": f"{name}-draft",
        "label": f"Draft measured from {len(pages)} sample pages ({name}); review before use",
        "kind": "deck",
        "colors": colors,
        "fonts": {"display": stack, "body": stack, "num": ["JetBrains Mono", "Cascadia Mono", "Consolas", stack[0]],
                  "office_latin": (latin or ["Arial"])[0], "office_ea": (ea or ["Microsoft YaHei"])[0],
                  "office_num_latin": "Consolas"},
        "type": tscale,
        "margin": margin, "margin_y": margin_y, "gap": round(_median(gutters, 24)),
        "radius": radius,
        "title_styles": ["plain"],
        "cards": ["outline", "filled"],
        "chrome": {"page_number": "br", "footer_rule": False, "brand_text": "", "source_label": "Source: "},
        "density": density,
        "hero": {"bg": paper, "ink": ink, "accent": accent, "art": ["rays"], "scrim": False},
        "photo_filter": "none",
        "learned_from": f"learned/{name}: {len(pages)} pages measured by deck_engine.learn (pixels and structure). "
                        f"Type sizes: {type_src}. Radius: {'structure' if radii else 'default'}.",
    }
    card = {
        "name": name, "pages": len(pages), "measured": len(px), "with_structure": len(st),
        "colors": {"background": paper, "accent": accent, "secondary": secondary, "ink": ink, "muted": muted,
                   "line": line, "card": card, "palette": [{"hex": c["hex"], "share": round(c["share"], 4),
                                              "pages": round(c["page_frac"], 2)}
                                             for c in sorted(pal, key=lambda c: -c["share"])[:10]]},
        "margins": {k: (round(v) if v is not None else None) for k, v in margins.items()},
        "title_band": {"h": round(title_band) if title_band else None, "pages": round(len(tb) / npg, 2)},
        "columns": columns, "gutter": round(_median(gutters)) if gutters else None,
        "type_px": {"title": title, "body": body, "small": tscale["small"], "source": type_src},
        "fonts": [f for f, _ in fonts.most_common(6)],
        "radius": {"px": radius, "source": "structure" if radii else "default"},
        "density": {k: (round(v, 4) if isinstance(v, float) and v < 1 else (round(v) if v is not None else None))
                    for k, v in dens.items()},
        "pack_density": density,
        "pack_draft": pack,
    }
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "pack-draft.json").write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "style-card.json").write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    return card


def learn(src, name: str | None = None, out_root="learned") -> dict:
    """ingest + measure every page + style card. Returns {"dir", "info", "card"}."""
    src = Path(src)
    name = name or re.sub(r"[^\w.-]+", "-", src.stem).strip("-") or "sample"
    info = ingest(src, name, out_root)
    root = Path(out_root) / name
    for p in info["pages"]:
        if p.get("png"):
            p["pixels"] = measure(root / p["png"])
    (root / "pages.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    card = style_card(info["pages"], name=name, out_dir=root)
    return {"dir": str(root), "info": info, "card": card}


def summary(res: dict) -> str:
    """Plain lines for the CLI (numbers only, no slide text)."""
    info, c = res["info"], res["card"]
    col, m, d, t = c["colors"], c["margins"], c["density"], c["type_px"]
    render = f"rendered by {info['renderer']}" if info["rendered"] else "not rendered"
    pct = (lambda v: "-" if v is None else f"{v * 100:.1f}%")
    num = (lambda v: "-" if v is None else str(v))
    out = [f"{res['dir']}: {len(info['pages'])} pages from {info['source']['kind']}, {render}",
           f"  colours  background {col['background']}  accent {col['accent']}  secondary {num(col['secondary'])}"
           f"  ink {col['ink']}  muted {col['muted']}  line {col['line']}",
           f"  margins  left {num(m['left'])}  right {num(m['right'])}  top {num(m['top'])}  bottom {num(m['bottom'])} px"
           f"   title band {num(c['title_band']['h'])} px on {c['title_band']['pages'] * 100:.0f}% of pages"
           f"   columns {num(c['columns'])}  gutter {num(c['gutter'])} px",
           f"  type px  title {t['title']}  body {t['body']}  small {t['small']} ({t['source']})"
           f"   radius {c['radius']['px']} ({c['radius']['source']})   fonts {', '.join(c['fonts'][:3]) or '-'}",
           f"  density medians  chars {num(d['chars'])}  numbers {num(d['numbers'])}  shapes {num(d['shapes'])}"
           f"  ink {pct(d['ink_share'])}  coverage {pct(d['coverage'])}  accent {pct(d['accent_share'])}"
           f"  largest empty {pct(d['empty_share'])}"
           f"  -> pack density {c['pack_density']}"]
    for n in info.get("notes", []):
        out.append(f"  note: {n}")
    out.append(f"  wrote pages/, pages.json, style-card.json, pack-draft.json in {res['dir']}")
    return "\n".join(out)


# ---------------------------------------------------------------- compare

def _blur2(g: np.ndarray) -> np.ndarray:
    p = np.pad(g, 1, mode="edge")
    k = np.array([1.0, 2.0, 1.0])
    out = np.zeros_like(g, dtype=np.float64)
    for dy in range(3):
        for dx in range(3):
            out += k[dy] * k[dx] * p[dy:dy + g.shape[0], dx:dx + g.shape[1]]
    return out / 16


def _blur1(v: np.ndarray) -> np.ndarray:
    k = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 9
    return np.convolve(np.pad(v, 2, mode="edge"), k, mode="valid")


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.ravel(), b.ravel()
    sa, sb = a.std(), b.std()
    if sa < 1e-6 and sb < 1e-6:
        return 1.0 if abs(a.mean() - b.mean()) < 0.01 else 0.0
    if sa < 1e-6 or sb < 1e-6:
        return 0.0
    return float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb))


def _soft_iou(a: np.ndarray, b: np.ndarray) -> float:
    hi = np.maximum(a, b).sum()
    return 1.0 if hi < 1e-9 else float(np.minimum(a, b).sum() / hi)


def _ratio(x, y, floor=1e-3) -> float:
    x, y = x or 0, y or 0
    if max(x, y) < floor:
        return 1.0
    return min(x, y) / max(x, y)


def _iv_iou(a, b) -> float:
    if a is None and b is None:
        return 1.0
    if a is None or b is None:
        return 0.0
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    un = max(a[1], b[1]) - min(a[0], b[0])
    return max(0.0, hi - lo) / un if un > 0 else 1.0


def _band(m, kind):
    b = next((x for x in m["bands"] if x["kind"] == kind), None)
    return (b["y"] / m["h"], (b["y"] + b["h"]) / m["h"]) if b else None


def _pal_dist(pa, pb) -> float:
    """Share-weighted mean distance from each colour of pa to its nearest colour in pb."""
    tot = sum(p["share"] for p in pa) or 1
    return sum(p["share"] * min(de(p["hex"], q["hex"]) for q in pb) for p in pa) / tot


def _where(x, y, w, h, W_, H_) -> str:
    cx, cy = (x + w / 2) / W_, (y + h / 2) / H_
    v = "top" if cy < 1 / 3 else "bottom" if cy > 2 / 3 else "middle"
    hz = "left" if cx < 1 / 3 else "right" if cx > 2 / 3 else "centre"
    if v == "middle":
        return "the centre" if hz == "centre" else f"the {hz} side"
    return f"the {v} {hz}"


def compare(ref, gen, ref_facts: dict | None = None, gen_facts: dict | None = None) -> dict:
    """Score how close a generated page is to an original page (0-100) and say what differs.

    ref/gen: PNG paths or measure() dicts. *_facts: optional structure facts (chars) for density.
    """
    a = ref if isinstance(ref, dict) else measure(ref)
    b = gen if isinstance(gen, dict) else measure(gen)
    ga, gb = np.array(a["grid"]), np.array(b["grid"])
    ba, bb = _blur2(ga), _blur2(gb)
    layout = 0.5 * max(0.0, _corr(ba, bb)) + 0.5 * _soft_iou(ba, bb)

    bg_s = math.exp(-de(a["bg"], b["bg"]) / 20)
    pa, pb = a["palette"], b["palette"]
    if pa and pb:
        pal_s = math.exp(-((_pal_dist(pa, pb) + _pal_dist(pb, pa)) / 2) / 20)
    else:
        pal_s = 1.0 if not pa and not pb else 0.0
    if a["accent"] and b["accent"]:
        acc_s = math.exp(-de(a["accent"], b["accent"]) / 20)
    else:
        acc_s = 1.0 if not a["accent"] and not b["accent"] else 0.4
    palette = 0.35 * bg_s + 0.4 * pal_s + 0.25 * acc_s

    r_ink = _ratio(a["ink_share"], b["ink_share"], 0.002)
    r_acc = _ratio(a["accent_share"], b["accent_share"], 0.002)
    ca, cb = (ref_facts or {}).get("chars"), (gen_facts or {}).get("chars")
    r_cov = _ratio(a["coverage"], b["coverage"], 0.01) if "coverage" in a and "coverage" in b else r_ink
    if ca is not None and cb is not None:
        density = 0.4 * r_ink + 0.2 * r_cov + 0.2 * r_acc + 0.2 * _ratio(ca, cb, 5)
    else:
        density = 0.5 * r_ink + 0.25 * r_cov + 0.25 * r_acc

    row_c = max(0.0, _corr(_blur1(np.array(a["rows"])), _blur1(np.array(b["rows"]))))
    match = sum(_iv_iou(_band(a, k), _band(b, k)) for k in ("title", "body", "footer")) / 3
    bands = 0.7 * row_c + 0.3 * match

    parts = {"layout": layout, "palette": palette, "density": density, "bands": bands}
    score = sum(WEIGHTS[k] * v for k, v in parts.items()) * 100
    return {"score": round(score, 1), "parts": {k: round(v * 100, 1) for k, v in parts.items()},
            "differences": _differences(a, b, ca, cb),
            "ref": _brief(a, ca), "gen": _brief(b, cb)}


def _brief(m, chars=None) -> dict:
    tb = next((x["h"] for x in m["bands"] if x["kind"] == "title"), None)
    return {"bg": m["bg"], "accent": m["accent"], "ink_share": m["ink_share"], "accent_share": m["accent_share"],
            "columns": m["columns"], "title_band": tb, "margins": m["margins"], "empty_share": m["empty"]["share"],
            "chars": chars}


def _differences(a, b, ca=None, cb=None, top=6) -> list[str]:
    out = []                                   # (weight, sentence)
    ga, gb = np.array(a["grid"]), np.array(b["grid"])
    pct = lambda v: f"{v * 100:.0f}%"           # noqa: E731

    ia, ib = a["ink_share"], b["ink_share"]
    if max(ia, ib) > 0.01 and abs(ib - ia) / max(ia, 1e-6) >= 0.25 and abs(ib - ia) >= 0.015:
        word = "more" if ib > ia else "less"
        rel = abs(ib - ia) / max(ia, 1e-6)
        amount = f"{ib / ia:.1f}x" if ib > ia and ia > 0 and rel >= 1 else pct(min(rel, 1))
        out.append((rel, f"generated page carries {amount} {word} ink overall ({pct(ib)} vs {pct(ia)} of the page)"))

    halves = {"upper half": (slice(0, GY // 2), slice(None)), "lower half": (slice(GY // 2 + 1, GY), slice(None)),
              "left half": (slice(None), slice(0, GX // 2)), "right half": (slice(None), slice(GX // 2, GX))}
    for axis in (("upper half", "lower half"), ("left half", "right half")):
        best = None
        for nm in axis:
            ra, rb = float(ga[halves[nm]].mean()), float(gb[halves[nm]].mean())
            diff = rb - ra
            if abs(diff) < 0.02:
                continue
            rel = abs(diff) / max(ra, 1e-6)
            if ra < 0.005:
                txt = f"generated page puts ink in the {nm}, the original leaves it nearly empty"
            elif rel < 0.3:
                continue
            else:
                amount = f"{rb / ra:.1f}x" if diff > 0 and rel >= 1 else pct(min(rel, 1))
                txt = f"generated page has {amount} {'more' if diff > 0 else 'less'} ink in the {nm}"
            if not best or rel > best[0]:
                best = (min(rel, 3), txt)
        if best:
            out.append(best)

    sa, sb = a["accent_share"], b["accent_share"]
    if max(sa, sb) >= 0.004 and abs(sb - sa) >= 0.004:
        if sa < 0.001:
            out.append((1.5, f"accent covers {sb * 100:.1f}% of the generated page; the original has almost none"))
        elif sb < 0.001:
            out.append((1.5, f"generated page has almost no accent; the original gives it {sa * 100:.1f}%"))
        elif sb / sa >= 2 or sb / sa <= 0.5:
            r = sb / sa
            txt = f"accent used {r:.1f}x more" if r > 1 else f"accent used {(1 - r) * 100:.0f}% less"
            out.append((abs(math.log(r)), f"{txt} ({sb * 100:.1f}% vs {sa * 100:.1f}% of the page)"))
    if a["accent"] and b["accent"] and de(a["accent"], b["accent"]) > 15:
        out.append((de(a["accent"], b["accent"]) / 30,
                    f"accent colour differs: {b['accent']} vs {a['accent']} (dE {de(a['accent'], b['accent']):.0f})"))
    elif a["accent"] and not b["accent"]:
        out.append((1.2, f"generated page has no accent colour; the original uses {a['accent']}"))
    elif b["accent"] and not a["accent"]:
        out.append((0.8, f"generated page adds an accent colour {b['accent']}; the original has none"))
    if de(a["bg"], b["bg"]) > 6:
        out.append((de(a["bg"], b["bg"]) / 20, f"background differs: {b['bg']} vs {a['bg']}"))

    ma, mb = a.get("margins"), b.get("margins")
    if ma and mb:
        for side in ("left", "right", "top", "bottom"):
            dv = mb[side] - ma[side]
            if abs(dv) > 48:
                out.append((abs(dv) / 150, f"{side} margin {mb[side]}px vs {ma[side]}px in the original"))

    ta, tb_ = _brief(a)["title_band"], _brief(b)["title_band"]
    if ta and not tb_:
        out.append((1.0, f"generated page has no title band; the original's is {ta}px tall"))
    elif tb_ and not ta:
        out.append((0.6, f"generated page has a {tb_}px title band; the original has none"))
    elif ta and tb_ and abs(tb_ - ta) / ta > 0.3 and abs(tb_ - ta) > 20:
        out.append((abs(tb_ - ta) / ta, f"title band {tb_}px tall vs {ta}px in the original"))

    if a["columns"] and b["columns"] and a["columns"] != b["columns"]:
        out.append((0.7, f"{b['columns']} body columns vs {a['columns']} in the original"))

    ea_, eb = a["empty"], b["empty"]
    if eb["share"] - ea_["share"] >= 0.08:
        out.append(((eb["share"] - ea_["share"]) * 5,
                    f"largest empty area is {pct(eb['share'])} of the page at {_where(eb['x'], eb['y'], eb['w'], eb['h'], b['w'], b['h'])}"
                    f" (original {pct(ea_['share'])})"))
    elif ea_["share"] - eb["share"] >= 0.12:
        out.append(((ea_["share"] - eb["share"]) * 3,
                    f"original keeps {pct(ea_['share'])} of the page empty at "
                    f"{_where(ea_['x'], ea_['y'], ea_['w'], ea_['h'], a['w'], a['h'])}; generated fills it"))

    if ca is not None and cb is not None and max(ca, cb) >= 20:
        rel = abs(cb - ca) / max(ca, 1)
        if rel >= 0.3:
            word = "more" if cb > ca else "fewer"
            amount = f"{cb / max(ca, 1):.1f}x" if cb > ca and rel >= 1 else pct(min(rel, 1))
            out.append((rel, f"{amount} {word} characters ({cb} vs {ca})"))
    out.sort(key=lambda x: -x[0])
    return [t for _, t in out[:top]]


# ---------------------------------------------------------------- decks

def _side(x) -> dict:
    """Pages of one side of a comparison: a learned folder, a render folder, a folder of images or one image."""
    p = Path(x)
    if p.is_file():
        return {"name": p.parent.name + "-" + p.stem, "pages": [{"label": p.stem, "png": p, "structure": None}]}
    if (p / "pages.json").exists():
        info = json.loads((p / "pages.json").read_text(encoding="utf-8"))
        pages = [{"label": Path(q["source"]).stem if q.get("source") else Path(q["png"]).stem,
                  "stem": Path(q["png"]).stem, "png": p / q["png"], "structure": q.get("structure"),
                  "pixels": q.get("pixels")} for q in info["pages"] if q.get("png")]
        return {"name": info.get("name") or p.name, "pages": pages}
    folder = p / "slides" if (p / "slides").is_dir() else p
    files = sorted([f for f in folder.iterdir() if f.suffix.lower() in IMG_EXT], key=_natural)
    facts = [None] * len(files)
    deck = folder.parent / "deck.pptx" if folder.name == "slides" else None
    if deck and deck.exists():
        try:
            _, fs = _pptx_facts(deck)
            if len(fs) == len(files):
                facts = fs
        except Exception:                     # noqa: BLE001 - chars are optional
            pass
    name = folder.parent.name if folder.name == "slides" else folder.name
    return {"name": name, "pages": [{"label": f.stem, "png": f, "structure": s} for f, s in zip(files, facts)]}


def _find(side: dict, key: str) -> int:
    pages = side["pages"]
    for attr in ("label", "stem"):
        for i, q in enumerate(pages):
            if q.get(attr) == key:
                return i
    if key.isdigit():
        for attr in ("label", "stem"):
            for i, q in enumerate(pages):
                if str(q.get(attr) or "").isdigit() and int(q[attr]) == int(key):
                    return i
        if 1 <= int(key) <= len(pages):
            return int(key) - 1
    raise KeyError(f"no page '{key}' in {side['name']}")


def parse_pairs(text: str | None):
    """'47:01,48:02' -> [("47", "01"), ("48", "02")]."""
    if not text:
        return None
    out = []
    for tok in re.split(r"[,\s]+", text.strip()):
        if tok:
            a, _, b = tok.partition(":")
            out.append((a.strip(), (b or a).strip()))
    return out


def compare_decks(ref, gen, name: str | None = None, out_root="learned", pairs=None, html_out=None) -> dict:
    """Pair original and generated pages (by index or by `pairs` of page keys) and score each pair.

    Writes learned/<name>/compare.json and an HTML page (html_out or learned/<name>/compare.html).
    """
    rs, gs = _side(ref), _side(gen)
    name = name or rs["name"]
    if pairs:
        idx = [(_find(rs, a), _find(gs, b)) for a, b in pairs]
    else:
        idx = [(i, i) for i in range(min(len(rs["pages"]), len(gs["pages"])))]
    rows = []
    for i, j in idx:
        r, g = rs["pages"][i], gs["pages"][j]
        ma = r["pixels"] if (r.get("pixels") or {}).get("v") == MEASURE_V else measure(r["png"])
        mb = g["pixels"] if (g.get("pixels") or {}).get("v") == MEASURE_V else measure(g["png"])
        res = compare(ma, mb, r.get("structure"), g.get("structure"))
        res.update({"ref_page": r["label"], "gen_page": g["label"], "ref_png": str(r["png"]), "gen_png": str(g["png"])})
        res["_grids"] = (ma["grid"], mb["grid"])
        rows.append(res)
    summary_ = {
        "name": name, "ref": rs["name"], "gen": gs["name"], "pairs": len(rows),
        "created": datetime.now().isoformat(timespec="seconds"),
        "score": round(float(np.mean([r["score"] for r in rows])), 1) if rows else None,
        "parts": {k: round(float(np.mean([r["parts"][k] for r in rows])), 1) for k in WEIGHTS} if rows else {},
        "weights": WEIGHTS, "parts_help": PARTS_HELP,
    }
    root = Path(out_root) / name
    root.mkdir(parents=True, exist_ok=True)
    clean = [{k: v for k, v in r.items() if k != "_grids"} for r in rows]
    (root / "compare.json").write_text(json.dumps({**summary_, "rows": clean}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    out = Path(html_out) if html_out else root / "compare.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_html(summary_, rows), encoding="utf-8")
    return {**summary_, "rows": clean, "json": str(root / "compare.json"), "html": str(out)}


def _uri(path, max_w=1200, q=80) -> str:
    with Image.open(path) as im:
        im = im.convert("RGB")
        if im.width > max_w:
            im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, "JPEG", quality=q, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def _diff_map(ref_png, ga, gb, size=(480, 270)) -> str:
    """The original page, faded, with blue where the render has more ink and orange where it has less."""
    with Image.open(ref_png) as im:
        base = np.asarray(im.convert("L").resize(size, Image.LANCZOS), dtype=np.float64)
    base = 205 + base * 50 / 255
    rgb = np.repeat(base[..., None], 3, axis=2)
    d = np.array(gb, dtype=np.float32) - np.array(ga, dtype=np.float32)
    d = np.asarray(Image.fromarray(d, mode="F").resize(size, Image.BILINEAR), dtype=np.float64)
    alpha = np.clip(np.abs(d) * 1.8, 0, 0.75)[..., None]
    more, less = np.array([25, 113, 194.0]), np.array([232, 89, 12.0])
    col = np.where(d[..., None] > 0, more, less)
    out = rgb * (1 - alpha) + col * alpha
    b = io.BytesIO()
    Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def _grade(s: float) -> tuple[str, str]:
    return ("close", "good") if s >= 80 else ("halfway", "mid") if s >= 60 else ("far", "bad")


CSS = """
:root{--bg:#F4F4F2;--panel:#FFFFFF;--ink:#1B1B1F;--muted:#62626B;--line:#E2E2E5;--track:#ECECEF;
--good:#2B8A3E;--mid:#A86200;--bad:#C92A2A;--more:#1971C2;--less:#E8590C;--chip:#F0F0F2}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#121214;--panel:#1B1B1F;--ink:#EDEDF0;
--muted:#A3A3AD;--line:#2D2D34;--track:#2A2A31;--good:#51CF66;--mid:#FCC419;--bad:#FF6B6B;--more:#4DABF7;
--less:#FF922B;--chip:#26262C}}
:root[data-theme="dark"]{--bg:#121214;--panel:#1B1B1F;--ink:#EDEDF0;--muted:#A3A3AD;--line:#2D2D34;--track:#2A2A31;
--good:#51CF66;--mid:#FCC419;--bad:#FF6B6B;--more:#4DABF7;--less:#FF922B;--chip:#26262C}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
main{max-width:1560px;margin:0 auto;padding:36px 24px 72px}
h1{font-size:28px;line-height:1.2;margin:0 0 6px;font-weight:700;letter-spacing:-.01em}
h2{font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:0 0 10px}
.meta{color:var(--muted);font-size:14px;margin:0}
.meta b{color:var(--ink);font-weight:600}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px}
.summary{display:grid;grid-template-columns:200px minmax(0,1fr);gap:32px;align-items:start;padding:24px 28px;margin:24px 0 16px}
.total .n{font-size:64px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.total .of{color:var(--muted);font-size:14px;margin-top:8px}
.total .scale{color:var(--muted);font-size:12px;margin-top:14px;line-height:1.5}
.parts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:22px}
.part .k{display:flex;justify-content:space-between;align-items:baseline;font-size:13px;font-weight:600;
text-transform:uppercase;letter-spacing:.06em}
.part .k span:last-child{font-size:22px;letter-spacing:0;font-variant-numeric:tabular-nums}
.part p{margin:8px 0 0;font-size:13px;color:var(--muted);line-height:1.45}
.bar{height:6px;background:var(--track);border-radius:3px;overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;border-radius:3px}
.good{color:var(--good)}.mid{color:var(--mid)}.bad{color:var(--bad)}
.bar i.good{background:var(--good)}.bar i.mid{background:var(--mid)}.bar i.bad{background:var(--bad)}
.index{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 28px}
.index a{display:inline-flex;align-items:baseline;gap:8px;padding:6px 12px;border-radius:999px;background:var(--panel);
border:1px solid var(--line);color:var(--ink);text-decoration:none;font-size:13px}
.index a:hover{border-color:var(--muted)}
.index a b{font-variant-numeric:tabular-nums}
.pair{padding:18px 20px 20px;margin:0 0 22px;scroll-margin-top:16px}
.phead{display:flex;justify-content:space-between;align-items:center;gap:16px;margin:0 0 14px}
.phead .ids{font-size:15px;color:var(--muted)}
.phead .ids b{color:var(--ink);font-weight:650}
.sc{display:flex;align-items:center;gap:10px}
.sc .n{font-size:36px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums}
.tag{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--chip)}
.imgs{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
figure{margin:0;min-width:0}
figure img{width:100%;display:block;border-radius:8px;border:1px solid var(--line);background:#fff}
figcaption{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:0 0 6px}
.detail{display:grid;grid-template-columns:220px minmax(0,300px) minmax(0,1fr);gap:28px;margin-top:18px;
padding-top:16px;border-top:1px solid var(--line);align-items:start}
.mini{display:grid;grid-template-columns:64px minmax(0,1fr) 28px;gap:7px 8px;align-items:center;font-size:13px}
.mini .bar{margin:0}
.mini span:last-child{text-align:right;font-variant-numeric:tabular-nums}
.map img{width:100%;display:block;border-radius:6px;border:1px solid var(--line)}
.legend{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:12px;color:var(--muted);margin-top:6px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
ul.diff{margin:0;padding-left:18px;font-size:14px}
ul.diff li{margin:0 0 5px}
.none{color:var(--muted);font-size:14px;margin:0}
@media (max-width:1100px){.parts{grid-template-columns:repeat(2,minmax(0,1fr))}
.detail{grid-template-columns:200px minmax(0,1fr)}.detail .diffs{grid-column:1/-1}}
@media (max-width:700px){main{padding:22px 16px 48px}.summary{grid-template-columns:minmax(0,1fr);padding:20px}
.parts,.imgs,.detail{grid-template-columns:minmax(0,1fr)}.pair{padding:14px}}
"""


def _html(s: dict, rows: list[dict]) -> str:
    from html import escape as e

    def bar(v):
        return f'<div class="bar"><i class="{_grade(v)[1]}" style="width:{max(2, min(100, v)):.0f}%"></i></div>'

    parts = "".join(
        f'<div class="part"><div class="k"><span>{k}</span><span class="{_grade(s["parts"][k])[1]}">'
        f'{s["parts"][k]:.0f}</span></div>{bar(s["parts"][k])}<p>{e(PARTS_HELP[k][0].upper() + PARTS_HELP[k][1:])}. '
        f'Weight {int(WEIGHTS[k] * 100)}%.</p></div>' for k in WEIGHTS) if rows else ""
    lab, cls = _grade(s["score"] or 0)
    total = f"{s['score']:.0f}" if rows else "-"
    head = (f'<header><h1>Render vs original</h1><p class="meta">Original <b>{e(s["ref"])}</b> &middot; generated '
            f'<b>{e(s["gen"])}</b> &middot; {s["pairs"]} page pairs &middot; {e(s["created"].replace("T", " "))}</p></header>'
            f'<section class="card summary"><div class="total"><div class="n {cls}">'
            f'{total}</div>'
            f'<div class="of">mean score of 100 &middot; {lab}</div>'
            f'<div class="scale">80 and up: close. 60 to 79: halfway. Below 60: far. A page against itself scores 100.</div>'
            f'</div><div class="parts">{parts}</div></section>')
    index = "".join(f'<a href="#p{i + 1}"><span>{e(r["ref_page"])} &middot; {e(r["gen_page"])}</span>'
                    f'<b class="{_grade(r["score"])[1]}">{r["score"]:.0f}</b></a>' for i, r in enumerate(rows))
    body = [f'<nav class="index" aria-label="Page pairs">{index}</nav>'] if rows else []
    for i, r in enumerate(rows):
        lab, cls = _grade(r["score"])
        mini = "".join(f'<span>{k}</span>{bar(v)}<span>{v:.0f}</span>' for k, v in r["parts"].items())
        diffs = "".join(f"<li>{e(d)}</li>" for d in r["differences"])
        diffs = f'<ul class="diff">{diffs}</ul>' if diffs else '<p class="none">No large differences found.</p>'
        ga, gb = r["_grids"]
        body.append(
            f'<section class="card pair" id="p{i + 1}">'
            f'<div class="phead"><div class="ids">Original <b>{e(r["ref_page"])}</b> &middot; generated '
            f'<b>{e(r["gen_page"])}</b></div><div class="sc"><span class="tag {cls}">{lab}</span>'
            f'<span class="n {cls}">{r["score"]:.0f}</span></div></div>'
            f'<div class="imgs"><figure><figcaption>Original</figcaption>'
            f'<img src="{_uri(r["ref_png"])}" alt="original page {e(r["ref_page"])}" loading="lazy"></figure>'
            f'<figure><figcaption>Generated</figcaption>'
            f'<img src="{_uri(r["gen_png"])}" alt="generated page {e(r["gen_page"])}" loading="lazy"></figure></div>'
            f'<div class="detail"><div><h2>Parts</h2><div class="mini">{mini}</div></div>'
            f'<div class="map"><h2>Where the ink differs</h2>'
            f'<img src="{_diff_map(r["ref_png"], ga, gb)}" alt="ink difference map over the original" loading="lazy">'
            f'<div class="legend"><span><i class="sw" style="background:var(--more)"></i>generated has more</span>'
            f'<span><i class="sw" style="background:var(--less)"></i>generated has less</span></div></div>'
            f'<div class="diffs"><h2>Differences</h2>{diffs}</div></div></section>')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>Render vs original</title><style>{CSS}</style></head><body><main>{head}{"".join(body)}'
            '</main></body></html>')
