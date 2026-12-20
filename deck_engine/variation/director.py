"""Pure-AI layout director plus a deterministic offline planner.

Primary: NAS Claude Code Sonnet shim (DMS_LLM_DIRECT=1 / CLAUDE_SHIM_URL / CLI).
Fallback: Anthropic API, then Cursor shim. Never silent: every response carries
provider provenance. OPENVAULT_URL is never required when direct/shim mode is on.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .catalogue import LAYOUT_IDS, LAYOUTS, TEMPORAL_HINTS, PERCENTILE_MAP, showcase_plan
from .diversity_critic import diversify, review as critic_review
from .provenance import pool_from, to_float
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


def _truthy(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _timeout() -> float:
    try:
        return float(os.environ.get("DECK_VARIATION_LLM_TIMEOUT") or "20")
    except ValueError:
        return 20.0


def _direct_mode() -> bool:
    return _truthy("DMS_LLM_DIRECT") or bool((os.environ.get("CLAUDE_SHIM_URL") or "").strip())


def _shim_url() -> str:
    return (os.environ.get("CLAUDE_SHIM_URL") or "").strip().rstrip("/")


def _cursor_url() -> str:
    return (os.environ.get("CURSOR_SHIM_URL") or os.environ.get("CURSOR_API_BASE") or "").strip().rstrip("/")


def _post_json(url: str, body: dict, headers: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    return raw


def _content_from_anthropic(raw: dict) -> str:
    blocks = raw.get("content") or []
    if isinstance(blocks, list):
        return "".join(b.get("text") or "" for b in blocks if isinstance(b, dict))
    return str(raw.get("content") or "")


def _content_from_openai(raw: dict) -> str:
    try:
        return raw["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        return ""


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise ValueError("empty model response")
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        obj = json.loads(text[start:end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("model response was not JSON")


def _claude_shim_ask(system: str, user: str) -> tuple[str, dict]:
    url = _shim_url()
    timeout = min(_timeout(), 8.0)
    model = os.environ.get("CLAUDE_SHIM_MODEL") or "claude-sonnet-4-5"
    attempts = []
    if url:
        endpoints = [url if url.endswith(("/v1/messages", "/messages", "/v1/chat/completions"))
                     else url + "/v1/messages"]
        for ep in endpoints:
            body = {"model": model, "max_tokens": 4096,
                    "system": system, "messages": [{"role": "user", "content": user}]}
            try:
                raw = _post_json(ep, body, {}, timeout)
                return _content_from_anthropic(raw) or _content_from_openai(raw), {
                    "name": "claude_shim", "model": model, "endpoint": ep,
                }
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as e:
                attempts.append(f"claude_shim:{type(e).__name__}")
    if _truthy("DMS_LLM_DIRECT") and shutil.which("claude"):
        try:
            proc = subprocess.run(
                ["claude", "-p", user, "--system-prompt", system],
                capture_output=True, text=True, timeout=timeout,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout, {"name": "claude_shim_cli", "model": model, "endpoint": "claude-cli"}
            attempts.append(f"claude_cli:{proc.returncode}")
        except (OSError, subprocess.TimeoutExpired) as e:
            attempts.append(f"claude_cli:{type(e).__name__}")
    raise RuntimeError("claude_shim_unavailable:" + ",".join(attempts) if attempts else "claude_shim_unavailable")


def _anthropic_ask(system: str, user: str) -> tuple[str, dict]:
    key = os.environ.get("ANTHROPIC_API_KEY") or ""
    if not key:
        raise RuntimeError("anthropic_api_unavailable")
    model = os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-4-5"
    url = (os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
    body = {"model": model, "max_tokens": 4096, "system": system,
            "messages": [{"role": "user", "content": user}]}
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    raw = _post_json(url, body, headers, _timeout())
    return _content_from_anthropic(raw), {"name": "anthropic_api", "model": model, "endpoint": url}


def _cursor_ask(system: str, user: str) -> tuple[str, dict]:
    key = os.environ.get("CURSOR_API_KEY") or ""
    url = _cursor_url()
    if not url and not key:
        raise RuntimeError("cursor_shim_unavailable")
    base = url or "https://api.cursor.com/v1"
    if not base.endswith("/chat/completions"):
        base = base.rstrip("/") + "/chat/completions"
    model = os.environ.get("CURSOR_MODEL") or "composer-2"
    body = {"model": model, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    raw = _post_json(base, body, headers, _timeout())
    return _content_from_openai(raw), {"name": "cursor_shim", "model": model, "endpoint": base}


def ask_model(system: str, user: str) -> tuple[dict, dict]:
    """Try primary then fallbacks. Receipt always names the provider and any fallback_from."""
    fallback_from = []
    chain = []
    if _direct_mode() or _shim_url():
        chain.append(("claude_shim", _claude_shim_ask))
    if os.environ.get("ANTHROPIC_API_KEY"):
        chain.append(("anthropic_api", _anthropic_ask))
    if os.environ.get("CURSOR_API_KEY") or _cursor_url():
        chain.append(("cursor_shim", _cursor_ask))
    last_err = None
    for name, fn in chain:
        try:
            text, meta = fn(system, user)
            plan = _extract_json(text)
            meta = dict(meta)
            meta["fallback_from"] = list(fallback_from)
            meta["reason"] = "primary" if not fallback_from else f"fallback after {fallback_from[-1]}"
            return plan, meta
        except Exception as e:
            last_err = e
            fallback_from.append(f"{name}:{type(e).__name__}")
            continue
    receipt = {
        "name": "offline",
        "model": None,
        "endpoint": None,
        "fallback_from": fallback_from,
        "reason": "no_key" if not chain else f"all_failed:{last_err}",
    }
    return {}, receipt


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
        kpis.append({"label": str(col), "value": vals[-1], "delta": delta, "unit": ""})
    if kpis:
        insights.append({"title": "Bound measures", "kpis": kpis, "thesis": meta.get("brief") or "Measures taken from the supplied columns."})
    temporal = kinds["temporal"]
    if temporal and nums:
        tcol, ncol = temporal[0], nums[0]
        cats = [str(r.get(tcol)) for r in rows]
        series = [{"name": str(ncol), "values": [to_float(r.get(ncol)) or 0.0 for r in rows]}]
        insights.append({"title": "Series over the time column", "categories": cats, "series": series,
                         "takeaways": [f"Last print is {series[0]['values'][-1]}." ]})
        mapped = {}
        for k in nums:
            lk = str(k).lower().replace(" ", "")
            if lk in PERCENTILE_MAP:
                mapped[PERCENTILE_MAP[lk]] = [to_float(r.get(k)) or 0.0 for r in rows]
        if {"p10", "p50", "p90"} <= set(mapped):
            insights.append({"title": "Fan of the percentile columns", "categories": cats, **mapped,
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
        if len(rows) >= 2:
            insights.append({
                "title": "Pair comparison",
                "left_name": "first", "right_name": "last",
                "dumbbell": [{"label": str(c),
                              "left": to_float(rows[0].get(c)) or 0.0,
                              "right": to_float(rows[-1].get(c)) or 0.0} for c in nums[:6]],
            })
    if kinds["text"] and nums:
        tcol, ncol = kinds["text"][0], nums[0]
        insights.append({
            "title": "Ranked entities",
            "table": {
                "columns": [tcol, ncol, "status"],
                "rows": [
                    [str(r.get(tcol)), to_float(r.get(ncol)),
                     "up" if (to_float(r.get(ncol)) or 0) >= 0 else "down"]
                    for r in rows[:8]
                ],
            },
        })
        if len(kinds["text"]) >= 2:
            rlab, clab = kinds["text"][0], kinds["text"][1]
            row_keys, col_keys = [], []
            grid = {}
            for r in rows:
                a, b, v = str(r.get(rlab)), str(r.get(clab)), to_float(r.get(ncol))
                if v is None:
                    continue
                if a not in row_keys:
                    row_keys.append(a)
                if b not in col_keys:
                    col_keys.append(b)
                grid[(a, b)] = v
            if row_keys and col_keys:
                values = [[grid.get((a, b), 0.0) for b in col_keys] for a in row_keys]
                insights.append({"title": "Grid of two categories",
                                 "heatmap": {"row_labels": row_keys[:8], "col_labels": col_keys[:8],
                                             "values": [row[:8] for row in values[:8]]}})
    if nums and rows:
        col = nums[0]
        vals = [to_float(r.get(col)) or 0.0 for r in rows]
        if all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1)) and len(vals) >= 3:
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
            "evidence": raw.get("evidence") or {"values": [v for r in rows for v in r.values() if to_float(v) is not None]},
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
            theme: str | None = None, seed: int = 0, use_model: bool = True) -> dict:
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
    provider = {"name": "offline", "fallback_from": [], "reason": "forced_offline", "model": None, "endpoint": None}
    draft = None
    if use_model:
        sys = SYSTEM.format(layouts=", ".join(LAYOUT_IDS), themes=", ".join(THEME_IDS))
        user = json.dumps({
            "brief": brief or (bundle_n.get("meta") or {}).get("brief"),
            "audience": audience or (bundle_n.get("meta") or {}).get("audience"),
            "theme_hint": theme,
            "bundle": bundle_n,
        }, ensure_ascii=False, default=str)[:20000]
        draft, provider = ask_model(sys, user)
    if draft and draft.get("slides"):
        plan = {
            "kind": "variation_plan",
            "theme": draft.get("theme") or bundle_n.get("theme_hint") or "editorial_light",
            "meta": bundle_n.get("meta") or {},
            "slides": draft["slides"],
            "evidence": bundle_n.get("evidence") or {},
        }
        # copy missing payloads from insights by index
        insights = bundle_n.get("insights") or []
        for i, s in enumerate(plan["slides"]):
            if not isinstance(s, dict):
                continue
            idx = s.get("insight_index", i)
            if isinstance(idx, int) and 0 <= idx < len(insights):
                merged = dict(insights[idx])
                merged.update({k: v for k, v in s.items() if v not in (None, "", [], {})})
                plan["slides"][i] = merged
    else:
        plan = offline_plan(bundle_n, seed=seed)
        if provider.get("name") != "offline":
            provider = {**provider, "reason": provider.get("reason") or "model_plan_empty_used_offline"}
            provider.setdefault("fallback_from", []).append(provider.get("name"))
            provider["name"] = "offline"

    get_theme(plan.get("theme"))  # validate
    checked = critic_review(plan, repair=True)
    plan = checked.get("plan") or plan
    plan["provider"] = {
        "name": provider.get("name") or "offline",
        "model": provider.get("model"),
        "endpoint": provider.get("endpoint"),
        "fallback_from": provider.get("fallback_from") or [],
        "reason": provider.get("reason"),
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    plan["critic"] = {k: checked[k] for k in ("ok", "fails", "warns", "unique_ratio", "repaired") if k in checked}
    return plan


def compose_showcase() -> dict:
    return showcase_plan()
