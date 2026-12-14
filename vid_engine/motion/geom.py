"""Easing, colour, perspective paste and motion-blur helpers for motion primitives.

All functions are deterministic (no wall-clock, no global RNG). Callers pass a seeded `np.random.Generator`.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

_FONT_CACHE = Path.home() / ".cache" / "vid-engine" / "fonts"
FONT_CANDIDATES = (
    str(_FONT_CACHE / "Manrope.ttf"),
    str(_FONT_CACHE / "Outfit.ttf"),
    "/usr/share/fonts/truetype/macos/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/macos/Inter-SemiBold.ttf",
    "/usr/share/fonts/truetype/macos/Inter-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)
FONT_REG_CANDIDATES = (
    str(_FONT_CACHE / "Manrope.ttf"),
    str(_FONT_CACHE / "Outfit.ttf"),
    "/usr/share/fonts/truetype/macos/Inter-Regular.ttf",
    "/usr/share/fonts/truetype/macos/Inter-Medium.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


def hex_rgb(h: str) -> tuple[int, int, int]:
    s = str(h or "#000000").lstrip("#")
    if len(s) != 6:
        return (0, 0, 0)
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_rgb(c0: tuple[int, int, int], c1: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(lerp(c0[0], c1[0], t))),
        int(round(lerp(c0[1], c1[1], t))),
        int(round(lerp(c0[2], c1[2], t))),
    )


def ease(name: str, t: float) -> float:
    p = max(0.0, min(1.0, float(t)))
    n = (name or "power3.out").lower()
    if n in ("none", "linear"):
        return p
    if n == "power2.out":
        return 1.0 - (1.0 - p) ** 2
    if n == "power3.out":
        return 1.0 - (1.0 - p) ** 3
    if n == "power4.out":
        return 1.0 - (1.0 - p) ** 4
    if n == "power4.in":
        return p ** 4
    if n == "power3.in":
        return p ** 3
    if n == "power4.inout":
        return 8.0 * p * p * p * p if p < 0.5 else 1.0 - ((-2.0 * p + 2.0) ** 4) / 2.0
    if n == "expo.out":
        return 1.0 if p >= 1.0 else 1.0 - 2.0 ** (-10.0 * p)
    if n == "expo.in":
        return 0.0 if p <= 0.0 else 2.0 ** (10.0 * p - 10.0)
    if n == "expo.inout":
        if p <= 0.0:
            return 0.0
        if p >= 1.0:
            return 1.0
        return (2.0 ** (20.0 * p - 10.0)) / 2.0 if p < 0.5 else (2.0 - 2.0 ** (-20.0 * p + 10.0)) / 2.0
    if n == "back.out":
        c1 = 1.70158
        return 1.0 + (c1 + 1.0) * (p - 1.0) ** 3 + c1 * (p - 1.0) ** 2
    if n == "back.in":
        c1 = 1.70158
        return (c1 + 1.0) * p * p * p - c1 * p * p
    return 1.0 - (1.0 - p) ** 3


def load_font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    paths = FONT_CANDIDATES if bold else FONT_REG_CANDIDATES
    for p in paths:
        if Path(p).is_file():
            try:
                font = ImageFont.truetype(p, max(8, int(size)))
                # Force FreeType to load metrics before any layout.
                if hasattr(font, "getlength"):
                    font.getlength("Ag")
                return font
            except Exception:
                continue
    return ImageFont.load_default()


def solid(w: int, h: int, rgb: tuple[int, int, int], a: int = 255) -> Image.Image:
    return Image.new("RGBA", (max(2, int(w)), max(2, int(h))), (*rgb, a))


def fill_bg(im: Image.Image, rgb: tuple[int, int, int]) -> None:
    ImageDraw.Draw(im).rectangle([0, 0, im.width, im.height], fill=(*rgb, 255))


def radial_bg(w: int, h: int, inner: tuple[int, int, int], outer: tuple[int, int, int],
              cx: float = 0.5, cy: float = 0.42) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx / max(1, w) - cx) * (w / float(max(1, h)))
    dy = yy / max(1, h) - cy
    r = np.sqrt(dx * dx + dy * dy)
    t = np.clip(r / 0.92, 0.0, 1.0) ** 1.15
    arr = np.empty((h, w, 4), dtype=np.uint8)
    for i in range(3):
        arr[..., i] = np.clip(inner[i] + (outer[i] - inner[i]) * t, 0, 255).astype(np.uint8)
    arr[..., 3] = 255
    return Image.fromarray(arr, "RGBA")


def gradient_horizontal(w: int, h: int, c0: tuple[int, int, int], c1: tuple[int, int, int]) -> Image.Image:
    t = np.linspace(0.0, 1.0, max(1, w), dtype=np.float32)
    row = np.stack([
        np.clip(c0[0] + (c1[0] - c0[0]) * t, 0, 255),
        np.clip(c0[1] + (c1[1] - c0[1]) * t, 0, 255),
        np.clip(c0[2] + (c1[2] - c0[2]) * t, 0, 255),
        np.full_like(t, 255.0),
    ], axis=1).astype(np.uint8)
    return Image.fromarray(np.repeat(row[None, ...], max(1, h), axis=0), "RGBA")


def text_mask(text: str, font: ImageFont.ImageFont, pad: int = 8) -> Image.Image:
    dummy = Image.new("L", (8, 8), 0)
    dr = ImageDraw.Draw(dummy)
    bbox = dr.textbbox((0, 0), text, font=font)
    tw = max(2, bbox[2] - bbox[0] + pad * 2)
    th = max(2, bbox[3] - bbox[1] + pad * 2)
    im = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(im).text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=255)
    return im


def tint_mask(mask: Image.Image, rgb: tuple[int, int, int], alpha: int = 255) -> Image.Image:
    arr = np.asarray(mask, dtype=np.uint8)
    out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    out[..., 0] = rgb[0]
    out[..., 1] = rgb[1]
    out[..., 2] = rgb[2]
    out[..., 3] = (arr.astype(np.uint16) * alpha // 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def gradient_horizontal_3(w: int, h: int, c0: tuple[int, int, int],
                          c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    t = np.linspace(0.0, 1.0, max(1, w), dtype=np.float32)
    row = np.empty((max(1, w), 4), dtype=np.uint8)
    mid = t <= 0.5
    u0 = t * 2.0
    u1 = (t - 0.5) * 2.0
    for i in range(3):
        a = np.where(mid, c0[i] + (c1[i] - c0[i]) * u0, c1[i] + (c2[i] - c1[i]) * u1)
        row[:, i] = np.clip(a, 0, 255).astype(np.uint8)
    row[:, 3] = 255
    return Image.fromarray(np.repeat(row[None, ...], max(1, h), axis=0), "RGBA")


def gradient_text(text: str, font: ImageFont.ImageFont, c0: tuple[int, int, int],
                  c1: tuple[int, int, int], blur_px: float = 0.0,
                  c2: tuple[int, int, int] | None = None) -> Image.Image:
    mask = text_mask(text, font, pad=max(8, int(blur_px * 3) + 6))
    if c2 is None:
        grad = gradient_horizontal(mask.width, mask.height, c0, c1)
    else:
        grad = gradient_horizontal_3(mask.width, mask.height, c0, c1, c2)
    g_arr = np.asarray(grad).copy()
    m = np.asarray(mask, dtype=np.uint16)
    g_arr[..., 3] = (g_arr[..., 3].astype(np.uint16) * m // 255).astype(np.uint8)
    im = Image.fromarray(g_arr, "RGBA")
    if blur_px > 0.15:
        glow = im.filter(ImageFilter.GaussianBlur(radius=blur_px * 2.2))
        im = Image.alpha_composite(glow, im)
        im = im.filter(ImageFilter.GaussianBlur(radius=min(1.4, blur_px)))
    return im


def lit_stage(w: int, h: int, mode: str = "dark", t: float = 0.0,
              seed: int = 7) -> Image.Image:
    """Rich key-lit background (warm paper or cyan-amber night) instead of flat grey."""
    breath = 0.5 + 0.5 * math.sin(float(t) * 0.55)
    if mode == "light":
        inner = (236, 214, 184)
        outer = (132, 92, 62)
        leak = (232, 168, 104)
        cx, cy = 0.38 + 0.04 * breath, 0.28
    else:
        inner = (36, 58, 92)
        outer = (6, 8, 14)
        leak = (56, 189, 248)
        cx, cy = 0.62 - 0.05 * breath, 0.32
    im = radial_bg(w, h, inner, outer, cx=cx, cy=cy)
    blob = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    br = int(min(w, h) * 0.42)
    ImageDraw.Draw(blob).ellipse(
        [int(w * 0.72) - br, -br // 2, int(w * 0.72) + br, br],
        fill=(*leak, 48),
    )
    im.alpha_composite(blob.filter(ImageFilter.GaussianBlur(radius=max(8, min(w, h) * 0.06))))
    return im


def grade(im: Image.Image, t: float = 0.0, seed: int = 7, chroma: float = 0.0,
          bloom: float = 0.16) -> Image.Image:
    """Soft bloom, film grain, vignette, optional chromatic aberration."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    arr = np.asarray(rgb, dtype=np.float32)
    if bloom > 0.02:
        hi = rgb.filter(ImageFilter.GaussianBlur(radius=max(2.0, min(w, h) * 0.018)))
        ha = np.asarray(hi, dtype=np.float32)
        src_lum = arr[..., 0] * 0.3 + arr[..., 1] * 0.59 + arr[..., 2] * 0.11
        lift = np.clip((src_lum - 175.0) / 55.0, 0.0, 1.0)[..., None]
        arr = np.clip(arr + ha * lift * bloom, 0, 255)
    if chroma > 0.004:
        shift = max(1, int(round(chroma * w)))
        out = arr.copy()
        out[:, shift:, 0] = arr[:, :-shift, 0]
        out[:, :-shift, 2] = arr[:, shift:, 2]
        arr = out
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx / max(1, w) - 0.5) * 1.05
    dy = (yy / max(1, h) - 0.5)
    vig = 1.0 - 0.16 * np.clip(dx * dx + dy * dy, 0, 1) ** 1.1
    arr *= vig[..., None]
    rng = np.random.default_rng(int(seed) * 1009 + int(t * 30))
    grain = rng.normal(0.0, 4.6, size=arr.shape[:2]).astype(np.float32)
    arr += grain[..., None]
    out = np.clip(arr, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB").convert("RGBA")


def rounded_rect(w: int, h: int, radius: int, fill: tuple[int, int, int, int],
                 outline: tuple[int, int, int, int] | None = None, width: int = 1) -> Image.Image:
    im = Image.new("RGBA", (max(2, w), max(2, h)), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle(
        [0, 0, im.width - 1, im.height - 1], radius=max(0, radius), fill=fill, outline=outline, width=width,
    )
    return im


def _homography(src_quad: np.ndarray, dst_quad: np.ndarray) -> tuple[float, ...]:
    a_mat, b_vec = [], []
    for (u, v), (x, y) in zip(src_quad, dst_quad):
        a_mat.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        a_mat.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        b_vec.extend([u, v])
    coeffs = np.linalg.solve(np.asarray(a_mat, dtype=np.float64), np.asarray(b_vec, dtype=np.float64))
    return tuple(float(c) for c in coeffs)


def paste_quad(dst: Image.Image, src: Image.Image, quad: list[tuple[float, float]],
               opacity: float = 1.0) -> None:
    """Perspective-paste `src` so its corners land on `quad` (tl, tr, br, bl) in `dst`."""
    if opacity <= 0.01 or src.width < 2 or src.height < 2:
        return
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    minx, miny = int(math.floor(min(xs))), int(math.floor(min(ys)))
    maxx, maxy = int(math.ceil(max(xs))), int(math.ceil(max(ys)))
    bw, bh = max(2, maxx - minx), max(2, maxy - miny)
    if bw > dst.width * 3 or bh > dst.height * 3:
        return
    local = [(p[0] - minx, p[1] - miny) for p in quad]
    src_q = np.array([[0, 0], [src.width, 0], [src.width, src.height], [0, src.height]], dtype=np.float64)
    dst_q = np.array(local, dtype=np.float64)
    try:
        coeffs = _homography(src_q, dst_q)
    except np.linalg.LinAlgError:
        return
    warped = src.transform((bw, bh), Image.Transform.PERSPECTIVE, coeffs, Image.BILINEAR)
    poly = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(poly).polygon([(float(x), float(y)) for x, y in local], fill=255)
    wa = warped.split()[-1]
    if opacity < 0.999:
        wa = wa.point(lambda v, o=opacity: int(v * o))
    warped.putalpha(ImageChops.multiply(wa, poly))
    dst.alpha_composite(warped, (minx, miny))


def card_quad(cx: float, cy: float, w: float, h: float, yaw: float = 0.0, pitch: float = 0.0,
              z: float = 1.0, focal: float = 1.35) -> list[tuple[float, float]]:
    """Project a rectangle to screen corners.

    Yaw/pitch are capped at 60 deg. Width scales with cos(yaw) so a card never
    becomes an edge-on slab. A small trapezoid hints at depth; z only scales size.
    """
    max_ang = math.radians(60.0)
    yaw = max(-max_ang, min(max_ang, float(yaw)))
    pitch = max(-max_ang, min(max_ang, float(pitch)))
    z = max(0.85, min(1.45, float(z)))
    focal = max(1.07, min(1.60, float(focal)))
    size = focal / z
    hw = w * 0.5 * math.cos(yaw) * size
    hh = h * 0.5 * math.cos(pitch) * size
    trap = math.sin(yaw) * 0.16
    lift = math.sin(pitch) * h * 0.06 * size
    return [
        (cx - hw * (1.0 + trap), cy - hh + lift),
        (cx + hw * (1.0 - trap), cy - hh - lift),
        (cx + hw * (1.0 - trap), cy + hh - lift),
        (cx - hw * (1.0 + trap), cy + hh + lift),
    ]


def paste_card(dst: Image.Image, src: Image.Image, cx: float, cy: float, scale: float = 1.0,
               yaw: float = 0.0, pitch: float = 0.0, z: float = 1.0, opacity: float = 1.0) -> None:
    w = src.width * scale
    h = src.height * scale
    quad = card_quad(cx, cy, w, h, yaw=yaw, pitch=pitch, z=z)
    paste_quad(dst, src, quad, opacity=opacity)


def directional_ghosts(pos: tuple[float, float], vel: tuple[float, float], n: int = 5) -> list[tuple[float, float, float]]:
    """Return `(x, y, alpha)` ghost samples along velocity for directional motion blur."""
    speed = math.hypot(vel[0], vel[1])
    if speed < 1.4 or n < 2:
        return [(pos[0], pos[1], 1.0)]
    out = []
    for i in range(n):
        u = i / float(n - 1)
        gx = pos[0] - vel[0] * u
        gy = pos[1] - vel[1] * u
        a = (1.0 - u) ** 1.4
        out.append((gx, gy, a))
    s = sum(p[2] for p in out) or 1.0
    return [(x, y, a / s) for x, y, a in out]


def radial_streaks(dst: Image.Image, cx: float, cy: float, strength: float, color: tuple[int, int, int],
                   n: int = 36) -> None:
    if strength <= 0.02:
        return
    overlay = Image.new("RGBA", dst.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)
    w, h = dst.size
    reach = max(w, h) * 0.55 * strength
    a = int(40 + 90 * min(1.0, strength))
    for i in range(n):
        ang = (i / n) * math.pi * 2.0
        x1 = cx + math.cos(ang) * 8
        y1 = cy + math.sin(ang) * 8
        x2 = cx + math.cos(ang) * reach
        y2 = cy + math.sin(ang) * reach
        dr.line([(x1, y1), (x2, y2)], fill=(*color, a), width=max(1, int(2 + 4 * strength)))
    dst.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(radius=2.2)))


def overlay_color(dst: Image.Image, rgb: tuple[int, int, int], alpha: float) -> None:
    if alpha <= 0.01:
        return
    veil = Image.new("RGBA", dst.size, (*rgb, int(max(0, min(255, alpha * 255)))))
    dst.alpha_composite(veil)


def circle_mask(w: int, h: int, cx: float, cy: float, radius: float) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    edge = np.clip((radius + 2.5 - r) / 5.0, 0.0, 1.0)
    a = (edge * 255).astype(np.uint8)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.putalpha(Image.fromarray(a, "L"))
    return im


def luma_std(im: Image.Image) -> float:
    small = im.convert("RGB").resize((160, 90), Image.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    return float(((arr[..., 0] + arr[..., 1] + arr[..., 2]) / 3.0).std())
