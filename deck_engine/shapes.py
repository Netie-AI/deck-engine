"""Reference SVG primitives for deck-engine design spec (design-craft/SPEC.md section 9).

Pure functions: params -> SVG string (no external deps). Every function returns a standalone <svg>
whose viewBox is 0 0 w h, so it can be placed as data-x="pic" (PPTX: placed as picture, listed in
pptx_fallbacks) or inlined in HTML. All colours are parameters; defaults are neutral.
Geometry is explicit so a coding agent can port it 1:1. Verified by gallery.py (renders gallery.png).
"""
from __future__ import annotations

import hashlib
import html as _html
import inspect
import json
import math
import random
import re

def n(v): return ("%.2f" % v).rstrip("0").rstrip(".")
def pt(cx, cy, r, deg):            # deg: 0 = 3 o'clock, clockwise (SVG y-down)
    a = math.radians(deg); return cx + r * math.cos(a), cy + r * math.sin(a)
def svg(w, h, body, defs="", extra=""):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %s %s" width="%s" height="%s" %s>'
            '<defs>%s</defs>%s</svg>') % (n(w), n(h), n(w), n(h), extra, defs, body)
def lin(id, c1, c2, a1=1, a2=1, x1=0, y1=0, x2=0, y2=1):
    return ('<linearGradient id="%s" x1="%s" y1="%s" x2="%s" y2="%s"><stop offset="0" stop-color="%s" stop-opacity="%s"/>'
            '<stop offset="1" stop-color="%s" stop-opacity="%s"/></linearGradient>') % (id, x1, y1, x2, y2, c1, a1, c2, a2)
def rad(id, c, a1=0.9, a2=0, cx=.5, cy=.5, r=.5):
    return ('<radialGradient id="%s" cx="%s" cy="%s" r="%s"><stop offset="0" stop-color="%s" stop-opacity="%s"/>'
            '<stop offset="1" stop-color="%s" stop-opacity="%s"/></radialGradient>') % (id, cx, cy, r, c, a1, c, a2)
def shade(hexc, k):                # k>1 lighten toward white, k<1 darken
    h = hexc.lstrip("#"); r, g, b = [int(h[i:i+2], 16) for i in (0, 2, 4)]
    if k >= 1: t = min(1, k - 1); r, g, b = [round(c + (255 - c) * t) for c in (r, g, b)]
    else: r, g, b = [round(c * k) for c in (r, g, b)]
    return "#%02X%02X%02X" % (r, g, b)
def shadow_filter(id, dy=8, blur=14, alpha=.18, color="#000"):
    return ('<filter id="%s" x="-20%%" y="-20%%" width="140%%" height="160%%"><feDropShadow dx="0" dy="%s" '
            'stdDeviation="%s" flood-color="%s" flood-opacity="%s"/></filter>') % (id, dy, blur / 2, color, alpha)

# 1 ---------------------------------------------------------------- arc-ring KPI
def arc_ring_kpi(size=200, value=.85, stroke=18, color="#A83B33", track="#A83B33", track_alpha=.14,
                 text="85%", ink="#221E1F", font="Barlow", font_px=None, cap="round", uid="ak"):
    r = (size - stroke) / 2; c = size / 2; C = 2 * math.pi * r; fp = font_px or size * .30
    g = lin(uid, shade(color, 1.35), color, x1=0, y1=0, x2=1, y2=1)
    body = ('<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-opacity="%s" stroke-width="%s"/>'
            '<circle cx="%s" cy="%s" r="%s" fill="none" stroke="url(#%s)" stroke-width="%s" stroke-linecap="%s" '
            'stroke-dasharray="%s %s" transform="rotate(-90 %s %s)"/>'
            '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="800" '
            'font-size="%s" fill="%s">%s</text>') % (n(c), n(c), n(r), track, track_alpha, n(stroke), n(c), n(c), n(r), uid, n(stroke),
            cap, n(C * value), n(C), n(c), n(c), n(c), n(c), font, n(fp), ink, text)
    return svg(size, size, body, g)

# 2 ---------------------------------------------------------------- chevron flow
def chevron_flow(w=900, h=110, steps=("Map", "Build", "Prove", "Run"), colors=None, notch=.34, gap=8, ink="#fff", font_px=26, font="Inter"):
    k = len(steps); nt = h * notch; cw = (w + (k - 1) * (nt - gap)) / k      # chevron width so that the chain fills w
    colors = colors or ["#86241C", "#A83B33", "#C7000B", "#D46A60"]; out = ""
    for i, s in enumerate(steps):
        x = i * (cw - nt + gap); lx = 0 if i == 0 else nt
        pts = [(x, 0), (x + cw - nt, 0), (x + cw, h / 2), (x + cw - nt, h), (x, h)] + ([] if i == 0 else [(x + nt, h / 2)])
        out += '<polygon points="%s" fill="%s"/>' % (" ".join("%s,%s" % (n(a), n(b)) for a, b in pts), colors[i % len(colors)])
        out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (
            n(x + (cw + lx - nt * .3) / 2 + (nt * .3 if i == 0 else 0) / 2), n(h / 2), font, font_px, ink, s)
    return svg(w, h, out)

# 3 ---------------------------------------------------------------- hub-and-spoke
def hub_spoke(size=420, nodes=6, hub_r=62, node_r=34, orbit=.36, bend=.18, hub="#A83B33", node="#fff", line="#A83B33",
              line_alpha=.45, start=-90, labels=None, ink="#221E1F", font_px=17, font="Inter", uid="hs"):
    c = size / 2; R = size * orbit * 1.0 + 0; out = ""; defs = rad(uid, hub, 1, .85, .3, .3, .8) + shadow_filter(uid + "s", 6, 12, .2)
    ring = '<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-opacity=".22" stroke-dasharray="3 7" stroke-width="2"/>' % (n(c), n(c), n(R), line)
    for i in range(nodes):
        a = start + 360 * i / nodes; x, y = pt(c, c, R, a)
        sx, sy = pt(c, c, hub_r, a); ex, ey = pt(x, y, -node_r, a) if False else pt(c, c, R - node_r, a)
        nx, ny = -math.sin(math.radians(a)), math.cos(math.radians(a)); d = (R - hub_r - node_r)
        qx, qy = (sx + ex) / 2 + nx * d * bend, (sy + ey) / 2 + ny * d * bend
        out += '<path d="M%s %s Q%s %s %s %s" fill="none" stroke="%s" stroke-opacity="%s" stroke-width="3" stroke-linecap="round"/>' % (n(sx), n(sy), n(qx), n(qy), n(ex), n(ey), line, line_alpha)
        out += '<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" stroke-width="3" filter="url(#%ss)"/>' % (n(x), n(y), node_r, node, line, uid)
        if labels: out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="600" font-size="%s" fill="%s">%s</text>' % (n(x), n(y), font, font_px, ink, labels[i % len(labels)])
    out = ring + out + '<circle cx="%s" cy="%s" r="%s" fill="url(#%s)" filter="url(#%ss)"/>' % (n(c), n(c), hub_r, uid, uid)
    return svg(size, size, out, defs)

