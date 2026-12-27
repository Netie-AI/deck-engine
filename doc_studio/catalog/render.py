"""Build HTML, print a PDF through Chrome, shoot PNG pages, run the catalog checks."""
from __future__ import annotations

import json
from pathlib import Path

from .check import MEASURE_JS, check, check_html
from .html import build as build_html
from .plan import plan
from .schema import validate


class CatalogError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


class QualityError(RuntimeError):
    def __init__(self, report):
        super().__init__(f"{report['fails']} catalog check(s) failed")
        self.report = report


def contact_sheet(pngs: list[bytes], cols=4, w=480) -> bytes:
    """Same sheet as deck_engine.engine.contact_sheet, kept here so a catalog render
    does not import the deck engine (python-pptx and the critic)."""
    import io
    from PIL import Image
    ims = [Image.open(io.BytesIO(p)).convert("RGB") for p in pngs]
    h = round(w * ims[0].height / ims[0].width) if ims else 270
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * 16, rows * h + (rows + 1) * 16), (59, 63, 69))
    for k, im in enumerate(ims):
        r, c = divmod(k, cols)
        sheet.paste(im.resize((w, h), Image.LANCZOS), (16 + c * (w + 16), 16 + r * (h + 16)))
    b = io.BytesIO()
    sheet.save(b, "PNG", compress_level=6)
    return b.getvalue()


def build(data: dict) -> dict:
    errs = validate(data)
    if errs:
        raise CatalogError(errs)
    planned = plan(data)
    html = build_html(data, planned)
    return {"html": html, "planned": planned, "issues": check_html(data, html, planned)}


def render(data: dict, out_dir=None, formats=("pdf", "png", "html"), strict=False) -> dict:
    from deck_engine import browser as BR

    got = build(data)
    html, planned = got["html"], got["planned"]
    w_mm, h_mm = planned["size_mm"]
    w_px = max(400, round(w_mm * 96 / 25.4))
    h_px = max(400, round(h_mm * 96 / 25.4))
    files: dict[str, bytes] = {}
    with BR.session(scale=1) as page:
        page.set_viewport_size({"width": min(w_px, 2000), "height": min(h_px, 2800)})
        BR.load(page, html)
        layout = page.evaluate(MEASURE_JS)
        pdf = page.pdf(prefer_css_page_size=True, print_background=True)
    report = check(data, html=html, pdf=pdf, layout=layout, planned=planned)
    report["layout"] = layout
    if "html" in formats:
        files["catalog.html"] = html.encode("utf-8")
    if "pdf" in formats:
        files["catalog.pdf"] = pdf
    if "png" in formats:
        from deck_engine import pdfread
        pngs = []
        with pdfread.open_pdf(pdf) as d:
            for i in range(len(d)):
                b = pdfread.render_png(d[i], dpi=110)
                pngs.append(b)
                files[f"pages/{i + 1:02d}.png"] = b
        cols = 4 if w_mm <= 220 else 3
        files["contact.png"] = contact_sheet(pngs, cols=cols, w=360)
    files["report.json"] = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    files["plan.json"] = json.dumps({"pages": planned["pages"], "contents": planned["contents"],
                                     "look": planned["look"], "size_mm": list(planned["size_mm"])},
                                    ensure_ascii=False, indent=2).encode("utf-8")
    if strict and not report["ok"]:
        raise QualityError(report)
    if out_dir:
        out = Path(out_dir)
        old = out / "pages"
        if old.is_dir():
            for leftover in old.glob("*.png"):
                leftover.unlink()
        for name, blob in files.items():
            p = out / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(blob)
    return {"report": report, "files": files, "planned": planned}
