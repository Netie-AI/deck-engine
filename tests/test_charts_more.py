"""New chart kinds: radar, gantt, tornado, stacked100, pareto, and the treemap diagram."""
import pytest

from deck_engine import charts, charts_more, diagrams, schema
from deck_engine import style

ST = style.resolve({"pack": "hw-report"})


def _deck(block):
    return {"kind": "deck", "meta": {"title": "t"}, "slides": [{"title": "t", "blocks": [block]}]}


def test_stacked100_shares_sum_to_100():
    s = charts_more.stacked100({"categories": ["a", "b"], "series": [{"values": [1, 3]}, {"values": [3, 1]}]})
    assert s["chart"] == "stacked" and s["unit"] == "%"
    assert [s["series"][0]["values"][j] + s["series"][1]["values"][j] for j in range(2)] == [100, 100]
    assert s["series"][0]["values"] == [25.0, 75.0]


def test_pareto_sorts_and_cumulates():
    s = charts_more.pareto({"categories": ["a", "b", "c"], "series": [{"values": [1, 6, 3]}]})
    assert s["categories"] == ["b", "c", "a"]
    assert s["series"][0]["values"] == [6, 3, 1]
    assert s["series"][1]["values"] == [60.0, 90.0, 100.0] and s["series"][1]["type"] == "line"


def test_gantt_native_series_are_start_and_length():
    assert charts_more.gantt_series({"start": [0, 2], "end": [1, 5]})[1]["values"] == [1, 3]


@pytest.mark.parametrize("block,needle", [
    ({"chart": "gantt", "categories": ["a"], "start": [2], "end": [1]}, "end >= start"),
    ({"chart": "gantt", "categories": ["a", "b"], "start": [0], "end": [1]}, "same length"),
    ({"chart": "radar", "categories": ["a", "b"], "values": [1, 2]}, "3 to 10"),
    ({"chart": "tornado", "categories": ["a"], "values": [1]}, "exactly 2"),
    ({"chart": "pareto", "categories": ["a"], "series": [{"values": [1]}, {"values": [2]}]}, "exactly 1"),
    ({"chart": "stacked100", "categories": ["a"], "series": [{"values": [-1]}, {"values": [2]}]}, "zero or more"),
])
def test_schema_refuses_bad_specs(block, needle):
    errs = schema.validate(_deck(dict(block, type="chart")))
    assert any(needle in e for e in errs), errs


@pytest.mark.parametrize("kind,spec", [
    ("radar", {"categories": ["a", "b", "c"], "series": [{"name": "x", "values": [1, 2, 3]}]}),
    ("gantt", {"categories": ["a", "b"], "start": [0, 1], "end": [1, 1]}),
    ("tornado", {"categories": ["a", "b"], "series": [{"name": "l", "values": [1, 2]}, {"name": "r", "values": [3, 4]}]}),
    ("stacked100", {"categories": ["a"], "series": [{"values": [1]}, {"values": [3]}]}),
    ("pareto", {"categories": ["a", "b"], "values": [1, 3]}),
])
def test_kinds_render_and_validate(kind, spec):
    assert schema.validate(_deck(dict(spec, type="chart", chart=kind))) == []
    html = charts.render(dict(spec, chart=kind), 800, 400, ST)
    assert "<svg" in html and "data-chart" in html


def test_treemap_areas_fill_the_box():
    rects = diagrams._squarify([6, 3, 1], 0, 0, 100, 50)
    assert len(rects) == 3
    assert abs(sum(w * h for _, _, w, h in rects) - 5000) < 1e-6
    assert abs(rects[0][2] * rects[0][3] - 3000) < 1e-6


def test_new_kinds_build_native_pptx(tmp_path):
    from pptx import Presentation
    from pptx.enum.chart import XL_CHART_TYPE
    import io
    from deck_engine import engine
    spec = {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "hw-report"}, "slides": [
        {"layout": "panels", "title": "t", "blocks": [
            {"type": "chart", "chart": "radar", "col": 0, "categories": ["a", "b", "c"], "values": [1, 2, 3]},
            {"type": "chart", "chart": "gantt", "col": 1, "categories": ["a", "b"], "start": [0, 1], "end": [1, 2]},
            {"type": "chart", "chart": "tornado", "col": 2, "categories": ["a"], "series": [{"values": [1]}, {"values": [2]}]}]}]}
    out = engine.render(spec, formats=("pptx",))
    types = [sh.chart.chart_type for sh in Presentation(io.BytesIO(out["files"]["deck.pptx"])).slides[0].shapes if sh.has_chart]
    assert types == [XL_CHART_TYPE.RADAR_MARKERS, XL_CHART_TYPE.BAR_STACKED, XL_CHART_TYPE.BAR_CLUSTERED]


def test_hw_vivid_pack_builds_on_hw_report():
    from deck_engine import charts as C, html as H, style as S
    st = S.resolve({"pack": "hw-vivid"})
    assert st.c["accent"] == "#C7000B" and st.c["accent2"] == "#0062AD"
    assert len(st.c["series"]) >= 6 and st.title_style == "bar"
    assert C._polish(st) and not C._polish(S.resolve({"pack": "huawei-red"}))
    spec = {"kind": "deck", "meta": {"title": "t"}, "style": {"pack": "hw-vivid"},
            "slides": [{"title": "t", "blocks": [{"type": "text", "text": "x"}]}]}
    page, _ = H.build(spec)
    assert 'class="slide pk-hw-vivid pk-hw-report"' in page
