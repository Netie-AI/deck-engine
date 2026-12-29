"""Frameworks as HTML/SVG: cycle (iron triangle), pyramid / funnel, process chevrons,
2x2 matrix, house (goal / shifts / process / foundation). Text stays HTML so it is
native text in PPTX; only the geometry is SVG."""
from __future__ import annotations

import math

from .util import contrast, on_color, esc, rich, mix, est_lines, plain, text_width

KINDS = ("cycle", "pyramid", "funnel", "process", "matrix", "house", "layers", "arch", "delta", "stairs", "hub", "treemap",
         "swimlane", "decision", "org", "fishbone", "mindmap", "venn", "onion", "versus", "roadmap", "tree", "panorama")


def render(spec: dict, w: float, h: float, st) -> str:
    kind = spec.get("diagram", "process")
    if kind not in KINDS:
        raise ValueError(f"diagram '{kind}' not in {KINDS}")
    if kind == "arch":                      # layered architecture: its own module, boxes only (no SVG)
        from . import arch
        return arch.render(spec, w, h, st)
    if kind == "panorama":                  # the one-page dense architecture sheet: figures, layers and systems on one grid
        from . import panorama
        return panorama.render(spec, w, h, st)
    if kind in ("delta", "stairs", "hub"):  # before/after circles, maturity staircase, scenario hub
        from . import frames
        return frames.render(spec, w, h, st)
    from . import diagrams_more
    if kind in diagrams_more.KINDS:         # words as lanes, trees, causes, rings, sides, phases: native shapes only
        return diagrams_more.render(spec, w, h, st)
    out = {"cycle": _cycle, "pyramid": _pyramid, "funnel": _pyramid, "process": _process,
           "matrix": _matrix, "house": _house, "layers": _layers, "treemap": _treemap, "tree": _tree}[kind](spec, w, h, st)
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
    small = min(h * 1.0, w * (0.5 if side_notes else 0.95)) * 0.26      # across one node
    words = max((text_width(str(nd.get(k) or ""), max(st.t["small"], int(small * 0.13)), True) for nd in nodes for k in ("label", "sub")), default=0)
    if words > small * 0.92 * (1 if any(nd.get("sub") for nd in nodes) else 2):     # a flat box: names that do not fit their circle stand beside it, the circle keeps the number
        nodes = [{"num": i + 1, "text": nd.get("text") or "", "head": "  ".join(str(nd[k]) for k in ("label", "sub") if nd.get(k))} for i, nd in enumerate(nodes)]
        side_notes = True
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
                        f'<div data-x="text" class="dg-node" style="color:{on_color(st.c["accent"])};font-size:calc({max(st.t["small"], int(r * 0.26))}px*var(--fit,1))">{f'<b data-ordinal>{nd["num"]}</b>' if nd.get("num") else rich(nd.get("label", ""))}</div>'
                        + (f'<div data-x="text" class="dg-sub" style="color:{on_color(st.c["accent"])}">{esc(nd.get("sub", ""))}</div>' if nd.get("sub") else ""),
                        "dg-center", bg=st.c["accent"]))
    if center:
        out.append(_abs(cx - R * 0.42, cy - R * 0.25, R * 0.84, R * 0.5,
                        f'<div data-x="text" class="dg-core" style="font-size:calc({st.t["h3"] + 4}px*var(--fit,1))">{rich(center)}</div>', "dg-center",
                        bg=st.c["paper"] if not st.dark else st.c["card"]))
    if side_notes:
        nw = (w - dw) / 2 - 12
        for (x, y), nd in zip(pts, nodes):
            if not nd.get("text") and not nd.get("head"):
                continue
            right = x >= cx - 2
            nx = (cx + dw / 2 + 8) if right else 0
            if abs(x - cx) < 4:  # top node: put note on the right of the node
                nx = x + r + 24
            ny = y - r
            out.append(_abs(nx, ny, nw, 2 * r + 20,
                            f'<div class="dg-note {"r" if right else "l"}" data-fit>{_txt(nd.get("head", ""), nd["text"], st)}</div>'))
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

CARD_ROOM = 220   # px under the chevrons from which each step becomes a card down to the panel bottom


