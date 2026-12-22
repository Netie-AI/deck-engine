"""Combo chart with stacked bars (stacked: true): schema, SVG, native PPTX, evidence. No browser; fictional data.

The browser render is covered in tests/test_render.py (0 fails, native chart, no picture)."""
import html as _html
import io
import json
import re

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.util import Emu

from deck_engine import charts, pptx_out, schema, skills, story
from deck_engine.style import resolve

W, H = 900, 480
YEARS = ["FY2023", "FY2024", "FY2025", "FY2026"]
SPEC = {"chart": "combo", "stacked": True, "decimals": 0, "categories": YEARS,
        "series": [{"name": "Motor", "values": [150, 162, 171, 180]},
                   {"name": "Property", "values": [90, 96, 104, 113]},
                   {"name": "Margin", "type": "line", "unit": "%", "values": [8.1, 8.9, 9.6, 10.7]}]}
TOTALS = ["240", "258", "275", "293"]


def native_of(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def deck_with(block):
    return {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "consult"},
            "slides": [{"layout": "auto", "title": "t", "blocks": [dict({"type": "chart"}, **block)]}]}


def bars(svg):
    return [tuple(float(v) for v in m) for m in
            re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" fill="#[0-9A-Fa-f]{6}" rx="1.5"/>', svg)]


def test_schema_and_skills():
    assert schema.validate(deck_with(SPEC)) == []
    errs = schema.validate(deck_with(dict(SPEC, stacked="yes")))
    assert any("stacked" in e for e in errs), errs
    assert "combo: stacked true" in skills.DECK_FIELDS["chart"]


def test_bars_stack_per_category_and_the_stack_totals_are_drawn():
    st = resolve({"pack": "consult"})
    svg = charts.render(SPEC, W, H, st, "x")
    rects = bars(svg)
    assert len(rects) == 2 * len(YEARS)
    motor, prop = rects[:4], rects[4:]
    for a, b in zip(motor, prop):
        assert a[0] == b[0] and a[2] == b[2]                   # same column, same width
        assert abs((b[1] + b[3]) - a[1]) < 0.2                  # property sits on top of motor
    for t in TOTALS:
        assert f">{t}<" in svg
    assert "<polyline" in svg and ">10.7%<" in svg              # the line keeps its own labels
    nat = native_of(svg)
    assert nat["stacked"] is True and nat["frame"]["y2"]
    assert [m["lines"][0] for m in nat["marks"] if m["t"] == "pill"] == TOTALS


def test_without_stacked_the_combo_is_unchanged():
    st = resolve({"pack": "consult"})
    plain = dict(SPEC)
    plain.pop("stacked")
    assert charts.render(plain, W, H, st, "x") == charts.render(dict(SPEC, stacked=False), W, H, st, "x")
    svg = charts.render(plain, W, H, st, "x")
    assert native_of(svg)["stacked"] is False and ">240<" not in svg


def test_hw_report_line_band_still_works_with_stacked_bars():
    st = resolve({"pack": "hw-report", "seed": 3})
    nat = native_of(charts.render(SPEC, W, H, st, "x"))
    assert nat["stacked"] is True and nat.get("line_band") is True


def test_native_pptx_is_a_stacked_bar_chart_with_the_line_on_a_second_axis_and_no_picture():
    st = resolve({"pack": "consult"})
    doc = charts.render(SPEC, W, H, st, "x")
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 6350), Emu(1080 * 6350)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": native_of(doc)}, st)
    buf = io.BytesIO()
    prs.save(buf)
    slide = Presentation(io.BytesIO(buf.getvalue())).slides[0]
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes]
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    bc = pa.find(qn("c:barChart"))
    assert bc.find(qn("c:grouping")).get("val") == "stacked"
    assert bc.find(qn("c:overlap")).get("val") == "100"
    assert len(bc.findall(qn("c:ser"))) == 2
    lc = pa.find(qn("c:lineChart"))
    assert lc is not None and len(lc.findall(qn("c:ser"))) == 1
    assert len(pa.findall(qn("c:valAx"))) == 2
    texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
    assert all(t in texts for t in TOTALS)


def test_evidence_counts_the_stack_totals():
    slide = {"title": "Revenue reached 293 in FY2026", "blocks": [dict({"type": "chart"}, **SPEC)]}
    assert 293 in story.evidence_pool(slide)
    plain = {"title": "x", "blocks": [dict({"type": "chart"}, **dict(SPEC, stacked=False))]}
    assert 293 not in story.evidence_pool(plain)


def test_the_line_keeps_its_own_band_above_the_stacks_in_every_look():
    """Over the bars it would strike through the totals and the segment labels."""
    for pack in ("consult", "hw-report", "dark-ops"):
        st = resolve({"pack": pack, "seed": 3})
        svg = charts.render(SPEC, W, H, st, "x")
        line = [float(y) for y in re.findall(r"[\d.]+,([\d.]+)", re.search(r'<polyline points="([^"]*)"', svg).group(1))]
        nat = native_of(svg)
        totals = [m["box"][1] for m in nat["marks"] if m["t"] == "pill"]
        assert nat["line_band"] is True and max(line) < min(totals), pack


def test_a_low_point_is_labelled_under_the_line_here_and_in_powerpoint():
    spec = dict(SPEC, series=SPEC["series"][:2] + [dict(SPEC["series"][2], values=[12.0, 3.0, 11.0, 2.0])])
    st = resolve({"pack": "consult"})
    nat = native_of(charts.render(spec, W, H, st, "x"))
    assert nat["series"][2]["label_pos"].get("1") == "b"
    ch = chart_of(nat, st)
    line = ch._chartSpace.find(".//" + qn("c:lineChart")).find(qn("c:ser"))
    low = [d for d in line.iter(qn("c:dLbl")) if d.find(qn("c:idx")).get("val") == "1"][0]
    assert low.find(qn("c:dLblPos")).get("val") == "b"


def chart_of(nat, st):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": nat}, st)
    return [s for s in slide.shapes if s.has_chart][0].chart


def test_powerpoint_segment_labels_read_on_their_fill_and_low_segments_carry_none():
    from deck_engine.util import contrast
    spec = {"chart": "stacked", "decimals": 0, "categories": YEARS,
            "series": [{"name": "A", "values": [150, 162, 171, 180]}, {"name": "B", "values": [90, 96, 104, 113]},
                       {"name": "C", "values": [60, 63, 74, 1]}]}
    for pack in ("consult", "dark-ops", "hw-report"):
        st = resolve({"pack": pack})
        nat = native_of(charts.render(spec, W, H, st, "x"))
        bar = chart_of(nat, st)._chartSpace.find(".//" + qn("c:barChart"))
        for ser, s in zip(bar.findall(qn("c:ser")), nat["series"]):
            ink = ser.find(qn("c:dLbls")).find(qn("c:txPr")).find(".//" + qn("a:srgbClr")).get("val")
            assert contrast("#" + ink, s["color"]) >= 3, (pack, s["name"], ink, s["color"])
        gone = [d.find(qn("c:idx")).get("val") for d in bar.findall(qn("c:ser"))[2].iter(qn("c:dLbl")) if d.find(qn("c:delete")) is not None]
        assert gone == ["3"], pack
