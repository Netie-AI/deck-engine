"""More chart kinds for report decks: radar, gantt, tornado, lollipop, slope, bullet, waffle, sankey, and two spec
transforms (stacked100, pareto) that reuse the stacked and combo drawings. Every kind returns (svg, native) like charts.py,
and pptx_out rebuilds each one as a native PowerPoint chart (law 4: charts stay native).

PowerPoint has no waffle and no sankey: those two are native shapes and text boxes (freeforms), never pictures.

Numbers: the transforms derive shares and cumulative shares from the given values only (law 8:
a declared transform of the cells), rounded to one decimal.
"""
from __future__ import annotations

import math

from .util import fmt_num, mix, nice_ticks, text_width

NEW_KINDS = ("radar", "gantt", "tornado", "stacked100", "pareto", "lollipop", "slope", "bullet", "waffle", "sankey")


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
    from .charts import _hl_set
    hl = _hl_set(spec, n)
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
    vmax = max([abs(v) for v in left["values"] + right["values"] if v is not None] + [1])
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
        lv, rv = left["values"][j], right["values"][j]          # a missing one has no bar and no figure
        lw, rw = abs(lv or 0) / vmax * half, abs(rv or 0) / vmax * half
        if lv is not None:
            out.append(f'<rect x="{cx_l - lw:.1f}" y="{yb:.1f}" width="{lw:.1f}" height="{bh:.1f}" rx="2" fill="{cl}"/>')
        if rv is not None:
            out.append(f'<rect x="{cx_r:.1f}" y="{yb:.1f}" width="{rw:.1f}" height="{bh:.1f}" rx="2" fill="{cr}"/>')
        if lv is not None:
            out.append(_text(cx_l - lw - 6, yb + bh / 2 + px * 0.35, fmt_num(lv, dec, unit), px, st.c["ink"], "end", 700, "var(--f-num)"))
        if rv is not None:
            out.append(_text(cx_r + rw + 6, yb + bh / 2 + px * 0.35, fmt_num(rv, dec, unit), px, st.c["ink"], "start", 700, "var(--f-num)"))
    native = {"series": [{"name": left.get("name", ""), "values": [None if v is None else -v for v in left["values"]], "color": cl},
                         {"name": right.get("name", ""), "values": list(right["values"]), "color": cr}]}
    return "".join(out), native


# ---------------------------------------------------------------- shared by the kinds below

def _ink():
    from .charts import _Ink
    return _Ink()


def _is_zh(spec) -> bool:
    from .util import is_cjk
    if spec.get("_lang"):
        return spec["_lang"] == "zh"
    words = [spec.get("title"), spec.get("note"), *spec.get("categories", []), *(f.get("from") for f in spec.get("flows") or [])]
    return any(is_cjk(c) for x in words for c in str(x or ""))


def _fit_labels(labels, width, px, lines=2):
    """The largest size from px down to 14 at which every label fits the width in `lines` lines."""
    from .charts import _wrap
    for q in range(int(px), 13, -1):
        got = [_wrap(c, width, q, 9) for c in labels]
        if all(len(g) <= lines and all(text_width(x, q) <= width * 1.02 for x in g) for g in got):
            break
    else:
        q, got = 14, [_wrap(c, width, 14, lines) for c in labels]
    for i, (c, g) in enumerate(zip(labels, got)):         # two lines share the words: no single character left over
        if len(g) == 2 and not g[1].endswith("...") and text_width(g[1], q) < 0.45 * text_width(g[0], q):
            even = _wrap(c, max(text_width(c, q) / 2 + q, max(text_width(x, q) for x in str(c).split(" ")) if " " in str(c) else 0), q, 9)
            got[i] = even if len(even) == 2 else g
    return q, got


