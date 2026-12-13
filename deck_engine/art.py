"""Procedural images. Generated here, so they are CC0 by construction and need no download.
Each generator returns an SVG string sized w x h, seeded so the same deck re-renders the same."""
from __future__ import annotations

import base64
import random

from .util import mix

KINDS = ("skyline", "skyline-line", "mountains", "facade", "aisles", "mesh", "rays", "gradient", "containers", "road",
         "topology", "ui-dms", "ui-agents")


def svg(kind: str, w: int, h: int, pal: dict, seed="1") -> str:
    if kind not in KINDS:
        raise ValueError(f"art '{kind}' not in {KINDS}")
    r = random.Random(f"{kind}:{seed}")
    body = globals()["_" + kind.replace("-", "_")](w, h, pal, r)
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid slice">{body}</svg>'


def data_uri(kind, w, h, pal, seed="1") -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg(kind, w, h, pal, seed).encode()).decode()


def _grad(id_, stops, vertical=True):
    a = 'x1="0" y1="0" x2="0" y2="1"' if vertical else 'x1="0" y1="0" x2="1" y2="0"'
    s = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{op}"/>' for o, c, op in stops)
    return f'<linearGradient id="{id_}" {a}>{s}</linearGradient>'


def _skyline(w, h, p, r):
    sky1, sky2 = p.get("deep", "#06142B"), p.get("glow", "#2A5FA8")
    acc = p.get("accent", "#5AB4FF")
    out = [f'<defs>{_grad("sky", [(0, sky1, 1), (0.62, sky2, 1), (1, mix(sky2, "#F3B27A", 0.35), 1)])}'
           f'{_grad("wat", [(0, mix(sky2, "#000000", 0.35), 1), (1, sky1, 1)])}'
           f'<radialGradient id="glow" cx="0.7" cy="0.62" r="0.45"><stop offset="0" stop-color="{acc}" stop-opacity=".55"/><stop offset="1" stop-color="{acc}" stop-opacity="0"/></radialGradient></defs>',
           f'<rect width="{w}" height="{h}" fill="url(#sky)"/><rect width="{w}" height="{h}" fill="url(#glow)"/>']
    horizon = h * 0.72
    for layer, (shade, hmax, wmin, wmax) in enumerate([(0.55, 0.42, 30, 90), (0.72, 0.55, 40, 120), (0.88, 0.38, 50, 160)]):
        x = -20
        col = mix(sky1, "#000000", shade * 0.5) if layer < 2 else mix(sky1, "#000000", 0.55)
        while x < w:
            bw = r.uniform(wmin, wmax) * w / 1920
            bh = r.uniform(0.08, hmax) * h * (1.35 if r.random() < 0.07 else 1)
            y = horizon - bh
            out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh + 2:.0f}" fill="{col}"/>')
            if r.random() < 0.18:
                out.append(f'<rect x="{x + bw * 0.45:.0f}" y="{y - bh * 0.18:.0f}" width="{max(2, bw * 0.08):.0f}" height="{bh * 0.18:.0f}" fill="{col}"/>')
            if layer == 2:
                for _ in range(int(bw * bh / 900)):
                    wx, wy = x + r.uniform(4, bw - 6), y + r.uniform(6, bh - 6)
                    out.append(f'<rect x="{wx:.0f}" y="{wy:.0f}" width="3" height="4" fill="{r.choice(["#FFE6A8", acc, "#FFFFFF"])}" opacity="{r.uniform(.35, .9):.2f}"/>')
            x += bw + r.uniform(0, 8)
    out.append(f'<rect y="{horizon:.0f}" width="{w}" height="{h - horizon:.0f}" fill="url(#wat)"/>')
    for _ in range(140):
        x, y = r.uniform(0, w), r.uniform(horizon + 4, h)
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{r.uniform(8, 40):.0f}" height="1.5" fill="{r.choice(["#FFE6A8", acc])}" opacity="{r.uniform(.1, .45):.2f}"/>')
    return "".join(out)


