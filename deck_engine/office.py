"""Charts in an original deck's own look, for canvas pages rebuilt from a PPTX (studio/kb_canvas.py).

A chart spec with a "look" object is drawn here instead of in the pack's style, both in the browser (SVG) and
natively in the PPTX: gridlines on or off and their colour, axis min, max and number format, markers, data
labels, legend place, bar gap, text font, size and colour. Kinds: column, stacked, hbar, line, area, combo.
Every other kind, and every chart without "look", stays with charts.py and pptx_out (the engine's style).

    look = {gridlines: bool, grid_color, axis_color, text_color (#RRGGBB), y_min, y_max (numbers),
            number_format (Excel, e.g. "0.0", "#,##0", "0%"), markers, labels (bool),
            legend: top|bottom|left|right|none, gap (0-500, % of a bar), font (Office name), font_size (px)}
"""
from __future__ import annotations

import math
import re

from .util import esc

KINDS = ("column", "stacked", "hbar", "line", "area", "combo")
LEGENDS = ("top", "bottom", "left", "right", "none")
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
OFFICE = {"grid": "#D9D9D9", "axis": "#BFBFBF", "text": "#595959"}
SERIES = ("#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#5B9BD5", "#70AD47")


def check(look, p: str) -> list[str]:
    """Schema errors of a chart's look object."""
    if not isinstance(look, dict):
        return [f"{p}: look must be an object"]
    errs = []
    for k in ("grid_color", "axis_color", "text_color"):
        if k in look and not (isinstance(look[k], str) and HEX.match(look[k])):
            errs.append(f"{p}.{k}: a colour #RRGGBB")
    for k in ("gridlines", "markers", "labels", "axis_labels"):
        if k in look and not isinstance(look[k], bool):
            errs.append(f"{p}.{k}: true or false")
    for k in ("y_min", "y_max"):
        if k in look and not (isinstance(look[k], (int, float)) and not isinstance(look[k], bool)):
            errs.append(f"{p}.{k}: a number")
    if isinstance(look.get("y_min"), (int, float)) and isinstance(look.get("y_max"), (int, float)) and look["y_min"] >= look["y_max"]:
        errs.append(f"{p}: y_min must be below y_max")
    if "legend" in look and look["legend"] not in LEGENDS:
        errs.append(f"{p}.legend: one of {LEGENDS}")
    if "gap" in look and not (isinstance(look["gap"], (int, float)) and 0 <= look["gap"] <= 500):
        errs.append(f"{p}.gap: 0 to 500")
    if "font_size" in look and not (isinstance(look["font_size"], (int, float)) and 8 <= look["font_size"] <= 120):
        errs.append(f"{p}.font_size: px, 8 to 120")
    if "number_format" in look and not (isinstance(look["number_format"], str) and len(look["number_format"]) <= 40):
        errs.append(f"{p}.number_format: an Excel number format, e.g. 0.0")
    if "font" in look and not (isinstance(look["font"], str) and 0 < len(look["font"]) <= 60):
        errs.append(f"{p}.font: an Office font name")
    return errs


# ------------------------------------------------------------------ numbers
def fmt(v, nf: str | None) -> str:
    """A value written the way an Excel number format writes it (the common formats; others: General)."""
    if v is None:
        return ""
    nf = (nf or "General").split(";")[0]
    if nf == "General":
        return f"{v:,.10g}".replace(",", "") if abs(v) < 1e15 else str(v)
    pct = nf.rstrip('"').endswith("%")
    core = re.sub(r'"[^"]*"|\\.', "", nf)
    m = re.search(r"[0#,]*\.?([0#]*)", core)
    dec = len(m.group(1)) if m and "." in core else 0
    val = v * 100 if pct else v
    s = f"{val:,.{dec}f}" if "," in core else f"{val:.{dec}f}"
    lit = "".join(re.findall(r'"([^"]*)"', nf))
    return s + ("%" if pct else "") + lit


