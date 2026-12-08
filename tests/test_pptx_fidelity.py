"""PPTX text and number fidelity against Chrome (example data only, no browser)."""
from pptx import Presentation
from pptx.util import Emu

from deck_engine import pptx_out as P
from deck_engine.style import resolve


def _item(lines, paras=1, align="left", nowrap=False):
    run = {"t": "示例文字", "size": 21, "bold": False, "italic": False, "color": "rgb(0, 0, 0)",
           "font": "sans-serif", "ls": 0}
    return {"kind": "text", "x": 100, "y": 100, "w": 400, "h": 60, "paras": [[dict(run)] for _ in range(paras)],
            "align": align, "anchor": "t", "line_px": 30, "pad": [0, 0, 0, 0], "nowrap": nowrap, "lines": lines}


def test_text_chrome_drew_on_one_line_does_not_wrap_in_powerpoint():
    assert P.one_line(_item(1)) and P.one_line(_item(2, paras=2)) and P.one_line(_item(3, nowrap=True))
    assert not P.one_line(_item(3)) and not P.one_line(_item(0))


def test_wrapped_text_gets_width_and_centred_text_stays_centred():
    st = resolve({"pack": "hw-report"})
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    P.add_text(s, _item(3, align="center"), st)
    tb = s.shapes[-1]
    assert tb.text_frame.word_wrap is True
    w = Emu(tb.width).pt / 0.5          # px
    x = Emu(tb.left).pt / 0.5
    assert 415 < w < 417 and abs((x + w / 2) - 300) < 0.6
    P.add_text(s, _item(1), st)
    assert s.shapes[-1].text_frame.word_wrap is False


def test_font_size_keeps_chromes_size():
    st = resolve({"pack": "hw-report"})
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    it = _item(1)
    it["paras"][0][0]["size"] = 23.5
    P.add_text(s, it, st)
    assert s.shapes[-1].text_frame.paragraphs[0].runs[0].font.size.pt == 11.8


def test_native_labels_print_whole_numbers_bare():
    assert P._auto_dec({"series": [{"values": [33, 29, 19]}]}) == 0
    assert P._auto_dec({"series": [{"values": [3.4, 29]}]}) == 1
    assert P._auto_dec({"series": [{"values": [0.25, 1]}]}) == 2
    assert P._auto_dec({"decimals": 1, "series": [{"values": [3]}]}) == 1


def _box(**style):
    s = {"bg": "rgb(255, 255, 255)", "bgimg": False, "grad": None, "radius": 0, "opacity": 1,
         "borders": [{"w": 0, "c": "rgba(0, 0, 0, 0)", "s": "none"}] * 4}
    s.update(style)
    return {"kind": "box", "x": 100, "y": 100, "w": 400, "h": 200, "style": s}


def _one_shape(it):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    P.add_box(s, it, resolve({"pack": "hw-report"}))
    return s.shapes[-1]._element


def test_fade_gradient_exports_native_with_alpha_per_stop():
    g = {"angle": 90, "stops": [{"c": "rgb(242, 242, 242)", "p": 0}, {"c": "rgba(242, 242, 242, 0.1)", "p": 100}]}
    el = _one_shape(_box(grad=g))
    gs = el.findall(".//" + P.qn("a:gs"))
    assert [x.get("pos") for x in gs] == ["0", "100000"]
    assert gs[0].find(P.qn("a:srgbClr")).get("val") == "F2F2F2"
    assert gs[1].find(".//" + P.qn("a:alpha")).get("val") == "10000"
    assert el.find(".//" + P.qn("a:lin")).get("ang") == "0"        # CSS to right = DrawingML 0