def _skyline_line(w, h, p, r):
    acc = p.get("accent", "#C7000B")
    ink = p.get("line", "#C9CDD2")
    base = h * 0.92
    out = [f'<rect width="{w}" height="{h}" fill="{p.get("paper", "#FFFFFF")}" fill-opacity="0"/>']
    x = 0
    while x < w:
        bw = r.uniform(26, 90) * w / 1920
        bh = r.uniform(0.12, 0.62) * h
        tall = r.random() < 0.08
        if tall:
            bh *= 1.4
        out.append(f'<rect x="{x:.0f}" y="{base - bh:.0f}" width="{bw:.0f}" height="{bh:.0f}" fill="none" stroke="{acc if tall else ink}" stroke-width="{1.6 if tall else 1}"/>')
        for k in range(1, int(bh / 22)):
            out.append(f'<line x1="{x + 4:.0f}" x2="{x + bw - 4:.0f}" y1="{base - bh + k * 22:.0f}" y2="{base - bh + k * 22:.0f}" stroke="{ink}" stroke-width=".6" opacity=".6"/>')
        x += bw + r.uniform(2, 14)
    out.append(f'<line x1="0" x2="{w}" y1="{base:.0f}" y2="{base:.0f}" stroke="{ink}" stroke-width="1.2"/>')
    return "".join(out)


def _mountains(w, h, p, r):
    top, mid = p.get("deep", "#0A3D91"), p.get("glow", "#6FA6F0")
    out = [f'<defs>{_grad("s", [(0, top, 1), (0.7, mid, 1), (1, "#EAF3FF", 1)])}{_grad("fog", [(0, "#FFFFFF", 0), (1, "#FFFFFF", 0.9)])}</defs>',
           f'<rect width="{w}" height="{h}" fill="url(#s)"/>',
           f'<circle cx="{w * 0.72:.0f}" cy="{h * 0.34:.0f}" r="{h * 0.22:.0f}" fill="#FFFFFF" opacity=".10"/>']
    for k, (y0, amp, shade) in enumerate([(0.55, 0.20, 0.25), (0.66, 0.16, 0.45), (0.78, 0.12, 0.65)]):
        pts = [(0, h)]
        x = 0
        y = h * y0
        while x <= w + 60:
            pts.append((x, y))
            x += r.uniform(40, 120)
            y = h * y0 + r.uniform(-amp, amp) * h * (0.7 if r.random() < 0.3 else 1)
        pts.append((w, h))
        col = mix(top, "#020814", shade)
        out.append(f'<polygon points="{" ".join(f"{a:.0f},{b:.0f}" for a, b in pts)}" fill="{col}"/>')
        # snow caps
        for (a, b), (c, d) in zip(pts[1:-2], pts[2:-1]):
            if b < h * (y0 - amp * 0.45):
                out.append(f'<polygon points="{a:.0f},{b:.0f} {(a + c) / 2:.0f},{(b + d) / 2 + 14:.0f} {a + (c - a) * 0.2:.0f},{b + 20:.0f}" fill="#FFFFFF" opacity=".55"/>')
        out.append(f'<rect y="{h * (y0 - 0.05):.0f}" width="{w}" height="{h * 0.25:.0f}" fill="url(#fog)" opacity="{0.25 + 0.15 * k:.2f}"/>')
    return "".join(out)


def _facade(w, h, p, r):
    bg = p.get("paper", "#F1EEE8")
    out = [f'<rect width="{w}" height="{h}" fill="{mix(bg, "#FFFFFF", 0.3)}"/>']
    # building in two-point perspective, greyscale concrete
    lx, rx, top, bot = w * 0.18, w * 0.98, h * 0.04, h * 1.02
    mid = w * 0.46
    out.append(f'<polygon points="{lx:.0f},{top + h * 0.10:.0f} {mid:.0f},{top:.0f} {mid:.0f},{bot:.0f} {lx:.0f},{bot:.0f}" fill="#BDBDBA"/>')
    out.append(f'<polygon points="{mid:.0f},{top:.0f} {rx:.0f},{top + h * 0.12:.0f} {rx:.0f},{bot:.0f} {mid:.0f},{bot:.0f}" fill="#E4E3DF"/>')
    rows = 11
    for i in range(rows):
        t = i / rows
        yL = top + h * 0.10 + (bot - top - h * 0.10) * t
        yM = top + (bot - top) * t
        yR = top + h * 0.12 + (bot - top - h * 0.12) * t
        for j in range(3):
            a, b = lx + (mid - lx) * (0.08 + j * 0.31), lx + (mid - lx) * (0.08 + j * 0.31 + 0.22)
            ya = yL + (yM - yL) * (a - lx) / (mid - lx)
            yb = yL + (yM - yL) * (b - lx) / (mid - lx)
            out.append(f'<polygon points="{a:.0f},{ya + 14:.0f} {b:.0f},{yb + 14:.0f} {b:.0f},{yb + 52:.0f} {a:.0f},{ya + 52:.0f}" fill="#3A3A3A"/>')
        for j in range(6):
            a, b = mid + (rx - mid) * (0.05 + j * 0.16), mid + (rx - mid) * (0.05 + j * 0.16 + 0.07)
            ya = yM + (yR - yM) * (a - mid) / (rx - mid)
            yb = yM + (yR - yM) * (b - mid) / (rx - mid)
            out.append(f'<polygon points="{a:.0f},{ya + 16:.0f} {b:.0f},{yb + 16:.0f} {b:.0f},{yb + 50:.0f} {a:.0f},{ya + 50:.0f}" fill="#4A4A48"/>')
    return "".join(out)


