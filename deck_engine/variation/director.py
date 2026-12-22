"""Layout director: deterministic, dataset-agnostic, no LLM (law 3).

The engine holds no keys and calls no model. GET /variation/skill is the prompt
pack a *caller* feeds to its own model. POST /variation/compose is the no-model
floor, matching engine /compose.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .catalogue import LAYOUT_IDS, LAYOUTS, TEMPORAL_HINTS, PERCENTILE_MAP, showcase_plan
from .diversity_critic import diversify, review as critic_review
from .provenance import check as provenance_check, to_float
from .themes import THEME_IDS, get_theme

SYSTEM = """You are a layout director for governed executive decks.
Pick a theme and a sequence of layouts from the catalogue. Rules:
- Use only these layout ids: {layouts}
- Use only these theme ids: {themes}
- Choose layouts from the SHAPE of the evidence (kpis, timeseries, bands, xy, table,
  heatmap, stages, milestones, multiples, pair, risks, options, lineage, thesis).
  Never use a warehouse, industry, company, or domain name as a rule.
- One claim per slide. Do not invent numbers. Copy figures only from evidence.
- No consecutive identical layouts. For 5+ slides, unique-layout ratio >= 0.70.
- Break text-heavy streaks (hero_thesis, decision_brief, evidence_appendix) after 2.
- Return JSON only: {{"theme": "...", "slides": [{{"layout": "...", "title": "...",
  "insight_index": 0, ...fields copied from the insight}}]}}
