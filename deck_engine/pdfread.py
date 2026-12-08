"""Read PDFs: page text, page pictures, fonts, text runs. The one place the engine opens a PDF.

Built on pypdfium2 (Apache-2.0 / BSD-3, PDFium inside). It replaced PyMuPDF (AGPL-3.0) so the
engine carries no AGPL package. Every caller goes through these functions; nothing else imports
pypdfium2.
"""
from __future__ import annotations

import ctypes
import io
import math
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