# 4 ---------------------------------------------------------------- wave band (layered)
def wave_band(w=1920, h=240, layers=3, amp=34, periods=1.5, color="#4986C8", alpha0=.5, alpha_step=-.14, phase=.0, dy=26, flip=False):
    out = ""; hp = w / (periods * 2)
    for L in range(layers):
        base = h * .45 + L * dy; x = -hp * (phase + L * .31 % 1); s = 1 if L % 2 == 0 else -1
        d = "M%s %s" % (n(x), n(base)); cnt = int(periods * 2) + 3
        for i in range(cnt):
            x1 = x + hp; sg = s * (1 if i % 2 == 0 else -1)
            d += " C%s %s %s %s %s %s" % (n(x + hp * .36), n(base - sg * amp * 1.3333), n(x1 - hp * .36), n(base - sg * amp * 1.3333), n(x1), n(base)); x = x1
        d += " L%s %s L%s %s Z" % (n(x), n(h + 2), n(-hp * 2), n(h + 2))
        out += '<path d="%s" fill="%s" fill-opacity="%s"/>' % (d, color, max(.05, alpha0 + alpha_step * L))
    return svg(w, h, out, extra=('style="transform:scaleY(-1)"' if flip else ""))

# 5 ---------------------------------------------------------------- bleeding circle (cut by the canvas edge)
def bleeding_circle(w=520, h=300, cx=.92, cy=.18, r=210, color="#4986C8", a_in=.55, a_out=0.0, ring=0, ring_alpha=.35, uid="bc"):
    defs = rad(uid, color, a_in, a_out, .35, .35, .75); out = '<circle cx="%s" cy="%s" r="%s" fill="url(#%s)"/>' % (n(w * cx), n(h * cy), r, uid)
    if ring: out += '<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-opacity="%s" stroke-width="%s"/>' % (n(w * cx), n(h * cy), r + ring * 2, color, ring_alpha, ring)
    return svg(w, h, out, defs, extra='style="overflow:hidden"')

# 6 ---------------------------------------------------------------- glass card (SVG form; CSS form is in SPEC 5)
def glass_card(w=360, h=200, r=24, fill="#FFFFFF", a_top=.42, a_bot=.16, stroke_a=.65, shadow=(14, 36, .22), tint="#1E3557", uid="gc"):
    defs = lin(uid, fill, fill, a_top, a_bot) + lin(uid + "b", "#FFFFFF", "#FFFFFF", stroke_a, .08, 0, 0, 1, 1) + shadow_filter(uid + "s", shadow[0], shadow[1], shadow[2], tint)
    body = ('<rect x="2" y="2" width="%s" height="%s" rx="%s" fill="url(#%s)" filter="url(#%ss)"/>'
            '<rect x="2.5" y="2.5" width="%s" height="%s" rx="%s" fill="none" stroke="url(#%sb)" stroke-width="1.5"/>'
            '<path d="M%s 3 H%s" stroke="#fff" stroke-opacity=".7" stroke-width="1.2" stroke-linecap="round"/>') % (
            n(w - 4), n(h - 4), r, uid, uid, n(w - 5), n(h - 5), r, uid, n(r), n(w - r))
    return svg(w + 20, h + 50, '<g transform="translate(10 8)">' + body + '</g>', defs)

# 7 ---------------------------------------------------------------- isometric stack
def isometric_stack(w=360, layers=4, depth=30, gap=16, base="#A83B33", alphas=None, ratio=.5, uid="is"):
    h = w * ratio; H = h + depth + (layers - 1) * (depth + gap) + 10; out = ""; alphas = alphas or [1] * layers
    for i in range(layers):                                           # bottom -> top
        oy = H - h - depth - 5 - i * (depth + gap); col = shade(base, 1 + .10 * i) if i else base
        top = [(0, h / 2), (w / 2, 0), (w, h / 2), (w / 2, h)]; P = lambda pts: " ".join("%s,%s" % (n(a), n(b + oy)) for a, b in pts)
        out += '<g opacity="%s">' % alphas[i]
        out += '<polygon points="%s" fill="%s"/>' % (P([(0, h / 2), (w / 2, h), (w / 2, h + depth), (0, h / 2 + depth)]), shade(col, .78))
        out += '<polygon points="%s" fill="%s"/>' % (P([(w, h / 2), (w / 2, h), (w / 2, h + depth), (w, h / 2 + depth)]), shade(col, .62))
        out += '<polygon points="%s" fill="%s" stroke="#fff" stroke-opacity=".5" stroke-width="1.5"/></g>' % (P(top), shade(col, 1.08))
    return svg(w, H, out)

# 8 ---------------------------------------------------------------- funnel
def funnel(w=520, h=360, stages=4, top=1.0, bottom=.34, gap=8, color="#A83B33", curve=.0, labels=None, ink="#fff", font_px=22, font="Inter"):
    sh = (h - gap * (stages - 1)) / stages; out = ""; cx = w / 2
    for i in range(stages):
        t0, t1 = i / stages, (i + 1) / stages; w0 = w * (top + (bottom - top) * t0); w1 = w * (top + (bottom - top) * t1); y0 = i * (sh + gap); y1 = y0 + sh
        col = shade(color, 1 + .13 * (stages - 1 - i) * .8) if i < stages - 1 else shade(color, .85)
        d = "M%s %s L%s %s Q%s %s %s %s L%s %s Z" % (n(cx - w0 / 2), n(y0), n(cx + w0 / 2), n(y0), n(cx + (w0 + w1) / 4 + curve * w / 2), n((y0 + y1) / 2), n(cx + w1 / 2), n(y1), n(cx - w1 / 2), n(y1))
        d = "M%s %s L%s %s Q%s %s %s %s L%s %s Q%s %s %s %s Z" % (n(cx - w0 / 2), n(y0), n(cx + w0 / 2), n(y0), n(cx + (w0 + w1) / 4 + curve * w / 2), n((y0 + y1) / 2), n(cx + w1 / 2), n(y1), n(cx - w1 / 2), n(y1), n(cx - (w0 + w1) / 4 - curve * w / 2), n((y0 + y1) / 2), n(cx - w0 / 2), n(y0))
        out += '<path d="%s" fill="%s"/>' % (d, col)
        if labels: out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (n(cx), n((y0 + y1) / 2), font, font_px, ink, labels[i % len(labels)])
    return svg(w, h, out)

