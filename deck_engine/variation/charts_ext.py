"""Native python-pptx charts/shapes plus SVG twins for the HTML preview.

Every value is checked finite before it is written. No pictures: charts stay
editable Office charts, and funnels / chevrons / dumbbells stay native shapes.
"""
from __future__ import annotations

import math
from html import escape

from lxml import etree
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from .themes import Theme, is_hex, luminance

EMU_PER_PX = 6350


def px(n) -> Emu:
    return Emu(int(round(float(n) * EMU_PER_PX)))


def safe_color(c, fallback="#111111") -> str:
    """Only #RRGGBB may reach SVG or Office fills. Anything else is dropped."""
    s = str(c or "").strip()
    if is_hex(s):
        return s.upper() if s.startswith("#") else s
    return fallback


def rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(safe_color(hex_color).lstrip("#"))


def finite_list(vals) -> list[float]:
    out = []
    for v in vals or []:
        if isinstance(v, bool) or v is None:
            raise ValueError("non-finite chart value")
        try:
            x = float(v)
        except (TypeError, ValueError) as e:
            raise ValueError("non-finite chart value") from e
        if not math.isfinite(x):
            raise ValueError("NaN/Infinity is not allowed on a chart")
        out.append(x)
    return out


def fmt_num(v, decimals=None) -> str:
    x = float(v)
    if not math.isfinite(x):
        raise ValueError("NaN/Infinity is not allowed")
    if decimals is None:
        decimals = 0 if abs(x - round(x)) < 1e-9 else (1 if abs(x) >= 10 else 2)
        if abs(x) >= 100 and abs(x - round(x)) < 1e-9:
            decimals = 0
    s = f"{x:,.{decimals}f}"
    return s


def _alpha(el, a: float):
    if el is None or a >= 0.999:
        return
    clr = el.find(qn("a:srgbClr"))
    if clr is None:
        return
    for old in clr.findall(qn("a:alpha")):
        clr.remove(old)
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(a * 100000)))


def set_fill(shape, hex_color: str, alpha: float = 1.0):
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(hex_color)
    if alpha < 0.999:
        _alpha(shape.fill._xPr.find(qn("a:solidFill")), alpha)


def set_line(shape, hex_color: str | None, width_px: float = 1.0):
    if not hex_color or width_px <= 0:
        shape.line.fill.background()
        return
    shape.line.color.rgb = rgb(hex_color)
    shape.line.width = px(width_px)


def ink_on(fill: str, theme: Theme) -> str:
    return theme.on_accent if luminance(fill) < 0.4 else theme.text


def style_axis(chart, theme: Theme, hide_value=False):
    try:
        chart.font.size = Pt(14)
        chart.font.name = "Calibri"
        chart.font.color.rgb = rgb(theme.muted)
    except Exception:
        pass
    if hide_value:
        try:
            chart.value_axis.visible = False
            chart.value_axis.has_major_gridlines = False
        except Exception:
            pass
    else:
        try:
            chart.value_axis.has_major_gridlines = True
            chart.value_axis.major_gridlines.format.line.color.rgb = rgb(theme.border)
            chart.value_axis.tick_labels.font.size = Pt(14)
            chart.value_axis.tick_labels.font.color.rgb = rgb(theme.muted)
        except Exception:
            pass
    try:
        chart.category_axis.tick_labels.font.size = Pt(14)
        chart.category_axis.tick_labels.font.color.rgb = rgb(theme.muted)
        chart.category_axis.has_major_gridlines = False
    except Exception:
        pass


def add_column_chart(slide, x, y, w, h, categories, series, theme: Theme):
    cats = [str(c) for c in categories]
    cd = CategoryChartData()
    cd.categories = cats
    for s in series:
        cd.add_series(s.get("name") or " ", finite_list(s.get("values") or []))
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, px(x), px(y), px(w), px(h), cd)
    ch = gf.chart
    ch.has_legend = len(series) > 1
    if ch.has_legend:
        ch.legend.include_in_layout = False
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    plot = ch.plots[0]
    plot.gap_width = 60
    for i, s_ in enumerate(plot.series):
        col = series[i].get("color") or theme.series_at(i)
        s_.format.fill.solid()
        s_.format.fill.fore_color.rgb = rgb(col)
        s_.invert_if_negative = False
    style_axis(ch, theme)
    return ch