def _aisles(w, h, p, r):
    vx, vy = w * 0.5, h * 0.42
    out = [f'<rect width="{w}" height="{h}" fill="#D9D4CC"/>',
           f'<polygon points="0,{h} {w},{h} {vx + 30:.0f},{vy:.0f} {vx - 30:.0f},{vy:.0f}" fill="#B8B2A8"/>']
    for side in (-1, 1):
        for k in range(9):
            t0, t1 = k / 9, (k + 1) / 9
            def X(t, s=side):
                return vx + s * (30 + (w * 0.5 - 30) * (1 - t) ** 1.6)
            x0, x1 = X(t0), X(t1)
            yt0, yt1 = vy - (vy - 0) * (1 - t0) ** 1.6, vy - (vy - 0) * (1 - t1) ** 1.6
            yb0, yb1 = vy + (h * 0.9 - vy) * (1 - t0) ** 1.6, vy + (h * 0.9 - vy) * (1 - t1) ** 1.6
            for lvl in range(4):
                f0, f1 = lvl / 4, (lvl + 0.78) / 4
                pts = [(x0, yt0 + (yb0 - yt0) * f0), (x1, yt1 + (yb1 - yt1) * f0), (x1, yt1 + (yb1 - yt1) * f1), (x0, yt0 + (yb0 - yt0) * f1)]
                col = r.choice(["#C7894B", "#B5773D", "#D8A066", "#8F6A44", "#E1B07A"])
                out.append(f'<polygon points="{" ".join(f"{a:.0f},{b:.0f}" for a, b in pts)}" fill="{col}"/>')
            out.append(f'<line x1="{x0:.0f}" y1="{yt0:.0f}" x2="{x0:.0f}" y2="{yb0:.0f}" stroke="#E8590C" stroke-width="{max(1, 6 * (1 - t0)):.1f}"/>')
    out.append(f'<rect width="{w}" height="{h * 0.08:.0f}" fill="#F3F1EC" opacity=".8"/>')
    return "".join(out)


def _mesh(w, h, p, r):
    deep, acc = p.get("deep", "#07142A"), p.get("accent", "#4DA3FF")
    out = [f'<defs><radialGradient id="g" cx="0.7" cy="0.3" r="0.8"><stop offset="0" stop-color="{mix(deep, acc, 0.35)}"/><stop offset="1" stop-color="{deep}"/></radialGradient></defs>',
           f'<rect width="{w}" height="{h}" fill="url(#g)"/>']
    pts = [(r.uniform(0, w), r.uniform(0, h)) for _ in range(70)]
    for i, (x, y) in enumerate(pts):
        for (a, b) in pts[i + 1:]:
            d = ((x - a) ** 2 + (y - b) ** 2) ** 0.5
            if d < w * 0.12:
                out.append(f'<line x1="{x:.0f}" y1="{y:.0f}" x2="{a:.0f}" y2="{b:.0f}" stroke="{acc}" stroke-opacity="{0.35 * (1 - d / (w * 0.12)):.2f}" stroke-width="1"/>')
    for x, y in pts:
        rr = r.uniform(1.5, 4.5)
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rr * 3:.1f}" fill="{acc}" opacity=".08"/><circle cx="{x:.0f}" cy="{y:.0f}" r="{rr:.1f}" fill="{acc}" opacity=".8"/>')
    return "".join(out)


