"""No-model reading of one table: which chart, which headline, which KPI tiles.

The chart follows the field roles a BI tool reads (Tableau's Show Me): a time column and a measure
make a line (columns when there are few points) in time order, a category and a measure make a
sorted bar, repeated categories are summed per group (never a sum of rates), and an actual column
next to its budget, plan or target makes a paired comparison with the variance.

Every figure the headline, the message and the tiles print is one the figure guard (trace.py)
traces: a cell, a column total, mean, minimum or maximum, a group total or share, a share of a
column total, or a change between two cells of one column or one row, written at the precision the
data has. Nothing here is estimated, and a table the rules do not fit gets no headline at all.
"""
from __future__ import annotations

import re

from .. import compose

TIME = re.compile(r"month|date|period|quarter|week|year|day|time|月|日期|季度|年份|周", re.I)
RATE = re.compile(r"pct|percent|rate|ratio|share|margin|avg|mean|score|率|占比", re.I)
PLAN = re.compile(r"budget|plan|target|forecast|quota|goal|预算|计划|目标", re.I)
ACTUAL = re.compile(r"actual|achieved|实际|完成", re.I)
PRIORITY = re.compile(r"actual|revenue|sales|amount|value|load|volume|orders|units|headcount|spend|cost|收入|销售|金额", re.I)
ISO = re.compile(r"^\d{4}[-/.]\d{1,2}")
CURRENCY = {"RM", "USD", "SGD", "MYR", "EUR", "GBP", "CNY", "RMB", "S$", "US$", "$", "€", "£", "¥"}
MAX_PAIR = 80        # trace.py computes changes between cells of a column with at most this many values
MAX_ROW_NUMS = 8     # ... and between cells of a row with at most this many numbers
MAX_GROUPS = 15
MAX_BARS = 15

EN = {"up": "{name} rose {pct}% from {t0} to {tn}", "down": "{name} fell {pct}% from {t0} to {tn}",
      "flat": "{name} held at {b} from {t0} to {tn}", "span": "{name} reached {b} in {tn}, from {a} in {t0}",
      "time_msg": "The peak was {hi} in {thi} and the low {lo} in {tlo}.",
      "rank": "{top} leads {name} with {v}, {share}% of the total", "rank_plain": "{top} leads {name} with {v}",
      "rank_msg": "{n} {things} total {tot}; {bottom} is lowest at {lo}.",
      "rate": "{top} has the highest {name} at {v}; {bottom} the lowest at {lo}",
      "rate_msg": "The gap between the highest and the lowest is {gap}.",
      "group": "{g} accounts for {share}% of {name}: {s} of {tot}", "group_avg": "{g} has the highest average {name} at {s}",
      "group_msg": "{k} {gname} groups in {n} rows; {glo} is smallest at {slo}.",
      "pair_above": "{aname} came in {pct}% above {bname}: {A} against {B}",
      "pair_below": "{aname} came in {pct}% below {bname}: {A} against {B}",
      "pair_msg_below": "{row} is furthest below {bname}, at {d} ({pct}%).",
      "pair_msg_above": "{row} is furthest above {bname}, at {d} ({pct}%).",
      "pivot": "{c} leads {name} in {tn} with {v}", "pivot_msg": "{name} totals {tot} across {k} {cname} groups.",
      "total": "Total {name}", "average": "Average {name}", "highest": "Highest: {x}", "lowest": "Lowest: {x}",
      "count": "{things}", "latest": "{name}, {t}", "peak": "Peak ({t})", "low": "Low ({t})", "top": "{x}",
      "variance": "Variance", "variance_pct": "Variance %", "actual": "{name}", "plan": "{name}", "groups": "{gname} groups"}
