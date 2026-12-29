"""KB extract/canvas conversion: synthetic PPTX, fictional wording, no company files."""
from pathlib import Path

from PIL import Image, ImageDraw
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from deck_engine.layouts import _row_shares
from deck_engine.studio import kb_canvas, kb_extract, learn


A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _save(prs, path: Path) -> Path:
    prs.save(str(path))
    return path


def _alpha_fill(sh, rgb="FFFFFF", alpha="40000"):
    spPr = sh._element.spPr
    for child in list(spPr):
        if child.tag.endswith("}solidFill") or child.tag.endswith("}gradFill"):
            spPr.remove(child)
    sf = etree.SubElement(spPr, qn("a:solidFill"))
    sc = etree.SubElement(sf, qn("a:srgbClr"))
    sc.set("val", rgb)
    etree.SubElement(sc, qn("a:alpha")).set("val", alpha)


def test_map_pdf_dests_skips_hidden_slides(tmp_path):
    a, b, c = tmp_path / "p1.jpg", tmp_path / "p2.jpg", tmp_path / "p3.jpg"
    assert kb_extract.map_pdf_dests([a, b, c], [True, False, False]) == [b, c]
    assert kb_extract.map_pdf_dests([a, b, c], [False, False, False]) == [a, b, c]


def test_unhide_clears_show_flag(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s._element.set("show", "0")
    assert kb_extract._slide_shown(s) is False
    kb_extract._unhide(s)
    assert kb_extract._slide_shown(s) is True


def test_inherited_placeholder_geometry_and_anchor(tmp_path):
    prs = Presentation()
    layout = prs.slide_layouts[0]          # title slide: title + subtitle
    s = prs.slides.add_slide(layout)
    title = s.shapes.title
    title.text = "Fictional inherited title"
    sub = s.placeholders[1]
    sub.text = "Fictional subtitle body"
    want = (int(title.left), int(title.top), int(title.width), int(title.height))
    # empty spPr: the slide shape has no xfrm of its own
    for sh in (title, sub):
        xfrm = sh._element.spPr.find(qn("a:xfrm"))
        if xfrm is not None:
            sh._element.spPr.remove(xfrm)
        bp = sh._element.find(qn("a:txBody"))
        if bp is not None:
            body = bp.find(qn("a:bodyPr"))
            if body is not None and "anchor" in body.attrib:
                del body.attrib["anchor"]
    src = _save(prs, tmp_path / "ph.pptx")
    deck = learn.read_pptx(src, page=True)
    els = [e for e in deck["slides"][0]["elements"] if e["kind"] == "text"]
    titles = [e for e in els if "inherited title" in e["text"]]
    assert titles, [e["text"] for e in els]
    box = titles[0]["box"]
    k = 1920 / int(prs.slide_width)
    assert abs(box[0] - want[0] * k) < 8 and abs(box[2] - want[2] * k) < 8
    assert titles[0].get("anchor") in ("top", "middle", "bottom")
    # extract names the slot instead of skipping it
    out = tmp_path / "kb"
    kb_extract.explode_pptx(src, out, "demo", "item", kb_extract.Assets(out), {}, {}, render=False, work=tmp_path / "w")
    spec = next(out.glob("demo/*/p001.json"))
    import json
    slots = json.loads(spec.read_text(encoding="utf-8"))["slots"]
    assert any(s["role"] == "title" for s in slots)


def test_run_colour_applies_lummod(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(6), Inches(1))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text = "Fictional grey from white"
    r.font.size = Pt(24)
    rPr = r._r.get_or_add_rPr()
    sf = etree.SubElement(rPr, qn("a:solidFill"))
    sc = etree.SubElement(sf, qn("a:srgbClr"))
    sc.set("val", "FFFFFF")
    etree.SubElement(sc, qn("a:lumMod")).set("val", "50000")
    src = _save(prs, tmp_path / "lum.pptx")
    e = next(x for x in learn.read_pptx(src, page=True)["slides"][0]["elements"] if x["kind"] == "text")
    col = (e["paras"][0].get("color") or "").upper()
    assert col and col != "#FFFFFF"
    r_, g_, b_ = int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)
    assert r_ < 220 and abs(r_ - g_) < 8


