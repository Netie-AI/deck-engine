"""Figure guard: every number a deck shows must trace to the data.

The pool holds every numeric cell of every dataset (uploaded and derived), and the figures a reader
would compute from them: column totals, means, minimums and maximums, row counts and distinct counts,
group totals by each text column, differences, ratios, percentage changes and shares within a column,
and within a row. A written number matches a pool value when it is that value at the precision shown
("12.4%" for 12.43, "1.2m" for 1,234,567, "1,200" for 1,234 is not). A column whose name states its
unit scale (burn_k_usd, revenue_m, 骑行次数_万, 收入（亿元）) holds numbers in that unit: 310 in burn_k_usd
is written "310k" or "310,000", so a figure also matches when, divided by a scale some column states,
it is a pool value. Years, small counts (up to 12) and numbers the user typed in the brief are free.
Written bare in prose ("骑行量回升到371" for 371 in 骑行次数_万), such a figure reads as a
different number, so it is a `unit` fail: it must carry the scale ("371万", "310k") unless the same
sentence names the unit.

The deck is checked after binding, so a chart bound to a dataset is in the pool by construction; what
the guard catches is a figure the model typed itself. A KPI value, a chart series and a text block
that carry a scaled amount must also name that scale in their unit (or in the value itself).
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


def _scale_word(col: str) -> str | None:
    m = NAME_SCALE.search(str(col))
    return (m.group(1) or m.group(2)) if m else None


def scaled_amounts(sets: dict[str, list[dict]]) -> dict[float, str]:
    """Amounts read in a column's stated unit (cells, totals, means, extremes, differences, group
    sums), each with the column it came from. Shares and ratios are left out: they carry no unit."""
    out: dict[float, str] = {}

    def put(x, col):
        if x is not None and math.isfinite(x):
            out.setdefault(round(abs(x), 6), col)
    for rows in sets.values():
        if not rows:
            continue
        cols = {k: v for k, v in _num_cols(rows).items() if _scale_word(k)}
        text_cols = [k for k in rows[0] if k not in _num_cols(rows)]
        for k, vals in cols.items():
            for v in vals:
                put(v, k)
            put(sum(vals), k)
            put(sum(vals) / len(vals), k)
            if len(vals) <= MAX_PAIR:
                for a, b in combinations(vals, 2):
                    put(a - b, k)
            for g in text_cols:
                sums: dict[str, float] = defaultdict(float)
                for r in rows:
                    if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool):
                        sums[str(r.get(g))] += r[k]
                if 1 < len(sums) < len(rows):
                    for x in sums.values():
                        put(x, k)
    return out


def unscaled(sets: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """The datasets without the columns that state a unit scale."""
    return {n: [{k: v for k, v in r.items() if not _scale_word(k)} for r in rows] for n, rows in sets.items()}


# prose fields: a bare figure here is read as written. Chart values, table cells and KPI values carry
# their unit in their own fields.
PROSE = {"title", "subtitle", "message", "text", "takeaway", "note", "kicker", "caption", "body", "items",
         "points", "desc", "detail", "label_note", "notes", "ask", "summary", "lead", "answer"}
UNIT_AFTER = re.compile(r"\s?(%|％|倍|x\b|×|pp\b|pt\b|bp\b|percent)", re.I)
UNIT_NAMED = re.compile(r"万|亿|千|\b(k|thousands?|m|mn|millions?|bn|billions?)\b|'000", re.I)


def _bare(text: str):
    """(value, decimals, end) of figures written with no scale word, dates and codes removed."""
    t = DATES.sub(lambda m: " " * len(m.group(0)), plain(text).replace("−", "-"))
    for m in TOKEN.finditer(t):
        if m.group(2) or m.group(3):
            continue
        s = m.group(1).replace(",", "")
        try:
            v = float(s)
        except ValueError:
            continue
        yield v, (len(s.split(".")[1]) if "." in s else 0), t[m.end():]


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


# A free-layout (canvas) box's place, size and face are layout, not figures; so is motion timing.
BOX_KEYS = {"x", "y", "w", "h", "size", "line_w", "radius", "opacity", "line", "id", "group", "slot", "role", "wrap", "bold",
            "italic", "underline", "bullets", "shadow", "dash", "valign", "font", "fill", "line_color", "color", "backing", "shape"}
MOTION_KEYS = {"animations", "transition", "template", "morph"}
CANVAS_BOX = re.compile(r"(^|\.)boxes\[\d+\]$")


def _strings(obj, path=""):
    if isinstance(obj, dict):
        box = bool(CANVAS_BOX.search(path))
        for k, v in obj.items():
            if k in SKIP or k in MOTION_KEYS or (box and k in BOX_KEYS):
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


from ..grounding import DATA_TYPES, missing_result_ids  # noqa: F401  (the engine owns it, law 3)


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


SUFFIX = {"k": "k", "thousand": "k", "thousands": "k", "m": "m", "mn": "m", "million": "m", "millions": "m",
          "bn": "bn", "billion": "bn", "billions": "bn", "千": "千", "万": "万", "亿": "亿"}


def units(spec: dict, sets: dict[str, list[dict]], brief: str = "") -> list[dict]:
    """Figures written bare in prose that come from a column counted in a scale (371 from 骑行次数_万):
    [{slide, path, figure, column, scale, write}]. A figure the other columns also give, a share or
    ratio (%, 倍, x after it), a sentence that names the unit, and the brief's own numbers pass."""
    amounts = scaled_amounts(sets) if name_scales(sets) else {}
    if not amounts:
        return []
    free = free_numbers(brief)
    plain_pool = ordered(pool_of(unscaled(sets)))
    amount_list = ordered(set(amounts))
    out = []
    for i, s in enumerate(spec.get("slides") or []):
        for path, num, text in _strings(s):
            key = re.sub(r"\[\d+\]$", "", path.rsplit(".", 1)[-1])
            if num is not None or key not in PROSE or UNIT_NAMED.search(plain(text)):
                continue
            for v, dec, after in _bare(text):
                ax = abs(v)
                if ax <= FREE_INT or 1900 <= ax <= 2100 or round(ax, 6) in free or UNIT_AFTER.match(after):
                    continue
                if matches(v, dec, 1.0, amount_list) and not matches(v, dec, 1.0, plain_pool):
                    col = min(amounts.items(), key=lambda kv: abs(kv[0] - ax))[1]
                    word = _scale_word(col)
                    fig = _show(v, dec, 1.0)
                    out.append({"slide": i, "path": path, "figure": fig, "column": col, "scale": word,
                                "write": fig + SUFFIX.get(word.lower(), word)})
        seen = {(u["path"], u["figure"]) for u in out if u["slide"] == i}
        for miss in _block_units(i, s, amounts, amount_list, plain_pool, free):
            if (miss["path"], miss["figure"]) not in seen:
                out.append(miss)
                seen.add((miss["path"], miss["figure"]))
    return out


