"""Every numeric figure on a slide must trace to evidence or a declared transform of cells."""
from __future__ import annotations

import math
import re
from itertools import combinations

TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.#])([-+]?\d+(?:\.\d+)?)"
    r"(?:\s?(k|K|m|M|mn|bn|b|B)\b)?"
)
# Pool walk skips prose so a plan cannot be its own evidence. Extraction still
# reads title/thesis/takeaways -- that is where invented figures show up.
SKIP_KEYS = frozenset({
    "layout", "theme", "kind", "id", "result_id", "sql", "source", "fresh_at",
    "when", "owner", "name", "label", "note", "notes", "title", "subtitle",
    "thesis", "claim", "recommended", "unit", "status", "font", "chrome",
    "left_name", "right_name", "x_label", "y_label", "brief", "audience",
    "provider", "fallback_from", "reason", "model", "slides", "plan",
})
EXTRACT_SKIP = frozenset({
    "layout", "theme", "kind", "id", "result_id", "fresh_at", "status",
    "font", "chrome", "provider", "fallback_from", "reason", "model",
    "endpoint", "at",
})
SCALE = {"k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6, "mn": 1e6, "bn": 1e9, "b": 1e9, "B": 1e9}


def to_float(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
        return x if math.isfinite(x) else None
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        try:
            x = float(s)
        except ValueError:
            return None
        return x if math.isfinite(x) else None
    return None


def is_finite(v) -> bool:
    return to_float(v) is not None or (not isinstance(v, (int, float, str)))


def nonfinite_paths(obj, path="") -> list[str]:
    out = []
    if isinstance(obj, float) and not math.isfinite(obj):
        out.append(path or "$")
    elif isinstance(obj, str) and obj.strip() in ("NaN", "nan", "Infinity", "-Infinity", "inf", "-inf"):
        out.append(path or "$")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(nonfinite_paths(v, f"{path}.{k}" if path else k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.extend(nonfinite_paths(v, f"{path}[{i}]"))
    return out


def _add(pool: set, v):
    x = to_float(v)
    if x is not None:
        pool.add(round(x, 6))


def pool_from(evidence) -> set[float]:
    """Build a numeric pool from a bundle, an evidence dict, or a raw table."""
    pool: set[float] = set()
    if evidence is None:
        return pool
    if isinstance(evidence, (list, tuple)) and evidence and isinstance(evidence[0], (int, float)):
        for v in evidence:
            _add(pool, v)
        return pool
    if isinstance(evidence, dict):
        if "values" in evidence:
            for v in evidence.get("values") or []:
                _add(pool, v)
        if "figures" in evidence:
            for fig in evidence.get("figures") or []:
                if isinstance(fig, dict):
                    _add(pool, fig.get("value"))
                else:
                    _add(pool, fig)
        for key in ("rows", "insights", "datasets", "kpis", "series"):
            if key in evidence:
                _walk_add(evidence[key], pool)
        if "data" in evidence:
            _walk_add(evidence["data"], pool)
        # raw {col: val} rows
        if "columns" in evidence and "rows" in evidence:
            _walk_add(evidence["rows"], pool)
    else:
        _walk_add(evidence, pool)
    return pool


def _walk_add(obj, pool: set, depth=0):
    if depth > 12:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in SKIP_KEYS:
                if isinstance(v, (list, dict)):
                    _walk_add(v, pool, depth + 1)
                continue
            _add(pool, v)
            _walk_add(v, pool, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _add(pool, v)
            _walk_add(v, pool, depth + 1)
    else:
        _add(pool, obj)


def expand_derived(pool: set[float]) -> set[float]:
    """Declared transforms: delta, sum, ratio, percentage change, share. Bounded."""
    out = set(pool)
    vals = [v for v in pool if math.isfinite(v)]
    if not vals:
        return out
    tot = sum(vals)
    _add(out, tot)
    _add(out, tot / len(vals))
    _add(out, max(vals))
    _add(out, min(vals))
    _add(out, max(vals) - min(vals))
    _add(out, len(vals))
    capped = vals[:40]
    for a, b in combinations(capped, 2):
        _add(out, a - b)
        _add(out, b - a)
        _add(out, a + b)
        if b:
            _add(out, a / b * 100)
            _add(out, (a - b) / b * 100)
        if a:
            _add(out, b / a * 100)
            _add(out, (b - a) / a * 100)
    for v in capped:
        if tot and len(vals) > 1:
            _add(out, v / tot * 100)
        _add(out, abs(v))
    return out


def in_pool(x: float, pool: set[float], tol: float = 1e-4) -> bool:
    if x is None or not math.isfinite(x):
        return False
    if round(x, 6) in pool:
        return True
    for p in pool:
        if abs(x - p) <= max(tol, abs(p) * 1e-6, abs(x) * 1e-6):
            return True
    return False


def _figure(path, v) -> dict:
    if isinstance(v, bool) or v is None:
        return {}
    if isinstance(v, (int, float)):
        if math.isfinite(float(v)):
            return {"path": path, "value": float(v), "text": str(v)}
        return {"path": path, "value": v, "text": str(v), "nonfinite": True}
    return {}


def extract_figures(obj, path="") -> list[dict]:
    """Walk a plan and pull numeric figures (JSON numbers, list cells, and text)."""
    out = []
    leaf = _figure(path or "$", obj)
    if leaf:
        return [leaf]
    if isinstance(obj, dict):
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in EXTRACT_SKIP or lk in {"font_display", "font_body", "font_num", "css", "html"}:
                continue
            p = f"{path}.{k}" if path else str(k)
            out.extend(extract_figures(v, p))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.extend(extract_figures(v, f"{path}[{i}]"))
    elif isinstance(obj, str):
        # Whole-cell numeric strings must match render: float()/to_float of the
        # entire cell (so 1e2, 99_9, 9.99e1 are 100, 999, 99.9), not TOKEN.
        whole = to_float(obj)
        if whole is not None and str(obj).strip():
            out.append({"path": path, "value": whole, "text": obj})
            return out
        s = re.sub(r"\d{4}-\d{2}-\d{2}", " ", obj)
        s = re.sub(r"\br_[A-Za-z0-9_]+\b", " ", s)
        for m in TOKEN.finditer(s):
            raw = m.group(1).replace(",", "")
            try:
                x = float(raw)
            except ValueError:
                continue
            if not math.isfinite(x):
                out.append({"path": path, "value": x, "text": m.group(0), "nonfinite": True})
                continue
            sc = m.group(2)
            if sc:
                x *= SCALE.get(sc, 1)
            # skip years and clock-like tokens already filtered by TOKEN lookbehind
            if 1900 <= x <= 2100 and "." not in raw and len(raw) == 4:
                continue
            out.append({"path": path, "value": x, "text": m.group(0)})
    return out


def check(plan: dict, evidence=None) -> dict:
    """Return a machine-readable provenance receipt. Fail closed: slides are never the pool."""
    ev = evidence if evidence is not None else (plan or {}).get("evidence")
    base = pool_from(ev)
    derived = expand_derived(base)
    slides = (plan or {}).get("slides") or []
    figures = []
    fails = []
    for i, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        for fig in extract_figures(slide, f"slides[{i}]"):
            fig["slide"] = i
            if fig.get("nonfinite"):
                fig["ok"] = False
                fig["rule"] = "nonfinite"
                fails.append(fig)
                figures.append(fig)
                continue
            val = fig["value"]
            ok = in_pool(val, derived)
            fig["ok"] = ok
            fig["source"] = "evidence_or_transform" if ok else None
            if not ok:
                fig["rule"] = "untraced"
                fails.append(fig)
            figures.append(fig)
    for p in nonfinite_paths(plan):
        if any(f.get("path") == p for f in fails):
            continue
        item = {"path": p, "ok": False, "rule": "nonfinite", "text": "NaN/Infinity"}
        fails.append(item)
        figures.append(item)
    return {
        "ok": not fails,
        "pool_size": len(base),
        "derived_size": len(derived),
        "figure_count": len(figures),
        "fail_count": len(fails),
        "figures": figures,
        "fails": fails,
    }