def _spread(ys, gap, lo, hi):
    """Label centres pushed apart to at least `gap`, inside lo..hi, near where they belong; order kept."""
    n = len(ys)
    order = sorted(range(n), key=lambda i: ys[i])
    gap = min(gap, (hi - lo) / max(n - 1, 1))
    blocks = []                                   # [sum of (y - k * gap), count]: runs of touching labels share one mean
    for i in order:
        blocks.append([ys[i], 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] + blocks[-2][1] * gap > blocks[-1][0] / blocks[-1][1]:
            s, c = blocks.pop()
            blocks[-1][0] += s - blocks[-1][1] * gap * c
            blocks[-1][1] += c
    pos = []
    for s, c in blocks:
        pos += [s / c + k * gap for k in range(c)]
    for k in range(n):                            # keep inside the box
        pos[k] = max(pos[k], lo + k * gap)
    for k in range(n - 1, -1, -1):
        pos[k] = min(pos[k], hi - (n - 1 - k) * gap)
    out = [0.0] * n
    for k, i in enumerate(order):
        out[i] = pos[k]
    return out


def _done(native, ink, w, h, frame=None):
    native.update({"marks": ink.marks, "size": [round(w, 1), round(h, 1)]})
    if frame:
        x, y, pw, ph, lo, hi = frame
        native["frame"] = {"plot": [round(x / w, 5), round(y / h, 5), round(pw / w, 5), round(ph / h, 5)], "y": [lo, hi]}
    return native


# ---------------------------------------------------------------- lollipop (a ranking with little ink)

def lollipop(spec, w, h, st):
    from . import charts as C
    cats = [str(c) for c in C._labels(spec)]
    vals = [v if C._isnum(v) else None for v in spec["series"][0]["values"]]
    n = max(len(cats), 1)
    dec, unit = spec.get("decimals"), spec.get("unit", "")
    hl = C._hl_set(spec, n)
    acc, grey, ink_c = st.c["accent"], C._grey(st), st.c["ink"]
    cols = [acc if (j in hl or not hl) else grey for j in range(n)]
    stem = mix(st.c["neutral"], st.c["paper"] if not st.dark else st.c["card"], 0.62)
    num = [fmt_num(v, dec, unit) if v is not None else "" for v in vals]
    seen = [v for v in vals if v is not None] or [0]
    lo, hi = min(0, min(seen)), max(0, max(seen))
    if len(seen) >= 3 and min(seen) > 0 and min(seen) / max(seen) > .8 and min(seen) != max(seen):       # dots may stand on a short axis: the figure is their place, not a length
        lo = min(seen) - (max(seen) - min(seen)) * .35
    span = (hi - lo) or 1
    base = max(0, lo)
    out, marks = [], _ink()
    slot = w / n
    up_px, up = _fit_labels(cats, slot - 10, st.t["small"])
    up_ok = all(text_width(c, up_px) <= 2 * (slot - 10) for c in cats) and up_px >= 15 and slot >= max(text_width(x, up_px, True) for x in num) + 8
    side = spec.get("horizontal")
    side = (not up_ok or w / h < 1.5) if side is None else bool(side)
    if not side:
        r = max(8.0, min(17.0, slot * 0.13))
        lab_h = max(len(x) for x in up) * up_px * 1.28 + 10
        top, ph = up_px * 1.6 + r, 0.0
        ph = h - top - lab_h - (up_px * 1.6 + r if lo < 0 else 0)
        y = lambda v: top + (hi - v) / span * ph                    # noqa: E731
        out.append(f'<line x1="0" x2="{w:.1f}" y1="{y(base):.1f}" y2="{y(base):.1f}" stroke="{st.c["muted"]}" stroke-opacity="0.5" stroke-width="1"/>')
        for j, v in enumerate(vals):
            cx = slot * (j + 0.5)
            for k, ln in enumerate(up[j]):
                out.append(_text(cx, h - lab_h + 10 + up_px * (0.85 + 1.28 * k), ln, up_px, ink_c, "middle", 700 if j in hl else 400))
            if v is None:
                continue
            out.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y(base):.1f}" y2="{y(v):.1f}" stroke="{stem}" stroke-width="4"/>')
            marks.dot(cx, y(v), round(r, 1), cols[j])
            marks.text(cx - slot / 2, y(v) - r - 4 - up_px * 1.28 if v >= 0 else y(v) + r + 4, slot, [num[j]], up_px, cols[j] if j in hl else ink_c,
                       "center", True, True)
        native = _done({"series": [{"name": spec["series"][0].get("name", ""), "values": vals, "color": acc, "point_colors": cols}],
                         "stem": stem, "r": round(r, 1), "px": up_px}, marks, w, h, (0, top, w, ph, lo, hi))
        return "".join(out + marks.svg), native
    lab_w = min(max(text_width(c, st.t["small"]) for c in cats) + 6, w * 0.34)
    px, lines = _fit_labels(cats, lab_w, min(st.t["small"], int(h / n * 0.62)))
    row = h / n
    r = max(6.0, min(13.0, row * 0.24))
    x0 = lab_w + 16
    val_w = max(text_width(x, px, True) for x in num) * 1.12 + r + 12
    left_v = val_w if lo < 0 else 0
    pw = w - x0 - val_w - left_v
    x = lambda v: x0 + left_v + (v - lo) / span * pw                 # noqa: E731
    out.append(f'<line x1="{x(base):.1f}" x2="{x(base):.1f}" y1="0" y2="{h:.1f}" stroke="{st.c["muted"]}" stroke-opacity="0.5" stroke-width="1"/>')
    for j, v in enumerate(vals):
        cy = row * (j + 0.5)
        for k, ln in enumerate(lines[j]):
            out.append(_text(lab_w, cy + px * 0.35 + (k - (len(lines[j]) - 1) / 2) * px * 1.2, ln, px, ink_c, "end", 700 if j in hl else 400))
        if v is None:
            continue
        out.append(f'<line x1="{x(base):.1f}" x2="{x(v):.1f}" y1="{cy:.1f}" y2="{cy:.1f}" stroke="{stem}" stroke-width="4"/>')
        marks.dot(x(v), cy, round(r, 1), cols[j])
        out.append(_text(x(v) + (r + 8 if v >= 0 else -r - 8), cy + px * 0.35, num[j], px, cols[j] if j in hl else ink_c,
                         "start" if v >= 0 else "end", 700, "var(--f-num)"))
    native = _done({"series": [{"name": spec["series"][0].get("name", ""), "values": vals, "color": acc, "point_colors": cols}], "side": True, "highlight": sorted(hl),
                    "stem": stem, "r": round(r, 1), "px": px}, marks, w, h, (x0 + left_v, 0, pw, h, lo, hi))
    return "".join(out + marks.svg), native


