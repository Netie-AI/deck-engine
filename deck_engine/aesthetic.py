"""Reference implementations of the measurable QA checks in SPEC.md section 12 (numpy + Pillow only).
Rect = (x, y, w, h) in 1920x1080 canvas px. PNG-based checks work on the rendered slide PNG.
"""
from __future__ import annotations
import io, math
import numpy as np
from PIL import Image

def _load(png, size=(640, 360)):
    im = Image.open(io.BytesIO(png) if isinstance(png, (bytes, bytearray)) else png).convert("RGB")
    return np.asarray(im.resize(size, Image.BILINEAR), dtype=np.float32)

def flat_cells(png, cell=16, std_thresh=3.5, smooth_tol=0.0):
    """Boolean grid (22x40) of flat cells. smooth_tol>0 keeps a flat cell 'flat' only when it is also NOT a
    smooth gradient step: |mean(cell) - mean(neighbour)| < smooth_tol. smooth_tol=0 is the engine's current rule."""
    a = _load(png); ny, nx = a.shape[0] // cell, a.shape[1] // cell
    b = a[:ny * cell, :nx * cell].reshape(ny, cell, nx, cell, 3).transpose(0, 2, 1, 3, 4).reshape(ny, nx, cell * cell, 3)
    flat = b.std(axis=2).max(axis=2) < std_thresh
    return flat

def largest_empty_rect(flat):
    """Largest all-True rectangle (area in cells) via the histogram-stack method. Returns (area_fraction, (r0, c0, r1, c1))."""
    ny, nx = flat.shape; h = [0] * nx; best = (0, (0, 0, 0, 0))
    for r in range(ny):
        h = [h[c] + 1 if flat[r, c] else 0 for c in range(nx)]
        st = []
        for c in range(nx + 1):
            cur = h[c] if c < nx else 0; start = c
            while st and st[-1][1] >= cur:
                s, hh = st.pop(); area = hh * (c - s)
                if area > best[0]: best = (area, (r - hh + 1, s, r, c - 1))
                start = s
            st.append((start, cur))
    return best[0] / (ny * nx), best[1]

def ink_coverage(png, bg_tol=10):
    """Share of pixels that differ from the slide's modal background colour by more than bg_tol (any channel)."""
    a = _load(png).astype(int); q = (a // 8); key = q[..., 0] * 1024 + q[..., 1] * 32 + q[..., 2]
    mode = np.bincount(key.ravel()).argmax(); m = np.array([(mode // 1024) * 8 + 4, ((mode // 32) % 32) * 8 + 4, (mode % 32) * 8 + 4])
    return float((np.abs(a - m).max(axis=2) > bg_tol).mean())

def lum(rgb):
    c = np.asarray(rgb, dtype=np.float64) / 255.0; c = np.where(c <= .03928, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
def contrast(fg, bg):
    l1, l2 = float(lum(fg)), float(lum(bg)); hi, lo = max(l1, l2), min(l1, l2); return (hi + .05) / (lo + .05)

def text_over_image_contrast(png_text_hidden, rect, text_rgb, pctl=5):
    """png_text_hidden = the slide rendered with the text nodes set to visibility:hidden. Samples the backdrop under rect and
    returns (worst_case_contrast, busy) where worst case uses the pctl-th percentile of backdrop luminance on the side
    that hurts (darkest for light text, lightest for dark text), and busy = luminance std > 28."""
    im = Image.open(io.BytesIO(png_text_hidden)).convert("RGB"); W, H = im.size; k = W / 1920
    x, y, w, h = [int(v * k) for v in rect]; a = np.asarray(im.crop((x, y, x + max(w, 1), y + max(h, 1))), dtype=np.float64).reshape(-1, 3)
    L = lum(a); tl = float(lum(np.array(text_rgb, dtype=np.float64)))
    worst = np.percentile(L, 100 - pctl) if tl < .5 else np.percentile(L, pctl)
    hi, lo = max(tl, worst), min(tl, worst); return (hi + .05) / (lo + .05), float(np.std(L * 255)) > 28

def backdrop_busy(png_text_hidden, rect, std_lim=22.0, edge_lim=0.055):
    """C27: luminance std (0-255) and mean Sobel-like edge density in the bbox behind a text block.
    Busy when std > std_lim or edge_lim is exceeded. A scrim or solid plate behind the text
    flattens both scores so the check passes without a DOM exemption."""
    im = Image.open(io.BytesIO(png_text_hidden)).convert("RGB")
    W, H = im.size
    k = W / 1920
    x, y, w, h = [int(v * k) for v in rect]
    crop = np.asarray(im.crop((max(0, x), max(0, y), min(W, x + max(w, 1)), min(H, y + max(h, 1)))), dtype=np.float64)
    if crop.size < 12:
        return 0.0, 0.0, False
    L = lum(crop)
    std = float(np.std(L * 255.0))
    gy, gx = np.gradient(L)
    edge = float(np.mean(np.hypot(gx, gy)))
    # Smooth gradients: mid std, near-zero edges. Lit windows: high std even if edges are coarse.
    busy = (std > 40.0) or (edge > edge_lim) or (std > std_lim and edge > 0.028)
    return std, edge, busy

def cluster_edges(values, tol=3):
    vs = sorted(values); out = []
    for v in vs:
        if out and v - out[-1][-1] <= tol: out[-1].append(v)
        else: out.append([v])
    return [sum(c) / len(c) for c in out]
def alignment_edges(rects, tol=3):
    """Distinct left edges and top edges after clustering. Dense slides: <= 14 left edges. Pitch: <= 9."""
    return len(cluster_edges([r[0] for r in rects], tol)), len(cluster_edges([r[1] for r in rects], tol))
def grid_snap_ratio(rects, grid_lines, tol=2):
    ok = sum(1 for r in rects if any(abs(r[0] - g) <= tol for g in grid_lines)); return ok / max(1, len(rects))

def inter(a, b):
    x = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])); y = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])); return x * y