def _rays(w, h, p, r):
    deep, acc = p.get("deep", "#0A3D91"), p.get("accent", "#BFE0FF")
    ox, oy = w * 0.74, h * 0.36
    out = [f'<defs>{_grad("s", [(0, deep, 1), (1, mix(deep, "#FFFFFF", 0.45), 1)])}'
           f'<radialGradient id="o" cx="{ox / w:.2f}" cy="{oy / h:.2f}" r="0.5"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".9"/><stop offset=".15" stop-color="{acc}" stop-opacity=".45"/><stop offset="1" stop-color="{acc}" stop-opacity="0"/></radialGradient></defs>',
           f'<rect width="{w}" height="{h}" fill="url(#s)"/>']
    for k in range(7):
        a = 3.0 + k * 0.07
        spread = 0.05 + k * 0.01
        import math
        x1, y1 = ox + 2.4 * w * math.cos(a - spread), oy + 2.4 * w * math.sin(a - spread)
        x2, y2 = ox + 2.4 * w * math.cos(a + spread), oy + 2.4 * w * math.sin(a + spread)
        out.append(f'<polygon points="{ox:.0f},{oy:.0f} {x1:.0f},{y1:.0f} {x2:.0f},{y2:.0f}" fill="{acc}" opacity="{0.10 - k * 0.01:.2f}"/>')
    out.append(f'<rect width="{w}" height="{h}" fill="url(#o)"/>')
    out.append(f'<polygon points="{w * 0.55:.0f},{h} {w * 0.70:.0f},{h * 0.58:.0f} {w * 0.78:.0f},{h * 0.62:.0f} {w},{h * 0.7:.0f} {w},{h}" fill="{mix(deep, "#000000", 0.5)}"/>')
    out.append(f'<rect x="{ox - 7:.0f}" y="{oy:.0f}" width="14" height="{h * 0.24:.0f}" fill="#F4F6FA"/>'
               f'<rect x="{ox - 7:.0f}" y="{oy + h * 0.08:.0f}" width="14" height="{h * 0.03:.0f}" fill="#C7000B"/>')
    return "".join(out)


def _gradient(w, h, p, r):
    a, b = p.get("deep", "#1F3A68"), p.get("accent", "#C8582A")
    out = [f'<rect width="{w}" height="{h}" fill="{p.get("paper", "#F1EEE8")}"/>', '<defs><filter id="bl"><feGaussianBlur stdDeviation="60"/></filter></defs>']
    for _ in range(5):
        out.append(f'<circle cx="{r.uniform(0, w):.0f}" cy="{r.uniform(0, h):.0f}" r="{r.uniform(.15, .35) * w:.0f}" fill="{r.choice([a, b, mix(a, b, .5)])}" opacity="{r.uniform(.25, .55):.2f}" filter="url(#bl)"/>')
    return "".join(out)


def _containers(w, h, p, r):
    out = [f'<defs>{_grad("s", [(0, "#BFD6EA", 1), (1, "#EEF3F7", 1)])}</defs>', f'<rect width="{w}" height="{h}" fill="url(#s)"/>']
    cols = ["#C7000B", "#1D4E9E", "#E8A33D", "#2F7D4F", "#6B7A8A", "#F2F2F2", "#8C2F1E"]
    ch, cw = h * 0.075, w * 0.11
    for row in range(6):
        y = h - (row + 1) * ch - h * 0.02
        x = -r.uniform(0, cw)
        while x < w:
            if r.random() < 0.85 - row * 0.1:
                out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{cw - 3:.0f}" height="{ch - 3:.0f}" fill="{r.choice(cols)}"/>')
                for k in range(1, 8):
                    out.append(f'<line x1="{x + k * cw / 8:.0f}" x2="{x + k * cw / 8:.0f}" y1="{y + 3:.0f}" y2="{y + ch - 6:.0f}" stroke="#000" stroke-opacity=".12"/>')
            x += cw
    for cx in (w * 0.3, w * 0.72):
        out.append(f'<path d="M{cx:.0f},{h * 0.12:.0f} L{cx:.0f},{h * 0.6:.0f} M{cx - w * 0.12:.0f},{h * 0.12:.0f} L{cx + w * 0.08:.0f},{h * 0.12:.0f}" stroke="#2B3440" stroke-width="10"/>')
    return "".join(out)