def test_box_shadow_exports_as_outer_shadow():
    el = _one_shape(_box(shadow={"c": "rgba(0, 0, 0, 0.4)", "x": 6, "y": 6, "blur": 8, "spread": 0}))
    sh = el.find(".//" + P.qn("a:outerShdw"))
    assert sh is not None and sh.get("dir") == str(45 * 60000)
    assert int(sh.get("dist")) == int(P.E(2 ** 0.5 * 6))
    assert sh.find(".//" + P.qn("a:alpha")).get("val") == "40000"
    halo = _one_shape(_box(shadow={"c": "rgba(0, 0, 0, 0.2)", "x": 0, "y": 0, "blur": 12, "spread": 0}))
    assert halo.find(".//" + P.qn("a:outerShdw")).get("dist") == "0"
    clear = _one_shape(_box(bg="rgba(0, 0, 0, 0)", borders=[{"w": 1, "c": "rgb(0, 0, 0)", "s": "solid"}] * 4,
                            shadow={"c": "rgba(0, 0, 0, 0.4)", "x": 6, "y": 6, "blur": 8, "spread": 0}))
    assert clear.find(".//" + P.qn("a:outerShdw")) is None          # no shadow under a see-through frame


def test_dashed_translucent_border_keeps_dash_and_alpha():
    el = _one_shape(_box(borders=[{"w": 2, "c": "rgba(192, 0, 0, 0.55)", "s": "dashed"}] * 4))
    ln = el.find(".//" + P.qn("a:ln"))
    assert ln.find(".//" + P.qn("a:prstDash")).get("val") == "dash"
    assert ln.find(".//" + P.qn("a:alpha")).get("val") == "55000"


def test_coloured_negative_bars_stay_filled():
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["A", "B"]
    cd.add_series("Change", (3, -2))
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(4), Inches(3), cd).chart
    pt = ch.plots[0].series[0].points[1]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = RGBColor(0xC0, 0, 0)
    P._keep_negatives_filled(ch)
    dpt = ch._chartSpace.find(".//" + P.qn("c:dPt"))
    assert dpt.find(P.qn("c:invertIfNegative")).get("val") == "0"
    assert dpt[1].tag == P.qn("c:invertIfNegative")                   # schema order: idx, invertIfNegative


def test_number_after_a_bar_keeps_one_line():
    c = {"t": "104.7%", "w": 112, "padl": 62, "padr": 8, "tw": 46}
    pl, pr, k = P._cell_pad(c)
    assert pr == 0 and pl == 62 and 0.85 <= k < 1          # the font gives way before the bar is covered
    assert (112 - pl - pr) >= (46 * 1.15 + 4) * k - 0.01
    pl, pr, k = P._cell_pad({"t": "104.7%", "w": 100, "padl": 62, "padr": 8, "tw": 46})
    assert k == 0.85 and pl < 62
    assert P._cell_pad({"t": "96%", "w": 120, "padl": 40, "padr": 8, "tw": 30}) == (40, 8, 1.0)
    assert P._cell_pad({"t": "Owner", "w": 120, "padl": 8, "padr": 8, "tw": 0}) == (8, 8, 1.0)


def test_line_values_reach_powerpoint_in_every_pack():
    """Scale round 2, read in PowerPoint: line charts outside hw-report lost the end value and the highlighted
    value Chrome draws, and gained a marker on every point. Every pack now writes both labels (fictional data)."""
    import io
    import re
    import zipfile

    from deck_engine import engine
    for pack in ("consult", "huawei-red", "hw-report"):
        spec = {"kind": "deck", "meta": {"title": "Example", "lang": "en", "source": "Example data, not real"},
                "style": {"pack": pack},
                "slides": [{"layout": "auto", "title": "Price rose every month to 206.0 (example)",
                            "blocks": [{"type": "chart", "chart": "line", "categories": ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
                                        "values": [3.1, 3.4, 2.9, 2.6, 2.4, 2.5], "unit": "%", "decimals": 1, "highlight": [4]}]}]}
        data = engine.render(spec, formats=("pptx",))["files"]["deck.pptx"]
        z = zipfile.ZipFile(io.BytesIO(data))
        xml = next(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/charts/chart") and "lineChart" in z.read(n).decode())
        labelled = sorted(int(i) for i in re.findall(r'<c:dLbl><c:idx val="(\d+)"/>', xml))
        assert labelled == [4, 5], (pack, labelled)                       # the highlight and the end value
        assert '<c:symbol val="none"/>' in xml, pack                      # no marker on the other points
