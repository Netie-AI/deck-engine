"""Read PDFs: page text, page pictures, fonts, text runs. The one place the engine opens a PDF.

Built on pypdfium2 (Apache-2.0 / BSD-3, PDFium inside). It replaced PyMuPDF (AGPL-3.0) so the
engine carries no AGPL package. Every caller goes through these functions; nothing else imports
pypdfium2.
"""
from __future__ import annotations

import ctypes
import functools
import io
import math
import statistics
import threading
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw


# PDFium is one library with one state: two documents read in two threads at the same moment fail ("Failed to load page") or crash the process.
LOCK = threading.RLock()


def alone(fn):
    """For a function that uses pypdfium2 itself: one at a time."""
    @functools.wraps(fn)
    def run(*a, **k):
        with LOCK:
            return fn(*a, **k)
    return run


class Pdf(pdfium.PdfDocument):
    """In a with block nobody else touches PDFium."""

    def __enter__(self):
        LOCK.acquire()
        return self

    def __exit__(self, *_):
        try:
            self.close()
        finally:
            LOCK.release()


@alone
def open_pdf(src) -> pdfium.PdfDocument:
    """A PDF from bytes or a path. Use it in a with block (then it is safe beside other threads) or close it with .close()."""
    if isinstance(src, (bytes, bytearray)):
        return Pdf(bytes(src))
    return Pdf(str(Path(src)))


def page_text(page) -> str:
    """All text on the page in reading order, lines split by newline."""
    tp = page.get_textpage()
    try:
        return tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
    finally:
        tp.close()


def _join(chars):
    """chars: [(ch, left, right, space_before)]. Letter-spaced text (most pairs carry a generated
    space) keeps a space only where the gap is well above the line's own letter gap, so tracked
    "30 NOVEMBER" never reads "3 0 N O V...". A digit and its % stay together."""
    if not chars:
        return ""
    pairs = len(chars) - 1
    flagged = [k for k in range(1, len(chars)) if chars[k][3]]
    tracked = pairs >= 4 and len(flagged) > 0.6 * pairs
    if tracked:
        gaps = [chars[k][1] - chars[k - 1][2] for k in flagged]
        cut = 1.6 * statistics.median(gaps)
    out = []
    for k, (ch, l, r, sp) in enumerate(chars):
        if k and sp and (not tracked or l - chars[k - 1][2] > cut) and not (ch in "%‰" and chars[k - 1][0].isdigit()):
            out.append(" ")
        out.append(ch)
    return "".join(out).strip()


def page_lines(page, gap: float = 1.2) -> list[str]:
    """The page's text as visual lines, for page_text. Chrome places every glyph on its own, so
    PDFium's own line breaks can glue two short lines ("2" over "1" reads "21"). Here characters
    join while they share a baseline and move right; a jump back, a new baseline or a gap wider
    than `gap` em starts a new line (table cells, a header's left and right parts). Word spaces are
    PDFium's generated ones (Chrome writes no space glyphs), except inside letter-spaced text."""
    tp = page.get_textpage()
    try:
        lines, cur, last, space = [], [], None, False
        x, y = ctypes.c_double(), ctypes.c_double()

        def flush():
            s = _join(cur)
            if s:
                lines.append(s)
            cur.clear()
        for i in range(tp.count_chars()):
            ch = tp.get_text_range(i, 1)
            if not ch.strip():
                space = space or ch == " "
                continue
            size = raw.FPDFText_GetFontSize(tp.raw, i) or 10
            raw.FPDFText_GetCharOrigin(tp.raw, i, x, y)
            l, b, r, t = tp.get_charbox(i)
            if last is not None:
                lx, ly, lr, lsize = last
                if abs(y.value - ly) > 0.4 * max(size, lsize) or l < lx - 0.5 * lsize or l - lr > gap * max(size, lsize):
                    flush()
                    space = False
            cur.append((ch, l, r, space and bool(cur)))
            space = False
            last = (l, y.value, r, size)
        flush()
        return lines
    finally:
        tp.close()


def texts(doc) -> list[str]:
    return [page_text(doc[i]) for i in range(len(doc))]


