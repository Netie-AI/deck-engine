"""examples/dms-warehouse-ops.json end to end against a fake DMS: fetch, transform, bind, render, govern.

The example was verified once by hand against a live local DMS; this keeps it verified on every PR.
The rows below are fictional (law 2) and shaped like the DMS demo warehouse tables. Every figure the
titles show is recomputed here from these rows, so a binding or transform slip fails (law 8).
"""
import io
import re

import httpx
import pytest
from pptx import Presentation

from conftest import ROOT, load
from deck_engine import engine, sources

SPACE = "sp_warehouse_ops"

# Fictional demo rows. Two sites nearly full (the cover says so), one with room.
LOCATIONS = [
    {"location_id": "WH-A", "name": "Alpha DC", "capacity_kg": 100000.0, "current_load_kg": 93000.0},
    {"location_id": "WH-B", "name": "Bravo DC", "capacity_kg": 80000.0, "current_load_kg": 71000.0},
    {"location_id": "WH-C", "name": "Charlie hub", "capacity_kg": 60000.0, "current_load_kg": 39000.0},
    {"location_id": "WH-D", "name": "Delta hub", "capacity_kg": 50000.0, "current_load_kg": 26000.0},
    {"location_id": "WH-E", "name": "Echo yard", "capacity_kg": 120000.0, "current_load_kg": 30000.0},
]
INVENTORY = [
    {"sku": f"SKU-{i:03d}", "location_id": loc, "category": cat, "quantity_kg": q, "reorder_level_kg": r, "unit_cost_myr": c}
    for i, (loc, cat, q, r, c) in enumerate([
        ("WH-A", "Grain", 1200.0, 2000.0, 3.5), ("WH-A", "Oil", 5400.0, 1500.0, 6.0),
        ("WH-B", "Sugar", 800.0, 1800.0, 2.8), ("WH-B", "Flour", 4100.0, 1200.0, 2.2),
        ("WH-C", "Rice", 300.0, 900.0, 4.1), ("WH-C", "Beans", 2600.0, 700.0, 5.3),
        ("WH-D", "Salt", 1900.0, 600.0, 1.1), ("WH-E", "Grain", 7200.0, 2500.0, 3.5),
        ("WH-E", "Oil", 950.0, 1000.0, 6.0), ("WH-D", "Tea", 400.0, 450.0, 18.0),
    ], start=1)
]
SHIPMENTS = [
    {"shipment_id": f"SH-{i:03d}", "sku": sku, "destination_location_id": dest, "quantity_kg": q, "cost_myr": c, "status": st}
    for i, (sku, dest, q, c, st) in enumerate([
        ("SKU-001", "WH-C", 500.0, 820.0, "delivered"), ("SKU-002", "WH-D", 750.0, 1100.0, "delayed"),
        ("SKU-004", "WH-E", 300.0, 460.0, "in_transit"), ("SKU-006", "WH-A", 220.0, 390.0, "delivered"),
        ("SKU-008", "WH-B", 900.0, 1450.0, "delayed"), ("SKU-003", "WH-C", 410.0, 610.0, "delivered"),
        ("SKU-007", "WH-E", 150.0, 240.0, "in_transit"), ("SKU-010", "WH-A", 80.0, 300.0, "delayed"),
    ], start=1)
]
TABLES = {"locations": LOCATIONS, "inventory": INVENTORY, "shipments": SHIPMENTS}


