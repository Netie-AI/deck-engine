"""learn.py: measure, compare and the style card on synthetic pages (drawn rectangles, no real slides)."""
import json

from PIL import Image, ImageDraw

from deck_engine import learn, style

RED = (181, 51, 59)
INK = (26, 26, 28)


def page(dense=True, lower=True, size=(1920, 1080), bg=(255, 255, 255), accent=RED):
    """A fake report page: title bar of 'text', a red kicker, three cards of text lines, a footer."""
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    if not dense:
        return im
    d.rectangle([90, 52, 260, 70], fill=accent)                    # kicker
    d.rectangle([90, 90, 1100, 134], fill=INK)                     # title line
    for c in range(3):
        x = 90 + c * 590
        d.rectangle([x, 200, x + 560, 940 if lower else 520], outline=(200, 200, 204), width=2)
        d.rectangle([x + 24, 224, x + 220, 260], fill=accent)      # figure
        for k in range(14 if lower else 6):
            d.rectangle([x + 24, 290 + k * 44, x + 520 - (k % 3) * 60, 306 + k * 44], fill=INK)
    d.rectangle([90, 1010, 400, 1024], fill=(88, 88, 96))          # footer
    return im


def save(im, path):
    im.save(path)
    return path


def test_measure_finds_background_accent_and_bands(tmp_path):
    m = learn.measure(save(page(), tmp_path / "p.png"))
    assert m["bg"] == "#FFFFFF"
    assert m["accent"] and learn.de(m["accent"], "#B5333B") < 5
    assert 0.0 < m["accent_share"] < m["ink_share"] < 0.6
    kinds = [b["kind"] for b in m["bands"]]
    assert kinds[0] == "title" and "body" in kinds and kinds[-1] == "footer"
    assert m["columns"] == 3 and 84 <= m["margins"]["left"] <= 92
    assert 40 <= m["title_text_h"] <= 48 and 14 <= m["body_text_h"] <= 20
    assert len(m["grid"]) == 27 and len(m["grid"][0]) == 48
    assert m["empty"]["share"] < 0.2


def test_dark_page_background():
    m = learn.measure(page(bg=(14, 27, 46), accent=(90, 160, 255)))
    assert m["dark"] and learn.de(m["bg"], "#0E1B2E") < 3


def test_page_compared_with_itself_scores_near_100(tmp_path):
    p = save(page(), tmp_path / "p.png")
    r = learn.compare(p, p)
    assert r["score"] >= 98 and all(v >= 98 for v in r["parts"].values())
    assert r["differences"] == []


def test_blank_page_against_dense_page_scores_low(tmp_path):
    r = learn.compare(save(page(), tmp_path / "a.png"), save(page(dense=False), tmp_path / "b.png"))
    assert r["score"] < 35
    assert r["parts"]["layout"] < 5 and r["parts"]["density"] < 5


def test_differences_name_the_empty_lower_half(tmp_path):
    r = learn.compare(save(page(), tmp_path / "a.png"), save(page(lower=False), tmp_path / "b.png"))
    assert 35 < r["score"] < 95
    text = " ".join(r["differences"])
    assert "less ink in the lower half" in text and "empty area" in text


def test_scaling_to_1920_keeps_the_score(tmp_path):
    big = save(page(), tmp_path / "a.png")
    small = save(page().resize((1864, 1049), Image.LANCZOS), tmp_path / "b.png")
    assert learn.compare(big, small)["score"] >= 90