def add_line_chart(slide, x, y, w, h, categories, series, theme: Theme, markers=True):
    cats = [str(c) for c in categories]
    cd = CategoryChartData()
    cd.categories = cats
    for s in series:
        cd.add_series(s.get("name") or " ", finite_list(s.get("values") or []))
    kind = XL_CHART_TYPE.LINE_MARKERS if markers else XL_CHART_TYPE.LINE
    gf = slide.shapes.add_chart(kind, px(x), px(y), px(w), px(h), cd)
    ch = gf.chart
    ch.has_legend = len(series) > 1
    if ch.has_legend:
        ch.legend.include_in_layout = False
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    for i, s_ in enumerate(ch.plots[0].series):
        col = series[i].get("color") or theme.series_at(i)
        s_.format.line.color.rgb = rgb(col)
        s_.format.line.width = Pt(2.25)
        s_.smooth = False
        if markers:
            s_.marker.style = XL_MARKER_STYLE.CIRCLE
            s_.marker.format.fill.solid()
            s_.marker.format.fill.fore_color.rgb = rgb(col)
            s_.marker.format.line.color.rgb = rgb(col)
    style_axis(ch, theme)
    return ch


def add_forecast_fan(slide, x, y, w, h, categories, p10, p50, p90, theme: Theme):
    """Stacked area: invisible p10 floor + (p90-p10) band, plus a native p50 line overlay."""
    cats = [str(c) for c in categories]
    a = finite_list(p10)
    b = finite_list(p50)
    c = finite_list(p90)
    n = min(len(cats), len(a), len(b), len(c))
    cats, a, b, c = cats[:n], a[:n], b[:n], c[:n]
    band = [max(0.0, c[i] - a[i]) for i in range(n)]
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("p10", a)
    cd.add_series("band", band)
    gf = slide.shapes.add_chart(XL_CHART_TYPE.AREA_STACKED, px(x), px(y), px(w), px(h), cd)
    ch = gf.chart
    ch.has_legend = False
    ser = ch.plots[0].series
    ser[0].format.fill.background()
    ser[0].format.line.fill.background()
    ser[1].format.fill.solid()
    ser[1].format.fill.fore_color.rgb = rgb(theme.accent)
    _alpha(ser[1].format.fill._xPr.find(qn("a:solidFill")), 0.28)
    style_axis(ch, theme)
    add_line_chart(slide, x, y, w, h, cats, [{"name": "p50", "values": b, "color": theme.accent}], theme)
    return ch


def add_waterfall(slide, x, y, w, h, drivers, theme: Theme):
    labels = [str(d.get("label") or d.get("name") or i) for i, d in enumerate(drivers)]
    vals = finite_list([d.get("value") for d in drivers])
    totals = {i for i, d in enumerate(drivers) if str(d.get("kind") or "").lower() == "total"}
    if not totals:
        totals = {0, len(vals) - 1}
    names = ("Base+", "Base-", "total+", "total-", "up+", "up-", "down+", "down-")
    data = {k: [0.0] * len(vals) for k in names}
    kinds, run = [], 0.0
    for j, v in enumerate(vals):
        if j in totals:
            kd = "total"
            run = v
        else:
            kd = "up" if v >= 0 else "down"
            run += v
        kinds.append(kd)
        if j in totals:
            a, b = min(0.0, v), max(0.0, v)
        else:
            prev = run - v
            a, b = sorted((prev, run))
        if b > 0:
            data["Base+"][j] = max(a, 0.0)
            data[kd + "+"][j] = b - max(a, 0.0)
        if a < 0:
            data["Base-"][j] = min(b, 0.0)
            data[kd + "-"][j] = a - min(b, 0.0)
    cd = CategoryChartData()
    cd.categories = labels
    for k in names:
        cd.add_series(k, data[k])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, px(x), px(y), px(w), px(h), cd)
    ch = gf.chart
    ch.has_legend = False
    plot = ch.plots[0]
    plot.gap_width, plot.overlap = 50, 100
    col_of = {"total": theme.text, "up": theme.positive, "down": theme.negative}
    for s_, k in zip(plot.series, names):
        s_.invert_if_negative = False
        if k.startswith("Base"):
            s_.format.fill.background()
            s_.format.line.fill.background()
            continue
        s_.format.fill.solid()
        s_.format.fill.fore_color.rgb = rgb(col_of[k[:-1]])
    for j, v in enumerate(vals):
        kd = kinds[j]
        pos, neg = data[kd + "+"][j], data[kd + "-"][j]
        carrier = kd + ("+" if abs(pos) >= abs(neg) else "-")
        for sign in "+-":
            if not data[kd + sign][j]:
                continue
            if kd + sign != carrier:
                continue
            pt = plot.series[names.index(kd + sign)].points[j]
            dl = pt.data_label
            dl.position = XL_LABEL_POSITION.OUTSIDE_END
            dl.text_frame.text = ("+" if v >= 0 and kd != "total" else "") + fmt_num(v)
            for r in dl.text_frame.paragraphs[0].runs:
                r.font.size = Pt(14)
                r.font.color.rgb = rgb(theme.text)
                r.font.bold = True
    style_axis(ch, theme, hide_value=True)
    return ch


