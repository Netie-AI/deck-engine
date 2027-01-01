"""Look distance: how different two renders of the same story look, from the slide PNGs alone (no model).

    sig = look.deck_signature(folder_of_pngs)            # one signature per slide
    d = look.distance(sig_a, sig_b)                      # 0 identical .. about 1 nothing in common
    look.matrix({"a": sig_a, "b": sig_b})                # pairwise

A slide signature has four parts, all read from pixels:
- struct: the page skeleton, colour blind. A 16x9 grid where each cell is used or empty, plus the background class (light, dark, image). Two decks with the same
  skeleton in other colours give the same struct, so this is what says "one template" when a person would;
- layout: an ink map of 16x9 cells (how much of each cell differs from the slide's background), so a
  moved column, a swapped side or a different cover composition shows;
- colour: the background and the mean colour of a 4x3 grid, so a different pack or accent shows;
- hash: a 128 bit difference hash of the grey picture (edges and big shapes), so a different type
  treatment or card style shows;
- soft: the share of neighbour luminance steps that are a gradient, not a hard edge. A photo sky
  and a staircase can occupy the same cells; the photo is soft, the stairs are hard.
Slide distance = 0.80 struct + 0.08 background class + 0.03 layout + 0.03 colour + 0.06 soft
(the grey hash is kept in the signature but no longer counts: it moved with colour and made recoloured
copies look varied). Deck distance is the mean over slides, matched by
position (the cover to the cover, the last page to the last page), so decks of different length compare.
Two renders of one deck give 0.0; two packs on one story give clearly more than two seeds of one pack.
Numbers only: nothing here keeps a word or a picture.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

GX, GY = 16, 9
W_STRUCT, W_BG, W_LAYOUT, W_COLOUR, W_HASH, W_SOFT = 0.80, 0.08, 0.03, 0.03, 0.0, 0.06
# Distances below this say "the same look" (seeds of one deck that differ only in a swapped side land under it).
SAME = 0.08
# Distances above this say "clearly different looks" (a different pack and composition family).
CLEAR = 0.20


def _natural(p: Path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p.name)]


def slide_signature(png) -> dict:
    """The signature of one slide picture (a path or a PIL image)."""
    im = png if isinstance(png, Image.Image) else Image.open(png)
    im = im.convert("RGB")
    small = np.asarray(im.resize((GX * 4, GY * 4), Image.BOX), dtype=np.float64) / 255      # 64 x 36
    edge = np.concatenate([small[0], small[-1], small[:, 0], small[:, -1]])
    bg = np.median(edge, axis=0)
    dev = np.sqrt(((small - bg) ** 2).sum(axis=2)) / np.sqrt(3)
    ink = (dev > 0.06).astype(np.float64)
    layout = ink.reshape(GY, 4, GX, 4).mean(axis=(1, 3))                                 # 9 x 16
    tiles = small.reshape(3, 12, 4, 16, 3).mean(axis=(1, 3))                            # 3 x 4 x 3 colours
    grey = np.asarray(im.convert("L").resize((17, 9), Image.BOX), dtype=np.float64)
    bits = (grey[:, 1:] > grey[:, :-1]).ravel()                                           # 128 bits
    return {"layout": np.round(layout, 3).tolist(), "bg": np.round(bg, 3).tolist(),
            "tiles": np.round(tiles, 3).tolist(), "hash": "".join("1" if b else "0" for b in bits),
            "soft": round(_soft(im), 4),
            **_structure(im)}


def _soft(im: Image.Image) -> float:
    """Share of neighbour steps that are a gradient (photo, wash) rather than a hard edge (bars, cards)."""
    a = np.asarray(im.convert("RGB").resize((192, 108), Image.BOX), dtype=np.float64) / 255
    lum = a @ np.array([0.299, 0.587, 0.114])
    dx, dy = np.abs(np.diff(lum, axis=1)), np.abs(np.diff(lum, axis=0))
    soft = ((dx > 0.015) & (dx <= 0.12)).mean() + ((dy > 0.015) & (dy <= 0.12)).mean()
    return float(soft / 2)


def _structure(im: Image.Image) -> dict:
    """Colour blind skeleton: per 16x9 cell used or empty (a tint, a fill, text and a chart mark all count; how strong the colour is does not), and the background class."""
    a = np.asarray(im.resize((GX * 8, GY * 8), Image.BOX), dtype=np.float64) / 255                # 128 x 72
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    bg = np.median(edge, axis=0)
    lum = float(bg @ np.array([0.299, 0.587, 0.114]))
    busy = float(np.median(np.abs(np.diff(edge, axis=0))))      # a photo or gradient edge changes pixel to pixel; a flat band does not
    kind = "image" if busy > 0.006 else "dark" if lum < 0.35 else "light"
    dev = np.sqrt(((a - bg) ** 2).sum(axis=2)) / np.sqrt(3)
    dev = dev / max(float(np.percentile(dev, 99)), 0.05)          # contrast free: a pale tint and a strong fill are both "a fill"
    cells = dev.reshape(GY, 8, GX, 8).transpose(0, 2, 1, 3).reshape(GY, GX, 64)
    mean, std = cells.mean(axis=2), cells.std(axis=2)
    grid = np.zeros((GY, GX), dtype=int)
    grid[(mean > 0.04) | (std > 0.03)] = 1
    return {"struct": grid.ravel().tolist(), "bgkind": kind}


def structure_distance(a: dict, b: dict) -> float:
    """0 same skeleton .. 1 nothing shared, over the cells either page uses (an empty cell on both counts for nothing)."""
    ga, gb = np.asarray(a["struct"]), np.asarray(b["struct"])
    used = (ga > 0) | (gb > 0)
    if not used.any():
        return 0.0
    diff = np.where(ga == gb, 0.0, np.where((ga == 0) | (gb == 0), 1.0, 0.5))
    return min(1.0, 1.4 * float(diff[used].sum() / used.sum()))        # dense pages share many cells, so spread the scale


def slide_distance(a: dict, b: dict) -> float:
    la, lb = np.asarray(a["layout"]), np.asarray(b["layout"])
    layout = float(np.abs(la - lb).mean() / max(0.25, (la.mean() + lb.mean()) / 2 * 0.5 + 0.1))
    layout = min(1.0, layout)
    ca = np.concatenate([np.asarray(a["tiles"]).reshape(-1, 3), np.asarray(a["bg"]).reshape(1, 3)])
    cb = np.concatenate([np.asarray(b["tiles"]).reshape(-1, 3), np.asarray(b["bg"]).reshape(1, 3)])
    colour = min(1.0, float(np.sqrt(((ca - cb) ** 2).sum(axis=1)).mean() / np.sqrt(3) * 2.2))
    ha, hb = a["hash"], b["hash"]
    hsh = sum(x != y for x, y in zip(ha, hb)) / max(1, len(ha))
    hsh = min(1.0, hsh * 2)                                 # two unrelated pictures sit near 0.5, so scale to 0..1
    st = structure_distance(a, b) if "struct" in a and "struct" in b else layout
    bgk = 0.0 if a.get("bgkind", "light") == b.get("bgkind", "light") else 1.0
    soft = abs(float(a.get("soft", 0.0)) - float(b.get("soft", 0.0)))
    return round(W_STRUCT * st + W_BG * bgk + W_LAYOUT * layout + W_COLOUR * colour + W_HASH * hsh + W_SOFT * min(1.0, soft / 0.06), 4)


def deck_signature(src) -> list[dict]:
    """Signatures of every slide PNG in a folder (slides/NN.png, or NN.png beside it), in page order."""
    src = Path(src)
    for d in (src / "slides", src / "pages", src):
        files = sorted([p for p in d.glob("*.png") if re.fullmatch(r"\d+", p.stem)], key=_natural) if d.is_dir() else []
        if files:
            return [slide_signature(p) for p in files]
    return []


def _match(n: int, m: int) -> list[tuple[int, int]]:
    """Pairs (i, j) of slide positions: every page of the shorter deck against the page at the same relative position."""
    k = min(n, m)
    if k == 0:
        return []
    if k == 1:
        return [(0, 0)]
    return [(round(t * (n - 1) / (k - 1)), round(t * (m - 1) / (k - 1))) for t in range(k)]


def distance(a: list[dict], b: list[dict]) -> float | None:
    """Look distance of two decks (None when either has no slides)."""
    pairs = _match(len(a), len(b))
    if not pairs:
        return None
    return round(sum(slide_distance(a[i], b[j]) for i, j in pairs) / len(pairs), 4)


def matrix(sigs: dict[str, list[dict]]) -> dict:
    """Pairwise distances: {"names": [...], "d": {"a|b": value}, "mean": {name: mean distance to the others}, "min": the closest pair}."""
    names = list(sigs)
    d, per = {}, {n: [] for n in names}
    for x in range(len(names)):
        for y in range(x + 1, len(names)):
            v = distance(sigs[names[x]], sigs[names[y]])
            if v is None:
                continue
            d[f"{names[x]}|{names[y]}"] = v
            per[names[x]].append(v)
            per[names[y]].append(v)
    mean = {n: round(sum(v) / len(v), 4) for n, v in per.items() if v}
    closest = min(d.items(), key=lambda kv: kv[1]) if d else None
    return {"names": names, "d": d, "mean": mean, "closest": {"pair": closest[0], "d": closest[1]} if closest else None}


def verdict(v: float | None) -> str:
    if v is None:
        return "n/a"
    return "same look" if v < SAME else "clearly different" if v >= CLEAR else "similar"


def table(m: dict) -> str:
    """Markdown matrix of a matrix() result."""
    names = m["names"]
    lines = ["| | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for a in names:
        row = []
        for b in names:
            if a == b:
                row.append("-")
            else:
                v = m["d"].get(f"{a}|{b}", m["d"].get(f"{b}|{a}"))
                row.append("n/a" if v is None else f"{v:.2f}")
        lines.append(f"| {a} | " + " | ".join(row) + " |")
    return "\n".join(lines)


def save(path, obj) -> None:
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")
