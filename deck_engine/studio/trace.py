"""Figure guard: every number a deck shows must trace to the data.

The pool holds every numeric cell of every dataset (uploaded and derived), and the figures a reader
would compute from them: column totals, means, minimums and maximums, row counts and distinct counts,
group totals by each text column, differences, ratios, percentage changes and shares within a column,
and within a row. A written number matches a pool value when it is that value at the precision shown
("12.4%" for 12.43, "1.2m" for 1,234,567, "1,200" for 1,234 is not). A column whose name states its
unit scale (burn_k_usd, revenue_m, 骑行次数_万, 收入（亿元）) holds numbers in that unit: 310 in burn_k_usd
is written "310k" or "310,000", so a figure also matches when, divided by a scale some column states,
it is a pool value. Years, small counts (up to 12) and numbers the user typed in the brief are free.

The deck is checked after binding, so a chart bound to a dataset is in the pool by construction; what
the guard catches is a figure the model typed itself.
"""
from __future__ import annotations

import bisect
import math
import re
from collections import defaultdict
from itertools import combinations

from ..util import plain

# a number, with an optional scale word straight after it
# Chinese characters count as \w in Python, so the guards name ASCII only: 负载率97.8% is a figure,
# RS622XKR, SKU-123 and #3 are not.
TOKEN = re.compile(r"(?<![A-Za-z0-9_.#])(?<![A-Za-z]-)([-+−]?\d[\d,]*(?:\.\d+)?)"
                   r"(?:\s?(k|K|m|M|mn|bn|b|B|million|billion|thousand)(?![A-Za-z])|(万|亿|千))?")
SCALE = {"k": 1e3, "K": 1e3, "thousand": 1e3, "千": 1e3, "m": 1e6, "M": 1e6, "mn": 1e6, "million": 1e6,
         "bn": 1e9, "b": 1e9, "B": 1e9, "billion": 1e9, "万": 1e4, "亿": 1e8}
DATES = re.compile(r"\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?|\d{1,2}月\d{1,2}日|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
                   r"\d{1,2}:\d{2}(?::\d{2})?|\b[QH][1-4]\b|\bFY\d{2,4}\b|\b\d{4}年|\b\d{1,2}月")
# Keys whose values are structure, not figures.
SKIP = {"cite", "layout", "seed", "style", "decimals", "x_decimals", "y_decimals", "highlight", "highlight_rows", "totals",
        "col", "col_weight", "width", "weight", "type", "chart", "diagram", "format", "key", "art", "src", "licence",
        "current", "num", "row", "align", "tone", "at", "panel", "variant", "legend", "labels", "axis", "hero",
        "cards", "image", "y_max", "higher_is_better", "good", "kind", "pack", "density", "lang"}
FREE_INT = 12
# a unit scale stated in a column name: a word between separators (orders_k, mrr_k_usd, revenue_m,
# sales (thousands)) or a Chinese scale character (骑行次数_万, 收入（亿元）, 千台)
NAME_SCALE = re.compile(r"(?:^|[_\s(（\-/])(k|thousands?|m|mn|millions?|bn|billions?)(?=$|[_\s)）\-/])|(千|万|亿)", re.I)
NAME_WORD = {"k": 1e3, "thousand": 1e3, "thousands": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "millions": 1e6,
             "bn": 1e9, "billion": 1e9, "billions": 1e9, "千": 1e3, "万": 1e4, "亿": 1e8}
MAX_PAIR = 80   # pairwise figures within a column are computed when it has at most this many values


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _add(pool: set, x):
    if x is not None and math.isfinite(x):
        pool.add(round(x, 6))


def _num_cols(rows: list[dict]) -> dict[str, list[float]]:
    cols: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        for k, v in r.items():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                cols[k].append(float(v))
    return cols