ZH = {"up": "{name}从{t0}到{tn}增长{pct}%", "down": "{name}从{t0}到{tn}下降{pct}%",
      "flat": "{name}从{t0}到{tn}持平于{b}", "span": "{name}{tn}为{b}，{t0}为{a}",
      "time_msg": "峰值{hi}出现在{thi}，低点{lo}出现在{tlo}。",
      "rank": "{top}的{name}最高，为{v}，占总量{share}%", "rank_plain": "{top}的{name}最高，为{v}",
      "rank_msg": "{n}个{things}合计{tot}；{bottom}最低，为{lo}。",
      "rate": "{top}的{name}最高，为{v}；{bottom}最低，为{lo}",
      "rate_msg": "最高与最低相差{gap}。",
      "group": "{g}占{name}的{share}%，为{s}，总量{tot}", "group_avg": "{g}的平均{name}最高，为{s}",
      "group_msg": "{n}行数据分为{k}组；{glo}最小，为{slo}。",
      "pair_above": "{aname}高于{bname}{pct}%：{A}对{B}", "pair_below": "{aname}低于{bname}{pct}%：{A}对{B}",
      "pair_msg_below": "{row}低于{bname}最多，差{d}（{pct}%）。", "pair_msg_above": "{row}高于{bname}最多，差{d}（{pct}%）。",
      "pivot": "{tn}{c}的{name}最高，为{v}", "pivot_msg": "{name}合计{tot}，共{k}个{cname}。",
      "total": "{name}合计", "average": "平均{name}", "highest": "最高：{x}", "lowest": "最低：{x}",
      "count": "{things}数", "latest": "{name}（{t}）", "peak": "峰值（{t}）", "low": "低点（{t}）", "top": "{x}",
      "variance": "偏差", "variance_pct": "偏差率", "actual": "{name}", "plan": "{name}", "groups": "{gname}组数"}


def _num(v) -> float | None:
    return compose._num(v)


def number(v: float, dec: int) -> str:
    """At the data's precision; millions and billions with a scale word the guard reads."""
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:,.2f}bn"
    if a >= 1e7:
        return f"{v / 1e6:,.1f}m"
    if a >= 1e6:
        return f"{v / 1e6:,.2f}m"
    return f"{v:,.{dec}f}"


def unit_of(key: str, units: dict) -> str:
    if units.get(key):
        return units[key]
    parts = [p for p in re.split(r"[_ ]+", str(key).lower()) if p]
    return compose.UNITS.get(parts[-1], "") if len(parts) > 1 else ""


def show(v: float, key: str, units: dict, dec: int, signed: bool = False) -> str:
    s = number(v, dec)
    if signed and v > 0:
        s = "+" + s
    u = unit_of(key, units)
    if u == "%":
        return s + "%"
    if u in CURRENCY:
        return f"{u}{'' if u in ('$', '€', '£', '¥', 'S$', 'US$') else ' '}{s}"
    return f"{s} {u}" if u else s


def name(key: str, lang: str) -> str:
    """revenue_k -> revenue; OTIF_pct -> OTIF; 负载率 stays."""
    if lang == "zh":
        z = compose.zh_label(key)
        return re.sub(r"（[^）]*）$", "", z) if z else str(key)
    lab = re.sub(r"\s*\([^)]*\)$", "", compose.label(key))
    return " ".join(w if (w.isupper() and len(w) > 1) else w.lower() for w in lab.split())


def plural(word: str) -> str:
    return word if word.endswith("s") else word + "s"


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def mean_dec(x: float, d: int) -> int:
    """A mean prints at the data's precision when that is exact (58,800), else one place more (12.5)."""
    return d if abs(round(x, d) - x) < 1e-9 else max(d, 1)


def _decs(rows: list[dict], key: str) -> int:
    return compose._decimals([v for v in (_num(r.get(key)) for r in rows) if v is not None])


def _pair_cols(nums: list[str], units: dict) -> tuple[str, str] | None:
    """(actual, plan): revenue_actual + revenue_budget, actual + target, sales + sales_plan."""
    plans = [k for k in nums if PLAN.search(k)]
    for p in plans:
        stem = PLAN.sub("", p).strip("_ -").lower()
        cands = [a for a in nums if a != p and not PLAN.search(a) and unit_of(a, units) == unit_of(p, units)]
        for a in cands:
            if ACTUAL.sub("", a).strip("_ -").lower() == stem:
                return a, p
        acts = [a for a in cands if ACTUAL.search(a)]
        if len(plans) == 1 and len(acts) == 1:
            return acts[0], p
    return None


