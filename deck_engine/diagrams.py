"""Frameworks as HTML/SVG: cycle (iron triangle), pyramid / funnel, process chevrons,
2x2 matrix, house (goal / shifts / process / foundation). Text stays HTML so it is
native text in PPTX; only the geometry is SVG."""
from __future__ import annotations

import math

from .util import contrast, on_color, esc, rich, mix, est_lines, plain, text_width

KINDS = ("cycle", "pyramid", "funnel", "process", "matrix", "house", "layers", "arch", "delta", "stairs", "hub", "tree")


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
    out = {"cycle": _cycle, "pyramid": _pyramid, "funnel": _pyramid, "process": _process,
           "matrix": _matrix, "house": _house, "layers": _layers, "tree": _tree}[kind](spec, w, h, st)
    # geometry-only SVG becomes a picture in PPTX; every label stays a native text box on top
    return out.replace("<svg width=", '<svg data-x="pic" width=')


def _ico(name, px, color):
    """A line icon (icons.py) inline in a diagram label; a listed picture in PPTX."""
    from . import icons
    return f'<span class="dg-ico">{icons.svg(name, px, color, 1.8)}</span>' if name else ""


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
    cols = []
    for i in range(n):
        t0 = i / n
        t1 = (i + 1) / n
        if funnel:
            wt, wb = shape_w * (1 - 0.55 * t0), shape_w * (1 - 0.55 * t1)
        else:
            wt, wb = shape_w * (0.18 + 0.82 * t0), shape_w * (0.18 + 0.82 * t1)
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
        out.append(_abs(shape_w * 0.2, y0, shape_w * 0.6, lh,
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
    head_h = min(64, h * 0.22)
    tip = 22
    sw = (w + tip * (n - 1) * 0.0) / n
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
            body = f'<div class="dg-step-ico">{_ico(s["icon"], 34, st.c["accent"])}</div>' + body
        if body:
            out.append(_abs(x0 + 4, head_h + 14, sw - 18, h - head_h - 14, f'<div class="dg-col" data-fit data-grow>{body}</div>'))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- 2x2 matrix

def _matrix(spec, w, h, st):
    cells = spec.get("cells", [])[:4]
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
                head = f'<div class="hs-headrow">{_ico(it["icon"], 26, st.c["accent"])}{head}</div>'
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
        out.append(_abs(0, y, w, lh,
                        f'<div class="ly-row">{_ico(ly.get("icon"), 28, st.c["accent"])}<div data-x="text" class="ly-name">{rich(ly.get("label", ""))}</div><div class="ly-chips">{chips}</div></div>',
                        "ly-box"))
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


# ---------------------------------------------------------------- tree: org or role chart

def tree_sizes(spec, st):
    """Box heights of an org tree: (head box, leaf box). A head carries a label and a sub line."""
    lab, sub = st.t["body"] * 1.3, st.t["small"] * 1.35
    head = 26 + lab + (sub + 2 if _tree_has_sub(spec, deep=False) else 0)
    leaf = 18 + st.t["small"] * 1.3 + (st.t["foot"] * 1.35 if _tree_has_sub(spec, deep=True) else 0)
    return head, leaf


def _tree_has_sub(spec, deep):
    root = spec.get("root") or {}
    kids = [c for c in root.get("children") or [] if isinstance(c, dict)]
    if deep:
        return any(isinstance(g, dict) and g.get("sub") for c in kids for g in c.get("children") or [])
    return bool(root.get("sub")) or any(c.get("sub") for c in kids)


def tree_need(spec, st, vgap=40, lgap=8):
    """Height the tree draws: the root, the first level and the longest column of second-level boxes."""
    head, leaf = tree_sizes(spec, st)
    kids = [c for c in ((spec.get("root") or {}).get("children") or []) if isinstance(c, dict)]
    deep = max((len([g for g in c.get("children") or [] if isinstance(g, dict)]) for c in kids), default=0)
    return head + (vgap + head if kids else 0) + (14 + deep * (leaf + lgap) if deep else 0)


def _tree(spec, w, h, st):
    """An org or role chart: the root box on top, its children in a row joined by elbow lines, and each
    child's own reports stacked under it on a spine. Two levels under the root; the boxes, the lines (thin
    boxes) and every word are native in PPTX, so the tree draws no picture. accent: true marks a node
    (a new role, the unit in question); the root is the accent block unless a node is marked."""
    root = spec.get("root") or {}
    kids = [c for c in root.get("children") or [] if isinstance(c, dict)][:8]
    head, leaf = tree_sizes(spec, st)
    vgap, lgap = 40, 8
    need = tree_need(spec, st, vgap, lgap)
    if h > need:           # spare height: boxes and gaps grow with it, up to 1.6 times (head boxes 1.4)
        k = min(1.6, h / need)
        head, leaf, vgap, lgap = head * min(k, 1.4), leaf * k, vgap * k, lgap * k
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
        lpx = st.t["body"] if level < 2 else st.t["small"]
        spx = st.t["small"] if level < 2 else st.t["foot"]
        al = "center" if level < 2 else "left"
        left = f"border-left:4px solid {st.c['accent']};" if level == 2 and not hot else ""
        sub = (f'<div data-x="text" style="font-size:calc({spx}px*var(--fit,1));line-height:1.3;color:{mut};text-align:{al}">'
               f'{rich(n["sub"])}</div>') if n.get("sub") else ""
        out.append(f'<div data-x="box" class="dg-tree-n" style="position:absolute;left:{x:.1f}px;top:{y:.1f}px;width:{ww:.1f}px;'
                   f'height:{hh:.1f}px;background:{bg};border:1px solid {bd};{left}border-radius:var(--radius);box-sizing:border-box;'
                   f'padding:{8 if level == 2 else 12}px {12 if level == 2 else 14}px;display:flex;flex-direction:column;justify-content:center;overflow:hidden" data-bg="{bg}">'
                   f'<div data-x="text" style="font-size:calc({lpx}px*var(--fit,1));line-height:1.25;font-weight:700;color:{ink};text-align:{al}">'
                   f'{rich(n.get("label", ""))}</div>{sub}</div>')

    n1 = max(len(kids), 1)
    gap = st.gap
    rw = min(w, max(280, w * 0.26))
    rx = (w - rw) / 2
    node(rx, 0, rw, head, root, 0)
    if kids:
        cw = (w - gap * (n1 - 1)) / n1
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
                sx = x + 14
                top = y1 + head
                ly = top + 14
                last = ly + (len(grand) - 1) * (leaf + lgap) + leaf / 2
                rule(sx - 1, top, 2, last - top + 1)
                for g in grand:
                    rule(sx, ly + leaf / 2 - 1, 14, 2)
                    node(sx + 14, ly, cw - 28, leaf, g, 2)
                    ly += leaf + lgap
    return f'<div class="diagram" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
