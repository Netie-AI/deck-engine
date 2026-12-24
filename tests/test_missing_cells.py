"""A missing cell (empty, null, NaN, text that is no number) is never a figure on a page (#50). A chart leaves the
place empty or, when all its figures are worked out from all the values, is refused; the report names the category and
the column. Rows are fictional. No browser."""
import copy
import re

import pytest
from deck_engine import charts, compose, schema, sources
from deck_engine.docx_charts import native_spec
from deck_engine.style import resolve as style_of

ROWS = [{"site": "North", "sales": 120, "cost": None}, {"site": "South", "sales": 95, "cost": 40},
        {"site": "East", "sales": 88, "cost": 30}]
LOOKS = {p: style_of({"pack": p, "density": "standard"}) for p in ("consult", "hw-report")}


def _bound(*blocks, rows=ROWS):
    data = {"s": {"from": "rows", "rows": copy.deepcopy(rows), "derive": {"margin": "sub:sales:cost"}}}
    spec, prov = sources.resolve({"kind": "deck", "meta": {"title": "Probe (fictional)"}, "data": data, "slides": [
        {"layout": "auto", "title": "Margin", "source": "fictional", "blocks": list(blocks)}]})
    return spec["slides"][0]["blocks"], prov


def _labels(svg):
    """The figures drawn, without the axis ticks."""
    return [t for t in re.findall(r"<text(?! [^>]*data-tick)[^>]*>([^<]*)</text>", svg) if re.fullmatch(r"[-+\u2212]?[\d,.]+%?", t)]


def _chart(kind, *series, cats=("North", "South", "East"), **kw):
    return {"type": "chart", "chart": kind, "categories": list(cats), "series": [{"name": n, "values": v} for n, v in series], **kw}


def test_a_missing_cell_is_left_out_of_the_chart_as_it_is_of_the_table_and_the_report_says_so():
    (chart, table), prov = _bound({"type": "chart", "chart": "column", "data": "s", "x": "site", "y": "margin"},
                                  {"type": "table", "data": "s", "columns": [{"key": "site", "label": "Site"}, {"key": "margin", "label": "Margin", "format": "num"}]})
    assert chart["categories"] == ["North", "South", "East"] and chart["values"] == [None, 55, 58]
    assert table["rows"][0]["margin"] is None
    assert _labels(charts.render(chart, 900, 500, LOOKS["consult"])) == ["55", "58"]
    assert prov[0]["missing"] == ["slides[0].blocks[0]: 'North' has no margin, so the column chart leaves it out"]


def test_nothing_missing_says_nothing():
    _, prov = _bound({"type": "chart", "chart": "column", "data": "s", "x": "site", "y": "sales"})
    assert "missing" not in prov[0]


def test_a_kpi_of_an_empty_cell_is_an_error_and_its_small_line_skips_the_gap():
    item = {"label": "Cost", "field": "cost", "spark": {"field": "cost"}}
    with pytest.raises(sources.DataError) as e:
        _bound({"type": "kpis", "data": "s", "items": [item]})
    assert "'cost' is empty" in e.value.errors[0]
    (kpis,), prov = _bound({"type": "kpis", "data": "s", "row": 1, "items": [item]})
    assert kpis["items"][0]["value"] == "40" and kpis["items"][0]["spark"] == [40, 30]
    assert "'North'" not in prov[0]["missing"][0] and "row 1 has no cost" in prov[0]["missing"][0] and "cost" in prov[0]["missing"][0]


def test_a_point_without_its_place_or_its_size_is_not_drawn():
    (b,), prov = _bound({"type": "chart", "chart": "bubble", "data": "s", "label": "site", "x": "sales", "y": "sales", "size": "cost"})
    assert [(p["label"], p["size"]) for p in b["points"]] == [("South", 40), ("East", 30)]
    assert prov[0]["missing"] == ["slides[0].blocks[0]: 'North' has no cost, so the bubble chart leaves it out"]
    (b,), prov = _bound({"type": "chart", "chart": "scatter", "data": "s", "label": "site", "x": "sales", "y": "cost"})
    assert len(b["points"]) == 2 and "'North' has no cost" in prov[0]["missing"][0]