def test_per_run_size_colour_and_alignment(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(10), Inches(2))
    p = tb.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    a = p.add_run()
    a.text, a.font.size = "Big ", Pt(32)
    a.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    b = p.add_run()
    b.text, b.font.size = "small", Pt(14)
    b.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    p2 = tb.text_frame.add_paragraph()
    p2.alignment = PP_ALIGN.RIGHT
    r = p2.add_run()
    r.text, r.font.size = "Right line", Pt(18)
    r.font.color.rgb = RGBColor(0x00, 0x60, 0x00)
    src = _save(prs, tmp_path / "runs.pptx")
    e = next(x for x in learn.read_pptx(src, page=True)["slides"][0]["elements"] if x["kind"] == "text")
    assert e["paras"][0].get("runs") and len(e["paras"][0]["runs"]) >= 2
    sizes = [r["px"] for r in e["paras"][0]["runs"] if r.get("px")]
    assert max(sizes) - min(sizes) > 10
    spec, _ = kb_canvas.slide({"title": "", "elements": [e]}, None, None, tmp_path / "o", tmp_path)
    box = spec["boxes"][0]
    assert box.get("paras") and any(p.get("runs") or p.get("align") == "right" for p in box["paras"])


def test_rotation_wrap_none_and_page_number_dropped(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(4))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text, r.font.size = "Sideways", Pt(16)
    tb.rotation = 64
    bp = tb._element.find(f".//{A}bodyPr")
    bp.set("wrap", "none")
    bp.set("vert", "vert")
    fld_box = s.shapes.add_textbox(Inches(12), Inches(7), Inches(1), Inches(0.4))
    p = fld_box.text_frame.paragraphs[0]._p
    fld = etree.SubElement(p, qn("a:fld"))
    fld.set("id", "{00000000-0000-0000-0000-000000000001}")
    fld.set("type", "slidenum")
    etree.SubElement(fld, qn("a:t")).text = "#"
    src = _save(prs, tmp_path / "rot.pptx")
    els = learn.read_pptx(src, page=True)["slides"][0]["elements"]
    texts = [e for e in els if e["kind"] == "text"]
    assert all("#" not in e["text"] and "slidenum" not in e["text"] for e in texts)
    side = next(e for e in texts if "Sideways" in e["text"])
    assert side.get("rotate") and abs(side["rotate"] - 64) < 1
    assert side.get("wrap") is False
    assert side.get("vert") == "vert"