def add_scatter(slide, x, y, w, h, points, theme: Theme):
    cd = XyChartData()
    series = cd.add_series("Points")
    for p in points:
        series.add_data_point(float(p["x"]), float(p["y"]))
    gf = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, px(x), px(y), px(w), px(h), cd)
    ch = gf.chart
    ch.has_legend = False
    try:
        s = ch.plots[0].series[0]
        s.marker.style = XL_MARKER_STYLE.CIRCLE
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb = rgb(theme.accent)
        s.marker.format.line.color.rgb = rgb(theme.accent)
        s.format.line.fill.background()
    except Exception:
        pass
    style_axis(ch, theme)
    return ch


def add_heatmap_table(slide, x, y, w, h, row_labels, col_labels, values, theme: Theme):
    rows = [finite_list(r) for r in values]
    n_r, n_c = len(row_labels), len(col_labels)
    table_shape = slide.shapes.add_table(n_r + 1, n_c + 1, px(x), px(y), px(w), px(h))
    tbl = table_shape.table
    tbl.cell(0, 0).text = ""
    for j, c in enumerate(col_labels):
        _cell_text(tbl.cell(0, j + 1), str(c), theme, 12, True, theme.surface2)
    flat = [v for r in rows for v in r] or [0.0]
    lo, hi = min(flat), max(flat)
    span = (hi - lo) or 1.0
    for i, lab in enumerate(row_labels):
        _cell_text(tbl.cell(i + 1, 0), str(lab), theme, 12, True, theme.surface2)
        for j in range(n_c):
            v = rows[i][j] if j < len(rows[i]) else 0.0
            t = (v - lo) / span
            fill = _mix(theme.surface, theme.accent, 0.15 + 0.85 * t)
            _cell_text(tbl.cell(i + 1, j + 1), fmt_num(v), theme, 12, False, fill)
    return table_shape


def add_scorecard_table(slide, x, y, w, h, columns, rows, theme: Theme):
    n_r, n_c = len(rows) + 1, len(columns)
    table_shape = slide.shapes.add_table(n_r, n_c, px(x), px(y), px(w), px(h))
    tbl = table_shape.table
    for j, c in enumerate(columns):
        _cell_text(tbl.cell(0, j), str(c), theme, 12, True, theme.accent, theme.on_accent)
    status_i = next((i for i, c in enumerate(columns) if str(c).lower() in ("status", "flag", "state")), None)
    for i, row in enumerate(rows):
        for j in range(n_c):
            val = row[j] if j < len(row) else ""
            fill = theme.surface if i % 2 == 0 else theme.surface2
            color = theme.text
            if status_i is not None and j == status_i:
                st = str(val).lower()
                if st in ("up", "ok", "good", "on"):
                    fill, color = theme.positive, theme.on_accent if luminance(theme.positive) < 0.4 else theme.text
                elif st in ("down", "bad", "off"):
                    fill, color = theme.negative, theme.on_accent if luminance(theme.negative) < 0.4 else theme.text
                elif st in ("watch", "mid", "warn"):
                    fill, color = theme.warning, theme.on_accent if luminance(theme.warning) < 0.4 else theme.text
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if not math.isfinite(float(val)):
                    raise ValueError("NaN/Infinity is not allowed in a table")
                val = fmt_num(val)
            _cell_text(tbl.cell(i + 1, j), str(val), theme, 12, False, fill, color)
    return table_shape


def _cell_text(cell, text, theme: Theme, size, bold, fill, color=None):
    cell.fill.solid()
    cell.fill.fore_color.rgb = rgb(fill)
    tf = cell.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color or ink_on(fill, theme))
    run.font.name = "Calibri"


def _mix(a: str, b: str, t: float) -> str:
    def p(h):
        h = h.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    ar, ag, ab = p(a)
    br, bg, bb = p(b)
    t = max(0.0, min(1.0, t))
    r = int(round(ar + (br - ar) * t))
    g = int(round(ag + (bg - ag) * t))
    bl = int(round(ab + (bb - ab) * t))
    return f"#{r:02X}{g:02X}{bl:02X}"


