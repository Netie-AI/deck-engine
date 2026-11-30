"""SVG charts sized to an exact box. Each chart also carries its data (data-chart) so the
PPTX exporter can rebuild it as a native, editable PowerPoint chart."""
from __future__ import annotations

import math

from .util import attr_json, esc, fmt_num, nice_ticks, text_width, mix

KINDS = ("column", "stacked", "hbar", "line", "area", "combo", "waterfall", "donut", "scatter", "bubble")
# Point charts take "points": [{"label", "x", "y", "size"?}] instead of categories and values.
POINT_KINDS = ("scatter", "bubble")


def _wrap(label: str, max_w: float, px: float, max_lines=2) -> list[str]:
    label = str(label)
    if text_width(label, px) <= max_w:
        return [label]
    words = label.split(" ") if " " in label else list(label)
    joiner = " " if " " in label else ""
    lines, cur = [], ""
    for w in words:
        trial = (cur + joiner + w) if cur else w
        if text_width(trial, px) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip() + "..."
    return lines


def _text(x, y, s, px, fill, anchor="middle", weight=400, family="var(--f-body)", extra=""):
    px = max(14, px)  # governance floor: nothing on a 1920 slide below 14px
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{px}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" style="font-family:{family}" {extra}>{esc(s)}</text>')


def _series_colors(spec, st):
    out = []
    for i, s in enumerate(spec["series"]):
        out.append(s.get("color") or st.series(i))
    return out


def _legend(spec, colors, st, x, y, w):
    items = []
    cx = x
    px = st.t["small"] - 1
    for s, col in zip(spec["series"], colors):
        name = s.get("name", "")
        if not name:
            continue
        is_line = s.get("type") == "line" or spec["chart"] in ("line",)
        mark = (f'<rect x="{cx:.1f}" y="{y - px * 0.45:.1f}" width="22" height="4" rx="2" fill="{col}"/>' if is_line
                else f'<rect x="{cx:.1f}" y="{y - px * 0.7:.1f}" width="{px * 0.75:.1f}" height="{px * 0.75:.1f}" rx="2" fill="{col}"/>')
        items.append(mark)
        tx = cx + (28 if is_line else px * 0.75 + 7)
        items.append(_text(tx, y, name, px, st.c["muted"], "start"))
        cx = tx + text_width(name, px) + 22
        if cx > x + w:
            break
    return "".join(items)