def page_size(page) -> tuple[float, float]:
    """Width and height in points."""
    w, h = page.get_size()
    return float(w), float(h)


def render_png(page, *, width: int | None = None, dpi: float | None = None) -> bytes:
    """The page as PNG bytes, either `width` pixels wide or at `dpi`. No alpha (white paper)."""
    if width:
        scale = width / (page_size(page)[0] or 1)
    else:
        scale = (dpi or 72) / 72
    img = page.render(scale=scale, may_draw_forms=True).to_pil().convert("RGB")
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def save_png(page, path, *, width: int | None = None, dpi: float | None = None) -> Path:
    p = Path(path)
    p.write_bytes(render_png(page, width=width, dpi=dpi))
    return p


def _font_name(font) -> str:
    n = raw.FPDFFont_GetBaseFontName(font, None, 0)
    if n <= 1:
        n = raw.FPDFFont_GetFamilyName(font, None, 0)
        if n <= 1:
            return ""
        buf = ctypes.create_string_buffer(n)
        raw.FPDFFont_GetFamilyName(font, buf, n)
    else:
        buf = ctypes.create_string_buffer(n)
        raw.FPDFFont_GetBaseFontName(font, buf, n)
    name = buf.value.decode("utf-8", "replace")
    return name.split("+", 1)[-1]          # drop the subset tag (ABCDEF+)


def _obj_text(obj, tp) -> str:
    n = raw.FPDFTextObj_GetText(obj.raw, tp.raw, None, 0)
    if n <= 2:
        return ""
    buf = ctypes.create_string_buffer(n)
    raw.FPDFTextObj_GetText(obj.raw, tp.raw, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), n)
    return buf.raw[:n - 2].decode("utf-16-le", "replace")


def _fill(obj) -> str:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not raw.FPDFPageObj_GetFillColor(obj.raw, r, g, b, a):
        return "#000000"
    return "#%02X%02X%02X" % (r.value, g.value, b.value)


def text_runs(page) -> list[dict]:
    """One entry per text object: text, size (points, after the object's transform), font, color."""
    tp = page.get_textpage()
    out = []
    try:
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            sz = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(o.raw, sz)
            m = o.get_matrix()
            k = math.sqrt(abs(m.a * m.d - m.b * m.c)) or 1.0
            out.append({"text": _obj_text(o, tp), "size": sz.value * k,
                        "font": _font_name(raw.FPDFTextObj_GetFont(o.raw)), "color": _fill(o)})
    finally:
        tp.close()
    return out


def _top_box(obj, h: float) -> tuple[float, float, float, float]:
    """An object's bounds as (x0, y0, x1, y1) in points, y measured down from the top."""
    l, b, r, t = obj.get_bounds()
    return l, h - t, r, h - b


def text_blocks(page) -> list[dict]:
    """Text grouped into blocks: runs side by side make a line, lines stacked close with a similar
    size make a block. Each: text (lines split by newline), size (points), color, box (x0, y0, x1, y1
    in points from the top left)."""
    h = page_size(page)[1]
    tp = page.get_textpage()
    runs = []
    try:
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            t = _obj_text(o, tp)
            if not t.strip():
                continue
            sz = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(o.raw, sz)
            m = o.get_matrix()
            size = sz.value * (math.sqrt(abs(m.a * m.d - m.b * m.c)) or 1.0)
            runs.append({"text": t, "size": size, "color": _fill(o), "box": list(_top_box(o, h))})
    finally:
        tp.close()
    lines: list[dict] = []
    for r in sorted(runs, key=lambda r: (round(r["box"][1]), r["box"][0])):
        x0, y0, x1, y1 = r["box"]
        for ln in lines:
            lx0, ly0, lx1, ly1 = ln["box"]
            overlap = min(y1, ly1) - max(y0, ly0)
            gap = x0 - lx1
            if overlap >= 0.5 * min(y1 - y0, ly1 - ly0) and -1 <= gap < max(r["size"], ln["size"]):
                ln["text"] += ("" if gap < 0.15 * r["size"] else " ") + r["text"]
                ln["box"] = [min(lx0, x0), min(ly0, y0), max(lx1, x1), max(ly1, y1)]
                ln["size"] = max(ln["size"], r["size"])
                break
        else:
            lines.append(dict(r))
    blocks: list[dict] = []
    for ln in sorted(lines, key=lambda ln: (ln["box"][1], ln["box"][0])):
        x0, y0, x1, y1 = ln["box"]
        for bl in blocks:
            bx0, by0, bx1, by1 = bl["box"]
            ratio = ln["size"] / (bl["size"] or 1)
            if 0 <= y0 - by1 < 0.8 * ln["size"] and x0 < bx1 and x1 > bx0 and 0.7 <= ratio <= 1.43:
                bl["text"] += "\n" + ln["text"]
                bl["box"] = [min(bx0, x0), by0, max(bx1, x1), max(by1, y1)]
                bl["size"] = max(bl["size"], ln["size"])
                break
        else:
            blocks.append(dict(ln))
    return blocks


