"""The JSON object in a model's answer, whatever the provider wrapped round it.

Providers that take json_schema answer with bare JSON. The direct ones (Ascend Model Plaza, DeepSeek, Qwen,
a local vLLM) get json_object and the schema in the system text, and some of their models still:
- wrap the object in a ```json fence, or put a line of prose before or after it;
- start with a <think>...</think> block (or only its closing tag, when the server ate the opening one),
  whose reasoning may hold braces of its own;
- quote a small example object in the prose before the real one.

json_from() drops the thinking, tries the whole text, then each fenced block, then every top-level object it
can decode, and returns the largest object. It raises model.ModelError with a plain message when there is none,
so call sites keep catching what they caught before. No repair of broken JSON: a broken answer goes back to
the model, it is never guessed.
"""
from __future__ import annotations

import json
import re

THINK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.S | re.I)
CLOSE = re.compile(r"</think(?:ing)?>", re.I)
FENCED = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\r?\n?(.*?)```", re.S)
_DEC = json.JSONDecoder()


def _error(msg: str) -> Exception:
    from . import model     # model.ModelError, imported late: model never imports this file
    return model.ModelError(msg)


def strip_thinking(text: str) -> str:
    """The answer without reasoning: every closed <think> block, and everything before a stray closing tag."""
    t = THINK.sub("", text or "")
    m = None
    for m in CLOSE.finditer(t):
        pass
    if m:
        t = t[m.end():]
    return t.strip()


def _objects(t: str):
    """Every top-level JSON object in t, scanning left to right; a decoded object is skipped as a whole."""
    i = t.find("{")
    while i >= 0:
        try:
            obj, end = _DEC.raw_decode(t, i)
        except ValueError:
            i = t.find("{", i + 1)
            continue
        if isinstance(obj, dict):
            yield end - i, obj
        i = t.find("{", end)


def json_from(text: str) -> dict:
    """The JSON object in a reply: no thinking, no fence, no prose around it. The largest when there are several."""
    t = strip_thinking(text)
    if not t:
        raise _error("the model returned no answer (only its reasoning, or nothing)")
    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    found = []
    for block in FENCED.findall(t):
        try:
            obj = json.loads(block.strip())
        except ValueError:
            found.extend(_objects(block))
            continue
        if isinstance(obj, dict):
            found.append((len(block), obj))
    found.extend(_objects(t))
    if found:
        return max(found, key=lambda x: x[0])[1]
    a = t.find("{")
    if a < 0:
        raise _error("the model did not return a JSON object")
    b = t.rfind("}")
    if b < a:
        raise _error("the model's JSON was cut off before it closed (the answer hit the output limit; "
                     "a shorter answer or a higher DECK_STUDIO_LLM_MAX_TOKENS helps)")
    try:
        json.loads(t[a:b + 1])
    except json.JSONDecodeError as e:
        raise _error(f"the model returned broken JSON ({e.msg} at character {e.pos})") from None
    raise _error("the model did not return a JSON object")
