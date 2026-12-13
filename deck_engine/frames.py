"""Three more framework pages measured on dense consulting-report slides:

delta   before/after circles joined by a curved growth arrow, in a grid of evidence cells
        (metric head, two values with their years, the rate under the arrow, a source line).
        Use it for growth between two points when the path between them does not matter.
stairs  a stage staircase: each stage is a step that rises and widens, numbered labels joined
        by curved arrows, a depth axis on the left and a breadth axis (point, line, plane, body)
        under it. Use it for a maturity path where both depth and breadth grow.
hub     one subject in the centre, a ring of scenario sectors round it, and named items on
        both sides that each say what is done for that scenario. Use it for coverage: many
        scenarios serving one group.

Geometry is one SVG (a listed picture in PPTX); every label and number is a native text box.

    {"type": "diagram", "diagram": "delta", "cols": 3, "items": [
        {"title": "Parcel volume", "unit": "m per day", "from": {"label": "2019", "value": "1.5"},
         "to": {"label": "2025", "value": "12.1"}, "rate": "CAGR 30%", "note": "Source: ..."}]}
    {"type": "diagram", "diagram": "stairs", "stages": [{"label": "Basic IT", "text": "..."}],
     "x": {"label": "breadth", "marks": [{"char": "P", "label": "scene"}]},
     "y": {"label": "depth", "levels": [{"icon": "flow", "label": "process"}]}}
    {"type": "diagram", "diagram": "hub", "center": {"label": "Resident", "icon": "user"},
     "sectors": ["School", "Home", "Transit"], "items": [{"title": "Smart school", "text": "..."}]}
"""
from __future__ import annotations

import math

from .util import esc, rich, mix, on_color, text_width, est_lines

KINDS = ("delta", "stairs", "hub")


def render(spec, w, h, st):
    kind = spec.get("diagram")
    out = {"delta": _delta, "stairs": _stairs, "hub": _hub}[kind](spec, w, h, st)
    return out.replace("<svg width=", '<svg data-x="pic" width=')


def _abs(x, y, w, h, inner, style="", mark="text", bg=None):
    b = f' data-bg="{bg}"' if bg else ""
    return (f'<div data-x="{mark}"{b} style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;width:{w:.1f}px;'
            f'height:{h:.1f}px;{style}">{inner}</div>')


def _ico(name, px, color, st=None):
    from . import icons
    iset = getattr(st, "icon_set", "house") if st is not None else "house"
    return icons.svg(name, px, color, 1.8, icon_set=iset) if name else ""


def _arrow_defs(col, mid="a"):
    return (f'<defs><marker id="m{mid}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker></defs>')


def _grey(st, t):
    return mix(st.c["paper"], st.c["ink"], t)


# ---------------------------------------------------------------- delta: before/after circles