def test_gradient_fill_is_not_flattened(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    from pptx.enum.shapes import MSO_SHAPE
    sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    spPr = sh._element.spPr
    sf = spPr.find(qn("a:solidFill"))
    if sf is not None:
        spPr.remove(sf)
    gf = etree.SubElement(spPr, qn("a:gradFill"))
    gs = etree.SubElement(gf, qn("a:gsLst"))
    for pos, val in (("0", "FFFFFF"), ("100000", "000000")):
        g = etree.SubElement(gs, qn("a:gs"))
        g.set("pos", pos)
        etree.SubElement(g, qn("a:srgbClr")).set("val", val)
    src = _save(prs, tmp_path / "grad.pptx")
    els = learn.read_pptx(src, page=True)["slides"][0]["elements"]
    assert not any(e["kind"] == "shape" and e.get("fill") == "#FFFFFF" for e in els)
    assert not any(e.get("fill") == "#808080" for e in els if e["kind"] == "shape")


def test_hbar_skips_nofill_series(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["A", "B", "C"]
    cd.add_series("Offset", (10, 20, 5))
    cd.add_series("Span", (8, 6, 12))
    ch = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(0.5), Inches(1), Inches(10), Inches(5), cd).chart
    ser = ch.plots[0].series[0]
    spPr = ser._element.find(qn("c:spPr"))
    if spPr is None:
        spPr = etree.SubElement(ser._element, qn("c:spPr"))
    if spPr.find(qn("a:noFill")) is None:
        etree.SubElement(spPr, qn("a:noFill"))
    src = _save(prs, tmp_path / "gantt.pptx")
    e = next(x for x in learn.read_pptx(src, page=True)["slides"][0]["elements"] if x["kind"] == "chart")
    plots = e["chart"]["plots"]
    assert plots and plots[0]["kind"] == "hbar"
    names = [s["name"] for p in plots for s in p["series"]]
    assert "Offset" not in names and "Span" in names


def test_secondary_axis_does_not_cap_look(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2"]
    cd.add_series("Low", (10, 20))
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1), Inches(8), Inches(5), cd).chart
    ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = 0, 95.8
    # a second value axis with a higher max, as a combo's secondary scale
    plot = ch._element.find(f".//{C}plotArea")
    val_ax = plot.findall(f"{C}valAx")[0]
    clone = etree.fromstring(etree.tostring(val_ax))
    ax_id = clone.find(f"{C}axId")
    if ax_id is not None:
        ax_id.set("val", "99000000")
    sc = clone.find(f"{C}scaling")
    mx = sc.find(f"{C}max") if sc is not None else None
    if mx is None and sc is not None:
        mx = etree.SubElement(sc, qn("c:max"))
    if mx is not None:
        mx.set("val", "200")
    plot.append(clone)
    src = _save(prs, tmp_path / "combo.pptx")
    e = next(x for x in learn.read_pptx(src, page=True)["slides"][0]["elements"] if x["kind"] == "chart")
    look = e["chart"].get("look") or {}
    assert look.get("y_max") != 95.8


def test_zero_table_row_heights_get_a_share():
    rows = [{"h": 0.5, "cells": []}, {"h": 0, "cells": []}, {"h": 0.5, "cells": []}]
    shares = _row_shares(rows)
    assert shares[1] == 0.5 and abs(sum(shares) - 1.5) < 1e-9
    assert _row_shares([{"h": 0}, {"h": 0}]) == [1.0, 1.0]
    grid = {"cols": [100, 100], "heights": [0, 0, 0],
            "cells": [[{"t": "a"}, {"t": "b"}], [{"t": "c"}, {"t": "d"}], [{"t": "e"}, {"t": "f"}]],
            "style_known": True, "pt_px": 2.0}
    t = kb_canvas._table(grid, [0, 0, 1, 1], kb_canvas.Pictures(None, None), None)
    assert all(r["h"] > 0 for r in t["rows"])


def test_slide_size_always_stored(tmp_path):
    from deck_engine.studio import kb_editable
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(1))
    tb.text_frame.text = "Fictional 16 by 9"
    src = _save(prs, tmp_path / "169.pptx")
    deck = kb_editable.Deck(src, tmp_path, {}, "canvas")
    spec, _, _ = deck.spec(1, None, tmp_path / "crops", "canvas", None)
    assert spec["meta"]["slide_size"] == {"w": int(prs.slide_width), "h": int(prs.slide_height)}


def test_gate_rejects_overlap_overflow_and_zero_rows(tmp_path):
    page = tmp_path / "p.jpg"
    im = Image.new("RGB", (1280, 720), (40, 80, 120))
    d = ImageDraw.Draw(im)
    for i in range(0, 1280, 40):
        d.rectangle([i, 0, i + 20, 720], fill=(200, 30, 30))
    im.save(page, quality=95)
    render = Image.new("RGB", (1920, 1080), "white")
    boxes = [
        {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.3, "text": "Alpha", "color": "#111111", "size": 24},
        {"x": 0.12, "y": 0.12, "w": 0.5, "h": 0.3, "text": "Alpha on top", "color": "#111111", "size": 24},
        {"x": 0.1, "y": 0.5, "w": 0.8, "h": 0.3, "table": {"cols": [0.5, 0.5], "rows": [{"h": 0, "cells": [{"t": "x"}]}]}},
    ]
    report = {"slides": [{"issues": [{"rule": "overflow", "severity": "fail", "msg": "box overflows by 40px"}]}]}
    why = kb_canvas.gate(page, render, boxes, report)
    assert any("overlap" in w for w in why)
    assert any("overflow" in w for w in why)
    assert any("row height 0" in w for w in why)
    assert why  # never empty: a failing page is rejected


