"""Payback chart: cash flow per period, cumulative line, payback marked. Schema, maths, SVG, native PPTX,
evidence. No browser; fictional data. The browser render of examples/before-after.json (slide 3) is in
tests/test_render.py."""
import html as _html
import io
import json
import re

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.util import Emu

from deck_engine import charts, pptx_out, schema, skills, story
from deck_engine.style import resolve

W, H = 900, 480
YEARS = ["Y0", "Y1", "Y2", "Y3", "Y4", "Y5"]
FLOWS = [-6.5, 1.8, 2.6, 3.0, 1.8, 1.9]
SPEC = {"chart": "payback", "categories": YEARS, "values": FLOWS, "decimals": 1, "unit": "m", "period": "years"}


def native_of(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def deck_with(block):
    return {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "consult"},
            "slides": [{"layout": "auto", "title": "t", "blocks": [dict({"type": "chart"}, **block)]}]}


@pytest.mark.parametrize("flows, want", [
    ([-10, 4, 4, 4], 2.5),               # -10, -6, -2, +2: half way through period 3
    ([-3, 3], 1.0),                      # exactly zero at the end of period 1
    ([-6.5, 1.8, 2.6, 3.0, 1.8, 1.9], 2.7),
    ([-10, 2, 2], None),                 # never reaches zero: no payback is claimed
    ([5, 5], None),                      # nothing to pay back
    ([2, -5, 4], 1.75),                  # 2, -3, +1: below zero after period 1, back 3/4 of the way into period 2
])
def test_payback_point_is_where_the_running_total_first_reaches_zero(flows, want):
    got = charts.payback_point(flows)
    assert (got is None) if want is None else abs(got - want) < 0.05


def test_schema_and_skills():
    assert schema.validate(deck_with(SPEC)) == []
    two = {k: v for k, v in SPEC.items() if k != "values"}
    two["series"] = [{"values": FLOWS}, {"values": FLOWS}]
    short = dict(SPEC, categories=["Y0"], values=[-1])
    text = dict(SPEC, values=[-6.5, "n/a", 2.6, 3.0, 1.8, 1.9])
    for bad, word in ((two, "one series"), (short, "2 to 24"), (text, "a number")):
        assert any(word in e for e in schema.validate(deck_with(bad))), word
    assert "payback" in charts.KINDS and "payback:" in skills.DECK_FIELDS["chart"]
    assert "`payback`" in skills.DIRECTOR.read_text(encoding="utf-8")


def test_svg_draws_columns_the_cumulative_line_and_the_marker():
    st = resolve({"pack": "consult"})
    svg = charts.render(SPEC, W, H, st, "x")
    assert svg.count('rx="1.5"/>') == len(YEARS)                         # one column per period
    assert ">Payback 2.7 years<" in svg and ">4.6m<" in svg               # pill and the running total at the end
    for v in ("-6.5", "1.8", "2.6", "3.0", "1.9"):
        assert f">{v}<" in svg
    nat = native_of(svg)
    assert nat["payback"] == pytest.approx(2.7, abs=0.01)
    assert nat["series"][1]["values"] == pytest.approx([-6.5, -4.7, -2.1, 0.9, 2.7, 4.6])
    assert nat["series"][0]["point_colors"][0] != nat["series"][0]["point_colors"][1]   # outflow grey
    kinds = [m["t"] for m in nat["marks"]]
    assert kinds.count("line") == 1 and kinds.count("pill") == 1 and kinds.count("dot") == 1
    assert min(int(x) for x in re.findall(r'font-size="(\d+)"', svg)) >= 14


def test_no_payback_says_so_and_draws_no_marker():
    st = resolve({"pack": "consult"})
    nat = native_of(charts.render(dict(SPEC, values=[-10, 1, 1, 1, 1, 1]), W, H, st, "x"))
    assert nat["payback"] is None
    assert [m["lines"] for m in nat["marks"] if m["t"] == "pill"] == [["No payback in 5 years"]]
    assert not [m for m in nat["marks"] if m["t"] == "line"]


def test_chinese_labels():
    st = resolve({"pack": "hw-report"})
    svg = charts.render(dict(SPEC, period="年", categories=["第0年", "第1年", "第2年", "第3年", "第4年", "第5年"]), W, H, st, "x")
    assert ">回本期 2.7年<" in svg and ">累计<" in svg


def test_inflow_columns_never_share_the_line_colour():
    for pack in ("consult", "hw-report", "huawei-red", "dark-ops"):
        st = resolve({"pack": pack})
        nat = native_of(charts.render(SPEC, W, H, st, "x"))
        assert nat["series"][0]["point_colors"][1].lower() != nat["series"][1]["color"].lower(), pack


def test_native_pptx_has_columns_and_the_line_on_the_same_axes_and_no_picture():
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
    bar, line = pa.find(qn("c:barChart")), pa.find(qn("c:lineChart"))
    assert len(bar.findall(qn("c:ser"))) == 1 and len(line.findall(qn("c:ser"))) == 1
    ids = lambda el: [a.get("val") for a in el.findall(qn("c:axId"))]
    assert ids(bar) == ids(line) and len(pa.findall(qn("c:valAx"))) == 1    # one value axis for both
    vals = [float(v.text) for v in line.find(qn("c:ser")).find(qn("c:val")).iter(qn("c:v"))]
    assert vals == pytest.approx([-6.5, -4.7, -2.1, 0.9, 2.7, 4.6])
    texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
    assert "Payback 2.7 years" in texts


def test_evidence_counts_the_cumulative_and_the_payback_figure():
    slide = {"title": "Pays back in 2.7 years and returns 4.6 by year 5", "blocks": [dict({"type": "chart"}, **SPEC)]}
    pool = story.evidence_pool(slide)
    assert any(abs(x - 2.7) < 1e-9 for x in pool) and any(abs(x - 4.6) < 1e-6 for x in pool)


def test_no_line_runs_through_a_number():
    """Pays back at exactly one year (the marker stands on a bar) and the running total crosses the top of the next bar."""
    spec = {"chart": "payback", "categories": ["Y0", "Y1", "Y2", "Y3"], "values": [-3.0, 3.0, 3.1, 3.2], "decimals": 1, "period": "years"}
    st = resolve({"pack": "consult"})
    nat = native_of(charts.render(spec, W, H, st, "x"))
    assert nat["label_pos"][2] in ("inEnd", "ctr", "inBase") and nat["label_pos"][3] == "outEnd"
    marker = [m for m in nat["marks"] if m["t"] == "line"]
    assert len(marker) == 2 and marker[0]["pts"][1][1] < marker[1]["pts"][0][1]       # the marker breaks round "3.0"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": nat}, st)
    bar = [s for s in slide.shapes if s.has_chart][0].chart._chartSpace.find(".//" + qn("c:barChart")).find(qn("c:ser"))
    assert [d.find(qn("c:idx")).get("val") for d in bar.iter(qn("c:dLbl"))] == ["2"]
