"""Look distance: how different two renders of the same story look, from the slide PNGs alone (no model).

    sig = look.deck_signature(folder_of_pngs)            # one signature per slide
    d = look.distance(sig_a, sig_b)                      # 0 identical .. about 1 nothing in common
    look.matrix({"a": sig_a, "b": sig_b})                # pairwise

A slide signature has three parts, all read from pixels:
- layout: an ink map of 16x9 cells (how much of each cell differs from the slide's background), so a
  moved column, a swapped side or a different cover composition shows;
- colour: the background and the mean colour of a 4x3 grid, so a different pack or accent shows;
- hash: a 128 bit difference hash of the grey picture (edges and big shapes), so a different type
  treatment or card style shows.
Slide distance = 0.45 layout + 0.30 colour + 0.25 hash. Deck distance is the mean over slides, matched by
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
W_LAYOUT, W_COLOUR, W_HASH = 0.45, 0.30, 0.25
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
            "tiles": np.round(tiles, 3).tolist(), "hash": "".join("1" if b else "0" for b in bits)}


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
    return round(W_LAYOUT * layout + W_COLOUR * colour + W_HASH * hsh, 4)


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
