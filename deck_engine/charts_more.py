"""More chart kinds for report decks: radar, gantt, tornado, and two spec transforms (stacked100,
pareto) that reuse the stacked and combo drawings. Every kind returns (svg, native) like charts.py,
and pptx_out rebuilds each one as a native PowerPoint chart (law 4: charts stay native).

Numbers: the transforms derive shares and cumulative shares from the given values only (law 8:
a declared transform of the cells), rounded to one decimal.
"""
from __future__ import annotations

import math

from .util import fmt_num, nice_ticks, text_width

NEW_KINDS = ("radar", "gantt", "tornado", "stacked100", "pareto")


def _text(x, y, s, px, fill, anchor="middle", weight=400, family="var(--f-body)"):
    from .charts import _text as t
    return t(x, y, s, px, fill, anchor, weight, family)


# ---------------------------------------------------------------- transforms

def stacked100(spec: dict) -> dict:
    """Each category's series values become shares of the category total (%), drawn as 'stacked'."""
    s = dict(spec)
    series = spec["series"]
    n = len(series[0]["values"]) if series else 0
    tots = [sum((x["values"][j] or 0) for x in series) for j in range(n)]
    s["series"] = [dict(x, values=[round((x["values"][j] or 0) / tots[j] * 100, 1) if tots[j] else 0
                                   for j in range(n)]) for x in series]
    s["chart"], s["unit"] = "stacked", "%"
    s.setdefault("decimals", 0)
    s["shares_of"] = "category total"
    return s


def pareto(spec: dict) -> dict:
    """Bars sorted largest first and a cumulative-share line on the right axis, drawn as 'combo'."""
    s = dict(spec)
    cats = list(spec.get("categories", []))
    vals = list(spec["series"][0]["values"])
    order = sorted(range(len(vals)), key=lambda j: -(vals[j] or 0))
    cats = [cats[j] for j in order]
    vals = [vals[j] for j in order]
    tot = sum(v or 0 for v in vals) or 1
    cum, run = [], 0.0
    for v in vals:
        run += v or 0
        cum.append(round(run / tot * 100, 1))
    s["categories"] = cats
    s["series"] = [dict(spec["series"][0], values=vals),
                   {"name": spec.get("cum_name", "Cumulative %"), "values": cum, "type": "line", "unit": "%"}]
    s.pop("values", None)
    s["chart"] = "combo"
    s.setdefault("line_units", ["%"])
    s.pop("highlight", None)
    if spec.get("highlight_top"):
        s["highlight"] = list(range(int(spec["highlight_top"])))
    return s


# ---------------------------------------------------------------- radar