def fake_dms(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if req.url.params.get("space_id") != SPACE:
            return httpx.Response(403, json={"detail": {"code": "warehouse_not_in_space", "message": "not in scope"}})
        if req.url.path == "/v1/library/warehouse/tables":
            return httpx.Response(200, json=[{"table": t, "row_count": len(r)} for t, r in TABLES.items()])
        parts = req.url.path.split("/")
        if req.url.path.endswith("/preview") and len(parts) == 6 and parts[4] in TABLES:
            rows = TABLES[parts[4]]
            lim, off = int(req.url.params["limit"]), int(req.url.params["offset"])
            return httpx.Response(200, json={"table": parts[4], "columns": list(rows[0]), "rows": rows[off:off + lim],
                                             "row_count": len(rows), "scope": f"space:{SPACE}"})
        return httpx.Response(404, json={"detail": "Not Found"})
    return httpx.MockTransport(handler)


@pytest.fixture(scope="module")
def rendered():
    saved = dict(sources.POLICY)
    calls = []
    sources.POLICY.update(dms_url="http://dms.test:8091", transport=fake_dms(calls))
    try:
        res = engine.render(load("dms-warehouse-ops.json"), formats=("html", "pptx"), base_dir=str(ROOT / "examples"))
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    return res, calls


def _expected():
    util = sorted(({"id": r["location_id"], "pct": r["current_load_kg"] / r["capacity_kg"] * 100} for r in LOCATIONS),
                  key=lambda x: -x["pct"])
    value = {}
    for r in INVENTORY:
        value[r["location_id"]] = value.get(r["location_id"], 0) + r["quantity_kg"] * r["unit_cost_myr"]
    top_value = max(value.items(), key=lambda kv: kv[1])
    short = sorted(((r["sku"], r["reorder_level_kg"] - r["quantity_kg"]) for r in INVENTORY
                    if r["reorder_level_kg"] - r["quantity_kg"] > 0), key=lambda x: -x[1])
    late = [s for s in SHIPMENTS if s["status"] == "delayed"]
    return util, top_value, short, late


def test_example_renders_clean_from_dms_rows(rendered):
    res, _ = rendered
    rep = res["report"]
    assert rep["fails"] == 0, [(s["i"] + 1, x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
    assert "{{" not in res["files"]["deck.html"].decode("utf-8"), "every placeholder is bound"


def test_every_dataset_is_read_in_full_under_the_space(rendered):
    res, calls = rendered
    data = res["report"]["data"]
    assert len(data) == 8
    for d in data:
        assert d["origin"] == "dms:http://dms.test:8091" and d["scope"] == f"space:{SPACE}"
        assert d["rows_read"] == d["rows_total"] == len(TABLES[d["table"]]), d
    previews = [c for c in calls if "/preview" in c]
    assert previews and all(f"space_id={SPACE}" in c for c in previews)
    assert len(previews) == 3, "each table read once for all the datasets that use it"


def test_title_figures_are_the_rows(rendered):
    """Law 8: what the titles say is recomputed from the fake DMS rows, not trusted from the binder."""
    res, _ = rendered
    util, top_value, short, late = _expected()
    doc = re.sub(r"<[^>]+>", " ", res["files"]["deck.html"].decode("utf-8"))
    doc = re.sub(r"\s+", " ", doc)
    assert f"{util[0]['id']} is {util[0]['pct']:.0f}% full and {util[1]['id']} {util[1]['pct']:.0f}%" in doc
    assert f"{util[4]['id']} has the room" in doc
    assert f"{top_value[0]} holds {top_value[1]:,.0f} MYR of stock" in doc
    assert f"{len(short)} SKUs sit below reorder level; {short[0][0]} is {short[0][1]:,.0f} kg short" in doc
    cost = sum(s["cost_myr"] for s in late)
    assert f"{len(late)} of {len(SHIPMENTS)} shipments are delayed, carrying {cost:,.0f} MYR of freight" in doc


def test_pptx_keeps_bound_tables_and_charts_native(rendered):
    res, _ = rendered
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    shapes = [sh for s in prs.slides for sh in s.shapes]
    assert sum(sh.has_table for sh in shapes) >= 3 and sum(sh.has_chart for sh in shapes) >= 4
    _, _, short, late = _expected()
    cells = {c.text for sh in shapes if sh.has_table for r in sh.table.rows for c in r.cells}
    assert {late[0]["shipment_id"], short[0][0]} <= cells