def _names_scale(text: str, word: str) -> bool:
    """True when `text` names this column's own scale as a token, not a letter inside another word."""
    t = plain(text)
    if not t or not word:
        return False
    w = word.lower()
    mark = SUFFIX.get(w, word)
    if w in ("万", "亿", "千") or mark in ("万", "亿", "千"):
        return word in t or mark in t
    token = "|".join(re.escape(x) for x in {word, mark} if x)
    return bool(re.search(rf"(?<![A-Za-z])(?:{token})(?![A-Za-z])", t, re.I))


def _bare_number(raw) -> tuple[float, int] | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v, 0 if float(v).is_integer() else _decimals(v)
    s = str(raw).strip().replace(",", "")
    m = TOKEN.fullmatch(s) or TOKEN.search(s)
    if not m:
        try:
            v = float(s)
        except ValueError:
            return None
        return v, 0 if v.is_integer() else _decimals(v)
    if m.group(2) or m.group(3):
        return None
    v = float(m.group(1).replace(",", ""))
    dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
    return v, dec


def _unit_miss(slide: int, path: str, raw, unit: str, amounts, amount_list, plain_pool, free) -> dict | None:
    got = _bare_number(raw)
    if not got:
        return None
    v, dec = got
    ax = abs(v)
    if ax <= FREE_INT or 1900 <= ax <= 2100 or round(ax, 6) in free:
        return None
    if not (matches(v, dec, 1.0, amount_list) and not matches(v, dec, 1.0, plain_pool)):
        return None
    col = min(amounts.items(), key=lambda kv: abs(kv[0] - ax))[1]
    word = _scale_word(col) or ""
    shown = f"{unit} {raw}"
    if _names_scale(shown, word):
        return None
    fig = _show(v, dec, 1.0)
    return {"slide": slide, "path": path, "figure": fig, "column": col, "scale": word,
            "write": fig + SUFFIX.get(word.lower(), word)}


def _block_units(slide: int, spec: dict, amounts, amount_list, plain_pool, free) -> list[dict]:
    """KPI values, chart values and a text block whose unit field does not carry the column scale."""
    out = []
    for j, b in enumerate(spec.get("blocks") or []):
        kind = b.get("type")
        unit = str(b.get("unit") or "")
        if kind == "kpis":
            for k, it in enumerate(b.get("items") or []):
                miss = _unit_miss(slide, f"blocks[{j}].items[{k}].value", it.get("value"),
                                  f"{it.get('unit') or ''} {it.get('label') or ''}",
                                  amounts, amount_list, plain_pool, free)
                if miss:
                    out.append(miss)
        elif kind == "chart":
            for s in b.get("series") or []:
                miss_u = str(s.get("unit") or unit)
                for n, raw in enumerate(s.get("values") or []):
                    miss = _unit_miss(slide, f"blocks[{j}].series.values[{n}]", raw, miss_u,
                                      amounts, amount_list, plain_pool, free)
                    if miss:
                        out.append(miss)
            for n, raw in enumerate(b.get("values") or []):
                miss = _unit_miss(slide, f"blocks[{j}].values[{n}]", raw, unit,
                                  amounts, amount_list, plain_pool, free)
                if miss:
                    out.append(miss)
        elif kind in ("text", "callout") and b.get("text"):
            # prose path already covered when the key is text; keep a wrong unit field from passing
            if unit and not UNIT_NAMED.search(plain(str(b.get("text")))):
                for v, dec, after in _bare(str(b.get("text"))):
                    miss = _unit_miss(slide, f"blocks[{j}].text", v, unit,
                                      amounts, amount_list, plain_pool, free)
                    if miss:
                        out.append(miss)
                        break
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