def _order_time(rows: list[dict], t: str) -> list[dict]:
    vals = [str(r.get(t) or "") for r in rows]
    if all(ISO.match(v) for v in vals) and vals != sorted(vals):
        return sorted(rows, key=lambda r: str(r.get(t)))
    return list(rows)


def profile(ds: dict) -> dict:
    cols, rows = ds["columns"], ds["rows"]
    units = ds.get("units") or {}
    nums = [c["key"] for c in cols if c["type"] == "number"]
    texts = [c for c in cols if c["type"] != "number" and c.get("distinct", 0) > 1]
    rates = [k for k in nums if units.get(k) == "%" or unit_of(k, units) == "%" or RATE.search(k)]
    additive = [k for k in nums if k not in rates]
    time = next((c["key"] for c in texts if c["type"] == "date" or TIME.search(c["key"])), None)
    pair = _pair_cols(nums, units)
    primary = (pair[0] if pair else None) or next((k for k in additive if PRIORITY.search(k)), None) \
        or (additive[0] if additive else (nums[0] if nums else None))
    cats = [c for c in texts if c["key"] != time]
    return {"nums": nums, "rates": rates, "additive": additive, "time": time, "pair": pair, "primary": primary,
            "cats": cats, "units": units, "n": len(rows)}


def read(ds: dict, lang: str = "en") -> dict:
    """{kind, title, message, takeaway, kpis, chart, rows, x}. kind None: no rule fits; lay the table out as it is."""
    W = ZH if lang == "zh" else EN
    rows = [r for r in ds["rows"] if isinstance(r, dict)]
    pf = profile(ds)
    m = pf["primary"]
    out = {"kind": None, "title": "", "message": "", "takeaway": "", "kpis": [], "chart": None, "rows": None}
    if not m or len(rows) < 2:
        return out
    units = pf["units"]
    if pf["pair"]:
        x = pf["time"] or next((c["key"] for c in pf["cats"] if c.get("distinct") == len(rows)), None)
        if x:
            return {**out, **_pair(rows, x, pf, W, lang)}
    t = pf["time"]
    if t:
        tvals = [str(r.get(t)) for r in rows]
        if len(set(tvals)) == len(rows):
            return {**out, **_time(rows, t, m, pf, W, lang)}
        cat = next((c["key"] for c in pf["cats"] if c.get("distinct", 0) <= 6), None)
        if cat and m in pf["additive"]:
            res = _pivot(rows, t, cat, m, pf, W, lang)
            if res:
                return {**out, **res}
    labels = pf["cats"]
    uniq = next((c["key"] for c in labels if c.get("distinct") == len(rows)), None)
    grp = next((c["key"] for c in sorted(labels, key=lambda c: c.get("distinct", 0)) if 1 < c.get("distinct", 0) <= MAX_GROUPS), None)
    # one bar per row while the rows fit one chart; past that an ID column (orders, tickets) is summed by category
    if uniq and (len(rows) <= MAX_BARS or not grp):
        return {**out, **_rank(rows, uniq, m, pf, W, lang)}
    if grp:
        return {**out, **_group(rows, grp, m, pf, W, lang)}
    return out


# ---------------------------------------------------------------- the rules

def _kpi(label, value, **kw) -> dict:
    return {"label": label, "value": value, **{k: v for k, v in kw.items() if v not in (None, "")}}


