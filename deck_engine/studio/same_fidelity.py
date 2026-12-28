"""How close a rebuild is to the sample, and whether a variation looks good.

Both scores are local and deterministic (pixels + the structure from same_see). A vision
model, when present, names leftover differences for a repair round. Without one the
visual *model* check is skipped; this score still runs.
"""
from __future__ import annotations

import io
from typing import Callable

from PIL import Image

from . import same_see as S


def score(sample_png: bytes, render_png: bytes, sample: dict | None = None, render: dict | None = None) -> dict:
    """0 to 100. Identical pictures sit at 100. `parts` always named so a report can show them."""
    from .. import learn as L
    a = Image.open(io.BytesIO(sample_png)).convert("RGB")
    b = Image.open(io.BytesIO(render_png)).convert("RGB")
    if a.size != b.size:
        b = b.resize(a.size, Image.LANCZOS)
    look = L.compare(L.measure(a), L.measure(b))
    sample = sample if sample is not None else S.page(sample_png)
    render = render if render is not None else S.page(render_png, sample.get("size") and tuple(sample["size"]))
    geom = _geom(sample, render)
    pal = _palette(sample, render)
    total = round(0.55 * look["score"] + 0.30 * geom + 0.15 * pal, 1)
    return {
        "score": total,
        "parts": {"look": look["score"], "geometry": round(geom, 1), "palette": round(pal, 1), **look.get("parts", {})},
        "differences": list(look.get("differences") or []) + _geom_diff(sample, render),
        "vision": "local",
    }