def test_gate_passes_a_clean_page(tmp_path):
    page = tmp_path / "p.jpg"
    Image.new("RGB", (1280, 720), "white").save(page)
    render = Image.new("RGB", (1920, 1080), "white")
    d = ImageDraw.Draw(render)
    d.rectangle([80, 80, 900, 160], fill=(20, 20, 20))
    boxes = [{"x": 0.04, "y": 0.07, "w": 0.4, "h": 0.08, "text": "Fictional title", "color": "#141414", "size": 28}]
    assert kb_canvas.gate(page, render, boxes, {"slides": [{"issues": []}]}) == []


def test_glyph_paint_keeps_coloured_bars(tmp_path):
    page, blank = tmp_path / "p.jpg", tmp_path / "b.jpg"
    for f, words in ((page, True), (blank, True)):
        im = Image.new("RGB", (1280, 720), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([100, 200, 1100, 320], fill=(200, 0, 0))     # the bar
        if words:
            d.rectangle([200, 240, 900, 280], fill=(255, 255, 255))  # white words still in the blank
        im.save(f, quality=95)
    pics = kb_canvas.Pictures(page, blank)
    f = [100 / 1280, 200 / 720, 1000 / 1280, 120 / 720]
    dest = tmp_path / "clean.jpg"
    pics.clean([], dest, glyphs=[f])
    im = Image.open(dest).convert("RGB")
    cx, cy = im.size[0] // 2, int(260 / 720 * im.size[1])
    r, g, b = im.getpixel((cx, cy))
    assert r > 150 and g < 40 and b < 40          # the bar stays
    # the white stroke band is painted in the bar colour
    wx = int(400 / 1280 * im.size[0])
    r2, g2, b2 = im.getpixel((wx, cy))
    assert r2 > 150 and g2 < 80


def test_alpha_overlay_keeps_the_picture_in_the_art(tmp_path):
    """A see-through wash on a photo must not lift the raw blob (that page went dark)."""
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = tmp_path / "dark.png"
    Image.new("RGB", (400, 300), (20, 20, 20)).save(pic)
    s.shapes.add_picture(str(pic), Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    wash = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    _alpha_fill(wash)
    src = _save(prs, tmp_path / "wash.pptx")
    sl = learn.read_pptx(src, page=True)["slides"][0]
    assert any(e.get("overlay") for e in sl["elements"] if e["kind"] == "shape")
    assert any(e["kind"] == "picture" for e in sl["elements"])
    blank = tmp_path / "blank.jpg"
    Image.new("RGB", (1280, 720), (160, 160, 160)).save(blank)   # the page as shown: washed
    spec, _ = kb_canvas.slide(sl, None, blank, tmp_path / "o", tmp_path)
    assert not any(b.get("role") == "picture" for b in spec["boxes"]), spec["boxes"]


def test_overlay_below_picture_is_not_a_wash(tmp_path):
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    wash = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    _alpha_fill(wash)
    pic = tmp_path / "dark.png"
    Image.new("RGB", (400, 300), (20, 20, 20)).save(pic)
    s.shapes.add_picture(str(pic), Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    sl = learn.read_pptx(_save(prs, tmp_path / "under.pptx"), page=True)["slides"][0]
    blank = tmp_path / "blank.jpg"
    Image.new("RGB", (1280, 720), (20, 20, 20)).save(blank)
    spec, _ = kb_canvas.slide(sl, None, blank, tmp_path / "o", tmp_path)
    assert any(b.get("role") == "picture" for b in spec["boxes"])


def test_text_with_alpha_fill_is_an_overlay(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = tmp_path / "dark.png"
    Image.new("RGB", (400, 300), (20, 20, 20)).save(pic)
    s.shapes.add_picture(str(pic), Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    tb = s.shapes.add_textbox(Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text, r.font.size = "Fictional agenda", Pt(18)
    _alpha_fill(tb)
    sl = learn.read_pptx(_save(prs, tmp_path / "txtwash.pptx"), page=True)["slides"][0]
    texts = [e for e in sl["elements"] if e["kind"] == "text"]
    assert texts and texts[0].get("overlay")
    blank = tmp_path / "blank.jpg"
    Image.new("RGB", (1280, 720), (160, 160, 160)).save(blank)
    spec, _ = kb_canvas.slide(sl, None, blank, tmp_path / "o", tmp_path)
    assert not any(b.get("role") == "picture" for b in spec["boxes"])


def test_overlay_not_recorded_without_ctx(tmp_path):
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = tmp_path / "dark.png"
    Image.new("RGB", (400, 300), (20, 20, 20)).save(pic)
    s.shapes.add_picture(str(pic), Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    wash = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    _alpha_fill(wash)
    _save(prs, tmp_path / "noct.pptx")
    from pptx import Presentation as P
    slide = P(str(tmp_path / "noct.pptx")).slides[0]
    k = 1920 / int(prs.slide_width)
    els = []
    learn._walk(slide.shapes, (k, 0, k, 0), els, k * 914400 / 72)
    assert not any(e.get("overlay") for e in els)
    assert not any(e["kind"] == "shape" and not e.get("fill") for e in els)


def test_washed_crop_uses_blank_not_page_words(tmp_path):
    page, blank = tmp_path / "p.jpg", tmp_path / "b.jpg"
    im = Image.new("RGB", (1280, 720), (160, 160, 160))
    ImageDraw.Draw(im).rectangle([80, 80, 600, 160], fill=(255, 255, 255))
    im.save(page, quality=95)
    Image.new("RGB", (1280, 720), (160, 160, 160)).save(blank, quality=95)
    pics = kb_canvas.Pictures(page, blank)
    dest = tmp_path / "crop.png"
    assert pics.crop([0.05, 0.1, 0.4, 0.15], dest, from_blank=True)
    r, g, b = Image.open(dest).convert("RGB").getpixel((20, 20))
    assert r < 200 and g < 200          # blank: no white glyphs
    dest2 = tmp_path / "from-page.png"
    pics.crop([0.05, 0.1, 0.4, 0.15], dest2)
    r2, g2, b2 = Image.open(dest2).convert("RGB").getpixel((20, 20))
    assert r2 > 230                     # page still has the words


def test_no_art_does_not_bake_page_words_into_a_washed_picture(tmp_path):
    from pptx.enum.shapes import MSO_SHAPE
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    pic = tmp_path / "dark.png"
    Image.new("RGB", (400, 300), (20, 20, 20)).save(pic)
    s.shapes.add_picture(str(pic), Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    wash = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.3), Inches(7.5))
    _alpha_fill(wash)
    sl = learn.read_pptx(_save(prs, tmp_path / "noart.pptx"), page=True)["slides"][0]
    page = tmp_path / "p.jpg"
    im = Image.new("RGB", (1280, 720), (160, 160, 160))
    ImageDraw.Draw(im).rectangle([100, 100, 700, 180], fill=(255, 255, 255))
    im.save(page)
    spec, _ = kb_canvas.slide(sl, page, None, tmp_path / "o", tmp_path)
    pics = [b for b in spec["boxes"] if b.get("role") == "picture"]
    assert pics, spec["boxes"]
    src = tmp_path / pics[0]["image"]["src"]
    r, g, b = Image.open(src).convert("RGB").getpixel(
        (Image.open(src).size[0] // 2, Image.open(src).size[1] // 2))
    assert r < 80 and g < 80 and b < 80          # raw dark blob, not the page's white words


def test_gate_ignores_few_px_overflow(tmp_path):
    page = tmp_path / "p.jpg"
    im = Image.new("RGB", (1280, 720), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.rectangle([80, 80, 400, 140], fill=(20, 20, 20))
    d.rectangle([1100, 40, 1240, 90], fill=(180, 40, 40))
    d.ellipse([200, 400, 280, 480], fill=(30, 90, 160))
    im.save(page, quality=90)
    assert kb_canvas._stub_picture(page) is False
    render = Image.new("RGB", (1920, 1080), (250, 250, 248))
    rd = ImageDraw.Draw(render)
    rd.rectangle([120, 120, 600, 210], fill=(20, 20, 20))
    boxes = [{"x": 0.06, "y": 0.07, "w": 0.25, "h": 0.08, "text": "Fictional title", "color": "#141414", "size": 28}]
    report = {"slides": [{"issues": [
        {"rule": "overflow", "severity": "fail", "msg": "title overflows by 8px"},
        {"rule": "shrunk", "severity": "fail", "msg": "text in title shrunk to 90% and still overflows"},
    ]}]}
    assert kb_canvas.gate(page, render, boxes, report) == []
    report2 = {"slides": [{"issues": [
        {"rule": "overflow", "severity": "fail", "msg": "title overflows by 40px"},
    ]}]}
    assert any("overflow" in w for w in kb_canvas.gate(page, render, boxes, report2))
    report3 = {"slides": [{"issues": [
        {"rule": "shrunk", "severity": "fail", "msg": "text in title shrunk to 70% and still overflows"},
    ]}]}
    assert any("shrunk" in w for w in kb_canvas.gate(page, render, boxes, report3))
    report4 = {"slides": [{"issues": [
        {"rule": "contrast", "severity": "fail", "msg": 'contrast 1.00 on "Fictional title"'},
    ]}]}
    assert any("contrast" in w for w in kb_canvas.gate(page, render, boxes, report4))


def test_mostly_white_page_is_not_a_stub(tmp_path):
    page = tmp_path / "p.jpg"
    im = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([60, 50, 520, 120], fill=(18, 18, 18))
    d.rectangle([1100, 30, 1240, 80], fill=(200, 40, 40))
    d.ellipse([100, 500, 180, 580], fill=(20, 90, 170))
    im.save(page, quality=88)
    assert kb_canvas._stub_picture(page) is False
    render = Image.new("RGB", (1920, 1080), (10, 10, 10))   # nothing like the source
    boxes = [{"x": 0.05, "y": 0.05, "w": 0.3, "h": 0.1, "text": "Fictional", "color": "#111111", "size": 24}]
    why = kb_canvas.gate(page, render, boxes, {"slides": [{"issues": []}]})
    assert any("differs from source" in w for w in why)


def test_lo_timeout_grows_for_a_heavy_deck(tmp_path):
    small = tmp_path / "s.pptx"
    small.write_bytes(b"PK\x03\x04")
    assert kb_extract.lo_timeout(small, 1) == 100
    heavy = tmp_path / "h.pptx"
    heavy.write_bytes(b"\0" * 12_000_000)
    assert kb_extract.lo_timeout(heavy, 8) >= 150
    assert kb_extract.lo_timeout(tmp_path / "missing.pptx", 40) >= 100


def test_layouts_overflow_hidden_and_rotate():
    from deck_engine.layouts import F_canvas
    class St:
        t = {"body": 24}
        c = {"ink": "#111111"}
    html = F_canvas({"title": "t", "boxes": [
        {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "text": "Turned", "size": 18, "rotate": 45, "fit_min": 0.9}]},
        St(), {})
    assert "overflow:hidden" in html and "rotate(45" in html
    assert 'data-fit-min="0.90"' in html