# 9 ---------------------------------------------------------------- timeline with nodes (sine path)
def timeline_nodes(w=900, h=200, nodes=5, amp=36, color="#A83B33", node_r=17, labels=None, ink="#221E1F", font_px=17, font="Inter", numbers=True, pad=40):
    out = ""; xs = [pad + (w - 2 * pad) * i / (nodes - 1) for i in range(nodes)]; ys = [h / 2 + (-amp if i % 2 == 0 else amp) for i in range(nodes)]
    d = "M%s %s" % (n(xs[0]), n(ys[0]))
    for i in range(1, nodes):
        mx = (xs[i - 1] + xs[i]) / 2; d += " C%s %s %s %s %s %s" % (n(mx), n(ys[i - 1]), n(mx), n(ys[i]), n(xs[i]), n(ys[i]))
    out += '<path d="%s" fill="none" stroke="%s" stroke-opacity=".35" stroke-width="4" stroke-linecap="round" stroke-dasharray="1 0"/>' % (d, color)
    for i in range(nodes):
        out += '<circle cx="%s" cy="%s" r="%s" fill="#fff" stroke="%s" stroke-width="4"/>' % (n(xs[i]), n(ys[i]), node_r, color)
        if numbers: out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="Barlow" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(xs[i]), n(ys[i]), node_r * 1.0, color, i + 1)
        if labels:
            ly = ys[i] + (node_r + 24 if ys[i] > h / 2 else -node_r - 14)
            out += '<text x="%s" y="%s" text-anchor="middle" font-family="%s" font-weight="600" font-size="%s" fill="%s">%s</text>' % (n(xs[i]), n(ly), font, font_px, ink, labels[i % len(labels)])
    return svg(w, h, out)

# 10 --------------------------------------------------------------- curved connector (cubic S-curve + arrowhead)
def curved_connector(w=360, h=160, x1=10, y1=130, x2=350, y2=30, stiffness=.5, color="#A83B33", width=4, dash="", head=14, horiz=True, uid="cc"):
    dx, dy = (abs(x2 - x1) * stiffness, 0) if horiz else (0, abs(y2 - y1) * stiffness)
    sgx = 1 if x2 >= x1 else -1; sgy = 1 if y2 >= y1 else -1
    c1 = (x1 + sgx * dx, y1 + sgy * dy); c2 = (x2 - sgx * dx, y2 - sgy * dy)
    ang = math.atan2(y2 - c2[1], x2 - c2[0]); bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
    d = "M%s %s C%s %s %s %s %s %s" % (n(x1), n(y1), n(c1[0]), n(c1[1]), n(c2[0]), n(c2[1]), n(bx), n(by))
    hp = [(x2, y2), (bx - head * .55 * math.sin(ang), by + head * .55 * math.cos(ang)), (bx + head * .55 * math.sin(ang), by - head * .55 * math.cos(ang))]
    body = '<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" %s/><polygon points="%s" fill="%s"/>' % (d, color, width, ('stroke-dasharray="%s"' % dash) if dash else "", " ".join("%s,%s" % (n(a), n(b)) for a, b in hp), color)
    return svg(w, h, body)

# 11 --------------------------------------------------------------- pyramid (levels, gap)
def pyramid(w=460, h=340, levels=4, gap=7, color="#A83B33", labels=None, ink="#fff", font_px=20, font="Inter", apex=.22):
    lh = (h - gap * (levels - 1)) / levels; out = ""
    for i in range(levels):
        y0 = i * (lh + gap); y1 = y0 + lh; hw = lambda y: (w / 2) * (apex + (1 - apex) * y / h)
        pts = [(w / 2 - hw(y0), y0), (w / 2 + hw(y0), y0), (w / 2 + hw(y1), y1), (w / 2 - hw(y1), y1)]
        out += '<polygon points="%s" fill="%s"/>' % (" ".join("%s,%s" % (n(a), n(b)) for a, b in pts), shade(color, 1 + .12 * (levels - 1 - i)) if i else shade(color, 1.28))
        if labels: out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (n(w / 2), n((y0 + y1) / 2), font, font_px, ink if i else ink, labels[i % len(labels)])
    return svg(w, h, out)

# 12 --------------------------------------------------------------- Venn (2 or 3 circles)
def venn(size=380, k=3, r=.30, colors=("#A83B33", "#D8A44A", "#4986C8"), alpha=.5, overlap=.62, labels=None, ink="#221E1F", font_px=20, font="Inter"):
    c = size / 2; R = size * r; d = R * overlap * 1.6; out = '<g style="mix-blend-mode:multiply">'
    ang = [-90, 30, 150] if k == 3 else [180, 0]
    for i in range(k):
        x, y = pt(c, c + (R * .12 if k == 3 else 0), d * (.62 if k == 3 else .5), ang[i]); out += '<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="%s"/>' % (n(x), n(y), n(R), colors[i], alpha)
    out += "</g>"
    if labels:
        for i in range(k):
            x, y = pt(c, c + (R * .12 if k == 3 else 0), d * (1.05 if k == 3 else 1.0) * (1 if k == 3 else .95), ang[i]); out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (n(x), n(y), font, font_px, ink, labels[i])
    return svg(size, size, out)

# 13 --------------------------------------------------------------- 2x2 matrix
def matrix_2x2(w=420, h=320, gap=10, colors=("#F9EEED", "#F3D9D6", "#E7B9B7", "#A83B33"), labels=("", "", "", ""), axes=("Effort", "Impact"), ink="#221E1F", font_px=18, font="Inter", dot=None):
    cw, ch = (w - 40 - gap) / 2, (h - 36 - gap) / 2; out = ""
    for i in range(4):
        r_, c_ = divmod(i, 2); x = 40 + c_ * (cw + gap); y = r_ * (ch + gap)
        out += '<rect x="%s" y="%s" width="%s" height="%s" rx="14" fill="%s"/>' % (n(x), n(y), n(cw), n(ch), colors[i])
        out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (n(x + cw / 2), n(y + ch / 2), font, font_px, ink if i < 3 else "#fff", labels[i])
    out += '<text x="%s" y="%s" text-anchor="middle" font-family="%s" font-size="15" fill="#595556">%s &#8594;</text>' % (n(40 + (w - 40) / 2), n(h - 8), font, axes[0])
    out += '<text transform="translate(14 %s) rotate(-90)" text-anchor="middle" font-family="%s" font-size="15" fill="#595556">%s &#8594;</text>' % (n((h - 36) / 2), font, axes[1])
    return svg(w, h, out)