def _time(rows, t, m, pf, W, lang) -> dict:
    units = pf["units"]
    rows = [r for r in _order_time(rows, t) if _num(r.get(m)) is not None]
    if len(rows) < 2:
        return {}
    d = _decs(rows, m)
    vals = [_num(r[m]) for r in rows]
    ts = [str(r.get(t)) for r in rows]
    nm = name(m, lang)
    a, b = vals[0], vals[-1]
    can_pair = len(rows) <= MAX_PAIR   # the guard pairs the cells of a column this short
    if can_pair and a:
        chg = (b / a - 1) * 100
        key = "flat" if round(chg, 1) == 0 else ("up" if chg > 0 else "down")
        title = W[key].format(name=nm, pct=f"{abs(chg):.1f}", t0=ts[0], tn=ts[-1], b=show(b, m, units, d))
    else:
        title = W["span"].format(name=nm, a=show(a, m, units, d), b=show(b, m, units, d), t0=ts[0], tn=ts[-1])
    hi, lo = max(range(len(vals)), key=lambda i: vals[i]), min(range(len(vals)), key=lambda i: vals[i])
    msg = W["time_msg"].format(hi=show(vals[hi], m, units, d), thi=ts[hi], lo=show(vals[lo], m, units, d), tlo=ts[lo])
    delta = None
    if can_pair and vals[-2]:
        delta = f"{(b / vals[-2] - 1) * 100:+.1f}%"
    kpis = [_kpi(W["latest"].format(name=cap(nm), t=ts[-1]), show(b, m, units, d), delta=delta, spark=vals[-24:])]
    if m in pf["additive"]:
        kpis.append(_kpi(W["total"].format(name=nm), show(sum(vals), m, units, d)))
    else:
        kpis.append(_kpi(W["average"].format(name=nm), show(sum(vals) / len(vals), m, units, mean_dec(sum(vals) / len(vals), d))))
    kpis += [_kpi(W["peak"].format(t=ts[hi]), show(vals[hi], m, units, d)), _kpi(W["low"].format(t=ts[lo]), show(vals[lo], m, units, d))]
    same = [k for k in pf["additive" if m in pf["additive"] else "rates"] if k != m and unit_of(k, units) == unit_of(m, units)
            and all(_num(r.get(k)) is not None for r in rows)][:2]
    series = [m] + same
    chart = {"label": cap(nm) if len(series) == 1 else "", "type": "line" if len(rows) > 12 or len(series) > 2 else "bar",
             "x": t, "series": series, "rows": rows, "highlight": [len(rows) - 1] if len(series) == 1 else None}
    table = [{t: r.get(t), **{k: r.get(k) for k in series}, **{k: v for k, v in r.items() if k not in series and k != t}} for r in rows]
    return {"kind": "time", "title": cap(title), "message": msg, "kpis": kpis, "chart": chart, "rows": table, "x": t}


def _rank(rows, x, m, pf, W, lang) -> dict:
    units = pf["units"]
    rows = sorted([r for r in rows if _num(r.get(m)) is not None], key=lambda r: -_num(r[m]))
    if len(rows) < 2:
        return {}
    d = _decs(rows, m)
    vals = [_num(r[m]) for r in rows]
    nm = name(m, lang)
    top, bottom = str(rows[0][x]), str(rows[-1][x])
    things = name(x, lang)
    things = things if lang == "zh" else plural(things)
    v1, lo = vals[0], vals[-1]
    tot = sum(vals)
    if m in pf["additive"] and all(v >= 0 for v in vals) and tot > 0:
        title = W["rank"].format(top=top, name=nm, v=show(v1, m, units, d), share=f"{v1 / tot * 100:.1f}")
        msg = W["rank_msg"].format(n=len(rows), things=things, tot=show(tot, m, units, d), bottom=bottom, lo=show(lo, m, units, d))
        kpis = [_kpi(W["total"].format(name=nm), show(tot, m, units, d)), _kpi(W["top"].format(x=top), show(v1, m, units, d)),
                _kpi(W["average"].format(name=nm), show(tot / len(vals), m, units, mean_dec(tot / len(vals), d))),
                _kpi(W["count"].format(things=cap(things)), f"{len(rows):,}")]
    else:
        title = W["rate"].format(top=top, name=nm, v=show(v1, m, units, d), bottom=bottom, lo=show(lo, m, units, d))
        gap = v1 - lo
        u = unit_of(m, units)
        msg = W["rate_msg"].format(gap=(number(gap, d) + (" points" if lang == "en" else "个百分点")) if u == "%" else show(gap, m, units, d))
        kpis = [_kpi(W["highest"].format(x=top), show(v1, m, units, d)), _kpi(W["lowest"].format(x=bottom), show(lo, m, units, d)),
                _kpi(W["average"].format(name=nm), show(tot / len(vals), m, units, mean_dec(tot / len(vals), d)))]
    shown = rows[:MAX_BARS]
    chart = {"label": cap(nm), "type": "hbar" if len(shown) > 4 else "bar", "x": x, "series": [m],
             "rows": [{x: r[x], m: r[m]} for r in shown]}
    share = f"{m}_share" if m in pf["additive"] and all(v >= 0 for v in vals) and tot > 0 else None
    table = [{x: r.get(x), m: r.get(m), **({share: round(_num(r[m]) / tot * 100, 1)} if share else {}),
              **{k: v for k, v in r.items() if k not in (x, m)}} for r in rows]
    labels = {share: "Share (%)" if lang == "en" else "占比（%）"} if share else {}
    return {"kind": "rank", "title": cap(title), "message": msg, "kpis": kpis, "chart": chart, "rows": table, "x": x, "labels": labels}