def add_funnel(slide, x, y, w, h, stages, theme: Theme):
    vals = finite_list([s.get("value") for s in stages])
    labels = [str(s.get("label") or s.get("name") or i) for i, s in enumerate(stages)]
    n = len(vals)
    if not n:
        return []
    mx = max(vals) or 1.0
    gap = 12
    bh = max(36, (h - gap * (n - 1)) / n)
    shapes = []
    for i, (lab, v) in enumerate(zip(labels, vals)):
        frac = 0.35 + 0.65 * (v / mx)
        bw = w * frac
        bx = x + (w - bw) / 2
        by = y + i * (bh + gap)
        sh = slide.shapes.add_shape(MSO_SHAPE.TRAPEZOID, px(bx), px(by), px(bw), px(bh))
        set_fill(sh, theme.series_at(i))
        set_line(sh, None)
        _shape_label(sh, f"{lab}  {fmt_num(v)}", 14, ink_on(theme.series_at(i), theme), True)
        shapes.append(sh)
    return shapes


def add_chevrons(slide, x, y, w, h, milestones, theme: Theme):
    n = max(1, len(milestones))
    gap = 8
    cw = (w - gap * (n - 1)) / n
    ch = min(h, 88)
    shapes = []
    for i, m in enumerate(milestones):
        sx = x + i * (cw + gap)
        sh = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, px(sx), px(y), px(cw), px(ch))
        col = theme.accent if i == n - 1 else theme.series_at(i)
        set_fill(sh, col)
        set_line(sh, None)
        lab = str(m.get("label") or m.get("name") or f"S{i+1}")
        when = str(m.get("when") or "")
        note = str(m.get("note") or "")
        text = lab if not when else f"{lab}\n{when}"
        if note:
            text += f"\n{note}"
        _shape_label(sh, text, 12, ink_on(col, theme), True)
        shapes.append(sh)
    return shapes


def add_dumbbells(slide, x, y, w, h, items, theme: Theme, left_name="Left", right_name="Right"):
    n = max(1, len(items))
    row_h = h / n
    all_v = []
    for it in items:
        all_v.extend(finite_list([it.get("left"), it.get("right")]))
    lo, hi = (min(all_v), max(all_v)) if all_v else (0.0, 1.0)
    if hi == lo:
        hi = lo + 1.0
    plot_x, plot_w = x + 220, w - 280
    shapes = []
    for i, it in enumerate(items):
        cy = y + i * row_h + row_h / 2
        left, right = float(it["left"]), float(it["right"])
        def xx(v):
            return plot_x + (v - lo) / (hi - lo) * plot_w
        x1, x2 = xx(left), xx(right)
        stem = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(min(x1, x2)), px(cy - 3), px(abs(x2 - x1) or 4), px(6))
        set_fill(stem, theme.border)
        set_line(stem, None)
        for xv, col in ((x1, theme.muted), (x2, theme.accent)):
            dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, px(xv - 9), px(cy - 9), px(18), px(18))
            set_fill(dot, col)
            set_line(dot, None)
            shapes.append(dot)
        lab = slide.shapes.add_textbox(px(x), px(cy - 16), px(210), px(32))
        _textbox(lab, str(it.get("label") or f"Item {i+1}"), 13, theme.text, True)
        delta = right - left
        tag = slide.shapes.add_textbox(px(plot_x + plot_w + 8), px(cy - 16), px(52), px(32))
        _textbox(tag, ("+" if delta >= 0 else "") + fmt_num(delta), 12,
                 theme.positive if delta >= 0 else theme.negative, True)
        shapes.extend([stem, lab, tag])
    return shapes


def add_sparkline(slide, x, y, w, h, values, theme: Theme, color=None):
    return add_line_chart(slide, x, y, w, h, [str(i + 1) for i in range(len(values))],
                          [{"name": " ", "values": values, "color": color or theme.accent}],
                          theme, markers=False)


def _shape_label(shape, text, size, color, bold=False):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    try:
        tf._txBody.bodyPr.set("anchor", "ctr")
    except Exception:
        pass
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.clear()
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    run.font.name = "Calibri"


def _textbox(shape, text, size, color, bold=False, align="left"):
    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(align, PP_ALIGN.LEFT)
    run = p.add_run() if not p.runs else p.runs[0]
    if not p.runs:
        run = p.add_run()
    p.clear()
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    run.font.name = "Calibri"