def radar(spec, w, h, st):
    cats = [str(c) for c in spec.get("categories", [])]
    series = spec["series"][:3]
    n = len(cats)
    px = st.t["small"]
    dec = spec.get("decimals")
    vmax = spec.get("max") or max((v for s in series for v in s["values"] if v is not None), default=1)
    ticks, _ = nice_ticks(0, vmax, 4)
    top = ticks[-1] or 1
    leg_h = px * 2 if len(series) > 1 else 0
    lab = max((text_width(c, px) for c in cats), default=0)
    r = max(40.0, min((w - 2 * lab - 40) / 2, (h - leg_h - 2 * px - 24) / 2))
    cx, cy = w / 2, leg_h + (h - leg_h) / 2
    colors = [s.get("color") or st.series(i) for i, s in enumerate(series)]
    out = []

    def pt(j, v):
        a = -math.pi / 2 + 2 * math.pi * j / n
        k = (v or 0) / top
        return cx + r * k * math.cos(a), cy + r * k * math.sin(a)
    for t in ticks[1:]:
        ring = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(j, t) for j in range(n)))
        out.append(f'<polygon points="{ring}" fill="none" stroke="{st.c["line"]}" stroke-width="1"/>')
    for j, c in enumerate(cats):
        x, y = pt(j, top)
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x:.1f}" y2="{y:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
        a = -math.pi / 2 + 2 * math.pi * j / n
        lx, ly = cx + (r + 14) * math.cos(a), cy + (r + 14) * math.sin(a)
        anchor = "middle" if abs(math.cos(a)) < 0.3 else ("start" if math.cos(a) > 0 else "end")
        out.append(_text(lx, ly + px * 0.35 + (px * 0.5 if math.sin(a) > 0.7 else 0), c, px, st.c["ink"], anchor, 600))
    for i, s in enumerate(series):
        pts = [pt(j, v) for j, v in enumerate(s["values"])]
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        out.append(f'<polygon points="{poly}" fill="{colors[i]}" fill-opacity="{0.18 if i == 0 else 0.08}" '
                   f'stroke="{colors[i]}" stroke-width="2.5"/>')
        for (x, y), v in zip(pts, s["values"]):
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{colors[i]}"/>')
            if i == 0 and spec.get("value_labels", True):
                out.append(_text(x, y - 9, fmt_num(v, dec), px - 2, colors[i], weight=700, family="var(--f-num)"))
    if len(series) > 1:
        x = 0.0
        for i, s in enumerate(series):
            out.append(f'<rect x="{x:.1f}" y="{px * 0.3:.1f}" width="{px * 0.75:.1f}" height="{px * 0.75:.1f}" rx="2" fill="{colors[i]}"/>')
            out.append(_text(x + px + 6, px, s.get("name", ""), px, st.c["muted"], "start"))
            x += px + 6 + text_width(s.get("name", ""), px) + 24
    native = {"series": [{"name": s.get("name", ""), "values": s["values"], "color": colors[i]} for i, s in enumerate(series)],
              "max": top}
    return "".join(out), native


# ---------------------------------------------------------------- gantt

def gantt_series(spec) -> list:
    st_, en = spec["start"], spec["end"]
    return [{"name": "start", "values": list(st_)},
            {"name": spec.get("name", "length"), "values": [round(b - a, 4) for a, b in zip(st_, en)]}]


def gantt(spec, w, h, st):
    cats = [str(c) for c in spec.get("categories", [])]
    starts, ends = spec["start"], spec["end"]
    n = max(len(cats), 1)
    px = st.t["small"]
    hl = set(spec.get("highlight", []))
    lo = spec.get("min", min(starts))
    hi = spec.get("max", max(ends))
    ticks = spec.get("ticks")                      # [{"at": 1, "label": "W1"}] or None
    lab_w = min(max((text_width(c, px) for c in cats), default=0) + 18, w * 0.36)
    head = px * 2.2
    plot_w = w - lab_w - 8
    row = (h - head) / n

    def x(v):
        return lab_w + (v - lo) / ((hi - lo) or 1) * plot_w
    out = []
    marks = ticks or [{"at": v, "label": fmt_num(v, 0)} for v in nice_ticks(lo, hi, 6)[0] if lo <= v <= hi]
    for t in marks:
        xx = x(t["at"])
        out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{head - 4:.1f}" y2="{h:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
        out.append(_text(xx, head - 10, str(t["label"]), px - 1, st.c["muted"], "middle", 600))
    today = spec.get("today")
    for j, c in enumerate(cats):
        y = head + row * j
        if j % 2 == 0:
            out.append(f'<rect x="0" y="{y:.1f}" width="{w:.1f}" height="{row:.1f}" fill="{st.c["line"]}" fill-opacity="0.25"/>')
        out.append(_text(4, y + row / 2 + px * 0.35, c, px, st.c["ink"], "start", 700 if j in hl else 400))
        a, b = starts[j], ends[j]
        col = st.c["accent"] if (j in hl or not hl) else st.c["neutral"]
        bh = min(row * 0.56, 30)
        if b <= a:                                   # milestone
            cx, cy, d = x(a), y + row / 2, bh * 0.55
            out.append(f'<polygon points="{cx:.1f},{cy - d:.1f} {cx + d:.1f},{cy:.1f} {cx:.1f},{cy + d:.1f} {cx - d:.1f},{cy:.1f}" fill="{col}"/>')
        else:
            out.append(f'<rect x="{x(a):.1f}" y="{y + (row - bh) / 2:.1f}" width="{max(3.0, x(b) - x(a)):.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
            note = (spec.get("notes") or {}).get(str(j)) if isinstance(spec.get("notes"), dict) else None
            if note:
                out.append(_text(x(b) + 8, y + row / 2 + px * 0.35, note, px - 2, st.c["muted"], "start"))
    if today is not None:
        xx = x(today)
        out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{head - 4:.1f}" y2="{h:.1f}" stroke="{st.c["accent"]}" stroke-width="2" stroke-dasharray="6 4"/>')
    native = {"series": gantt_series(spec), "min": lo, "max": hi,
              "highlight": sorted(hl), "accent": st.c["accent"], "neutral": st.c["neutral"]}
    return "".join(out), native


# ---------------------------------------------------------------- tornado (butterfly)

def tornado(spec, w, h, st):
    cats = [str(c) for c in spec.get("categories", [])]
    left, right = spec["series"][0], spec["series"][1]
    n = max(len(cats), 1)
    px = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    lab_w = min(max((text_width(c, px) for c in cats), default=0) + 24, w * 0.3)
    head = px * 2.2
    vmax = max([abs(v or 0) for v in left["values"] + right["values"]] + [1])
    val_w = text_width(fmt_num(vmax, dec, unit), px) + 12
    half = (w - lab_w) / 2 - val_w
    cx_l, cx_r = (w - lab_w) / 2, (w + lab_w) / 2
    row = (h - head) / n
    cl, cr = left.get("color") or st.c["neutral"], right.get("color") or st.c["accent"]
    out = [_text(cx_l - 4, head - 10, left.get("name", ""), px, cl, "end", 700),
           _text(cx_r + 4, head - 10, right.get("name", ""), px, cr, "start", 700)]
    for j, c in enumerate(cats):
        y = head + row * j
        bh = min(row * 0.6, 30)
        yb = y + (row - bh) / 2
        out.append(_text(w / 2, y + row / 2 + px * 0.35, c, px, st.c["ink"], "middle", 600))
        lv, rv = left["values"][j] or 0, right["values"][j] or 0
        lw, rw = abs(lv) / vmax * half, abs(rv) / vmax * half
        out.append(f'<rect x="{cx_l - lw:.1f}" y="{yb:.1f}" width="{lw:.1f}" height="{bh:.1f}" rx="2" fill="{cl}"/>')
        out.append(f'<rect x="{cx_r:.1f}" y="{yb:.1f}" width="{rw:.1f}" height="{bh:.1f}" rx="2" fill="{cr}"/>')
        out.append(_text(cx_l - lw - 6, yb + bh / 2 + px * 0.35, fmt_num(lv, dec, unit), px, st.c["ink"], "end", 700, "var(--f-num)"))
        out.append(_text(cx_r + rw + 6, yb + bh / 2 + px * 0.35, fmt_num(rv, dec, unit), px, st.c["ink"], "start", 700, "var(--f-num)"))
    native = {"series": [{"name": left.get("name", ""), "values": [-(v or 0) for v in left["values"]], "color": cl},
                         {"name": right.get("name", ""), "values": [v or 0 for v in right["values"]], "color": cr}]}
    return "".join(out), native


DRAW = {"radar": radar, "gantt": gantt, "tornado": tornado}


def check(b, p) -> list:
    """Schema errors for the new kinds (None when the kind is not one of them)."""
    k = b.get("chart")
    cats = b.get("categories", [])
    if k == "gantt":
        st_, en = b.get("start"), b.get("end")
        if not (isinstance(st_, list) and isinstance(en, list) and len(st_) == len(en) == len(cats) and cats):
            return [f"{p}: a gantt needs categories plus 'start' and 'end' lists of the same length"]
        if any(not isinstance(v, (int, float)) for v in st_ + en) or any(b_ < a for a, b_ in zip(st_, en)):
            return [f"{p}: gantt start and end must be numbers with end >= start"]
        return []
    series = b.get("series") or ([{"values": b["values"]}] if "values" in b else [])
    errs = [] if series else [f"{p}: needs 'values' or 'series'"]
    for si, s in enumerate(series):
        if len(s.get("values", [])) != len(cats):
            errs.append(f"{p}.series[{si}]: {len(s.get('values', []))} values for {len(cats)} categories")
    if k == "radar" and not 3 <= len(cats) <= 10:
        errs.append(f"{p}: a radar needs 3 to 10 categories")
    if k == "radar" and len(series) > 3:
        errs.append(f"{p}: a radar shows at most 3 series")
    if k == "tornado" and len(series) != 2:
        errs.append(f"{p}: a tornado needs exactly 2 series (left, right)")
    if k in ("stacked100",) and len(series) < 2:
        errs.append(f"{p}: a stacked100 needs at least 2 series")
    if k == "pareto" and len(series) != 1:
        errs.append(f"{p}: a pareto needs exactly 1 series")
    if k in ("stacked100", "pareto") and any(isinstance(v, (int, float)) and v < 0 for s in series for v in s.get("values", [])):
        errs.append(f"{p}: {k} values must be zero or more")
    return errs