def nice_ticks(lo: float, hi: float, n: int = 10) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / max(1, n - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    a = math.floor(lo / step) * step
    b = math.ceil(hi / step) * step
    k = round((b - a) / step)
    return [round(a + i * step, 10) for i in range(k + 1)]


def scale(spec: dict) -> tuple[float, float, list[float]]:
    look = spec.get("look") or {}
    kind = spec["chart"]
    series = spec["series"]
    if kind == "stacked":
        n = len(spec.get("categories") or [])
        pos = [sum(max(0, (s["values"][j] or 0)) for s in series) for j in range(n)]
        neg = [sum(min(0, (s["values"][j] or 0)) for s in series) for j in range(n)]
        vals = pos + neg
    else:
        vals = [v for s in series for v in s["values"] if v is not None]
    lo, hi = min(vals + [0]), max(vals + [0])
    if look.get("y_min") is not None:
        lo = look["y_min"]
    if look.get("y_max") is not None:
        hi = look["y_max"]
    ticks = nice_ticks(lo, hi)
    if look.get("y_min") is not None:
        ticks = [t for t in ticks if t >= lo - 1e-9] or [lo]
        if ticks[0] > lo:
            ticks.insert(0, lo)
    if look.get("y_max") is not None:
        ticks = [t for t in ticks if t <= hi + 1e-9]
        if ticks[-1] < hi:
            ticks.append(hi)
    return ticks[0], ticks[-1], ticks


def colours(spec: dict) -> list[str]:
    return [s.get("color") or SERIES[i % len(SERIES)] for i, s in enumerate(spec["series"])]


# ------------------------------------------------------------------ SVG (the browser picture)
def svg(spec: dict, w: float, h: float, st) -> tuple[str, dict]:
    """(svg body, native dict for the PPTX) of a chart in its original's look."""
    look = spec.get("look") or {}
    kind = spec["chart"]
    cats = [str(c) for c in spec.get("categories") or []]
    series = spec["series"]
    cols = colours(spec)
    px = float(look.get("font_size") or 20)
    ink = look.get("text_color") or OFFICE["text"]
    from .layouts import font_stack
    fam = font_stack(look["font"]) if look.get("font") else "var(--f-body)"
    nf = look.get("number_format")
    t = lambda x, y, s, anchor="middle", fill=ink: (  # noqa: E731
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{px:.1f}" fill="{fill}" text-anchor="{anchor}" '
        f'style="font-family:{fam}">{esc(s)}</text>')
    out = []
    legend = look.get("legend", "right" if len(series) > 1 else "none")
    names = [s.get("name") or "" for s in series]
    lw = max((len(nm) for nm in names), default=0) * px * 0.55 + px * 2.2
    left_pad, right_pad, top_pad, bot_pad = px * 0.6, px * 0.6, px * 0.8, px * 0.6
    if legend == "right":
        right_pad += lw
    elif legend == "left":
        left_pad += lw
    elif legend == "top":
        top_pad += px * 1.8
    elif legend == "bottom":
        bot_pad += px * 1.8
    lo, hi, ticks = scale(spec)
    labels = [fmt(v, nf) for v in ticks]
    horiz = kind == "hbar"
    axis_w = (max(len(s) for s in labels) * px * 0.55 + px * 0.6) if look.get("axis_labels", True) else px * 0.3
    if horiz:
        axis_w = max(len(c) for c in cats) * px * 0.55 + px * 0.6 if cats else px
    x0 = left_pad + axis_w
    x1 = w - right_pad
    y0 = top_pad
    y1 = h - bot_pad - px * 1.5
    pw, ph = max(10.0, x1 - x0), max(10.0, y1 - y0)
    n = max(1, len(cats))
    span = (hi - lo) or 1.0

    def Y(v):
        return y1 - (v - lo) / span * ph

    def X(v):
        return x0 + (v - lo) / span * pw
    grid = look.get("grid_color") or OFFICE["grid"]
    axis = look.get("axis_color") or OFFICE["axis"]
    for tv, lab in zip(ticks, labels):
        if horiz:
            gx = X(tv)
            if look.get("gridlines", True):
                out.append(f'<line x1="{gx:.1f}" y1="{y0:.1f}" x2="{gx:.1f}" y2="{y1:.1f}" stroke="{grid}" stroke-width="1"/>')
            out.append(t(gx, y1 + px * 1.2, lab))
        else:
            gy = Y(tv)
            if look.get("gridlines", True):
                out.append(f'<line x1="{x0:.1f}" y1="{gy:.1f}" x2="{x1:.1f}" y2="{gy:.1f}" stroke="{grid}" stroke-width="1"/>')
            if look.get("axis_labels", True):
                out.append(t(x0 - px * 0.4, gy + px * 0.35, lab, "end"))
    if horiz:
        out.append(f'<line x1="{X(max(lo, 0)):.1f}" y1="{y0:.1f}" x2="{X(max(lo, 0)):.1f}" y2="{y1:.1f}" stroke="{axis}" stroke-width="1"/>')
    else:
        base = Y(min(max(lo, 0), hi))
        out.append(f'<line x1="{x0:.1f}" y1="{base:.1f}" x2="{x1:.1f}" y2="{base:.1f}" stroke="{axis}" stroke-width="1"/>')
    band = (ph if horiz else pw) / n
    step = max(1, math.ceil(max((len(c) for c in cats), default=1) * px * 0.55 / max(band, 1))) if not horiz else 1
    for j, c in enumerate(cats):
        if horiz:
            out.append(t(x0 - px * 0.4, y0 + band * (j + 0.5) + px * 0.35, c, "end"))
        elif j % step == 0:
            out.append(t(x0 + band * (j + 0.5), y1 + px * 1.2, c))
    bars = [i for i, s in enumerate(series) if not (kind in ("line", "area") or (kind == "combo" and s.get("type") == "line"))]
    lines = [i for i in range(len(series)) if i not in bars]
    gap = float(look.get("gap", 150)) / 100
    labels_on = bool(look.get("labels"))
    if bars:
        group = band / (1 + gap)
        bw = group if kind == "stacked" else group / len(bars)
        acc_p, acc_n = [0.0] * n, [0.0] * n
        for k, i in enumerate(bars):
            for j, v in enumerate(series[i]["values"]):
                if v is None:
                    continue
                if kind == "stacked":
                    a = acc_p[j] if v >= 0 else acc_n[j]
                    b = a + v
                    if v >= 0:
                        acc_p[j] = b
                    else:
                        acc_n[j] = b
                    off = band * j + (band - group) / 2
                else:
                    a, b = max(lo, 0) if lo <= 0 <= hi else lo, v
                    off = band * j + (band - group) / 2 + k * bw
                if horiz:
                    ya = y0 + off
                    xa, xb = sorted((X(a), X(b)))
                    out.append(f'<rect x="{xa:.1f}" y="{ya:.1f}" width="{max(0.5, xb - xa):.1f}" height="{bw:.1f}" fill="{cols[i]}"/>')
                    if labels_on:
                        out.append(t(xb + px * 0.3, ya + bw / 2 + px * 0.35, fmt(v, nf), "start"))
                else:
                    xa = x0 + off
                    ya, yb = sorted((Y(a), Y(b)))
                    out.append(f'<rect x="{xa:.1f}" y="{ya:.1f}" width="{bw:.1f}" height="{max(0.5, yb - ya):.1f}" fill="{cols[i]}"/>')
                    if labels_on:
                        out.append(t(xa + bw / 2, ya - px * 0.3, fmt(v, nf)))
    for i in lines:
        pts = [(x0 + band * (j + 0.5), Y(v)) for j, v in enumerate(series[i]["values"]) if v is not None]
        if not pts:
            continue
        d = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f},{y:.1f}" for k, (x, y) in enumerate(pts))
        if kind == "area":
            base = Y(min(max(lo, 0), hi))
            out.append(f'<path d="{d} L{pts[-1][0]:.1f},{base:.1f} L{pts[0][0]:.1f},{base:.1f} Z" fill="{cols[i]}" fill-opacity="0.85"/>')
        else:
            out.append(f'<path d="{d}" fill="none" stroke="{cols[i]}" stroke-width="{px * 0.16:.1f}" stroke-linejoin="round"/>')
            if look.get("markers"):
                out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{px * 0.24:.1f}" fill="{cols[i]}"/>' for x, y in pts]
        if labels_on:
            out += [t(x, y - px * 0.5, fmt(v, nf)) for (x, y), v in zip(pts, [v for v in series[i]["values"] if v is not None])]
    if legend != "none":
        out.append(_legend(series, cols, kind, legend, w, h, px, t, x0, x1, top_pad, bot_pad))
    native = {"chart": kind, "categories": cats, "series": [dict(s, color=c) for s, c in zip(series, cols)], "look": look,
              "plot": [round(x0 / w, 4), round(y0 / h, 4), round(pw / w, 4), round(ph / h, 4)]}
    return "".join(out), native


