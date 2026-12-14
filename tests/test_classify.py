"""Template lane: the per-slide classifier (studio/classify.py). Decks are built here with fictional content."""
import io
import json

import pytest

from deck_engine.studio import classify, learn


def build(slides) -> bytes:
    """slides: list of lists of (x, y, w, h, text, size_pt, colour or None, font or None, fill or None) in EMU of a 16:9 page."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    for boxes in slides:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for x, y, w, h, text, size, colour, font, fill in boxes:
            tb = s.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
            if fill:
                tb.fill.solid()
                tb.fill.fore_color.rgb = RGBColor.from_string(fill)
            for i, line in enumerate(text.split("\n")):
                p = tb.text_frame.paragraphs[0] if i == 0 else tb.text_frame.add_paragraph()
                r = p.add_run()
                r.text = line
                r.font.size = Pt(size)
                if colour:
                    r.font.color.rgb = RGBColor.from_string(colour)
                if font:
                    r.font.name = font
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


RED, YAHEI = "C7000B", "Microsoft YaHei"
TITLE = (500000, 300000, 11000000, 600000)


def good_cards(colour=RED, font=YAHEI):
    out = [(*TITLE, "Three moves for the fictional plan", 28, colour, font, None)]
    for k in range(3):
        out.append((500000 + k * 3800000, 1500000, 3400000, 2600000, "Owner named\nDate agreed\nBudget held", 18, "1A1A1C", font, None))
    return out


def bad_page():
    return [(*TITLE, "A crowded fictional page", 28, "C8C8C8", "Calibri", None),               # pale grey on white
            (300000, 1300000, 1500000, 400000, "word " * 120, 6, "D0D0D0", "Calibri", None),      # 6 pt, far too long for its box
            (11500000, 5000000, 2000000, 1000000, "Off the edge", 14, "1A1A1C", "Calibri", None)]  # past the right edge


@pytest.fixture
def deck():
    blob = build([[(*TITLE, "Fictional cover", 40, RED, YAHEI, None)], good_cards(), bad_page(),
                  good_cards("1F4E9E", "Arial"),
                  [(*TITLE, "Dense fictional notes", 28, RED, YAHEI, None),
                   (500000, 1300000, 11000000, 5000000, "这是一个虚构的示例页面内容" * 12, 14, "1A1A1C", YAHEI, None)]])
    from pathlib import Path
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "x.pptx").write_bytes(blob)
    return learn.read_pptx(d / "x.pptx")


def test_quality_separates_a_clean_page_from_a_broken_one(deck):
    rows = classify.classify(deck)
    good, bad = rows[1], rows[2]
    assert good["archetype"] == "cards" and good["labels"]["quality"] == "high", good
    assert bad["labels"]["quality"] == "low", bad
    s = bad["signals"]
    assert s["min_px"] < classify.QUALITY["font_floor"] and s["overflow"] >= 1 and s["offslide"] == 1 and s["contrast"] < 2
    assert set(good["labels"]) == {"quality", "style", "density", "score"}


def test_style_reads_palette_and_font_against_the_huawei_like_packs(deck):
    rows = classify.classify(deck)
    assert rows[1]["labels"]["style"] == "huawei"          # brand red, YaHei
    blue = classify.style_of(["#1F4E9E"], ["Arial"])
    assert blue[0] == "other" and blue[1] > classify.STYLE["threshold"]
    assert "arial" not in classify.reference()["fonts"]    # a generic font is no evidence either way


def test_density_counts_cjk_by_character_and_latin_by_word(deck, monkeypatch):
    rows = classify.classify(deck)
    assert rows[0]["labels"]["density"] == "low" and rows[4]["labels"]["density"] == "high"
    assert rows[4]["words"] > 120                          # 156 CJK characters plus a short latin title
    assert classify.density(40) == "mid" and classify.density(39) == "low" and classify.density(121) == "high"
    monkeypatch.setitem(classify.DENSITY, "high", 400)     # thresholds live in one place
    assert classify.density(200) == "mid"


def test_quality_weights_and_cut_offs_live_in_one_place(deck, monkeypatch):
    sig = classify.classify(deck)[2]["signals"]
    assert classify.quality(sig)[0] == "low"
    monkeypatch.setitem(classify.QUALITY, "mid", 0.0)
    assert classify.quality(sig)[0] == "mid"


def test_fingerprint_ignores_words_and_sees_geometry():
    a = {"slides": [{"archetype": "cards", "words": 30, "elements": [{"kind": "text", "box": [0.1, 0.2, 0.3, 0.4]}]}]}
    b = json.loads(json.dumps(a))
    b["slides"][0]["words"] = 90                            # other words, same structure
    b["slides"][0]["labels"] = {"quality": "high", "style": "other", "density": "mid", "score": 90}
    c = json.loads(json.dumps(a))
    c["slides"][0]["elements"][0]["box"] = [0.5, 0.2, 0.3, 0.4]
    st = {"palette": ["#C7000B"], "accent": "#C7000B"}
    assert classify.fingerprint(a, st) == classify.fingerprint(b, st)
    assert classify.fingerprint(a, st) != classify.fingerprint(c, st)
    assert classify.fingerprint(a, st) != classify.fingerprint(a, {"palette": ["#1F4E9E"], "accent": "#1F4E9E"})