def _group(rows, g, m, pf, W, lang) -> dict:
    units = pf["units"]
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    for r in rows:
        v = _num(r.get(m))
        if v is None:
            continue
        k = str(r.get(g))
        sums[k] = sums.get(k, 0.0) + v
        counts[k] = counts.get(k, 0) + 1
    if len(sums) < 2:
        return {}
    d = _decs(rows, m)
    nm = name(m, lang)
    gname = name(g, lang)
    if m in pf["additive"]:
        ranked = sorted(sums.items(), key=lambda kv: -kv[1])
        tot = sum(sums.values())
        (g1, s1), (glo, slo) = ranked[0], ranked[-1]
        if tot > 0 and all(s >= 0 for s in sums.values()):
            title = W["group"].format(g=g1, share=f"{s1 / tot * 100:.1f}", name=nm, s=show(s1, m, units, d), tot=show(tot, m, units, d))
        else:
            title = W["rank_plain"].format(top=g1, name=nm, v=show(s1, m, units, d))
        val = {k: s for k, s in ranked}
        kpis = [_kpi(W["total"].format(name=nm), show(tot, m, units, d)), _kpi(W["top"].format(x=g1), show(s1, m, units, d)),
                _kpi(W["groups"].format(gname=cap(gname)), f"{len(sums):,}")]
    else:  # a rate: the average per group, never a sum
        avg = {k: sums[k] / counts[k] for k in sums}
        ranked = sorted(avg.items(), key=lambda kv: -kv[1])
        (g1, s1), (glo, slo) = ranked[0], ranked[-1]
        d = max(d, 1)
        title = W["group_avg"].format(g=g1, name=nm, s=show(s1, m, units, d))
        val = dict(ranked)
        kpis = [_kpi(W["highest"].format(x=g1), show(s1, m, units, d)), _kpi(W["lowest"].format(x=glo), show(slo, m, units, d))]
    msg = W["group_msg"].format(k=len(sums), gname=gname, n=len(rows), glo=glo, slo=show(slo, m, units, d))
    shown = list(val.items())[:MAX_BARS]
    out_rows = [{g: k, m: round(v, 6)} for k, v in shown]
    chart = {"label": cap(nm), "type": "hbar" if len(shown) > 4 else "bar", "x": g, "series": [m], "rows": out_rows}
    table = [{g: k, m: round(v, 6), "rows": counts[k]} for k, v in val.items()]
    return {"kind": "group", "title": cap(title), "message": msg, "kpis": kpis, "chart": chart, "rows": table, "x": g}


