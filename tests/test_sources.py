"""Data sources: transforms, binding, the DMS adapter (against a fake DMS) and the API gate."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from deck_engine import critic, sources

# A fake DMS: the two warehouse routes, a Space grant, and a table big enough to need paging.
LOCATIONS = [
    {"location_id": "WH-A", "capacity_kg": 100000.0, "current_load_kg": 72000.0},
    {"location_id": "WH-B", "capacity_kg": 80000.0, "current_load_kg": 45000.0},
    {"location_id": "WH-C", "capacity_kg": 60000.0, "current_load_kg": 58000.0},
]
BIG = [{"n": i, "kind": "odd" if i % 2 else "even", "qty": i} for i in range(1200)]
GRANTS = {"sp_ops": {"locations", "big"}, None: {"locations"}}


def fake_dms(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        space = req.url.params.get("space_id")
        allowed = GRANTS.get(space, set())
        if req.url.path == "/v1/library/warehouse/tables":
            return httpx.Response(200, json=[{"table": t, "row_count": 1} for t in sorted(allowed)])
        parts = req.url.path.split("/")
        if req.url.path.endswith("/preview") and len(parts) == 6:
            table = parts[4]
            if table not in allowed:
                return httpx.Response(403, json={"detail": {"code": "warehouse_not_in_space",
                                                            "message": f"{table} not in scope", "scope": f"space:{space}"}})
            rows = {"locations": LOCATIONS, "big": BIG}[table]
            lim, off = int(req.url.params["limit"]), int(req.url.params["offset"])
            return httpx.Response(200, json={"table": table, "columns": list(rows[0]), "rows": rows[off:off + lim],
                                             "row_count": len(rows), "scope": f"space:{space}" if space else "company-default"})
        return httpx.Response(404, json={"detail": "Not Found"})
    return httpx.MockTransport(handler)


@pytest.fixture
def dms():
    saved = dict(sources.POLICY)
    calls = []
    sources.POLICY.update(dms_url="http://dms.test:8091", transport=fake_dms(calls))
    yield calls
    sources.POLICY.clear()
    sources.POLICY.update(saved)


def deck(blocks, data, title="Load is {{site.load_pct:.0f}}% across {{util.#}} sites"):
    return {"kind": "deck", "data": data, "slides": [
        {"layout": "auto", "title": title, "source": "Fake DMS", "blocks": blocks}]}


# ---------------------------------------------------------------- transform

def test_transform_runs_in_order():
    rows = [{"r": "N", "a": 10, "b": 4}, {"r": "N", "a": 5, "b": 1}, {"r": "S", "a": 2, "b": 2}, {"r": "S", "a": 7, "b": 9}]
    out = sources.transform(rows, {
        "derive": {"gap": "sub:a:b"}, "filter": {"gap": {"gte": 0}},
        "group_by": "r", "agg": {"a": "sum:a", "b": "sum:b", "n": "count"},
        "derive_after": {"share": "pct:b:a"}, "sort": "-a", "top": 5}, "data.x")
    assert out == [{"r": "N", "a": 15, "b": 5, "n": 2, "share": pytest.approx(33.333333333)},
                   {"r": "S", "a": 2, "b": 2, "n": 1, "share": 100.0}]


def test_agg_without_group_gives_one_row_and_filters_take_lists():
    rows = [{"k": "x", "v": 1.5}, {"k": "y", "v": 2.5}, {"k": "z", "v": 9}]
    assert sources.transform(rows, {"filter": {"k": ["x", "y"]}, "agg": {"t": "sum:v", "m": "max:v"}}, "d") == [{"t": 4.0, "m": 2.5}]


def test_derive_refuses_an_unknown_operand_instead_of_blanking():
    with pytest.raises(sources.DataError) as e:
        sources.transform([{"a": 1}], {"derive": {"x": "div:missing:1000"}}, "data.s")
    assert "data.s.derive.x: 'missing' is not a column" in e.value.errors[0]


def test_bad_transform_fields_are_named():
    with pytest.raises(sources.DataError) as e:
        sources.transform([], {"agg": {"t": "median:v"}, "top": 0, "filter": {"v": {"between": 1}}}, "data.q")
    text = " ".join(e.value.errors)
    assert "data.q.agg.t" in text and "data.q.top" in text and "data.q.filter.v" in text


# ---------------------------------------------------------------- binding

def test_resolve_binds_chart_table_kpis_and_text():
    data = {"util": {"from": "rows", "rows": LOCATIONS, "derive": {"load_pct": "pct:current_load_kg:capacity_kg"},
                     "sort": "-load_pct"},
            "site": {"from": "rows", "rows": LOCATIONS,
                     "agg": {"cap": "sum:capacity_kg", "load": "sum:current_load_kg"},
                     "derive_after": {"load_pct": "pct:load:cap"}}}
    spec = deck([
        {"type": "chart", "chart": "hbar", "data": "util", "x": "location_id", "y": "load_pct", "decimals": 0},
        {"type": "table", "data": "util", "columns": [{"key": "location_id", "label": "Site"},
                                                      {"key": "load_pct", "label": "Load", "format": "pct"}]},
        {"type": "kpis", "data": "site", "items": [{"label": "Capacity", "field": "cap", "unit": " kg"},
                                                  {"label": "Load", "field": "load_pct", "decimals": 1, "unit": "%"}]},
    ], data)
    out, prov = sources.resolve(spec)
    assert "data" not in out
    s = out["slides"][0]
    assert s["title"] == "Load is 73% across 3 sites"
    chart, table, kpis = s["blocks"]
    assert chart["categories"] == ["WH-C", "WH-A", "WH-B"] and chart["values"][0] == pytest.approx(96.666666667)
    assert "data" not in chart and "x" not in chart
    assert [r["location_id"] for r in table["rows"]] == ["WH-C", "WH-A", "WH-B"]
    assert [i["value"] for i in kpis["items"]] == ["240,000", "72.9"]
    assert [p["name"] for p in prov] == ["util", "site"] and prov[0]["origin"] == "inline"
    assert prov[1]["transform"]["agg"] == {"cap": "sum:capacity_kg", "load": "sum:current_load_kg"}


def test_multi_series_chart_uses_names_and_tables_build_their_own_columns():
    rows = [{"sku": "A", "on_hand_kg": 60, "reorder_kg": 250}, {"sku": "B", "on_hand_kg": 150, "reorder_kg": 300}]
    spec = deck([{"type": "chart", "chart": "column", "data": "s", "x": "sku", "y": ["on_hand_kg", "reorder_kg"],
                  "names": {"on_hand_kg": "On hand"}},
                 {"type": "table", "data": "s"}],
                {"s": {"from": "rows", "rows": rows}}, title="SKU A is short")
    out, _ = sources.resolve(spec)
    chart, table = out["slides"][0]["blocks"]
    assert [x["name"] for x in chart["series"]] == ["On hand", "Reorder (kg)"]
    assert chart["series"][1]["values"] == [250, 300]
    assert [c["key"] for c in table["columns"]] == ["sku", "on_hand_kg", "reorder_kg"]


def test_unknown_names_and_empty_values_are_refused_not_rendered():
    spec = deck([{"type": "chart", "chart": "column", "data": "nope"},
                 {"type": "kpis", "data": "s", "items": [{"label": "X", "field": "v"}]}],
                {"s": {"from": "rows", "rows": [{"v": None, "w": 1}]}},
                title="{{s.missing}} and {{s[3].w}} and {{other.w}}")
    with pytest.raises(sources.DataError) as e:
        sources.resolve(spec)
    text = "\n".join(e.value.errors)
    assert "no dataset 'nope'" in text
    assert "'v' is empty" in text
    assert "no column 'missing'" in text and "asks for row 3" in text and "names no dataset" in text


def test_a_leftover_placeholder_fails_governance():
    assert critic.PLACEHOLDER.search("Revenue {{sales.total}}")


def test_url_in_a_spec_is_refused_and_file_is_cli_only(tmp_path):
    with pytest.raises(sources.DataError) as e:
        sources.load({"x": {"from": "dms", "table": "t", "url": "http://elsewhere"}})
    assert "the DMS URL is the engine's setting" in e.value.errors[0]
    (tmp_path / "plan.csv").write_text("region,sales\nNorth,1200\nSouth,830.5\n", encoding="utf-8")
    sets, prov = sources.load({"p": {"from": "file", "path": "plan.csv"}}, base_dir=tmp_path)
    assert sets["p"] == [{"region": "North", "sales": 1200}, {"region": "South", "sales": 830.5}]
    saved = dict(sources.POLICY)
    sources.POLICY["server"] = True
    try:
        with pytest.raises(sources.DataError, match="CLI only"):
            sources.load({"p": {"from": "file", "path": "plan.csv"}}, base_dir=tmp_path)
    finally:
        sources.POLICY.update(saved)


# ---------------------------------------------------------------- DMS adapter

def test_dms_rows_are_paged_scoped_and_read_once(dms):
    sets, prov = sources.load({
        "odd": {"from": "dms", "table": "big", "space_id": "sp_ops", "filter": {"kind": "odd"}, "agg": {"n": "count", "q": "sum:qty"}},
        "all": {"from": "dms", "table": "big", "space_id": "sp_ops", "agg": {"n": "count"}}})
    assert sets["odd"] == [{"n": 600, "q": sum(range(1, 1200, 2))}]
    assert sets["all"] == [{"n": 1200}]
    previews = [c for c in dms if "/preview" in c]
    assert len(previews) == 3, "1200 rows in pages of 500, read once for both datasets"
    assert all("space_id=sp_ops" in c for c in previews)
    assert prov[0]["rows_read"] == prov[0]["rows_total"] == 1200 and prov[0]["scope"] == "space:sp_ops"
    assert prov[0]["origin"] == "dms:http://dms.test:8091"


def test_dms_refusals_and_limits(dms, monkeypatch):
    with pytest.raises(sources.DataError) as e:
        sources.load({"x": {"from": "dms", "table": "big", "space_id": "sp_other"}})
    assert e.value.status == 422 and "403" in e.value.errors[0] and "warehouse_not_in_space" in e.value.errors[0]
    monkeypatch.setattr(sources, "MAX_ROWS", 1000)
    with pytest.raises(sources.DataError, match="reads at most 1,000"):
        sources.load({"x": {"from": "dms", "table": "big", "space_id": "sp_ops"}})
    with pytest.raises(sources.DataError, match="a DMS table name"):
        sources.load({"x": {"from": "dms", "table": "big; drop", "space_id": "sp_ops"}})


def test_dms_unreachable_is_a_502():
    saved = dict(sources.POLICY)

    def down(req):
        raise httpx.ConnectError("refused", request=req)
    sources.POLICY.update(dms_url="http://user:secret@dms.test:1", transport=httpx.MockTransport(down))
    try:
        with pytest.raises(sources.DataError) as e:
            sources.load({"x": {"from": "dms", "table": "locations"}})
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    assert e.value.status == 502 and "secret" not in e.value.errors[0] and "dms.test:1" in e.value.errors[0]


def test_catalog_lists_tables_and_columns_under_a_space(dms):
    cat = sources.catalog("sp_ops")
    assert cat["dms"]["reachable"] and {t["table"] for t in cat["dms"]["tables"]} == {"locations", "big"}
    assert next(t for t in cat["dms"]["tables"] if t["table"] == "locations")["columns"] == list(LOCATIONS[0])


# ---------------------------------------------------------------- HTTP API

@pytest.fixture
def client(policy, dms):
    from deck_engine.api import create_app
    return TestClient(create_app())


SPEC = deck([{"type": "chart", "chart": "hbar", "data": "util", "x": "location_id", "y": "load_pct", "decimals": 0, "unit": "%"},
             {"type": "kpis", "data": "site", "items": [{"label": "Capacity", "field": "cap_t", "unit": " t"},
                                                       {"label": "Load", "field": "load_pct", "decimals": 0, "unit": "%"}]}],
            {"util": {"from": "dms", "table": "locations", "space_id": "sp_ops",
                      "derive": {"load_pct": "pct:current_load_kg:capacity_kg"}, "sort": "-load_pct"},
             "site": {"from": "dms", "table": "locations", "space_id": "sp_ops",
                      "agg": {"cap": "sum:capacity_kg", "load": "sum:current_load_kg"},
                      "derive_after": {"load_pct": "pct:load:cap", "cap_t": "div:cap:1000"}}},
            title="{{util[0].location_id}} is {{util[0].load_pct:.0f}}% full; the network is at {{site.load_pct:.0f}}%")


def test_api_refuses_data_without_bind_data(client):
    r = client.post("/check", json={"spec": SPEC})
    assert r.status_code == 422 and "bind_data" in r.json()["errors"][0]


def test_api_binds_dms_data_and_reports_it(client):
    r = client.post("/check", json={"spec": SPEC, "bind_data": True})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["fails"] == 0, rep
    assert [d["name"] for d in rep["data"]] == ["util", "site"]
    assert rep["data"][0]["table"] == "locations" and rep["data"][0]["scope"] == "space:sp_ops"
    assert rep["slides"][0]["title"].startswith("WH-C is 97% full; the network is at 73%")


def test_api_data_errors_and_sources_route(client):
    bad = json.loads(json.dumps(SPEC))
    bad["data"]["util"]["space_id"] = "sp_other"
    r = client.post("/render", json={"spec": bad, "bind_data": True, "format": "html"})
    assert r.status_code == 422 and r.json()["error"] == "data"
    assert {t["table"] for t in client.get("/sources", params={"space_id": "sp_ops"}).json()["dms"]["tables"]} == {"locations", "big"}
    assert client.get("/sources", params={"space_id": "x y"}).status_code == 422
    assert "dms" in client.get("/catalog").json()["data"]


def test_compose_reads_sections_from_dms(client):
    ev = {"kind": "deck", "title": "Ops", "lang": "en", "source": "Fake DMS",
          "data": {"util": {"from": "dms", "table": "locations", "space_id": "sp_ops",
                            "derive": {"load_pct": "pct:current_load_kg:capacity_kg"}, "sort": "-load_pct"}},
          "sections": [{"title": "{{util[0].location_id}} is {{util[0].load_pct:.0f}}% full",
                        "charts": [{"label": "Load (%)", "type": "bar", "x": "location_id", "series": ["load_pct"], "data": "util"}]}]}
    assert client.post("/compose", json={"evidence": ev}).status_code == 422
    r = client.post("/compose", json={"evidence": ev, "bind_data": True})
    assert r.status_code == 200, r.text
    body = r.json()
    titles = [s.get("title") for s in body["spec"]["slides"]]
    assert "WH-C is 97% full" in titles
    assert body["data"][0]["rows_out"] == 3


def _paged_dms(pages):
    """A DMS whose answers come from a list: one (row_count, rows) per preview call, in order."""
    answers = iter(pages)

    def handler(req: httpx.Request) -> httpx.Response:
        count, rows = next(answers)
        return httpx.Response(200, json={"table": "t", "columns": ["n"], "rows": rows, "row_count": count, "scope": "space:sp_ops"})
    return httpx.MockTransport(handler)


@pytest.mark.parametrize("pages, says", [
    # 1200 rows when the read starts, 1201 by the third page: offset paging would skip or repeat a row
    ([(1200, [{"n": i} for i in range(500)]), (1200, [{"n": i} for i in range(500, 1000)]),
      (1201, [{"n": i} for i in range(1000, 1201)])], "changed while it was read (1,200 rows, then 1,201)"),
    # a page that hands back more rows than the table says it has
    ([(3, [{"n": 1}, {"n": 2}, {"n": 3}, {"n": 4}])], "read 4 rows of t but DMS reports 3"),
])
def test_a_table_that_is_not_one_snapshot_is_refused(pages, says):
    """Law 8: a dataset the engine cannot read in full, as one table, is refused, never bound in part."""
    saved = dict(sources.POLICY)
    sources.POLICY.update(dms_url="http://dms.test:8091", transport=_paged_dms(pages))
    try:
        with pytest.raises(sources.DataError) as e:
            sources.load({"x": {"from": "dms", "table": "t", "space_id": "sp_ops"}})
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    assert e.value.status == 502 and says in e.value.errors[0], e.value.errors


@pytest.mark.parametrize("scope", ["company-default", "space:sp_other", None])
def test_rows_answered_outside_the_requested_space_are_refused(scope):
    """Law 1: a DMS that ignores space_id (or answers for another Space) must not put its rows on the deck."""
    def handler(req: httpx.Request) -> httpx.Response:
        body = {"table": "t", "columns": ["n"], "rows": [{"n": 1}], "row_count": 1}
        if scope:
            body["scope"] = scope
        return httpx.Response(200, json=body)
    saved = dict(sources.POLICY)
    sources.POLICY.update(dms_url="http://dms.test:8091", transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(sources.DataError) as e:
            sources.load({"x": {"from": "dms", "table": "t", "space_id": "sp_ops"}})
        # no Space asked: whatever scope DMS applies is taken and reported
        sets, prov = sources.load({"x": {"from": "dms", "table": "t"}})
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    assert e.value.status == 502 and "under space:sp_ops" in e.value.errors[0], e.value.errors
    assert sets["x"] == [{"n": 1}]