# ---------------------------------------------------------------- slope (two points in time, many items)

def slope_items(spec):
    """((from label, to label), [(item, before, after)]). Two shapes read the same: the items as categories with
    2 series [before, after], or the 2 times as categories with one series per item."""
    cats, series = [str(c) for c in spec.get("categories", [])], spec.get("series") or []
    if len(series) == 2 and not (len(cats) == 2 and spec.get("times")):
        a, b = series
        return (a.get("name") or "", b.get("name") or ""), list(zip(cats, a["values"], b["values"]))
    return (cats[0], cats[1]), [(s.get("name", ""), s["values"][0], s["values"][1]) for s in series]


def slope(spec, w, h, st):
    from . import charts as C
    times, items = slope_items(spec)
    items = [(str(nm), a, b) for nm, a, b in items if C._isnum(a) and C._isnum(b)]
    n = len(items)
    dec, unit = spec.get("decimals"), spec.get("unit", "")
    raw = spec.get("highlight")
    names = [i[0] for i in items]
    raw = [] if raw is None or raw is False else raw if isinstance(raw, (list, tuple)) else [raw]
    hl = {j for j in (C._at(q, names, n) for q in raw) if j is not None}
    if not hl and items:                                      # nothing named: the largest move carries the accent
        hl = {max(range(n), key=lambda j: abs(items[j][2] - items[j][1]))}
    acc, rest, ink_c, muted = st.c["accent"], st.c.get("accent2") or st.c["neutral"], st.c["ink"], st.c["muted"]
    soft = mix(rest, st.c["paper"] if not st.dark else st.c["card"], 0.35)
    head = st.t["small"] * 1.9
    px = max(14, min(st.t["small"], int((h - head - 10) / max(n, 1) / 1.32)))
    left = [f"{nm}  {fmt_num(a, dec, unit)}" for nm, a, _ in items]
    cut = w * (0.3 if w > 900 else 0.34)
    lw = min(max(text_width(t, px, True) for t in left) + 4, cut)
    left = [t if text_width(t, px, True) <= lw + 1 else None for t in left]
    diff = [fmt_num(round(b - a, 6), dec, "pt" if unit == "%" else "", sign=True) for _, a, b in items]
    right = [f"{fmt_num(b, dec, unit)}  {d}" for (_, _, b), d in zip(items, diff)]
    rw = min(max([text_width(t, px, True) for t in right] + [text_width(times[1], px, True)]) + 8, cut)
    x0, x1 = lw + 16, w - rw - 16
    lo, hi = min(min(a, b) for _, a, b in items), max(max(a, b) for _, a, b in items)
    pad = (hi - lo) * 0.04 or 1
    lo, hi = lo - pad, hi + pad
    top, ph = head + 6, h - head - 12
    y = lambda v: top + (hi - v) / (hi - lo) * ph                      # noqa: E731
    out, ink = [], _ink()
    for xx in (x0, x1):
        out.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{top:.1f}" y2="{top + ph:.1f}" stroke="{st.c["line"]}" stroke-width="2"/>')
    ink.text(0, 2, lw + 16, [times[0]], st.t["small"], muted, "right", True)
    ink.text(x1, 2, rw + 16, [times[1]], st.t["small"], muted, "left", True)
    sep = px * 1.32
    ly, ry = _spread([y(a) for _, a, _ in items], sep, top + sep / 2, top + ph - sep / 2), _spread([y(b) for _, _, b in items], sep, top + sep / 2, top + ph - sep / 2)
    for j in sorted(range(n), key=lambda j: j in hl):
        nm, a, b = items[j]
        col = acc if j in hl else soft
        out.append(f'<line x1="{x0:.1f}" y1="{y(a):.1f}" x2="{x1:.1f}" y2="{y(b):.1f}" stroke="{col}" stroke-width="{4 if j in hl else 2.5}"/>')
        for xx, v in ((x0, a), (x1, b)):
            out.append(f'<circle cx="{xx:.1f}" cy="{y(v):.1f}" r="6" fill="{col}"/>')
        for xa, ya, xb, yb in ((x0 - 7, y(a), x0 - 14, ly[j]), (x1 + 7, y(b), x1 + 14, ry[j])):
            if abs(ya - yb) > 3:                                 # the label had to move: a hair line back to its dot
                ink.line([(xa, ya), (xb, yb)], st.c["line"], 1.2)
        tc = acc if j in hl else ink_c
        val = fmt_num(a, dec, unit)
        if left[j] is not None:
            ink.text(0, ly[j] - px * 0.64, lw, [left[j]], px, tc, "right", j in hl)
        else:                                                    # a long name: cut to its room, the value stays whole
            ink.text(0, ly[j] - px * 0.64, lw, [_clip(nm, lw - text_width("  " + val, px, True) - 4, px, True) + "  " + val], px, tc, "right", j in hl)
        ink.text(x1 + 16, ry[j] - px * 0.64, rw, [right[j]], px, tc, "left", j in hl)
    native = _done({"series": [{"name": nm, "values": [a, b], "color": acc if j in hl else soft, "bold": j in hl} for j, (nm, a, b) in enumerate(items)],
                    "times": list(times)}, ink, w, h, (x0, top, x1 - x0, ph, lo, hi))
    native["frame"]["mid"] = True
    return "".join(out + ink.svg), native