def step_cards(spec, st) -> bool:
    """Whether a process may draw its steps as cards: a step has a figure, the diagram says cards: true, or the deck is
    a new one (style.variety, set by the studio). A saved deck with none of these keeps the plain row it always had."""
    if isinstance(spec.get("cards"), bool):
        return spec["cards"]
    return bool(getattr(st, "variety", False)) or any(isinstance(s, dict) and s.get("figure") not in (None, "") for s in spec.get("steps") or [])


def _word_w(text, px) -> float:
    """The widest piece of a label that cannot break (a Latin word; Chinese breaks anywhere)."""
    return max((text_width(x, px, True) for t in plain(str(text)).split() for x in ([t] if t.isascii() else t)), default=0.0)


def _step_scale(steps, sw, head_h, room, pad, st):
    """Type sizes shared by every step card, so the cards of a row read as one set: (label px, text scale, figure px).
    The label is the largest size at which each fits its chevron, the text the largest at which the fullest card fits its
    room, the figure one line in the narrowest card. Never under 14px: what still does not fit is left to the fit pass."""
    lw = sw - 50
    label = next((px for px in (st.t["h3"], st.t["body"], st.t["small"], 16) if px <= st.t["h3"] and all(
        _word_w(s.get("label", ""), px) <= lw and est_lines(plain(str(s.get("label", ""))), px, lw, True) * px * 1.25 <= head_h - 4 for s in steps)), 14)
    tw = sw - 14 - 2 * pad
    figs = [plain(str(s["figure"])) for s in steps if s.get("figure") not in (None, "")]
    fv = round(st.t["kpi"] * 0.7)
    while fv > 22 and any(text_width(f, fv, True) * 1.04 > tw for f in figs):
        fv -= 1

    def need(s, g):
        px, sm = st.t["body"] * g, st.t["small"] * g
        hh = st.t["kpi"] * 0.6 * g + 14 + (52 if s.get("icon") else 0)
        if s.get("text"):
            hh += est_lines(plain(str(s["text"])), px, tw) * px * 1.45
        if s.get("items"):
            hh += sum(est_lines(plain(str(t)), px, tw - 14) * px * 1.4 + 6 for t in s["items"])
        if s.get("figure") not in (None, ""):
            hh += 22 + fv * 1.05 + est_lines(plain(str(s.get("figure_label") or "")), sm, tw) * sm * 1.45
        return hh
    low = max(0.6, 14 / st.t["small"])
    g = next((k / 100 for k in range(125, round(low * 100), -5) if all(need(s, k / 100) <= room for s in steps)), low)
    return label, g, fv