def _road(w, h, p, r):
    deep = p.get("deep", "#0B1B33")
    out = [f'<defs>{_grad("s", [(0, deep, 1), (1, "#2C3E5C", 1)])}</defs>', f'<rect width="{w}" height="{h}" fill="url(#s)"/>',
           f'<polygon points="{w * 0.42:.0f},{h * 0.45:.0f} {w * 0.58:.0f},{h * 0.45:.0f} {w * 1.1:.0f},{h} {-w * 0.1:.0f},{h}" fill="#1A2233"/>']
    for k in range(10):
        t = k / 10
        out.append(f'<path d="M{w * (0.49 - 0.02 * k):.0f},{h * 0.45:.0f} Q{w * 0.3:.0f},{h * 0.8:.0f} {-w * 0.1 + k * 40:.0f},{h:.0f}" stroke="#FF5A4E" stroke-opacity="{0.25 + 0.05 * k:.2f}" stroke-width="{2 + t * 4:.1f}" fill="none"/>')
        out.append(f'<path d="M{w * (0.51 + 0.02 * k):.0f},{h * 0.45:.0f} Q{w * 0.7:.0f},{h * 0.8:.0f} {w * 1.1 - k * 40:.0f},{h:.0f}" stroke="#FFE6A8" stroke-opacity="{0.25 + 0.05 * k:.2f}" stroke-width="{2 + t * 4:.1f}" fill="none"/>')
    return "".join(out)


def _topology(w, h, p, r):
    """Company ontology and agent graph: layered hubs, traced data links and subtle grid."""
    import math
    deep, acc = p.get("deep", "#07090E"), p.get("accent", "#38BDF8")
    glow = p.get("glow", mix(acc, "#6EFBCB", 0.45))
    out = [f'<defs><radialGradient id="tg" cx="0.62" cy="0.46" r="0.68">'
           f'<stop offset="0" stop-color="{mix(deep, acc, 0.28)}"/><stop offset="1" stop-color="{deep}"/></radialGradient></defs>',
           f'<rect width="{w}" height="{h}" fill="url(#tg)"/>']
    step = max(48, int(w / 20))
    for gx in range(0, w, step):
        out.append(f'<line x1="{gx}" y1="0" x2="{gx}" y2="{h}" stroke="{acc}" stroke-opacity=".06" stroke-width="1"/>')
    for gy in range(0, h, step):
        out.append(f'<line x1="0" y1="{gy}" x2="{w}" y2="{gy}" stroke="{acc}" stroke-opacity=".06" stroke-width="1"/>')
    cx, cy = w * 0.64, h * 0.48
    rings = [min(w, h) * k for k in (0.16, 0.30, 0.44)]
    for rad in rings:
        out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{rad:.0f}" fill="none" stroke="{acc}" stroke-opacity=".18" stroke-dasharray="4 6"/>')
    nodes = []
    for ring_i, rad in enumerate(rings):
        cnt = 5 + ring_i * 3
        for k in range(cnt):
            ang = 2 * math.pi * k / cnt + r.uniform(-0.18, 0.18)
            nx, ny = cx + rad * math.cos(ang) * 1.18, cy + rad * math.sin(ang) * 0.88
            nodes.append((nx, ny, ring_i))
            col = glow if k % 3 == 0 else acc
            out.append(f'<line x1="{cx:.0f}" y1="{cy:.0f}" x2="{nx:.0f}" y2="{ny:.0f}" stroke="{col}" stroke-opacity="{0.34 - ring_i * 0.08:.2f}" stroke-width="{2.0 - ring_i * 0.4:.1f}"/>')
    for i, (x1, y1, r1) in enumerate(nodes):
        for x2, y2, r2 in nodes[i + 1:i + 4]:
            if abs(r1 - r2) <= 1:
                out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{acc}" stroke-opacity=".22" stroke-width="1.1"/>')
    for nx, ny, ring_i in nodes:
        nr = (8 - ring_i * 1.8) * max(0.75, w / 1200)
        col = glow if r.random() < 0.35 else acc
        out.append(f'<circle cx="{nx:.0f}" cy="{ny:.0f}" r="{nr * 2.4:.1f}" fill="{col}" opacity=".14"/>'
                   f'<circle cx="{nx:.0f}" cy="{ny:.0f}" r="{nr:.1f}" fill="{deep}" stroke="{col}" stroke-width="2.2"/>')
    hr = max(18, min(w, h) * 0.055)
    out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{hr * 2.1:.0f}" fill="{acc}" opacity=".18"/>'
               f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{hr:.0f}" fill="{acc}"/>'
               f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{hr * 0.48:.0f}" fill="{deep}"/>')
    return "".join(out)


