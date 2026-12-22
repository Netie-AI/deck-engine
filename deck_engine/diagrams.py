"""Frameworks as HTML/SVG: cycle (iron triangle), pyramid / funnel, process chevrons,
2x2 matrix, house (goal / shifts / process / foundation). Text stays HTML so it is
native text in PPTX; only the geometry is SVG."""
from __future__ import annotations

import math

from .util import contrast, on_color, esc, rich, mix, est_lines, plain, text_width

KINDS = ("cycle", "pyramid", "funnel", "process", "matrix", "house", "layers", "arch", "delta", "stairs", "hub", "treemap",
         "swimlane", "decision", "org", "fishbone", "mindmap", "venn", "onion", "versus", "roadmap")


def render(spec: dict, w: float, h: float, st) -> str:
    kind = spec.get("diagram", "process")
    if kind not in KINDS:
        raise ValueError(f"diagram '{kind}' not in {KINDS}")
    if kind == "arch":                      # layered architecture: its own module, boxes only (no SVG)
        from . import arch
        return arch.render(spec, w, h, st)
    if kind in ("delta", "stairs", "hub"):  # before/after circles, maturity staircase, scenario hub
        from . import frames
        return frames.render(spec, w, h, st)
    from . import diagrams_more
    if kind in diagrams_more.KINDS:         # words as lanes, trees, causes, rings, sides, phases: native shapes only
        return diagrams_more.render(spec, w, h, st)
    out = {"cycle": _cycle, "pyramid": _pyramid, "funnel": _pyramid, "process": _process,
           "matrix": _matrix, "house": _house, "layers": _layers, "treemap": _treemap}[kind](spec, w, h, st)
    # geometry-only SVG becomes a picture in PPTX; every label stays a native text box on top
    return out.replace("<svg width=", '<svg data-x="pic" width=')


def _ico(name, px, color, st=None):
    """A line icon (icons.py) inline in a diagram label; a listed picture in PPTX."""
    from . import icons
    iset = getattr(st, "icon_set", "house") if st is not None else "house"
    return f'<span class="dg-ico">{icons.svg(name, px, color, 1.8, icon_set=iset)}</span>' if name else ""


def _abs(x, y, w, h, inner, cls="", style="", bg=None):
    """bg names the colour the text sits on when that colour comes from an SVG shape (for the contrast check)."""
    b = f' data-bg="{bg}"' if bg else ""
    return f'<div class="{cls}"{b} style="position:absolute;left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px;{style}">{inner}</div>'


def _txt(title, text, st, align="left", inv=False, size=None):
    col = "#FFFFFF" if inv else "var(--ink)"
    mcol = "rgba(255,255,255,.85)" if inv else "var(--muted)"
    t = f'<div data-x="text" class="dg-t" style="text-align:{align};color:{col};font-size:calc({size or st.t["h3"]}px*var(--fit,1))">{rich(title)}</div>' if title else ""
    b = f'<div data-x="text" class="dg-b" style="text-align:{align};color:{mcol}">{rich(text)}</div>' if text else ""
    return t + b


# ---------------------------------------------------------------- cycle / iron triangle

