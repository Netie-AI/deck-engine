"""Ask a model for JSON, validate the shape, retry, then fall back to rules.

Works with any asker the studio already uses (Ascend, OpenAI-compatible, free small models, the
shim). The engine itself never opens a socket. A broken answer is never guessed into facts.
"""
from __future__ import annotations

import json
import re
from typing import Callable

Ask = Callable[[str, str, str], dict]


def _need(obj, schema: dict, path: str = "obj") -> list[str]:
    errs = []
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(obj, dict):
            return [f"{path}: must be an object"]
        for k in schema.get("required") or []:
            if k not in obj:
                errs.append(f"{path}.{k}: missing")
        props = schema.get("properties") or {}
        for k, sub in props.items():
            if k in obj:
                errs += _need(obj[k], sub, f"{path}.{k}")
    elif kind == "array":
        if not isinstance(obj, list):
            return [f"{path}: must be a list"]
        item = schema.get("items")
        if item:
            for i, x in enumerate(obj[:80]):
                errs += _need(x, item, f"{path}[{i}]")
    elif kind == "string":
        if not isinstance(obj, str):
            errs.append(f"{path}: must be a string")
    elif kind == "number":
        if not isinstance(obj, (int, float)) or isinstance(obj, bool):
            errs.append(f"{path}: must be a number")
    return errs


def validate(obj, schema: dict) -> list[str]:
    return _need(obj, schema)


def parse_json(raw) -> dict | None:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None
    t = raw.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I | re.S)
    try:
        got = json.loads(t)
        return got if isinstance(got, dict) else None
    except ValueError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            try:
                got = json.loads(t[a:b + 1])
                return got if isinstance(got, dict) else None
            except ValueError:
                return None
        return None


def ask_json(ask: Ask | None, system: str, prompt: str, need: str, schema: dict, fallback, tries: int = 3):
    """Call ask, keep a valid object, else fallback(). fallback is a zero-arg callable."""
    if ask is None:
        return fallback()
    last = ""
    hint = prompt
    for i in range(max(1, tries)):
        try:
            raw = ask(system, hint, need)
        except Exception as e:
            if not getattr(e, "again", True):          # nobody can answer now: the same again is of no use
                break
            last = str(e)[:200]
            hint = prompt + "\nYour last answer failed. Return JSON only, matching the schema."
            continue
        got = parse_json(raw) if not isinstance(raw, dict) else raw
        if isinstance(raw, dict) and need in raw and need not in (schema.get("required") or []) and schema.get("type") == "object":
            got = raw
        if not isinstance(got, dict):
            last = "not a JSON object"
            hint = prompt + "\nReturn one JSON object and nothing else."
            continue
        errs = validate(got, schema)
        if not errs:
            return got
        last = "; ".join(errs[:4])
        hint = prompt + f"\nThe last JSON failed the schema ({last}). Repair it. JSON only."
        if i == tries - 1:
            break
    return fallback()
