"""The studio editor's one mechanism for change: a JSON patch (RFC 6902) on a deck version's spec.

Hand edits in the browser (drag, type, align, animate, the Code panel) and AI edits (the chat) are
both lists of patch operations. The browser applies them to its own copy at once (so undo is the
inverse patch) and sends them to POST /api/decks/{did}/patch, which applies them to spec.json,
binds the data, runs the figure guard and governance, and renders a new version. The chat endpoint
only proposes operations; the browser applies them the same way, so an AI edit is undone like any other.
"""
from __future__ import annotations

import copy
import json
import re

from .. import html as H
from .. import motion, schema
from ..layouts import BOX_FONTS, BOX_SHAPES

MAX_OPS = 400


class PatchError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:6]))
        self.errors = errors


def _tokens(path: str) -> list[str]:
    if path == "":
        return []
    if not path.startswith("/"):
        raise PatchError([f"path '{path}': a JSON pointer starts with /"])
    return [t.replace("~1", "/").replace("~0", "~") for t in path[1:].split("/")]


def _walk(doc, toks: list[str], path: str):
    cur = doc
    for t in toks:
        if isinstance(cur, list):
            if not re.fullmatch(r"\d+", t) or int(t) >= len(cur):
                raise PatchError([f"path '{path}': no item {t}"])
            cur = cur[int(t)]
        elif isinstance(cur, dict):
            if t not in cur:
                raise PatchError([f"path '{path}': no key '{t}'"])
            cur = cur[t]
        else:
            raise PatchError([f"path '{path}': '{t}' is inside a value"])
    return cur


def _get(doc, path: str):
    return _walk(doc, _tokens(path), path)


def _remove(doc, path: str):
    toks = _tokens(path)
    if not toks:
        raise PatchError(["remove: the whole spec cannot be removed"])
    parent = _walk(doc, toks[:-1], path)
    last = toks[-1]
    if isinstance(parent, list):
        if not re.fullmatch(r"\d+", last) or int(last) >= len(parent):
            raise PatchError([f"path '{path}': no item {last}"])
        return parent.pop(int(last))
    if not isinstance(parent, dict) or last not in parent:
        raise PatchError([f"path '{path}': nothing to remove"])
    return parent.pop(last)


def _add(doc, path: str, value, replace: bool = False):
    toks = _tokens(path)
    if not toks:
        raise PatchError(["add: give a path inside the spec"])
    parent = _walk(doc, toks[:-1], path)
    last = toks[-1]
    if isinstance(parent, list):
        if last == "-" and not replace:
            parent.append(value)
            return
        if not re.fullmatch(r"\d+", last) or int(last) > len(parent) - (1 if replace else 0):
            raise PatchError([f"path '{path}': index {last} is out of range"])
        if replace:
            parent[int(last)] = value
        else:
            parent.insert(int(last), value)
    elif isinstance(parent, dict):
        if replace and last not in parent:
            raise PatchError([f"path '{path}': no key '{last}' to replace"])
        parent[last] = value
    else:
        raise PatchError([f"path '{path}': the parent is a value"])


def apply(spec: dict, ops: list[dict]) -> dict:
    """A new spec with the operations applied in order. Raises PatchError naming the first bad one."""
    if not isinstance(ops, list) or not ops:
        raise PatchError(["ops: a list of {op, path, value}"])
    if len(ops) > MAX_OPS:
        raise PatchError([f"ops: {len(ops)} operations, the limit is {MAX_OPS}"])
    doc = copy.deepcopy(spec)
    for k, o in enumerate(ops):
        if not isinstance(o, dict) or not isinstance(o.get("path"), str):
            raise PatchError([f"ops[{k}]: needs op and path"])
        op, path = o.get("op"), o["path"]
        try:
            if op == "add":
                _add(doc, path, copy.deepcopy(o.get("value")))
            elif op == "replace":
                if path == "":
                    if not isinstance(o.get("value"), dict):
                        raise PatchError(["replace of the whole spec needs an object"])
                    doc = copy.deepcopy(o["value"])
                else:
                    _add(doc, path, copy.deepcopy(o.get("value")), replace=True)
            elif op == "remove":
                _remove(doc, path)
            elif op in ("move", "copy"):
                src = o.get("from")
                if not isinstance(src, str):
                    raise PatchError([f"ops[{k}]: {op} needs from"])
                v = _remove(doc, src) if op == "move" else copy.deepcopy(_get(doc, src))
                _add(doc, path, v)
            elif op == "test":
                if _get(doc, path) != o.get("value"):
                    raise PatchError([f"test failed at '{path}'"])
            else:
                raise PatchError([f"ops[{k}].op: add, remove, replace, move, copy or test"])
        except PatchError as e:
            raise PatchError([f"ops[{k}] {e.errors[0]}" if not e.errors[0].startswith("ops[") else e.errors[0]]) from None
    if not isinstance(doc, dict):
        raise PatchError(["the spec must stay an object"])
    return doc


def tag_slides(spec: dict) -> dict:
    """A copy whose slides remember where they were (_k), so seeds follow a slide that moves."""
    s = copy.deepcopy(spec)
    for k, sl in enumerate(s.get("slides") or []):
        if isinstance(sl, dict):
            sl["_k"] = k
    return s


def untag(spec: dict) -> list:
    """Drop the _k marks; return where each slide came from (None for a new slide)."""
    origin = []
    for sl in spec.get("slides") or []:
        origin.append(sl.pop("_k", None) if isinstance(sl, dict) else None)
    return origin