def _cycle(spec, w, h, st):
    nodes = spec.get("nodes", [])
    n = len(nodes)
    center = spec.get("center", "")
    side_notes = any(nd.get("text") for nd in nodes)
    dw = min(h * 1.0, w * (0.5 if side_notes else 0.95))
    cx, cy = (w / 2 if not side_notes else w * 0.5), h / 2
    R = dw * 0.34
    r = dw * 0.13
    svg = [f'<svg width="{w:.0f}" height="{h:.0f}" style="position:absolute;left:0;top:0">']
    svg.append(f'<defs><marker id="arr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
               f'<path d="M0,0 L10,5 L0,10 z" fill="{st.c["accent"]}"/></marker></defs>')
    svg.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{R:.0f}" fill="none" stroke="{st.c["accent_soft"] if not st.dark else st.c["line"]}" stroke-width="{r * 0.9:.0f}"/>')
    pts = [(cx + R * math.cos(-math.pi / 2 + 2 * math.pi * i / n), cy + R * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i in range(n)]
    for i in range(n):
        a1 = -math.pi / 2 + 2 * math.pi * i / n + 0.42
        a2 = -math.pi / 2 + 2 * math.pi * (i + 1) / n - 0.42
        x1, y1 = cx + R * math.cos(a1), cy + R * math.sin(a1)
        x2, y2 = cx + R * math.cos(a2), cy + R * math.sin(a2)
        svg.append(f'<path d="M{x1:.1f},{y1:.1f} A{R:.1f},{R:.1f} 0 0 1 {x2:.1f},{y2:.1f}" fill="none" stroke="{st.c["accent"]}" stroke-width="3" marker-end="url(#arr)"/>')
    for (x, y) in pts:
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{st.c["accent"]}"/>')
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * 0.84:.1f}" fill="none" stroke="#FFFFFF" stroke-opacity=".5" stroke-width="2"/>')
    if center:
        svg.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{R * 0.46:.0f}" fill="{st.c["paper"] if not st.dark else st.c["card"]}" stroke="{st.c["accent"]}" stroke-width="2"/>')
    svg.append("</svg>")
    out = ["".join(svg)]
    for (x, y), nd in zip(pts, nodes):
        out.append(_abs(x - r, y - r * 0.55, 2 * r, r * 1.1,
                        f'<div data-x="text" class="dg-node" style="color:{on_color(st.c["accent"])};font-size:calc({max(st.t["small"], int(r * 0.26))}px*var(--fit,1))">{rich(nd.get("label", ""))}</div>'
                        + (f'<div data-x="text" class="dg-sub" style="color:{on_color(st.c["accent"])}">{esc(nd.get("sub", ""))}</div>' if nd.get("sub") else ""),
                        "dg-center", bg=st.c["accent"]))
    if center:
        out.append(_abs(cx - R * 0.42, cy - R * 0.25, R * 0.84, R * 0.5,
                        f'<div data-x="text" class="dg-core" style="font-size:calc({st.t["h3"] + 4}px*var(--fit,1))">{rich(center)}</div>', "dg-center",
                        bg=st.c["paper"] if not st.dark else st.c["card"]))
    if side_notes:
        nw = (w - dw) / 2 - 12
        for (x, y), nd in zip(pts, nodes):
            if not nd.get("text"):
                continue
            right = x >= cx - 2
            nx = (cx + dw / 2 + 8) if right else 0
            if abs(x - cx) < 4:  # top node: put note on the right of the node
                nx = x + r + 24
            ny = y - r
            out.append(_abs(nx, ny, nw, 2 * r + 20,
                            f'<div class="dg-note {"r" if right else "l"}" data-fit>{_txt("", nd["text"], st)}</div>'))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- pyramid / funnel

def _pyramid(spec, w, h, st):
    levels = spec.get("levels", [])
    n = max(len(levels), 1)
    funnel = spec.get("diagram") == "funnel"
    if any(l.get("text") for l in levels):   # the shape takes what its notes leave: short notes ("1,000") a wide shape
        note = max(text_width(plain(str(l.get(k) or "")), st.t["body"] * 1.3) for l in levels for k in ("title", "text"))
        shape_w = min(w * 0.7, max(w * 0.42, w - note - 60))
    else:
        shape_w = w * 0.9
    gap = 6
    lh = (h - gap * (n - 1)) / n
    out = [f'<svg width="{shape_w:.0f}" height="{h:.0f}" style="position:absolute;left:0;top:0">']
    cols, mid, px = [], [], st.t["body"]
    two = lh >= 2 * 1.2 * px + 8                       # room for a label in two lines
    word = lambda i: text_width(plain(str(levels[i].get("label") or "")), px, True) / (2 if two else 1) + (px if two else 0) + 14 if i < len(levels) else 0      # noqa: E731
    top = 0.18                                         # white words beside a narrow tip cannot be read: a longer label gets a blunter tip
    if not funnel:
        for i in range(n):
            c = (i + 0.5) / n
            top = max(top, min(0.6, (word(i) / shape_w - c) / (1 - c)))
    for i in range(n):
        t0 = i / n
        t1 = (i + 1) / n
        if funnel:
            wt, wb = shape_w * (1 - 0.55 * t0), shape_w * (1 - 0.55 * t1)
        else:
            wt, wb = shape_w * (top + (1 - top) * t0), shape_w * (top + (1 - top) * t1)
        mid.append((wt + wb) / 2)
        y0 = i * (lh + gap)
        col = mix(st.c["accent"], st.c["paper"], 0.12 * i) if not funnel else mix(st.c["accent"], st.c["paper"], 0.1 * i)
        cols.append(col)
        x0t, x0b = (shape_w - wt) / 2, (shape_w - wb) / 2
        out.append(f'<polygon points="{x0t:.1f},{y0:.1f} {x0t + wt:.1f},{y0:.1f} {x0b + wb:.1f},{y0 + lh:.1f} {x0b:.1f},{y0 + lh:.1f}" fill="{col}"/>')
    out.append("</svg>")
    for i, lv in enumerate(levels):
        y0 = i * (lh + gap)
        bgc = cols[i] if i < len(cols) else st.c["accent"]
        tc = on_color(bgc)
        bw = shape_w * 0.6 if text_width(plain(str(lv.get("label") or "")), px, True) <= min(mid[i] - 8, shape_w * 0.6) else min(mid[i] - 6, shape_w * 0.9)
        out.append(_abs((shape_w - bw) / 2, y0, bw, lh,
                        f'<div data-x="text" class="dg-node" style="color:{tc};font-size:calc({st.t["body"]}px*var(--fit,1))">{rich(lv.get("label", ""))}</div>', "dg-center",
                        bg=cols[i] if i < len(cols) else None))
        if lv.get("text"):
            out.append(_abs(shape_w + 24, y0, w - shape_w - 24, lh,
                            f'<div class="dg-level" data-fit data-grow>{_txt(lv.get("title", ""), lv["text"], st, size=st.t["body"])}</div>'))
            out.append(f'<div class="dg-dot" style="position:absolute;left:{shape_w + 6:.0f}px;top:{y0 + lh / 2 - 1:.0f}px;width:14px;height:2px;background:var(--line)"></div>')
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- process chevrons

