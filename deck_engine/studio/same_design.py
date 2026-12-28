"""Small interface for model-designed page variations of a sample.

Exact-same stays the faithful option. This module only writes distinct looks from the sample
and the new content, through a model. #143 (free model-designed pages) can later replace
`design` without changing same_vary or the UI.
"""
from __future__ import annotations

import json
from typing import Callable

from . import same_see as S


class DesignError(ValueError):
    pass


def design(sample: dict, content: dict | None = None, n: int = 3, ask: Callable | None = None) -> list[dict]:
    """n distinct canvas slides. Raises DesignError when the model is missing or fails."""
    n = max(1, min(8, int(n)))
    if ask is None:
        raise DesignError("no model")
    body = S.prompt_of(sample) if sample else ""
    extra = ""
    if content:
        extra = "\nNew content to keep (words and figures of this job, not the sample's old sentences):\n" + json.dumps(content, ensure_ascii=False)[:2500]
    prompt = (
        f"Design {n} DISTINCT finished slides from this sample reading. "
        "Each one is a different composition (title treatment, grouping, density, colour weight, pack). "
        "Do not mirror, flip, or only recolour the same boxes. Do not pick from a named template list. "
        "Keep every word and every chart/table that the content names. JSON only: "
        '{"slides": [{"layout":"canvas","title":"","style_pack":"consult","boxes":[...]}]}\n\n'
        + body + extra
    )
    try:
        from . import jsonfix
        raw = ask(prompt) if _nargs(ask) == 1 else ask(prompt, [])
        obj = jsonfix.json_from(raw if isinstance(raw, str) else json.dumps(raw))
    except DesignError:
        raise
    except Exception as e:
        raise DesignError(str(e)[:200]) from e
    slides = obj.get("slides") if isinstance(obj, dict) else obj
    out = []
    for s in slides or []:
        if not isinstance(s, dict):
            continue
        boxes = s.get("boxes")
        if not isinstance(boxes, list) or not boxes:
            continue
        s.setdefault("layout", "canvas")
        s["pack"] = s.pop("style_pack", None) or (s.get("style") or {}).get("pack") or "consult"
        out.append(s)
    if not out:
        raise DesignError("model returned no usable slides")
    return out[:n]


def _nargs(fn) -> int:
    try:
        return fn.__code__.co_argcount
    except Exception:
        return 1