def _ui_dms(w, h, p, r):
    """Procedural UI preview of a governed data query and source-row table (CC0, palette-aware)."""
    bg = mix(p.get("deep", "#0B1324"), "#0A0F1C", 0.45)
    acc = p.get("accent", "#38BDF8")
    glow = p.get("glow", "#6EFBCB")
    card = mix(bg, "#FFFFFF", 0.08)
    line = mix(bg, "#FFFFFF", 0.18)
    pad = max(16, w * 0.05)
    out = [f'<rect width="{w}" height="{h}" fill="{bg}"/>']
    # Search / plain-language prompt bar
    bh = max(26, h * 0.13)
    out.append(f'<rect x="{pad:.0f}" y="{pad:.0f}" width="{w - 2 * pad:.0f}" height="{bh:.0f}" rx="8" fill="{card}" stroke="{acc}" stroke-opacity=".55" stroke-width="1.5"/>')
    out.append(f'<circle cx="{pad + bh * 0.5:.0f}" cy="{pad + bh * 0.5:.0f}" r="{bh * 0.18:.1f}" fill="none" stroke="{acc}" stroke-width="2"/>')
    out.append(f'<rect x="{pad + bh * 0.95:.0f}" y="{pad + bh * 0.36:.0f}" width="{(w - 2 * pad) * 0.52:.0f}" height="{bh * 0.28:.1f}" rx="4" fill="#FFFFFF" opacity=".78"/>')
    out.append(f'<rect x="{w - pad - bh * 2.1:.0f}" y="{pad + bh * 0.24:.0f}" width="{bh * 1.8:.0f}" height="{bh * 0.52:.0f}" rx="5" fill="{glow}" opacity=".28"/>')
    # Left table of traced rows + right bar chart
    top = pad + bh + h * 0.06
    ch = h - top - pad
    lw = (w - 2 * pad) * 0.56
    rw = (w - 2 * pad) - lw - pad * 0.6
    rx = pad + lw + pad * 0.6
    out.append(f'<rect x="{pad:.0f}" y="{top:.0f}" width="{lw:.0f}" height="{ch:.0f}" rx="8" fill="{card}" stroke="{line}"/>')
    rh = ch / 5.4
    out.append(f'<rect x="{pad:.0f}" y="{top:.0f}" width="{lw:.0f}" height="{rh:.0f}" rx="8" fill="{acc}" opacity=".22"/>')
    for row in range(4):
        ry = top + rh * (row + 1.15)
        hl = row == 0
        if hl:
            out.append(f'<rect x="{pad + 6:.0f}" y="{ry - 3:.0f}" width="{lw - 12:.0f}" height="{rh * 0.82:.0f}" rx="4" fill="{acc}" opacity=".16"/>')
        out.append(f'<rect x="{pad + 14:.0f}" y="{ry + rh * 0.22:.0f}" width="{lw * 0.36:.0f}" height="{max(5, rh * 0.26):.1f}" rx="3" fill="#FFFFFF" opacity="{0.85 if hl else 0.5}"/>')
        bw = lw * (0.38 - row * 0.07)
        out.append(f'<rect x="{pad + lw * 0.54:.0f}" y="{ry + rh * 0.22:.0f}" width="{bw:.0f}" height="{max(5, rh * 0.28):.1f}" rx="3" fill="{acc if hl else glow}" opacity="{0.92 if hl else 0.45}"/>')
    out.append(f'<rect x="{rx:.0f}" y="{top:.0f}" width="{rw:.0f}" height="{ch:.0f}" rx="8" fill="{card}" stroke="{line}"/>')
    for k, frac in enumerate((0.82, 0.56, 0.44, 0.24)):
        bx = rx + 14 + k * ((rw - 28) / 4)
        bw2 = max(10, (rw - 28) / 4 - 8)
        bh2 = (ch - 32) * frac
        out.append(f'<rect x="{bx:.0f}" y="{top + ch - 16 - bh2:.0f}" width="{bw2:.0f}" height="{bh2:.0f}" rx="4" fill="{acc if k == 0 else line}" opacity="{0.95 if k == 0 else 0.65}"/>')
    return "".join(out)


