"""Read PDFs: page text, page pictures, fonts, text runs. The one place the engine opens a PDF.

Built on pypdfium2 (Apache-2.0 / BSD-3, PDFium inside). It replaced PyMuPDF (AGPL-3.0) so the
engine carries no AGPL package. Every caller goes through these functions; nothing else imports
pypdfium2.
"""
from __future__ import annotations

import ctypes
import io
import math
import statistics
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw


def open_pdf(src) -> pdfium.PdfDocument:
    """A PDF from bytes or a path. Close it with .close() or use it in a with block."""
    if isinstance(src, (bytes, bytearray)):
        return pdfium.PdfDocument(bytes(src))
    return pdfium.PdfDocument(str(Path(src)))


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


def fonts(doc) -> list[str]:
    """Names of the fonts text is drawn with, subset tags dropped, sorted."""
    seen = set()
    for i in range(len(doc)):
        for o in doc[i].get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            name = _font_name(raw.FPDFTextObj_GetFont(o.raw))
            if name:
                seen.add(name)
    return sorted(seen)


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