# ---------------------------------------------------------------- SVG twins

def _svg_wrap(w, h, inner, theme: Theme) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="100%" height="100%" role="img">'
        f'<rect width="{w}" height="{h}" fill="{theme.surface}"/>'
        f"{inner}</svg>"
    )


def svg_line(w, h, categories, series, theme: Theme) -> str:
    pad_l, pad_r, pad_t, pad_b = 36, 12, 12, 28
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    vals = [finite_list(s.get("values") or []) for s in series]
    flat = [v for row in vals for v in row] or [0.0, 1.0]
    lo, hi = min(flat), max(flat)
    if hi == lo:
        hi = lo + 1
    n = max(len(categories), 1)

    def xy(i, v):
        x = pad_l + (i / max(n - 1, 1)) * pw
        y = pad_t + (1 - (v - lo) / (hi - lo)) * ph
        return x, y

    parts = []
    for i, cat in enumerate(categories):
        x, _ = xy(i, lo)
        parts.append(f'<text x="{x:.1f}" y="{h - 6}" font-size="14" fill="{theme.muted}" text-anchor="middle">{escape(str(cat))}</text>')
    for si, row in enumerate(vals):
        col = safe_color(series[si].get("color") or theme.series_at(si), theme.series_at(si))
        pts = " ".join(f"{xy(i, v)[0]:.1f},{xy(i, v)[1]:.1f}" for i, v in enumerate(row))
        parts.append(f'<polyline fill="none" stroke="{col}" stroke-width="2.5" points="{pts}"/>')
        for i, v in enumerate(row):
            x, y = xy(i, v)
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{col}"/>')
    return _svg_wrap(w, h, "".join(parts), theme)


def svg_fan(w, h, categories, p10, p50, p90, theme: Theme) -> str:
    pad_l, pad_r, pad_t, pad_b = 36, 12, 12, 28
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    a, b, c = finite_list(p10), finite_list(p50), finite_list(p90)
    n = min(len(categories), len(a), len(b), len(c))
    cats, a, b, c = categories[:n], a[:n], b[:n], c[:n]
    lo, hi = min(a + b + c), max(a + b + c)
    if hi == lo:
        hi = lo + 1

    def xy(i, v):
        x = pad_l + (i / max(n - 1, 1)) * pw
        y = pad_t + (1 - (v - lo) / (hi - lo)) * ph
        return x, y

    up = " ".join(f"{xy(i, c[i])[0]:.1f},{xy(i, c[i])[1]:.1f}" for i in range(n))
    down = " ".join(f"{xy(i, a[i])[0]:.1f},{xy(i, a[i])[1]:.1f}" for i in range(n - 1, -1, -1))
    mid = " ".join(f"{xy(i, b[i])[0]:.1f},{xy(i, b[i])[1]:.1f}" for i in range(n))
    inner = (
        f'<polygon fill="{theme.accent}" fill-opacity="0.28" stroke="none" points="{up} {down}"/>'
        f'<polyline fill="none" stroke="{theme.accent}" stroke-width="2.5" points="{mid}"/>'
    )
    for i, cat in enumerate(cats):
        x, _ = xy(i, lo)
        inner += f'<text x="{x:.1f}" y="{h - 6}" font-size="14" fill="{theme.muted}" text-anchor="middle">{escape(str(cat))}</text>'
    return _svg_wrap(w, h, inner, theme)


def svg_waterfall(w, h, drivers, theme: Theme) -> str:
    labels = [str(d.get("label") or i) for i, d in enumerate(drivers)]
    vals = finite_list([d.get("value") for d in drivers])
    n = len(vals)
    totals = {i for i, d in enumerate(drivers) if str(d.get("kind") or "").lower() == "total"}
    if not totals:
        totals = {0, n - 1}
    run, spans = 0.0, []
    for i, v in enumerate(vals):
        if i in totals:
            a, b, run = min(0.0, v), max(0.0, v), v
        else:
            a, b = sorted((run, run + v))
            run += v
        spans.append((a, b, v, i in totals))
    lo = min(0.0, min(a for a, _, _, _ in spans))
    hi = max(0.0, max(b for _, b, _, _ in spans)) or 1.0
    pad_l, pad_r, pad_t, pad_b = 16, 16, 16, 32
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    bw = pw / max(n, 1) * 0.62
    gap = pw / max(n, 1)
    parts = []
    for i, (a, b, v, tot) in enumerate(spans):
        x = pad_l + i * gap + (gap - bw) / 2
        y1 = pad_t + (1 - (b - lo) / (hi - lo)) * ph
        y2 = pad_t + (1 - (a - lo) / (hi - lo)) * ph
        col = theme.text if tot else (theme.positive if v >= 0 else theme.negative)
        parts.append(f'<rect x="{x:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(2, y2 - y1):.1f}" fill="{col}"/>')
        parts.append(f'<text x="{x + bw/2:.1f}" y="{h - 8}" font-size="14" fill="{theme.muted}" text-anchor="middle">{escape(labels[i])}</text>')
        parts.append(f'<text x="{x + bw/2:.1f}" y="{y1 - 4:.1f}" font-size="14" fill="{theme.text}" text-anchor="middle">{escape(fmt_num(v))}</text>')
    return _svg_wrap(w, h, "".join(parts), theme)