def _ui_agents(w, h, p, r):
    """Procedural UI preview of an agent run board and slide studio (CC0, palette-aware)."""
    bg = mix(p.get("deep", "#0B1324"), "#080C16", 0.5)
    acc = p.get("accent", "#38BDF8")
    glow = p.get("glow", "#6EFBCB")
    card = mix(bg, "#FFFFFF", 0.08)
    line = mix(bg, "#FFFFFF", 0.18)
    pad = max(16, w * 0.05)
    out = [f'<rect width="{w}" height="{h}" fill="{bg}"/>']
    rail_w = (w - 2 * pad) * 0.28
    main_x = pad + rail_w + pad * 0.6
    main_w = w - pad - main_x
    ch = h - 2 * pad
    out.append(f'<rect x="{pad:.0f}" y="{pad:.0f}" width="{rail_w:.0f}" height="{ch:.0f}" rx="8" fill="{card}" stroke="{line}"/>')
    sh = (ch - 24) / 4
    for i in range(4):
        sy = pad + 10 + i * sh
        on = i == 1
        out.append(f'<rect x="{pad + 10:.0f}" y="{sy:.0f}" width="{rail_w - 20:.0f}" height="{sh - 8:.0f}" rx="5" fill="{acc if on else line}" fill-opacity="{0.24 if on else 0.25}" stroke="{acc if on else "none"}" stroke-width="1.5"/>')
        out.append(f'<circle cx="{pad + 22:.0f}" cy="{sy + (sh - 8) / 2:.0f}" r="4.5" fill="{glow if i < 2 else acc}"/>')
        out.append(f'<rect x="{pad + 34:.0f}" y="{sy + (sh - 8) * 0.36:.0f}" width="{(rail_w - 52) * 0.72:.0f}" height="6" rx="3" fill="#FFFFFF" opacity="{0.88 if on else 0.48}"/>')
    out.append(f'<rect x="{main_x:.0f}" y="{pad:.0f}" width="{main_w:.0f}" height="{ch:.0f}" rx="8" fill="{card}" stroke="{line}"/>')
    # Top KPI chips inside the canvas preview
    kw = (main_w - 36) / 3
    kh = ch * 0.28
    for k in range(3):
        kx = main_x + 12 + k * (kw + 6)
        out.append(f'<rect x="{kx:.0f}" y="{pad + 14:.0f}" width="{kw:.0f}" height="{kh:.0f}" rx="6" fill="{bg}" stroke="{acc if k == 0 else line}" stroke-opacity=".7"/>')
        out.append(f'<rect x="{kx + 10:.0f}" y="{pad + 24:.0f}" width="{kw * 0.55:.0f}" height="{max(8, kh * 0.32):.0f}" rx="3" fill="{acc if k == 0 else glow}" opacity=".9"/>')
        out.append(f'<rect x="{kx + 10:.0f}" y="{pad + 28 + kh * 0.42:.0f}" width="{kw * 0.72:.0f}" height="5" rx="2.5" fill="#FFFFFF" opacity=".45"/>')
    # Bottom pipeline / chart preview
    by = pad + kh + 26
    bh = ch - kh - 40
    out.append(f'<rect x="{main_x + 12:.0f}" y="{by:.0f}" width="{main_w - 24:.0f}" height="{bh:.0f}" rx="6" fill="{bg}" stroke="{line}"/>')
    pts = []
    for k in range(6):
        px = main_x + 28 + k * ((main_w - 56) / 5)
        py = by + bh * (0.76 - 0.11 * k + (0.06 if k % 2 else -0.03))
        pts.append((px, py))
    out.append(f'<polyline points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in pts)}" fill="none" stroke="{acc}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
    for px, py in pts:
        out.append(f'<circle cx="{px:.0f}" cy="{py:.0f}" r="4.5" fill="{glow}"/>')
    return "".join(out)
