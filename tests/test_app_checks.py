"""App Studio governance rules found by harness round 1 (docs/APP-LEARNING-LOG.md): rates and stocks, typed figures,
bridges tied to named KPI cells, unknown spec fields, month input. Each test builds a tiny app on fictional data
without the browser and asserts the rule fires on the wrong spec and stays quiet on the right one."""
from __future__ import annotations

import copy
import json

import pytest

from app_studio import pack, sqlcheck
from app_studio.__main__ import _build
from deck_engine.studio import data as D

# Fictional example data.
CSV = """month,site,orders,on_time,otif_pct,backlog
2026-01,North,100,95,0.95,40
2026-01,South,300,270,0.90,60
2026-02,North,120,108,0.90,50
2026-02,South,330,297,0.90,30
"""

BASE = {
    "version": 1,
    "app": {"title": "Test ops", "kind": "insights", "lang": "en", "purpose": "Test fixture on fictional data"},
    "tables": {"weekly": {"from": "weekly", "label": "Months", "grain": ["month", "site"], "columns": {
        "month": {"type": "month"}, "site": {"type": "text"}, "orders": {"type": "integer"},
        "on_time": {"type": "integer"}, "otif_pct": {"type": "percent"}, "backlog": {"type": "integer"}}}},
    "queries": {"totals": {"grain": [], "sql": (
        "SELECT TOTAL(orders) AS orders, 1.0 * TOTAL(on_time) / NULLIF(TOTAL(orders), 0) AS otif, "
        "TOTAL(CASE WHEN month = '2026-01' THEN orders END) AS jan, TOTAL(CASE WHEN month = '2026-02' THEN orders END) AS feb "
        "FROM weekly")}},
    "screens": [{"id": "overview", "title": "Overview", "widgets": [
        {"type": "kpis", "items": [{"label": "Orders", "query": "totals", "value": "orders", "format": "int"},
                                   {"label": "OTIF", "query": "totals", "value": "otif", "format": "percent"},
                                   {"label": "January", "query": "totals", "value": "jan", "format": "int"},
                                   {"label": "February", "query": "totals", "value": "feb", "format": "int"}]}]}],
    "checks": [{"about": "on time never above orders", "sql": "SELECT TOTAL(on_time) <= TOTAL(orders) AS ok FROM weekly"}],
}


def sets():
    return D.parse("weekly.csv", CSV.encode(), set())


def run(tmp_path, spec, brief=""):
    return _build(spec, sets(), [], tmp_path / "app", False, brief)


def hits(rep, rule, severity="fail"):
    return [x["msg"] for x in rep["issues"] if x["rule"] == rule and x["severity"] == severity]


def with_query(sql, **extra):
    s = copy.deepcopy(BASE)
    s["queries"]["probe"] = {"sql": sql, "grain": [], **extra}
    s["screens"][0]["widgets"].append({"type": "kpis", "items": [{"label": "Probe", "query": "probe", "value": "v"}]})
    return s


def test_base_spec_passes(tmp_path):
    rep = run(tmp_path, BASE)
    assert rep["fails"] == 0, json.dumps(rep["issues"], indent=1)


def test_rate_summed_fails(tmp_path):
    assert hits(run(tmp_path, with_query("SELECT TOTAL(otif_pct) AS v FROM weekly")), "rate")


def test_rate_plain_average_fails_unless_declared(tmp_path):
    sql = "SELECT AVG(otif_pct) AS v FROM weekly"
    assert hits(run(tmp_path / "a", with_query(sql)), "rate")
    assert not hits(run(tmp_path / "b", with_query(sql, unweighted=["otif_pct"])), "rate")


def test_rate_weighted_passes(tmp_path):
    rep = run(tmp_path, with_query("SELECT TOTAL(orders * otif_pct) / NULLIF(TOTAL(orders), 0) AS v FROM weekly"))
    assert not hits(rep, "rate")


def test_stock_added_across_months_fails(tmp_path):
    assert hits(run(tmp_path / "a", with_query("SELECT TOTAL(backlog) AS v FROM weekly")), "stock")
    latest = "SELECT TOTAL(backlog) AS v FROM weekly WHERE month = (SELECT MAX(month) FROM weekly)"
    assert not hits(run(tmp_path / "b", with_query(latest)), "stock")