def render(spec: dict, w: float, h: float, st, chart_id="") -> str:
    kind = spec.get("chart", "column")
    if kind not in KINDS:
        raise ValueError(f"chart kind '{kind}' not in {KINDS}")
    spec = dict(spec)
    spec.setdefault("series", [])
    if "values" in spec and not spec["series"]:
        spec["series"] = [{"name": spec.get("name", ""), "values": spec["values"]}]
    fn = {"column": _bars, "stacked": _bars, "hbar": _hbar, "line": _line, "area": _line,
          "combo": _bars, "waterfall": _waterfall, "donut": _donut, "scatter": _points, "bubble": _points}[kind]
    svg, native = fn(spec, w, h, st)
    native.update({"chart": kind, "unit": spec.get("unit", ""), "decimals": spec.get("decimals"),
                   "labels": spec.get("labels", True), "categories": spec.get("categories", [])})
    return (f'<div class="chart" data-x="chart" data-id="{esc(chart_id)}" data-chart="{attr_json(native)}" '
            f'style="width:{w:.0f}px;height:{h:.0f}px">'
            f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{svg}</svg></div>')


# ---------------------------------------------------------------- column / stacked / combo

def _bars(spec, w, h, st):
    cats = spec.get("categories", [])
    series = spec["series"]
    kind = spec["chart"]
    colors = _series_colors(spec, st)
    px = st.t["small"] - 1
    vpx = st.t["small"]
    unit = spec.get("unit", "")
    dec = spec.get("decimals")
    bar_series = [i for i, s in enumerate(series) if s.get("type", "column") != "line"]
    line_series = [i for i, s in enumerate(series) if s.get("type") == "line"]
    if kind != "combo":
        bar_series, line_series = list(range(len(series))), []
    show_legend = spec.get("legend", len(series) > 1 or kind == "combo")
    top = 10 + (px + 16 if show_legend else 0) + (vpx + 8 if spec.get("labels", True) else 4)
    n = max(len(cats), 1)
    left = 8
    right = 8
    axis = spec.get("axis", False)
    stacked = kind == "stacked"
    if stacked:
        tot = [sum((series[i]["values"][j] or 0) for i in bar_series) for j in range(n)]
        vmax = max(tot + [0])
        vmin = min(0, min((series[i]["values"][j] or 0) for i in bar_series for j in range(n)))
    else:
        vals = [v for i in bar_series for v in series[i]["values"] if v is not None]
        vmax, vmin = max(vals + [0]), min(vals + [0])
    if spec.get("y_max") is not None:
        vmax = spec["y_max"]
    ticks, _ = nice_ticks(vmin, vmax * 1.0 if vmax else 1, 4)
    if axis:
        left = max(text_width(fmt_num(ticks[-1], dec), px) + 14, 36)
    if line_series:
        right = max(text_width(fmt_num(max(v for i in line_series for v in series[i]["values"]), 1) + (series[line_series[0]].get("unit", "")), px) + 16, 40)
    band = (w - left - right) / n
    label_lines = max(len(_wrap(c, band - 6, px)) for c in cats) if cats else 1
    bottom = 12 + label_lines * (px + 4)
    ph = h - top - bottom
    lo, hi = ticks[0], ticks[-1]
    if hi == lo:
        hi = lo + 1

    def y(v):
        return top + ph * (1 - (v - lo) / (hi - lo))

    out = []
    # gridlines
    if axis:
        for tv in ticks:
            yy = y(tv)
            out.append(f'<line x1="{left}" x2="{w - right}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
            out.append(_text(left - 8, yy + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end"))
    # bars
    hl = set(spec.get("highlight", []) or [])
    nb = 1 if stacked else max(len(bar_series), 1)
    gw = band * (0.62 if nb == 1 else 0.78)
    bw = gw / nb
    native_series = []
    for k, i in enumerate(bar_series):
        s = series[i]
        col = colors[i]
        pcols = []
        for j, v in enumerate(s["values"]):
            if v is None:
                pcols.append(None)
                continue
            if stacked:
                base = sum((series[q]["values"][j] or 0) for q in bar_series[:k])
                y0, y1 = y(base), y(base + v)
                x0 = left + band * j + (band - gw) / 2
                bwid = gw
            else:
                y0, y1 = y(0), y(v)
                x0 = left + band * j + (band - gw) / 2 + bw * k
                bwid = bw - (3 if nb > 1 else 0)
            c = col
            if hl and len(bar_series) == 1:
                c = st.c["accent"] if j in hl else st.c["neutral"]
            pcols.append(c)
            yt, hh = min(y0, y1), abs(y1 - y0)
            out.append(f'<rect x="{x0:.1f}" y="{yt:.1f}" width="{bwid:.1f}" height="{max(hh, 1):.1f}" fill="{c}" rx="1.5"/>')
            if spec.get("labels", True):
                lab = fmt_num(v, dec)
                if stacked:
                    if hh > vpx + 6:
                        out.append(_text(x0 + bwid / 2, yt + hh / 2 + vpx * 0.35, lab, vpx - 2,
                                         "#FFFFFF" if k == 0 or st.dark else st.c["ink"], weight=600))
                else:
                    ly = (yt - 7) if v >= 0 else (yt + hh + vpx + 2)
                    out.append(_text(x0 + bwid / 2, ly, lab, vpx if nb == 1 else vpx - 2,
                                     st.c["accent"] if (hl and j in hl) else st.c["ink"], weight=600))
        native_series.append({"name": s.get("name", ""), "values": s["values"], "color": col,
                              "point_colors": pcols if hl else None, "type": "column"})
    if stacked and spec.get("labels", True) and spec.get("totals", True):
        for j in range(n):
            t = sum((series[i]["values"][j] or 0) for i in bar_series)
            out.append(_text(left + band * j + band / 2, y(t) - 8, fmt_num(t, dec), vpx, st.c["ink"], weight=700))
    # line overlay on secondary axis
    for i in line_series:
        s = series[i]
        vals = [v for v in s["values"] if v is not None]
        l_lo, l_hi = min(vals + [0]), max(vals)
        l_ticks, _ = nice_ticks(l_lo, l_hi * 1.15, 4)
        a, b = l_ticks[0], l_ticks[-1]

        def y2(v):
            return top + ph * (1 - (v - a) / ((b - a) or 1))
        pts = [(left + band * j + band / 2, y2(v)) for j, v in enumerate(s["values"]) if v is not None]
        out.append(f'<polyline points="{" ".join(f"{x:.1f},{yy:.1f}" for x, yy in pts)}" fill="none" stroke="{colors[i]}" stroke-width="3" stroke-linejoin="round"/>')
        for (x, yy), v in zip(pts, vals):
            out.append(f'<circle cx="{x:.1f}" cy="{yy:.1f}" r="4.5" fill="{st.c["paper"] if not st.dark else st.c["card"]}" stroke="{colors[i]}" stroke-width="2.5"/>')
            if spec.get("line_labels", True):
                out.append(_text(x, yy - 11, fmt_num(v, 1) + s.get("unit", ""), px - 1, colors[i], weight=600))
        native_series.append({"name": s.get("name", ""), "values": s["values"], "color": colors[i], "type": "line", "axis": "y2"})
    # baseline + categories
    out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="{st.c["muted"] if not st.dark else st.c["line"]}" stroke-width="1.2"/>')
    for j, cat in enumerate(cats):
        for li, ln in enumerate(_wrap(cat, band - 6, px)):
            out.append(_text(left + band * j + band / 2, h - bottom + 8 + px + li * (px + 4), ln, px,
                             st.c["accent"] if (hl and j in hl and spec.get("label_highlight", True)) else st.c["muted"]))
    if show_legend:
        out.append(_legend(spec, colors, st, left, 10 + px, w - left))
    return "".join(out), {"series": native_series, "stacked": stacked, "highlight": sorted(hl)}


# ---------------------------------------------------------------- horizontal bars

def _hbar(spec, w, h, st):
    cats = spec.get("categories", [])
    s = spec["series"][0]
    vals = s["values"]
    px = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    n = max(len(cats), 1)
    lab_w = min(max(text_width(c, px) for c in cats) + 18, w * 0.34) if cats else 0
    val_w = max(text_width(fmt_num(v, dec, unit, sign=spec.get("sign", False)), px) for v in vals) + 14
    vmin, vmax = min(vals + [0]), max(vals + [0])
    span = (vmax - vmin) or 1
    x0 = lab_w
    plot_w = w - lab_w - val_w - (val_w if vmin < 0 else 0)
    if vmin < 0:
        x0 = lab_w + val_w
    zx = x0 + plot_w * (-vmin / span)
    rowh = h / n
    bh = min(rowh * 0.58, 30)
    hl = set(spec.get("highlight", []) or [])
    out = []
    pcols = []
    for j, (cat, v) in enumerate(zip(cats, vals)):
        cy = rowh * j + rowh / 2
        col = s.get("color") or st.series(0)
        if v < 0:
            col = st.c["bad"]
        elif hl:
            col = st.c["accent"] if j in hl else st.c["neutral"]
        pcols.append(col)
        bwid = plot_w * abs(v) / span
        bx = zx if v >= 0 else zx - bwid
        out.append(_text(lab_w - 14, cy + px * 0.35, cat, px, st.c["ink"], "end"))
        out.append(f'<rect x="{bx:.1f}" y="{cy - bh / 2:.1f}" width="{max(bwid, 1):.1f}" height="{bh:.1f}" fill="{col}" rx="1.5"/>')
        lab = fmt_num(v, dec, unit, sign=spec.get("sign", False))
        if v >= 0:
            out.append(_text(bx + bwid + 8, cy + px * 0.35, lab, px, st.c["ink"], "start", 600))
        else:
            out.append(_text(bx - 8, cy + px * 0.35, lab, px, st.c["bad"], "end", 600))
    out.append(f'<line x1="{zx:.1f}" x2="{zx:.1f}" y1="0" y2="{h}" stroke="{st.c["line"]}" stroke-width="1"/>')
    native = {"series": [{"name": s.get("name", ""), "values": vals, "color": s.get("color") or st.series(0), "point_colors": pcols}]}
    return "".join(out), native


# ---------------------------------------------------------------- line / area

def _line(spec, w, h, st):
    cats = spec.get("categories", [])
    series = spec["series"]
    colors = _series_colors(spec, st)
    px = st.t["small"] - 1
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    show_legend = spec.get("legend", len(series) > 1)
    end_labels = spec.get("end_labels", True)
    top = 12 + (px + 18 if show_legend else 0)
    vals = [v for s in series for v in s["values"] if v is not None]
    lo = spec.get("y_min", min(vals) if spec.get("chart") == "line" and min(vals) > 0 and spec.get("zero") is False else min(vals + [0]))
    hi = spec.get("y_max", max(vals + ([spec["target"]] if isinstance(spec.get("target"), (int, float)) else [])))
    ticks, _ = nice_ticks(lo, hi, 4)
    left = max(text_width(fmt_num(ticks[-1], dec), px) + 16, 34)
    right = 16 + (max(text_width(fmt_num(s["values"][-1], dec) + unit, px + 1) for s in series) + 14 if end_labels else 0)
    n = max(len(cats), 1)
    step = max(1, math.ceil(n / max(1, (w - left - right) / 70)))
    bottom = px + 18
    ph = h - top - bottom
    pw = w - left - right
    a, b = ticks[0], ticks[-1]

    def X(j):
        return left + (pw * j / (n - 1) if n > 1 else pw / 2)

    def Y(v):
        return top + ph * (1 - (v - a) / ((b - a) or 1))
    out = []
    for tv in ticks:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{st.c["line"]}" stroke-width="1" {"stroke-dasharray=\"3 5\"" if tv != a else ""}/>')
        out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end"))
    if spec.get("target") is not None:
        ty = Y(spec["target"])
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{ty:.1f}" y2="{ty:.1f}" stroke="{st.c["warn"]}" stroke-width="2" stroke-dasharray="8 6"/>')
        out.append(_text(w - right - 4, ty - 8, spec.get("target_label", "Target"), px, st.c["warn"], "end", 600))
    for i, s in enumerate(series):
        pts = [(X(j), Y(v)) for j, v in enumerate(s["values"]) if v is not None]
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        if spec["chart"] == "area" or s.get("fill"):
            poly = f"{pts[0][0]:.1f},{Y(a):.1f} {d} {pts[-1][0]:.1f},{Y(a):.1f}"
            out.append(f'<polygon points="{poly}" fill="{colors[i]}" fill-opacity="{0.28 if st.dark else 0.14}"/>')
        out.append(f'<polyline points="{d}" fill="none" stroke="{colors[i]}" stroke-width="{3.5 if i == 0 else 2.5}" stroke-linejoin="round" stroke-linecap="round"/>')
        lx, ly = pts[-1]
        out.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="5.5" fill="{colors[i]}"/>')
        if end_labels:
            out.append(_text(lx + 12, ly + px * 0.4, fmt_num(s["values"][-1], dec) + unit, px + 1, colors[i], "start", 700))
    for j, cat in enumerate(cats):
        if j % step == 0 or j == n - 1:
            out.append(_text(X(j), h - 6, cat, px, st.c["muted"]))
    if show_legend:
        out.append(_legend(spec, colors, st, left, 12 + px, w - left))
    native = {"series": [{"name": s.get("name", ""), "values": s["values"], "color": colors[i]} for i, s in enumerate(series)],
              "area": spec["chart"] == "area"}
    return "".join(out), native


# ---------------------------------------------------------------- waterfall

def _waterfall(spec, w, h, st):
    cats = spec.get("categories", [])
    vals = spec["series"][0]["values"] if spec["series"] else spec.get("values", [])
    totals = set(spec.get("totals", [0, len(vals) - 1]))
    px = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    n = len(vals)
    run, bars = 0.0, []
    for j, v in enumerate(vals):
        if j in totals:
            bars.append((0, v, "total"))
            run = v
        else:
            bars.append((run, run + v, "up" if v >= 0 else "down"))
            run += v
    lo = min(min(a, b) for a, b, _ in bars)
    hi = max(max(a, b) for a, b, _ in bars)
    lo = min(lo, 0)
    top = px + 22
    band = w / n
    label_lines = max(len(_wrap(c, band - 8, px - 1)) for c in cats) if cats else 1
    bottom = 14 + label_lines * (px + 3)
    ph = h - top - bottom

    def Y(v):
        return top + ph * (1 - (v - lo) / ((hi - lo) or 1))
    out = []
    colors = {"total": spec.get("total_color") or st.c["ink"] if not st.dark else st.c["accent2"],
              "up": spec.get("up_color") or st.c["accent"], "down": spec.get("down_color") or st.c["neutral"]}
    bw = band * 0.58
    pcols = []
    for j, (a, b, kind) in enumerate(bars):
        x = band * j + (band - bw) / 2
        yt, hh = min(Y(a), Y(b)), abs(Y(a) - Y(b))
        col = colors[kind]
        pcols.append(col)
        out.append(f'<rect x="{x:.1f}" y="{yt:.1f}" width="{bw:.1f}" height="{max(hh, 1.5):.1f}" fill="{col}"/>')
        v = vals[j]
        lab = fmt_num(v, dec, unit) if kind == "total" else fmt_num(v, dec, unit, sign=True)
        out.append(_text(x + bw / 2, yt - 9, lab, px + 1, st.c["ink"], weight=700))
        if j < n - 1:
            nxt = b if kind != "total" else v
            out.append(f'<line x1="{x + bw:.1f}" x2="{x + band:.1f}" y1="{Y(nxt):.1f}" y2="{Y(nxt):.1f}" stroke="{st.c["muted"]}" stroke-width="1" stroke-dasharray="3 3"/>')
    out.append(f'<line x1="0" x2="{w}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="{st.c["muted"]}" stroke-width="1.2"/>')
    for j, cat in enumerate(cats):
        for li, ln in enumerate(_wrap(cat, band - 8, px - 1)):
            out.append(_text(band * j + band / 2, h - bottom + 10 + px + li * (px + 3), ln, px - 1, st.c["muted"]))
    native = {"series": [{"name": spec["series"][0].get("name", "") if spec["series"] else "", "values": vals, "color": colors["up"], "point_colors": pcols}],
              "totals": sorted(totals), "waterfall_colors": colors}
    return "".join(out), native


# ---------------------------------------------------------------- donut

def _donut(spec, w, h, st):
    cats = spec.get("categories", [])
    vals = spec["series"][0]["values"]
    colors = [st.series(i) for i in range(len(vals))]
    tot = sum(vals) or 1
    px = st.t["small"]
    r = min(h / 2 - 6, w * 0.24)
    # Legend sits next to the ring, sized to its labels; ring and legend are centred together
    # so a wide box does not leave the shares a slide-width away from their names.
    name_w = max((sum(px if ord(ch) > 0x2E80 else px * 0.6 for ch in str(c)) for c in cats), default=0)
    leg_w = px * 0.8 + 10 + name_w + 24 + px * 2.6
    off = max(0.0, (w - (2 * r + 6 + 30 + leg_w)) / 2)
    cx, cy = off + r + 6, h / 2
    ir = r * 0.62
    out, ang = [], -math.pi / 2
    for v, col in zip(vals, colors):
        a2 = ang + 2 * math.pi * v / tot
        large = 1 if a2 - ang > math.pi else 0
        p = [(cx + r * math.cos(ang), cy + r * math.sin(ang)), (cx + r * math.cos(a2), cy + r * math.sin(a2)),
             (cx + ir * math.cos(a2), cy + ir * math.sin(a2)), (cx + ir * math.cos(ang), cy + ir * math.sin(ang))]
        out.append(f'<path d="M{p[0][0]:.1f},{p[0][1]:.1f} A{r:.1f},{r:.1f} 0 {large} 1 {p[1][0]:.1f},{p[1][1]:.1f} '
                   f'L{p[2][0]:.1f},{p[2][1]:.1f} A{ir:.1f},{ir:.1f} 0 {large} 0 {p[3][0]:.1f},{p[3][1]:.1f} Z" fill="{col}" stroke="{st.c["paper"]}" stroke-width="2"/>')
        ang = a2
    if spec.get("center"):
        out.append(_text(cx, cy + 4, spec["center"], st.t["h3"] + 6, st.c["ink"], weight=700, family="var(--f-num)"))
        if spec.get("center_label"):
            out.append(_text(cx, cy + 4 + px + 6, spec["center_label"], px - 1, st.c["muted"]))
    lx = cx + r + 30
    rowh = min(px * 2.1, (h - 10) / max(len(vals), 1))
    y0 = cy - rowh * len(vals) / 2 + rowh / 2
    for i, (c, v) in enumerate(zip(cats, vals)):
        yy = y0 + rowh * i
        out.append(f'<rect x="{lx:.1f}" y="{yy - px * 0.55:.1f}" width="{px * 0.8:.1f}" height="{px * 0.8:.1f}" rx="2" fill="{colors[i]}"/>')
        out.append(_text(lx + px * 0.8 + 10, yy + px * 0.3, c, px, st.c["ink"], "start"))
        out.append(_text(min(w - 4, lx + leg_w), yy + px * 0.3, f"{v / tot * 100:.0f}%", px, st.c["ink"], "end", 700))
    native = {"series": [{"name": spec["series"][0].get("name", ""), "values": vals, "point_colors": colors}]}
    return "".join(out), native


# ---------------------------------------------------------------- scatter / bubble

def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def quadrant_split(spec, xs, ys):
    """Where the quadrant lines cross: the spec's numbers, else the mean of the points."""
    q = spec.get("quadrants")
    if not q or not xs:
        return None
    q = q if isinstance(q, dict) else {}
    qx = q["x"] if _isnum(q.get("x")) else sum(xs) / len(xs)
    qy = q["y"] if _isnum(q.get("y")) else sum(ys) / len(ys)
    return qx, qy


def point_frame(spec, w, h, st):
    """Plot box and value ranges shared by the SVG and the native PPTX chart, so both agree."""
    pts = [p for p in spec.get("points", []) if isinstance(p, dict) and _isnum(p.get("x")) and _isnum(p.get("y"))]
    px = st.t["small"] - 1
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    split = quadrant_split(spec, xs, ys)
    # A bubble's axes usually do not start at zero; a scatter of shares and rates usually does.
    zero = spec.get("zero", spec.get("chart") != "bubble")

    def span(vals, extra):
        vals = vals + extra or [0, 1]
        lo, hi = min(vals), max(vals)
        if zero:
            return min(lo, 0), max(hi, 0) or 1
        pad = (hi - lo) * 0.1 or abs(hi) * 0.1 or 1
        return lo - pad, hi + pad
    xt, _ = nice_ticks(*span(xs, [split[0]] if split else []), 4)
    yt, _ = nice_ticks(*span(ys, [split[1]] if split else []), 4)
    ydec = spec.get("y_decimals", spec.get("decimals"))
    top = 14 + (px + 14 if spec.get("y_label") else 0)
    bottom = px + 20 + (px + 12 if spec.get("x_label") else 0)
    left = max(text_width(fmt_num(yt[-1], ydec), px) + 18, 40)
    right = 28
    return {"pts": pts, "xt": xt, "yt": yt, "split": split, "px": px,
            "box": (left, top, w - left - right, h - top - bottom)}


def _points(spec, w, h, st):
    f = point_frame(spec, w, h, st)
    pts, xt, yt, px = f["pts"], f["xt"], f["yt"], f["px"]
    left, top, pw, ph = f["box"]
    bubble = spec.get("chart") == "bubble"
    xdec = spec.get("x_decimals", spec.get("decimals"))
    ydec = spec.get("y_decimals", spec.get("decimals"))

    def X(v):
        return left + pw * (v - xt[0]) / ((xt[-1] - xt[0]) or 1)

    def Y(v):
        return top + ph * (1 - (v - yt[0]) / ((yt[-1] - yt[0]) or 1))
    out = []
    for tv in yt:
        out.append(f'<line x1="{left}" x2="{left + pw:.1f}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{st.c["line"]}" stroke-width="1" {"stroke-dasharray=\"3 5\"" if tv != yt[0] else ""}/>')
        out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, ydec), px, st.c["muted"], "end"))
    for tv in xt:
        out.append(_text(X(tv), top + ph + px + 10, fmt_num(tv, xdec), px, st.c["muted"]))
    out.append(f'<line x1="{left}" x2="{left}" y1="{top}" y2="{top + ph:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
    if spec.get("y_label"):
        out.append(_text(left - 10, top - 14, spec["y_label"], px, st.c["muted"], "start", 600))
    if spec.get("x_label"):
        out.append(_text(left + pw, top + ph + 2 * px + 22, spec["x_label"], px, st.c["muted"], "end", 600))
    names = []
    if f["split"]:
        qx, qy = f["split"]
        out.append(f'<line x1="{X(qx):.1f}" x2="{X(qx):.1f}" y1="{top}" y2="{top + ph:.1f}" stroke="{st.c["muted"]}" stroke-width="1.5" stroke-dasharray="8 6"/>')
        out.append(f'<line x1="{left}" x2="{left + pw:.1f}" y1="{Y(qy):.1f}" y2="{Y(qy):.1f}" stroke="{st.c["muted"]}" stroke-width="1.5" stroke-dasharray="8 6"/>')
        q = spec.get("quadrants") if isinstance(spec.get("quadrants"), dict) else {}
        names = [str(n) for n in (q.get("names") or [])][:4]
        spots = ((left + 10, top + px + 6, "start"), (left + pw - 10, top + px + 6, "end"),
                 (left + 10, top + ph - 10, "start"), (left + pw - 10, top + ph - 10, "end"))
        for name, (tx, ty, anchor) in zip(names, spots):
            out.append(_text(tx, ty, name, px, st.c["muted"], anchor, 700))
    hl = set(spec.get("highlight", []) or [])
    sizes = [p.get("size") for p in pts if _isnum(p.get("size")) and p.get("size") > 0]
    smax = max(sizes) if sizes else 1
    rmax = max(14.0, min(pw, ph) * 0.085)
    native_pts = []
    for j, p in enumerate(pts):
        col = p.get("color") or ((st.c["accent"] if j in hl else st.c["neutral"]) if hl else st.series(0))
        r = 9.0
        if bubble:
            size = p.get("size") if _isnum(p.get("size")) and p.get("size") > 0 else smax * 0.2
            r = max(7.0, rmax * math.sqrt(size / smax))
        cx, cy = X(p["x"]), Y(p["y"])
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{col}" fill-opacity="{0.78 if bubble else 1}" stroke="{st.c["paper"]}" stroke-width="1.5"/>')
        label = str(p.get("label") or "")
        if label and spec.get("labels", True):
            flip = cx + r + 8 + text_width(label, px) > left + pw
            out.append(_text(cx - r - 8 if flip else cx + r + 8, cy + px * 0.35, label, px, st.c["ink"],
                             "end" if flip else "start", 700 if j in hl else 400))
        native_pts.append({"label": label, "x": p["x"], "y": p["y"], "size": p.get("size"), "color": col})
    native = {"series": [], "points": native_pts, "bubble": bubble,
              "x_label": spec.get("x_label", ""), "y_label": spec.get("y_label", ""),
              "x_decimals": xdec, "y_decimals": ydec, "x_ticks": [xt[0], xt[-1]], "y_ticks": [yt[0], yt[-1]],
              "x_step": xt[1] - xt[0] if len(xt) > 1 else None, "y_step": yt[1] - yt[0] if len(yt) > 1 else None,
              "split": list(f["split"]) if f["split"] else None, "quadrant_names": names,
              "box": [round(v / d, 4) for v, d in zip(f["box"], (w, h, w, h))]}
    return "".join(out), native


# ---------------------------------------------------------------- sparkline

def sparkline(values, w, h, color, st, fill=False, dot=True) -> str:
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pad = 4
    pts = [(pad + (w - 2 * pad) * j / (len(vals) - 1), pad + (h - 2 * pad) * (1 - (v - lo) / span)) for j, v in enumerate(vals)]
    norm = [[round(x / w, 4), round(y / h, 4)] for x, y in pts]
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = ""
    if fill:
        area = f'<polygon points="{pts[0][0]:.1f},{h} {d} {pts[-1][0]:.1f},{h}" fill="{color}" fill-opacity="0.12"/>'
    end = f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{color}"/>' if dot else ""
    return (f'<svg class="spark" data-x="spark" data-points="{attr_json(norm)}" data-color="{color}" '
            f'width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{area}'
            f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>{end}</svg>')


def choose_kind(series_count: int, n_points: int, *, time_axis: bool, parts_of_whole: bool = False,
                bridge: bool = False, ranking: bool = False, mixed_units: bool = False) -> str:
    """Chart chooser used by the director when a spec says chart: auto."""
    if bridge:
        return "waterfall"
    if parts_of_whole:
        return "donut" if n_points <= 6 and series_count == 1 else "stacked"
    if mixed_units:
        return "combo"
    if ranking:
        return "hbar"
    if time_axis:
        return "line" if n_points > 12 or series_count > 2 else "column"
    return "hbar" if n_points > 7 else "column"