def _clip(s, width, px, bold=False):
    s = str(s)
    if text_width(s, px, bold) <= width:
        return s
    while s and text_width(s + "...", px, bold) > width:
        s = s[:-1]
    return s.rstrip() + "..."


# ---------------------------------------------------------------- bullet (value against its target)

def bullet_series(spec):
    """(values, targets, value name, target name): values + targets, or 2 series [actual, target]."""
    s = spec.get("series") or []
    zh = _is_zh(spec)
    vals = s[0]["values"] if s else spec.get("values") or []
    aims = spec.get("targets") or (s[1]["values"] if len(s) > 1 else [])
    one = (s[0].get("name") if s else "") or spec.get("name") or ("实际" if zh else "Actual")
    two = spec.get("target_name") or (s[1].get("name") if len(s) > 1 else "") or ("目标" if zh else "Target")
    return list(vals), list(aims), one, two


def bullet(spec, w, h, st):
    from . import charts as C
    cats = [str(c) for c in C._labels(spec)]
    vals, aims, one, two = bullet_series(spec)
    n = max(len(cats), 1)
    dec, unit = spec.get("decimals"), spec.get("unit", "")
    less = bool(spec.get("lower_is_better"))
    hl = C._hl_set(spec, n)
    ink_c, muted = st.c["ink"], st.c["muted"]
    solid = st.c.get("accent2") or st.c["neutral"]
    met = [v is None or a is None or (v <= a if less else v >= a) for v, a in zip(vals, aims)]
    # the accent marks what the reader must look at: the named rows, else the ones that miss their target
    cols = [st.c["accent"] if (j in hl if hl else not met[j]) else solid for j in range(n)]
    head = st.t["small"] * 1.9
    row = (h - head) / n
    base = min(st.t["small"], max(14, int(row * 0.6)))
    lab_w = min(max(text_width(c, base) for c in cats) + 6, w * 0.3)
    px, lines = _fit_labels(cats, lab_w, base)
    gap_name = "差距" if _is_zh(spec) else "Gap"
    a_txt = [fmt_num(v, dec, unit) for v in vals]
    t_txt = [fmt_num(v, dec, unit) for v in aims]
    d_txt = ["" if v is None or a is None else fmt_num(round(v - a, 6), dec, "pt" if unit == "%" else "", sign=True) for v, a in zip(vals, aims)]
    colw = [max(text_width(t, px, True) * 1.1 for t in [nm] + tx) + 18 for nm, tx in ((one, a_txt), (two, t_txt), (gap_name, d_txt))]
    if sum(colw) > w * 0.42:                       # a narrow box keeps value and target, the gap shows in the bar
        colw = colw[:2]
    tw = sum(colw)
    x0, pw = lab_w + 14, w - lab_w - 14 - tw - 14
    top_v = max([v for v in list(vals) + list(aims) if v is not None] + [0]) or 1
    hi = spec.get("max") or (100 if unit == "%" and 60 <= top_v <= 100 else top_v * 1.04)
    x = lambda v: x0 + max(0.0, (v or 0)) / hi * pw                     # noqa: E731
    ink, out = _ink(), []
    light = mix(solid, st.c["paper"] if not st.dark else st.c["card"], 0.76)
    bh = min(row * 0.46, 34.0)
    q = px * 0.62
    ink.cells([(x0, head * 0.42 - q / 2, q, q)], solid)
    ink.text(x0 + q + 7, head * 0.42 - px * 0.64, text_width(one, px) + 8, [one], px, muted)
    tx = x0 + q + 7 + text_width(one, px) + 26
    ink.line([(tx, head * 0.42 - px * 0.5), (tx, head * 0.42 + px * 0.5)], ink_c, 4)
    ink.text(tx + 9, head * 0.42 - px * 0.64, text_width(two, px) + 8, [two], px, muted)
    cx = w - tw
    for nm, cw in zip((one, two, gap_name), colw):
        ink.text(cx, head * 0.42 - px * 0.64, cw, [nm], px, muted, "right", True)
        cx += cw
    for j in range(n):
        y0 = head + row * j
        cy = y0 + row / 2
        ink.line([(0, y0), (w, y0)], st.c["line"], 1)
        for k, ln in enumerate(lines[j]):
            out.append(_text(lab_w, cy + px * 0.35 + (k - (len(lines[j]) - 1) / 2) * px * 1.2, ln, px, ink_c, "end", 700 if j in hl else 400))
        v, a = vals[j], aims[j]
        if a is not None:
            out.append(f'<rect x="{x0:.1f}" y="{cy - bh / 2:.1f}" width="{x(a) - x0:.1f}" height="{bh:.1f}" fill="{light}"/>')
        if v is not None:
            out.append(f'<rect x="{x0:.1f}" y="{cy - bh / 2:.1f}" width="{x(v) - x0:.1f}" height="{bh:.1f}" fill="{cols[j]}"/>')
        if a is not None:
            ink.line([(x(a), cy - bh / 2 - 6), (x(a), cy + bh / 2 + 6)], ink_c, 4)
        cx = w - tw
        for t, cw, c, b in zip((a_txt[j], t_txt[j], d_txt[j]), colw, (cols[j] if cols[j] != solid else ink_c, muted, cols[j] if cols[j] != solid else ink_c), (True, False, True)):
            if t:
                ink.text(cx, cy - px * 0.64, cw, [t], px, c, "right", b, True)
            cx += cw
    native = _done({"series": [{"name": two, "values": aims, "color": light}, {"name": one, "values": vals, "color": solid, "point_colors": cols}],
                    "cat_lines": max(len(x) for x in lines), "px": px}, ink, w, h, (x0, head, pw, h - head, 0, hi))
    native["frame"]["gap"] = round(max(0.0, (row - bh) / bh * 100))
    return "".join(out + ink.svg), native