# 14 --------------------------------------------------------------- swoosh / crescent arc bleeding off the corner
def swoosh_arc(w=640, h=360, cx=-.05, cy=1.15, r1=.95, r2=.80, a0=-80, a1=-8, color="#4986C8", a_in=.5, a_out=.0, uid="sw"):
    c = (w * cx, h * cy); R1, R2 = r1 * h, r2 * h
    p = lambda R, a: pt(c[0], c[1], R, a)
    s1, e1, e2, s2 = p(R1, a0), p(R1, a1), p(R2, a1), p(R2, a0)
    d = "M%s %s A%s %s 0 0 1 %s %s L%s %s A%s %s 0 0 0 %s %s Z" % (n(s1[0]), n(s1[1]), n(R1), n(R1), n(e1[0]), n(e1[1]), n(e2[0]), n(e2[1]), n(R2), n(R2), n(s2[0]), n(s2[1]))
    return svg(w, h, '<path d="%s" fill="url(#%s)"/>' % (d, uid), lin(uid, color, color, a_in, a_out, 0, 0, 1, 1))

# 15 --------------------------------------------------------------- segmented donut
def donut_segments(size=300, values=(40, 30, 20, 10), colors=("#A83B33", "#D46A60", "#E7B9B7", "#D8A44A"), stroke=44, gap_deg=3, center_text="", ink="#221E1F", font="Barlow"):
    r = (size - stroke) / 2; c = size / 2; tot = sum(values); a = -90; out = ""
    for v, col in zip(values, colors):
        span = 360 * v / tot - gap_deg; s, e = pt(c, c, r, a + gap_deg / 2), pt(c, c, r, a + gap_deg / 2 + span)
        out += '<path d="M%s %s A%s %s 0 %d 1 %s %s" fill="none" stroke="%s" stroke-width="%s"/>' % (n(s[0]), n(s[1]), n(r), n(r), 1 if span > 180 else 0, n(e[0]), n(e[1]), col, stroke); a += 360 * v / tot
    if center_text: out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(c), n(c), font, n(size * .22), ink, center_text)
    return svg(size, size, out)

# 16 --------------------------------------------------------------- orbit rings
def orbit_rings(size=400, rings=3, color="#4986C8", sats=(0.2, 1.1, 2.4, 3.9, 5.0), alpha=.35, core_r=46, uid="or"):
    c = size / 2; out = ""; defs = rad(uid, color, 1, .75, .35, .3, .8)
    for i in range(rings):
        R = core_r + (c - core_r - 14) * (i + 1) / rings; out += '<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-opacity="%s" stroke-width="2" %s/>' % (n(c), n(c), n(R), color, alpha - .08 * i, 'stroke-dasharray="2 8"' if i % 2 else "")
    for j, a in enumerate(sats):
        R = core_r + (c - core_r - 14) * ((j % rings) + 1) / rings; x, y = pt(c, c, R, math.degrees(a)); out += '<circle cx="%s" cy="%s" r="%s" fill="#fff" stroke="%s" stroke-width="3"/>' % (n(x), n(y), 11 + (j % 3) * 3, color)
    out += '<circle cx="%s" cy="%s" r="%s" fill="url(#%s)"/>' % (n(c), n(c), core_r, uid)
    return svg(size, size, out, defs)

# 17 --------------------------------------------------------------- ellipse podium tiers (Huawei 3D platform)
def ellipse_podium(w=700, h=300, tiers=3, color="#A83B33", tier_h=34, squash=.26, shrink=.2, gap=6, uid="ep"):
    out = ""; defs = ""
    for i in range(tiers):                                        # bottom (widest) -> top
        tw = w * (1 - shrink * i); rx = tw / 2; ry = rx * squash; cy = h - ry - 6 - i * (tier_h + gap); col = shade(color, 1 + .1 * i if i else 1)
        defs += lin("%s%d" % (uid, i), shade(col, .7), shade(col, 1.0), 1, 1, 0, 0, 1, 0)
        out += '<path d="M%s %s A%s %s 0 0 0 %s %s L%s %s A%s %s 0 0 1 %s %s Z" fill="url(#%s%d)"/>' % (n(w / 2 - rx), n(cy), n(rx), n(ry), n(w / 2 + rx), n(cy), n(w / 2 + rx), n(cy - tier_h), n(rx), n(ry), n(w / 2 - rx), n(cy - tier_h), uid, i)
        out += '<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s"/>' % (n(w / 2), n(cy - tier_h), n(rx), n(ry), shade(col, 1.18))
        out += '<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="2"/>' % (n(w / 2), n(cy - tier_h), n(rx - 6), n(ry - 3))
    return svg(w, h, out, defs)

# 18 --------------------------------------------------------------- strategy-house roof (perspective trapezoid)
def house_roof(w=900, h=110, inset=.09, color="#A83B33", text="", ink="#fff", font_px=30, font="Inter", uid="hr"):
    ins = w * inset; d = "M0 %s L%s 0 L%s 0 L%s %s Z" % (n(h), n(ins), n(w - ins), n(w), n(h))
    body = '<path d="%s" fill="url(#%s)"/>' % (d, uid) + '<path d="M%s 3 H%s" stroke="#fff" stroke-opacity=".5" stroke-width="2"/>' % (n(ins + 8), n(w - ins - 8))
    if text: body += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(w / 2), n(h * .56), font, font_px, ink, text)
    return svg(w, h, body, lin(uid, shade(color, 1.18), shade(color, .86)))

# 19 --------------------------------------------------------------- organic blob (seeded, closed Catmull-Rom -> cubic)
def blob(size=360, seed=7, points=8, wobble=.18, color="#4986C8", a_in=.5, a_out=.1, uid="bl", rotate=0):
    rng = random.Random(seed); c = size / 2; R = size * .42
    P = [pt(c, c, R * (1 + rng.uniform(-wobble, wobble)), rotate + 360 * i / points) for i in range(points)]
    d = "M%s %s" % (n(P[0][0]), n(P[0][1]))
    for i in range(points):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % points], P[(i + 2) % points]
        d += " C%s %s %s %s %s %s" % (n(p1[0] + (p2[0] - p0[0]) / 6), n(p1[1] + (p2[1] - p0[1]) / 6), n(p2[0] - (p3[0] - p1[0]) / 6), n(p2[1] - (p3[1] - p1[1]) / 6), n(p2[0]), n(p2[1]))
    return svg(size, size, '<path d="%sZ" fill="url(#%s)"/>' % (d, uid), lin(uid, color, color, a_in, a_out, 0, 0, 1, 1))