"""


def director_prompt() -> str:
    return SYSTEM.format(layouts=", ".join(LAYOUT_IDS), themes=", ".join(THEME_IDS))


def fit_fails(plan: dict) -> list[dict]:
    """A layout without the evidence it draws is an empty chart: diversity never excuses one."""
    out = []
    for i, s in enumerate((plan or {}).get("slides") or []):
        if isinstance(s, dict) and s.get("layout") in LAYOUTS:
            miss = [n for n in LAYOUTS[s["layout"]].needs if n not in features_of_insight(s)]
            if miss:
                out.append({"rule": "unfit_layout", "slide": i, "layout": s["layout"],
                            "msg": f"slide {i + 1}: {s['layout']} needs {', '.join(miss)}, the slide has none"})
    return out


def govern(plan: dict, evidence=None, repair: bool = False) -> dict:
    """Diversity critic + provenance + fit. Render and CLI refuse when ok is false."""
    critic = critic_review(plan, repair=repair)
    working = critic.get("plan") or plan
    ev = evidence if evidence is not None else (working or {}).get("evidence")
    prov = provenance_check(working, ev)
    fit = fit_fails(working)
    return {
        "ok": bool(critic.get("ok") and prov.get("ok") and not fit),
        "critic": critic,
        "fit": {"ok": not fit, "fails": fit},
        "provenance": prov,
        "plan": working,
    }


# ---------------------------------------------------------------- inspect (generic)

def _is_temporal(name: str, values) -> bool:
    n = str(name or "").lower()
    if any(h in n for h in TEMPORAL_HINTS):
        return True
    hits = 0
    for v in list(values)[:12]:
        s = str(v)
        if re.match(r"^\d{4}([-/.]Q?\d{1,2})?", s) or re.match(r"^P\d+$", s):
            hits += 1
    return hits >= 3


def _col_kinds(rows: list[dict]) -> dict:
    if not rows:
        return {"numeric": [], "text": [], "temporal": []}
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    numeric, text, temporal = [], [], []
    for k in keys:
        vals = [r.get(k) for r in rows]
        nums = [to_float(v) for v in vals]
        if sum(v is not None for v in nums) >= max(1, int(0.6 * len(vals))):
            numeric.append(k)
        elif _is_temporal(k, vals):
            temporal.append(k)
        else:
            text.append(k)
    return {"numeric": numeric, "text": text, "temporal": temporal}


def features_of_insight(ins: dict) -> set[str]:
    feats = set()
    if not isinstance(ins, dict):
        return feats
    if ins.get("kpis"):
        feats.add("kpis")
    if ins.get("thesis") or ins.get("claim"):
        feats.add("thesis")
    if ins.get("drivers"):
        feats.add("drivers")
    if ins.get("p10") and ins.get("p50") and ins.get("p90"):
        feats.add("bands")
    if ins.get("series") or (ins.get("categories") and ins.get("values")):
        feats.add("series")
    if ins.get("takeaways"):
        feats.add("takeaways")
    if ins.get("points"):
        feats.add("xy")
    if ins.get("table"):
        feats.add("table")
    if ins.get("heatmap"):
        feats.add("heatmap")
    if ins.get("funnel"):
        feats.add("stages")
    if ins.get("milestones"):
        feats.add("milestones")
    if ins.get("sparklines"):
        feats.add("multiples")
    if ins.get("dumbbell"):
        feats.add("pair")
    if ins.get("risks"):
        feats.add("risks")
    if ins.get("options"):
        feats.add("options")
    if ins.get("lineage") or ins.get("sql"):
        feats.add("lineage")
    return feats


def insights_from_rows(rows: list[dict], meta: dict | None = None) -> list[dict]:
    """Shape-driven insights from an arbitrary table. No domain names."""
    meta = meta or {}
    kinds = _col_kinds(rows)
    insights = []
    nums = kinds["numeric"]
    kpis = []
    for col in nums[:5]:
        vals = [to_float(r.get(col)) for r in rows]
        vals = [v for v in vals if v is not None]
        if not vals:
            continue
        delta = (vals[-1] - vals[0]) if len(vals) > 1 else None
        kpis.append({"label": str(col), "value": vals[-1], "unit": "", **({"delta": delta} if delta is not None else {})})
    if kpis:
        insights.append({"title": "Bound measures", "kpis": kpis, "thesis": meta.get("brief") or "Measures taken from the supplied columns."})
    temporal = kinds["temporal"]
    if temporal and nums:
        tcol, ncol = temporal[0], nums[0]
        full = [r for r in rows if to_float(r.get(ncol)) is not None]     # a missing cell is left out, never drawn as 0
        cats = [str(r.get(tcol)) for r in full]
        series = [{"name": str(ncol), "values": [to_float(r.get(ncol)) for r in full]}]
        insights.append({"title": "Series over the time column", "categories": cats, "series": series,
                         "takeaways": [f"Last print is {series[0]['values'][-1]}." ]})
        mapped = {}
        for k in nums:
            lk = str(k).lower().replace(" ", "")
            if lk in PERCENTILE_MAP:
                mapped[PERCENTILE_MAP[lk]] = [to_float(r.get(k)) for r in rows]
        if {"p10", "p50", "p90"} <= set(mapped) and not any(v is None for vs in mapped.values() for v in vs):
            insights.append({"title": "Fan of the percentile columns", "categories": [str(r.get(tcol)) for r in rows], **mapped,
                             "assumptions": ["Percentile columns were named p10/p50/p90."]})
    if len(nums) >= 2:
        xs, ys = nums[0], nums[1]
        lab = kinds["text"][0] if kinds["text"] else None
        points = []
        for r in rows[:12]:
            x, y = to_float(r.get(xs)), to_float(r.get(ys))
            if x is None or y is None:
                continue
            points.append({"label": str(r.get(lab)) if lab else f"{x},{y}", "x": x, "y": y})
        if points:
            insights.append({"title": "Two numeric columns", "x_label": xs, "y_label": ys, "points": points})
        both = [c for c in nums[:6] if len(rows) >= 2 and None not in (to_float(rows[0].get(c)), to_float(rows[-1].get(c)))]
        if both:
            insights.append({
                "title": "Pair comparison",
                "left_name": "first", "right_name": "last",
                "dumbbell": [{"label": str(c), "left": to_float(rows[0].get(c)), "right": to_float(rows[-1].get(c))} for c in both],
            })
    if kinds["text"] and nums:
        tcol, ncol = kinds["text"][0], nums[0]
        ranked = sorted((r for r in rows if to_float(r.get(ncol)) is not None), key=lambda r: -to_float(r.get(ncol)))
        insights.append({
            "title": "Ranked entities",
            "table": {
                "columns": [tcol, ncol, "status"],
                "rows": [
                    [str(r.get(tcol)), to_float(r.get(ncol)),
                     "up" if to_float(r.get(ncol)) >= 0 else "down"]
                    for r in ranked[:8]
                ],
            },
        })
        if len(kinds["text"]) >= 2:
            rlab, clab = kinds["text"][0], kinds["text"][1]
            row_keys, col_keys = [], []
            grid, gap = {}, False
            for r in rows:
                a, b, v = str(r.get(rlab)), str(r.get(clab)), to_float(r.get(ncol))
                if v is None:
                    gap = True
                    break
                if a not in row_keys:
                    row_keys.append(a)
                if b not in col_keys:
                    col_keys.append(b)
                gap = gap or (a, b) in grid
                grid[(a, b)] = v
            # a grid is drawn only when every cell is one row of the data: no invented 0, no row dropped
            if row_keys and col_keys and not gap and len(grid) == len(row_keys) * len(col_keys):
                values = [[grid[(a, b)] for b in col_keys] for a in row_keys]
                insights.append({"title": "Grid of two categories",
                                 "heatmap": {"row_labels": row_keys[:8], "col_labels": col_keys[:8],
                                             "values": [row[:8] for row in values[:8]]}})
    if nums and rows:
        col = nums[0]
        vals = [to_float(r.get(col)) for r in rows]
        if None not in vals and all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1)) and len(vals) >= 3:
            lab = kinds["text"][0] if kinds["text"] else "stage"
            insights.append({"title": "Ordered cascade",
                             "funnel": [{"label": str(r.get(lab) if kinds["text"] else f"S{i+1}"),
                                         "value": vals[i]} for i, r in enumerate(rows)]})
    insights.append({
        "title": "Source ledger",
        "lineage": [{
            "source": meta.get("source") or "supplied rows",
            "sql": meta.get("sql") or "",
            "fresh_at": meta.get("as_of") or meta.get("fresh_at") or "",
            "rows": float(len(rows)),
            "result_id": meta.get("result_id") or "r_rows",
        }],
        "table": {"columns": ["rows"], "rows": [[float(len(rows))]]},
    })
    return insights


def normalize_bundle(raw) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("bundle must be an object")
    if raw.get("kind") == "variation_plan" and raw.get("slides"):
        return {
            "kind": "VerifiedInsightBundle",
            "meta": raw.get("meta") or {},
            "insights": raw["slides"],
            "evidence": raw.get("evidence") or {},
            "theme_hint": raw.get("theme"),
        }
    if raw.get("insights") or raw.get("kind") == "VerifiedInsightBundle":
        return raw
    rows = raw.get("rows")
    if rows is None and isinstance(raw.get("data"), list):
        rows = raw["data"]
    if rows is None and isinstance(raw.get("datasets"), dict):
        first = next(iter(raw["datasets"].values()), {})
        rows = first.get("rows") if isinstance(first, dict) else first
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        meta = raw.get("meta") or {k: raw.get(k) for k in ("brief", "audience", "as_of", "source", "sql", "result_id") if raw.get(k)}
        return {
            "kind": "VerifiedInsightBundle",
            "meta": meta,
            "insights": insights_from_rows(rows, meta),
            # the rows are the evidence, whatever else the request claims; text cells and column names are its words
            "evidence": {"rows": rows, "values": [len(rows)], "words": [str(k) for k in rows[0]],
                         "source": {k: meta[k] for k in ("source", "sql", "as_of", "fresh_at", "result_id") if meta.get(k)}},
            "theme_hint": raw.get("theme"),
        }
    if raw.get("slides"):
        return {"kind": "VerifiedInsightBundle", "meta": raw.get("meta") or {},
                "insights": raw["slides"], "evidence": raw.get("evidence") or {},
                "theme_hint": raw.get("theme")}
    raise ValueError("bundle has no insights, rows, datasets, or slides")


def _best_layout(feats: set[str], used: list[str]) -> str:
    ranked = []
    last = used[-1] if used else None
    taken = set(used)
    for lid in LAYOUT_IDS:
        if lid == last:
            continue
        needs = set(LAYOUTS[lid].needs)
        score = (len(needs & feats) / len(needs)) if needs else 0
        unused = 1.2 if lid not in taken else 0.0
        ranked.append((unused + score, -LAYOUT_IDS.index(lid), lid))
    ranked.sort(reverse=True)
    return ranked[0][2] if ranked else LAYOUT_IDS[0]


def _theme_from_brief(brief: str | None, hint: str | None, seed: int) -> str:
    if hint and hint in THEME_IDS:
        return hint
    text = (brief or "").lower()
    # Generic visual keywords only -- not domain names.
    mapping = [
        ("dark", "boardroom_dark"),
        ("print", "financial_print"),
        ("minimal", "nordic_minimal"),
        ("blueprint", "industrial_blueprint"),
        ("warm", "warm_consulting"),
        ("slate", "executive_slate"),
        ("emerald", "emerald_fintech"),
        ("editorial", "editorial_light"),
    ]
    for word, tid in mapping:
        if word in text:
            return tid
    return THEME_IDS[seed % len(THEME_IDS)]


def offline_plan(bundle: dict, seed: int = 0) -> dict:
    insights = [i for i in (bundle.get("insights") or []) if isinstance(i, dict)]
    if not insights:
        insights = [{"title": "Empty evidence", "thesis": "No rows were supplied.", "kpis": []}]
    meta = bundle.get("meta") or {}
    theme = _theme_from_brief(meta.get("brief") or bundle.get("brief"),
                              bundle.get("theme_hint") or bundle.get("theme") or meta.get("theme"),
                              seed)
    used = []
    slides = []
    for i, ins in enumerate(insights):
        feats = features_of_insight(ins)
        hinted = ins.get("layout")
        if hinted in LAYOUTS and hinted != (used[-1] if used else None):
            lid = hinted
        else:
            lid = _best_layout(feats, used)
        slide = dict(ins)
        slide["layout"] = lid
        slide.setdefault("title", ins.get("claim") or ins.get("thesis") or f"Slide {i+1}")
        slides.append(slide)
        used.append(lid)
    plan = {
        "kind": "variation_plan",
        "theme": theme,
        "meta": meta,
        "slides": slides,
        "evidence": bundle.get("evidence") or {},
    }
    return diversify(plan)


def compose(bundle, brief: str | None = None, audience: str | None = None,
            theme: str | None = None, seed: int = 0, use_model: bool = False) -> dict:
    """Always the offline planner. `use_model` is accepted and ignored (law 3)."""
    raw = dict(bundle or {})
    if brief:
        raw.setdefault("meta", {})
        if isinstance(raw["meta"], dict):
            raw["meta"]["brief"] = brief
        raw["brief"] = brief
    if audience:
        raw.setdefault("meta", {})
        if isinstance(raw["meta"], dict):
            raw["meta"]["audience"] = audience
    if theme:
        raw["theme_hint"] = theme
        raw["theme"] = theme
    bundle_n = normalize_bundle(raw)
    plan = offline_plan(bundle_n, seed=seed)
    get_theme(plan.get("theme"))
    checked = critic_review(plan, repair=True)
    plan = checked.get("plan") or plan
    plan["provider"] = {
        "name": "offline",
        "model": None,
        "endpoint": None,
        "fallback_from": [],
        "reason": "engine_no_llm" if use_model else "offline",
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    plan["critic"] = {k: checked[k] for k in ("ok", "fails", "warns", "unique_ratio", "repaired") if k in checked}
    return plan


def compose_showcase() -> dict:
    return showcase_plan()