# ---------------------------------------------------------------- waffle (a share as 100 squares)

def waffle(spec, w, h, st):
    from . import charts as C
    cats = [str(c) for c in spec.get("categories", [])]
    vals = [max(0.0, float(v or 0)) for v in spec["series"][0]["values"]][:3]
    n = len(vals)
    dec, unit = spec.get("decimals"), spec.get("unit") or "%"
    ink_c, muted = st.c["ink"], st.c["muted"]
    ground = st.c["paper"] if not st.dark else st.c["card"]
    empty = mix(st.c["neutral"], ground, 0.8)
    split = spec.get("split")
    split = (n > 1 and sum(vals) > 100.5) if split is None else bool(split)
    cols = [st.c["accent"], st.c.get("accent2") or st.series(1), mix(st.c["accent"], ground, 0.55)]
    hl = C._hl_set(spec, n)
    if hl:
        cols = [st.c["accent"] if j in hl else (cols[1], mix(cols[1], ground, 0.5))[j % 2] for j in range(n)]
    notes = [str(x) for x in spec.get("notes") or [] if isinstance(x, (str, int, float))]
    ink = _ink()

    def grid(x, y, gw, gh, parts):
        """100 squares in gw x gh, in the row count that makes them largest, filled row by row; returns the size used."""
        best = max(((min(gw / (100 / r), gh / r), r) for r in (10, 5, 4)), key=lambda t: t[0])
        cell, rows = best
        ncol = 100 // rows
        gap = max(2.0, cell * 0.1)
        x += max(0.0, (gw - cell * ncol) / 2) if split else 0          # each share centred over its figure
        owner, at = [None] * 100, 0.0
        for v, c in parts:
            a, at = round(at), at + v
            for q in range(a, min(100, round(at))):
                owner[q] = c
        for c in [empty] + [c for _, c in parts]:
            ink.cells([(x + (q % ncol) * cell + gap / 2, y + (q // ncol) * cell + gap / 2, cell - gap, cell - gap)
                       for q in range(100) if (owner[q] or empty) == c], c)
        return cell * ncol, cell * rows
    big = min(54.0, max(26.0, h * 0.13))
    px = st.t["small"]
    if h > w * (0.55 if split and n > 1 else 0.85):               # a tall box
        if split and n > 1:                                      # a row for each share: its squares, then the figure
            rh = (h - 28 * (n - 1)) / n
            side = min(w * 0.36, 260.0)
            for j, v in enumerate(vals):
                c = cols[0] if not hl or j in hl else cols[j]
                y, room = j * (rh + 28), w - side - 24
                cell, nrow = max((min(room / (100 / r), rh / r), r) for r in (10, 5, 4))
                grid((room - cell * 100 / nrow) / -2 if cell * 100 / nrow < room else 0, y + max(0.0, (rh - cell * nrow) / 2), room, rh, [(v, c)])
                q, lab = _fit_labels([cats[j] if j < len(cats) else ""], side, st.t["h3"])
                x, y0 = w - side, y + (rh - big * 1.28 - len(lab[0]) * q * 1.28) / 2
                ink.text(x, y0, side, [fmt_num(v, dec, unit)], round(big), c if c == cols[0] else ink_c, "left", True, True)
                ink.text(x, y0 + big * 1.28, side, lab[0], q, ink_c, "left", True)
            return "".join(ink.svg), _done({"series": [{"name": spec["series"][0].get("name", ""), "values": vals}]}, ink, w, h)
        cw = (w - 20 * (n - 1)) / n
        q, labs = _fit_labels(cats[:n], cw - 20, px)
        foot = _fit_labels([notes[j] if j < len(notes) else "" for j in range(n)], cw - 20, q)[1]
        lh = big * 1.28 + max(len(a) + (len(b) if b[0] else 0) for a, b in zip(labs, foot)) * q * 1.28
        gw = min(w, h - lh - 24)
        top = max(0.0, (h - lh - 24 - gw) / 2)
        grid((w - gw) / 2, top, gw, gw, list(zip(vals, cols)))
        for j, v in enumerate(vals):
            x, y = j * (cw + 20), top + gw + 24
            ink.poly([(x, y + 4), (x + 6, y + 4), (x + 6, y + lh), (x, y + lh)], cols[j])
            ink.text(x + 18, y, cw - 18, [fmt_num(v, dec, unit)], round(big), cols[j] if j == 0 or j in hl else ink_c, "left", True, True)
            ink.text(x + 18, y + big * 1.28, cw - 18, labs[j], q, ink_c, "left", True)
            if foot[j][0]:
                ink.text(x + 18, y + (big + len(labs[j]) * q) * 1.28, cw - 18, foot[j], q, muted)
        return "".join(ink.svg), _done({"series": [{"name": spec["series"][0].get("name", ""), "values": vals}]}, ink, w, h)
    if split:
        cw = (w - 40 * (n - 1)) / n
        lh = big * 1.2 + px * 1.35 * 2 + 10
        cell, nrow = max((min(cw / (100 / r), (h - lh - 8) / r), r) for r in (10, 5, 4))
        top = max(0.0, (h - lh - 8 - cell * nrow) / 2)
        for j, v in enumerate(vals):
            x = j * (cw + 40)
            gw, gh = grid(x, top, cw, h - lh - 8, [(v, cols[0] if not hl or j in hl else cols[j])])
            q, lab = _fit_labels([cats[j] if j < len(cats) else ""], cw, px)
            y0 = min(h - lh, top + gh + 8)
            ink.text(x, y0, cw, [fmt_num(v, dec, unit)], round(big), cols[0] if not hl or j in hl else ink_c, "center", True, True)
            ink.text(x, y0 + big * 1.3, cw, lab[0], q, ink_c, "center", True)
    else:
        room = max(0.34, min(0.5, 420 / w)) if w / h < 4 else 0.3
        side = w * room
        gw, gh = grid(0, 0, w - side - 30, h, list(zip(vals, cols)))
        ox = 0.0
        x = gw + 34
        side = min(w - x, 620.0)
        ox = max(0.0, (w - x - side) / 2)                      # a wide box: the pair stands in the middle
        for m in ink.marks:
            for r in m["rects"]:
                r[0] = round(r[0] + ox, 1)
        ink.svg = [f'<rect x="{r[0]}" y="{r[1] + max(0.0, (h - gh) / 2):.1f}" width="{r[2]}" height="{r[3]}" fill="{m["fill"]}"/>' for m in ink.marks for r in m["rects"]]
        for m in ink.marks:
            for r in m["rects"]:
                r[1] = round(r[1] + max(0.0, (h - gh) / 2), 1)
        x += ox
        slot = min(h / n, 200.0)
        big = min(big, slot * 0.4)
        y0 = (h - slot * n) / 2
        q, labs = _fit_labels(cats[:n], side - 22, st.t["h3"] if slot > 150 else px)
        for j, v in enumerate(vals):
            note = _fit_labels([notes[j]], side - 22, q)[1][0] if j < len(notes) else []
            tall = big * 1.28 + (len(labs[j]) + len(note)) * q * 1.28
            y = y0 + slot * j + max(0.0, (slot - tall) / 2)
            ink.poly([(x, y + 4), (x + 6, y + 4), (x + 6, y + tall), (x, y + tall)], cols[j])
            ink.text(x + 20, y, side - 20, [fmt_num(v, dec, unit)], round(big), cols[j] if j == 0 or j in hl else ink_c, "left", True, True)
            ink.text(x + 20, y + big * 1.28, side - 20, labs[j], q, ink_c, "left", True)
            if note:
                ink.text(x + 20, y + big * 1.28 + len(labs[j]) * q * 1.28, side - 20, note, q, muted)
    return "".join(ink.svg), _done({"series": [{"name": spec["series"][0].get("name", ""), "values": vals}]}, ink, w, h)


# ---------------------------------------------------------------- sankey (what goes where)

def sankey_columns(flows) -> dict:
    """node -> column (0, 1, 2) by its longest way in; None when the flows run in a circle."""
    nodes = list(dict.fromkeys([str(f["from"]) for f in flows] + [str(f["to"]) for f in flows]))
    col = dict.fromkeys(nodes, 0)
    for _ in range(len(nodes) + 1):
        moved = False
        for f in flows:
            a, b = str(f["from"]), str(f["to"])
            if col[b] < col[a] + 1:
                col[b], moved = col[a] + 1, True
        if not moved:
            return col
    return None


def sankey(spec, w, h, st):
    from . import charts as C
    flows = [dict(f, **{"from": str(f["from"]), "to": str(f["to"])}) for f in spec["flows"] if (f.get("value") or 0) > 0]
    col = sankey_columns(flows)
    ncol = max(col.values()) + 1
    for nd in col:                                            # an end point stands in the last column
        if not any(f["from"] == nd for f in flows):
            col[nd] = ncol - 1
    into = {nd: sum(f["value"] for f in flows if f["to"] == nd) for nd in col}
    outof = {nd: sum(f["value"] for f in flows if f["from"] == nd) for nd in col}
    size = {nd: max(into[nd], outof[nd]) for nd in col}
    dec, unit = spec.get("decimals"), spec.get("unit", "")
    ink_c = st.c["ink"]
    ground = st.c["paper"] if not st.dark else st.c["card"]
    lanes = [[nd for nd in col if col[nd] == k] for k in range(ncol)]
    px = st.t["small"]
    most = max(len(c) for c in lanes)
    px = max(14, min(px, int((h / most) / 2.9)))
    text = {nd: (nd, fmt_num(size[nd], dec, unit)) for nd in col}
    want = lambda k: max(max(text_width(t, px, True) for t in text[nd]) for nd in lanes[k]) + 6         # noqa: E731
    lw, rw = min(want(0), w * 0.2), min(want(ncol - 1), w * 0.24)
    nw = 16.0
    xs = [lw + 12 + (w - lw - rw - 24 - nw) * k / (ncol - 1) for k in range(ncol)]
    gap = max(10.0, px * 0.7)
    tot = max(sum(size[nd] for nd in c) for c in lanes)
    k_ = min((h - gap * (len(c) - 1)) / max(sum(size[nd] for nd in c), 1e-9) for c in lanes)
    k_ = min(k_, h * 0.92 / tot) if tot else 1
    ys: dict = {}

    def place(c):
        total = sum(size[nd] for nd in c) * k_
        g = (h - total) / max(len(c) - 1, 1) if len(c) > 1 else 0
        g = min(g, max(px * 3.2, h * 0.12))
        y = (h - total - g * (len(c) - 1)) / 2
        for nd in c:
            ys[nd] = y
            y += size[nd] * k_ + g
    place(lanes[0])
    for k in range(1, ncol):                                  # each column in the order its flows arrive
        def mid(nd):
            f = [(ys[f["from"]] + size[f["from"]] * k_ / 2, f["value"]) for f in flows if f["to"] == nd]
            return sum(a * b for a, b in f) / max(sum(b for _, b in f), 1e-9)
        lanes[k].sort(key=mid)
        place(lanes[k])
    raw = spec.get("highlight")
    raw = [] if raw is None or raw is False else raw if isinstance(raw, (list, tuple)) else [raw]
    hot_n, hot_f = {str(x) for x in raw if isinstance(x, str)}, {int(x) for x in raw if isinstance(x, (int, float)) and not isinstance(x, bool)}
    slate = st.c.get("accent2") or st.c["neutral"]
    tint = [st.c["accent"], slate, mix(st.c["accent"], ground, 0.45), mix(st.c["neutral"], ground, 0.35), ink_c, mix(slate, ground, 0.4)]
    node_c = {}
    for nd in col:
        first = lanes[0].index(nd) if col[nd] == 0 else None
        node_c[nd] = (st.c["accent"] if nd in hot_n else slate) if raw else (tint[first % len(tint)] if first is not None else slate)
    ink = _ink()
    off_out, off_in = dict.fromkeys(col, 0.0), dict.fromkeys(col, 0.0)
    span = {}
    for i in sorted(range(len(flows)), key=lambda i: ys[flows[i]["to"]]):
        f = flows[i]
        span[i] = [ys[f["from"]] + off_out[f["from"]]]
        off_out[f["from"]] += f["value"] * k_
    for i in sorted(range(len(flows)), key=lambda i: ys[flows[i]["from"]]):
        f = flows[i]
        span[i].append(ys[f["to"]] + off_in[f["to"]])
        off_in[f["to"]] += f["value"] * k_
    ease = lambda t: t * t * (3 - 2 * t)                       # noqa: E731
    for i, f in enumerate(flows):
        a, b = span[i]
        x0, x1, t = xs[col[f["from"]]] + nw, xs[col[f["to"]]], f["value"] * k_
        hot = i in hot_f or f["from"] in hot_n or f["to"] in hot_n
        c = (st.c["accent"] if hot else slate) if raw else node_c[f["from"]]
        up = [(x0 + (x1 - x0) * q / 20, a + (b - a) * ease(q / 20)) for q in range(21)]
        ink.poly(up + [(x, y + t) for x, y in reversed(up)], c, 0.34 if (hot or not raw) else 0.16)
    for k, c in enumerate(lanes):
        for nd in c:
            ink.poly([(xs[k], ys[nd]), (xs[k] + nw, ys[nd]), (xs[k] + nw, ys[nd] + size[nd] * k_), (xs[k], ys[nd] + size[nd] * k_)], node_c[nd])
    for k, c in enumerate(lanes):
        room = lw if k == 0 else rw if k == ncol - 1 else (xs[k + 1] - xs[k]) * 0.42
        labs = {nd: C._wrap(nd, room, px, 2) for nd in c}
        tall = {nd: (len(labs[nd]) + 1) * px * 1.28 for nd in c}
        mids = _spread([ys[nd] + size[nd] * k_ / 2 for nd in c], max(tall.values()) + 2, max(tall.values()) / 2, h - max(tall.values()) / 2)
        for nd, my in zip(c, mids):
            y0 = my - tall[nd] / 2
            x, al = (0, "right") if k == 0 else (xs[k] + nw + 10, "left")
            ink.text(x, y0, room, labs[nd], px, ink_c, al, True)
            ink.text(x, y0 + len(labs[nd]) * px * 1.28, room, [text[nd][1]], px, st.c["muted"], al, False, True)
    return "".join(ink.svg), _done({"series": [], "flows": flows}, ink, w, h)


DRAW = {"radar": radar, "gantt": gantt, "tornado": tornado, "lollipop": lollipop, "slope": slope, "bullet": bullet,
        "waffle": waffle, "sankey": sankey}
DRAWN = ("waffle", "sankey")           # no PowerPoint chart type: native shapes only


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
    if k == "sankey":
        return _check_sankey(b, p)
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)            # noqa: E731
    if k == "bullet":
        s = [x for x in b.get("series") or [] if isinstance(x, dict)]
        vals, aims = (s[0].get("values") if s else b.get("values")), b.get("targets") or (s[1].get("values") if len(s) > 1 else None)
        if not (isinstance(vals, list) and isinstance(aims, list) and cats and len(vals) == len(aims) == len(cats)):
            return [f"{p}: a bullet needs categories plus 'values' and 'targets' lists of the same length (or 2 series: actual, target)"]
        if any(v is not None and (not num(v) or v < 0) for v in vals + aims):
            return [f"{p}: bullet values and targets must be numbers, zero or more"]
        return [] if len(cats) <= 14 else [f"{p}: a bullet shows at most 14 categories"]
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
    if k in ("lollipop", "waffle") and len(series) != 1:
        errs.append(f"{p}: a {k} needs exactly 1 series")
    if k == "lollipop" and not 2 <= len(cats) <= 20:
        errs.append(f"{p}: a lollipop needs 2 to 20 categories")
    if k == "waffle":
        if not 1 <= len(cats) <= 3:
            errs.append(f"{p}: a waffle needs 1 to 3 categories (shares of 100)")
        if any(not num(v) or not 0 <= v <= 100 for s in series for v in s.get("values", [])):
            errs.append(f"{p}: waffle values are shares, 0 to 100")
    if k == "slope" and not errs:
        if not (len(series) == 2 and len(cats) >= 2 or len(cats) == 2 and len(series) >= 1):
            errs.append(f"{p}: a slope needs 2 series (before, after) over the items, or 2 categories (the two times) with a series per item")
        elif any(not num(v) for s in series for v in s.get("values", [])):
            errs.append(f"{p}: slope values must be numbers")
        elif max(len(cats), len(series)) > 16:
            errs.append(f"{p}: a slope shows at most 16 items")
    if k in ("stacked100",) and len(series) < 2:
        errs.append(f"{p}: a stacked100 needs at least 2 series")
    if k == "pareto" and len(series) != 1:
        errs.append(f"{p}: a pareto needs exactly 1 series")
    if k in ("stacked100", "pareto") and any(isinstance(v, (int, float)) and v < 0 for s in series for v in s.get("values", [])):
        errs.append(f"{p}: {k} values must be zero or more")
    return errs


def _check_sankey(b, p) -> list:
    flows = b.get("flows")
    if not isinstance(flows, list) or not 2 <= len(flows) <= 30:
        return [f"{p}.flows: a sankey needs 2 to 30 flows [{{from, to, value}}]"]
    errs = []
    for i, f in enumerate(flows):
        if not isinstance(f, dict) or not str(f.get("from") or "").strip() or not str(f.get("to") or "").strip():
            errs.append(f"{p}.flows[{i}]: needs 'from' and 'to' names")
        elif not isinstance(f.get("value"), (int, float)) or isinstance(f.get("value"), bool) or f["value"] <= 0:
            errs.append(f"{p}.flows[{i}].value: must be a number above zero")
        elif str(f["from"]) == str(f["to"]):
            errs.append(f"{p}.flows[{i}]: 'from' and 'to' are the same node")
    if errs:
        return errs
    col = sankey_columns(flows)
    if col is None:
        return [f"{p}.flows: the flows run in a circle; a sankey goes one way"]
    if max(col.values()) > 2:
        return [f"{p}.flows: {max(col.values()) + 1} columns deep, a sankey shows 2 or 3"]
    most = max(sum(1 for c in col.values() if c == k) for k in range(3))
    return [f"{p}.flows: {most} nodes in one column, at most 10"] if most > 10 else []
