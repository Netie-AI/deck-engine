"""The harness: a model with hands on a deck. It looks at a page, uses tools, sees what each one did, and goes on until the page
is right. Any model that answers in JSON can drive it; the tools hold the rules, so a small model cannot break a deck.

    work(deck, wish, ask)      look -> tools -> measure -> again, until done or the rounds are used
    serve(open_, save)         the same tools for another agent over MCP (Claude Code, Cursor, Claw): python -m ...studio.agent mcp

What holds for every tool, whoever calls it:
- A step is drawn and measured before it stands. One that breaks the page (cut words, overlap, unreadable) is taken back and the
  model is told why.
- A figure or a sentence with a figure stands only when the facts of the project hold it (deck_like.Proof). `table` and `web`
  bring new facts in, with the place they come from.
- Bars start at zero. A line may start higher, and the engine marks it.
- Every step is kept in `deck.steps`, one line a person can read; `undo` takes the last one back.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import engine, icons
from .. import stage as ST
from .. import visuals as V
from . import deck_like, fit, pagewise, suite, taste

ROUNDS, CALLS = 6, 16


class ToolError(ValueError):
    """What the model is told; safe to show to a person too."""


@dataclass
class Deck:
    pages: list[dict]
    plan: dict
    lang: str = "zh"
    style: dict = field(default_factory=dict)
    seed: int = 0
    source: str = ""
    facts: list[dict] = field(default_factory=list)
    lines: dict[str, str] = field(default_factory=dict)
    first: int = 1                                   # slides before the first content page
    db: Path | None = None                           # the tables of the project (crunch), read only
    search: Callable[[str], list[dict]] | None = None  # words -> [{text, url}]; None: the person has the internet switched off
    photos: Callable[[str, float], dict | None] | None = None
    steps: list[str] = field(default_factory=list)
    past: list[dict] = field(default_factory=list)
    say: str = ""
    tried: list[str] = field(default_factory=list)

    def state(self) -> dict:
        return copy.deepcopy({"pages": self.pages, "style": self.style, "facts": self.facts})

    def back(self, s: dict) -> None:
        self.pages, self.style, self.facts = s["pages"], s["style"], s["facts"]

    def page(self, n) -> dict:
        i = int(n) - 1 - self.first
        if not 0 <= i < len(self.pages):
            raise ToolError(f"there is no content page {n}: they are {self.first + 1} to {self.first + len(self.pages)}")
        return self.pages[i]

    def block(self, n, b) -> dict:
        bs = self.page(n)["blocks"]
        if not isinstance(b, int) or not 0 <= b < len(bs):
            raise ToolError(f"page {n} has blocks 0 to {len(bs) - 1}")
        return bs[b]

    def spec(self) -> dict:
        if not self.pages:
            raise ToolError("this deck has no content page yet: call create or add_page")
        return pagewise.build_spec(self.pages, self.plan, self.lang, self.style, self.seed, self.source)

    def measure(self, only: list[int] | None = None) -> dict[int, dict]:
        """page number -> what the engine finds on it."""
        s = self.spec()
        first = len(s["slides"]) - len(self.pages)
        want = [n for n in (only or range(self.first + 1, self.first + 1 + len(self.pages))) if first <= n - 1 - self.first + first < len(s["slides"])]
        part = {**s, "slides": [s["slides"][n - 1 - self.first + first] for n in want]}
        if not self.pages:
            return {}
        return dict(zip(want, engine.preview(part, shots=[])["report"]["slides"]))


# ------------------------------------------------------------------ the tools

TOOLS: dict[str, dict] = {}


def tool(name: str, about: str, args: dict[str, str], page: bool = True):
    def keep(fn):
        TOOLS[name] = {"about": about, "args": args, "run": fn, "page": page}
        return fn
    return keep


def _bare(b: dict) -> dict:
    return {k: v for k, v in b.items() if k != "facts"}


def _into(d: Deck, n, i: int, new: dict) -> None:
    old = d.block(n, i)
    keep = {k: old[k] for k in ("facts", "col_weight", "weight") if k in old and k not in new}
    if not pagewise.drawable(_bare(new)):
        raise ToolError("the engine cannot draw this block: check its fields")
    d.page(n)["blocks"][i] = {**new, **keep}


def _prove(d: Deck, pg: dict, where: str) -> None:
    """Words and figures of a new block or line against the facts; what is not proved goes back to the model by name."""
    every = [f["id"] for f in d.facts]
    p = copy.deepcopy(pg)
    p["blocks"] = [{**_bare(b), "src": [x for x in (b.get("src") or b.get("facts") or every)]} for b in p.get("blocks") or []]
    off = pagewise.prove(p, deck_like.Proof(d.facts, d.lines, d.lang), where, False)
    if off:
        raise ToolError("not in the facts: " + "; ".join(off[:4]) + ". Use figures of the facts, or bring them in with `table` or `web`")


def _list(b: dict) -> tuple[str, list]:
    for k in fit.LISTS:
        if isinstance(b.get(k), list):
            return k, b[k]
    raise ToolError("this block has no list of parts")


@tool("show_as", "Draw a block in another form. Same content, no figure changes. The forms that can carry it are listed with the page.", {"page": "int", "block": "int", "form": "one of its options"})
def show_as(d, page, block, form):
    b = d.block(page, block)
    can = [f for f, _ in V.forms(V.matter(_bare(b)), 2.0)]
    if form not in can:
        raise ToolError(f"{V.form(b)} with {fit.count(b)} parts can become: {', '.join(can) or 'nothing else'}")
    _into(d, page, block, V.swap(_bare(b), form))
    return f"block {block} is a {form} now"


@tool("best_form", "Let the engine choose the form that suits this block's content and count best, not the one it has.", {"page": "int", "block": "int"})
def best_form(d, page, block):
    b = d.block(page, block)
    others = {V.form(x) for j, x in enumerate(d.page(page)["blocks"]) if j != block}
    way = next((f for f, auto in V.forms(V.matter(_bare(b)), 1.8) if auto and f != V.form(b) and f not in others), None)
    if not way:
        raise ToolError("the form it has is the best one")
    return show_as(d, page, block, way)


@tool("chart", "Set how a chart is drawn. gap: free space between bars in % of a bar (30 tight, 60 usual, 150 airy) or auto. start and end: the value axis (bars always start at 0). sort: big_first or small_first. highlight: positions from 0. target: {value, label}, only a target the facts state.",
      {"page": "int", "block": "int", "gap": "int|auto?", "start": "number?", "end": "number?", "sort": "str?", "highlight": "[int]?", "decimals": "int?", "target": "{value, label}?"})
def chart(d, page, block, gap=None, start=None, end=None, sort=None, highlight=None, decimals=None, target=None):
    b = copy.deepcopy(d.block(page, block))
    if b.get("type") != "chart":
        raise ToolError(f"block {block} is a {V.form(b)}, not a chart")
    kind = b.get("chart") or "column"
    vals = [v for s in (b.get("series") or [{"values": b.get("values") or []}]) for v in s.get("values") or [] if isinstance(v, (int, float))]
    done = []
    if gap is not None:
        if gap != "auto" and not (isinstance(gap, (int, float)) and 5 <= gap <= 400):
            raise ToolError("gap: 5 to 400, or auto")
        b["gap"] = gap
        done.append(f"gap {gap}")
    if start is not None:
        if kind not in ("line", "area", "waterfall", "lollipop", "dumbbell"):
            raise ToolError(f"a {kind} starts at 0: cut bars lie about size. For small differences use show_as lollipop or line")
        if vals and start > min(vals):
            raise ToolError(f"the smallest value is {min(vals):g}: the axis cannot start above it")
        b["y_min"] = start
        done.append(f"axis from {start}")
    if end is not None:
        if vals and end < max(vals):
            raise ToolError(f"the largest value is {max(vals):g}: the axis cannot end below it")
        b["y_max"] = end
        done.append(f"axis to {end}")
    if sort:
        cats = b.get("categories") or []
        if sort not in ("big_first", "small_first") or sum(bool(V.TIME.match(str(c))) for c in cats) > len(cats) / 2:
            raise ToolError("sort: big_first or small_first, and never for dates: time keeps its order")
        lead = b["series"][0]["values"] if b.get("series") else b.get("values") or []
        order = sorted(range(len(cats)), key=lambda i: lead[i] if lead[i] is not None else 0, reverse=sort == "big_first")
        b["categories"] = [cats[i] for i in order]
        for s in b.get("series") or [b]:
            s["values"] = [s["values"][i] for i in order]
        b["highlight"] = [order.index(i) for i in b.get("highlight") or [] if isinstance(i, int) and i in order]
        done.append(sort)
    if highlight is not None:
        n = len(b.get("categories") or [])
        if not all(isinstance(i, int) and 0 <= i < n for i in highlight):
            raise ToolError(f"highlight: positions 0 to {n - 1}")
        b["highlight"] = highlight
        done.append(f"highlight {highlight}")
    if decimals is not None:
        if decimals == 0 and any(isinstance(v, float) and not v.is_integer() for v in vals):
            raise ToolError("the figures have decimals: rounding them away changes them")
        b["decimals"] = decimals
        done.append(f"{decimals} decimals")
    if target:
        _prove(d, {"blocks": [{"type": "text", "text": f"{target.get('value')}"}]}, "target")
        b["target"] = {"value": target.get("value"), "label": str(target.get("label") or "")[:20]}
        done.append("target line")
    if not done:
        raise ToolError("nothing to set")
    _into(d, page, block, b)
    return "chart: " + ", ".join(done)


@tool("points", "Give a chart its data again or more of it: more bars, another series. Every value must stand in the facts.", {"page": "int", "block": "int", "categories": "[str]", "series": "[{name, values}]", "unit": "str?"})
def points(d, page, block, categories, series, unit=None):
    b = copy.deepcopy(d.block(page, block))
    if b.get("type") != "chart":
        raise ToolError("not a chart")
    if len(categories) < 2 or any(len(s.get("values") or []) != len(categories) for s in series):
        raise ToolError("one value per category in every series, at least 2")
    if len(series) == 1:
        b.pop("series", None)
        b["values"] = series[0]["values"]
    else:
        b.pop("values", None)
        b["series"] = [{"name": str(s.get("name") or ""), "values": s["values"]} for s in series]
    b["categories"] = [str(c) for c in categories]
    b["unit"] = unit if unit is not None else b.get("unit", "")
    for k in ("highlight", "totals", "notes", "delta", "targets", "y_min", "y_max"):
        b.pop(k, None)
    _prove(d, {"blocks": [b]}, f"page {page} block {block}")
    can = [f for f, _ in V.forms(V.matter(_bare(b)), 2.0)]
    if can and V.form(b) not in can:
        b = V.swap(_bare(b), can[0])                 # twenty bars in a ring: the count decides the form
    _into(d, page, block, b)
    return f"{len(categories)} categories, {len(series)} series, drawn as {V.form(b)}"


@tool("parts", "Add, change or remove a part of a list: a card, a circle, a step, a table row. do: add | set | remove. part: the fields of one part as the block shows them.", {"page": "int", "block": "int", "do": "str", "at": "int?", "part": "{...}?"})
def parts(d, page, block, do, at=None, part=None):
    b = copy.deepcopy(d.block(page, block))
    if b.get("type") == "chart":
        raise ToolError("use `points` for a chart")
    k, xs = _list(b)
    if do == "remove":
        if at is None or not 0 <= at < len(xs) or len(xs) < 3:
            raise ToolError(f"remove: a position 0 to {len(xs) - 1}, and at least 2 parts stay")
        xs.pop(at)
    elif do in ("add", "set") and isinstance(part, dict):
        like = xs[at if do == "set" and at is not None and 0 <= at < len(xs) else -1]
        if isinstance(like, dict) and (odd := [q for q in part if q not in {z for x in xs if isinstance(x, dict) for z in x} | {"icon", "points", "text", "title", "value", "label"}]):
            raise ToolError(f"a part here has these fields: {sorted({z for x in xs if isinstance(x, dict) for z in x})}, not {odd}")
        if part.get("icon") and part["icon"] not in icons.NAMES:
            part = {q: v for q, v in part.items() if q != "icon"}
        _prove(d, {"blocks": [{"type": b["type"], **({"diagram": b["diagram"]} if b.get("diagram") else {}), k: [part]}]}, f"page {page} block {block}")
        if do == "add":
            xs.insert(at if isinstance(at, int) and 0 <= at <= len(xs) else len(xs), part)
        else:
            if at is None or not 0 <= at < len(xs):
                raise ToolError(f"set: a position 0 to {len(xs) - 1}")
            xs[at] = {**like, **part} if isinstance(like, dict) else part
    else:
        raise ToolError("do: add, set or remove; add and set need `part`")
    said = ""
    if len(xs) > fit.CAP.get(V.form(b), 8):          # one more than the shape can carry: another shape, not a part left out
        now = V.form(b)
        way = next((f for f, auto in V.forms(V.matter(_bare(b)), 1.8) if auto and f != now and fit.CAP.get(f, 8) >= len(xs)), None)
        if not way:
            raise ToolError(f"a {now} carries {fit.CAP.get(now, 8)} parts and no other form suits {len(xs)}: split the page")
        b, said = V.swap(_bare(b), way), f"; {now} carries {fit.CAP.get(now, 8)}, so it is a {way} now"
    elif b.get("type") == "cards" and isinstance(b.get("cols"), int):
        b["cols"] = len(xs) if len(xs) <= 4 else -(-len(xs) // 2)
    _into(d, page, block, b)
    return f"{do}: {len(xs)} parts{said}"


@tool("panel", "Change the frame of one block or its share of the page, so neighbours match or the main one leads. style: outline | filled | top | strip | lift | none. width: 0.5 to 2, 1 is an even share.", {"page": "int", "block": "int", "style": "str?", "width": "number?"})
def panel(d, page, block, style=None, width=None):
    b = d.block(page, block)
    if style:
        if style not in ("outline", "filled", "top", "strip", "lift", "none"):
            raise ToolError("style: outline, filled, top, strip, lift or none")
        b["panel"] = style
    if width is not None:
        if not .5 <= float(width) <= 2:
            raise ToolError("width: 0.5 to 2")
        b["col_weight"] = float(width)
    return f"block {block}: " + ", ".join(x for x in (style and f"panel {style}", width is not None and f"width {width}") if x)


@tool("arrange", "Another arrangement of the same blocks on the page: other columns, other order.", {"page": "int"})
def arrange(d, page):
    d.page(page)["k"] += 1
    return "another arrangement"


@tool("words", "Change the title, subtitle, message or takeaway. A title is a full sentence with the result.", {"page": "int", "title": "str?", "subtitle": "str?", "message": "str?", "takeaway": "str?"})
def words(d, page, **k):
    k = {a: str(v)[:200] for a, v in k.items() if a in ("title", "subtitle", "message", "takeaway") and v is not None}
    if not k or k.get("title") == "":
        raise ToolError("give title, subtitle, message or takeaway")
    _prove(d, {**k, "blocks": []}, f"page {page}")
    d.page(page).update(k)
    names = {"title": "标题", "subtitle": "副标题", "message": "核心观点", "takeaway": "结论"}
    return "改了：" + "、".join(names.get(x, x) for x in k)


@tool("block", "Add a block to a page, or drop one. do: add | drop. new: a whole block in the engine's fields, as other blocks show them.", {"page": "int", "do": "str", "block": "int?", "new": "{type, ...}?"})
def block(d, page, do, block=None, new=None):      # noqa: A002
    pg = d.page(page)
    if do == "drop":
        d.block(page, block)
        if len(pg["blocks"]) < 2:
            raise ToolError("a page needs a block")
        pg["blocks"].pop(block)
        return f"block {block} is gone"
    if do != "add" or not isinstance(new, dict):
        raise ToolError("do: add with `new`, or drop with `block`")
    if len(pg["blocks"]) >= 5:
        raise ToolError("5 blocks is the most a page carries")
    t = pagewise.tidy(new, {})
    if not t or not pagewise.drawable(_bare(t)):
        raise ToolError("the engine cannot draw this block: check its type and fields")
    _prove(d, {"blocks": [t]}, f"page {page}")
    pg["blocks"].append({**t, "facts": new.get("src") or []})
    return f"a {V.form(t)} was added"


@tool("size", "Larger or smaller type on one page: 1 to 1.6. It is taken back when words no longer fit.", {"page": "int", "scale": "number"})
def size(d, page, scale):
    if not 1 <= float(scale) <= 1.6:
        raise ToolError("scale: 1 to 1.6")
    d.page(page)["text_scale"] = float(scale) if float(scale) > 1 else None
    return f"type x{scale}"


@tool("ground", "What stands behind the sheets of one page: " + ", ".join(ST.KINDS) + " or none.", {"page": "int", "kind": "str"})
def ground(d, page, kind):
    if kind not in (*ST.KINDS, "none"):
        raise ToolError("kind: " + ", ".join(ST.KINDS) + ", none")
    d.page(page)["stage"] = kind
    return f"ground: {kind}"


@tool("design", "The design of the whole deck, every page and the cover: accent #RRGGBB, ground, cover (page:window | page:bleed | page:poster | split | wash), pack.", {"accent": "str?", "ground": "str?", "cover": "str?", "pack": "str?"}, page=False)
def design(d, accent=None, ground=None, cover=None, pack=None):      # noqa: A002
    now = d.style or {}
    want_pack = pack or now.get("pack") or "huawei-red"
    try:
        x = suite.make((accent or (now.get("brand") or {}).get("accent") or suite.RED).upper(), ground or (now.get("stage") if isinstance(now.get("stage"), str) else None) or "none", want_pack, cover or now.get("cover") or "split")
    except ValueError:
        raise ToolError("a strong accent (white words read on it), a known ground, cover and pack") from None
    style = {**now, **x["style"]}
    if want_pack == (now.get("pack") or want_pack):
        # pages were fitted to this title, card and message; re-rolling them is not the change that was asked
        for k in ("title_style", "card", "msg_style", "bg_tone", "callout_style", "chart_style", "palette", "variety", "interlude", "density"):
            if k in now:
                style[k] = copy.deepcopy(now[k])
    d.style = style
    for p in d.pages:
        p.pop("stage", None)
    return f"the whole deck: {x['en']}"


@tool("pages", "Move, copy or drop a page. do: move | copy | drop.", {"page": "int", "do": "str", "to": "int?"}, page=False)
def pages(d, page, do, to=None):
    pg = d.page(page)
    i = d.pages.index(pg)
    if do == "drop":
        if len(d.pages) < 2:
            raise ToolError("the last page stays")
        d.pages.pop(i)
    elif do == "copy":
        d.pages.insert(i + 1, copy.deepcopy(pg))
    elif do == "move":
        j = d.pages.index(d.page(to))
        d.pages.insert(j, d.pages.pop(i))
    else:
        raise ToolError("do: move, copy or drop")
    return f"page {page}: {do}"


def _as_obj(v):
    """A dict from a dict or from JSON text. Broken JSON is None, never guessed."""
    if isinstance(v, dict):
        return v
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        from .jsonfix import json_from
        return json_from(v)
    except Exception:
        try:
            o = json.loads(v)
        except ValueError:
            return None
        return o if isinstance(o, dict) else None


def _as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        try:
            o = json.loads(v)
        except ValueError:
            try:
                from .jsonfix import json_from
                got = json_from(v)
                o = got.get("blocks") if isinstance(got, dict) else None
            except Exception:
                return None
        return o if isinstance(o, list) else None
    return None


def _floor_spec(title: str, request: str, lang: str, pack: str) -> dict:
    """A deck with no model: compose from the request as evidence. Always returns a spec with slides."""
    from .. import compose
    title = (title or request or "Fictional deck")[:80]
    body = (request or title)[:800]
    ev = {"kind": "deck", "title": title, "lang": lang if lang in ("zh", "en") else "en",
          "pack": pack or "consult",
          "sections": [{"id": "s1", "title": title, "body": body}],
          "asks": ["Decide the next step"]}
    spec, _notes = compose.compose(ev)
    if pack:
        spec.setdefault("style", {})["pack"] = pack
    return spec


def _page_from_slide(sl: dict, k: int) -> dict:
    blocks = [b for b in (sl.get("blocks") or []) if isinstance(b, dict)]
    if not blocks:
        text = str(sl.get("message") or sl.get("title") or "Point")[:200]
        blocks = [{"type": "text", "text": text}]
    return {"title": str(sl.get("title") or f"Page {k + 1}")[:200], "subtitle": str(sl.get("subtitle") or ""),
            "message": str(sl.get("message") or ""), "takeaway": str(sl.get("takeaway") or ""),
            "notes": str(sl.get("notes") or ""), "chapter": str(sl.get("chapter") or ""),
            "facts": list(sl.get("facts") or []), "k": k, "blocks": blocks}


def load_spec(d: Deck, spec: dict) -> None:
    """Fill a Deck from an engine spec. Cover, agenda and closing stay in the plan, not in pages."""
    skip = {"cover", "agenda", "section", "closing", "statement", "quote"}
    pages = []
    for sl in spec.get("slides") or []:
        if not isinstance(sl, dict) or sl.get("layout") in skip:
            continue
        pages.append(_page_from_slide(sl, len(pages)))
    if not pages:
        # a cover-only spec still becomes one content page so the harness has something to hold
        title = spec.get("title") or (spec.get("meta") or {}).get("title") or "Deck"
        pages = [_page_from_slide({"title": title, "blocks": [{"type": "text", "text": str(title)}]}, 0)]
    d.pages = pages
    d.plan = {"title": spec.get("title") or (spec.get("meta") or {}).get("title") or pages[0]["title"],
              "subtitle": spec.get("subtitle") or "", "meta": (spec.get("meta") or {}).get("meta") or spec.get("meta") or []}
    if isinstance(d.plan["meta"], dict):
        d.plan["meta"] = []
    d.style = dict(spec.get("style") or d.style or {})
    lang = (spec.get("meta") or {}).get("lang") or spec.get("lang") or d.lang
    d.lang = "zh" if str(lang).startswith("zh") else "en"
    d.seed = int((spec.get("style") or {}).get("seed") or d.seed or 0) if str((spec.get("style") or {}).get("seed") or "0").isdigit() else d.seed
    d.first = 1


@tool("create", "Start a new deck. Give a title, a request, or a whole spec. No model: the compose floor lays it out.",
      {"title": "str?", "request": "str?", "spec": "{object}?", "lang": "str?", "pack": "str?"}, page=False)
def create(d, title=None, request=None, spec=None, lang=None, pack=None):
    spec = _as_obj(spec) if spec is not None else None
    lang = (lang or d.lang or "en")
    pack = pack or (d.style or {}).get("pack") or "consult"
    if spec is None:
        if not (title or request):
            raise ToolError("create needs title, request or spec")
        spec = _floor_spec(str(title or ""), str(request or title or ""), str(lang), str(pack))
    from .. import schema
    errs = schema.validate(spec)
    if errs:
        # last floor: a one-page deck from the title, never a crash
        spec = _floor_spec(str(title or spec.get("title") or "Fictional deck"), str(request or title or "Fictional deck"),
                           str(lang), str(pack))
        errs = schema.validate(spec)
        if errs:
            raise ToolError("the spec is not a deck: " + "; ".join(errs[:3]))
    load_spec(d, spec)
    if pack:
        d.style["pack"] = pack
    return f"created: {d.plan.get('title') or ''} ({len(d.pages)} content pages)"


@tool("add_page", "Add a content page. after: the page it follows (omit: at the end). blocks: engine blocks, or JSON text.",
      {"title": "str", "after": "int?", "blocks": "list?", "body": "str?"}, page=False)
def add_page(d, title, after=None, blocks=None, body=None):
    title = str(title or "").strip()
    if not title:
        raise ToolError("add_page needs a title")
    got = _as_list(blocks) if blocks is not None else None
    if got is None:
        text = str(body or title)[:400]
        got = [{"type": "text", "text": text}]
    cleaned = []
    for b in got:
        if not isinstance(b, dict):
            continue
        t = pagewise.tidy(b, {}) if hasattr(pagewise, "tidy") else b
        if t and pagewise.drawable(_bare(t)):
            cleaned.append({**t, "facts": b.get("facts") or b.get("src") or []})
    if not cleaned:
        cleaned = [{"type": "text", "text": str(body or title)[:400], "facts": []}]
    pg = _page_from_slide({"title": title, "blocks": cleaned, "message": str(body or "")}, len(d.pages))
    if after is None or not d.pages:
        d.pages.append(pg)
    else:
        # after is a slide number as look uses it (first content page is first+1)
        try:
            i = d.pages.index(d.page(after))
            d.pages.insert(i + 1, pg)
        except ToolError:
            d.pages.append(pg)
    for i, p in enumerate(d.pages):
        p["k"] = i
    if not d.plan.get("title"):
        d.plan["title"] = title
    d.first = d.first or 1
    n = d.first + len(d.pages)
    return f"added page {n}: {title}"


@tool("table", "Ask the project's tables (Excel, CSV) with one SELECT. The answer becomes a fact you can use. Without sql: the tables and their columns.", {"sql": "str?"}, page=False)
def table(d, sql=None):
    from . import crunch
    if not d.db or not Path(d.db).is_file():
        raise ToolError("this project has no tables")
    if not sql:
        import sqlite3
        with sqlite3.connect(f"file:{d.db}?mode=ro", uri=True) as c:
            return "; ".join(f"{t}({', '.join(r[1] for r in c.execute(f'PRAGMA table_info([{t}])'))})" for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()[:12])
    try:
        cols, rows = crunch.run(Path(d.db), sql)
    except Exception as e:
        raise ToolError(f"{type(e).__name__}: {str(e)[:160]}") from None
    if not rows:
        raise ToolError("no rows")
    text = "; ".join(", ".join(f"{c} {v}" for c, v in zip(cols, r)) for r in rows[:24])
    return _fact(d, text, "SQL")


@tool("web", "Search the internet for a public fact. Only your words go out, never a paper. What is found becomes a fact with its address.", {"query": "str"}, page=False)
def web(d, query):
    if not d.search:
        raise ToolError("the internet is switched off for this deck")
    got = d.search(str(query)[:120])
    if not got:
        raise ToolError("nothing found")
    return "\n".join(_fact(d, x["text"][:400], x.get("url") or "web") for x in got[:3])


@tool("picture", "Find a free picture (CC0) and put it on the page. query: 2 to 5 English words for what it shows.", {"page": "int", "query": "str"})
def picture(d, page, query):
    if not d.photos:
        raise ToolError("no picture search here")
    p = d.photos(query, 1.6)
    if not p or not p.get("src"):
        raise ToolError("no free picture found")
    if len(d.page(page)["blocks"]) >= 5:
        raise ToolError("5 blocks is the most a page carries: drop one first")
    d.page(page)["blocks"].append({"type": "image", "src": p["src"], "licence": p.get("licence") or "CC0", "credit": p.get("credit") or "", "facts": []})
    return "a picture was added"


def _fact(d: Deck, text: str, frm: str) -> str:
    n = max([int(f["id"][1:]) for f in d.facts if re.fullmatch(r"H\d+", f["id"])] + [0]) + 1
    d.facts.append({"id": f"H{n}", "type": "data", "text": text, "when": "", "src": [], "from": frm})
    return f"H{n} ({frm}): {text}"


# ------------------------------------------------------------------ one step

GLOBAL = {"design", "pages", "create", "add_page"}
FREE = {"table", "web"}


def call(d: Deck, name: str, args: dict | None) -> str:
    """One tool, drawn and measured. Raises ToolError and leaves the deck as it was when the step does harm."""
    t = TOOLS.get(name)
    if not t:
        raise ToolError(f"there is no tool {name}: {', '.join(TOOLS)}")
    args = {k: v for k, v in (args or {}).items() if k in t["args"] and v is not None}
    if miss := [k for k, v in t["args"].items() if not v.endswith("?") and k not in args]:
        raise ToolError(f"{name} needs {', '.join(miss)}")
    for k in ("page", "block", "at", "to", "after"):
        if isinstance(args.get(k), str) and re.fullmatch(r"\d+", args[k]):
            args[k] = int(args[k])
    was = d.state()
    if name in FREE:
        return t["run"](d, **args)
    if "page" in args:
        d.page(args["page"])
    here = [args["page"]] if t["page"] else None
    skip_m = name in ("pages", "create") or not d.pages
    before = {} if skip_m else d.measure(here)
    try:
        said = t["run"](d, **args)
        after = {} if name in ("pages", "create") else d.measure(here if d.pages else None)
    except ToolError:
        d.back(was)
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:         # a wrong shape from the model, not a crash of the job
        d.back(was)
        raise ToolError(f"these arguments do not work: {type(e).__name__}: {str(e)[:120]}") from None
    for n in after:
        if taste.broken(after[n]) > (taste.broken(before[n]) if n in before else 0):
            why = next((x["msg"] for x in after[n]["issues"] if x["severity"] == "fail"), "words no longer fit")
            d.back(was)
            raise ToolError(f"taken back, page {n} would break: {why[:140]}")
    d.past.append(was)
    at = "" if not t["page"] else f"第 {args['page']} 页：" if d.lang == "zh" else f"page {args['page']}: "
    d.steps.append(at + said)
    return said


def undo(d: Deck) -> str:
    if not d.past:
        raise ToolError("nothing to take back")
    d.back(d.past.pop())
    return "took back: " + d.steps.pop()


# ------------------------------------------------------------------ what the model sees, and the loop

SYSTEM = """You improve a finished presentation with tools. You see pages with their blocks, what is measured on them and what each block can become. Think like a strong designer and an honest analyst.
Language of words on the page: LANG.
- Do what the person asks, all of it, and nothing they did not ask for. When they only say "better", fix what is measured as wrong, then the weakest page.
- Choose by the data: count, order, time, parts of a whole. Six parts need six places. Differences too small to see in bars want a lollipop or a line. A figure that decides stands out.
- After a change look at the neighbours: blocks beside each other should match in weight, and no two charts of a page have the same form.
- Every figure must stand in the facts. Need another one: `table` for the project's own tables, `web` for public facts.
- A step that does harm is taken back and you are told why: try another way, not the same one.
- Send 1 to 4 calls at a time. When it is right, send no calls and done true.
Tools:
TOOLS
JSON only: {"calls": [{"tool": "", "args": {}}], "say": "one short sentence for the person", "done": false}"""


def told() -> str:
    return "\n".join(f"- {n}({', '.join(f'{k}: {v}' for k, v in t['args'].items())}): {t['about']}" for n, t in TOOLS.items())


def view(d: Deck, only: list[int] | None = None) -> str:
    """The pages as the model reads them."""
    rep, out = d.measure(only), []
    for n, s in rep.items():
        p, j = d.page(n), taste.judge(s)
        out.append(f"PAGE {n}: {p['title']}\n  message: {p.get('message') or '-'}\n  takeaway: {p.get('takeaway') or '-'}")
        at = {b.get("j"): b["box"] for b in s.get("boxes") or []} if isinstance(s.get("boxes"), list) else {}
        for i, b in enumerate(p["blocks"]):
            can = [f for f, _ in V.forms(V.matter(_bare(b)), 2.0) if f != V.form(b)][:7]
            body = json.dumps({k: v for k, v in _bare(b).items() if k not in ("src",)}, ensure_ascii=False)
            out.append(f"  block {i}: {V.form(b)}, {fit.count(b)} parts" + (f", box {at[i][2]}x{at[i][3]}" if i in at else "") + f", can become: {', '.join(can) or '-'}\n    {body[:900]}")
        wrong = [f"{x['rule']}: {x['msg'][:130]}" for x in s.get("issues") or [] if x["severity"] == "fail" or x["rule"] in ("empty_area", "coverage", "shrunk", "sparse", "too_much")][:5] + [x["say"] for x in j["faults"]][:3]
        out.append("  measured: " + ("; ".join(wrong) or "nothing wrong"))
        out.append("  look at the rendered picture of this page, not the measurements alone")
    return "\n".join(out)


def _page_shots(d: Deck, only: list[int] | None = None) -> list[bytes]:
    """Rendered pictures of the pages the model is asked to repair."""
    try:
        s = d.spec()
        first = len(s["slides"]) - len(d.pages)
        want = [n - 1 - d.first + first for n in (only or range(d.first + 1, d.first + 1 + len(d.pages)))]
        want = [i for i in want if 0 <= i < len(s["slides"])]
        pics = engine.preview(s, want, 960).get("images") or {}
        return [pics[i] for i in want if i in pics]
    except Exception:
        return []


def work(d: Deck, wish: str, ask: Callable, only: list[int] | None = None, rounds: int = ROUNDS, log=lambda t: None) -> dict:
    """The loop. -> {"steps", "say", "tried": [what was refused], "done"}"""
    system = SYSTEM.replace("LANG", pagewise.LANGS.get(d.lang, d.lang)).replace("TOOLS", told())
    facts = lambda: "\n".join(f"{f['id']} {f['text'][:240]}" for f in d.facts[:60])      # noqa: E731
    past, tried, say, done, n = [], [], "", False, 0
    for _ in range(rounds):
        prompt = (f"The person says: {wish}\n\nThe deck: {d.plan.get('title') or ''} ({len(d.pages)} content pages; design: {json.dumps(suite.only(d.style), ensure_ascii=False)})\n{view(d, only)}\n\nFacts:\n{facts()}"
                  + ("\n\nWhat happened so far:\n" + "\n".join(past[-14:]) if past else "")
                  + "\n\nThe attached pictures are the rendered pages. Fix only the parts that fail on them.")
        shots = _page_shots(d, only)
        try:
            got: Any = ask(system, prompt, "calls", shots) if shots else ask(system, prompt, "calls")
        except TypeError:
            got = ask(system, prompt, "calls")
        got = got if isinstance(got, dict) else {}
        say = str(got.get("say") or say)[:160]
        calls = [c for c in got.get("calls") or [] if isinstance(c, dict) and c.get("tool")][:4]
        for c in calls:
            n += 1
            if n > CALLS:
                break
            log(f"用工具：{c['tool']}" if d.lang == "zh" else f"using {c['tool']}")
            short = json.dumps(c.get("args") or {}, ensure_ascii=False)[:200]
            try:
                past.append(f"{c['tool']}({short}): done, {call(d, str(c['tool']), c.get('args'))[:600]}")
            except ToolError as e:
                past.append(f"{c['tool']}({short}): NOT done, {e}")
                tried.append(f"{c['tool']}: {e}")
        if not calls or n >= CALLS:
            done = not calls
            break
        if got.get("done") and not any("NOT done" in x for x in past[-len(calls):]):
            done = True
            break
        if only:                                    # pages may have moved
            only = [p for p in only if 0 <= p - 1 - d.first < len(d.pages)] or None
    return {"steps": d.steps, "say": say, "tried": tried, "done": done, "calls": n}


# ------------------------------------------------------------------ the same tools for another agent (MCP over stdio)

def _schema(args: dict[str, str]) -> dict:
    kinds = {"int": {"type": "integer"}, "number": {"type": "number"}, "str": {"type": "string"}}
    return {"type": "object", "properties": {k: kinds.get(v.rstrip("?"), {"description": v.rstrip("?")}) for k, v in args.items()}, "required": [k for k, v in args.items() if not v.endswith("?")]}


def answer(d: Deck, m: dict, save: Callable[[Deck], str]) -> dict | None:
    """One JSON-RPC message of an MCP client -> the reply, or None for a notification."""
    if "id" not in m:
        return None
    ok = lambda r: {"jsonrpc": "2.0", "id": m["id"], "result": r}      # noqa: E731
    how, p = m.get("method"), m.get("params") or {}
    if how == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "deck-engine", "version": "1"}})
    if how == "ping":
        return ok({})
    if how == "tools/list":
        own = [("look", "The pages with their blocks, what each can become and what is measured as wrong.", {"page": "int?"}), ("undo", "Take the last step back.", {}), ("save", "Write the deck to its files.", {})]
        return ok({"tools": [{"name": n, "description": a, "inputSchema": _schema(g)} for n, a, g in [*own, *((n, t["about"], t["args"]) for n, t in TOOLS.items())]]})
    if how == "tools/call":
        name, args = p.get("name"), p.get("arguments") or {}
        try:
            text = view(d, [args["page"]] if args.get("page") else None) if name == "look" else undo(d) if name == "undo" else save(d) if name == "save" else call(d, str(name), args)
            return ok({"content": [{"type": "text", "text": text}]})
        except ToolError as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
    return {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"unknown method {how}"}}


def open_run(rd: Path) -> Deck:
    """A finished deck of the studio, with the facts of its project."""
    g = json.loads((rd / "pages.json").read_text("utf-8"))
    f = rd.parent.parent / "facts.json"
    facts = json.loads(f.read_text("utf-8")).get("items") or [] if f.is_file() else []
    db = next(iter(rd.parent.parent.glob("**/*.db")), None)
    return Deck(g["pages"], g["plan"], g["lang"], g["style"], g["seed"], g["source"], facts, {}, g["first"], db)


def blank(lang: str = "en", pack: str = "consult") -> Deck:
    """An empty harness deck. create or add_page fills it. MCP can start with no run folder."""
    return Deck([], {"title": "", "subtitle": "", "meta": []}, lang, {"pack": pack}, 0, "mcp", [], {}, 1)


def main(argv=None) -> int:
    import sys
    import tempfile
    a = list(argv if argv is not None else sys.argv[1:])
    if a[:1] == ["tools"]:
        print(told())
        return 0
    if a[:1] != ["mcp"]:
        print("python -m deck_engine.studio.agent tools | mcp [RUN_FOLDER]", file=sys.stderr)
        return 2
    if len(a) == 2:
        if not (Path(a[1]) / "pages.json").is_file():
            print("python -m deck_engine.studio.agent tools | mcp [RUN_FOLDER]", file=sys.stderr)
            return 2
        rd = Path(a[1])
        d = open_run(rd)
    else:
        rd = Path(tempfile.mkdtemp(prefix="deck-engine-agent-"))
        d = blank()

    def save(x: Deck) -> str:
        s = x.spec()
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "pages.json").write_text(json.dumps({"pages": x.pages, "plan": x.plan, "lang": x.lang, "style": x.style,
                                                    "seed": x.seed, "source": x.source, "first": x.first},
                                                   ensure_ascii=False), "utf-8")
        (rd / "agent.json").write_text(json.dumps(s, ensure_ascii=False), "utf-8")
        (rd / "agent.pptx").write_bytes(engine.render(s, formats=("pptx",))["files"]["deck.pptx"])
        return f"written: {rd / 'agent.pptx'}"
    for ln in sys.stdin:
        if not ln.strip():
            continue
        try:
            r = answer(d, json.loads(ln), save)
        except ValueError:
            r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}
        if r is not None:
            print(json.dumps(r, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