def test_typed_figures(tmp_path):
    s = copy.deepcopy(BASE)
    s["screens"][0]["intro"] = "Orders reached 850 this year"            # 850 is no cell and not in the request
    assert hits(run(tmp_path / "a", s), "untraced")
    s["screens"][0]["intro"] = "Top 10 sites; South took 330 orders; OTIF 95% at North"   # small int, a cell, a cell x 100
    assert not hits(run(tmp_path / "b", s), "untraced")
    s["screens"][0]["intro"] = "Orders reached 850 this year"
    assert not hits(run(tmp_path / "c", s, brief="the plan was 850 orders"), "untraced")


def test_bridge_ends_must_equal_named_cells(tmp_path):
    sql = ("SELECT 'Jan' AS step, TOTAL(CASE WHEN month = '2026-01' THEN orders END) AS value, 0 AS o FROM weekly "
           "UNION ALL SELECT site, TOTAL(CASE WHEN month = '2026-02' THEN orders ELSE -orders END), 1 FROM weekly GROUP BY site "
           "UNION ALL SELECT 'Feb', TOTAL(CASE WHEN month = '2026-02' THEN orders END), 2 FROM weekly ORDER BY o")

    def spec(first, last):
        s = copy.deepcopy(BASE)
        s["queries"]["bridge"] = {"sql": sql, "reconcile": {"bridge": True, "col": "value", "first": first, "last": last}}
        s["screens"][0]["widgets"].append({"type": "chart", "chart": "waterfall", "query": "bridge", "x": "step", "y": ["value"]})
        return s
    assert not hits(run(tmp_path / "a", spec("totals.jan", "totals.feb")), "reconcile")
    wrong = hits(run(tmp_path / "b", spec("totals.feb", "totals.feb")), "reconcile")
    assert any("first" in m for m in wrong), wrong


def test_unknown_field_warns(tmp_path):
    s = copy.deepcopy(BASE)
    s["screens"][0]["widgets"][0]["colour"] = "red"
    assert any("colour" in m for m in hits(run(tmp_path, s), "spec", "warn"))


def test_month_input_is_normalised(tmp_path):
    run(tmp_path, BASE)
    from app_studio.runtime import server
    app = server.App(tmp_path / "app")
    col = {"type": "month"}
    assert app.coerce(col, "2026-3", "month") == "2026-03"
    assert app.coerce(col, "Mar 2026", "month") == "2026-03"
    with pytest.raises(server.ApiError):
        app.coerce(col, "2026-13", "month")


def test_column_notes_and_stock_names():
    notes = "\n".join(pack.column_notes(sets()))
    assert "weekly.month: months" in notes
    assert "weekly.otif_pct: a rate held as 0 to 1" in notes
    assert "weekly.backlog: a level at a point in time" in notes
    assert not sqlcheck.STOCK_COL.search("dock_to_stock_h")
    assert not sqlcheck.STOCK_COL.search("inventory_accuracy_pct")
    assert sqlcheck.STOCK_COL.search("closing_cash")


# Round 2 (docs/APP-LEARNING-LOG.md): a stock averaged across categories, unweighted names, number filter defaults,
# joins on several keys, heatmap rows, options the data does not use, currency, columns people fill in.
DEPTS = """dept,avg_headcount,leavers,avg_tenure_years
Sales,40,8,3.1
Ops,120,12,4.0
Finance,15,1,6.2
"""


def run_depts(tmp_path, sql, **extra):
    s = copy.deepcopy(BASE)
    s["tables"]["departments"] = {"from": "departments", "label": "Departments", "key": "dept", "columns": {
        "dept": {"type": "text"}, "avg_headcount": {"type": "number"}, "leavers": {"type": "integer"},
        "avg_tenure_years": {"type": "number"}}}
    s["queries"]["probe"] = {"sql": sql, "grain": [], **extra}
    s["screens"][0]["widgets"].append({"type": "kpis", "items": [{"label": "Probe", "query": "probe", "value": "v"}]})
    both = sets() + D.parse("departments.csv", DEPTS.encode(), {"weekly"})
    return _build(s, both, [], tmp_path / "app", False, "")


def test_column_kinds():
    assert sqlcheck.col_kind("avg_headcount") == "stock"
    assert sqlcheck.col_kind("pick_rate_lph") == "per"
    assert sqlcheck.col_kind("sales_per_sqm") == "per"
    assert sqlcheck.col_kind("sla_hours") == "target"
    assert sqlcheck.col_kind("resolution_hours") == "dur"
    assert sqlcheck.col_kind("staff", {"from": "员工人数"}) == "stock"
    assert sqlcheck.col_kind("orders") is None