def _legend(series, cols, kind, where, w, h, px, t, x0, x1, top_pad, bot_pad) -> str:
    items = []
    names = [s.get("name") or "" for s in series]
    is_line = [kind in ("line", "area") or s.get("type") == "line" for s in series]
    key = lambda x, y, c, ln: (f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x + px * 1.2:.1f}" y2="{y:.1f}" stroke="{c}" stroke-width="{px * 0.16:.1f}"/>'  # noqa: E731
                               if ln else f'<rect x="{x + px * 0.3:.1f}" y="{y - px * 0.3:.1f}" width="{px * 0.6:.1f}" height="{px * 0.6:.1f}" fill="{c}"/>')
    if where in ("left", "right"):
        lx = (x1 + px * 0.8) if where == "right" else px * 0.4
        y = h / 2 - (len(names) - 1) * px * 0.75
        for nm, c, ln in zip(names, cols, is_line):
            items.append(key(lx, y, c, ln) + t(lx + px * 1.5, y + px * 0.35, nm, "start"))
            y += px * 1.5
    else:
        widths = [px * 1.5 + len(nm) * px * 0.55 + px for nm in names]
        lx = (x0 + x1) / 2 - sum(widths) / 2
        y = px * 1.0 if where == "top" else h - px * 0.7
        for nm, c, ln, ww in zip(names, cols, is_line, widths):
            items.append(key(lx, y, c, ln) + t(lx + px * 1.5, y + px * 0.35, nm, "start"))
            lx += ww
    return "".join(items)