# 20 --------------------------------------------------------------- gradient mesh background (blurred radial blobs)
def gradient_mesh(w=640, h=360, base="#EEF4FB", blobs=((.15, .2, .45, "#4986C8", .55), (.85, .15, .4, "#D7B977", .35), (.7, .95, .5, "#375787", .30), (.1, .9, .35, "#6FA2D8", .40)), blur=60, uid="gm"):
    out = '<rect width="%s" height="%s" fill="%s"/><g filter="url(#%s)">' % (w, h, base, uid)
    for (x, y, r, col, a) in blobs: out += '<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="%s"/>' % (n(w * x), n(h * y), n(min(w, h) * r), col, a)
    return svg(w, h, out + "</g>", '<filter id="%s" x="-30%%" y="-30%%" width="160%%" height="160%%"><feGaussianBlur stdDeviation="%s"/></filter>' % (uid, blur), extra='style="overflow:hidden"')

# 21 --------------------------------------------------------------- ribbon banner (folded tails)
def ribbon_banner(w=520, h=70, fold=26, color="#A83B33", text="Why now", ink="#fff", font_px=26, font="Inter"):
    f = fold; body = '<polygon points="%s" fill="%s"/>' % (" ".join("%s,%s" % (n(a), n(b)) for a, b in [(0, f * .5), (f * 1.1, f * .5), (f * 1.1, h - f * .3), (0, h - f * .3), (f * .45, h * .5 + f * .1)]), shade(color, .72))
    body += '<polygon points="%s" fill="%s"/>' % (" ".join("%s,%s" % (n(a), n(b)) for a, b in [(w, f * .5), (w - f * 1.1, f * .5), (w - f * 1.1, h - f * .3), (w, h - f * .3), (w - f * .45, h * .5 + f * .1)]), shade(color, .72))
    body += '<rect x="%s" y="0" width="%s" height="%s" fill="%s"/><polygon points="%s,%s %s,%s %s,%s" fill="%s"/><polygon points="%s,%s %s,%s %s,%s" fill="%s"/>' % (n(f * .9), n(w - f * 1.8), n(h - f * .5), color, n(f * .9), n(h - f * .5), n(f * 1.1), n(h - f * .3 + 0), n(f * 1.1 + 0), n(h - f * .5), shade(color, .55), n(w - f * .9), n(h - f * .5), n(w - f * 1.1), n(h - f * .3), n(w - f * 1.1), n(h - f * .5), shade(color, .55))
    body += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(w / 2), n((h - f * .5) / 2), font, font_px, ink, text)
    return svg(w, h, body)

# 22 --------------------------------------------------------------- rising arrow (block arrow with gradient)
def rising_arrow(w=300, h=300, color="#4986C8", shaft=.34, head=.42, tilt=0, uid="ra"):
    sw = w * shaft; hx = w * head; cx = w / 2
    pts = [(cx - sw / 2, h), (cx - sw / 2, h * .46), (cx - hx, h * .46), (cx, 0), (cx + hx, h * .46), (cx + sw / 2, h * .46), (cx + sw / 2, h)]
    return svg(w, h, '<polygon points="%s" fill="url(#%s)"/>' % (" ".join("%s,%s" % (n(a), n(b)) for a, b in pts), uid), lin(uid, shade(color, 1.35), color, .95, .95))

# 23 --------------------------------------------------------------- staircase
def stairs(w=520, h=300, steps=5, color="#A83B33", gap=6, labels=None, ink="#fff", font_px=20, font="Inter"):
    sw = (w - gap * (steps - 1)) / steps; out = ""
    for i in range(steps):
        sh = h * (.28 + .72 * (i + 1) / steps); x = i * (sw + gap); out += '<rect x="%s" y="%s" width="%s" height="%s" rx="8" fill="%s"/>' % (n(x), n(h - sh), n(sw), n(sh), shade(color, 1.45 - .45 * (i + 1) / steps * 1.0))
        if labels: out += '<text x="%s" y="%s" text-anchor="middle" font-family="%s" font-weight="700" font-size="%s" fill="%s">%s</text>' % (n(x + sw / 2), n(h - sh + 30), font, font_px, ink, labels[i % len(labels)])
    return svg(w, h, out)

# 24 --------------------------------------------------------------- dot grid / halftone pattern
def dot_grid(w=480, h=240, step=18, r=2.2, color="#A83B33", alpha=.22, fade="radial", uid="dg"):
    out = ""; cx, cy = w / 2, h / 2; mx = math.hypot(cx, cy)
    for iy in range(int(h / step) + 1):
        for ix in range(int(w / step) + 1):
            x, y = ix * step, iy * step; k = 1 - (math.hypot(x - cx, y - cy) / mx if fade == "radial" else 0)
            if k > .05: out += '<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="%s"/>' % (x, y, n(r * (.4 + .6 * k)), color, n(alpha * (.3 + .7 * k)))
    return svg(w, h, out)

# 25 --------------------------------------------------------------- cycle arrows (n arcs with heads)
def cycle_arrows(size=360, k=3, stroke=30, gap_deg=14, colors=("#A83B33", "#D46A60", "#D8A44A"), head=30, labels=None, font="Inter", font_px=16):
    c = size / 2; r = size / 2 - stroke - 8 - head * .2; out = ""
    for i in range(k):
        a0 = -90 + 360 * i / k + gap_deg / 2
        a1 = -90 + 360 * (i + 1) / k - gap_deg / 2 - math.degrees(head / r)          # arc stops where the head begins
        s_, e_ = pt(c, c, r, a0), pt(c, c, r, a1); col = colors[i % len(colors)]
        out += '<path d="M%s %s A%s %s 0 0 1 %s %s" fill="none" stroke="%s" stroke-width="%s"/>' % (n(s_[0]), n(s_[1]), n(r), n(r), n(e_[0]), n(e_[1]), col, stroke)
        ux, uy = math.cos(math.radians(a1)), math.sin(math.radians(a1)); tx, ty = -uy, ux            # radial unit, clockwise tangent
        tip = (e_[0] + tx * head, e_[1] + ty * head); hw = stroke * .85
        out += '<polygon points="%s,%s %s,%s %s,%s" fill="%s"/>' % (n(e_[0] + ux * hw), n(e_[1] + uy * hw), n(e_[0] - ux * hw), n(e_[1] - uy * hw), n(tip[0]), n(tip[1]), col)
        if labels:
            lx, ly = pt(c, c, r, a0 + (a1 - a0) / 2); out += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="700" font-size="%s" fill="#fff">%s</text>' % (n(lx), n(ly), font, font_px, labels[i % len(labels)])
    return svg(size, size, out)

