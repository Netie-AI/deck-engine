"""Dumbbell chart (before/after per item): schema, SVG, native PPTX. No browser; fictional data.

The browser render of examples/before-after.json is covered by tests/test_render.py (0 fails, native charts).
"""
import html as _html
import io
import json
import re

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.util import Emu

from conftest import load
from deck_engine import charts, pptx_out, schema, skills
from deck_engine.style import resolve

W, H = 900, 480
SITES = ["Penang", "Ipoh", "Kuching", "Melaka"]
SPEC = {"chart": "dumbbell", "categories": SITES, "decimals": 1,
        "series": [{"name": "Before", "values": [9.4, 8.1, 8.8, 7.2]},
                   {"name": "After", "values": [6.1, 6.9, 7.0, 6.6]}]}


def native_of(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def deck_with(block):
    return {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "consult"},
            "slides": [{"layout": "auto", "title": "t", "blocks": [dict({"type": "chart"}, **block)]}]}


def test_dumbbell_is_a_listed_kind_and_the_model_is_told_about_it():
    assert "dumbbell" in charts.KINDS
    assert "dumbbell" in skills.catalog()["charts"]
    assert "dumbbell:" in skills.DECK_FIELDS["chart"]
    assert "`dumbbell`" in skills.DIRECTOR.read_text(encoding="utf-8")


def test_schema_needs_exactly_two_series_and_one_full_pair():
    assert schema.validate(deck_with(SPEC)) == []
    one = dict(SPEC, series=SPEC["series"][:1])
    three = dict(SPEC, series=SPEC["series"] + [{"name": "Later", "values": [5, 5, 5, 5]}])
    empty = dict(SPEC, series=[{"name": "B", "values": [None] * 4}, {"name": "A", "values": [1, 2, 3, 4]}])
    for bad, word in ((one, "exactly 2 series"), (three, "exactly 2 series"), (empty, "both values")):
        errs = schema.validate(deck_with(bad))
        assert any(word in e for e in errs), errs


def test_svg_draws_a_stem_two_dots_and_both_values_per_item_and_the_change():
    st = resolve({"pack": "consult"})
    doc = charts.render(SPEC, W, H, st, "x")
    svg = doc[doc.index("<svg"):]
    assert svg.count('stroke-width="10" stroke-linecap="round"') == 4         # four stems; n<=4 uses a thicker stem so the marks read at pitch size
    assert svg.count("<circle") == 4 * 2 + 2                                 # two dots per item, two legend keys
    for v in ("9.4", "6.1", "8.1", "6.9", "-3.3", "-1.2", "-1.8", "-0.6"):
        assert f">{v}<" in svg, v
    for site in SITES:
        assert f">{site}<" in svg
    # nothing under 14px (governance floor)
    assert min(int(x) for x in re.findall(r'font-size="(\d+)"', svg)) >= 14


def test_lowest_label_stays_above_the_axis_floor():
    st = resolve({"pack": "consult"})
    nat = native_of(charts.render(SPEC, W, H, st, "x"))
    lo, hi = nat["frame"]["y"]
    assert lo < 6.1 and hi >= 9.4
    # room for the label under the lowest dot: the axis does not start at the lowest value
    ph = nat["frame"]["plot"][3] * H
    assert ph * (6.1 - lo) / (hi - lo) >= 18


def test_highlight_keeps_the_item_strong_and_fades_the_others():
    st = resolve({"pack": "consult"})
    nat = native_of(charts.render(dict(SPEC, highlight="Penang"), W, H, st, "x"))
    pcs = nat["point_colors"]
    assert pcs[0] == st.c["accent"] and len(set(pcs)) == 2 and pcs[1] == pcs[2] == pcs[3]
    assert nat["highlight"] == [0]


def test_percent_change_reads_in_points():
    st = resolve({"pack": "consult"})
    spec = dict(SPEC, unit="%", decimals=0, series=[{"name": "B", "values": [58, 63, 61, 69]},
                                                     {"name": "A", "values": [74, 71, 60, 72]}])
    svg = charts.render(spec, W, H, st, "x")
    assert ">+16pt<" in svg and ">+8pt<" in svg and ">74%<" in svg
    # a one-point move leaves no room beside its stem: the two value labels (61%, 60%) tell it
    assert ">-1pt<" not in svg and ">61%<" in svg and ">60%<" in svg


def test_native_pptx_is_a_marker_only_line_chart_with_high_low_stems_and_no_picture():
    st = resolve({"pack": "consult"})
    doc = charts.render(dict(SPEC, highlight=0, target={"value": 7.5, "label": "Goal"}), W, H, st, "x")
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 6350), Emu(1080 * 6350)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": native_of(doc)}, st)
    buf = io.BytesIO()
    prs.save(buf)
    slide = Presentation(io.BytesIO(buf.getvalue())).slides[0]
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes]
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    lc = ch._chartSpace.find(".//" + qn("c:lineChart"))
    assert lc is not None and lc.find(qn("c:hiLowLines")) is not None
    order = [c.tag.split("}")[1] for c in lc]
    assert order.index("hiLowLines") > order.index("ser") and order.index("hiLowLines") < order.index("axId")
    for ser in lc.findall(qn("c:ser")):
        assert ser.find(qn("c:spPr")).find(qn("a:ln")).find(qn("a:noFill")) is not None   # no connecting line
        assert ser.find(qn("c:marker")).find(qn("c:symbol")).get("val") == "circle"
        assert len(ser.findall(".//" + qn("c:dLbl"))) == 4                                  # every value labelled
    s1 = ch.plots[0].series[1]
    assert str(s1.points[0].marker.format.fill.fore_color.rgb) == st.c["accent"].lstrip("#")
    # pinned to the SVG plot box and value range, so the change labels land beside the stems
    nat = native_of(doc)
    va = ch._chartSpace.valAx_lst[0]
    assert float(va.find(qn("c:scaling")).find(qn("c:min")).get("val")) == nat["frame"]["y"][0]
    texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
    assert "-3.3" in texts and "Goal" in texts


def test_example_validates():
    assert schema.validate(load("before-after.json")) == []
