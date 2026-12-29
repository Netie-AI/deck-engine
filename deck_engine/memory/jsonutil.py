"""JSON from a model reply: fences, think blocks, trailing commas. Broken JSON is never guessed into facts."""
from __future__ import annotations

import json
import re

THINK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.S | re.I)
CLOSE = re.compile(r"</think(?:ing)?>", re.I)
FENCE = re.compile(r"^```[a-zA-Z0-9_-]*\s*|\s*```$")
TRAIL = re.compile(r",(\s*[}\]])")
_DEC = json.JSONDecoder()


class JsonError(ValueError):
    pass


def strip(text: str) -> str:
    t = THINK.sub("", text or "")
    m = None
    for m in CLOSE.finditer(t):
        pass
    if m:
        t = t[m.end():]
    return FENCE.sub("", t.strip()).strip()


def loads(text: str) -> dict:
    """The largest JSON object in the reply. Raises JsonError when there is none."""
    t = strip(text)
    if not t:
        raise JsonError("empty reply")
    try:
        got = json.loads(t)
        if isinstance(got, dict):
            return got
    except json.JSONDecodeError:
        pass
    repaired = TRAIL.sub(r"\1", t)
    try:
        got = json.loads(repaired)
        if isinstance(got, dict):
            return got
    except json.JSONDecodeError:
        pass
    best, i = None, 0
    while True:
        a = t.find("{", i)
        if a < 0:
            break
        try:
            obj, end = _DEC.raw_decode(t, a)
        except json.JSONDecodeError:
            i = a + 1
            continue
        if isinstance(obj, dict) and (best is None or end - a > best[0]):
            best = (end - a, obj)
        i = a + 1
    if best:
        return best[1]
    raise JsonError("the reply is not a JSON object")


def notes_of(got: dict) -> list[dict]:
    rows = got.get("notes") if isinstance(got, dict) else None
    if not isinstance(rows, list):
        raise JsonError("JSON has no notes list")
    out = []
    for x in rows:
        if isinstance(x, dict) and str(x.get("text") or "").strip():
            out.append(x)
    return out