def touched_slides(ops: list[dict]) -> list[int]:
    out = set()
    for o in ops or []:
        for p in (o.get("path"), o.get("from")):
            m = re.match(r"^/slides/(\d+)", p or "")
            if m:
                out.add(int(m.group(1)))
    return sorted(out)


def geometry(bound: dict, base_dir=None) -> list[dict]:
    """Where things sit on every slide, in 1920x1080 px, with no browser: the title and key-message
    areas and each block's box (before fitting, close to what the render shows)."""
    _, info = H.build(bound, base_dir=base_dir)
    out = []
    for r in info.get("slides") or []:
        out.append({"i": r["i"], "layout": r.get("layout"), "head": r.get("head"), "msg": r.get("msg"),
                    "title_px": r.get("title_px"),
                    "blocks": [{"j": b.get("j"), "type": b["type"], "box": b["box"]} for b in r.get("blocks") or []]})
    return out


# ---------------------------------------------------------------- the chat: words in, patch out

def system_prompt() -> str:
    return (
        "You edit one deck-engine slide deck by returning a JSON patch (RFC 6902) on its spec. Reply with JSON only: "
        '{"say": "one short sentence on what you changed", "ops": [{"op": "replace", "path": "/slides/2/title", "value": "..."}]}. '
        "Paths are JSON pointers into the spec you are given; /slides/N is slide N counted from 0. Change only what the "
        "request asks; keep every other key. Never type a number that is not already in the spec or the request: figures "
        "come from the data and the checker fails a slide with an untraced figure. Keep {{name.field}} references as they are. "
        "Laid-out slides have title, subtitle, kicker, message, source, notes and blocks (bullets, chart, table, kpis, cards, "
        "text, callout and others: change their words, never their data). "
        "A canvas slide (layout canvas) has boxes [{x, y, w, h (fractions of the slide, 0 to 1), text, size (px on a 1920 wide "
        f"slide), color, bold, italic, underline, align left|center|right, valign top|middle|bottom, font {'|'.join(BOX_FONTS)}, "
        f"line (line spacing 0.8 to 3), bullets, fill, line_color, line_w, radius, shape {'|'.join(BOX_SHAPES)}, shadow, opacity, "
        "image, block, group}]; a later box draws on top. Colours are #RRGGBB. "
        f"Motion: slide transition {'|'.join(motion.TRANSITIONS)} or {{kind, dir left|right|up|down, ms}}; slide animations "
        "[{target title|blocks[n]|boxes[n], type entrance|emphasis|exit, effect appear|fade|fly|wipe|zoom (emphasis "
        "pulse|grow|spin), trigger click|with|after, delay ms, duration ms, dir left|right|top|bottom}] play in list order. "
        "Speaker notes go in the slide's notes. If the request cannot be done with the spec, return ops [] and say why."
    )


def user_prompt(spec: dict, instruction: str, slide: int | None) -> str:
    s = copy.deepcopy(spec)
    for sl in s.get("slides") or []:   # pictures are data: URIs; the model needs to know only that one is there
        _strip_pictures(sl)
    focus = ""
    if slide is not None and 0 <= slide < len(s.get("slides") or []):
        focus = f"The user is looking at slide {slide} (/slides/{slide}). Unless they say otherwise, change that slide.\n"
        view = {"style": s.get("style"), "slide_count": len(s["slides"]),
                "titles": [x.get("title", "") for x in s["slides"]], f"slides/{slide}": s["slides"][slide]}
    else:
        view = s
    return f"{focus}Request: {instruction.strip()}\n\nSpec:\n{json.dumps(view, ensure_ascii=False)[:60000]}"


def _strip_pictures(obj):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k == "src" and isinstance(v, str) and v.startswith("data:"):
                obj[k] = "data:(picture kept)"
            else:
                _strip_pictures(v)
    elif isinstance(obj, list):
        for v in obj:
            _strip_pictures(v)


def parse_reply(text: str) -> tuple[list[dict], str]:
    """The model's reply -> (ops, say). A bare list is taken as the ops."""
    t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", (text or "").strip())
    m = re.search(r"[\[{].*[\]}]", t, re.S)
    if not m:
        raise PatchError(["the reply held no JSON patch"])
    try:
        j = json.loads(m.group(0))
    except ValueError:
        raise PatchError(["the reply's JSON did not parse"]) from None
    if isinstance(j, list):
        return j, ""
    ops = j.get("ops")
    if not isinstance(ops, list):
        raise PatchError(["the reply has no ops list"])
    return ops, str(j.get("say") or "")[:400]


def restore_pictures(ops: list[dict], spec: dict) -> list[dict]:
    """A model that copied a placeholder picture back gets the real one from the spec at the same path."""
    out = []
    for o in ops:
        o = copy.deepcopy(o)
        if "value" in o and "data:(picture kept)" in json.dumps(o["value"]):
            try:
                o["value"] = _refill(o["value"], _get(spec, o["path"]))
            except PatchError:
                pass
        out.append(o)
    return out


def _refill(new, old):
    if isinstance(new, dict) and isinstance(old, dict):
        return {k: (old[k] if v == "data:(picture kept)" and k in old else _refill(v, old.get(k))) for k, v in new.items()}
    if isinstance(new, list) and isinstance(old, list):
        return [_refill(v, old[i] if i < len(old) else None) for i, v in enumerate(new)]
    return new


def check(spec: dict, bind) -> list[str]:
    """Schema problems of a spec as the renderer would see it (`bind` binds the data first)."""
    try:
        bound = bind(spec)
    except Exception as e:   # a data error names the dataset; it is a problem of this spec, not of the server
        return list(getattr(e, "errors", None) or [str(e)[:300]])
    return schema.validate(bound)