def _delta(spec, w, h, st):
    items = [i for i in spec.get("items", []) if isinstance(i, dict)]
    n = max(len(items), 1)
    cols = int(spec.get("cols") or (3 if n >= 5 else n))
    cols = max(1, min(cols, n))
    rows = math.ceil(n / cols)
    gap = 14.0
    cw = (w - gap * (cols - 1)) / cols
    ch = (h - gap * (rows - 1)) / rows
    acc, ink, muted, line = st.c["accent"], st.c["ink"], st.c["muted"], st.c["line"]
    sm, body = st.t["small"], st.t["body"]
    head_h = sm * 1.35 + 14
    svg = [f'<svg width="{w:.0f}" height="{h:.0f}" style="position:absolute;left:0;top:0">', _arrow_defs(acc, "d")]
    out = []
    for k, it in enumerate(items):
        r_, c_ = divmod(k, cols)
        x, y = c_ * (cw + gap), r_ * (ch + gap)
        note = it.get("note")
        note_h = (sm - 1) * 1.4 + 6 if note else 0
        # cell frame and tinted head
        svg.append(f'<rect x="{x + .5:.1f}" y="{y + .5:.1f}" width="{cw - 1:.1f}" height="{ch - 1:.1f}" fill="{st.c["paper"]}" stroke="{line}"/>')
        head_bg = mix(st.c["paper"], acc, .10)
        svg.append(f'<rect x="{x + 1:.1f}" y="{y + 1:.1f}" width="{cw - 2:.1f}" height="{head_h:.1f}" fill="{head_bg}"/>')
        unit = f'<span style="font-weight:400;color:{muted}">（{esc(it["unit"])}）</span>' if it.get("unit") else ""
        # one inline run (not flex items), so PowerPoint keeps title and unit on one line
        out.append(_abs(x + 12, y + 1 + (head_h - sm * 1.25) / 2, cw - 16, sm * 1.25,
                        f'{rich(it.get("title", ""))}{unit}',
                        f"font-weight:700;color:{_deep(acc)};font-size:{sm}px;line-height:1.25;white-space:nowrap;overflow:hidden",
                        bg=head_bg))
        # circles: the group (years, circles, rate, note) is centred in the room under the head
        lab_h = sm * 1.3
        rate_h = sm * 1.4 + 4
        n_h = (sm * 1.4 + 6) if note else 0
        room = ch - head_h - 16
        ser = [v for v in (it.get("series") or []) if isinstance(v, (int, float))]
        ser_h = min(110.0, room * 0.36) if len(ser) >= 2 and room > 210 else 0.0
        room -= ser_h
        d = max(44.0, min(room - lab_h - rate_h - n_h - 14, cw * 0.36))
        r1, r2 = d * 0.42, d * 0.5
        group = lab_h + 4 + 2 * r2 + rate_h + n_h
        gy = y + head_h + 8 + max(0.0, (room - group) / 2)
        cy = gy + lab_h + 4 + r2
        x1, x2 = x + cw * 0.24, x + cw * 0.76
        fr, to = it.get("from") or {}, it.get("to") or {}
        svg.append(f'<circle cx="{x1:.1f}" cy="{cy:.1f}" r="{r1:.1f}" fill="{_grey(st, .04)}" stroke="{_grey(st, .30)}" stroke-width="2"/>')
        svg.append(f'<circle cx="{x2:.1f}" cy="{cy:.1f}" r="{r2:.1f}" fill="{mix(st.c["paper"], acc, .08)}" stroke="{acc}" stroke-width="3"/>')
        ax1, ax2 = x1 + r1 + 6, x2 - r2 - 6
        lift = min(26.0, (ax2 - ax1) * 0.25)
        svg.append(f'<path d="M{ax1:.1f},{cy:.1f} Q{(ax1 + ax2) / 2:.1f},{cy - lift * 2:.1f} {ax2:.1f},{cy - 4:.1f}" fill="none" '
                   f'stroke="{acc}" stroke-width="3" marker-end="url(#md)"/>')
        for cx_, r, v, big in ((x1, r1, fr, False), (x2, r2, to, True)):
            val = str(v.get("value", ""))
            px = min(r * 0.62, (2 * r - 10) / max(1.0, text_width(val, 1, True)))
            out.append(_abs(cx_ - r, cy - r, 2 * r, 2 * r, esc(val),
                            f"display:flex;align-items:center;justify-content:center;font-family:var(--f-num);font-weight:700;"
                            f"font-size:{max(14, px):.0f}px;line-height:1;color:{acc if big else ink}"))
            if v.get("label"):
                out.append(_abs(cx_ - cw * 0.2, cy - r - lab_h - 2, cw * 0.4, lab_h, esc(v["label"]),
                                f"text-align:center;font-size:{sm}px;line-height:1.3;color:{muted}"))
        if it.get("rate"):
            rw = (ax2 - ax1) + 30
            out.append(_abs((ax1 + ax2) / 2 - rw / 2, cy + 4, rw, sm * 1.35, esc(it["rate"]),
                            f"text-align:center;font-weight:700;font-size:{sm}px;line-height:1.3;color:{acc};white-space:nowrap"))
        if ser_h:
            # the path between the two points: small columns, the last one in the accent
            bx0, bw_ = x + 18, cw - 36
            by1 = y + ch - 12 - sm * 1.3
            top_ = by1 - ser_h + 18
            hi = max(ser) or 1
            k_ = len(ser)
            gap_ = bw_ / k_ * 0.28
            cwid = (bw_ - gap_ * (k_ - 1)) / k_
            svg.append(f'<line x1="{bx0:.1f}" y1="{by1:.1f}" x2="{bx0 + bw_:.1f}" y2="{by1:.1f}" stroke="{_grey(st, .25)}"/>')
            labels = it.get("series_labels") or []
            for q, v in enumerate(ser):
                bh_ = max(2.0, (by1 - top_) * v / hi)
                bx = bx0 + q * (cwid + gap_)
                svg.append(f'<rect x="{bx:.1f}" y="{by1 - bh_:.1f}" width="{cwid:.1f}" height="{bh_:.1f}" '
                           f'fill="{acc if q == k_ - 1 else _grey(st, .18)}"/>')
                if q in (0, k_ - 1) or k_ <= 6:
                    out.append(_abs(bx - 10, by1 - bh_ - sm * 1.25, cwid + 20, sm * 1.2, esc(f"{v:,.10g}"),
                                    f"text-align:center;font-family:var(--f-num);font-size:{sm - 1}px;line-height:1.2;"
                                    f"color:{acc if q == k_ - 1 else muted};white-space:nowrap"))
                if q < len(labels) and (q in (0, k_ - 1) or k_ <= 6):
                    out.append(_abs(bx - 14, by1 + 3, cwid + 28, sm * 1.25, esc(labels[q]),
                                    f"text-align:center;font-size:{sm - 1}px;line-height:1.2;color:{muted};white-space:nowrap"))
        if note:
            out.append(_abs(x + 10, cy + r2 + rate_h - sm * 1.2, cw - 20, sm * 1.4 + 4, rich(note),
                            f"text-align:center;font-size:{sm}px;line-height:1.4;color:{ink};white-space:nowrap;overflow:hidden"))
    svg.append("</svg>")
    return f'<div class="diagram dg-delta" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(svg)}{"".join(out)}</div>'