# ------------------------------------------------------------------ native PPTX chart
def native(slide, it: dict, st):
    """The chart as PowerPoint draws it in the original's look."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_MARKER_STYLE, XL_TICK_MARK
    from pptx.util import Pt
    from .pptx_out import E, _make_combo, _rgb
    from .layouts import font_stack
    spec = it["spec"]
    look = spec.get("look") or {}
    kind = spec["chart"]
    series = spec["series"]
    cd = CategoryChartData()
    cd.categories = spec.get("categories") or []
    for s in series:
        cd.add_series(s.get("name") or " ", s["values"])
    line_type = XL_CHART_TYPE.LINE_MARKERS if look.get("markers") else XL_CHART_TYPE.LINE
    ctype = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "stacked": XL_CHART_TYPE.COLUMN_STACKED, "combo": XL_CHART_TYPE.COLUMN_CLUSTERED,
             "hbar": XL_CHART_TYPE.BAR_CLUSTERED, "line": line_type, "area": XL_CHART_TYPE.AREA}[kind]
    gf = slide.shapes.add_chart(ctype, E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]), cd)
    ch = gf.chart
    px = float(look.get("font_size") or 20)
    ink = look.get("text_color") or OFFICE["text"]
    font = look.get("font") or font_stack("Calibri").split(",")[0].strip("'")
    ch.font.size = Pt(px * 0.5)
    ch.font.name = font
    ch.font.color.rgb = _rgb(ink)
    plot = ch.plots[0]
    if kind in ("column", "stacked", "combo", "hbar"):
        plot.gap_width = int(look.get("gap", 150))
        if kind == "stacked":
            plot.overlap = 100
    for s_, sp in zip(plot.series, series):
        col = sp.get("color") or SERIES[0]
        if kind == "line":
            s_.format.line.color.rgb = _rgb(col)
            s_.format.line.width = Pt(px * 0.16 * 0.5)
            s_.smooth = False
            if look.get("markers"):
                s_.marker.style = XL_MARKER_STYLE.CIRCLE
                s_.marker.size = max(2, int(px * 0.48 * 0.5 * 1.4))
                s_.marker.format.fill.solid()
                s_.marker.format.fill.fore_color.rgb = _rgb(col)
                s_.marker.format.line.color.rgb = _rgb(col)
            else:
                s_.marker.style = XL_MARKER_STYLE.NONE
        else:
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(col)
            if kind != "area":
                s_.invert_if_negative = False
    va = ch.value_axis
    va.has_major_gridlines = bool(look.get("gridlines", True))
    if va.has_major_gridlines:
        va.major_gridlines.format.line.color.rgb = _rgb(look.get("grid_color") or OFFICE["grid"])
        va.major_gridlines.format.line.width = Pt(0.75)
    if look.get("y_min") is not None:
        va.minimum_scale = look["y_min"]
    if look.get("y_max") is not None:
        va.maximum_scale = look["y_max"]
    if look.get("number_format"):
        va.tick_labels.number_format_is_linked = False
        va.tick_labels.number_format = look["number_format"]
    va.visible = bool(look.get("axis_labels", True))
    va.format.line.fill.background()
    va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.font.size = Pt(px * 0.5)
    va.tick_labels.font.color.rgb = _rgb(ink)
    ca = ch.category_axis
    ca.format.line.color.rgb = _rgb(look.get("axis_color") or OFFICE["axis"])
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.tick_labels.font.size = Pt(px * 0.5)
    ca.tick_labels.font.color.rgb = _rgb(ink)
    if kind == "hbar":
        ca.reverse_order = True
    if look.get("labels"):
        plot.has_data_labels = True
        dl = plot.data_labels
        if look.get("number_format"):
            dl.number_format_is_linked = False
            dl.number_format = look["number_format"]
        dl.position = XL_LABEL_POSITION.OUTSIDE_END if kind in ("column", "hbar", "combo") else \
            (XL_LABEL_POSITION.ABOVE if kind == "line" else XL_LABEL_POSITION.CENTER)
        dl.font.size = Pt(px * 0.5)
        dl.font.color.rgb = _rgb(ink)
    legend = look.get("legend", "right" if len(series) > 1 else "none")
    ch.has_legend = legend != "none"
    if ch.has_legend:
        ch.legend.position = {"top": XL_LEGEND_POSITION.TOP, "bottom": XL_LEGEND_POSITION.BOTTOM, "left": XL_LEGEND_POSITION.LEFT,
                              "right": XL_LEGEND_POSITION.RIGHT}[legend]
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(px * 0.5)
        ch.legend.font.color.rgb = _rgb(ink)
    if kind == "combo":
        _make_combo(ch, series, st, spec)
    return ch
