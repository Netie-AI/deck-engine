"""One schema per model call. The prompt line and the validator read the same keys.

A call names its schema. The prompt is generated from that schema, so the keys the
model is asked for are the keys the reader requires. A wrapper object, a bare list
or a code fence is unwrapped before the check.
"""
from __future__ import annotations

import json
import re

from . import jsonfix

FENCE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\r?\n?(.*?)```", re.S)

SCHEMAS = {
    "request": {
        "type": "object",
        "required": ["named", "xlsx_cols"],
        "properties": {
            "named": {"type": "array"},
            "xlsx_cols": {"type": "array"},
            "n_steps": {"type": "integer"},
            "quarters": {"type": "boolean"},
            "no_names": {"type": "boolean"},
            "wants_xlsx": {"type": "boolean"},
            "tool": {"type": "string"},
        },
    },
    "actions": {
        "type": "object",
        "required": ["actions"],
        "properties": {
            "actions": {"type": "array"},
        },
        "item": {
            "step": "", "id": "", "item": "", "action": "", "target": "",
            "due": "", "quarter": "", "status": "not_started", "status_quote": "",
            "evidence": "", "evidence_quote": "",
        },
    },
    "sort": {
        "type": "object",
        "required": ["things"],
        "properties": {"title": {"type": "string"}, "goal": {"type": "object"}, "people": {"type": "array"}, "gaps": {"type": "array"},
                       "things": {"type": "array"}, "skip": {"type": "array"}},
        "example": {
            "title": "", "goal": {"text": "", "src": ["L3"]}, "people": [{"name": "", "role": ""}],
            "gaps": [{"about": "", "now": "", "wanted": "", "src": ["L9"]}],
            "things": [{"name": "", "group": "", "steps": [
                {"what": "", "due": "", "date": "", "status": "", "proof": "", "src": ["L12"]}]}],
            "skip": [{"src": ["L7"], "why": ""}],
        },
    },
    "questions": {
        "type": "object",
        "required": ["questions"],
        "properties": {"questions": {"type": "array"}},
        "example": {"questions": [{"q": "", "options": ["", ""]}]},
    },
    "layout": {
        "type": "object",
        "required": ["lanes"],
        "properties": {"lanes": {"type": "array"}, "rows": {"type": "array"}, "boxes": {"type": "array"}, "main": {"type": "array"}, "columns": {"type": "array"}, "table": {"type": "array"}},
        "example": {
            "lanes": [{"name": "", "things": [""]}], "rows": [{"label": "", "says": ""}], "boxes": [{"box": "", "about": ""}], "main": [""],
            "columns": [{"head": "", "holds": ""}], "table": [{"group": "", "rows": [{"kind": "", "things": [""]}]}],
        },
    },
    "stages": {
        "type": "object",
        "required": ["stages", "rows"],
        "properties": {"stages": {"type": "array"}, "along": {"type": "object"}, "undated": {"type": "array"}, "rows": {"type": "array"}},
        "example": {
            "stages": [{"name": "", "about": "", "from": "", "to": ""}], "along": {"name": "", "about": "", "things": [""]},
            "undated": [{"thing": "", "what": "", "stage": ""}], "rows": [{"stage": "", "thing": "", "does": "", "done": ""}],
        },
    },
    "timepage": {
        "type": "object",
        "required": ["rows"],
        "properties": {"title": {"type": "string"}, "rows": {"type": "array"}},
        "example": {"title": "", "rows": [{"name": "", "cells": [""]}]},
    },
    "cards": {
        "type": "object",
        "required": ["cards"],
        "properties": {"cards": {"type": "object"}},
    },
    "people": {
        "type": "object",
        "required": ["people"],
        "properties": {"people": {"type": "array"}},
        "item": {"role": "", "name": "", "kind": ""},
    },
    "headers": {
        "type": "object",
        "required": ["columns"],
        "properties": {"columns": {"type": "array"}},
        "item": {"header": "", "meaning": ""},
    },
    "title": {
        "type": "object",
        "required": ["title"],
        "properties": {
            "title": {"type": "string"},
            "subtitle": {"type": "string"},
            "meta": {"type": "string"},
        },
    },
    "wording": {
        "type": "object",
        "required": ["title", "wording"],
        "properties": {
            "title": {"type": "string"},
            "people": {"type": "array"},
            "capabilities": {"type": "array"},
            "scenarios": {"type": "array"},
            "actions": {"type": "array"},
            "support": {"type": "array"},
            "groups": {"type": "array"},
            "wording": {"type": "object"},
            "cards": {"type": "object"},
            "slots": {"type": "object"},
        },
    },
    "facts": {
        "type": "object",
        "required": ["facts"],
        "properties": {"facts": {"type": "array"}},
    },
    "table": {
        "type": "object",
        "required": ["rows"],
        "properties": {"rows": {"type": "array"}},
        "item": {"category": "", "cells": {}},
    },
    "slots": {
        "type": "object",
        "required": ["slots"],
        "properties": {"slots": {"type": "object"}, "cards": {"type": "object"}},
    },
    "regions": {
        "type": "object",
        "required": ["regions"],
        "properties": {"regions": {"type": "array"}},
        "item": {"page": 1, "group": "", "step": "", "order": 1},
    },
    "unname": {
        "type": "object",
        "required": ["text"],
        "properties": {"text": {"type": "string"}},
    },
    "pages": {
        "type": "object",
        "required": ["pages"],
        "properties": {"pages": {"type": "object"}},
    },
    "picks": {
        "type": "object",
        "required": ["picks"],
        "properties": {"picks": {"type": "object"}},
    },
    "slides": {
        "type": "object",
        "required": ["slides"],
        "properties": {"title": {"type": "string"}, "subtitle": {"type": "string"}, "slides": {"type": "array"}},
    },
    "slide": {
        "type": "object",
        "required": ["slide"],
        "properties": {"slide": {"type": "object"}},
    },
    "text": {
        "type": "object",
        "required": ["text"],
        "properties": {
            "text": {"type": "object"},
            "tables": {"type": "object"},
            "charts": {"type": "object"},
            "pics": {"type": "object"},
        },
    },
}


def schema_of(need: str | None) -> dict | None:
    if not need:
        return None
    return SCHEMAS.get(need)


def example_of(schema: dict) -> dict:
    if schema.get("example"):                   # nested answers: the example is the field list, for the prompt and for the reader
        return schema["example"]
    out = {}
    for key, spec in (schema.get("properties") or {}).items():
        kind = (spec or {}).get("type")
        if kind == "array":
            item = schema.get("item")
            out[key] = [dict(item)] if item and key in (schema.get("required") or []) else []
        elif kind == "object":
            out[key] = {}
        elif kind == "integer":
            out[key] = 0
        elif kind == "boolean":
            out[key] = False
        else:
            out[key] = ""
    return out


def prompt_of(need: str) -> str:
    """The JSON line a prompt must carry. Generated from the schema, never typed twice."""
    schema = SCHEMAS[need]
    return "JSON only: " + json.dumps(example_of(schema), ensure_ascii=False)


def required_keys(need: str | None) -> list[str]:
    schema = schema_of(need)
    if schema:
        return list(schema.get("required") or [])
    return [need] if need else []


def truncated(text: str) -> bool:
    """True when braces or brackets do not close. A cut answer is truncated, not missing keys."""
    t = (text or "").strip()
    if not t:
        return False
    return t.count("{") != t.count("}") or t.count("[") != t.count("]")


def read(text: str):
    """A dict or a list from a model answer. Fences and a wrapper are stripped later."""
    t = jsonfix.strip_thinking(text or "")
    if not t:
        raise ValueError("the model returned no answer")
    for block in [t, *FENCE.findall(t)]:
        bit = block.strip()
        if not bit:
            continue
        try:
            obj = json.loads(bit)
        except ValueError:
            continue
        if isinstance(obj, (dict, list)):
            return obj
    try:
        return jsonfix.json_from(t)
    except Exception:
        a, b = t.find("["), t.rfind("]")
        if 0 <= a < b:
            obj = json.loads(t[a:b + 1])
            if isinstance(obj, list):
                return obj
        raise


def unwrap(got, need: str | None):
    """Accept the schema object, one wrapper around it, or a bare list for the one array key."""
    keys = required_keys(need)
    if isinstance(got, list):
        if keys == ["actions"]:
            return {"actions": got}
        if len(keys) == 1 and (schema_of(need) or {}).get("properties", {}).get(keys[0], {}).get("type") == "array":
            return {keys[0]: got}
        return got
    if not isinstance(got, dict):
        return got
    if keys and all(k in got for k in keys):
        return got
    if need and isinstance(got.get(need), (dict, list)):
        inner = got[need]
        if isinstance(inner, list) and len(keys) == 1 and (schema_of(need) or {}).get("properties", {}).get(keys[0], {}).get("type") == "array":
            return {keys[0]: inner}
        if isinstance(inner, dict):
            return unwrap(inner, need)
    # One wrapper object around the schema object. A stray list under another key is not a bare list.
    nested = [val for val in got.values() if isinstance(val, dict)]
    if len(nested) == 1 and keys and all(k in nested[0] for k in keys):
        return nested[0]
    return got


def missing(got, need: str | None) -> list[str]:
    keys = required_keys(need)
    if not keys:
        return [] if isinstance(got, dict) else ["object"]
    if not isinstance(got, dict):
        return keys
    return [k for k in keys if k not in got]
