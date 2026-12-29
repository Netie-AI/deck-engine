"""Generated catalog pictures: a wordmark, a product silhouette, a QR placeholder.
All CC0 by construction. Forms are generic (device, panel, module, app, station, pack),
not a drawing of any reference machine.
"""
from __future__ import annotations

import base64
import random
import re

from deck_engine.util import mix


def data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def initials(name: str) -> str:
    bits = [w for w in re.split(r"\s+", (name or "").strip()) if w]
    if not bits:
        return "C"
    if len(bits) == 1:
        return bits[0][:2].upper()
    return (bits[0][0] + bits[1][0]).upper()


def wordmark(name: str, accent: str, ink: str, w=None, h=64) -> str:
    letters = initials(name)
    w = w or max(320, 72 + int(len(name or "") * 12))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect x="2" y="8" width="48" height="48" rx="10" fill="{accent}"/>'
        f'<text x="26" y="41" text-anchor="middle" fill="#fff" font-size="18" '
        f'font-family="Segoe UI, Noto Sans, sans-serif" font-weight="700">{letters}</text>'
        f'<text x="62" y="40" fill="{ink}" font-size="16" '
        f'font-family="Segoe UI, Noto Sans, sans-serif" font-weight="700">{_esc(name)}</text>'
        f'</svg>'
    )
    return data_uri(svg)


