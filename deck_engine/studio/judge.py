"""After a deck is drawn, a vision model scores each page. A weak page is redesigned by the model
using that feedback, then re-judged; the better result is kept.

Offline: Ascend uses its own vision (qwen3.8-27b). Gemini is an optional extra on the shim lane
(GEMINI_API_KEY), never for company content. No vision model: skip, the deck stands.
One vision miss skips that page and continues with the rest of the deck.
"""
from __future__ import annotations

import base64
import copy
import os
import time

from . import jsonfix, provider

WEAK = 60          # at or below this, the page is redesigned
PROMPT = """Score this slide of a work presentation. Look at the JPEG.
JSON only: {"score": 0-100, "why": "one short line", "weak": ["empty area"|"overlap"|"tiny type"|"clutter"|"off-slide"|"unreadable chart"]}
A good dense page is 80 or more. Empty third, colliding boxes, type under 14 px, or a chart you cannot read: 60 or less."""


def available() -> bool:
    return provider.vision_target() is not None


def _jpeg(blob: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(blob).decode()


def score(blob: bytes) -> dict:
    """{"score": int, "why": str, "weak": [str]}. On a vision miss, score is None (skip this page)."""
    tgt = provider.vision_target()
    if not tgt:
        return {"score": None, "why": "no vision model", "weak": [], "skip": True}
    try:
        text, usage = provider.see_at(tgt, PROMPT, [_jpeg(blob)], max_tokens=400)
        got = jsonfix.json_from(text)
    except Exception as e:          # noqa: BLE001  (a miss skips this page; the rest of the deck still runs)
        return {"score": None, "why": f"{type(e).__name__}: {str(e)[:120]}", "weak": [], "skip": True,
                "status": getattr(e, "status", None)}
    n = got.get("score")
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = None
    weak = [str(x) for x in (got.get("weak") or []) if str(x).strip()][:6]
    return {"score": n, "why": str(got.get("why") or "")[:160], "weak": weak, "skip": False,
            "model": usage.get("model"), "provider": usage.get("provider")}


def review(pages: list[dict], shots: dict[int, bytes], log=lambda t: None, ask=None, tongue: str = "English",
           source: str = "", seed: int = 0, style: dict | None = None) -> dict:
    """shots: 0-based page index -> JPEG of content slides. Redesigns weak ones in place via compose."""
    if os.environ.get("DECK_STUDIO_JUDGE", "1") == "0" or not available():
        return {"ran": False, "pages": [], "redesign": []}
    log("看图检查版面")
    from . import pagewise
    rows, redo, rate = [], [], False
    wait = float(os.environ.get("DECK_STUDIO_JUDGE_BACKOFF") or 2)

    def limited(one: dict) -> bool:
        return bool(one.get("skip") and (one.get("status") == 429 or "429" in str(one.get("why") or "")))

    for i, pg in enumerate(pages):
        blob = shots.get(i)
        if not blob:
            continue
        if rate:
            rows.append({"i": i, "score": None, "why": "skipped: vision rate limit (429)", "weak": [], "skip": True})
            continue
        one = score(blob)
        if limited(one):
            time.sleep(max(0.0, wait))
            one = score(blob)
            if limited(one):
                rate = True
        rows.append({"i": i, **one})
        if one.get("skip"):
            continue
        if one.get("score") is not None and one["score"] <= WEAK:
            redo.append((i, one))
    for i, one in redo:
        if not ask:
            continue
        hint = (f"Vision score {one['score']}: {one['why']}. Faults: {', '.join(one['weak']) or 'weak'}. "
                "Invent a new layout. Keep every word and figure.")
        was = copy.deepcopy(pages[i].get("own"))
        why = f"Vision score {one['score']}: {one['why']}. Faults: {', '.join(one['weak']) or 'weak'}."
        pages[i]["_judge_was"] = was
        pages[i]["_judge_old"] = one["score"]
        pages[i]["_judge_why"] = why
        pages[i] = pagewise.compose(pages[i], ask, tongue, hint, i, seed=seed + 80 + i, variant=80 + i,
                                    source=source, style=style)
        pages[i]["_judge_was"] = was
        pages[i]["_judge_old"] = one["score"]
        pages[i]["_judge_why"] = why
        log(f"第 {i + 1} 页重排")
    ran = bool(rows) and not all(r.get("skip") for r in rows)
    return {"ran": ran, "pages": rows, "redesign": [i for i, _ in redo], "skip": "429" if rate else None}
