"""Render, review, and retry up to 2 rounds on slides with vision mean < 7."""
from __future__ import annotations

from . import client, combine


def review_deck(pngs: list[bytes], layouts: list[str], opener=None) -> dict:
    if not client.configured():
        return {"skipped": True, "reason": "REVIEW_API_KEY unset", "slides": []}
    slides = []
    for i, png in enumerate(pngs):
        lay = layouts[i] if i < len(layouts) else ""
        row = client.review_png(png, i, lay, opener=opener)
        row["layout"] = lay
        row["i"] = i
        slides.append(row)
    means = [s["mean"] for s in slides if s.get("mean") is not None]
    return {
        "skipped": False,
        "slides": slides,
        "mean": round(sum(means) / len(means), 2) if means else None,
        "rounds": 0,
    }


def _weak(vision: dict) -> list[int]:
    return [s["i"] for s in vision.get("slides") or [] if (s.get("mean") is not None and s["mean"] < 7)]


def apply_hints(spec: dict, weak: list[int], vision: dict) -> dict:
    """Deterministic nudge: bump seed so art direction can restack a weak slide."""
    out = dict(spec)
    st = dict(out.get("style") or {})
    seed = st.get("seed", 2)
    st["seed"] = f"{seed}-r{len(weak)}"
    out["style"] = st
    slides = [dict(s) if isinstance(s, dict) else s for s in (out.get("slides") or [])]
    vis = {s["i"]: s for s in vision.get("slides") or []}
    for i in weak:
        if i < len(slides) and isinstance(slides[i], dict):
            issues = vis.get(i, {}).get("issues") or []
            slides[i]["_review_issues"] = [x.get("msg") for x in issues[:6]]
    out["slides"] = slides
    return out


def run(spec: dict, render_fn, png_key: str = "png", max_rounds: int = 2, opener=None) -> tuple[dict, str]:
    """render_fn(spec) -> engine result with report + files['slides/NN.png']."""
    res = render_fn(spec)
    layouts = [s.get("layout", "") for s in (res.get("report") or {}).get("slides") or []]
    n = len(layouts)
    pngs = [res["files"].get(f"slides/{i + 1:02d}.png") or b"" for i in range(n)]
    if not client.configured():
        vision = {"skipped": True, "reason": "REVIEW_API_KEY unset", "slides": []}
        return res, combine.report_md(res["report"], vision)
    vision = review_deck(pngs, layouts, opener=opener)
    vision["rounds"] = 0
    for rnd in range(max_rounds):
        weak = _weak(vision)
        if not weak:
            break
        spec = apply_hints(spec, weak, vision)
        res = render_fn(spec)
        layouts = [s.get("layout", "") for s in (res.get("report") or {}).get("slides") or []]
        pngs = [res["files"].get(f"slides/{i + 1:02d}.png") or b"" for i in range(len(layouts))]
        vision = review_deck(pngs, layouts, opener=opener)
        vision["rounds"] = rnd + 1
    return res, combine.report_md(res["report"], vision)