def pool_of(sets: dict[str, list[dict]]) -> set[float]:
    pool: set[float] = set()
    for rows in sets.values():
        if not rows:
            continue
        _add(pool, len(rows))
        cols = _num_cols(rows)
        text_cols = [k for k in rows[0] if k not in cols]
        for k in text_cols:
            vals = [str(r.get(k)) for r in rows if r.get(k) not in (None, "")]
            _add(pool, len(set(vals)))
        for k, vals in cols.items():
            tot = sum(vals)
            for v in vals:
                _add(pool, v)
                if tot:
                    _add(pool, v / tot * 100)
            _add(pool, tot)
            _add(pool, len(vals))
            _add(pool, tot / len(vals))
            _add(pool, max(vals))
            _add(pool, min(vals))
            _add(pool, max(vals) - min(vals))
            if len(vals) <= MAX_PAIR:
                for a, b in combinations(vals, 2):
                    _pair(pool, a, b)
        # across columns: total of one over total of another (load / capacity = utilisation)
        totals = [sum(v) for v in list(cols.values())[:30]]
        for a, b in combinations(totals, 2):
            _pair(pool, a, b)
        # within a row: a - b, a / b, a / b - 1 across numeric columns
        for r in rows[:2000]:
            nums = [float(v) for v in r.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if len(nums) <= 8:
                for a, b in combinations(nums, 2):
                    _pair(pool, a, b)
        # group totals by each text column with few values
        for g in text_cols:
            keys = {str(r.get(g)) for r in rows}
            if not 1 < len(keys) <= 40 or len(keys) == len(rows):
                continue
            by_group: dict[str, list[float]] = defaultdict(list)
            for k, vals in cols.items():
                sums: dict[str, float] = defaultdict(float)
                counts: dict[str, int] = defaultdict(int)
                for r in rows:
                    v = r.get(k)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        sums[str(r.get(g))] += v
                        counts[str(r.get(g))] += 1
                tot = sum(sums.values())
                gs = list(sums.values())
                for key, s in sums.items():
                    by_group[key].append(s)
                    _add(pool, s)
                    _add(pool, counts[key])
                    if counts[key]:
                        _add(pool, s / counts[key])
                    if tot:
                        _add(pool, s / tot * 100)
                for a, b in combinations(gs, 2):
                    _pair(pool, a, b)
            for gsums in by_group.values():   # a group's total of one column over its total of another
                for a, b in combinations(gsums[:12], 2):
                    _pair(pool, a, b)
    return pool


def _pair(pool: set, a: float, b: float):
    _add(pool, a - b)
    _add(pool, b - a)
    _add(pool, a + b)
    for x, y in ((a, b), (b, a)):
        if y:
            _add(pool, x / y)
            _add(pool, x / y * 100)
            _add(pool, (x / y - 1) * 100)


def name_scales(sets: dict[str, list[dict]]) -> set[float]:
    """The unit scales the numeric columns state in their names (see NAME_SCALE)."""
    out = set()
    for rows in sets.values():
        for k in (rows[0] if rows else {}):
            for m in NAME_SCALE.finditer(str(k)):
                out.add(NAME_WORD[(m.group(1) or m.group(2)).lower()])
    return out


def free_numbers(text: str) -> set[float]:
    """Numbers the user typed (the brief): free to repeat."""
    out = set()
    for v, _, _ in tokens(text):
        _add(out, v)
    return out


def tokens(text: str):
    """(value as scaled, decimals shown, scale) for every figure in a string, dates and codes removed."""
    t = DATES.sub(" ", plain(text).replace("−", "-"))
    for m in TOKEN.finditer(t):
        raw, word = m.group(1), m.group(2) or m.group(3)
        s = raw.replace(",", "")
        try:
            v = float(s)
        except ValueError:
            continue
        dec = len(s.split(".")[1]) if "." in s else 0
        scale = SCALE.get(word or "", 1.0)
        yield v * scale, dec, scale


def matches(value: float, dec: int, scale: float, pool: list[float]) -> bool:
    """pool: sorted absolute values (see `ordered`)."""
    ax = abs(value)
    tol = 0.5 * 10 ** -dec * scale + 1e-9
    if dec == 0 and scale == 1 and ax >= 1000:
        z = len(str(int(ax))) - len(str(int(ax)).rstrip("0"))
        if z:
            tol = max(tol, min(0.5 * 10 ** z, 0.05 * ax))
    i = bisect.bisect_left(pool, ax - tol)
    return i < len(pool) and pool[i] <= ax + tol


def ordered(pool: set[float]) -> list[float]:
    return sorted({abs(p) for p in pool})


def _strings(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SKIP:
                continue
            yield from _strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, bool) or obj is None:
        return
    elif isinstance(obj, (int, float)):
        yield path, obj, str(obj)
    elif isinstance(obj, str):
        yield path, None, obj


DATA_TYPES = frozenset({"chart", "kpis", "table"})


def missing_result_ids(spec: dict) -> list[dict]:
    """Data slides that show figures but name no SQL result id.

    DMS runs the SQL and tags the compact evidence with ``result_id``. The engine never sees
    raw rows from a warehouse; it only checks that every chart, KPI strip and table still
    carries that id after compose or a model turn. A miss is a fail (``ungrounded``).
    """
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        if not isinstance(s, dict):
            continue
        blocks = [b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") in DATA_TYPES]
        if not blocks and not s.get("result_id"):
            continue
        if not str(s.get("result_id") or "").strip():
            if blocks:
                out.append({"slide": i, "path": "result_id", "rule": "ungrounded",
                            "figure": "", "text": "data slide has no SQL result id"})
            continue
        for j, b in enumerate(blocks):
            if not str(b.get("result_id") or "").strip():
                out.append({"slide": i, "path": f"blocks[{j}].result_id", "rule": "ungrounded",
                            "figure": "", "text": f"{b.get('type')} has no SQL result id"})
    return out


def check(spec: dict, sets: dict[str, list[dict]], brief: str = "") -> list[dict]:
    """Untraced figures: [{slide, path, figure, text}]. An empty list means every figure traced."""
    pool = ordered(pool_of(sets))
    free = free_numbers(brief)
    units = sorted(name_scales(sets))
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        for path, num, text in _strings(s):
            found = [(num, _decimals(num), 1.0)] if num is not None else list(tokens(text))
            for v, dec, scale in found:
                ax = abs(v)
                if (scale == 1 and dec == 0 and (ax <= FREE_INT or 1900 <= ax <= 2100)) or round(ax, 6) in free:
                    continue
                if matches(v, dec, scale, pool):
                    continue
                # in a column's own unit: "310k" or "310,000" for 310 in burn_k_usd
                if any(ax >= u and matches(v / u, dec, scale / u, pool) for u in units):
                    continue
                out.append({"slide": i, "path": path, "figure": _show(v, dec, scale),
                            "text": text if num is None else ""})
    return out


def _decimals(x) -> int:
    if isinstance(x, int) or float(x).is_integer():
        return 0
    s = f"{x:.6f}".rstrip("0")
    return len(s.split(".")[1])


def _show(v, dec, scale) -> str:
    if scale != 1:
        return f"{v / scale:,.{dec}f}" + {1e3: "k", 1e4: "万", 1e6: "m", 1e8: "亿", 1e9: "bn"}.get(scale, "")
    return f"{v:,.{dec}f}"