def _process(spec, w, h, st):
    steps = spec.get("steps", [])
    n = max(len(steps), 1)
    tip = 22
    sw = (w + tip * (n - 1) * 0.0) / n
    head_h = min(64, h * 0.22)
    if head_h < 42:                     # a low band: the arrows get room for their words when the lists below leave it
        fs = st.t["body"]
        def _step_bits(s):
            bits = ([s["text"]] if s.get("text") else []) + list(s.get("items") or [])
            return bits or [""]
        need = max([sum(est_lines(str(x), fs, sw - 40) for x in _step_bits(s)) * fs * 1.6 + (46 if s.get("icon") else 0) for s in steps] + [0])
        head_h = max(head_h, min(42, h - 14 - need))
    # Short steps in a tall panel: rather than a thin row over an empty panel, each step is a card from
    # the chevron to the panel bottom, numbered, its items at body size. Chevrons grow with the room.
    cards = step_cards(spec, st) and h - head_h - 14 >= CARD_ROOM
    if cards:
        head_h = max(64, min(96, h * 0.13))
    out = []
    heads = []      # the chevrons: boxes cut to shape, native chevron (or pentagon) shapes in PPTX, no picture
    pcols = []
    for i in range(n):
        x0 = i * sw
        x1 = x0 + sw - 6
        notch = tip if i > 0 else 0
        col = st.c["accent"] if (i == spec.get("active", n - 1) or spec.get("all_accent")) else mix(st.c["accent"], st.c["paper"], 0.35 + 0.08 * (n - i))
        if st.dark:
            col = st.c["accent"] if i == spec.get("active", n - 1) else st.c["accent_soft"]
        pcols.append(col)
        cw = x1 - x0
        cut = (f"polygon(0 0,{cw - tip:.1f}px 0,{cw:.1f}px 50%,{cw - tip:.1f}px 100%,0 100%,{notch:.1f}px 50%)")
        heads.append(f'<div data-x="box" data-shape="{"chevron" if notch else "pentagon"}" data-tip="{tip}" '
                     f'style="position:absolute;left:{x0:.1f}px;top:0;width:{cw:.1f}px;height:{head_h:.1f}px;'
                     f'background:{col};clip-path:{cut}"></div>')
    out.append("".join(heads))
    lpx, g, pad = st.t["body"], 1.0, 20 if sw >= 240 else 12
    if cards:
        lpx, g, fv = _step_scale(steps, sw, head_h, h - head_h - 12 - 2 * pad - 6, pad, st)
    for i, s in enumerate(steps):
        x0 = i * sw
        out.append(_abs(x0 + (tip if i else 10), 0, sw - tip * 2 - 6, head_h,
                        f'<div data-x="text" class="dg-node" style="color:{on_color(pcols[i]) if i < len(pcols) else "#FFFFFF"};font-size:calc({lpx}px*var(--fit,1))">{rich(s.get("label", ""))}</div>', "dg-center",
                        bg=pcols[i] if i < len(pcols) else None))
        size = f' style="font-size:calc({max(14, round(st.t["body"] * g))}px*var(--fit,1))"' if cards else ""
        body = ""
        if s.get("text"):
            body += f'<div data-x="text" class="dg-b"{size}>{rich(s["text"])}</div>'
        if s.get("items"):
            body += '<ul class="dg-list">' + "".join(f'<li data-x="text"{size}>{rich(it)}</li>' for it in s["items"]) + "</ul>"
        if s.get("icon"):
            if getattr(st, "preset", None) and h >= 220:
                from . import blocks as B
                body = f'<div class="dg-step-ico">{B.icon_html(s["icon"], 56 if cards else 72, st, "accent")}</div>' + body
            else:
                body = f'<div class="dg-step-ico">{_ico(s["icon"], 38, st.c["accent"], st)}</div>' + body
        if cards:
            num = (f'<div data-x="text" class="dg-step-n" style="color:{st.c["accent"]};font-size:calc({round(st.t["kpi"] * 0.6 * g)}px*var(--fit,1))">'
                   f'{i + 1:02d}</div>')
            top = head_h + 12
            if s.get("figure") not in (None, ""):
                # the step's own measure at the card foot, where a reference page puts it ("5 days", "70%")
                lab = f'<div data-x="text" class="dg-b" style="font-size:calc({max(14, round(st.t["small"] * g))}px*var(--fit,1))">{rich(str(s["figure_label"]))}</div>' if s.get("figure_label") else ""
                body += (f'<div class="dg-step-fig"><div data-x="text" class="dg-step-fv" style="font-size:calc({fv}px*var(--fit,1))">'
                         f'{rich(str(s["figure"]))}</div>{lab}</div>')
            # the text sits inside the card, so the measure reads the card as a container, not as ink:
            # a card with two short lines still shows as the space it leaves (coverage, empty_area)
            out.append(f'<div data-x="box" class="dg-step-card" style="position:absolute;left:{x0 + 2:.0f}px;top:{top:.0f}px;'
                       f'width:{sw - 14:.0f}px;height:{h - top:.0f}px;background:{st.c["paper"]};border-top:4px solid {pcols[i]};'
                       f'border-radius:0 0 var(--radius) var(--radius)">'
                       + _abs(pad, pad, sw - 14 - 2 * pad, h - top - 2 * pad - 4, f'<div class="dg-col" data-fit>{num}{body}</div>') + '</div>')
        else:
            if s.get("figure") not in (None, ""):   # no room for cards: the figure stays on the page, as the step's first line
                fl = f' {rich(str(s["figure_label"]))}' if s.get("figure_label") else ""
                body = f'<div data-x="text" class="dg-b"><b>{rich(str(s["figure"]))}</b>{fl}</div>' + body
            if not body:
                continue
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