def _process(spec, w, h, st):
    steps = spec.get("steps", [])
    n = max(len(steps), 1)
    tip = 22
    sw = (w + tip * (n - 1) * 0.0) / n
    head_h = min(64, h * 0.22)
    if head_h < 42:                     # a low band: the arrows get room for their words when the lists below leave it
        fs = st.t["body"]
        need = max([sum(est_lines(str(x), fs, sw - 40) for x in s.get("items") or [s.get("text") or ""]) * fs * 1.6 + (46 if s.get("icon") else 0) for s in steps] + [0])
        head_h = max(head_h, min(42, h - 14 - need))
    out = []
    svg = [f'<svg width="{w:.0f}" height="{head_h:.0f}" style="position:absolute;left:0;top:0">']
    pcols = []
    for i in range(n):
        x0 = i * sw
        x1 = x0 + sw - 6
        notch = tip if i > 0 else 0
        col = st.c["accent"] if (i == spec.get("active", n - 1) or spec.get("all_accent")) else mix(st.c["accent"], st.c["paper"], 0.35 + 0.08 * (n - i))
        if st.dark:
            col = st.c["accent"] if i == spec.get("active", n - 1) else st.c["accent_soft"]
        pcols.append(col)
        svg.append(f'<polygon points="{x0:.1f},0 {x1 - tip:.1f},0 {x1:.1f},{head_h / 2:.1f} {x1 - tip:.1f},{head_h:.1f} {x0:.1f},{head_h:.1f} {x0 + notch:.1f},{head_h / 2:.1f}" fill="{col}"/>')
    svg.append("</svg>")
    out.append("".join(svg))
    for i, s in enumerate(steps):
        x0 = i * sw
        out.append(_abs(x0 + (tip if i else 10), 0, sw - tip * 2 - 6, head_h,
                        f'<div data-x="text" class="dg-node" style="color:{on_color(pcols[i]) if i < len(pcols) else "#FFFFFF"};font-size:calc({st.t["body"]}px*var(--fit,1))">{rich(s.get("label", ""))}</div>', "dg-center",
                        bg=pcols[i] if i < len(pcols) else None))
        body = ""
        if s.get("items"):
            body = '<ul class="dg-list">' + "".join(f'<li data-x="text">{rich(it)}</li>' for it in s["items"]) + "</ul>"
        elif s.get("text"):
            body = f'<div data-x="text" class="dg-b">{rich(s["text"])}</div>'
        if s.get("icon"):
            if getattr(st, "preset", None) and h >= 220:
                from . import blocks as B
                body = f'<div class="dg-step-ico">{B.icon_html(s["icon"], 72, st, "accent")}</div>' + body
            else:
                body = f'<div class="dg-step-ico">{_ico(s["icon"], 38, st.c["accent"], st)}</div>' + body
        if body:
            out.append(_abs(x0 + 4, head_h + 14, sw - 18, h - head_h - 14, f'<div class="dg-col" data-fit data-grow>{body}</div>'))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- 2x2 matrix