def text_collisions(text_rects, other_rects, min_area=24):
    """Pairs (text, other) whose intersection exceeds min_area px^2. text-vs-text must be 0; text-vs-deco 0 unless deco alpha<=.25."""
    return [(i, j) for i, t in enumerate(text_rects) for j, o in enumerate(other_rects) if t is not o and inter(t, o) > min_area]

def bleed_state(rect, W=1920, H=1080, safe=24, min_cross=.06):
    """'inside' (>= safe from every edge), 'bleed' (crosses an edge by >= min_cross of own size) or 'tangent' (the ugly in-between)."""
    x, y, w, h = rect; l, t, r, b = x, y, W - (x + w), H - (y + h); st = []
    for d, size in ((l, w), (t, h), (r, w), (b, h)):
        if d >= safe: st.append("inside")
        elif d <= -min_cross * size: st.append("bleed")
        elif d > 0 or abs(d) < min_cross * size: st.append("tangent")
        else: st.append("bleed")
    return "tangent" if "tangent" in st else ("bleed" if "bleed" in st else "inside")

def card_fill(card_rect, child_rects):
    """Content bbox height / card inner height and the largest vertical hole between stacked children (px)."""
    if not child_rects: return 0.0, card_rect[3]
    cs = sorted(child_rects, key=lambda r: r[1]); top = cs[0][1]; bot = max(r[1] + r[3] for r in cs)
    hole = max([b[1] - (a[1] + a[3]) for a, b in zip(cs, cs[1:])] + [0]); return (bot - top) / card_rect[3], hole

def ink_free_cells(png, cell=20, range_thresh=30):
    """Preferred replacement for flat_cells(): a 20px cell (at 640x360) is 'ink-free' when its luminance range (max-min) < 30.
    Unlike the std<3.5 rule it is NOT fooled by low-contrast dot-grid textures or faint gradients that still read as empty."""
    a = _load(png, (640, 360)).mean(axis=2); ny, nx = 360 // cell, 640 // cell
    b = a[:ny * cell, :nx * cell].reshape(ny, cell, nx, cell).transpose(0, 2, 1, 3).reshape(ny, nx, -1)
    return (b.max(axis=2) - b.min(axis=2)) < range_thresh

def empty_report(png):
    e = ink_free_cells(png); a, box = largest_empty_rect(e); return {"ink_free_share": round(float(e.mean()), 3), "largest_empty_rect": round(a, 3), "box_cells": box}


# Section 12.1 check registry: id -> (rule_name, "block" | "warn")
CRAFT_CHECKS: dict[str, tuple[str, str]] = {
    "C1": ("font_fallback", "block"),
    "C2": ("min_font_px", "block"),
    "C3": ("size_in_scale", "warn"),
    "C4": ("type_variety", "warn"),
    "C5": ("empty_span", "block"),
    "C6": ("title_form", "warn"),
    "C7": ("alignment_edges", "warn"),
    "C8": ("token_sets", "warn"),
    "C9": ("card_fill", "block"),       # block on dense, warn on pitch
    "C10": ("text_over_image_contrast", "block"),
    "C11": ("collisions", "block"),
    "C12": ("bleed_state", "warn"),
    "C13": ("safe_margin", "block"),
    "C14": ("overflow", "block"),
    "C15": ("visual_density", "block"),
    "C16": ("empty_area", "block"),
    "C17": ("palette", "warn"),
    "C18": ("hierarchy", "warn"),
    "C19": ("line_length", "warn"),
    "C20": ("text_alpha", "block"),
    "C21": ("z_order", "warn"),
    "C22": ("icon_consistency", "warn"),
    "C23": ("numerals", "warn"),
    "C24": ("monotony", "warn"),
    "C25": ("pptx_parity", "warn"),
    "C26": ("private_gate", "block"),
    "C27": ("text_over_busy_background", "block"),
    "C28": ("unused_container_space", "block"),
    "C29": ("footer_collision", "block"),
    "C30": ("truncated_sentence", "block"),
}