def test_style_card_writes_a_pack_shaped_draft(tmp_path, monkeypatch):
    pages = [{"pixels": learn.measure(page()), "structure": {"chars": 300, "numbers": 12, "shapes": 20,
                                                              "font_px": {"18": 250, "44": 30, "15": 20},
                                                              "fonts": {"Arial": 280}, "radius_px": [12]}}
             for _ in range(3)]
    card = learn.style_card(pages, name="t", out_dir=tmp_path)
    draft = json.loads((tmp_path / "pack-draft.json").read_text(encoding="utf-8"))
    ref = style.load_pack("hw-report")
    assert set(ref["colors"]) - {"series"} <= set(draft["colors"])
    assert set(ref["type"]) == set(draft["type"]) and len(draft["colors"]["series"]) >= 2
    assert draft["name"] == "t-draft" and draft["kind"] == "deck"
    assert learn.de(card["colors"]["accent"], "#B5333B") < 5 and card["colors"]["background"] == "#FFFFFF"
    assert learn.de(card["colors"]["ink"], "#1A1A1C") < 6
    assert draft["type"]["body"] == 18 and draft["type"]["title"] == 44 and draft["radius"] == 12
    assert 80 <= draft["margin"] <= 96 and draft["density"] == "dense"
    # the draft loads as a pack (from a temp folder: never written into deck_engine/packs)
    (tmp_path / "packs").mkdir()
    (tmp_path / "packs" / "t-draft.json").write_text(json.dumps(draft), encoding="utf-8")
    monkeypatch.setattr(style, "PACK_DIR", tmp_path / "packs")
    st = style.resolve({"pack": "t-draft"})
    assert st.c["accent"] == draft["colors"]["accent"] and st.margin == draft["margin"]


def test_style_card_from_pixels_only_estimates_type(tmp_path):
    card = learn.style_card([{"pixels": learn.measure(page())}], name="px")
    assert card["type_px"]["source"].startswith("pixels") and 40 <= card["type_px"]["title"] <= 56


def test_ingest_folder_and_compare_decks(tmp_path):
    ref = tmp_path / "ref"
    ref.mkdir()
    for i, im in enumerate((page(), page(lower=False), page(dense=False)), 47):
        save(im.resize((1864, 1049), Image.LANCZOS), ref / f"{i}.png")
    res = learn.learn(ref, "sample", out_root=tmp_path / "learned")
    root = tmp_path / "learned" / "sample"
    info = json.loads((root / "pages.json").read_text(encoding="utf-8"))
    assert [p["source"] for p in info["pages"]] == ["47.png", "48.png", "49.png"]
    with Image.open(root / "pages" / "01.png") as im:
        assert im.size == (1920, 1080)
    assert (root / "pack-draft.json").exists() and res["card"]["pages"] == 3

    gen = tmp_path / "render" / "slides"
    gen.mkdir(parents=True)
    for i, im in enumerate((page(), page()), 1):
        save(im, gen / f"{i:02d}.png")
    out = learn.compare_decks(root, gen.parent, out_root=tmp_path / "learned", pairs=learn.parse_pairs("47:01,48:2"))
    # row 0 is the same page, resampled 1864 -> 1920 on the way in
    assert out["pairs"] == 2 and out["rows"][0]["score"] >= 95 and out["rows"][1]["score"] < out["rows"][0]["score"] - 15
    page_html = (root / "compare.html").read_text(encoding="utf-8")
    assert "data:image/jpeg;base64," in page_html and "<script" not in page_html and "http" not in page_html
    assert json.loads((root / "compare.json").read_text(encoding="utf-8"))["rows"][1]["gen_page"] == "02"


def test_pptx_structure_facts(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text, run.font.size = "Example 12 and 3.5 (fictional)", Pt(20)
    cd = CategoryChartData()
    cd.categories = ["A", "B"]
    cd.add_series("S", (1, 2))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(5), Inches(3), cd)
    s.shapes.add_table(3, 4, Inches(7), Inches(2), Inches(5), Inches(2))
    f = tmp_path / "x.pptx"
    prs.save(f)
    deck, pages = learn._pptx_facts(f)
    p = pages[0]
    assert deck["slides"] == 1 and p["shapes"] == 3 and p["text_boxes"] == 1
    assert p["charts"] == ["COLUMN_CLUSTERED"] and p["tables"] == ["3x4"]
    assert p["numbers"] == 2 and p["chars"] == len("Example12and3.5(fictional)")
    assert p["font_px"] == {"40": p["chars"]}                     # 20 pt on a 13.33 in slide at 1920 px
    assert "Example" not in json.dumps(p) and "fictional" not in json.dumps(p)   # numbers only, no slide text