def svg_scatter(w, h, points, theme: Theme, x_label="X", y_label="Y") -> str:
    pad = 36
    xs = [float(p["x"]) for p in points]
    ys = [float(p["y"]) for p in points]
    minx, maxx = min(xs + [0.0]), max(xs + [1.0])
    miny, maxy = min(ys + [0.0]), max(ys + [1.0])
    if maxx == minx:
        maxx += 1
    if maxy == miny:
        maxy += 1
    midx = (minx + maxx) / 2
    midy = (miny + maxy) / 2
    inner = (
        f'<line x1="{pad}" x2="{w-12}" y1="{(h-pad+pad)/2:.1f}" y2="{(h-pad+pad)/2:.1f}" '
        f'stroke="{theme.border}" stroke-dasharray="4 4"/>'
        f'<line y1="{pad}" y2="{h-pad}" x1="{(w+pad-12)/2:.1f}" x2="{(w+pad-12)/2:.1f}" '
        f'stroke="{theme.border}" stroke-dasharray="4 4"/>'
    )
    # fix mid lines properly
    def xx(v):
        return pad + (v - minx) / (maxx - minx) * (w - pad - 12)
    def yy(v):
        return pad + (1 - (v - miny) / (maxy - miny)) * (h - pad * 2)

    inner = (
        f'<line x1="{pad}" x2="{w-12}" y1="{yy(midy):.1f}" y2="{yy(midy):.1f}" stroke="{theme.border}" stroke-dasharray="4 4"/>'
        f'<line y1="{pad}" y2="{h-pad}" x1="{xx(midx):.1f}" x2="{xx(midx):.1f}" stroke="{theme.border}" stroke-dasharray="4 4"/>'
        f'<text x="{w-8}" y="{yy(midy)-6:.1f}" font-size="14" fill="{theme.muted}" text-anchor="end">{escape(x_label)}</text>'
        f'<text x="{pad+4}" y="{pad+12}" font-size="14" fill="{theme.muted}">{escape(y_label)}</text>'
    )
    for p in points:
        inner += (
            f'<circle cx="{xx(float(p["x"])):.1f}" cy="{yy(float(p["y"])):.1f}" r="7" fill="{theme.accent}"/>'
            f'<text x="{xx(float(p["x"]))+10:.1f}" y="{yy(float(p["y"]))+4:.1f}" font-size="14" fill="{theme.text}">{escape(str(p.get("label") or ""))}</text>'
        )
    return _svg_wrap(w, h, inner, theme)


def svg_heatmap(row_labels, col_labels, values, theme: Theme) -> str:
    rows = [finite_list(r) for r in values]
    flat = [v for r in rows for v in r] or [0.0]
    lo, hi = min(flat), max(flat)
    span = (hi - lo) or 1.0
    cells = []
    cells.append("<th></th>" + "".join(f"<th>{escape(str(c))}</th>" for c in col_labels))
    for i, lab in enumerate(row_labels):
        tds = [f"<th>{escape(str(lab))}</th>"]
        for j, c in enumerate(col_labels):
            v = rows[i][j] if i < len(rows) and j < len(rows[i]) else 0.0
            t = (v - lo) / span
            fill = _mix(theme.surface, theme.accent, 0.15 + 0.85 * t)
            ink = ink_on(fill, theme)
            tds.append(f'<td style="background:{fill};color:{ink}">{escape(fmt_num(v))}</td>')
        cells.append("".join(tds))
    body = "".join(f"<tr>{r}</tr>" for r in cells)
    return f'<table class="heat">{body}</table>'