# 26 --------------------------------------------------------------- tab header band (Huawei card header with notch)
def tab_header(w=420, h=64, color="#A83B33", text="STEP 01", tag="Readiness", ink="#F8D77B", tag_fill="#fff", tag_ink="#A83B33", r=14, font="Barlow", font_px=26, uid="th"):
    body = '<path d="M0 %s V%s Q0 0 %s 0 H%s Q%s 0 %s %s V%s Z" fill="url(#%s)"/>' % (n(h), n(r), n(r), n(w - r), n(w), n(w), n(r), n(h), uid)
    body += '<text x="22" y="%s" dominant-baseline="central" font-family="%s" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(h / 2), font, font_px, ink, text)
    tw = len(tag) * 11 + 28; body += '<rect x="%s" y="%s" width="%s" height="30" rx="15" fill="%s"/><text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="Inter" font-weight="700" font-size="16" fill="%s">%s</text>' % (n(w - tw - 16), n(h / 2 - 15), n(tw), tag_fill, n(w - tw / 2 - 16), n(h / 2), tag_ink, tag)
    return svg(w, h, body, lin(uid, shade(color, 1.12), shade(color, .8)))

# 27 --------------------------------------------------------------- speech-bubble callout
def callout(w=300, h=120, r=18, tail="bl", color="#FFFFFF", stroke="#A83B33", text="", ink="#221E1F", font="Inter", font_px=19, shadow=True, uid="co"):
    tx = 34 if "l" in tail else w - 34 - 26; ty = h; pts = "%s,%s %s,%s %s,%s" % (n(tx), n(ty - 1), n(tx + 26), n(ty - 1), n(tx + (6 if "l" in tail else 20)), n(ty + 24))
    body = '<g %s><rect x="2" y="2" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="2.5"/><polygon points="%s" fill="%s" stroke="%s" stroke-width="2.5" stroke-linejoin="round"/><rect x="%s" y="%s" width="30" height="5" fill="%s"/></g>' % (('filter="url(#%s)"' % uid) if shadow else "", n(w - 4), n(h - 4), r, color, stroke, pts, color, stroke, n(tx + 2), n(ty - 4), color)
    body += '<text x="%s" y="%s" text-anchor="middle" dominant-baseline="central" font-family="%s" font-weight="600" font-size="%s" fill="%s">%s</text>' % (n(w / 2), n(h / 2), font, font_px, ink, text)
    return svg(w, h + 30, body, shadow_filter(uid, 6, 10, .16, stroke))

# 28 --------------------------------------------------------------- photo masks: circle crop w/ ring, wavy-bottom, sliced strips (clipPath around an <image>)
def photo_circle(size=300, href="", ring=10, ring_color="#FFFFFF", shadow=True, fallback="#6FA2D8", uid="pc"):
    r = size / 2 - ring - 6; c = size / 2
    img = ('<image href="%s" x="0" y="0" width="%s" height="%s" preserveAspectRatio="xMidYMid slice" clip-path="url(#%sc)"/>' % (_html.escape(href), size, size, uid)) if href else '<circle cx="%s" cy="%s" r="%s" fill="%s"/>' % (n(c), n(c), n(r), fallback)
    body = '<circle cx="%s" cy="%s" r="%s" fill="%s" %s/>' % (n(c), n(c), n(r + ring), ring_color, ('filter="url(#%ss)"' % uid) if shadow else "") + img
    return svg(size, size, body, '<clipPath id="%sc"><circle cx="%s" cy="%s" r="%s"/></clipPath>' % (uid, n(c), n(c), n(r)) + shadow_filter(uid + "s", 8, 16, .25))
def photo_wavy(w=520, h=320, href="", amp=26, periods=1.2, fallback="#6FA2D8", uid="pw"):
    hp = w / (periods * 2); d = "M0 0 H%s V%s" % (w, h - amp * 2); x = w
    for i in range(int(periods * 2) + 2):
        x1 = x - hp; sg = 1 if i % 2 == 0 else -1; d += " C%s %s %s %s %s %s" % (n(x - hp * .36), n(h - amp * 2 + sg * amp * 1.33), n(x1 + hp * .36), n(h - amp * 2 + sg * amp * 1.33), n(x1), n(h - amp * 2)); x = x1
    d += " V0 Z"; img = ('<image href="%s" width="%s" height="%s" preserveAspectRatio="xMidYMid slice" clip-path="url(#%s)"/>' % (_html.escape(href), w, h, uid)) if href else '<rect width="%s" height="%s" fill="%s" clip-path="url(#%s)"/>' % (w, h, fallback, uid)
    return svg(w, h, img, '<clipPath id="%s"><path d="%s"/></clipPath>' % (uid, d))
def photo_slices(w=640, h=320, k=4, skew=.10, gap=10, hrefs=(), fallbacks=("#4986C8", "#375787", "#6FA2D8", "#D7B977"), uid="ps"):
    sw = (w - gap * (k - 1)) / k; sk = h * skew; out = ""; defs = ""
    for i in range(k):
        x = i * (sw + gap); defs += '<clipPath id="%s%d"><polygon points="%s,0 %s,0 %s,%s %s,%s"/></clipPath>' % (uid, i, n(x + sk), n(x + sw + sk), n(x + sw), n(h), n(x), n(h))
        out += ('<image href="%s" width="%s" height="%s" preserveAspectRatio="xMidYMid slice" clip-path="url(#%s%d)"/>' % (_html.escape(hrefs[i]), w, h, uid, i)) if i < len(hrefs) else '<rect width="%s" height="%s" fill="%s" clip-path="url(#%s%d)"/>' % (w, h, fallbacks[i % len(fallbacks)], uid, i)
    return svg(w + sk, h, out, defs)

# 29 --------------------------------------------------------------- mini charts: sparkline, bars, half-gauge, progress
def sparkline(w=220, h=70, vals=(3, 5, 4, 7, 6, 9, 12), color="#A83B33", fill_alpha=.22, uid="sp"):
    mn, mx = min(vals), max(vals); pts = [(i * (w - 8) / (len(vals) - 1) + 4, h - 8 - (v - mn) / (mx - mn) * (h - 20)) for i, v in enumerate(vals)]
    d = "M" + " L".join("%s %s" % (n(a), n(b)) for a, b in pts)
    return svg(w, h, '<path d="%s L%s %s L4 %s Z" fill="url(#%s)"/><path d="%s" fill="none" stroke="%s" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/><circle cx="%s" cy="%s" r="5" fill="#fff" stroke="%s" stroke-width="3"/>' % (d, n(pts[-1][0]), n(h), n(h), uid, d, color, n(pts[-1][0]), n(pts[-1][1]), color), lin(uid, color, color, fill_alpha, 0))
def mini_bars(w=220, h=90, vals=(.4, .6, .5, .8, 1.0), color="#A83B33", hi=-1, gap=8, r=5, mute_alpha=.28):
    bw = (w - gap * (len(vals) - 1)) / len(vals); out = ""
    for i, v in enumerate(vals): out += '<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" fill-opacity="%s"/>' % (n(i * (bw + gap)), n(h - v * h), n(bw), n(v * h), r, color, 1 if i == (hi % len(vals)) else mute_alpha)
    return svg(w, h, out)
