"""Several distinct looks from one sample. Exact-same stays the faithful option.

Variations are written from the sample's own structure (a model when one is there, else
seeded composition of that structure). They are never picked from a fixed list of layouts.
Each one must pass same_fidelity.quality.
"""
from __future__ import annotations

import copy
import io
import json
import random
from typing import Callable

from . import same_fidelity as F
from . import same_see as S

N = 3
PASS = 55


def specs(struct: dict, n: int = N, ask: Callable | None = None, seed: int = 1) -> list[dict]:
    """n canvas slides derived from one page structure. Distinct. Not a catalog."""
    n = max(1, min(8, int(n)))
    if ask is not None:
        got = _from_model(struct, n, ask)
        if len(got) >= 2:
            return got[:n]
    return [_from_seed(struct, seed + i) for i in range(n)]


def make(struct: dict, n: int = N, ask: Callable | None = None, seed: int = 1, render=None) -> list[dict]:
    """Build each variation, score its look, drop ones that fail the quality gate."""
    out = []
    for i, slide in enumerate(specs(struct, n, ask, seed)):
        spec = {"kind": "deck", "meta": {"title": slide.get("title") or f"variation {i + 1}", "lang": "zh"},
                "style": {"pack": slide.pop("pack", None) or "consult"}, "slides": [slide]}
        row = {"i": i + 1, "spec": spec, "quality": None, "ok": False}
        if render is None:
            png = _paint(struct, slide)
            row["quality"] = F.quality(png, S.page(png))
            row["ok"] = row["quality"]["ok"]
            row["png"] = png
            out.append(row)
            continue
        try:
            res = render(spec)
            png = res["files"]["slides/01.png"]
            row["quality"] = F.quality(png)
            row["ok"] = row["quality"]["ok"]
            row["png"] = png
            row["pptx"] = res["files"].get("deck.pptx")
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        out.append(row)
    kept = [r for r in out if r.get("ok")]
    return kept or out[:1]


def _from_model(struct: dict, n: int, ask: Callable) -> list[dict]:
    prompt = (
        f"Write {n} DISTINCT canvas slides from this local reading of a sample. "
        "Each one must look finished and different from the others (title treatment, grouping, density, colour weight). "
        "Do not copy a named template. Keep every word and every chart. JSON only: "
        '{"slides": [{"layout":"canvas","title":"","style_pack":"consult","boxes":[...]}]}\n\n'
        + S.prompt_of(struct)
    )
    try:
        from . import jsonfix
        raw = ask(prompt) if _nargs(ask) == 1 else ask(prompt, [])
        obj = jsonfix.json_from(raw if isinstance(raw, str) else json.dumps(raw))
        slides = obj.get("slides") if isinstance(obj, dict) else obj
        out = []
        for s in slides or []:
            if isinstance(s, dict) and (s.get("boxes") or s.get("layout") == "canvas"):
                s.setdefault("layout", "canvas")
                s["pack"] = s.pop("style_pack", None) or (s.get("style") or {}).get("pack") or "consult"
                out.append(s)
        return out
    except Exception:
        return []


def _from_seed(struct: dict, seed: int) -> dict:
    """A distinct composition of THIS page's boxes. Seed changes grouping, colour weight and title size."""
    r = random.Random(seed)
    boxes = copy.deepcopy(S.to_boxes(struct))
    pal = [p["hex"] for p in (struct.get("palette") or [])] or ["#1F4E79", "#C00000", "#F5F5F5"]
    accent = pal[min(len(pal) - 1, seed % max(1, len(pal)))]
    title_scale = (1.15, 0.92, 1.35, 1.0)[seed % 4]
    flip = seed % 2 == 1
    dense = seed % 3 == 0
    for b in boxes:
        if flip and "x" in b:
            b["x"] = round(max(0.0, min(1.0, 1.0 - b["x"] - b.get("w", 0))), 4)
        if b.get("role") == "title" and b.get("size"):
            b["size"] = round(min(400, max(18, float(b["size"]) * title_scale)), 1)
        if b.get("shape") and isinstance(b["shape"], dict) and r.random() < 0.5:
            b["shape"]["fill"] = accent if _dark(accent) else pal[0]
        if dense and b.get("h"):
            b["h"] = round(max(0.04, b["h"] * 0.92), 4)
        if b.get("text") and not b.get("color"):
            b["color"] = "#FFFFFF" if _dark(accent) and b.get("role") == "title" else "#222222"
    packs = ("consult", "hw-report", "editorial", "research", "cinematic-blue")
    return {"layout": "canvas", "title": next((t.get("text") for t in struct.get("texts") or [] if t.get("text")), "page"),
            "original": True, "pack": packs[seed % len(packs)], "boxes": boxes}


def _paint(struct: dict, slide: dict) -> bytes:
    """A still of the boxes, for tests that must not boot Chrome. Not the engine render."""
    from PIL import Image, ImageDraw
    W, H = 960, 540
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    pal = [p["hex"] for p in (struct.get("palette") or [])]
    if pal:
        d.rectangle([0, 0, W, int(H * 0.12)], fill=_rgb(pal[0]))
    for b in slide.get("boxes") or []:
        x, y, w, h = int(b.get("x", 0) * W), int(b.get("y", 0) * H), int(b.get("w", 0.1) * W), int(b.get("h", 0.08) * H)
        fill = None
        if isinstance(b.get("shape"), dict):
            fill = _rgb(b["shape"].get("fill") or "#EEEEEE")
        elif b.get("chart"):
            fill = (31, 78, 121)
        elif b.get("table"):
            fill = (217, 226, 243)
        if fill:
            d.rectangle([x, y, x + max(2, w), y + max(2, h)], fill=fill)
        if b.get("text"):
            d.text((x + 4, y + 2), str(b["text"])[:48], fill=_rgb(b.get("color") or "#222222"))
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue()


def _rgb(h: str) -> tuple[int, int, int]:
    h = str(h or "222222").lstrip("#")
    if len(h) != 6:
        return (34, 34, 34)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _dark(h: str) -> bool:
    r, g, b = _rgb(h)
    return (r * 299 + g * 587 + b * 114) / 1000 < 140


def _nargs(fn) -> int:
    try:
        return fn.__code__.co_argcount
    except Exception:
        return 1
