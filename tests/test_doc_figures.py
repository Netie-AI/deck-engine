"""Doc figures taller than a page are scaled to fit one page with their caption, in the PDF and
the DOCX alike (#91). Before, Chrome sliced them across two pages and left their heading alone
on the page before. The last test lays the doc out in Chrome. Data is fictional (the memo example)."""
import copy
import io
import re
import zipfile

from conftest import load
from deck_engine import docs, docx_out
from deck_engine.style import load_pack


def _tall():
    spec = copy.deepcopy(load("doc-memo.json"))
    next(b for b in spec["body"] if b["type"] == "chart")["ratio"] = 2.0
    spec["body"].insert(2, {"type": "image", "art": "mountains", "ratio": 1.9, "caption": "Tall fictional art"})
    return spec


def _pages_text(pdf: bytes) -> list[str]:
    try:
        import pypdfium2 as pdfium
        d = pdfium.PdfDocument(pdf)
        return [d[i].get_textpage().get_text_range() for i in range(len(d))]
    except ImportError:
        import pymupdf
        return [p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf")]


def test_fig_scale_keeps_room_for_the_caption():
    memo = load_pack("memo")                                  # 22 mm margins: 253 mm text block
    room = (297 - 44 - docs.FIG_ROOM_MM) * docs.MM
    assert docs.fig_scale(memo, 600, 300) == 1.0
    assert abs(docs.fig_scale(memo, 600, room * 2) - 0.5) < 1e-9
    gov = load_pack("gov-official")                           # deeper margins, less room
    assert docs.fig_scale(gov, 600, room) < 1.0


def test_html_and_docx_draw_tall_figures_at_the_same_scale():
    spec = _tall()
    html, info = docs.build_html(spec)
    k = {f["i"]: f["scale"] for f in info["figures"]}
    assert 0.6 < k[2] < 0.8 and 0.6 < k[5] < 0.8 and k[2] != k[5]
    col_px = (210 - 44) * docs.MM
    assert f'data-fig="5" style="width:{col_px * k[5]:.0f}px;' in html
    assert re.search(r'data-fig="2"><img [^>]*style="width:%.0fpx' % (col_px * k[2]), html)
    small, sinfo = docs.build_html(load("doc-memo.json"))
    assert all(f["scale"] == 1.0 for f in sinfo["figures"])
    png = io.BytesIO()
    from PIL import Image
    Image.new("RGB", (40, 80)).save(png, "PNG")
    data, _ = docx_out.build(spec, info["pack"], info, {2: png.getvalue(), 5: png.getvalue()}, None)
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    cx = [int(x) for x in re.findall(r'<wp:extent cx="(\d+)"', xml)]
    assert [round(c / 36000, 1) for c in cx] == [round(166 * k[2], 1), round(166 * k[5], 1)]   # EMU per mm


def test_review_warns_with_the_scale():
    spec = _tall()
    rep = docs.render(spec, formats=("pdf",))["report"]
    warns = [i["msg"] for i in rep["issues"] if i["rule"] == "figure_height"]
    assert len(warns) == 2 and warns[0].startswith("body[2]: image is taller") and warns[1].startswith("body[5]: chart")


def test_no_page_holds_only_a_slice_of_a_figure():
    """Every page has text of its own besides the running header and the page number."""
    res = docs.render(_tall(), formats=("pdf",))
    assert res["report"]["fails"] == 0
    pages = [{x.strip() for x in t.splitlines() if x.strip()} for t in _pages_text(res["files"]["doc.pdf"])]
    seen = {}
    for p in pages:
        for x in p:
            seen[x] = seen.get(x, 0) + 1
    own = [[x for x in p if seen[x] == 1 and not re.fullmatch(r"[\W\d_]*", x)] for p in pages]
    assert all(own), [len(o) for o in own]
    bridge = next(i for i, p in enumerate(pages) if any("Bridge" in x for x in p))
    assert any(x.startswith("Figure 2") for x in pages[bridge])           # heading on its chart's page