def _matrix(spec, w, h, st):
    cells = (spec.get("cells") or spec.get("items") or [])[:4]       # the field reference says items
    xl, yl = spec.get("x_label", ""), spec.get("y_label", "")
    lh = round(st.t["foot"] * 1.4)          # one line of axis label
    pad = max(34, lh + 14)                  # the axis gutter: left of the cells and under them
    cw, ch = (w - pad) / 2, (h - pad) / 2
    out = []
    for i, c in enumerate(cells):
        x = pad + (i % 2) * cw
        y = (i // 2) * ch
        hot = i == spec.get("highlight", 1)
        bg = st.c["accent"] if hot else st.c["card"]
        out.append(_abs(x + 4, y + 4, cw - 8, ch - 8,
                        f'<div class="dg-cell" data-fit>{_txt(c.get("title", ""), c.get("text", ""), st, inv=hot and not st.dark)}</div>',
                        "", f"background:{bg};border-radius:var(--radius);padding:18px 20px" + (";" if not hot else "")))
    if xl:
        out.append(f'<div data-x="text" class="dg-axis" style="position:absolute;left:{pad}px;top:{h - pad + (pad - lh) / 2:.0f}px;width:{w - pad:.0f}px;'
                   f'height:{lh}px;line-height:{lh}px;text-align:center;white-space:nowrap">{esc(xl)} &#8594;</div>')
    if yl:
        # Turned a quarter left and centred in the gutter beside the cells: a box as long as the cells
        # are tall, one line thick, rotated about its own centre (PPTX reads the turn as a 270 rotation).
        ln = h - pad
        cx, cy = pad / 2, ln / 2
        out.append(f'<div data-x="text" class="dg-axis" style="position:absolute;left:{cx - ln / 2:.0f}px;top:{cy - lh / 2:.0f}px;width:{ln:.0f}px;'
                   f'height:{lh}px;line-height:{lh}px;text-align:center;white-space:nowrap;transform:rotate(-90deg)">{esc(yl)} &#8594;</div>')
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- treemap (parts of a whole, by area)

def _squarify(vals, x, y, w, h):
    """Squarified treemap (Bruls et al.): rectangles for vals (sorted largest first) inside x,y,w,h."""
    out = []
    vals = list(vals)
    tot = sum(vals) or 1
    scale = w * h / tot
    areas = [v * scale for v in vals]

    def worst(row, side):
        s_ = sum(row)
        return max(max(side * side * r / (s_ * s_), (s_ * s_) / (side * side * r)) for r in row) if row and s_ else 1e9
    while areas:
        side = min(w, h)
        row = [areas.pop(0)]
        while areas and worst(row + [areas[0]], side) <= worst(row, side):
            row.append(areas.pop(0))
        s_ = sum(row)
        if w >= h:                                   # a column on the left
            cw = s_ / h if h else 0
            yy = y
            for r in row:
                rh = r / cw if cw else 0
                out.append((x, yy, cw, rh))
                yy += rh
            x, w = x + cw, w - cw
        else:                                        # a row on top
            rh = s_ / w if w else 0
            xx = x
            for r in row:
                rw = r / rh if rh else 0
                out.append((xx, y, rw, rh))
                xx += rw
            y, h = y + rh, h - rh
    return out


def _treemap(spec, w, h, st):
    from .util import fmt_num
    items = [it for it in spec.get("items", []) if (it.get("value") or 0) > 0][:12]
    order = sorted(range(len(items)), key=lambda i: -items[i]["value"])
    items = [items[i] for i in order]
    tot = sum(it["value"] for it in items) or 1
    unit, dec = spec.get("unit", ""), spec.get("decimals")
    hl = spec.get("highlight", 0)
    rects = _squarify([it["value"] for it in items], 0, 0, w, h)
    out = []
    for i, (it, (x, y, cw, ch)) in enumerate(zip(items, rects)):
        hot = i == hl
        bg = st.c["accent"] if hot else (st.c["card"] if i % 2 else st.c["line"])
        small = cw < 150 or ch < 80
        title = it.get("label", "")
        body = f'{fmt_num(it["value"], dec, unit)} \u00b7 {it["value"] / tot * 100:.0f}%'
        if it.get("note") and not small:
            body += " \u00b7 " + it["note"]
        out.append(_abs(x + 3, y + 3, cw - 6, ch - 6,
                        f'<div class="dg-cell" data-fit>{_txt(title, body, st, inv=hot and not st.dark, size=st.t["body"] if small else None)}</div>',
                        "", f"background:{bg};border-radius:var(--radius);padding:{8 if small else 14}px {10 if small else 16}px"))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- house: goal / shifts / process / foundation

def _house(spec, w, h, st):
    rows = spec.get("rows", [])
    label_w = 150
    gap = 8
    weights = [r.get("weight", 1) for r in rows]
    tot = sum(weights) or 1
    avail = h - gap * (len(rows) - 1)

    def need(r):
        """Height the row's fullest box needs: padding, the head line(s) and its body text."""
        items = r.get("items", [])
        k = max(len(items), 1)
        iw = (w - label_w - 10 - gap * (k - 1)) / k - 32
        best = 0
        for it in items:
            hh = est_lines(it.get("title", ""), st.t["body"], iw, bold=True) * st.t["body"] * 1.3 + 15 if it.get("title") else 0
            if it.get("items"):
                bh = sum(est_lines(t, st.t["small"], iw - 14) * st.t["small"] * 1.4 + 6 for t in it["items"])
            elif it.get("text"):
                bh = est_lines(it["text"], st.t["small"], iw) * st.t["small"] * 1.45
            elif it.get("rows"):
                bh = len(it["rows"]) * st.t["small"] * 1.6
            else:
                bh = 0
            best = max(best, 24 + hh + bh + (8 if hh and bh else 0))
        return best
    # every row first gets what its text needs, then the rest is shared by weight; a row never
    # gets a fixed share that is too small for its words (the fit pass would shrink them below 14 px)
    needs = [need(r) for r in rows]
    spare = avail - sum(needs)
    if spare >= 0:
        heights = [n + spare * wt / tot for n, wt in zip(needs, weights)]
    else:
        heights = [n * avail / sum(needs) for n in needs]
    y = 0
    out = []
    for r, wt, rh in zip(rows, weights, heights):
        out.append(_abs(0, y, label_w, rh,
                        f'<div data-x="text" class="hs-label">{rich(r.get("label", ""))}</div>'
                        + (f'<div data-x="text" class="hs-sub">{esc(r.get("sub", ""))}</div>' if r.get("sub") else ""),
                        "hs-lab"))
        items = r.get("items", [])
        k = max(len(items), 1)
        iw = (w - label_w - 10 - gap * (k - 1)) / k
        for j, it in enumerate(items):
            x = label_w + 10 + j * (iw + gap)
            head = f'<div data-x="text" class="hs-head">{rich(it.get("title", ""))}</div>' if it.get("title") else ""
            if it.get("icon"):
                head = f'<div class="hs-headrow">{_ico(it["icon"], 26, st.c["accent"], st)}{head}</div>'
            body = ""
            if it.get("rows"):
                body = '<div class="hs-kv">' + "".join(
                    f'<div class="hs-kvr"><span data-x="text" class="k">{esc(k_)}</span><span data-x="text" class="v">{rich(v_)}</span></div>'
                    for k_, v_ in it["rows"]) + "</div>"
            elif it.get("items"):
                body = '<ul class="dg-list">' + "".join(f'<li data-x="text">{rich(t)}</li>' for t in it["items"]) + "</ul>"
            elif it.get("text"):
                body = f'<div data-x="text" class="dg-b">{rich(it["text"])}</div>'
            out.append(_abs(x, y, iw, rh, f'<div class="hs-item" data-fit data-grow>{head}{body}</div>', "hs-box"))
        y += rh + gap
    return f'<div class="diagram house" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- stacked layers (architecture)

def _layers(spec, w, h, st):
    layers = spec.get("layers", [])
    n = max(len(layers), 1)
    gap = 10
    lh = (h - gap * (n - 1)) / n
    out = []
    for i, ly in enumerate(layers):
        y = i * (lh + gap)
        chips = "".join(f'<span data-x="box" class="chip">{esc(c)}</span>' for c in ly.get("items", []))
        ly_px = 48 if getattr(st, "preset", None) else 28
        out.append(_abs(0, y, w, lh,
                        f'<div class="ly-row">{_ico(ly.get("icon"), ly_px, st.c["accent"], st)}<div data-x="text" class="ly-name">{rich(ly.get("label", ""))}</div><div class="ly-chips">{chips}</div></div>',
                        "ly-box"))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
