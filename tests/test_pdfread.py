"""pdfread: the engine's one PDF reader (pypdfium2). No browser; runs in CI."""
import io
from pathlib import Path

from PIL import Image

from conftest import ROOT, make_pdf
from deck_engine import pdfread

PAGES = [
    {"text": [(72, 720, 24, "Chapter one 2025"), (72, 690, 12, "Revenue 4,402.75 and 12 sites")],
     "color": (200, 30, 40)},
    {"rect": (40, 40, 400, 300, (204, 25, 25))},
]


def test_text_size_and_page_count():
    with pdfread.open_pdf(make_pdf(PAGES)) as d:
        assert len(d) == 2
        texts = pdfread.texts(d)
        assert "Chapter one 2025" in texts[0] and "Revenue 4,402.75 and 12 sites" in texts[0]
        assert texts[0].index("Chapter") < texts[0].index("Revenue")
        assert texts[1].strip() == ""
        assert pdfread.page_size(d[0]) == (612.0, 792.0)


def test_text_runs_carry_size_font_and_colour():
    with pdfread.open_pdf(make_pdf(PAGES)) as d:
        runs = pdfread.text_runs(d[0])
        assert [r["text"] for r in runs] == ["Chapter one 2025", "Revenue 4,402.75 and 12 sites"]
        assert [round(r["size"]) for r in runs] == [24, 12]
        assert {r["font"] for r in runs} == {"Helvetica"}
        assert {r["color"] for r in runs} == {"#C81E28"}
        assert pdfread.fonts(d) == ["Helvetica"]


def test_objects_and_render(tmp_path):
    with pdfread.open_pdf(make_pdf(PAGES)) as d:
        assert pdfread.count_objects(d[1], "path") == 1
        assert pdfread.count_objects(d[0], "path") == 0
        assert pdfread.count_objects(d[0], "image") == 0
        im = Image.open(io.BytesIO(pdfread.render_png(d[1], width=306)))
        assert im.size == (306, 396) and im.mode == "RGB"
        # the rect is drawn in red, the corner stays paper white
        assert im.getpixel((100, 300))[0] > 180 and im.getpixel((100, 300))[1] < 60
        assert im.getpixel((300, 5)) == (255, 255, 255)
        im = Image.open(io.BytesIO(pdfread.render_png(d[0], dpi=144)))
        assert im.size == (1224, 1584)


def test_save_pages_from_path_with_limit(tmp_path):
    src = tmp_path / "in.pdf"
    src.write_bytes(make_pdf(PAGES))
    out = tmp_path / "png"
    assert pdfread.save_pages(src, out, width=200, limit=1) == 1
    assert sorted(p.name for p in out.iterdir()) == ["01.png"]
    assert Image.open(out / "01.png").width == 200


def test_learn_reads_pdf_structure(tmp_path):
    from deck_engine import learn
    src = tmp_path / "deck.pdf"
    src.write_bytes(make_pdf(PAGES))
    deck, pages = learn._pdf_facts(src)
    assert deck == {"slides": 2, "page_pt": [612.0, 792.0]}
    p = pages[0]
    assert p["chars"] == len("Chapterone2025") + len("Revenue4,402.75and12sites")
    assert p["numbers"] == 3
    assert p["fonts"] == {"Helvetica": p["chars"]}
    assert set(p["font_px"]) == {str(round(24 * 1920 / 612)), str(round(12 * 1920 / 612))}
    assert p["colors"] == {"#C81E28": p["chars"]}
    assert pages[1]["drawings"] == 1 and pages[1]["chars"] == 0


def test_no_agpl_pdf_library():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pymupdf" not in req and "fitz" not in req and "pypdfium2" in req
    for p in [f for d in ("deck_engine", "app_studio", "doc_studio", "vid_engine", "tests") for f in (ROOT / d).rglob("*.py")]:
        if p.name == Path(__file__).name:
            continue
        src = p.read_text(encoding="utf-8")
        assert "import pymupdf" not in src and "import fitz" not in src, p


def test_text_blocks_and_blank_page(tmp_path):
    with pdfread.open_pdf(make_pdf(PAGES)) as d:
        bl = pdfread.text_blocks(d[0])
        assert [b["text"] for b in bl] == ["Chapter one 2025", "Revenue 4,402.75 and 12 sites"]
        assert [round(b["size"]) for b in bl] == [24, 12] and bl[0]["color"] == "#C81E28"
        x0, y0, x1, y1 = bl[0]["box"]
        assert 70 <= x0 < x1 and 792 - 720 - 26 < y0 < y1 < 792 - 720 + 8
        assert pdfread.remove_text(d[0]) == 2 and pdfread.page_text(d[0]).strip() == ""
        assert pdfread.remove_text(d[1]) == 0 and pdfread.count_objects(d[1], "path") == 1


def test_kb_extract_explode_pdf(tmp_path):
    from deck_engine.studio import kb_extract
    src = tmp_path / "in.pdf"
    src.write_bytes(make_pdf(PAGES))
    out = tmp_path / "kb"
    st = kb_extract.explode_pdf(src, out, "set", "item", kb_extract.Assets(out), {})
    assert st["pages"] == 2 and st["new"] == 2
    d = out / "set" / "item"
    assert {p.name for p in d.glob("p001.*")} == {"p001.json", "p001.text.json", "p001.page.jpg", "p001.blank.jpg"}
    page, blank = Image.open(d / "p001.page.jpg"), Image.open(d / "p001.blank.jpg")
    assert page.width == blank.width == 1280
    # the red title is on the page picture and gone from the blank one
    def red(im):
        import numpy as np
        a = np.asarray(im.convert("RGB")).astype(int)
        return int(((a[..., 0] > 150) & (a[..., 1] < 90) & (a[..., 2] < 90)).sum())
    assert red(page) > 100 and red(blank) < 10
    import json
    spec = json.loads((d / "p001.json").read_text("utf-8"))
    assert len(spec["slots"]) == 2 and spec["size"] == [1280, round(1280 * 792 / 612)]
def _spaced(text, x, y, size, step):
    """One text object per character, `step` points apart (advance plus about 1.5 pt): how Chrome prints letter-spaced text."""
    return [(x + k * step, y, size, ch) for k, ch in enumerate(text) if ch != " "]


def test_page_lines_splits_short_lines_and_reads_tracked_text_whole():
    pdf = make_pdf([{"text": [(72, 720, 11, "2"), (72, 702, 11, "1"), (72, 680, 11, "Total 1,050 and 91.5%"),
                              (72, 600, 11, "Left"), (400, 600, 11, "Right")]
                     + _spaced("30 NOV 2026", 72, 560, 8.5, 6.5)}])
    with pdfread.open_pdf(pdf) as d:
        lines = pdfread.page_lines(d[0])
    assert lines[:3] == ["2", "1", "Total 1,050 and 91.5%"]       # PDFium's own text reads "21"
    assert lines[3:5] == ["Left", "Right"]                          # a wide gap is a new line
    assert lines[5] == "30 NOV 2026"                                # not "3 0 N O V 2 0 2 6"