@pytest.mark.parametrize("kind", charts.WHOLE_KINDS)
def test_a_chart_worked_out_from_all_its_values_is_refused(kind):
    with pytest.raises(sources.DataError) as e:
        _bound({"type": "chart", "chart": kind, "data": "s", "x": "site", "y": ["cost", "sales"] if kind in ("stacked100", "slope") else "cost"})
    assert any("'North'" in x and "cost" in x for x in e.value.errors), e.value.errors


@pytest.mark.parametrize("kind", [k for k in charts.KINDS if k not in charts.POINT_KINDS + ("gantt", "sankey")])
def test_a_typed_null_is_an_empty_place_or_a_spec_error_never_a_zero_and_never_a_crash(kind):
    tried = 0
    for vals in ([60, None, 40], [None, 60, 40], [60, 40, None]):
        for spec in (_chart(kind, ("a", vals)), _chart(kind, ("a", vals), ("b", [30, 20, 10]))):
            full = copy.deepcopy(spec)
            full["series"][0]["values"] = [60, 50, 40]
            if schema._chart(full, "p"):
                continue                                                    # this kind does not take this many series
            tried += 1
            errs = schema._chart(spec, "p")
            assert bool(errs) == (kind in charts.WHOLE_KINDS), (kind, errs)
            for look in LOOKS.values():
                if errs:
                    break
                svg = charts.render(spec, 900, 500, look)
                assert not {"0", "0%", "None", ""} & set(_labels(svg)), (kind, _labels(svg))
                a = next(s for s in native_spec(svg)["series"] if s.get("name") == "a")["values"]
                assert [v is None for v in a] == [v is None for v in vals], (kind, a)
    assert tried


def test_a_stack_with_a_missing_part_prints_no_total():
    svg = charts.render(_chart("stacked", ("a", [60, None, 40]), ("b", [30, 21, 10])), 900, 500, LOOKS["consult"])
    got = _labels(svg)
    assert got.count("21") == 1 and "90" in got and "50" in got


def test_an_area_with_a_gap_is_drawn_as_a_line():
    """PowerPoint fills an area down to zero where a value is missing."""
    svg = charts.render(_chart("area", ("a", [60, None, 40])), 900, 500, LOOKS["consult"])
    assert native_spec(svg)["chart"] == "line"
    assert native_spec(charts.render(_chart("area", ("a", [60, 50, 40])), 900, 500, LOOKS["consult"]))["chart"] == "area"


@pytest.mark.parametrize("kind", ["column", "stacked", "hbar", "line", "area", "combo", "tornado", "dumbbell", "lollipop", "bullet"])
def test_the_native_chart_has_no_point_where_the_cell_is_empty(kind):
    from pptx import Presentation
    from deck_engine import pptx_out
    spec = _chart(kind, ("a", [60, None, 40]), *([] if kind in ("hbar", "lollipop", "line", "area") else [("b", [30, 20, 10])]))
    if kind == "combo":
        spec["series"][1]["type"] = "line"
    assert schema._chart(spec, "p") == []
    for look in LOOKS.values():
        native = native_spec(charts.render(spec, 900, 500, look))
        slide = Presentation().slides.add_slide(Presentation().slide_layouts[6])
        ch = pptx_out._chart(slide, {"spec": native, "x": 0, "y": 0, "w": 900, "h": 500}, look)
        a = next(s for p in ch.plots for s in p.series if s.name == "a")
        assert [v is None for v in a.values] == [False, True, False], (kind, a.values)
        assert "<c:v>0</c:v>" not in a._element.xml.split("c:val>")[1]
        if kind in ("line", "area", "combo"):                               # the browser draws the line on to the next point
            blank = ch._chartSpace.find(".//{*}dispBlanksAs")
            assert blank.get("val") == "span"


def test_compose_leaves_the_row_out_says_so_and_never_shares_out_a_part():
    notes = []
    b = compose.chart_block({"type": "bar", "label": "Cost", "x": "site", "series": ["cost"], "rows": ROWS}, notes)
    assert b["categories"] == ["South", "East"] and b["values"] == [40, 30]
    assert notes == ["chart 'Cost': 'North' has no cost, left out"]
    for kind in ("pie", "waterfall"):
        b = compose.chart_block({"type": kind, "label": "Cost", "x": "site", "series": ["cost"], "rows": ROWS}, [])
        assert b["chart"] not in charts.WHOLE_KINDS and schema._chart(b, "p") == []
