"""Several distinct looks from one sample. Exact-same stays the faithful option.

Variations are designed by a model from the sample and the new content, then rendered by the
engine. They are never picked from a fixed list, never a mirror flip or a recolour. Each one
must pass same_fidelity.quality. Failing variations are dropped, not returned as if they passed.
"""
from __future__ import annotations

import copy
from typing import Callable

from . import same_design as D
from . import same_fidelity as F

N = 3


def specs(struct: dict, n: int = N, ask: Callable | None = None, content: dict | None = None) -> list[dict]:
    """n canvas slides designed from this sample. Empty when the designer returns nothing."""
    return D.design(struct, content, n, ask)


def make(struct: dict, n: int = N, ask: Callable | None = None, render=None,
         content: dict | None = None) -> list[dict]:
    """Design, engine-render, quality-gate. Only passing rows are returned."""
    slides = specs(struct, n, ask, content)
    if not slides:
        return []
    out = []
    for i, slide in enumerate(slides):
        spec = {"kind": "deck", "meta": {"title": slide.get("title") or f"variation {i + 1}", "lang": "zh"},
                "style": {"pack": slide.pop("pack", None) or "consult"}, "slides": [slide]}
        row = {"i": i + 1, "spec": spec, "quality": None, "ok": False}
        if render is None:
            row["error"] = "no engine render"
            continue
        try:
            res = render(spec)
            files = res.get("files") if isinstance(res, dict) else {}
            png = files.get("slides/01.png")
            pptx = files.get("deck.pptx")
            row["quality"] = F.quality(png, spec=spec)
            row["ok"] = bool(row["quality"].get("ok"))
            if png:
                row["png"] = png
            if pptx:
                row["pptx"] = pptx
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:160]}"
            row["quality"] = {"ok": False, "fails": ["render"], "score": 0}
        if row.get("ok"):
            out.append(row)
    return out


def pick(rows: list[dict], i: int) -> dict | None:
    """The chosen variation, 1-based, only if it passed."""
    for r in rows:
        if r.get("i") == i and r.get("ok"):
            return r
    return None
