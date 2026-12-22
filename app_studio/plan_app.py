"""A confirmed plan (intent.apply) -> app.json for the fixed runtime, written by rules.

This is the weak-model floor for insights apps: the structure (joins, grains, reconciles, KPI deltas,
screens) is fixed and checked, so a small model only has to pick options (intent.refine) and, if it
wants, rewrite titles. The SQL follows the shape that passed every governance rule in the Opus round
(examples/apps/hc-insights-zh.json): both tables summed to the shared grain first, then joined on a key
spine, so a target is never added once per detail row.
"""
from __future__ import annotations

import re

from . import floor


def _id(name: str, taken: set[str]) -> str:
    return floor.ident(name, taken)


def tkey_of(plan: dict, key: str) -> str:
    from .exports import tkey
    return tkey(plan, key)


def build(plan: dict, sets: list[dict], title: str = "") -> dict:
    pr, tg, fc, by, tm = (plan.get(k) for k in ("primary", "target", "forecast", "by", "time"))
    if plan.get("target_grain"):     # a yearly target does not join month by month: the app shows actuals,
        tg = fc = None               # the Excel compares the year (exports.compute)
    if tg and (tkey_of(plan, by["key"]) != by["key"] or tkey_of(plan, tm["key"]) != tm["key"]):
        tg = fc = None               # differently named keys: keep the app to the main table
    if not (pr and tm):
        raise ValueError("plan_app needs a measure and a time column (use floor.spec otherwise)")
    mix_v = next((v for v in plan.get("views") or [] if v["view"] == "mix"), None)
    tabs: dict = {}
    ids: dict[tuple, str] = {}
    shared = {}
    for ds in sets:
        if ds["name"] not in {pr["table"], (tg or {}).get("table"), (fc or {}).get("table")}:
            continue
        taken: set[str] = set()
        cols = {}
        for c in ds["columns"]:
            k = c["key"]
            if tm and k == tm["key"]:
                cid = "month"
            elif by and k == by["key"]:
                cid = "cat"
            else:
                cid = _id(k, taken | {"month", "cat"})
            taken.add(cid)
            ids[(ds["name"], k)] = cid
            typ = "month" if cid == "month" else ("number" if c.get("type") == "number" else "text")
            col = {"type": typ, "from": k, "label": k.replace("_", "（", 1) + ("）" if "_" in k else "")}
            if typ == "text" and (c.get("distinct") or 99) <= 8:
                col["options"] = sorted({str(r.get(k)) for r in ds["rows"] if r.get(k) is not None})
            cols[cid] = col
        tid = _id(ds["name"], set(tabs))
        shared[ds["name"]] = tid
        grain = [x for x in ("month", "cat") if x in cols] + [ids[(ds["name"], c["key"])] for c in ds["columns"]
                                                              if c.get("type") == "text" and ids[(ds["name"], c["key"])] not in ("month", "cat")
                                                              and (c.get("distinct") or 99) <= 8]
        tabs[tid] = {"label": ds.get("label", ds["name"]).rsplit(".", 1)[0], "from": ds["name"], "grain": grain,
                     "date": "month", "columns": cols}
    A = shared[pr["table"]]
    a = ids[(pr["table"], pr["key"])]
    T = shared.get((tg or {}).get("table"))
    t = ids.get(((tg or {}).get("table"), (tg or {}).get("key")))
    F = shared.get((fc or {}).get("table"))
    f = ids.get(((fc or {}).get("table"), (fc or {}).get("key")))
    mix = ids.get((pr["table"], mix_v["by"])) if mix_v else None
    unit = pr.get("unit") or (tg or {}).get("unit") or ""
    lab_a, lab_t, lab_f, lab_c = pr["label"], (tg or {}).get("label", "目标"), (fc or {}).get("label", "预测"), (by or {}).get("label", "类别")
    filt = "(:cat IS NULL OR cat = :cat)"
    for f in plan.get("filters") or []:      # the plan's filters on the main table go into every read of it
        if f.get("table") == pr["table"] and (pr["table"], f["key"]) in ids:
            vals = ", ".join("'" + v.replace("'", "''") + "'" for v in f["values"])
            filt += f" AND {ids[(pr['table'], f['key'])]} {'IN' if f['op'] == 'in' else 'NOT IN'} ({vals})"
    # j: one row per month x cat with actual, target, forecast
    ctes = [f"p AS (SELECT COALESCE(:month, (SELECT MAX(month) FROM {A})) AS m)",
            f"s AS (SELECT month, cat, TOTAL({a}) AS actual FROM {A} WHERE {filt} GROUP BY month, cat)"]
    keys = ["SELECT month, cat FROM s"]
    cols_j = ["COALESCE(s.actual, 0) AS actual"]
    joins = ["LEFT JOIN s ON s.month = k.month AND s.cat = k.cat"]
    if T:
        ctes.append(f"q AS (SELECT month, cat, TOTAL({t}) AS target" + (f", TOTAL({f}) AS forecast" if F == T and f else "")
                    + f" FROM {T} WHERE {filt} GROUP BY month, cat)")
        keys.append("SELECT month, cat FROM q")
        cols_j.append("COALESCE(q.target, 0) AS target")
        if F == T and f:
            cols_j.append("COALESCE(q.forecast, 0) AS forecast")
        joins.append("LEFT JOIN q ON q.month = k.month AND q.cat = k.cat")
    ctes.append("k AS (" + " UNION ".join(keys) + ")")
    ctes.append("j AS (SELECT k.month, k.cat, " + ", ".join(cols_j) + " FROM k " + " ".join(joins) + ")")
    W = "WITH " + ", ".join(ctes) + " "
    has_t, has_f = bool(T), bool(F == T and f)
    kpi_cols = ["per.m AS month", "per.pm AS prev_month",
                "TOTAL(j.actual) FILTER (WHERE j.month = per.m) AS actual",
                "SUM(CASE WHEN j.month = per.pm THEN j.actual END) AS actual_prev"]
    if has_t:
        kpi_cols += ["TOTAL(j.target) FILTER (WHERE j.month = per.m) AS target",
                     "SUM(CASE WHEN j.month = per.pm THEN j.target END) AS target_prev",
                     "TOTAL(j.actual - j.target) FILTER (WHERE j.month = per.m) AS gap",
                     "SUM(CASE WHEN j.month = per.pm THEN j.actual - j.target END) AS gap_prev",
                     "1.0 * TOTAL(j.actual) FILTER (WHERE j.month = per.m) / NULLIF(TOTAL(j.target) FILTER (WHERE j.month = per.m), 0) AS usage",
                     "1.0 * SUM(CASE WHEN j.month = per.pm THEN j.actual END) / NULLIF(SUM(CASE WHEN j.month = per.pm THEN j.target END), 0) AS usage_prev",
                     "COUNT(*) FILTER (WHERE j.month = per.m AND j.actual > j.target) AS over_n",
                     "SUM(CASE WHEN j.month = per.pm THEN CASE WHEN j.actual > j.target THEN 1 ELSE 0 END END) AS over_n_prev"]
    if has_f:
        kpi_cols += ["TOTAL(j.forecast) FILTER (WHERE j.month = per.m) AS forecast",
                     "SUM(CASE WHEN j.month = per.pm THEN j.forecast END) AS forecast_prev"]
    q = {}
    q["kpi"] = {"about": f"一行: 所选月份(默认最新)与上月的{lab_a}" + (f"、{lab_t}、超出、使用率" if has_t else ""), "grain": [],
                "sql": W.replace("WITH ", "WITH ") + f", per AS (SELECT p.m AS m, (SELECT MAX(month) FROM {A} WHERE month < p.m) AS pm FROM p) "
                       f"SELECT {', '.join(kpi_cols)} FROM per LEFT JOIN j ON j.month IN (per.m, per.pm) GROUP BY per.m, per.pm"}
    tr_cols = ["j.month", "TOTAL(j.actual) AS actual"] + (["TOTAL(j.target) AS target"] if has_t else []) + (["TOTAL(j.forecast) AS forecast"] if has_f else [])
    q["trend"] = {"about": f"每月一行(截至所选月份): {lab_a}" + (f"、{lab_t}" if has_t else ""), "grain": ["month"],
                  "sql": W + f"SELECT {', '.join(tr_cols)} FROM j, p WHERE j.month <= p.m GROUP BY j.month ORDER BY j.month"}
    bc = ["j.cat", "j.actual"] + (["j.target", "j.actual - j.target AS gap", "1.0 * j.actual / NULLIF(j.target, 0) AS usage",
                                    "CASE WHEN j.actual > j.target THEN '超出' ELSE '未超' END AS status"] if has_t else [])
    rec = {"actual": "actual"}
    if has_t:
        rec.update(target="target", gap="gap")
    q["by_cat"] = {"about": f"所选月份每个{lab_c}一行", "grain": ["cat"], "reconcile": {"with": "kpi", "cols": rec},
                   "sql": W + f"SELECT {', '.join(bc)} FROM j, p WHERE j.month = p.m ORDER BY " + ("gap" if has_t else "j.actual") + " DESC, j.cat"}
    if mix:
        q["by_mix"] = {"about": f"所选月份按{mix_v['by']}的{lab_a}", "grain": ["part"], "reconcile": {"with": "kpi", "cols": {"value": "actual"}},
                       "sql": f"WITH p AS (SELECT COALESCE(:month, (SELECT MAX(month) FROM {A})) AS m) SELECT {mix} AS part, TOTAL({a}) AS value "
                              f"FROM {A}, p WHERE month = p.m AND {filt} GROUP BY {mix} ORDER BY value DESC"}
        q["mix_trend"] = {"about": f"每月按{mix_v['by']}的{lab_a}", "grain": ["month", "part"],
                          "sql": f"WITH p AS (SELECT COALESCE(:month, (SELECT MAX(month) FROM {A})) AS m) SELECT month, {mix} AS part, TOTAL({a}) AS value "
                                 f"FROM {A}, p WHERE month <= p.m AND {filt} GROUP BY month, {mix} ORDER BY month, part"}
    q["detail"] = {"about": "所选月份的明细行", "grain": [g for g in tabs[A]["grain"] if g != "month"],
                   "sql": f"WITH p AS (SELECT COALESCE(:month, (SELECT MAX(month) FROM {A})) AS m) SELECT * FROM {A}, p WHERE month = p.m AND {filt}"}
    q["detail"]["sql"] = q["detail"]["sql"].replace("SELECT *", "SELECT " + ", ".join(c for c in tabs[A]["columns"] if c != "month"))
    kpis = [{"label": f"{lab_a}, {{{{kpi.month|month}}}}", "query": "kpi", "value": "actual", "format": "number", "decimals": 1,
             "compare": "actual_prev", "compare_label": "{{kpi.prev_month|month}}", **({"target": "target", "target_label": lab_t, "good": "down"} if has_t else {})}]
    if has_t:
        kpis += [{"label": lab_t, "query": "kpi", "value": "target", "format": "number", "decimals": 1, "compare": "target_prev", "good": "none"},
                 {"label": f"超出{lab_t}({lab_a}-{lab_t})", "query": "kpi", "value": "gap", "format": "number", "decimals": 1,
                  "compare": "gap_prev", "delta": "abs", "good": "down"},
                 {"label": f"{lab_t}使用率", "query": "kpi", "value": "usage", "format": "percent", "compare": "usage_prev", "delta": "pp", "good": "down"},
                 {"label": f"超出的{lab_c}数", "query": "kpi", "value": "over_n", "format": "int", "compare": "over_n_prev", "delta": "abs", "good": "down"}]
    if has_f:
        kpis.append({"label": lab_f, "query": "kpi", "value": "forecast", "format": "number", "decimals": 1, "compare": "forecast_prev", "good": "none"})
    w_over = [{"type": "kpis", "items": kpis},
              {"type": "chart", "chart": "line", "title": f"每月{lab_a}" + (f"对照{lab_t}" if has_t else "") + (f"({unit})" if unit else ""),
               "query": "trend", "x": "month", "y": ["actual"] + (["target"] if has_t else []) + (["forecast"] if has_f else []),
               "format": "number", "decimals": 1, "labels": {"actual": lab_a, "target": lab_t, "forecast": lab_f}}]
    if has_t:
        w_over.append({"type": "chart", "chart": "bullet", "title": f"各{lab_c}{lab_a}对照{lab_t}, {{{{kpi.month|month}}}}", "query": "by_cat",
                       "x": "cat", "y": ["actual"], "target": "target", "target_label": lab_t, "format": "number", "decimals": 1, "good": "down",
                       "labels": {"actual": lab_a, "target": lab_t}})
    else:
        w_over.append({"type": "chart", "chart": "hbar", "title": f"各{lab_c}{lab_a}, {{{{kpi.month|month}}}}", "query": "by_cat", "x": "cat",
                       "y": ["actual"], "format": "number", "decimals": 1, "sort": "desc", "labels": {"actual": lab_a}})
    tl = {"cat": lab_c, "actual": lab_a, "target": lab_t, "gap": f"超出({lab_a}-{lab_t})", "usage": "使用率", "status": "状态"}
    tf = {"actual": "number", "target": "number", "gap": "number", "usage": "percent"}
    w_over.append({"type": "table", "title": f"各{lab_c}明细, {{{{kpi.month|month}}}}", "query": "by_cat",
                   "labels": {k: v for k, v in tl.items() if k == "cat" or k in [c.split(" AS ")[-1].split(".")[-1] for c in bc]},
                   "formats": {k: v for k, v in tf.items() if has_t or k == "actual"}, "decimals": {k: 1 for k in tf}})
    screens = [{"id": "overview", "title": "总览", "widgets": w_over}]
    if mix:
        screens.append({"id": "mix", "title": f"按{mix_v['by']}", "widgets": [
            {"type": "chart", "chart": "donut", "title": f"{lab_a}按{mix_v['by']}, {{{{kpi.month|month}}}}", "query": "by_mix", "x": "part",
             "y": ["value"], "format": "number", "decimals": 1, "labels": {"value": lab_a}},
            {"type": "chart", "chart": "stacked", "title": f"每月{lab_a}按{mix_v['by']}", "query": "mix_trend", "x": "month", "y": ["value"],
             "series": "part", "format": "number", "decimals": 1, "labels": {"value": lab_a}},
            {"type": "table", "title": "明细", "query": "detail"}]})
    checks = []
    if has_t:
        checks.append({"about": f"{lab_t}表每个月每个{lab_c}只有一行(重复会让{lab_t}翻倍)",
                       "sql": f"SELECT COUNT(*) = 0 AS ok FROM (SELECT month, cat FROM {T} GROUP BY month, cat HAVING COUNT(*) > 1)"})
    checks.append({"about": f"按{lab_c}拆分的{lab_a}之和等于总数",
                   "sql": f"SELECT ABS((SELECT TOTAL({a}) FROM {A}) - (SELECT TOTAL(x) FROM (SELECT cat, TOTAL({a}) AS x FROM {A} GROUP BY cat))) < 0.001 AS ok"})
    return {"version": 1,
            "app": {"title": title or (plan.get("goal") or "数据看板")[:40], "kind": "insights", "lang": "zh",
                    "purpose": f"看{lab_a}" + (f"对照{lab_t}" if has_t else "") + f", 按{lab_c}和月份。由确认过的计划按规则生成。"},
            "tables": tabs,
            "filters": [{"param": "month", "label": "月份", "type": "select", "options_sql": f"SELECT DISTINCT month FROM {A} ORDER BY 1 DESC",
                         "empty": "最新月份", "partition": False},
                        {"param": "cat", "label": lab_c, "type": "select", "options_sql": f"SELECT DISTINCT cat FROM {A} WHERE cat IS NOT NULL ORDER BY 1"}],
            "queries": q, "checks": checks, "screens": screens}