def _deep(hx):
    from .util import hex_rgb
    r, g, b = hex_rgb(hx)
    return "#{:02X}{:02X}{:02X}".format(int(r * .72), int(g * .72), int(b * .72))


# ---------------------------------------------------------------- stairs: maturity staircase

def _stairs(spec, w, h, st):
    stages = [s if isinstance(s, dict) else {"label": str(s)} for s in spec.get("stages", [])]
    n = max(len(stages), 1)
    xa, ya = spec.get("x") or {}, spec.get("y") or {}
    marks = [m if isinstance(m, dict) else {"char": str(m)} for m in xa.get("marks", [])]
    levels = [l if isinstance(l, dict) else {"label": str(l)} for l in ya.get("levels", [])]
    acc, ink, muted = st.c["accent"], st.c["ink"], st.c["muted"]
    sm, body, h3 = st.t["small"], st.t["body"], st.t["h3"]
    left = 150.0 if levels else 40.0
    bottom = (sm * 1.3 * 2 + 30) if marks else 30.0
    top = 30.0
    pw, ph = w - left - 60, h - top - bottom
    sw = pw / n
    sh = ph / (n + 0.4)
    svg = [f'<svg width="{w:.0f}" height="{h:.0f}" style="position:absolute;left:0;top:0">', _arrow_defs(acc, "s"),
           f'<defs><marker id="mg" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
           f'<path d="M0,0 L10,5 L0,10 z" fill="{_grey(st, .45)}"/></marker></defs>']
    out = []
    base = top + ph
    # axes
    svg.append(f'<line x1="{left - 10:.0f}" y1="{base:.0f}" x2="{w - 10:.0f}" y2="{base:.0f}" stroke="{_grey(st, .45)}" stroke-width="2" marker-end="url(#mg)"/>')
    svg.append(f'<line x1="{left - 10:.0f}" y1="{base:.0f}" x2="{left - 10:.0f}" y2="{top - 10:.0f}" stroke="{_grey(st, .45)}" stroke-width="2" marker-end="url(#mg)"/>')
    if ya.get("label"):
        out.append(_abs(left - 10 - 6, top - 34, 220, sm * 1.4, esc(ya["label"]), f"font-size:{sm}px;color:{muted};line-height:1.4;white-space:nowrap"))
    if xa.get("label"):
        out.append(_abs(w - 220, base + 14 + sm * 1.9 + 8, 210, sm * 1.4, esc(xa["label"]),
                        f"font-size:{sm}px;color:{muted};line-height:1.4;text-align:right;white-space:nowrap"))
    # steps: each rises one level and runs to the right edge, back steps lighter
    lab_pos = []
    for i, sg in enumerate(stages):
        x0 = left + i * sw
        y0 = base - (i + 1) * sh
        fill = mix(st.c["paper"], st.c["ink"], 0.05 + 0.035 * i)
        svg.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{left + pw - x0:.1f}" height="{(i + 1) * sh:.1f}" fill="{fill}" '
                   f'stroke="#FFFFFF" stroke-width="2"/>')
        svg.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{left + pw - x0:.1f}" height="4" fill="{mix(st.c["paper"], acc, .25 + .2 * i / max(n - 1, 1))}"/>')
        # number and label sit on the step's top edge
        d = 34.0
        lx, ly = x0 + 16, y0 + 14
        last = i == n - 1
        col = acc
        out.append(_abs(lx, ly, d, d, esc(sg.get("n", i + 1)),
                        f"border-radius:50%;background:{col};color:{on_color(col)};display:flex;align-items:center;justify-content:center;"
                        f"font-family:var(--f-num);font-weight:700;font-size:{sm}px;line-height:1", mark="text", bg=col))
        out.append(_abs(lx + d + 10, ly - 2, sw - d - 36, h3 * 1.35, rich(sg.get("label", "")),
                        f"font-weight:800;font-size:{h3}px;line-height:1.3;color:{acc if last else ink};white-space:nowrap",
                        bg=fill))
        lab_pos.append((lx + d + 10 + min(sw - d - 36, text_width(str(sg.get("label", "")), h3, True)), ly + d / 2))
        if sg.get("text"):
            th = (i + 1) * sh - (ly - y0) - d - 18
            out.append(_abs(lx, ly + d + 10, sw - 32, max(sm * 1.5, th), rich(sg["text"]),
                            f"font-size:{sm}px;line-height:1.45;color:{ink};overflow:hidden", bg=fill))
    # curved arrows from each label to the next number
    for i in range(n - 1):
        (ax, ay) = lab_pos[i]
        bx, by = left + (i + 1) * sw + 12, base - (i + 2) * sh + 14 + 17
        if bx - ax < 30:
            continue
        svg.append(f'<path d="M{ax + 8:.1f},{ay:.1f} Q{(ax + bx) / 2:.1f},{ay - 4:.1f} {bx - 4:.1f},{by:.1f}" fill="none" stroke="{acc}" '
                   f'stroke-width="3" marker-end="url(#ms)"/>')
    # breadth marks under the axis: a diamond with one character, a label under it
    if marks:
        mw = pw / len(marks)
        for j, m in enumerate(marks):
            mx = left + mw * (j + .5)
            dd = sm * 1.9
            svg.append(f'<rect x="{mx - dd / 2:.1f}" y="{base + 10:.1f}" width="{dd:.1f}" height="{dd:.1f}" fill="{st.c["paper"]}" '
                       f'stroke="{_grey(st, .35)}" stroke-width="1.5" transform="rotate(45 {mx:.1f} {base + 10 + dd / 2:.1f})"/>')
            out.append(_abs(mx - dd / 2, base + 10, dd, dd, esc(m.get("char", "")),
                            f"display:flex;align-items:center;justify-content:center;font-weight:800;font-size:{sm}px;color:{ink};line-height:1"))
            if m.get("label"):
                out.append(_abs(mx + dd / 2 + 10, base + 10, mw / 2 - dd / 2 - 14, dd, esc(m["label"]),
                                f"display:flex;align-items:center;font-size:{sm}px;color:{muted};white-space:nowrap"))
    # depth levels on the left: icon badge + label, bottom up
    if levels:
        lh_ = ph / len(levels)
        for j, lv in enumerate(levels):
            cy = base - lh_ * (j + .5)
            dd = min(58.0, lh_ * .55)
            svg.append(f'<circle cx="{left / 2 - 10:.1f}" cy="{cy - 10:.1f}" r="{dd / 2:.1f}" fill="{st.c["paper"]}" stroke="{_grey(st, .25)}" stroke-width="1.5"/>')
            if lv.get("icon"):
                out.append(_abs(left / 2 - 10 - dd * .3, cy - 10 - dd * .3, dd * .6, dd * .6, _ico(lv["icon"], dd * .6, _grey(st, .55), st), mark="pic"))
            out.append(_abs(4, cy - 10 + dd / 2 + 2, left - 28, sm * 1.35, esc(lv.get("label", "")),
                            f"text-align:center;font-weight:700;font-size:{sm}px;line-height:1.3;color:{ink};white-space:nowrap"))
    svg.append("</svg>")
    return f'<div class="diagram dg-stairs" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(svg)}{"".join(out)}</div>'