def half_gauge(w=300, value=.72, stroke=26, color="#A83B33", text="72", ink="#221E1F", font="Barlow", uid="hg"):
    r = (w - stroke) / 2; cx = w / 2; cy = r + stroke / 2; h = cy + 8; a = 180 + 180 * value; e = pt(cx, cy, r, a)
    body = '<path d="M%s %s A%s %s 0 0 1 %s %s" fill="none" stroke="%s" stroke-opacity=".14" stroke-width="%s" stroke-linecap="round"/>' % (n(cx - r), n(cy), n(r), n(r), n(cx + r), n(cy), color, stroke)
    body += '<path d="M%s %s A%s %s 0 0 1 %s %s" fill="none" stroke="url(#%s)" stroke-width="%s" stroke-linecap="round"/>' % (n(cx - r), n(cy), n(r), n(r), n(e[0]), n(e[1]), uid, stroke)
    body += '<text x="%s" y="%s" text-anchor="middle" font-family="%s" font-weight="800" font-size="%s" fill="%s">%s</text>' % (n(cx), n(cy - 4), font, n(w * .24), ink, text)
    return svg(w, h, body, lin(uid, shade(color, 1.35), color, 1, 1, 0, 0, 1, 0))
def progress_pill(w=260, h=18, value=.7, color="#A83B33", track_alpha=.14):
    return svg(w, h, '<rect width="%s" height="%s" rx="%s" fill="%s" fill-opacity="%s"/><rect width="%s" height="%s" rx="%s" fill="%s"/>' % (w, h, h / 2, color, track_alpha, n(w * value), h, h / 2, color))

# 30 --------------------------------------------------------------- sunburst rays
def sunburst(size=400, rays=24, color="#D7B977", alpha=.20, inner=.12, uid="sb"):
    c = size / 2; out = ""; R = size * .75
    for i in range(0, rays, 1):
        if i % 2: continue
        a0 = 360 * i / rays; a1 = 360 * (i + 1) / rays; s, e = pt(c, c, R, a0), pt(c, c, R, a1); out += '<polygon points="%s,%s %s,%s %s,%s" fill="url(#%s)"/>' % (n(c), n(c), n(s[0]), n(s[1]), n(e[0]), n(e[1]), uid)
    return svg(size, size, out, rad(uid, color, alpha * 2, 0, .5, .5, .55), extra='style="overflow:hidden"')

# 31 --------------------------------------------------------------- curly brace "}" (tip points right)
def curly_brace(w=40, h=240, color="#A83B33", width=4):
    x = w * .5; d = ("M0 0 C%s 0 %s %s %s %s L%s %s C%s %s %s %s %s %s C%s %s %s %s %s %s L%s %s C%s %s %s %s 0 %s") % (
        n(x), n(x), n(h * .02), n(x), n(h * .14), n(x), n(h * .36), n(x), n(h * .47), n(w * .8), n(h * .5), n(w), n(h * .5),
        n(w * .8), n(h * .5), n(x), n(h * .53), n(x), n(h * .64), n(x), n(h * .86), n(x), n(h * .98), n(x), n(h), n(h))
    return svg(w, h, '<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round"/>' % (d, color, width))

# 32 --------------------------------------------------------------- twin-peak / pillar columns with capital (4-pillar archetype)
def pillar(w=200, h=300, color="#A83B33", cap=22, base=26, fluting=3, uid="pl"):
    body = '<rect x="0" y="0" width="%s" height="%s" rx="4" fill="%s"/>' % (w, cap, shade(color, .8)) + '<rect x="10" y="%s" width="%s" height="%s" fill="url(#%s)"/>' % (cap, w - 20, h - cap - base, uid)
    for i in range(1, fluting + 1): x = 10 + (w - 20) * i / (fluting + 1); body += '<path d="M%s %s V%s" stroke="#fff" stroke-opacity=".28" stroke-width="2"/>' % (n(x), n(cap + 6), n(h - base - 6))
    body += '<rect x="0" y="%s" width="%s" height="%s" rx="4" fill="%s"/>' % (n(h - base), w, base, shade(color, .8))
    return svg(w, h, body, lin(uid, shade(color, 1.15), shade(color, .85), 1, 1, 0, 0, 1, 0))

# 33 --------------------------------------------------------------- layered mountain ridges (CC0-safe stand-in for a landscape photo)
def ridge_layers(w=640, h=260, layers=4, seed=3, rough=.55, far="#C9DCF2", near="#1F3A5F", base=.55, iters=7, haze=.28, blur_far=3.0, uid="rg"):
    rng = random.Random(seed); out = ""; defs = ""
    for L in range(layers):                                          # far (L=0) -> near
        t = L / max(1, layers - 1); y0 = h * (base - .12 * (1 - t) + .02 * L); amp = h * (.30 - .06 * t)
        ys = [0.0, 0.0]; disp = amp
        for _ in range(iters):
            nxt = []
            for a, b in zip(ys, ys[1:]): nxt += [a, (a + b) / 2 + rng.uniform(-disp, disp)]
            nxt.append(ys[-1]); ys = nxt; disp *= rough
        step = w / (len(ys) - 1); d = "M0 %s" % n(h) + "".join(" L%s %s" % (n(i * step), n(y0 + v)) for i, v in enumerate(ys)) + " L%s %s Z" % (n(w), n(h))
        def mixc(a, b, k):
            A = [int(a[i:i+2], 16) for i in (1, 3, 5)]; B = [int(b[i:i+2], 16) for i in (1, 3, 5)]; return "#%02X%02X%02X" % tuple(round(x + (y - x) * k) for x, y in zip(A, B))
        col = mixc(far, near, t ** .8); defs += '<filter id="%s%d"><feGaussianBlur stdDeviation="%s"/></filter>' % (uid, L, n(blur_far * (1 - t)))
        out += '<path d="%s" fill="%s" filter="url(#%s%d)"/>' % (d, col, uid, L)
        out += '<rect y="%s" width="%s" height="%s" fill="#fff" fill-opacity="%s"/>' % (n(y0 + amp * .8), w, n(h), n(haze * (1 - t) * .5))
    return svg(w, h, out, defs, extra='style="overflow:hidden"')