def _pivot(rows, t, cat, m, pf, W, lang) -> dict:
    units = pf["units"]
    grid = {(str(r.get(t)), str(r.get(cat))): _num(r.get(m)) for r in rows}
    times = list(dict.fromkeys(str(r.get(t)) for r in _order_time(rows, t)))
    cats = list(dict.fromkeys(str(r.get(cat)) for r in rows))
    if len(grid) != len(rows) or not 2 <= len(times) <= 24 or any(grid.get((a, c)) is None for a in times for c in cats):
        return {}
    d = _decs(rows, m)
    nm = name(m, lang)
    tn = times[-1]
    c1 = max(cats, key=lambda c: grid[(tn, c)])
    tot = sum(v for v in grid.values() if v is not None)
    title = W["pivot"].format(c=c1, name=nm, tn=tn, v=show(grid[(tn, c1)], m, units, d))
    msg = W["pivot_msg"].format(name=cap(nm), tot=show(tot, m, units, d), k=len(cats), cname=name(cat, lang))
    pivot = [{t: a, **{c: grid[(a, c)] for c in cats}} for a in times]
    chart = {"label": cap(nm), "type": "line" if len(times) > 4 else "bar", "x": t, "series": cats, "rows": pivot}
    kpis = [_kpi(W["total"].format(name=nm), show(tot, m, units, d)),
            _kpi(W["latest"].format(name=c1, t=tn), show(grid[(tn, c1)], m, units, d))]
    return {"kind": "pivot", "title": cap(title), "message": msg, "kpis": kpis, "chart": chart, "rows": pivot, "x": t}


def _pair(rows, x, pf, W, lang) -> dict:
    a, b = pf["pair"]
    units = pf["units"]
    if x == pf["time"]:
        rows = _order_time(rows, x)
    rows = [r for r in rows if _num(r.get(a)) is not None and _num(r.get(b)) is not None]
    if len(rows) < 2:
        return {}
    d = max(_decs(rows, a), _decs(rows, b))
    an, bn = name(a, lang), name(b, lang)
    A, B = sum(_num(r[a]) for r in rows), sum(_num(r[b]) for r in rows)
    additive = a not in pf["rates"] and b not in pf["rates"]
    kpis, title = [], ""
    if additive and B:
        pct = (A / B - 1) * 100
        title = W["pair_above" if pct >= 0 else "pair_below"].format(aname=cap(an), bname=bn, pct=f"{abs(pct):.1f}",
                                                                      A=show(A, a, units, d), B=show(B, b, units, d))
        kpis = [_kpi(W["actual"].format(name=cap(an)), show(A, a, units, d)), _kpi(W["plan"].format(name=cap(bn)), show(B, b, units, d)),
                _kpi(W["variance"], show(A - B, a, units, d, signed=True)), _kpi(W["variance_pct"], f"{pct:+.1f}%")]
    # the row furthest off plan, when the guard can trace its change (few numbers in the row)
    msg = ""
    diffs = [(_num(r[a]) - _num(r[b]), r) for r in rows]
    worst_d, worst = min(diffs, key=lambda t: t[0])
    side = "below"
    if worst_d >= 0:
        worst_d, worst = max(diffs, key=lambda t: t[0])
        side = "above"
    nb = sum(1 for v in worst.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
    vb = _num(worst[b])
    if nb <= MAX_ROW_NUMS and vb and worst_d:
        msg = W[f"pair_msg_{side}"].format(row=worst.get(x), bname=bn, d=show(worst_d, a, units, d, signed=True),
                                          pct=f"{(_num(worst[a]) / vb - 1) * 100:+.1f}")
    if not title:
        title = msg.rstrip("。.") if msg else ""
        msg = ""
    tracer = all(sum(1 for v in r.values() if isinstance(v, (int, float)) and not isinstance(v, bool)) <= MAX_ROW_NUMS for r in rows)
    var, var_pct = f"{a}_vs_{b}", f"{a}_vs_{b}_pct"
    table = []
    for r in rows:
        row = {x: r.get(x), a: r.get(a), b: r.get(b)}
        if tracer:
            row[var] = round(_num(r[a]) - _num(r[b]), d)
            row[var_pct] = round((_num(r[a]) / _num(r[b]) - 1) * 100, 1) if _num(r[b]) else None
        table.append(row)
    many = len(rows) > 12
    chart = {"label": "", "type": "line" if many and x == pf["time"] else ("hbar" if many else "bar"), "x": x, "series": [a, b],
             "rows": [{x: r[x], a: r[a], b: r[b]} for r in rows[:MAX_BARS if not x == pf["time"] else 60]]}
    labels = {var: "Variance" if lang == "en" else "偏差", var_pct: "Variance %" if lang == "en" else "偏差率（%）"}
    return {"kind": "pair", "title": cap(title), "message": msg, "kpis": kpis, "chart": chart, "rows": table, "x": x, "labels": labels}