# ---------------------------------------------------------------- tree: org or role chart

def _tree_levels(spec):
    root = spec.get("root") or {}
    kids = [c for c in root.get("children") or [] if isinstance(c, dict)][:8]
    return root, kids, [g for c in kids for g in (c.get("children") or [])[:8] if isinstance(g, dict)]


def _tree_text(nodes, lpx, spx, width) -> float:
    """Height of the tallest label and sub line among the boxes of one level, wrapped at width."""
    return max((est_lines(plain(str(n.get("label", ""))), lpx, width, True) * lpx * 1.3
                + (est_lines(plain(str(n["sub"])), spx, width) * spx * 1.35 + 2 if n.get("sub") else 0) for n in nodes), default=0.0)


def _tree_widths(spec, st, w):
    """(root box, first level box, indent of a second level box, gap between columns): eight columns sit closer."""
    n1 = max(len(_tree_levels(spec)[1]), 1)
    gap = st.gap if n1 < 7 else min(st.gap, 14)
    cw = (w - gap * (n1 - 1)) / n1
    return min(w, max(280, w * 0.26)), cw, 28 if cw >= 240 else 18, gap


def _tree_pad(cw):
    """Side padding of the text in a (first, second) level box."""
    return (14, 12) if cw >= 240 else (8, 7)


def _tree_words_fit(spec, st, w, g) -> bool:
    """Whether every single word fits its box at this type scale (a word cannot wrap)."""
    root, kids, leaves = _tree_levels(spec)
    rw, cw, ind, _ = _tree_widths(spec, st, w)
    p1, p2 = _tree_pad(cw)
    return (all(_word_w(n.get("label", ""), st.t["body"] * g) <= ww - 2 * p1 - 4 for n, ww in [(root, rw)] + [(k, cw) for k in kids])
            and all(_word_w(n.get("label", ""), st.t["small"] * g) <= cw - ind - 2 * p2 - 6 for n in leaves))


def tree_sizes(spec, st, w=1600.0, g=1.0):
    """(height of the root and first level boxes, {id(node): height of a second level box}) for text at g times the type
    scale. A label that wraps in a narrow column makes its box taller, so nothing is cut."""
    root, kids, leaves = _tree_levels(spec)
    rw, cw, ind, _ = _tree_widths(spec, st, w)
    p1, p2 = _tree_pad(cw)
    lab, sub, foot = st.t["body"] * g, max(14, st.t["small"] * g), max(14, st.t["foot"] * g)
    head = 26 + max(_tree_text([root], lab, sub, rw - 2 * p1 - 4), _tree_text(kids, lab, sub, cw - 2 * p1 - 4))
    return head, {id(x): 18 + _tree_text([x], sub, foot, cw - ind - 2 * p2 - 8) for x in leaves}


def tree_need(spec, st, w=1600.0, vgap=40, lgap=8, g=1.0):
    """Height the tree draws: the root, the first level and the tallest column of second level boxes."""
    head, leaf = tree_sizes(spec, st, w, g)
    _, kids, _ = _tree_levels(spec)
    cols = [[leaf[id(x)] + lgap for x in (c.get("children") or [])[:8] if isinstance(x, dict)] for c in kids]
    deep = max((14 + sum(c) for c in cols if c), default=0)
    return head + (vgap + head if kids else 0) + deep