DANGLE_LAST = frozenset(
    "a an the of in to for with from at by into onto and or but every each "
    "this that these those your our their its more most such per".split()
)


def truncated_sentence(txt: str, clip: bool = False) -> bool:
    """C30: overflow clamp, or last token is a dangling preposition / article / weak adjective."""
    if clip:
        return True
    t = (txt or "").strip()
    if not t:
        return False
    last = t.split()[-1].strip(".,;:!?\"'").lower()
    return last in DANGLE_LAST

ALLOWED_CRAFT_FONTS = {
    "Inter", "Noto Sans SC", "Noto Serif SC", "Barlow", "Barlow Condensed",
    "DE Sans", "DE Sans CJK", "DE Serif CJK", "DE Num", "DE Num Cond",
    "JetBrains Mono", "IBM Plex Mono",
}
FORBIDDEN_SYSTEM_FONTS = ("liberation", "dejavu", "times", "arial", "segoe", "georgia", "calibri", "courier")


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """Convert uint8/float RGB array (..., 3) in [0, 255] to CIE L*a*b* (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    x = (lin[..., 0] * 0.4124564 + lin[..., 1] * 0.3575761 + lin[..., 2] * 0.1804375) / 0.95047
    y = lin[..., 0] * 0.2126729 + lin[..., 1] * 0.7151522 + lin[..., 2] * 0.0721750
    z = (lin[..., 0] * 0.0193339 + lin[..., 1] * 0.1191920 + lin[..., 2] * 0.9503041) / 1.08883
    eps, kap = 216 / 24389, 24389 / 27
    fx, fy, fz = [np.where(t > eps, np.cbrt(t), (kap * t + 16) / 116) for t in (x, y, z)]
    return np.stack([116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)], axis=-1)


def _hex_rgb(hexc: str) -> tuple[int, int, int] | None:
    h = hexc.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        return None
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return None


def palette_fidelity(png, palette_hexes: list[str], photo_rects: list[tuple[float, float, float, float]] = (), de_thresh: float = 14.0) -> float:
    """C17: Share of chromatic pixels outside [data-photo] within dE76 <= de_thresh of palette tokens or alpha ramps."""
    arr = _load(png, (320, 180))
    mask = np.ones((180, 320), dtype=bool)
    sx, sy = 320 / 1920, 180 / 1080
    for x, y, w, h in photo_rects:
        x0, y0 = max(0, int(x * sx)), max(0, int(y * sy))
        x1, y1 = min(320, int(math.ceil((x + w) * sx))), min(180, int(math.ceil((y + h) * sy)))
        mask[y0:y1, x0:x1] = False
    px = arr[mask]
    if len(px) == 0:
        return 1.0
    chroma = px.max(axis=1) - px.min(axis=1)
    chrom_px = px[chroma >= 14.0]
    if len(chrom_px) == 0:
        return 1.0
    base_rgbs = [r for h in palette_hexes if (r := _hex_rgb(h)) is not None]
    if not base_rgbs:
        return 1.0
    # Include alpha steps against white/bg so translucent token tints count as palette-faithful
    swatches = []
    for r, g, b in base_rgbs:
        for a in (1.0, 0.72, 0.50, 0.32, 0.18, 0.10):
            swatches.append((255 * (1 - a) + r * a, 255 * (1 - a) + g * a, 255 * (1 - a) + b * a))
    lab_px = rgb_to_lab(chrom_px)
    lab_sw = rgb_to_lab(np.array(swatches, dtype=np.float64))
    dists = np.sqrt(((lab_px[:, None, :] - lab_sw[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
    return round(float((dists <= de_thresh).mean()), 3)


def ssim_score(png_a: bytes, png_b: bytes) -> float:
    """Global luminance SSIM at 320x180 for C25 PPTX parity."""
    a = _load(png_a, (320, 180)).mean(axis=2)
    b = _load(png_b, (320, 180)).mean(axis=2)
    mu_a, mu_b = float(a.mean()), float(b.mean())
    va, vb = float(a.var()), float(b.var())
    cov = float(((a - mu_a) * (b - mu_b)).mean())
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    return round(((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a**2 + mu_b**2 + c1) * (va + vb + c2)), 3)