def images(page) -> list[dict]:
    """Pictures drawn on the page: png (bytes) and box (x0, y0, x1, y1 in points from the top left).
    A picture PDFium cannot decode is skipped."""
    h = page_size(page)[1]
    out = []
    for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        try:
            b = io.BytesIO()
            o.get_bitmap().to_pil().convert("RGB").save(b, "PNG")
            out.append({"png": b.getvalue(), "box": _top_box(o, h)})
        except Exception:
            continue
    return out


def remove_text(page) -> int:
    """Take the text objects off the page (pictures and vector art stay), so a render shows the
    blank layout. Changes the open document in memory only; returns how many were removed. Close
    any text page of this page first. Text PDFium refuses to remove stays (counted out)."""
    n = 0
    for o in list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT])):
        try:
            page.remove_obj(o)
            n += 1
        except pdfium.PdfiumError:
            continue
    if n:
        page.gen_content()
    return n


def save_jpg(page, path, *, width: int, quality: int = 85) -> Path:
    """The page as a JPEG `width` pixels wide."""
    p = Path(path)
    page.render(scale=width / (page_size(page)[0] or 1), may_draw_forms=True).to_pil().convert("RGB").save(p, quality=quality)
    return p


def fonts(doc) -> list[str]:
    """Names of the fonts text is drawn with, subset tags dropped, sorted."""
    seen = set()
    for i in range(len(doc)):
        for o in doc[i].get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            name = _font_name(raw.FPDFTextObj_GetFont(o.raw))
            if name:
                seen.add(name)
    return sorted(seen)


def page_fill(page, top_pt: float, bottom_pt: float) -> float:
    """How far down the text area the page is drawn: 0 for an empty page, 1 when ink reaches the
    bottom margin. The text area is the page less `top_pt` and `bottom_pt`; headers, footers and
    page numbers in the margins are not counted, nor a background as tall as the text area (Chrome
    paints the body box on every page)."""
    w, h = page_size(page)
    hi, lo = h - top_pt, bottom_pt
    low = hi
    for o in page.get_objects():
        try:
            l, b, r, t = o.get_bounds()
        except Exception:
            continue
        if t > hi + 1 or b < lo - 1 or t <= b or (t >= hi - 1 and b <= lo + 1):
            continue
        low = min(low, b)
    return round(max(0.0, min(1.0, (hi - low) / max(hi - lo, 1))), 3)


def count_objects(page, kind: str) -> int:
    """How many 'image' or 'path' objects the page draws (form XObjects included)."""
    t = {"image": raw.FPDF_PAGEOBJ_IMAGE, "path": raw.FPDF_PAGEOBJ_PATH}[kind]
    return sum(1 for _ in page.get_objects(filter=[t]))


def save_pages(src, out, *, width: int, limit: int) -> int:
    """Pages 1..limit of a PDF as out/01.png, 02.png, ... `width` pixels wide. Returns how many."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    with open_pdf(src) as doc:
        for i, page in enumerate(doc):
            if i >= limit:
                break
            save_png(page, out / f"{i + 1:02d}.png", width=width)
            n += 1
    return n