def _tree(spec, w, h, st):
    """An org or role chart: the root box on top, its children in a row joined by elbow lines, and each
    child's own reports stacked under it on a spine. Two levels under the root; the boxes, the lines (thin
    boxes) and every word are native in PPTX, so the tree draws no picture. accent: true marks a node
    (a new role, the unit in question); the root is the accent block unless a node is marked."""
    root, kids, _ = _tree_levels(spec)
    vgap, lgap = 40, 8
    # spare height goes to the type first (up to 1.25 times, one size per level), then to boxes and gaps; a full tree
    # gives up gaps, then type down to 14px on the smallest line
    if tree_need(spec, st, w, vgap, lgap) > h:
        vgap, lgap = 28, 6
    low = 14 / st.t["small"]
    scale = next((x for x in (1.25, 1.2, 1.15, 1.1, 1.05, 1.0, 0.95, 0.9, 0.85, 0.8) if x >= low
                  and tree_need(spec, st, w, vgap, lgap, x) <= h and _tree_words_fit(spec, st, w, x)), max(0.8, low))
    head, leaf = tree_sizes(spec, st, w, scale)
    need = tree_need(spec, st, w, vgap, lgap, scale)
    if h > need:           # spare height: boxes and gaps grow with it, up to 1.6 times (head boxes 1.4)
        k = min(1.6, h / need)
        head, leaf, vgap, lgap = head * min(k, 1.4), {q: v * k for q, v in leaf.items()}, vgap * k, lgap * k
    line = mix(st.c["muted"], st.c["paper"], 0.35)
    marked = any(n.get("accent") for n in [root] + kids + [g for c in kids for g in (c.get("children") or []) if isinstance(g, dict)])
    out = []

    def rule(x, y, ww, hh):
        out.append(f'<div data-x="box" style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;width:{max(ww, 2):.1f}px;'
                   f'height:{max(hh, 2):.1f}px;background:{line}"></div>')

    def node(x, y, ww, hh, n, level):
        hot = bool(n.get("accent")) or (level == 0 and not marked)
        if hot:
            bg, ink, mut, bd = st.c["accent"], on_color(st.c["accent"]), on_color(st.c["accent"]), st.c["accent"]
        else:
            bg, ink, mut, bd = st.c["paper"], st.c["ink"], st.c["muted"], st.c["line"]
        lpx = round((st.t["body"] if level < 2 else st.t["small"]) * scale)
        spx = max(14, round((st.t["small"] if level < 2 else st.t["foot"]) * scale))
        al = "center" if level < 2 else "left"
        left = f"border-left:4px solid {st.c['accent']};" if level == 2 and not hot else ""
        sub = (f'<div data-x="text" style="font-size:calc({spx}px*var(--fit,1));line-height:1.3;color:{mut};text-align:{al}">'
               f'{rich(n["sub"])}</div>') if n.get("sub") else ""
        out.append(f'<div data-x="box" class="dg-tree-n" style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;width:{ww:.1f}px;'
                   f'height:{hh:.1f}px;background:{bg};border:1px solid {bd};{left}border-radius:{"0 var(--radius) var(--radius) 0" if left else "var(--radius)"};box-sizing:border-box;'
                   f'padding:{8 if level == 2 else 12}px {p2 if level == 2 else p1}px;display:flex;flex-direction:column;justify-content:center;overflow:hidden" data-fit data-bg="{bg}">'
                   f'<div data-x="text" style="font-size:calc({lpx}px*var(--fit,1));line-height:1.25;font-weight:700;color:{ink};text-align:{al}">'
                   f'{rich(n.get("label", ""))}</div>{sub}</div>')

    n1 = max(len(kids), 1)
    rw, cw, ind, gap = _tree_widths(spec, st, w)
    p1, p2 = _tree_pad(cw)
    rx = (w - rw) / 2
    node(rx, 0, rw, head, root, 0)
    if kids:
        y1 = head + vgap
        mid = head + vgap / 2
        rule(w / 2 - 1, head, 2, vgap / 2 + 1)
        cx = [i * (cw + gap) + cw / 2 for i in range(n1)]
        if n1 > 1:
            rule(cx[0] - 1, mid - 1, cx[-1] - cx[0] + 2, 2)
        for i, c in enumerate(kids):
            x = i * (cw + gap)
            rule(cx[i] - 1, mid - 1, 2, vgap / 2 + 1)
            node(x, y1, cw, head, c, 1)
            grand = [g for g in (c.get("children") or []) if isinstance(g, dict)][:8]
            if grand:
                sx = x + ind / 2
                top = y1 + head
                ly = top + 14
                for q, g in enumerate(grand):
                    lh = leaf[id(g)]
                    mid_y = ly + lh / 2
                    if q == len(grand) - 1:         # the spine ends at the last box
                        rule(sx - 1, top, 2, mid_y - top + 1)
                    rule(sx, mid_y - 1, ind / 2, 2)
                    node(x + ind, ly, cw - ind, lh, g, 2)
                    ly += lh + lgap
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