def qr_placeholder(accent: str, size=72) -> str:
    """A labelled square, not a real code. Catalogs that need a live QR pass a URL at render time later."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 72 72">'
        f'<rect width="72" height="72" fill="#fff" stroke="{accent}" stroke-width="2"/>'
        f'<rect x="8" y="8" width="18" height="18" fill="{accent}"/>'
        f'<rect x="46" y="8" width="18" height="18" fill="{accent}"/>'
        f'<rect x="8" y="46" width="18" height="18" fill="{accent}"/>'
        f'<rect x="32" y="32" width="8" height="8" fill="{accent}"/>'
        f'<text x="36" y="68" text-anchor="middle" font-size="7" fill="{accent}" '
        f'font-family="Segoe UI, sans-serif">QR</text></svg>'
    )
    return data_uri(svg)


def placeholder(name: str, accent: str, paper: str, w=640, h=420) -> str:
    """A neutral card with initials. Not a product silhouette, so it cannot mismatch the goods."""
    letters = initials(name)
    soft = mix(paper, accent, 0.10)
    ink = mix(accent, "#111418", 0.25)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect width="{w}" height="{h}" fill="{soft}"/>'
        f'<rect x="{w * 0.22:.0f}" y="{h * 0.24:.0f}" width="{w * 0.56:.0f}" height="{h * 0.52:.0f}" '
        f'rx="18" fill="none" stroke="{accent}" stroke-width="3" stroke-dasharray="10 8"/>'
        f'<text x="{w / 2:.0f}" y="{h * 0.54:.0f}" text-anchor="middle" dominant-baseline="middle" '
        f'fill="{ink}" font-size="{max(28, int(h * 0.16))}" font-family="Segoe UI, Noto Sans, sans-serif" '
        f'font-weight="700">{_esc(letters)}</text></svg>'
    )
    return data_uri(svg)


def silhouette(form: str, accent: str, paper: str, seed: str, w=640, h=420) -> str:
    """A product stand-in on a pale ground, cut-out look with a soft shadow."""
    r = random.Random(f"{form}:{seed}")
    ink = mix(accent, "#111418", 0.45)
    soft = mix(paper, accent, 0.12)
    mid = mix(accent, "#ffffff", 0.35)
    shadow = mix("#111418", paper, 0.82)
    body = {
        "device": _device,
        "panel": _panel,
        "module": _module,
        "app": _app,
        "station": _station,
        "pack": _pack,
    }.get(form, _device)(w, h, accent, mid, ink, paper, r)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect width="{w}" height="{h}" fill="{soft}"/>'
        f'<ellipse cx="{w * 0.5:.0f}" cy="{h * 0.88:.0f}" rx="{w * 0.28:.0f}" ry="{h * 0.045:.0f}" fill="{shadow}"/>'
        f"{body}</svg>"
    )
    return data_uri(svg)


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _device(w, h, acc, mid, ink, paper, r):
    x, y, bw, bh = w * 0.22, h * 0.18, w * 0.56, h * 0.58
    screen = f'<rect x="{x + bw * 0.08:.0f}" y="{y + bh * 0.1:.0f}" width="{bw * 0.84:.0f}" height="{bh * 0.42:.0f}" rx="6" fill="{ink}"/>'
    bars = "".join(
        f'<rect x="{x + bw * 0.12:.0f}" y="{y + bh * (0.58 + i * 0.08):.0f}" width="{bw * r.uniform(0.4, 0.76):.0f}" '
        f'height="{bh * 0.035:.0f}" rx="2" fill="{mid}"/>' for i in range(3)
    )
    return (
        f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="14" fill="{acc}"/>'
        f"{screen}{bars}"
        f'<rect x="{x + bw * 0.35:.0f}" y="{y + bh:.0f}" width="{bw * 0.3:.0f}" height="{h * 0.06:.0f}" fill="{mix(acc, "#111418", 0.2)}"/>'
    )


def _panel(w, h, acc, mid, ink, paper, r):
    x, y, bw, bh = w * 0.32, h * 0.12, w * 0.36, h * 0.7
    slots = "".join(
        f'<rect x="{x + 10:.0f}" y="{y + 16 + i * (bh / 7):.0f}" width="{bw - 20:.0f}" height="{bh / 10:.0f}" rx="3" fill="{mid if i % 2 == 0 else ink}"/>'
        for i in range(6)
    )
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="8" fill="{acc}"/>{slots}'


def _module(w, h, acc, mid, ink, paper, r):
    out = []
    for i, (dx, dy, s) in enumerate(((0.18, 0.28, 0.9), (0.32, 0.22, 1.0), (0.48, 0.32, 0.85))):
        bw, bh = w * 0.34 * s, h * 0.42 * s
        x, y = w * dx, h * dy
        col = acc if i == 1 else mid
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="16" fill="{col}"/>')
        out.append(f'<rect x="{x + 16:.0f}" y="{y + 18:.0f}" width="{bw * 0.55:.0f}" height="10" rx="4" fill="{paper}"/>')
        out.append(f'<rect x="{x + 16:.0f}" y="{y + 38:.0f}" width="{bw * 0.7:.0f}" height="8" rx="3" fill="{mix(col, paper, 0.4)}"/>')
    return "".join(out)


def _app(w, h, acc, mid, ink, paper, r):
    x, y, bw, bh = w * 0.16, h * 0.16, w * 0.68, h * 0.62
    widgets = "".join(
        f'<rect x="{x + 16 + (i % 3) * (bw / 3.2):.0f}" y="{y + 48 + (i // 3) * (bh / 3.4):.0f}" '
        f'width="{bw / 3.6:.0f}" height="{bh / 4:.0f}" rx="8" fill="{mid if i != 1 else acc}"/>'
        for i in range(6)
    )
    return (
        f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="12" fill="#F4F6FA" stroke="{mix(acc, "#111418", 0.2)}" stroke-width="2"/>'
        f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw:.0f}" height="28" rx="12" fill="{acc}"/>'
        f'<rect x="{x:.0f}" y="{y + 16:.0f}" width="{bw:.0f}" height="12" fill="{acc}"/>'
        f'<circle cx="{x + 16:.0f}" cy="{y + 14:.0f}" r="5" fill="#fff"/>'
        f'<circle cx="{x + 32:.0f}" cy="{y + 14:.0f}" r="5" fill="{mid}"/>'
        f"{widgets}"
    )


def _station(w, h, acc, mid, ink, paper, r):
    return (
        f'<rect x="{w * 0.2:.0f}" y="{h * 0.38:.0f}" width="{w * 0.6:.0f}" height="{h * 0.12:.0f}" rx="4" fill="{mix(acc, "#111418", 0.15)}"/>'
        f'<rect x="{w * 0.28:.0f}" y="{h * 0.18:.0f}" width="{w * 0.44:.0f}" height="{h * 0.22:.0f}" rx="8" fill="{acc}"/>'
        f'<rect x="{w * 0.32:.0f}" y="{h * 0.22:.0f}" width="{w * 0.36:.0f}" height="{h * 0.12:.0f}" rx="4" fill="{ink}"/>'
        f'<rect x="{w * 0.26:.0f}" y="{h * 0.5:.0f}" width="{w * 0.08:.0f}" height="{h * 0.28:.0f}" fill="{mid}"/>'
        f'<rect x="{w * 0.66:.0f}" y="{h * 0.5:.0f}" width="{w * 0.08:.0f}" height="{h * 0.28:.0f}" fill="{mid}"/>'
    )


def _pack(w, h, acc, mid, ink, paper, r):
    return (
        f'<polygon points="{w*0.3:.0f},{h*0.28:.0f} {w*0.7:.0f},{h*0.28:.0f} {w*0.78:.0f},{h*0.42:.0f} {w*0.22:.0f},{h*0.42:.0f}" fill="{mid}"/>'
        f'<polygon points="{w*0.22:.0f},{h*0.42:.0f} {w*0.78:.0f},{h*0.42:.0f} {w*0.78:.0f},{h*0.72:.0f} {w*0.22:.0f},{h*0.72:.0f}" fill="{acc}"/>'
        f'<line x1="{w*0.5:.0f}" y1="{h*0.28:.0f}" x2="{w*0.5:.0f}" y2="{h*0.72:.0f}" stroke="{ink}" stroke-width="2"/>'
    )