def test_stock_averaged_across_categories_fails_even_when_unweighted(tmp_path):
    sql = "SELECT 1.0 * TOTAL(leavers) / AVG(avg_headcount) AS v FROM departments"
    assert hits(run_depts(tmp_path / "a", sql), "stock")
    assert hits(run_depts(tmp_path / "b", sql, unweighted=["avg_headcount"]), "stock")
    ok = run_depts(tmp_path / "c", "SELECT 1.0 * TOTAL(leavers) / NULLIF(TOTAL(avg_headcount), 0) AS v FROM departments")
    assert not hits(ok, "stock")


def test_average_of_averages_warns(tmp_path):
    rep = run_depts(tmp_path, "SELECT AVG(avg_tenure_years) AS v FROM departments")
    assert hits(rep, "average", "warn")


def test_unweighted_takes_output_names(tmp_path):
    assert not hits(run(tmp_path, with_query("SELECT AVG(otif_pct) AS v FROM weekly", unweighted=["v"])), "rate")


def test_number_filter_runs_with_its_default(tmp_path):
    s = with_query("SELECT :min_orders AS v, TOTAL(orders) AS n FROM weekly WHERE (:min_orders IS NULL OR orders >= :min_orders)")
    s["filters"] = [{"param": "min_orders", "label": "At least", "type": "number", "default": 100}]
    rep = run(tmp_path, s)
    assert not hits(rep, "sql-null"), json.dumps(rep["issues"], indent=1)


def test_join_on_two_keys_is_not_fanout(tmp_path):
    ok = ("SELECT TOTAL(r.orders) AS v FROM weekly r JOIN weekly p ON p.site = r.site AND p.month = '2026-01' "
          "WHERE r.month = '2026-02'")
    assert not hits(run(tmp_path / "a", with_query(ok)), "fanout")
    bad = "SELECT TOTAL(r.orders) AS v FROM weekly r JOIN weekly p ON p.site = r.site"
    assert hits(run(tmp_path / "b", with_query(bad)), "fanout")


def test_heatmap_rows_must_be_a_category(tmp_path):
    s = copy.deepcopy(BASE)
    s["queries"]["grid"] = {"sql": "SELECT month, site, otif_pct FROM weekly ORDER BY month", "grain": ["month", "site"]}
    s["screens"][0]["widgets"].append({"type": "chart", "chart": "heatmap", "query": "grid", "x": "month", "y2": "otif_pct",
                                       "y": ["otif_pct"], "labels": {"otif_pct": "OTIF"}})
    assert any("heatmap" in m for m in hits(run(tmp_path / "a", s), "bind"))
    s["screens"][0]["widgets"][-1]["y2"] = "site"
    assert not any("heatmap" in m for m in hits(run(tmp_path / "b", s), "bind"))


def test_values_outside_options_fail(tmp_path):
    s = copy.deepcopy(BASE)
    s["tables"]["weekly"]["columns"]["site"]["options"] = ["North"]
    assert hits(run(tmp_path, s), "data-options")


def test_currency_must_be_named_by_the_data_or_request(tmp_path):
    s = copy.deepcopy(BASE)
    s["app"]["currency"] = "MYR"
    assert hits(run(tmp_path / "a", s), "currency", "warn")
    assert not hits(run(tmp_path / "b", s, brief="Orders in RM"), "currency", "warn")


def test_column_people_fill_in_costs_nothing(tmp_path):
    s = copy.deepcopy(BASE)
    s["tables"]["weekly"]["columns"]["comment"] = {"type": "text"}
    rep = run(tmp_path, s)
    assert any("people fill it in" in x["msg"] and x["severity"] == "info" for x in rep["issues"])
    assert rep["score"] == run(tmp_path / "base", BASE)["score"]


def test_average_of_an_inline_ratio_fails(tmp_path):
    sql = "SELECT AVG(1.0 * on_time / orders) AS v FROM weekly"
    assert any("row by row" in m for m in hits(run(tmp_path / "a", with_query(sql)), "rate"))
    assert not any("row by row" in m for m in hits(run(tmp_path / "b", with_query(sql, unweighted=["v"])), "rate"))
    ok = "SELECT 1.0 * TOTAL(on_time) / NULLIF(TOTAL(orders), 0) AS v FROM weekly"
    assert not hits(run(tmp_path / "c", with_query(ok)), "rate")
