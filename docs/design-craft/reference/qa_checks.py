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