# 34 --------------------------------------------------------------- city skyline with lit windows
def skyline(w=640, h=240, seed=5, color="#0E1C34", window="#F8D77B", lit=.32, n_min=44, n_max=96, tall=.82, cell=14, uid="sk"):
    rng = random.Random(seed); x = -10; out = ""
    while x < w:
        bw = rng.randint(n_min, n_max); bh = rng.uniform(.25, tall) * h * (1.0 if rng.random() > .25 else .55)
        out += '<rect x="%s" y="%s" width="%s" height="%s" fill="%s"/>' % (n(x), n(h - bh), bw, n(bh + 2), color)
        for wy in range(int(h - bh + 12), int(h - 8), cell):
            for wx in range(int(x + 8), int(x + bw - 10), cell):
                if rng.random() < lit: out += '<rect x="%d" y="%d" width="5" height="7" fill="%s" fill-opacity="%s"/>' % (wx, wy, window, n(rng.uniform(.45, .95)))
        x += bw + rng.randint(0, 6)
    return svg(w, h, out, extra='style="overflow:hidden"')


def seed_of(key: str | int) -> int:
    """Deterministic integer seed derived from slide id or string (spec 9.1 #10)."""
    if isinstance(key, int):
        return key
    return int(hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:8], 16)


PRIMITIVES = {
    "arc_ring_kpi": arc_ring_kpi,
    "half_gauge": half_gauge,
    "donut_segments": donut_segments,
    "sparkline": sparkline,
    "mini_bars": mini_bars,
    "progress_pill": progress_pill,
    "chevron_flow": chevron_flow,
    "curved_connector": curved_connector,
    "cycle_arrows": cycle_arrows,
    "timeline_nodes": timeline_nodes,
    "stairs": stairs,
    "rising_arrow": rising_arrow,
    "curly_brace": curly_brace,
    "hub_spoke": hub_spoke,
    "orbit_rings": orbit_rings,
    "funnel": funnel,
    "pyramid": pyramid,
    "matrix_2x2": matrix_2x2,
    "venn": venn,
    "isometric_stack": isometric_stack,
    "ellipse_podium": ellipse_podium,
    "house_roof": house_roof,
    "pillar": pillar,
    "tab_header": tab_header,
    "ribbon_banner": ribbon_banner,
    "callout": callout,
    "glass_card": glass_card,
    "wave_band": wave_band,
    "bleeding_circle": bleeding_circle,
    "swoosh_arc": swoosh_arc,
    "blob": blob,
    "gradient_mesh": gradient_mesh,
    "sunburst": sunburst,
    "dot_grid": dot_grid,
    "photo_circle": photo_circle,
    "photo_wavy": photo_wavy,
    "photo_slices": photo_slices,
    "ridge_layers": ridge_layers,
    "skyline": skyline,
}

# Section 9 PPTX tiers: "N" = native editable PPTX shapes, "P" = 2x picture listed in pptx_fallbacks (law 4).
PPTX_TIERS: dict[str, str] = {
    "arc_ring_kpi": "N",
    "half_gauge": "N",
    "donut_segments": "N",
    "sparkline": "N",
    "mini_bars": "N",
    "progress_pill": "N",
    "chevron_flow": "N",
    "curved_connector": "N",
    "cycle_arrows": "N",
    "timeline_nodes": "N",
    "stairs": "N",
    "rising_arrow": "N",
    "curly_brace": "N",
    "hub_spoke": "N",
    "orbit_rings": "N",
    "funnel": "N",
    "pyramid": "N",
    "matrix_2x2": "N",
    "venn": "N",
    "isometric_stack": "N",
    "ellipse_podium": "N",
    "house_roof": "N",
    "pillar": "N",
    "tab_header": "N",
    "ribbon_banner": "N",
    "callout": "N",
    "glass_card": "N",
    "wave_band": "P",
    "bleeding_circle": "P",
    "swoosh_arc": "P",
    "blob": "P",
    "gradient_mesh": "P",
    "sunburst": "P",
    "dot_grid": "P",
    "photo_circle": "N",
    "photo_wavy": "P",
    "photo_slices": "N",
    "ridge_layers": "P",
    "skyline": "P",
}

_VB_RE = re.compile(r'viewBox="0 0 ([\d.]+) ([\d.]+)"')


def embed(
    name: str,
    *,
    x: float | None = None,
    y: float | None = None,
    w: float | None = None,
    h: float | None = None,
    layer: str | None = None,
    bleed: bool = False,
    cls: str = "",
    style: str = "",
    force_pic: bool = False,
    **params,
) -> str:
    """Wrap a primitive SVG for HTML placement and PPTX export (Tier N native or Tier P picture)."""
    fn = PRIMITIVES[name]
    names = inspect.signature(fn).parameters
    if w is not None and "w" in names:
        params.setdefault("w", w)
    if h is not None and "h" in names:
        params.setdefault("h", h)
    raw = fn(**params)
    m = _VB_RE.search(raw)
    vw = float(m.group(1)) if m else float(w or 100)
    vh = float(m.group(2)) if m else float(h or 100)
    tier = "P" if force_pic else PPTX_TIERS[name]
    attrs = [f'data-prim="{name}"', f'data-tier="{tier}"']
    if layer:
        attrs.append(f'data-layer="{layer}"')
        if layer == "L1":
            attrs.append('data-alpha="0.20"')
    if bleed:
        attrs.append('data-bleed="1"')
    if tier == "P":
        attrs.append('data-x="pic"')
        attrs.append(f'data-why="primitive:{name}"')
    else:
        payload = _html.escape(json.dumps({"name": name, "vw": vw, "vh": vh, "params": params}, separators=(",", ":")), quote=True)
        attrs.append('data-x="shape"')
        attrs.append(f'data-shape="{payload}"')
    st_parts = []
    if x is not None or y is not None:
        st_parts.append("position:absolute")
        if x is not None:
            st_parts.append(f"left:{n(x)}px")
        if y is not None:
            st_parts.append(f"top:{n(y)}px")
    if w is not None:
        st_parts.append(f"width:{n(w)}px")
    if h is not None:
        st_parts.append(f"height:{n(h)}px")
    if layer == "L1":
        st_parts.append("pointer-events:none")
    if style:
        st_parts.append(style.rstrip(";"))
    if w is not None or h is not None:
        raw = re.sub(r'width="[\d.]+"\s+height="[\d.]+"', 'width="100%" height="100%"', raw, count=1)
    c_attr = f' class="prim prim-{name}{(" " + cls) if cls else ""}"'
    s_attr = f' style="{";".join(st_parts)}"' if st_parts else ""
    return f"<div{c_attr} {' '.join(attrs)}{s_attr}>{raw}</div>"


def add_pptx_shape(slide, it: dict, st=None, page=None, si: int = 0, fallbacks: list | None = None, allowed: set | None = None) -> bool:
    from .shapes_pptx import add_pptx_shape as _add
    return _add(slide, it, st=st, page=page, si=si, fallbacks=fallbacks, allowed=allowed)