def quality(png: bytes, struct: dict | None = None) -> dict:
    """Whether a variation looks like a finished slide: contrast, alignment, room, in-frame. Not a match to the sample."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    struct = struct if struct is not None else S.page(png)
    W, H = struct.get("size") or im.size
    parts = {}
    # contrast: body ink against the page
    pal = struct.get("palette") or []
    parts["contrast"] = 100.0 if len(pal) >= 2 and _hex_dist(pal[0]["hex"], pal[-1]["hex"]) >= 40 else 55.0 if pal else 40.0
    a = struct.get("align") or {}
    parts["align"] = 90.0 if a.get("cols", 1) >= 1 and a.get("gap", 0) >= 0 else 50.0
    boxes = [t["box"] for t in struct.get("texts") or []] + [c["box"] for c in struct.get("charts") or []]
    inside = 0
    for b in boxes:
        if -2 <= b[0] and b[2] <= W + 2 and -2 <= b[1] and b[3] <= H + 2:
            inside += 1
    parts["frame"] = 100.0 * inside / max(1, len(boxes)) if boxes else 80.0
    ink = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
    share = ink / max(1.0, W * H)
    parts["room"] = 100.0 if 0.04 <= share <= 0.72 else 60.0 if share else 40.0
    total = round(sum(parts.values()) / len(parts), 1)
    return {"score": total, "parts": {k: round(v, 1) for k, v in parts.items()}, "ok": total >= 55}


def skipped(why: str = "no vision model") -> dict:
    return {"score": None, "parts": {}, "differences": [], "vision": "skipped", "why": why}


def repair_notes(fid: dict, most: int = 10) -> list[str]:
    """Lines a vision model (or the writer) gets back: what still differs."""
    out = [f"similarity to the sample is {fid['score']} of 100"]
    for d in (fid.get("differences") or [])[:most]:
        out.append(str(d))
    return out


def compare_pages(sample_pngs: list[bytes], render_pngs: list[bytes]) -> dict:
    """One number for a whole deck: mean of per-page scores, plus the worst page."""
    n = min(len(sample_pngs), len(render_pngs))
    if n == 0:
        return {"score": 0.0, "pages": [], "worst": None}
    pages = [score(sample_pngs[i], render_pngs[i]) for i in range(n)]
    scores = [p["score"] for p in pages]
    worst = min(range(n), key=lambda i: scores[i])
    extra = abs(len(sample_pngs) - len(render_pngs))
    mean = sum(scores) / n
    if extra:
        mean *= n / (n + extra)
    return {"score": round(mean, 1), "pages": [{"n": i + 1, "score": p["score"], "parts": p["parts"]} for i, p in enumerate(pages)],
            "worst": worst + 1, "n": n, "vision": "local"}


def judge(sample_png: bytes, render_png: bytes, see: Callable | None) -> dict:
    """Local score always. A vision model names leftover gaps. Without one, `vision` is skipped."""
    fid = score(sample_png, render_png)
    if see is None:
        return {**fid, "vision": "skipped", "why": "no vision model", "notes": repair_notes(fid)}
    try:
        from . import jsonfix
        prompt = (
            "Two pictures of the same slide: the sample, then the rebuild. "
            "List only visible differences of layout, colour, type, charts or tables. "
            "JSON only: {\"gaps\": [\"one short line\"]}. Empty list when they match."
        )
        raw = see(prompt, [sample_png, render_png])
        gaps = jsonfix.json_from(raw).get("gaps") or []
        fid["notes"] = [str(g)[:200] for g in gaps if str(g).strip()][:12]
        fid["vision"] = "model"
        return fid
    except Exception as e:
        fid["vision"] = "skipped"
        fid["why"] = f"vision model failed: {type(e).__name__}"
        fid["notes"] = repair_notes(fid)
        return fid


# ------------------------------------------------------------------ parts

def _geom(a: dict, b: dict) -> float:
    """Place-overlap of like things: titles, charts, tables, regions."""
    scores = [_set_iou(a.get("charts"), b.get("charts")),
              _set_iou(a.get("tables"), b.get("tables")),
              _set_iou(a.get("regions"), b.get("regions")),
              _text_place(a.get("texts") or [], b.get("texts") or [])]
    got = [s for s in scores if s is not None]
    return 100.0 * (sum(got) / len(got) if got else 0.7)


def _set_iou(a, b) -> float | None:
    a, b = a or [], b or []
    if not a and not b:
        return None
    if not a or not b:
        return 0.0
    used = set()
    hit = 0.0
    for x in a:
        best, j = 0.0, -1
        for i, y in enumerate(b):
            if i in used:
                continue
            v = S._over(x["box"], y["box"])
            if v > best:
                best, j = v, i
        if j >= 0:
            used.add(j)
            hit += best
    return hit / max(len(a), len(b))


def _text_place(a: list, b: list) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    used, hit = set(), 0.0
    for x in a:
        t = (x.get("text") or "").strip()[:40]
        best = 0.0
        for i, y in enumerate(b):
            if i in used:
                continue
            if t and t == (y.get("text") or "").strip()[:40]:
                best = max(best, 0.5 + 0.5 * S._over(x["box"], y["box"]))
                used.add(i)
                break
            best = max(best, S._over(x["box"], y["box"]) * 0.4)
        hit += best
    return hit / max(len(a), len(b))


def _palette(a: dict, b: dict) -> float:
    pa = [p["hex"] for p in (a.get("palette") or [])[:5]]
    pb = [p["hex"] for p in (b.get("palette") or [])[:5]]
    if not pa and not pb:
        return 100.0
    if not pa or not pb:
        return 40.0
    d = []
    for x in pa:
        d.append(min(_hex_dist(x, y) for y in pb))
    mean = sum(d) / len(d)
    return max(0.0, 100.0 * math_exp(-mean / 45))


def math_exp(x: float) -> float:
    import math
    return math.exp(x)


def _hex_dist(a: str, b: str) -> float:
    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    try:
        x, y = rgb(a), rgb(b)
    except ValueError:
        return 80.0
    return ((x[0] - y[0]) ** 2 + (x[1] - y[1]) ** 2 + (x[2] - y[2]) ** 2) ** 0.5


def _geom_diff(a: dict, b: dict) -> list[str]:
    out = []
    if len(a.get("charts") or []) != len(b.get("charts") or []):
        out.append(f"charts {len(a.get('charts') or [])} vs {len(b.get('charts') or [])}")
    if len(a.get("tables") or []) != len(b.get("tables") or []):
        out.append(f"tables {len(a.get('tables') or [])} vs {len(b.get('tables') or [])}")
    return out
