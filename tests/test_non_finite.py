"""NaN and Infinity (Python's json reads both tokens; CSV and JSON exports write NaN for an empty
cell) used to crash a bound render (500) or print 'nan'. NaN is now a missing cell, as an empty
one is; an infinite cell is a data error naming the cell; a spec carrying either is a spec error.
No browser needed except the HTTP render, which asks for html only. Rows are fictional."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from deck_engine import compose, schema, sources
from deck_engine.util import fmt_num

ROWS = [{"site": "North", "sales": "120", "cost": "NaN"}, {"site": "South", "sales": "95", "cost": "40"},
        {"site": "East", "sales": "88", "cost": "30"}]


def _deck(rows):
    data = {"s": {"from": "rows", "rows": rows, "derive": {"margin": "sub:sales:cost"}},
            "tot": {"from": "rows", "rows": rows, "agg": {"sales": "sum:sales", "cost": "sum:cost"}}}
    return {"kind": "deck", "meta": {"title": "Probe (fictional)"}, "style": {"pack": "consult"}, "data": data,
            "slides": [{"layout": "auto", "title": "Margin by site (fictional)", "source": "fictional", "blocks": [
                {"type": "kpis", "data": "tot", "items": [{"label": "Sales", "field": "sales"}, {"label": "Cost", "field": "cost"}]},
                {"type": "table", "data": "s", "columns": [{"key": "site", "label": "Site"},
                                                           {"key": "cost", "label": "Cost", "format": "num"},
                                                           {"key": "margin", "label": "Margin", "format": "num"}]}]}]}


def test_num_reads_nan_and_infinity_as_no_number():
    for v in ("nan", "NaN", "inf", "-Infinity", "1e400", float("nan"), float("inf")):
        assert compose._num(v) is None, v
    assert compose._num("1,234.5") == 1234.5 and compose._num(0) == 0.0


def test_fmt_num_never_prints_nan_or_inf():
    assert fmt_num(float("nan")) == "" and fmt_num(float("-inf"), 1, "%") == ""
    assert fmt_num(-1234.0) == "-1,234" and fmt_num("NaN") == "NaN"     # text stays what the row says


def test_nan_cells_bind_as_missing_like_an_empty_cell():
    nan_spec, _ = sources.resolve(_deck(copy.deepcopy(ROWS)))
    empty = copy.deepcopy(ROWS)
    empty[0]["cost"] = ""
    empty_spec, _ = sources.resolve(_deck(empty))
    kn, ke = nan_spec["slides"][0]["blocks"][0], empty_spec["slides"][0]["blocks"][0]
    assert [i["value"] for i in kn["items"]] == [i["value"] for i in ke["items"]] == ["303", "70"]
    tn = nan_spec["slides"][0]["blocks"][1]
    assert tn["rows"][0].get("margin") in (None, "")                        # no figure for North


def test_json_nan_float_is_missing_and_infinity_is_refused():
    rows = json.loads('[{"site": "North", "cost": NaN, "sales": 1}, {"site": "South", "cost": 40, "sales": 2}]')
    spec, _ = sources.resolve(_deck(rows))
    assert spec["slides"][0]["blocks"][0]["items"][1]["value"] == "40"
    for bad, shown in (('Infinity', "'inf'"), ('"inf"', "'inf'"), ('"1e400"', "'1e400'"), ('"-Infinity"', "'-Infinity'")):
        rows = json.loads('[{"site": "North", "cost": %s, "sales": 1}]' % bad)
        with pytest.raises(sources.DataError) as e:
            sources.resolve(_deck(rows))
        assert e.value.errors == [f"data.s: row 1 column 'cost' is {shown}, not a finite number"], e.value.errors


def test_text_that_is_not_a_numeral_is_left_alone():
    rows = [{"site": "Nan Shan", "cost": "n/a", "sales": "Infinity Mall"}]
    sets, _ = sources.load({"s": {"from": "rows", "rows": rows}})       # no error, no crash
    assert sets["s"] == rows


def test_spec_with_nan_or_infinity_is_a_spec_error():
    spec = json.loads('{"kind": "doc", "style": {"pack": "memo"}, "meta": {"title": "x"}, "body": ['
                      '{"type": "chart", "chart": "column", "categories": ["a", "b"], "values": [1, NaN]},'
                      '{"type": "kpis", "items": [{"label": "x", "value": "1", "spark": [1, Infinity]}]}]}')
    errs = schema.validate(spec)
    assert errs == ["spec.body[0].values[1]: nan is not a number; write the figure, or leave the cell empty",
                    "spec.body[1].items[0].spark[1]: inf is not a number; write the figure, or leave the cell empty"]


@pytest.fixture
def client(policy):
    from deck_engine.api import create_app
    return TestClient(create_app())


def test_http_render_answers_422_not_500(client):
    inf = '{"spec": %s, "bind_data": true, "format": "html"}' % json.dumps(_deck(ROWS)).replace('"NaN"', "Infinity")
    r = client.post("/render", content=inf, headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"] == "data", r.text
    nan = '{"spec": %s, "bind_data": true, "format": "html"}' % json.dumps(_deck(ROWS)).replace('"NaN"', "NaN")
    r = client.post("/render", content=nan, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text[:300]
