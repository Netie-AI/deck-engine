"""A line or area chart's target line is a series in the native PPTX chart (T10): dashed, constant, no
markers, labels or legend entry, on the same axes, so it moves when the data is edited in PowerPoint. Bars
keep the line shape (a series would stop at the bar centres). No browser here; fictional data."""
import html as _html
import io
import json
import re

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.util import Emu

from deck_engine import charts, pptx_out
from deck_engine.style import resolve

W, H = 900, 480
CATS = ["Q1", "Q2", "Q3", "Q4"]


def native_of(doc):
    return json.loads(_html.unescape(re.search(r'data-chart="([^"]*)"', doc).group(1)))


def build(spec, pack="consult"):
    st = resolve({"pack": pack})
    nat = native_of(charts.render(spec, W, H, st, "x"))
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 6350), Emu(1080 * 6350)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pptx_out.add_chart(slide, {"x": 100, "y": 100, "w": W, "h": H, "spec": nat}, st)
    buf = io.BytesIO()
    prs.save(buf)
    slide = Presentation(io.BytesIO(buf.getvalue())).slides[0]
    ch = [s for s in slide.shapes if s.has_chart][0].chart
    return nat, slide, ch._chartSpace


def target_ser(cs):
    for ser in cs.iter(qn("c:ser")):
        tx = ser.find(qn("c:tx"))
        if tx is not None and tx.find(qn("c:v")) is not None and tx.find(qn("c:v")).text == "Target":
            return ser
    return None


def test_target_marks_carry_the_value_on_every_kind():
    for spec, want in (({"chart": "line", "categories": CATS, "values": [61, 66, 70, 74], "target": 80}, 80),
                       ({"chart": "line", "categories": CATS, "values": [61, 66, 70, 74], "target": {"value": 80}}, 80),
                       ({"chart": "column", "categories": CATS, "values": [70, 64, 58, 52], "target": {"value": 50}}, 50)):
        nat = native_of(charts.render(spec, W, H, resolve({"pack": "consult"}), "x"))
        lines = [m for m in nat["marks"] if m["t"] == "line"]
        assert lines and all(m.get("target") == want for m in lines), spec


def test_line_target_is_a_dashed_constant_series_and_no_line_shape():
    for target in (80, {"value": 80, "label": "Target 80%"}):
        nat, slide, cs = build({"chart": "line", "categories": CATS, "values": [61, 66, 70, 74], "unit": "%", "target": target})
        ser = target_ser(cs)
        assert ser is not None and ser.getparent().tag == qn("c:lineChart")
        vals = [float(v.text) for v in ser.find(qn("c:val")).iter(qn("c:v"))]
        assert vals == [80.0] * 4
        assert ser.find(".//" + qn("a:prstDash")).get("val") == "dash"
        assert ser.find(qn("c:marker")).find(qn("c:symbol")).get("val") == "none"
        assert ser.find(qn("c:dLbls")).find(qn("c:delete")).get("val") == "1"
        assert not [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]
        assert [s for s in slide.shapes if s.has_text_frame and s.text_frame.text.startswith("Target")]   # the label stays a shape


def test_area_target_gets_a_line_group_on_the_same_axes():
    _, _, cs = build({"chart": "area", "categories": CATS, "values": [61, 66, 70, 74], "target": {"value": 80}})
    ser = target_ser(cs)
    area, line = cs.find(".//" + qn("c:areaChart")), ser.getparent()
    assert line.tag == qn("c:lineChart") and line is not area
    ids = lambda el: [a.get("val") for a in el.findall(qn("c:axId"))]
    assert ids(line) == ids(area)


def test_two_series_hide_the_target_from_the_legend():
    _, _, cs = build({"chart": "line", "categories": CATS, "target": {"value": 80},
                      "series": [{"name": "North", "values": [61, 66, 70, 74]}, {"name": "South", "values": [55, 60, 64, 69]}]})
    ser = target_ser(cs)
    idx = ser.find(qn("c:idx")).get("val")
    le = cs.find(".//" + qn("c:legendEntry"))
    assert le is not None and le.find(qn("c:idx")).get("val") == idx and le.find(qn("c:delete")).get("val") == "1"


def test_bars_keep_the_line_shape():
    _, slide, cs = build({"chart": "column", "categories": CATS, "values": [70, 64, 58, 52], "target": {"value": 50}})
    assert target_ser(cs) is None
    assert [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]