# ---------------------------------------------------------------- hub: scenarios round one subject

def _hub(spec, w, h, st):
    center = spec.get("center") or {}
    if isinstance(center, str):
        center = {"label": center}
    sectors = [s if isinstance(s, dict) else {"label": str(s)} for s in spec.get("sectors", [])]
    items = [i if isinstance(i, dict) else {"title": str(i)} for i in spec.get("items", [])]
    acc, ink, muted = st.c["accent"], st.c["ink"], st.c["muted"]
    sm, body = st.t["small"], st.t["body"]
    R = min(h * 0.47, w * 0.19)
    cx, cy = w / 2, h / 2
    r0 = R * 0.36                 # centre disc
    r1 = R * 0.62                 # inner ring (needs) ends
    svg = [f'<svg width="{w:.0f}" height="{h:.0f}" style="position:absolute;left:0;top:0">']
    out = []
    m = max(len(sectors), 1)
    # outer sectors, alternating greys, a white gap between them
    for k, sc in enumerate(sectors):
        a0 = -math.pi / 2 + 2 * math.pi * k / m + 0.02
        a1 = -math.pi / 2 + 2 * math.pi * (k + 1) / m - 0.02
        fill = _grey(st, .10 if k % 2 else .06)
        p = [(cx + R * math.cos(a0), cy + R * math.sin(a0)), (cx + R * math.cos(a1), cy + R * math.sin(a1)),
             (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1)), (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0))]
        large = 1 if a1 - a0 > math.pi else 0
        svg.append(f'<path d="M{p[0][0]:.1f},{p[0][1]:.1f} A{R:.1f},{R:.1f} 0 {large} 1 {p[1][0]:.1f},{p[1][1]:.1f} '
                   f'L{p[2][0]:.1f},{p[2][1]:.1f} A{r1:.1f},{r1:.1f} 0 {large} 0 {p[3][0]:.1f},{p[3][1]:.1f} Z" fill="{fill}"/>')
        am = (a0 + a1) / 2
        rm = (R + r1) / 2
        tx, ty = cx + rm * math.cos(am), cy + rm * math.sin(am)
        bw = (R - r1) * 1.25
        lab = str(sc.get("label", ""))
        if sc.get("icon"):
            ip = min(30.0, (R - r1) * .34)
            out.append(_abs(tx - ip / 2, ty - ip - 1, ip, ip, _ico(sc["icon"], ip, _grey(st, .6), st), mark="pic"))
            out.append(_abs(tx - bw / 2, ty + 1, bw, sm * 1.3, esc(lab),
                            f"text-align:center;font-weight:700;font-size:{sm}px;line-height:1.3;color:{ink};white-space:nowrap", bg=fill))
        else:
            out.append(_abs(tx - bw / 2, ty - sm * .65, bw, sm * 1.3, esc(lab),
                            f"text-align:center;font-weight:700;font-size:{sm}px;line-height:1.3;color:{ink};white-space:nowrap", bg=fill))
    # inner ring: a thin accent tint, then the centre disc
    svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r1 - 3:.1f}" fill="{mix(st.c["paper"], acc, .07)}" stroke="{mix(st.c["paper"], acc, .35)}" '
               f'stroke-width="1.5" stroke-dasharray="4 4"/>')
    svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r0:.1f}" fill="{acc}"/>')
    svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r0 - 6:.1f}" fill="none" stroke="#FFFFFF" stroke-opacity=".5" stroke-width="2"/>')
    ring = [s for s in spec.get("ring", [])]
    for k, t in enumerate(ring):
        a = -math.pi / 2 + 2 * math.pi * (k + .5) / max(len(ring), 1)
        rr = (r0 + r1) / 2 - 2
        tx, ty = cx + rr * math.cos(a), cy + rr * math.sin(a)
        out.append(_abs(tx - 30, ty - sm * .65, 60, sm * 1.3, esc(t),
                        f"text-align:center;font-size:{sm - 1}px;line-height:1.3;color:{_deep(acc)};white-space:nowrap"))
    ip = r0 * .7
    if center.get("icon"):
        out.append(_abs(cx - ip / 2, cy - ip * .78, ip, ip, _ico(center["icon"], ip, "#FFFFFF", st), mark="pic"))
    out.append(_abs(cx - r0 * .9, cy + (ip * .22 if center.get("icon") else -body * .7), r0 * 1.8, body * 1.4, rich(center.get("label", "")),
                    f"text-align:center;font-weight:800;font-size:{body}px;line-height:1.4;color:{on_color(acc)};white-space:nowrap", bg=acc))
    # items: half on each side, a tinted head that fades toward the wheel, one line under it
    half = math.ceil(len(items) / 2)
    sides = (items[:half], items[half:])
    names = [str(sc.get("label", "")) for sc in sectors]
    if items and all(str(it.get("title", "")) in names for it in items):
        # each item sits on its sector's side, ordered top to bottom like the sectors
        ang = {nm: -math.pi / 2 + 2 * math.pi * (k + .5) / m for k, nm in enumerate(names)}
        right_ = sorted([it for it in items if math.cos(ang[it["title"]]) > 1e-6], key=lambda it: math.sin(ang[it["title"]]))
        left_ = sorted([it for it in items if math.cos(ang[it["title"]]) <= 1e-6], key=lambda it: math.sin(ang[it["title"]]))
        sides = (left_, right_)
    col_w = cx - R - 40
    for s, group in enumerate(sides):
        if not group:
            continue
        slot = h / len(group)
        for j, it in enumerate(group):
            yy = slot * j + slot / 2
            right = s == 1
            x0 = cx + R + 40 if right else 0
            hh = sm * 1.4 + 8
            fade = (f"linear-gradient(90deg,{mix(st.c['paper'], acc, .0)},{mix(st.c['paper'], acc, .16)})" if not right
                    else f"linear-gradient(90deg,{mix(st.c['paper'], acc, .16)},{mix(st.c['paper'], acc, .0)})")
            n_lines = est_lines(str(it.get("text", "")), sm, col_w - 8) if it.get("text") else 0
            block = hh + (n_lines * sm * 1.4 + 4 if n_lines else 0)
            ty = yy - block / 2
            al = "right" if not right else "left"
            out.append(_abs(x0, ty, col_w, hh, rich(it.get("title", "")),
                            f"background:{fade};display:flex;align-items:center;justify-content:{'flex-end' if not right else 'flex-start'};"
                            f"padding:0 12px;font-weight:800;font-size:{sm + 1}px;color:{acc};line-height:1.2", mark="text"))
            if it.get("text"):
                out.append(_abs(x0, ty + hh + 4, col_w, n_lines * sm * 1.4 + 2, rich(it["text"]),
                                f"text-align:{al};font-size:{sm}px;line-height:1.4;color:{ink};padding:0 12px"))
            # a thin leader from the item to the wheel
            lx0 = col_w if not right else x0
            ang = math.atan2(yy - cy, (lx0 - cx))
            ex, ey = cx + (R + 6) * math.cos(ang), cy + (R + 6) * math.sin(ang)
            svg.append(f'<line x1="{lx0 + (6 if not right else -6):.1f}" y1="{yy - block / 2 + hh / 2:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                       f'stroke="{_grey(st, .25)}" stroke-width="1" stroke-dasharray="3 3"/>')
    svg.append("</svg>")
    return f'<div class="diagram dg-hub" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(svg)}{"".join(out)}</div>'
