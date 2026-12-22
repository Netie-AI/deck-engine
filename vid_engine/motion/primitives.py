"""Parametric, deterministic, previewable After Effects-grade motion primitives.

Each primitive is a function `fn(t, dur, w, h, *, seed, **params) -> RGBA Image`.
`t` is local time in seconds. Callers snap `t=0` to an audio onset when the recipe asks.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import geom, ui as ui_mod
from .. import tools

PrimitiveFn = Callable[..., Image.Image]
lerp = geom.lerp


def _palette(params: dict) -> dict:
    return {
        "bg": geom.hex_rgb(params.get("bg") or "#0B0F17"),
        "bg2": geom.hex_rgb(params.get("bg2") or "#151018"),
        "ink": geom.hex_rgb(params.get("ink") or "#F8FAFC"),
        "muted": geom.hex_rgb(params.get("muted") or "#CBD5E1"),
        "accent": geom.hex_rgb(params.get("accent") or "#F4A261"),
        "accent2": geom.hex_rgb(params.get("accent2") or "#38BDF8"),
        "paper": geom.hex_rgb(params.get("paper") or "#F4EFE6"),
        "dark": geom.hex_rgb(params.get("dark") or "#0B0F17"),
    }


def _draw_subline(im: Image.Image, pal: dict, params: dict) -> Image.Image:
    """Closing disclaimers as a small cream chip. Never a black redaction bar."""
    sub = str(params.get("subline") or "").strip()
    if not sub:
        return im
    font = geom.load_font(max(11, int(min(im.size) * 0.022)), bold=False)
    lines = [ln.strip() for ln in sub.split("\n") if ln.strip()][:2]
    words = [geom.tint_mask(geom.text_mask(ln, font, pad=2), (20, 22, 26)) for ln in lines]
    gap = 2
    tw = max(w.width for w in words) + 16
    th = sum(w.height for w in words) + gap * (len(words) - 1) + 8
    plate = geom.rounded_rect(tw, th, 8, fill=(255, 252, 245, 235))
    y = 4
    for word in words:
        plate.alpha_composite(word, (8, y))
        y += word.height + gap
    im.alpha_composite(plate, (int(im.size[0] * 0.03), im.size[1] - th - int(im.size[1] * 0.03)))
    return im


def _screen(params: dict, w: int, h: int, t: float = 1.0) -> Image.Image:
    kind = str(params.get("ui_kind") or "ledger")
    fill = max(0.60, min(0.85, float(params.get("fill") or 0.78)))
    sw = int(params.get("screen_w") or int(w * fill))
    sh = int(params.get("screen_h") or int(sw * 0.64))
    sh = min(sh, int(h * 0.82))
    cycle = 2.4
    t_loop = 0.12 + ((max(0.0, t) % cycle) / cycle) * 0.88
    t_key = max(1, min(12, int(round(t_loop * 12))))
    return ui_mod.cached_screen(kind, max(160, sw), max(100, sh), int(params.get("seed") or 7), t_key)


def _pointer(im: Image.Image, x: float, y: float) -> None:
    dr = ImageDraw.Draw(im)
    s = max(9, int(im.size[1] * 0.032))
    col = (244, 162, 97, 255)
    dr.polygon(
        [(x, y), (x, y + s), (x + s * 0.38, y + s * 0.68),
         (x + s * 0.78, y + s * 1.12), (x + s * 0.52, y + s * 0.62), (x + s * 0.88, y + s * 0.62)],
        fill=col,
    )


def _edge_bars(im: Image.Image, t: float, pal: dict) -> None:
    """Four small corner ticks. Never a row of bars that can pass as the subject."""
    w, h = im.size
    dr = ImageDraw.Draw(im)
    cols = (pal["accent"], pal["accent2"], pal.get("paper") or (244, 239, 230), (52, 211, 153))
    bw, bh = int(w * 0.10), int(h * 0.035)
    corners = (
        (0.03, 0.04), (0.87, 0.04), (0.03, 0.93), (0.87, 0.93),
    )
    for i, (fx, fy) in enumerate(corners):
        x = int(w * fx + math.sin(t * 2.1 + i) * w * 0.008)
        y = int(h * fy + math.cos(t * 1.6 + i) * h * 0.006)
        dr.rounded_rectangle([x, y, x + bw, y + bh], radius=5, fill=(*cols[i % 4], 220))


def _glyph_line(text: str, font, ink: tuple[int, int, int]) -> Image.Image:
    """Layout one line with real FreeType advances so glyphs never overlap or gap oddly."""
    chars = list(str(text) or "")
    if not chars:
        return Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    advances: list[float] = []
    bboxes: list[tuple[int, int, int, int]] = []
    for ch in chars:
        if hasattr(font, "getbbox"):
            bboxes.append(font.getbbox(ch))
        else:
            bboxes.append((0, 0, int(getattr(font, "size", 24)), int(getattr(font, "size", 24))))
        if hasattr(font, "getlength"):
            adv = float(font.getlength(ch))
        else:
            adv = float(max(1, bboxes[-1][2] - bboxes[-1][0]))
        if ch == " ":
            adv = max(adv, float(getattr(font, "size", 24)) * 0.32)
        advances.append(adv)
    min_y = min(b[1] for b in bboxes)
    max_y = max(b[3] for b in bboxes)
    total_w = int(math.ceil(sum(advances))) + 6
    total_h = int(math.ceil(max_y - min_y)) + 6
    im = Image.new("RGBA", (max(2, total_w), max(2, total_h)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    x = 3.0
    y0 = 3 - min_y
    fill = (*ink, 255)
    for ch, adv in zip(chars, advances):
        dr.text((int(round(x)), int(round(y0))), ch, font=font, fill=fill)
        x += adv
    return im


def _cap_px(h: int, frac: float = 0.09) -> int:
    """Cap height at least ~3% of frame height (phone 4:5 readability)."""
    return max(int(h * 0.034), int(min(h, 1600) * frac))


def _gloss_text(text: str, font, pal: dict, blur_px: float = 0.8) -> Image.Image:
    return geom.gradient_text(
        text, font, pal["accent"], pal.get("paper") or (255, 196, 140), blur_px=blur_px,
        c2=pal["accent2"],
    )


def _clone_layout(n: int, rng: np.random.Generator) -> list[dict]:
    clones = []
    for i in range(n):
        ang = (i / max(1, n)) * math.tau + float(rng.uniform(-0.18, 0.18))
        speed = float(rng.uniform(0.28, 0.72))
        clones.append({
            "ang": ang,
            "speed": speed,
            "yaw": float(rng.uniform(-0.18, 0.18)),
            "pitch": float(rng.uniform(-0.10, 0.10)),
            "z": float(rng.uniform(0.88, 1.22)),
            "scale": float(rng.uniform(0.38, 0.62)),
            "delay": float(rng.uniform(0.0, 0.12)),
            "spin": float(rng.uniform(-0.12, 0.12)),
        })
    return clones


def _kinds() -> tuple[str, ...]:
    return ("ledger", "extract", "workers", "report", "review", "inbox", "kpi")


def screen_explode(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Dozens of UI planes burst toward camera (numpy fallback). Production uses WebGL."""
    pal = _palette(params)
    implode_at = params.get("implode_at")
    if implode_at not in (None, "", 0, 0.0) and t >= float(implode_at):
        lt = t - float(implode_at)
        return implode(lt, max(0.2, dur - float(implode_at)), w, h, seed=seed, **params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    rng = np.random.default_rng(int(seed) + 11)
    n = int(params.get("n") or 36)
    kinds = _kinds()
    screens = [ui_mod.cached_screen(kinds[i % len(kinds)], max(280, int(w * 0.50)),
                                    max(170, int(h * 0.32)), int(seed) + i, 4 + (i % 8))
               for i in range(min(16, n))]
    clones = _clone_layout(n, rng)
    hold = 0.04
    burst_s = max(0.20, min(1.40, float(params.get("burst_s") or 0.38)))
    lt = max(0.0, t - hold)
    xnorm = lt / max(0.12, burst_s)
    if xnorm <= 0:
        u = 0.0
    elif xnorm < 0.22:
        u = 0.72 * geom.ease("expo.out", xnorm / 0.22)
    else:
        u = 0.72 + 0.28 * geom.ease("power2.out", min(1.0, (xnorm - 0.22) / 0.78))
    drift = max(0.0, lt - burst_s)
    cx, cy = w * 0.5, h * 0.46
    if t < hold + 0.02:
        hero = screens[0]
        hw = int(w * 0.78)
        hh = int(hw * hero.height / max(hero.width, 1))
        geom.paste_card(im, hero.resize((hw, hh), Image.LANCZOS), cx, cy, scale=1.0, yaw=0.0, pitch=-0.04, z=0.92)
        return im
    order = sorted(range(n), key=lambda i: clones[i]["z"], reverse=True)
    reach = min(w, h) * 0.92
    for i in order:
        c = clones[i]
        local = max(0.0, u - c["delay"])
        fly = local * c["speed"] + drift * 0.38
        x = cx + math.cos(c["ang"]) * reach * fly
        y = cy + math.sin(c["ang"]) * reach * fly * 0.62
        z = max(0.22, c["z"] - fly * 0.85)
        near = max(0.35, min(2.8, 1.15 / z))
        yaw = max(-0.42, min(0.42, c["yaw"] + c["spin"] * fly))
        vx = math.cos(c["ang"]) * reach * (c["speed"] / max(0.12, burst_s)) * (1.0 / 24.0)
        vy = math.sin(c["ang"]) * reach * 0.62 * (c["speed"] / max(0.12, burst_s)) * (1.0 / 24.0)
        ghosts = geom.directional_ghosts((x, y), (vx, vy), n=8)
        src = screens[i % len(screens)]
        cw = max(28, int(w * 0.22 * near * c["scale"] * (0.8 + 0.6 * local)))
        ch = max(18, int(src.height * (cw / max(src.width, 1))))
        card = src.resize((cw, ch), Image.BILINEAR)
        op = min(1.0, 0.45 + 0.55 * local)
        for gi, (gx, gy, ga) in enumerate(ghosts):
            geom.paste_card(im, card, gx, gy, scale=1.0, yaw=yaw, pitch=c["pitch"],
                            z=z, opacity=op * (ga if gi else 1.0))
    return im


def implode(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Scattered screens rush to centre with radial zoom blur, then collapse into a prompt pill."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    rng = np.random.default_rng(int(seed) + 23)
    n = int(params.get("n") or 22)
    kinds = _kinds()
    screens = [ui_mod.cached_screen(kinds[i % len(kinds)], max(200, int(w * 0.40)),
                                    max(128, int(h * 0.26)), int(seed) + i) for i in range(min(8, n))]
    clones = _clone_layout(n, rng)
    rush_s = max(0.16, min(0.40, float(params.get("rush_s") or 0.20)))
    pill_t = max(rush_s + 0.08, float(params.get("pill_t") or 0.42))
    u = geom.ease("power4.in", min(1.0, t / rush_s))
    cx, cy = w * 0.5, h * 0.48
    reach = min(w, h) * 0.72
    geom.radial_streaks(im, cx, cy, strength=min(1.0, u * 1.5), color=pal["accent"], n=48)
    if t < pill_t:
        for i, c in enumerate(sorted(clones, key=lambda x: x["z"], reverse=True)):
            fly = (1.0 - u) * (0.55 + c["speed"] * 0.6)
            x = cx + math.cos(c["ang"]) * reach * fly
            y = cy + math.sin(c["ang"]) * reach * fly * 0.58
            src = screens[i % len(screens)]
            cw = max(18, int(src.width * c["scale"] * (0.35 + 0.75 * fly)))
            ch = max(12, int(src.height * (cw / max(src.width, 1))))
            card = src.resize((cw, ch), Image.BILINEAR)
            yaw = max(-0.16, min(0.16, c["yaw"] * fly))
            geom.paste_card(im, card, x, y, scale=1.0, yaw=yaw, pitch=c["pitch"] * fly,
                            z=c["z"], opacity=max(0.0, fly * 1.15))
        hero = screens[0]
        hw = int(w * max(0.18, 0.70 * (1.0 - u * 0.85)))
        hh = int(hw * hero.height / max(hero.width, 1))
        geom.paste_card(im, hero.resize((max(32, hw), max(20, hh)), Image.LANCZOS),
                        cx, cy, scale=1.0, yaw=0.0, pitch=0.0, z=0.9, opacity=1.0 - u * 0.35)
    if t >= rush_s * 0.55:
        pu = geom.ease("expo.out", min(1.0, (t - rush_s * 0.55) / max(0.12, dur - rush_s * 0.55)))
        pw = int(lerp(w * 0.22, w * 0.72, pu))
        ph = int(lerp(h * 0.05, h * 0.11, pu))
        bar = ui_mod.paint_prompt_bar(max(160, pw), max(44, ph), t=pu,
                                      text=str(params.get("prompt") or "Run this ledger from my files"))
        im.alpha_composite(bar, ((w - bar.width) // 2, int(cy - bar.height / 2)))
    return im


def light_flash(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Dip through white or dark. `mode` is white | dark | leak."""
    pal = _palette(params)
    mode = str(params.get("mode") or "white")
    peak = 0.5 if dur < 0.001 else min(1.0, t / max(0.04, dur * 0.45))
    fall = 1.0 - min(1.0, max(0.0, (t - dur * 0.45) / max(0.04, dur * 0.55)))
    k = peak * fall
    if mode == "dark":
        base = geom.radial_bg(w, h, pal["paper"], pal["paper"])
        geom.overlay_color(base, pal["dark"], 0.25 + 0.75 * k)
    elif mode == "leak":
        base = geom.radial_bg(w, h, pal["accent"], pal["dark"], cx=0.7, cy=0.3)
        geom.overlay_color(base, (255, 236, 210), 0.15 + 0.65 * k)
    else:
        base = geom.radial_bg(w, h, pal["paper"], pal["paper"])
        geom.overlay_color(base, (255, 255, 255), 0.35 + 0.65 * k)
    return _draw_subline(base, pal, params)


def text_shatter(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Word holds readable, scales to a spark, then a ring of facing UI cards."""
    pal = _palette(params)
    paper = str(params.get("stage") or "paper") == "paper"
    im = geom.lit_stage(w, h, "light" if paper else "dark", t=t, seed=seed)
    text = str(params.get("text") or "quits")
    font = geom.load_font(_cap_px(h, 0.12), bold=True)
    ink = pal["dark"] if paper else pal["ink"]
    word = _glyph_line(text, font, ink)
    cx, cy = w * 0.5, h * 0.48
    collapse_s = float(params.get("collapse_s") or 0.38)
    kinds = _kinds()
    if t < collapse_s:
        u = geom.ease("power3.in", t / collapse_s)
        sc = lerp(1.0, 0.18, u)
        nw = max(8, int(word.width * sc))
        nh = max(8, int(word.height * sc))
        small = word.resize((nw, nh), Image.LANCZOS)
        a = small.split()[-1].point(lambda v, uu=u: int(v * (1.0 - uu * 0.35)))
        small.putalpha(a)
        im.alpha_composite(small, (int(cx - nw / 2), int(cy - nh / 2)))
    else:
        u = geom.ease("power3.out", min(1.0, (t - collapse_s) / max(0.12, dur - collapse_s)))
        n = 3
        push = lerp(0.58, 0.70, u)
        for i in range(n):
            appear = geom.ease("power3.out", min(1.0, max(0.0, (t - collapse_s - i * 0.09) / 0.32)))
            src = ui_mod.cached_screen(kinds[i % len(kinds)], max(320, int(w * 0.62)),
                                       max(200, int(h * 0.42)), seed + i, 6)
            cw = max(180, int(w * push))
            ch = max(110, int(src.height * (cw / max(src.width, 1))))
            card = src.resize((cw, ch), Image.LANCZOS)
            if i < n - 1:
                hdr = max(8, int(ch * 0.122))
                card = card.crop((0, hdr, card.width, card.height))
                card = card.filter(ImageFilter.GaussianBlur(radius=2.2 + 1.4 * (n - 2 - i)))
            side = -1.0 if i == 0 else (1.0 if i == 1 else 0.0)
            x = cx + (1.0 - appear) * w * 0.18 * side + (i - 1) * w * 0.016
            y = cy + (i - 1) * h * 0.028 + math.sin(t * 1.55 + i) * h * 0.012
            geom.paste_card(im, card, x, y, scale=1.0,
                            yaw=0.10 * (i - 1), pitch=-0.04, z=1.02 + 0.04 * (n - 1 - i),
                            opacity=min(1.0, 0.50 + 0.50 * appear))
    return im


def wordmark_slam(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Wordmark push-in that keeps the full word inside a 15% margin.

    Slam in the first half, then a slow push plus a light shimmer so the
    shot never freezes on the 15% wall.
    """
    pal = _palette(params)
    im = geom.solid(w, h, pal["dark"])
    text = str(params.get("text") or "Netie")
    slam_t = max(0.12, min(dur * 0.52, 0.75))
    u = geom.ease("power4.in", min(1.0, t / slam_t))
    margin = 0.15
    max_w = int(w * (1.0 - 2.0 * margin))
    max_h = int(h * (1.0 - 2.0 * margin))
    font0 = geom.load_font(int(min(w, h) * 0.22), bold=True)
    sample = _glyph_line(text, font0, pal["ink"])
    fit = min(max_w / max(1, sample.width), max_h / max(1, sample.height))
    start_sc = min(1.08, fit * 0.72)
    # Leave headroom so the post-slam push can still grow inside the margin.
    end_sc = min(float(params.get("end_scale") or 2.4), fit * 0.90)
    end_sc = max(start_sc + 0.08, end_sc)
    scale = lerp(start_sc, end_sc, u)
    if t > slam_t:
        rest = min(1.0, (t - slam_t) / max(0.08, dur - slam_t))
        scale = lerp(end_sc, min(fit * 0.98, end_sc * 1.07), geom.ease("power2.out", rest))
    scale *= 1.0 + 0.016 * math.sin(t * 5.4)
    font = geom.load_font(max(12, int(min(w, h) * 0.22 * scale)), bold=True)
    word = _glyph_line(text, font, pal["ink"])
    if word.width > max_w or word.height > max_h:
        sc = min(max_w / max(1, word.width), max_h / max(1, word.height))
        word = word.resize((max(2, int(word.width * sc)), max(2, int(word.height * sc))), Image.LANCZOS)
    # 1px dilate so thin geometric counters stay closed for OCR ("Netie" not "Neti").
    a = word.split()[-1].filter(ImageFilter.MaxFilter(3))
    word = geom.tint_mask(a, pal["ink"])
    ox = int(w / 2 - word.width / 2 + math.sin(t * 2.7) * w * 0.004)
    oy = int(h / 2 - word.height / 2 + math.cos(t * 3.1) * h * 0.005)
    # Subtle CA: RGB channel offset, at most 3 px at 1080p, gone before the cut.
    # Full orange/cyan copies read as extra letters (OCR "nietie"); fringe only.
    mid = 0.32
    if t < mid * dur:
        ca_u = t / max(0.04, mid * dur)
    else:
        ca_u = max(0.0, 1.0 - (t - mid * dur) / max(0.04, dur * 0.42))
    shift = int(round(ca_u * min(3.0, 3.0 * (h / 1080.0))))
    if shift >= 1:
        r, g, b, a = word.split()
        z = Image.new("L", word.size, 0)
        red = Image.merge("RGBA", (r, z, z, a.point(lambda v: int(v * 0.45))))
        blu = Image.merge("RGBA", (z, z, b, a.point(lambda v: int(v * 0.45))))
        im.alpha_composite(red, (ox - shift, oy))
        im.alpha_composite(blu, (ox + shift, oy))
    # Light shimmer so a clamped scale still reads as live.
    glow = word.filter(ImageFilter.GaussianBlur(radius=max(2.0, min(w, h) * 0.012)))
    glow_a = int(28 + 22 * abs(math.sin(t * 4.6)))
    ga = glow.split()[-1].point(lambda v, a=glow_a: int(v * a / 255))
    glow.putalpha(ga)
    im.alpha_composite(glow, (ox, oy))
    im.alpha_composite(word, (ox, oy))
    if t < 0.18:
        geom.overlay_color(im, pal["ink"], 0.18 * (1.0 - t / 0.18))
    return im


def camera_pullback(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Giant type shrinks; a device with the live UI settles filling most of the frame."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    u = geom.ease("back.out", min(1.0, t / max(0.25, dur * 0.55)))
    text = str(params.get("text") or "Netie")
    font = geom.load_font(_cap_px(h, lerp(0.16, 0.08, u)), bold=True)
    word = geom.tint_mask(geom.text_mask(text, font), pal["ink"])
    im.alpha_composite(word, (int(w / 2 - word.width / 2), int(h * lerp(0.16, 0.09, u) - word.height / 2)))
    screen = _screen(params, w, h, t=t)
    device = ui_mod.paint_device_bezel(screen, kind=str(params.get("device") or "laptop"))
    target_w = lerp(0.62, 0.84, u) * w
    dw = max(80, int(target_w + math.sin(t * 1.3) * w * 0.02))
    dh = max(48, int(device.height * (dw / max(device.width, 1))))
    tiny = device.resize((dw, dh), Image.LANCZOS)
    ox = (w - dw) // 2 + int(math.sin(t * 1.5) * w * 0.022)
    oy = int(h * lerp(0.52, 0.36, u) + math.cos(t * 1.2) * h * 0.016)
    im.alpha_composite(tiny, (ox, oy))
    _pointer(im, ox + dw * (0.58 + 0.16 * math.sin(t * 2.2)), oy + dh * (0.40 + 0.20 * math.cos(t * 1.8)))
    geom.overlay_color(im, pal["dark"], 0.22 * (1.0 - u))
    return im


def circle_reveal(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Iris wipe: a small accent dot grows into a circle that fills the frame with a UI plate."""
    pal = _palette(params)
    inner = _screen({**params, "ui_kind": params.get("ui_kind") or "report"}, w, h, t=t)
    plate = inner.resize((w, h), Image.BILINEAR)
    u = geom.ease("power3.out", min(1.0, t / max(0.12, min(dur, 0.55))))
    radius = lerp(8, math.hypot(w, h) * 0.72, u)
    mask = geom.circle_mask(w, h, w * 0.5, h * 0.5, radius)
    stage = geom.solid(w, h, pal["dark"])
    # Accent core
    dr = ImageDraw.Draw(stage)
    r0 = max(3, radius * 0.08)
    dr.ellipse([w * 0.5 - r0, h * 0.5 - r0, w * 0.5 + r0, h * 0.5 + r0], fill=(*pal["accent"], 255))
    stage.paste(plate, (0, 0), mask)
    return stage


def card_pill_morph(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Large readable UI with a pill that labels the action. Subject stays >40% of frame."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    screen = _screen(params, w, h, t=t)
    dw = int(w * 0.78)
    dh = max(80, int(screen.height * (dw / max(screen.width, 1))))
    plate = screen.resize((dw, dh), Image.LANCZOS)
    geom.paste_card(
        im, plate, w * 0.50 + math.sin(t * 0.7) * w * 0.02, h * 0.46,
        scale=1.0, yaw=0.08 * math.sin(t), pitch=-0.04, z=1.10, opacity=1.0,
    )
    u = geom.ease("expo.inout", min(1.0, t / max(0.2, dur * 0.7)))
    label = str(params.get("pill_text") or "Extract and file")
    font = geom.load_font(_cap_px(h, 0.04), bold=True)
    lab = geom.tint_mask(geom.text_mask(label, font, pad=2), (8, 8, 10))
    pw, ph = lab.width + 56, max(36, lab.height + 16)
    pill = geom.rounded_rect(pw, ph, ph // 2, fill=(255, 255, 255, 255),
                             outline=(*pal["accent"], 160), width=2)
    orb_r = int(ph * 0.28)
    ImageDraw.Draw(pill).ellipse([10, ph // 2 - orb_r, 10 + orb_r * 2, ph // 2 + orb_r],
                                 fill=(*pal["accent2"], 220))
    pill.alpha_composite(lab, (18 + orb_r * 2, (ph - lab.height) // 2))
    oy = int(h * lerp(0.78, 0.82, u))
    im.alpha_composite(pill, ((w - pw) // 2, oy))
    _pointer(im, w * (0.58 + 0.12 * math.sin(t * 2.1)), h * (0.40 + 0.14 * math.cos(t * 1.8)))
    return im


def orb_morph(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Gradient orb grows / morphs; optional orbiting portrait bubbles (solid colour, no faces)."""
    pal = _palette(params)
    light = str(params.get("stage") or "dark") == "light"
    if light:
        im = geom.radial_bg(w, h, pal["paper"], pal["paper"])
    else:
        im = geom.radial_bg(w, h, pal["accent2"], pal["bg"], cx=0.5, cy=0.45)
    u = geom.ease("expo.out", min(1.0, t / max(0.2, dur * 0.6)))
    r = int(lerp(int(min(w, h) * 0.22), int(min(w, h) * float(params.get("orb_scale") or 0.32)), u))
    orb = Image.new("RGBA", (r * 2 + 8, r * 2 + 8), (0, 0, 0, 0))
    dr = ImageDraw.Draw(orb)
    dr.ellipse([4, 4, r * 2 + 3, r * 2 + 3], fill=(*pal["accent"], 235))
    dr.ellipse([int(r * 0.3), int(r * 0.2), int(r * 1.2), int(r * 1.1)], fill=(*pal["accent2"], 90))
    orb = orb.filter(ImageFilter.GaussianBlur(radius=1.2))
    im.alpha_composite(orb, (w // 2 - orb.width // 2, h // 2 - orb.height // 2))
    n_bub = max(6, int(params.get("bubbles") or 6))
    if n_bub and t > 0.08:
        bu = geom.ease("power3.out", min(1.0, (t - 0.25) / 0.5))
        for i in range(n_bub):
            ang = (i / n_bub) * math.tau + t * 0.35
            dist = min(w, h) * 0.28 * bu
            bx = w / 2 + math.cos(ang) * dist
            by = h / 2 + math.sin(ang) * dist * 0.72
            br = int(min(w, h) * 0.034)
            ImageDraw.Draw(im).ellipse([bx - br, by - br, bx + br, by + br],
                                       fill=PALETTE_DOT[i % 4])
    label = str(params.get("text") or "")
    if label:
        font = geom.load_font(int(min(w, h) * 0.045), bold=True)
        ink = pal["dark"] if light else pal["ink"]
        word = geom.tint_mask(geom.text_mask(label, font), ink)
        pw, ph = word.width + 36, word.height + 16
        plate = geom.rounded_rect(pw, ph, 12,
                                  fill=(255, 246, 232, 235) if light else (8, 10, 16, 230))
        plate.alpha_composite(word, ((pw - word.width) // 2, (ph - word.height) // 2))
        im.alpha_composite(plate, ((w - pw) // 2, int(h * 0.76)))
    return _draw_subline(im, pal, params)


PALETTE_DOT = [(56, 189, 248, 230), (244, 162, 97, 230), (52, 211, 153, 230), (203, 213, 225, 230)]


def panel_3d(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Readable UI panel, shallow yaw, filling at least 70% of the frame."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    u = geom.ease("power3.out", min(1.0, t / max(0.18, dur * 0.35)))
    screen = _screen({**params, "ui_kind": params.get("ui_kind") or "extract", "fill": 0.82}, w, h, t=t)
    dw = int(w * lerp(0.76, 0.86, u))
    dh = max(80, int(screen.height * (dw / max(screen.width, 1))))
    plate = screen.resize((dw, dh), Image.LANCZOS)
    ox = int((w - dw) / 2 + math.sin(t * 1.5) * w * 0.018)
    oy = int((h - dh) / 2 + math.cos(t * 1.2) * h * 0.014)
    im.alpha_composite(plate, (ox, oy))
    _pointer(im, ox + dw * (0.62 + 0.10 * math.sin(t * 2.0)),
             oy + dh * (0.40 + 0.14 * math.cos(t * 1.7)))
    return im


def carousel_3d(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Readable 3D carousel: shallow yaw so cards stay screens, not wedges."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    kinds = ("ledger", "extract", "workers", "report")
    n = int(params.get("n") or 4)
    spin = (t / max(0.4, dur)) * 0.85
    u = geom.ease("power2.out", min(1.0, t / 0.35))
    cards = []
    for i in range(n):
        ang = spin * math.tau + (i / n) * math.tau
        depth = 0.92 + 0.10 * (1.0 - math.cos(ang))
        x = w * 0.5 + math.sin(ang) * w * 0.12
        y = h * 0.50 + math.cos(ang) * h * 0.03 + math.sin(t * 0.6) * h * 0.01
        cards.append((depth, x, y, ang, kinds[i % len(kinds)]))
    cards.sort(key=lambda c: -c[0])
    card_w = int(w * 0.70)
    card_h = int(h * 0.50)
    for idx, (z, x, y, ang, kind) in enumerate(cards):
        scr = ui_mod.cached_screen(kind, card_w, card_h, int(seed) + idx, max(1, int((t % 2.4) / 2.4 * 12)))
        facing = 0.90 + 0.10 * (1.0 - abs(math.sin(ang)))
        cw = max(120, int(card_w * facing))
        ch = max(80, int(card_h * facing))
        plate = scr.resize((cw, ch), Image.LANCZOS)
        yaw = 0.10 * math.sin(ang)
        geom.paste_card(im, plate, x, y, scale=1.0, yaw=yaw, pitch=-0.05,
                        z=max(0.90, min(1.12, z)), opacity=0.40 + 0.60 * u)
    return im


def stagger_list(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Rows slide in one after another (staggered list build)."""
    pal = _palette(params)
    light = str(params.get("stage") or "dark") == "light"
    im = geom.lit_stage(w, h, "light" if light else "dark", t=t, seed=seed)
    ink = (17, 24, 39) if light else pal["ink"]
    fill = (255, 246, 232, 245) if light else (*pal["bg2"], 235)
    items = params.get("items") or [
        "Inbox worker reading the file",
        "Ledger worker matching the amount",
        "Report worker drafting the pack",
        "Desk owner checks and sends",
    ]
    font = geom.load_font(_cap_px(h, 0.048), bold=True)
    stagger = float(params.get("stagger") or 0.14)
    active = int((t * 1.35) % max(1, len(items)))
    for i, line in enumerate(items):
        appear = 0.08 + i * stagger
        u = geom.ease("back.out", min(1.0, max(0.0, (t - appear) / 0.28)))
        if u <= 0.01:
            continue
        y = int(h * 0.22) + i * int(h * 0.16) + int(math.sin(t * 2.2 + i) * h * 0.018)
        x = int(w * 0.12 + (1.0 - u) * w * 0.10 + math.cos(t * 1.4 + i) * w * 0.008)
        accent_a = 220 if i == active else int(120 * u)
        row = geom.rounded_rect(int(w * 0.76), int(h * 0.12), 18,
                                fill=fill, outline=(*pal["accent"], accent_a), width=3 if i == active else 2)
        label = geom.tint_mask(geom.text_mask(str(line), font), ink, alpha=int(255 * min(1.0, 0.55 + 0.45 * u)))
        row.alpha_composite(label, (22, max(4, (row.height - label.height) // 2)))
        if t > appear + 0.35:
            dr = ImageDraw.Draw(row)
            r = max(8, int(row.height * 0.22))
            cx0, cy0 = row.width - r * 3, row.height // 2
            dr.ellipse([cx0 - r, cy0 - r, cx0 + r, cy0 + r], outline=(*pal["accent"], 220), width=2)
            if i <= active:
                dr.ellipse([cx0 - r + 4, cy0 - r + 4, cx0 + r - 4, cy0 + r - 4], fill=(*pal["accent"], 220))
        im.alpha_composite(row, (x, y))
    _pointer(im, w * (0.78 + 0.04 * math.sin(t * 2.4)), h * (0.28 + 0.16 * active + 0.03 * math.cos(t * 1.9)))
    return im


def waveform_ring(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Glowing waveform lines stream horizontally then collapse into a ring / orb."""
    pal = _palette(params)
    im = geom.radial_bg(w, h, (40, 30, 70), pal["bg"], cx=0.5, cy=0.55)
    u = min(1.0, t / max(0.2, dur))
    stream_u = geom.ease("power2.out", min(1.0, u / 0.45))
    collapse_u = geom.ease("expo.in", min(1.0, max(0.0, (u - 0.45) / 0.35)))
    cx, cy = w * 0.5, h * 0.5
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)
    n_lines = int(params.get("n_lines") or 7)
    for i in range(n_lines):
        amp = (18 + i * 10) * max(0.40, 1.0 - collapse_u * 0.55)
        phase = i * 0.7 + t * 3.2
        pts_l, pts_r = [], []
        steps = 28
        for s in range(steps):
            px = s / (steps - 1)
            wave = math.sin(px * math.pi * 3 + phase) * amp
            x_l = lerp(0, cx, stream_u) * px
            x_r = lerp(w, cx, stream_u) + (w - lerp(w, cx, stream_u)) * (1.0 - px)
            y = cy + wave * (1.0 if px < 0.85 else (1.0 - (px - 0.85) / 0.15))
            # Converge x toward centre as collapse_u grows
            x_l = lerp(x_l, cx, collapse_u)
            x_r = lerp(x_r, cx, collapse_u)
            y = lerp(y, cy, collapse_u)
            pts_l.append((x_l, y - i * 0.4))
            pts_r.append((x_r, y + i * 0.4))
        col = (*pal["ink"], int(140 + 80 * (1.0 - collapse_u)))
        if len(pts_l) >= 2:
            dr.line(pts_l, fill=col, width=2)
            dr.line(pts_r, fill=col, width=2)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=1.1))
    im.alpha_composite(overlay)
    pill_u = geom.ease("power3.out", min(1.0, t / 0.25))
    label = str(params.get("text") or "Job submitted")
    pw, ph = int(w * 0.38), int(h * 0.10)
    pill = geom.rounded_rect(pw, ph, ph // 2, fill=(255, 255, 255, 255),
                             outline=(*pal["accent2"], 180), width=2)
    font = geom.load_font(int(ph * 0.38), bold=True)
    lab = geom.tint_mask(geom.text_mask(label, font), (8, 8, 10))
    pill.alpha_composite(lab, ((pw - lab.width) // 2, (ph - lab.height) // 2))
    im.alpha_composite(pill, ((w - pw) // 2, int(h * 0.78)))
    _edge_bars(im, t, pal)
    if collapse_u > 0.2:
        r = int(lerp(8, min(w, h) * 0.12, collapse_u))
        glow = Image.new("RGBA", (r * 2 + 20, r * 2 + 20), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([10, 10, r * 2 + 9, r * 2 + 9], fill=(*pal["accent2"], int(200 * collapse_u)))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=6))
        im.alpha_composite(glow, (w // 2 - glow.width // 2, h // 2 - glow.height // 2))
    return im


def kinetic_type(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Word-by-word kinetic type laid out with font advances. No subtitle track."""
    pal = _palette(params)
    light = str(params.get("stage") or "light") == "light"
    im = geom.lit_stage(w, h, "light" if light else "dark", t=t, seed=seed)
    words = [x for x in str(params.get("text") or "You built a back office").split() if x]
    if not words:
        return im
    per = float(params.get("per_word") or max(0.22, (dur - 0.15) / max(1, len(words))))
    active = min(len(words), int(t / per) + 1)
    font_px = _cap_px(h, float(params.get("size") or 0.11))
    font = geom.load_font(font_px, bold=True)
    ink = (8, 8, 10)
    space = int(round(font.getlength(" ") if hasattr(font, "getlength") else font_px * 0.32))
    rendered: list[Image.Image] = [_glyph_line(wd, font, ink) for wd in words[:active]]
    if not rendered:
        return im
    gap = max(space, int(font_px * 0.18))
    lines: list[list[Image.Image]] = [[]]
    acc = 0
    max_line = int(w * 0.78)
    for r in rendered:
        if acc + r.width > max_line and lines[-1]:
            lines.append([])
            acc = 0
        lines[-1].append(r)
        acc += r.width + gap
    total_h = sum(max(x.height for x in ln) for ln in lines) + int(font_px * 0.12) * (len(lines) - 1)
    total_w = max(sum(x.width for x in ln) + gap * (len(ln) - 1) for ln in lines)
    pad_x, pad_y = int(font_px * 0.42), int(font_px * 0.32)
    inner_w, inner_h = total_w + pad_x * 2, total_h + pad_y * 2
    plate_w = max(inner_w, int(w * 0.72))
    plate_h = max(inner_h, int(h * 0.42))
    plate = geom.rounded_rect(
        plate_w, plate_h, int(font_px * 0.22),
        fill=(255, 255, 255, 255),
    )
    y = pad_y + (plate_h - inner_h) // 2
    for ln in lines:
        lw = sum(x.width for x in ln) + gap * (len(ln) - 1)
        x = pad_x + (plate_w - lw) // 2
        lh = max(x.height for x in ln)
        for r in ln:
            plate.alpha_composite(r, (x, y + (lh - r.height) // 2))
            x += r.width + gap
        y += lh + int(font_px * 0.12)
    ox = (w - plate.width) // 2 + int(math.sin(t * 1.5) * w * 0.012)
    oy = (h - plate.height) // 2 + int(math.cos(t * 1.2) * h * 0.010)
    im.alpha_composite(plate, (ox, oy))
    return im


def button_spark(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """A pill button shrinks into a glowing spark / triangle, then optional end line fades in."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    ghost = _screen({**params, "ui_kind": params.get("ui_kind") or "review"}, w, h, t=t)
    gw, gh = int(w * 0.68), int(h * 0.48)
    geom.paste_card(im, ghost.resize((gw, gh), Image.BILINEAR),
                    w * 0.50 + math.sin(t * 1.1) * w * 0.03, h * 0.40 + math.cos(t * 0.9) * h * 0.02,
                    scale=1.0, yaw=0.08 * math.sin(t), pitch=-0.05, z=1.08,
                    opacity=0.50 + 0.10 * math.sin(t * 1.4))
    _edge_bars(im, t, pal)
    collapse_s = float(params.get("collapse_s") or 0.35)
    label = str(params.get("button") or "Send")
    end = str(params.get("text") or "")
    if t < collapse_s:
        u = geom.ease("power4.in", t / collapse_s)
        bw = int(lerp(w * 0.28, 18, u))
        bh = int(lerp(h * 0.10, 18, u))
        btn = geom.rounded_rect(bw, bh, bh // 2, fill=(*pal["accent"], int(230 * (1.0 - u * 0.3))))
        font = geom.load_font(int(bh * 0.42), bold=True)
        if u < 0.7:
            lab = geom.tint_mask(geom.text_mask(label, font), pal["dark"], alpha=int(255 * (1.0 - u)))
            btn.alpha_composite(lab, ((bw - lab.width) // 2, (bh - lab.height) // 2))
        im.alpha_composite(btn, ((w - bw) // 2, (h - bh) // 2))
        if end:
            ef = geom.load_font(_cap_px(h, 0.06), bold=True)
            word = geom.tint_mask(geom.text_mask(end, ef), (8, 8, 10))
            pw, ph = word.width + 40, word.height + 18
            plate = geom.rounded_rect(pw, ph, 12, fill=(255, 252, 245, 250))
            plate.alpha_composite(word, ((pw - word.width) // 2, (ph - word.height) // 2))
            im.alpha_composite(plate, ((w - pw) // 2, int(h * 0.62)))
    else:
        u = geom.ease("power2.out", min(1.0, (t - collapse_s) / max(0.08, dur - collapse_s)))
        dr = ImageDraw.Draw(im)
        s = max(8, int(28 * (1.0 - u * 0.45)))
        cx, cy = w / 2, h / 2
        dr.polygon([(cx, cy - s), (cx + s * 0.9, cy + s * 0.7), (cx - s * 0.9, cy + s * 0.7)],
                   fill=(*pal["accent"], int(220 * (1.0 - u * 0.22))))
        if end:
            font = geom.load_font(_cap_px(h, 0.07), bold=True)
            word = geom.tint_mask(geom.text_mask(end, font), (8, 8, 10))
            pw, ph = word.width + 40, word.height + 18
            plate = geom.rounded_rect(pw, ph, 12, fill=(255, 252, 245, 250))
            plate.alpha_composite(word, ((pw - word.width) // 2, (ph - word.height) // 2))
            im.alpha_composite(plate, ((w - pw) // 2, int(h * 0.62)))
    return im


def speed_ramp(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Hold a plate with a speed-ramp feel: freeze, whip (directional blur), settle."""
    pal = _palette(params)
    inner = screen_explode(min(t, 0.4), 1.2, w, h, seed=seed, **params) if str(params.get("plate") or "explode") == "explode" else \
        panel_3d(t, dur, w, h, seed=seed, **params)
    # Whip window
    whip0 = float(params.get("whip_at") or max(0.12, dur * 0.35))
    whip1 = whip0 + float(params.get("whip_s") or 0.16)
    if whip0 <= t <= whip1:
        u = (t - whip0) / max(0.04, whip1 - whip0)
        streak = inner.filter(ImageFilter.GaussianBlur(radius=1.0 + 6.0 * math.sin(u * math.pi)))
        geom.overlay_color(streak, pal["ink"], 0.08 * math.sin(u * math.pi))
        return streak
    return inner


def hold_ui(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Calm UI hold: product fills 70-84% of frame width with a slow push-in and parallax."""
    pal = _palette(params)
    light = str(params.get("stage") or "dark") == "light"
    im = geom.lit_stage(w, h, "light" if light else "dark", t=t, seed=seed)
    screen = _screen({**params, "fill": float(params.get("fill") or 0.80)}, w, h, t=t)
    device = ui_mod.paint_device_bezel(screen, kind=str(params.get("device") or "laptop"))
    u = t / max(0.2, dur)
    fill = lerp(0.70, 0.84, geom.ease("back.out", min(1.0, u))) + 0.02 * math.sin(t * 1.4)
    dw = max(80, int(w * min(0.90, fill)))
    dh = max(48, int(device.height * (dw / max(device.width, 1))))
    tiny = device.resize((dw, dh), Image.LANCZOS)
    ox = int((w - dw) / 2 + math.sin(t * 1.65) * w * 0.030)
    oy = int((h - dh) / 2 + math.cos(t * 1.25) * h * 0.024)
    im.alpha_composite(tiny, (ox, oy))
    glass = geom.rounded_rect(int(w * 0.18), int(h * 0.08), 16, fill=(255, 255, 255, 22),
                              outline=(255, 255, 255, 40), width=1)
    im.alpha_composite(glass, (int(w * 0.06), int(h * 0.06)))
    _pointer(im, ox + dw * (0.62 + 0.16 * math.sin(t * 2.05)),
             oy + dh * (0.36 + 0.22 * math.cos(t * 1.72)))
    return _draw_subline(im, pal, params)


def kinetic_list(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Vertical list with the active word in ink and the others muted (reel 1 Ads/Socials style)."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "light", t=t, seed=seed)
    items = params.get("items") or ["Extract", "File", "Report", "Repeat"]
    font = geom.load_font(_cap_px(h, 0.07), bold=True)
    n = max(1, len(items))
    active = min(n - 1, int((t / max(0.2, dur)) * n))
    for i, line in enumerate(items):
        img = geom.tint_mask(geom.text_mask(str(line), font), (8, 8, 10))
        y = int(h * 0.22) + i * int(h * 0.14)
        pad = 10
        plate = geom.rounded_rect(img.width + pad * 2, img.height + pad, 8, fill=(255, 252, 245, 250))
        plate.alpha_composite(img, (pad, pad // 2))
        im.alpha_composite(plate, (int(w * 0.08), y))
    # Side UI fills the right half
    screen = _screen({**params, "ui_kind": params.get("ui_kind") or "extract", "fill": 0.70}, w, h, t=t)
    side = screen.resize((int(w * 0.48), int(h * 0.70)), Image.LANCZOS)
    im.alpha_composite(side, (int(w * 0.50), int(h * 0.16)))
    return im


def _cid(v) -> str:
    """A cache name, never a path: the id comes from the film spec."""
    return "".join(c for c in str(v) if c.isalnum() or c in "-_")[:80] or "none"


def _footage_mp4(cid: str):
    from pathlib import Path
    p = Path.home() / ".cache" / "vid-engine" / "footage" / f"{_cid(cid)}.mp4"
    return p if p.is_file() and p.stat().st_size > 20_000 else None


def _footage_still(cid: str) -> Image.Image | None:
    from pathlib import Path
    import subprocess
    cache = Path.home() / ".cache" / "vid-engine" / "footage"
    jpg = cache / f"{_cid(cid)}_still.jpg"
    mp4 = _footage_mp4(cid)
    if jpg.is_file() and jpg.stat().st_size > 800:
        return Image.open(jpg).convert("RGBA")
    if mp4 is not None:
        jpg.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [tools.ff(), "-y", "-v", "error", "-ss", "1.1", "-i", str(mp4),
             "-frames:v", "1", "-q:v", "3", str(jpg)],
            check=False,
        )
        if jpg.is_file() and jpg.stat().st_size > 800:
            return Image.open(jpg).convert("RGBA")
    return None


def _footage_frame(cid: str, t: float) -> Image.Image | None:
    """Pull a real video frame (not a still) so desk footage keeps moving."""
    from pathlib import Path
    import subprocess
    mp4 = _footage_mp4(cid)
    if mp4 is None:
        return _footage_still(cid)
    cache = tools.tmp("ve_footage_frames") / _cid(cid)
    cache.mkdir(parents=True, exist_ok=True)
    idx = int(round(max(0.0, t) * 12.0)) % 240
    jpg = cache / f"f{idx:04d}.jpg"
    if not (jpg.is_file() and jpg.stat().st_size > 800):
        ss = 0.35 + (idx / 12.0)
        subprocess.run(
            [tools.ff(), "-y", "-v", "error", "-ss", f"{ss:.3f}", "-i", str(mp4),
             "-frames:v", "1", "-q:v", "3", str(jpg)],
            check=False,
        )
    if jpg.is_file() and jpg.stat().st_size > 800:
        return Image.open(jpg).convert("RGBA")
    return _footage_still(cid)


def _crop_chrome(still: Image.Image, cid: str = "") -> Image.Image:
    """Drop the top of stock laptop plates so the address bar is out of frame. No smear."""
    im = still.convert("RGBA")
    if cid != "mk-308":
        return im
    sw, sh = im.size
    top = int(sh * 0.26)
    if sh - top < 8:
        return im
    return im.crop((0, top, sw, sh))


# Fallback LCD (tl, tr, br, bl) on Mixkit 308 at ~1.1s, inside the black bezel.
# Used only when per-frame detection fails. Never the old oversized lid quad.
_MK308_LCD_SAFE = ((0.197, 0.094), (0.574, 0.111), (0.588, 0.566), (0.224, 0.656))
_LCD_TRACK: dict[str, list[tuple[float, float]]] = {}


def _flood_mask(mask: np.ndarray, seed: tuple[int, int]) -> np.ndarray | None:
    h, w = mask.shape
    sy, sx = seed
    if not (0 <= sy < h and 0 <= sx < w and mask[sy, sx]):
        return None
    seen = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque([(sy, sx)])
    seen[sy, sx] = True
    while q:
        y, x = q.popleft()
        if x + 1 < w and mask[y, x + 1] and not seen[y, x + 1]:
            seen[y, x + 1] = True
            q.append((y, x + 1))
        if x - 1 >= 0 and mask[y, x - 1] and not seen[y, x - 1]:
            seen[y, x - 1] = True
            q.append((y, x - 1))
        if y + 1 < h and mask[y + 1, x] and not seen[y + 1, x]:
            seen[y + 1, x] = True
            q.append((y + 1, x))
        if y - 1 >= 0 and mask[y - 1, x] and not seen[y - 1, x]:
            seen[y - 1, x] = True
            q.append((y - 1, x))
    return seen


def _quad_ok(quad: list[tuple[float, float]], w: int, h: int) -> bool:
    if len(quad) != 4:
        return False
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    ww = max(xs) - min(xs)
    hh = max(ys) - min(ys)
    if ww < w * 0.16 or hh < h * 0.16:
        return False
    if quad[0][0] >= quad[1][0] or quad[3][0] >= quad[2][0]:
        return False
    if min(ys) >= max(ys) - 4:
        return False
    return True


def detect_lcd_quad(im: Image.Image) -> list[tuple[float, float]] | None:
    """Four inner corners of a laptop LCD (inside the black bezel), source pixels."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    scale = 400.0 / max(2, w)
    sw, sh = 400, max(2, int(round(h * scale)))
    small = rgb.resize((sw, sh), Image.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    luma = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    gy, gx = np.gradient(luma)
    mag = np.hypot(gx, gy)
    # Glass is bright; the black bezel stops the flood so we never leak onto the lid.
    walk = luma > 88
    cy0, cx0 = int(sh * 0.34), int(sw * 0.36)
    best: tuple[int, int] | None = None
    best_s = -1.0
    for rad in range(6, 52, 2):
        y0, y1 = max(0, cy0 - rad), min(sh, cy0 + rad)
        x0, x1 = max(0, cx0 - rad), min(sw, cx0 + rad)
        score = np.where(walk[y0:y1, x0:x1], luma[y0:y1, x0:x1] + mag[y0:y1, x0:x1], -1.0)
        yi, xi = np.unravel_index(int(np.argmax(score)), score.shape)
        s = float(score[yi, xi])
        if s > best_s:
            best_s = s
            best = (y0 + int(yi), x0 + int(xi))
        if best_s > 150:
            break
    if best is None:
        return None
    blob = _flood_mask(walk, best)
    if blob is None or float(blob.mean()) < 0.04 or float(blob.mean()) > 0.78:
        return None
    bimg = Image.fromarray((blob.astype(np.uint8) * 255), "L")
    bimg = bimg.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3))
    blob = np.asarray(bimg) > 80
    ys, xs = np.where(blob)
    if xs.size < 80:
        return None
    s1 = xs + ys
    s2 = xs - ys
    tl = (float(xs[int(np.argmin(s1))]), float(ys[int(np.argmin(s1))]))
    br = (float(xs[int(np.argmax(s1))]), float(ys[int(np.argmax(s1))]))
    bl = (float(xs[int(np.argmin(s2))]), float(ys[int(np.argmin(s2))]))
    tr = (float(xs[int(np.argmax(s2))]), float(ys[int(np.argmax(s2))]))
    inv = 1.0 / scale
    quad = [(p[0] * inv, p[1] * inv) for p in (tl, tr, br, bl)]
    return quad if _quad_ok(quad, w, h) else None


def _inset_quad(quad: list[tuple[float, float]], frac: float = 0.045,
                px: float = 6.0) -> list[tuple[float, float]]:
    cx = sum(p[0] for p in quad) / 4.0
    cy = sum(p[1] for p in quad) / 4.0
    out = []
    for x, y in quad:
        dx, dy = cx - x, cy - y
        n = math.hypot(dx, dy) or 1.0
        out.append((x + dx * frac + dx / n * px, y + dy * frac + dy / n * px))
    return out


def _smooth_quad(key: str, quad: list[tuple[float, float]], alpha: float = 0.40) -> list[tuple[float, float]]:
    prev = _LCD_TRACK.get(key)
    if prev is None or len(prev) != 4:
        _LCD_TRACK[key] = quad
        return quad
    sm = [(q[0] * alpha + p[0] * (1.0 - alpha), q[1] * alpha + p[1] * (1.0 - alpha))
          for q, p in zip(quad, prev)]
    _LCD_TRACK[key] = sm
    return sm


def _fallback_lcd_quad(im: Image.Image) -> list[tuple[float, float]]:
    sw, sh = im.size
    return [(float(px * sw), float(py * sh)) for px, py in _MK308_LCD_SAFE]


def _glass_glare(w: int, h: int) -> Image.Image:
    g = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(g)
    dr.polygon(
        [(int(w * 0.06), int(h * 0.04)), (int(w * 0.58), int(h * 0.02)),
         (int(w * 0.40), int(h * 0.22)), (int(w * 0.04), int(h * 0.30))],
        fill=(255, 255, 255, 40),
    )
    dr.polygon(
        [(int(w * 0.62), int(h * 0.55)), (int(w * 0.96), int(h * 0.48)),
         (int(w * 0.94), int(h * 0.92)), (int(w * 0.58), int(h * 0.90))],
        fill=(255, 255, 255, 16),
    )
    return g.filter(ImageFilter.GaussianBlur(radius=max(6, int(min(w, h) * 0.04))))


def _prepare_screen_ui(kind: str, seed: int, t: float) -> Image.Image:
    ui = ui_mod.cached_screen(kind, 960, 600, seed, 12)
    rgb = ui.convert("RGB").filter(ImageFilter.GaussianBlur(radius=0.7))
    arr = np.asarray(rgb, dtype=np.float32)
    uh, uw = arr.shape[:2]
    yy, xx = np.mgrid[0:uh, 0:uw].astype(np.float32)
    dx = xx / max(1, uw) - 0.50
    dy = yy / max(1, uh) - 0.46
    vig = 1.0 - 0.20 * np.clip((dx * dx + dy * dy) * 2.4, 0.0, 1.0)
    arr *= vig[..., None]
    arr[..., 0] *= 1.04
    arr[..., 2] *= 0.96
    arr = np.clip(arr * 1.05 + 7.0, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")


def _composite_ui_in_quad(im: Image.Image, quad: list[tuple[float, float]],
                          params: dict) -> Image.Image:
    """Perspective-warp Netie UI into `quad`, clipped to the glass, with glare."""
    kind = str(params.get("ui_kind") or "ledger")
    under = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(under).polygon(quad, fill=(*ui_mod.NETIE_BG, 255))
    im.alpha_composite(under)
    ui = _prepare_screen_ui(kind, int(params.get("seed") or 7), 0.0)
    geom.paste_quad(im, ui, quad, opacity=1.0)
    gw = max(8, int(max(p[0] for p in quad) - min(p[0] for p in quad)))
    gh = max(8, int(max(p[1] for p in quad) - min(p[1] for p in quad)))
    geom.paste_quad(im, _glass_glare(gw, gh), quad, opacity=0.34)
    return im


def _ken_burns(still: Image.Image, w: int, h: int, u: float, cid: str = "",
               focus: tuple[float, float] | None = None) -> tuple[Image.Image, dict]:
    src = _crop_chrome(still, cid=cid)
    sw, sh = src.size
    zoom = 1.06 + 0.08 * u
    cw, ch = int(w * zoom), int(h * zoom)
    ratio = max(cw / max(sw, 1), ch / max(sh, 1))
    nw, nh = max(cw, int(sw * ratio)), max(ch, int(sh * ratio))
    big = src.resize((nw, nh), Image.LANCZOS)
    if focus is not None:
        fx, fy = focus
        cx = fx * (nw / max(sw, 1))
        cy = fy * (nh / max(sh, 1))
        ox = int(max(0, min(nw - w, cx - w * 0.50 - w * 0.02 * u)))
        oy = int(max(0, min(nh - h, cy - h * 0.46 - h * 0.02 * u)))
    else:
        ox = int((nw - w) * (0.20 + 0.18 * u))
        oy = int((nh - h) * (0.16 + 0.14 * u))
    crop = big.crop((ox, oy, ox + w, oy + h)).convert("RGBA")
    return crop, {"sw": sw, "sh": sh, "nw": nw, "nh": nh, "ox": ox, "oy": oy}


def _map_quad_through_kb(quad: list[tuple[float, float]], meta: dict) -> list[tuple[float, float]]:
    sx = meta["nw"] / max(1.0, float(meta["sw"]))
    sy = meta["nh"] / max(1.0, float(meta["sh"]))
    ox, oy = float(meta["ox"]), float(meta["oy"])
    return [(x * sx - ox, y * sy - oy) for x, y in quad]


def live_plate(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Licence-clean Mixkit desk/hands footage with a slow push-in and optional type overlay."""
    pal = _palette(params)
    cid = str(params.get("footage_id") or "mk-308")
    still = _footage_frame(cid, t)
    u = min(1.0, t / max(0.2, dur))
    pinned = False
    if still is None:
        im = geom.lit_stage(w, h, "light", t=t, seed=seed)
        desk = geom.rounded_rect(int(w * 0.82), int(h * 0.18), 8, fill=(92, 64, 40, 220))
        im.alpha_composite(desk, (int(w * 0.09), int(h * 0.72)))
    elif cid == "mk-308":
        src_quad = detect_lcd_quad(still) or _fallback_lcd_quad(still)
        src_quad = _smooth_quad(f"{cid}:src", src_quad, alpha=0.55)
        focus = (
            sum(p[0] for p in src_quad) / 4.0,
            sum(p[1] for p in src_quad) / 4.0,
        )
        im, meta = _ken_burns(still, w, h, u, cid="", focus=focus)
        out_quad = _map_quad_through_kb(src_quad, meta)
        px = max(2.0, min(w, h) * 0.0025)
        out_quad = _inset_quad(out_quad, frac=0.0, px=px)
        if _quad_ok(out_quad, w, h):
            im = _composite_ui_in_quad(im, out_quad, params)
            pinned = True
    else:
        im, _meta = _ken_burns(still, w, h, u, cid=cid)
    text = str(params.get("text") or "")
    light = str(params.get("stage") or "dark") == "light"
    # Never float a chip on a pinned laptop; people-footage hooks may still carry type.
    if text and not pinned:
        font = geom.load_font(_cap_px(h, float(params.get("size") or 0.09)), bold=True)
        ink = (12, 14, 18) if light else pal["ink"]
        word = _glyph_line(text, font, ink)
        pw, ph = word.width + 36, word.height + 18
        plate = geom.rounded_rect(pw, ph, 14,
                                  fill=(255, 255, 255, 255) if light else (8, 10, 16, 255))
        plate.alpha_composite(word, ((pw - word.width) // 2, (ph - word.height) // 2))
        im.alpha_composite(plate, ((w - pw) // 2, int(h * 0.10)))
    return _draw_subline(im, pal, params)


def photo_collage(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """At most 3 stacked UI panels. Back cards are blurred; headers do not double up."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "dark", t=t, seed=seed)
    kinds = _kinds()
    n = 3
    u = geom.ease("power3.out", min(1.0, t / max(0.18, dur * 0.32)))
    card_w = int(w * 0.64)
    card_h = int(h * 0.48)
    # Back header sits a header-tall step above the front; the mid card is hidden behind it.
    ox = (-w * 0.05, w * 0.03, 0.0)
    oy = (-h * 0.12, h * 0.05, 0.0)
    drift = math.sin(t * 1.15) * w * 0.012
    for i in range(n):
        kind = kinds[i % len(kinds)]
        src = ui_mod.cached_screen(kind, card_w, card_h, seed + i, 5 + (i % 7))
        slide = geom.ease("power3.out", min(1.0, max(0.0, (t - i * 0.08) / 0.28)))
        plate = src.resize((card_w, card_h), Image.LANCZOS)
        if i < n - 1:
            hdr = max(8, int(card_h * 0.122))
            plate = plate.crop((0, hdr, plate.width, plate.height))
            plate = plate.filter(ImageFilter.GaussianBlur(radius=2.8 + 1.6 * (n - 2 - i)))
        x = w * 0.50 + ox[i] * u + drift * (0.4 + 0.3 * i) + (1.0 - slide) * w * 0.10 * (1 if i else -1)
        y = h * 0.54 + oy[i] * u + math.cos(t * 1.05 + i) * h * 0.010
        geom.paste_card(
            im, plate, x, y, scale=1.0,
            yaw=0.08 * (i - 1), pitch=-0.03, z=1.00 + 0.04 * (n - 1 - i),
            opacity=0.55 + 0.45 * slide,
        )
    label = str(params.get("text") or "")
    if label:
        font = geom.load_font(_cap_px(h, 0.055), bold=True)
        word = _glyph_line(label, font, pal["ink"])
        pw, ph = word.width + 28, word.height + 12
        chip = geom.rounded_rect(pw, ph, 10, fill=(8, 10, 16, 230))
        chip.alpha_composite(word, ((pw - word.width) // 2, (ph - word.height) // 2))
        im.alpha_composite(chip, ((w - pw) // 2, int(h * 0.05)))
    return im


def payoff_counter(t: float, dur: float, w: int, h: int, seed: int = 7, **params) -> Image.Image:
    """Rising integer over a bar plate. Never uses 'up to'."""
    pal = _palette(params)
    im = geom.lit_stage(w, h, "light", t=t, seed=seed)
    target = int(params.get("count") or 18)
    u = geom.ease("power2.out", min(1.0, t / max(0.3, dur * 0.8)))
    n = int(round(target * u))
    font = geom.load_font(_cap_px(h, 0.16), bold=True)
    word = geom.tint_mask(geom.text_mask(f"{n} files", font), pal["dark"])
    im.alpha_composite(word, ((w - word.width) // 2, int(h * 0.32)))
    sub = str(params.get("text") or "cleared this week")
    sf = geom.load_font(_cap_px(h, 0.045), bold=False)
    lab = geom.tint_mask(geom.text_mask(sub, sf), pal["dark"])
    im.alpha_composite(lab, ((w - lab.width) // 2, int(h * 0.58)))
    return im


PRIMITIVES: dict[str, dict] = {
    "screen_explode": {
        "id": "screen_explode", "fn": screen_explode, "sfx": "whoosh",
        "about": "UI screen clones into a 3D scatter with directional motion blur",
    },
    "implode": {
        "id": "implode", "fn": implode, "sfx": "whoosh",
        "about": "Screens rush inward with radial zoom blur and collapse to a prompt pill",
    },
    "light_flash": {
        "id": "light_flash", "fn": light_flash, "sfx": "impact",
        "about": "Dip through white, dark, or a light leak",
    },
    "text_shatter": {
        "id": "text_shatter", "fn": text_shatter, "sfx": "impact",
        "about": "Type fragments pull to a dot then spark-burst",
    },
    "wordmark_slam": {
        "id": "wordmark_slam", "fn": wordmark_slam, "sfx": "impact",
        "about": "Wordmark push-in that keeps the full word on screen",
    },
    "camera_pullback": {
        "id": "camera_pullback", "fn": camera_pullback, "sfx": "whoosh",
        "about": "Camera pulls back from giant type onto a device",
    },
    "circle_reveal": {
        "id": "circle_reveal", "fn": circle_reveal, "sfx": "whoosh",
        "about": "Circle iris wipe revealing a UI plate",
    },
    "card_pill_morph": {
        "id": "card_pill_morph", "fn": card_pill_morph, "sfx": "ui_tap",
        "about": "Rounded card morphs into a glass pill",
    },
    "orb_morph": {
        "id": "orb_morph", "fn": orb_morph, "sfx": "stinger",
        "about": "Gradient orb grows; optional orbiting bubbles",
    },
    "panel_3d": {
        "id": "panel_3d", "fn": panel_3d, "sfx": "whoosh",
        "about": "Tilted 3D UI panel swing-in",
    },
    "carousel_3d": {
        "id": "carousel_3d", "fn": carousel_3d, "sfx": "whoosh",
        "about": "Isometric 3D card carousel",
    },
    "stagger_list": {
        "id": "stagger_list", "fn": stagger_list, "sfx": "ui_tap",
        "about": "Staggered list row build",
    },
    "waveform_ring": {
        "id": "waveform_ring", "fn": waveform_ring, "sfx": "riser",
        "about": "Glowing waveform lines stream into a ring",
    },
    "kinetic_type": {
        "id": "kinetic_type", "fn": kinetic_type, "sfx": "ui_tap",
        "about": "Word-by-word kinetic type that doubles as captions",
    },
    "button_spark": {
        "id": "button_spark", "fn": button_spark, "sfx": "spark",
        "about": "Button collapses into a spark; optional end line",
    },
    "speed_ramp": {
        "id": "speed_ramp", "fn": speed_ramp, "sfx": "whoosh",
        "about": "Freeze, whip-blur, settle (speed ramp)",
    },
    "hold_ui": {
        "id": "hold_ui", "fn": hold_ui, "sfx": "room_tone",
        "about": "Calm product UI hold with a gentle push-in",
    },
    "kinetic_list": {
        "id": "kinetic_list", "fn": kinetic_list, "sfx": "ui_tap",
        "about": "Active-word list beside a UI mock",
    },
    "payoff_counter": {
        "id": "payoff_counter", "fn": payoff_counter, "sfx": "stinger",
        "about": "Rising count over a light plate",
    },
    "live_plate": {
        "id": "live_plate", "fn": live_plate, "sfx": "room_tone",
        "about": "Mixkit desk/hands footage; laptop LCD is tracked and filled with Netie UI",
    },
    "photo_collage": {
        "id": "photo_collage", "fn": photo_collage, "sfx": "whoosh",
        "about": "Photo-collage beat of desk stills and Netie UI polaroids",
    },
}


def catalog() -> list[dict]:
    return [{"id": k, "about": v["about"], "sfx": v["sfx"]} for k, v in PRIMITIVES.items()]


def render_frame(name: str, t: float, dur: float, width: int, height: int,
                 seed: int = 7, **params) -> Image.Image:
    info = PRIMITIVES.get(name) or PRIMITIVES["hold_ui"]
    fn: PrimitiveFn = info["fn"]
    img = fn(float(t), float(dur), int(width), int(height), seed=int(seed), **params)
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    if img.size != (width, height):
        img = img.resize((width, height), Image.BILINEAR)
    chroma = 0.006 if name in ("screen_explode", "implode", "speed_ramp") else 0.0
    img = geom.grade(img, t=float(t), seed=int(seed), chroma=chroma)
    # Scale slam in / whip out so no shot starts or ends on a linear slide.
    # Wordmark keeps its own 15% margin; extra crop would clip the letters.
    # live_plate pin is measured on the footage; extra crop un-registers the LCD.
    if name in ("wordmark_slam", "live_plate"):
        return img
    tin = geom.ease("back.out", min(1.0, float(t) / 0.16))
    tout = geom.ease("power3.in", min(1.0, max(0.0, (float(dur) - float(t)) / 0.10)))
    breath = 1.0 + 0.055 * math.sin(float(t) * 1.15)
    sc = lerp(1.14, 1.0, tin) * lerp(1.0, 1.08, 1.0 - tout) * breath
    if abs(sc - 1.0) > 0.004:
        nw, nh = max(2, int(width * sc)), max(2, int(height * sc))
        big = img.resize((nw, nh), Image.BILINEAR)
        ox = (nw - width) // 2 + int(math.sin(float(t) * 1.05) * width * 0.022)
        oy = (nh - height) // 2 + int(math.cos(float(t) * 0.88) * height * 0.018)
        img = big.crop((ox, oy, ox + width, oy + height))
        if tout < 0.85:
            img = img.filter(ImageFilter.GaussianBlur(radius=1.0 + 4.0 * (1.0 - tout)))
    return img


def default_sfx(name: str) -> str:
    return (PRIMITIVES.get(name) or {}).get("sfx") or "whoosh"
