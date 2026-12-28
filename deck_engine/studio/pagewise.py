"""A deck without a sample: planned once, then written page by page, so a small model answers short questions.

plan      claims in order, each with its facts and with what kind of thing it shows (trend, roles, cause, ...)
write     one page at a time, side by side: only the forms that fit that page are named, with their fields
prove     code: every figure of a page stands in the facts it names; what is not proved goes back once, then it is left out
compose   the model invents a canvas; craft.py scores alignment, spacing, hierarchy, density, readability
arrange   code fallback when compose misses; a page that does not fit gets another arrangement before anybody cuts words
vary      code: a form that comes back too often becomes a sister form with the same content (deck_engine/visuals.py)
check     the engine's own governance; a page that still fails goes back to the model with exact budgets
designs   several distinct layouts per request (DECK_STUDIO_DESIGNS, default 3); the person picks

The result is an engine spec: native charts and tables, editable in the studio, every visual can be swapped.
The model is the caller's ask(system, prompt, needed key) -> dict; this file calls none itself.
"""
from __future__ import annotations

import base64
import copy
import io
import json
import logging
import os
import re
import time
from pathlib import Path

from .. import engine, visuals
from . import budget, deck_like

LOG = logging.getLogger(__name__)
SAID = {"min_font": "有字偏小", "overflow": "有字放不下", "offslide": "有内容出了页面", "contrast": "有字看不清", "shrunk": "字太多，缩小了", "title": "标题太长"}
LANGS = {"zh": "Simplified Chinese", "en": "English"}
PAGE_KINDS = ("content", "statement", "section")
MOST = 24
COVERS = (("", "wash"), ("horizon", "split"), ("", "split"), ("mountains", "split"), ("stage-beam", "split"), ("sky-clouds", "split"), ("skyline", "split"))      # "": the CC0 photo; the rest is drawn by the engine
# the red work-report family: a new deck is Huawei red (owner, 23 Dec), "another look" goes on to the next, a project keeps its look. A look is a pack with its own way to set the key message
# and the page ground: with one frame for all, decks of different subjects read as one template
HOW = {"huawei-red": {"msg_style": "rail", "bg_tone": "white"}, "huawei-review": {"msg_style": "bar", "bg_tone": "white"},
       "hw-report": {"msg_style": "line", "bg_tone": "cool"}, "hw-vivid": {"msg_style": "bar", "bg_tone": "cool", "palette": "vivid"}}
LOOKS = tuple(HOW)          # Huawei family: a choice, not the only packs the front page may use
SAID_EN = {"min_font": "text is too small", "overflow": "text does not fit", "offslide": "content is off the page",
           "contrast": "text is hard to read", "shrunk": "text was shrunk to fit", "title": "the title is too long",
           "overlap": "text overlaps", "text_overlap": "text overlaps", "empty": "a large empty region"}
CRAFT_RULES = ("min_font", "shrunk", "overflow", "overlap", "text_overlap", "offslide", "contrast", "readability", "empty")
# Last-resort skeletons when the model does not propose enough distinct concepts.
SPLITS = (
    "Title across the top; main visual left two-thirds; a narrow evidence rail on the right; takeaway as a full-width band.",
    "A left title-and-message rail about 28 percent wide; content stacked on the right; kicker at the top of the rail.",
    "A top KPI strip; two equal columns below; takeaway at the foot; no left rail.",
)


def _pack_key(s: str) -> str:
    return re.sub(r"[\s_]+", "-", (s or "").strip().lower())


def _pack_hit(name: str, blob: str) -> bool:
    """Whole pack/preset name, hyphens and spaces the same. 'consult' does not match consulting-light."""
    nk = _pack_key(name)
    if not nk:
        return False
    pat = r"(?<![a-z0-9])" + re.escape(nk).replace("\\-", r"[\s_-]+") + r"(?![a-z0-9])"
    return bool(re.search(pat, blob or "", re.I))


def pack_of(request: str = "", lang: str = "zh", given: str | None = None) -> str | None:
    """The pack or preset named in the request. None: caller keeps its default (Huawei stays a choice)."""
    from ..style import list_packs
    from .. import presets as PR
    names = [p["name"] for p in list_packs("deck")]
    hit = set(names)
    if given:
        g = str(given).strip()
        if g in hit:
            return g
        gk = _pack_key(g)
        for n in names:
            if _pack_key(n) == gk:
                return n
        pre = PR.PRESETS.get(g) or PR.PRESETS.get(gk)
        if pre and pre.get("pack") in hit:
            return pre["pack"]
    blob = f"{request or ''} {given or ''}"
    for n in sorted(names, key=lambda x: -len(x)):
        if _pack_hit(n, blob):
            return n
    for name, pre in sorted(PR.PRESETS.items(), key=lambda kv: -len(str(kv[0]))):
        if _pack_hit(str(name), blob) and (pre.get("pack") or "") in hit:
            return pre["pack"]
    return None


def pack_cycle() -> list[str]:
    """Huawei family first, then every other deck pack, for 'another look'."""
    from ..style import list_packs
    names = [p["name"] for p in list_packs("deck")]
    return [n for n in LOOKS if n in names] + [n for n in names if n not in LOOKS]

PLAN = """You plan a work presentation for busy managers of a large company. Dense pages, plain words, the conclusion first.
Language of everything you write: LANG.
You get what the person asked for (often short or clumsy: work out what they really need), what is known about them, the collected facts (H1, H2 ...) and their pictures (P1 ...).
RULES
- First page after the cover: the answer, with the strongest figures. Last page: what is decided or done next, by whom, by when.
- One claim per page. "title" is a full sentence with a result or a figure, at most 30 Chinese characters or 14 English words. Never a topic label.
- "facts": every fact the page uses, the strongest first, 4 to 12 of them; points that belong together share a page. No fact carries two pages. Every fact that matters to the request has a page.
- A fact marked [data] is a small table: it is the main visual of exactly one page (trend, compare, share ...), never retold in words and never repeated on another page. A table the plan left out still gets a page of its own. A fact marked [sum] was worked out for you: use it where the decision is made.
- "shows": what the page shows, 1 to 3 of these words, the main one first: FAMILIES
  Choose by the facts, not by habit: dated steps are a schedule; steps with people are roles; reasons are a cause; if-then rules are a decision; two options are versus; parts of a system are a structure.
  Two pages in a row never have the same main word. A deck of 8 pages or more uses at least 5 different main words. No figures in the papers is no problem: use process, roles, decision, structure, cause, versus, schedule.
- "pics": pictures that prove or show the page's claim; a picture is used once.
- PAGES
- Papers that disagree: a note, a minute or a mail says it rose, fell, kept falling or was the best, and the table of figures shows otherwise. Check every such word against the table, month by month. The table counts: write what it shows, never repeat the wrong word on any page (cover and contents too), and say once, on the page about it, that the two differ and who should confirm.
- Honest: a plan is a plan, an estimate is an estimate, what failed is said the way the papers say it.
"meta": 2 to 4 cells for the cover (who, department, date), only what the facts say.
"asks": at most 4 questions only the person can answer and the deck really needs, each with 2 to 4 likely answers.
JSON only: {"title": "", "subtitle": "", "meta": [{"label": "", "value": ""}], "pages": [{"chapter": "", "title": "", "point": "what the reader must remember", "facts": ["H1"], "shows": ["trend"], "pics": []}], "asks": [{"q": "", "options": [""]}]}"""

WRITE = """You write one page of a work presentation for managers. The engine draws it; you give words, figures and the form of each visual.
Language: LANG. Plain words, short lines, result before activity. No slogans, no long dashes.
You get the page's job, its facts (H1 ...) and its pictures.
THE PAGE
- "title": one full sentence with the result, at most 30 Chinese characters or 14 English words. "subtitle": scope, period or unit in one short line. "message": why it matters, one sentence of at most 45 characters.
- "blocks": 2 to 4 blocks, the main visual first. The main visual is one of the forms under MAIN. The others add what it does not say: key figures, reading notes, a table, cards. Never the same facts twice.
- Together 250 to 450 Chinese characters (or 130 to 230 English words) on the page: full, but every line short. A label has at most 10 characters, a point at most 24, the text of a card 20 to 55, a table cell at most 22.
- "takeaway": one sentence with what follows from the page.
- "notes": what the speaker says, 2 to 4 sentences.
- A fact marked [data] is a table of figures. Draw it as a chart (not a second table of the same numbers) and put its id in "src". Leave values empty: the engine fills them from that fact. Do not invent a number. Do not put two series of different units on one axis.
- A card or KPI that has an icon uses one from the form list. On a dense review, most cards and KPIs have an icon.
- Words like rose, fell, N months in a row, highest or lowest must match the figures in the facts. Where a sentence of a paper says otherwise, the figures count, and the page says that the two differ.
- Two figures alone are no chart: use tiles or versus.
- Every block has "src": the facts it uses. Title, message and takeaway use those facts. Headings and rewording of the facts are fine. Do not invent a claim the facts do not support. Every figure on the page stands in those facts, written the same way. Leave "delta" empty: the engine computes it from the current value and the cited baseline. Do not mix percent with percentage points.
- A picture is a block: {"type": "image", "pic": "P1", "caption": "", "src": ["H2"]}.
FORMS (use the fields exactly as shown)
@MAIN@
@OTHERS@
JSON only: {"title": "", "subtitle": "", "message": "", "blocks": [{"type": "", "src": ["H1"]}], "takeaway": "", "notes": ""}"""

FIX = """You repair one page of a work presentation. You get the page as JSON and what is wrong with it. Change only what is wrong, keep the rest word for word, keep the same fields.
Language: LANG. Figures only from the facts. To shorten: cut filler words first, then the weakest item; never cut a figure in half.
JSON only, the whole page in the same shape: {"title": "", "subtitle": "", "message": "", "blocks": [], "takeaway": "", "notes": ""}"""

GROUND = """You check claims against the facts each one cites. A heading or a rewording of a cited fact is supported, in any language. A growth, rise, fall or percent change must match the cited numbers. Invented currency or a figure not in the cited facts is unsupported. Mark a claim unsupported only when the cited facts do not say it, even in other words.
JSON only: {"bad": [0]}"""

DESIGN = """Design one 1920x1080 work-report page as a free canvas. You invent the skeleton: title and message may sit anywhere (top, left rail, over a panel); you may add filled panels, rounded cards, a takeaway band, connectors as thin rectangles; you may set type size, weight, colour and fill from the palette; you may change a block's visual form to one listed under also.
Do not rewrite words or figures. Do not drop a piece of content. Every block i appears once as a box with "i". Every chrome role this page has (title, subtitle, message, takeaway, kicker, source) MUST appear once as a box with "role", in free space, not on top of a block. Boxes must not overlap.
Type: title 28-40 px, message/subtitle/takeaway 16 or more, source 14. A table box is at least 0.28 wide (0.10 per column). A cards box is tall enough for its body at 14px (the engine will not shrink below 14). Size every box to its content.
Language: LANG.
HINT
Palette (only these #RRGGBB): PALETTE
Inspiration (copy density and anatomy, never words): TIPS
JSON only: {"boxes": [
  {"role": "kicker", "x": 0.05, "y": 0.04, "w": 0.4, "h": 0.04, "size": 16, "color": "#C7000B"},
  {"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.10, "size": 36, "bold": true},
  {"role": "subtitle", "x": 0.05, "y": 0.18, "w": 0.9, "h": 0.04, "size": 16},
  {"role": "panel", "x": 0.04, "y": 0.24, "w": 0.92, "h": 0.58, "fill": "#F6F7F8", "shape": "round"},
  {"i": 0, "x": 0.06, "y": 0.28, "w": 0.56, "h": 0.50, "form": ""},
  {"role": "takeaway", "x": 0.05, "y": 0.86, "w": 0.9, "h": 0.07, "fill": "#FDF0F1", "size": 18},
  {"role": "source", "x": 0.05, "y": 0.955, "w": 0.9, "h": 0.03, "size": 14}
]}"""

DIRECTIONS = """Propose N contrasting layout concepts for these work-report pages. Each concept is a different skeleton: where the title sits, how the page splits, which block is large, where kicker/subtitle/source live. Not a recolour and not a 0.01 nudge. No named templates.
Pages: PAGES
JSON only: {"concepts": [{"name": "short name", "idea": "one sentence"}]}"""

# alt decks may differ in page chrome without changing LOOKS (test_every_look still 4)
KNOBS = (
    {},
    {"bg_tone": "cool", "msg_style": "bar"},
    {"bg_tone": "white", "msg_style": "rail"},
    {"bg_tone": "warm", "title_style": "number"},
    {"bg_tone": "cool", "msg_style": "line"},
    {"bg_tone": "white", "msg_style": "plain"},
)

# keys whose words or numbers are not content
STYLE = {"type", "chart", "diagram", "style", "src", "pic", "icon", "tone", "kind", "format", "key", "id", "from", "to", "lane", "decimals", "highlight", "totals", "start", "end", "at", "col", "weight", "col_weight", "across",
         "panel", "check", "current", "active", "connect", "numbered", "cards", "quadrants", "x", "y", "align", "width", "better", "targets_label", "image", "legend", "labels", "axis", "zero", "size"}


def leaves(o, path=()):
    """Every word and figure a reader sees, with its place."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("values", "targets") and isinstance(v, list):
                for i, x in enumerate(v):
                    if isinstance(x, bool) or x is None or x == "":
                        continue
                    yield path + (k, i), x
            elif k == "value" and isinstance(v, (int, float)) and not isinstance(v, bool):
                yield path + (k,), v
            elif k == "flows" and isinstance(v, list):
                yield from ((path + (k, i, "value"), f.get("value")) for i, f in enumerate(v) if isinstance(f, dict))
            elif k not in STYLE:
                yield from leaves(v, path + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from leaves(v, path + (i,))
    elif isinstance(o, str) and o.strip() or isinstance(o, (int, float)) and not isinstance(o, bool):
        yield path, o


def _drop_point(b: dict, i: int) -> bool:
    """Drop category i and its values. The rest of the chart stays."""
    hit = False
    for key in ("categories", "values", "targets"):
        if isinstance(b.get(key), list) and i < len(b[key]):
            b[key][i] = None
            hit = True
    for s in b.get("series") or []:
        if isinstance(s, dict):
            for key in ("values", "targets"):
                if isinstance(s.get(key), list) and i < len(s[key]):
                    s[key][i] = None
                    hit = True
    return hit


def _drop(b: dict, path: tuple) -> bool:
    """Takes the smallest whole thing with an unproved figure out: a point, an item, a row. False: the block itself must go."""
    if not path:
        return False
    if path[0] in ("values", "targets") and isinstance(path[-1], int):
        return _drop_point(b, path[-1])
    if path[0] == "series" and len(path) >= 4 and path[2] in ("values", "targets") and isinstance(path[3], int):
        ser = b.get("series")
        if not (isinstance(ser, list) and isinstance(path[1], int) and path[1] < len(ser)):
            return False
        s = ser[path[1]]
        key, i = path[2], path[3]
        if not (isinstance(s, dict) and isinstance(s.get(key), list) and i < len(s[key])):
            return False
        s[key][i] = None
        left = [v for v in s[key] if v is not None and v != ""]
        if len(left) < 2 and len(ser) >= 2:
            ser[path[1]] = None
        return True
    if path[0] == "series" and len(path) == 2 and isinstance(path[1], int):
        ser = b.get("series")
        if isinstance(ser, list) and len(ser) >= 2:
            ser[path[1]] = None
            return True
        return False
    at, cut = b, None
    for i, k in enumerate(path):
        if isinstance(at, list) and path[i - 1] in ("items", "points", "steps", "rows", "phases", "stages", "branches", "bones", "levels", "nodes", "rings", "facts", "layers"):
            cut = (at, k)
        at = at[k] if at is not None else None
    if not cut or len(cut[0]) < 2 or path[0] == "nodes":
        return False
    cut[0][cut[1]] = None
    return True


def _clean(o, keep_none=False):
    if isinstance(o, dict):
        return {k: _clean(v, keep_none=k in ("values", "targets")) for k, v in o.items() if v is not None}
    if isinstance(o, list):
        if keep_none:
            return [_clean(v) for v in o]
        return [_clean(v) for v in o if v is not None]
    return o


def _pad_series(b: dict) -> dict:
    """Every series as long as the categories, so a short series cannot crash a draw."""
    cats = list(b.get("categories") or [])
    ser = b.get("series")
    if isinstance(ser, list) and ser:
        n = len(cats) or max((len((s or {}).get("values") or []) for s in ser if isinstance(s, dict)), default=0)
        if not cats:
            b["categories"] = [str(j + 1) for j in range(n)]
            cats = b["categories"]
        for s in ser:
            if isinstance(s, dict):
                v = list(s.get("values") or [])
                s["values"] = (v + [None] * n)[:n]
        return b
    vals = b.get("values")
    if isinstance(vals, list) and cats and len(vals) != len(cats):
        n = len(cats)
        b["values"] = (list(vals) + [None] * n)[:n]
    return b


def _align_chart(b: dict) -> dict | None:
    """After a point is dropped, keep matching lengths. One leftover value becomes a tile."""
    b = _pad_series(b)
    cats = list(b.get("categories") or [])
    ser = b.get("series")
    if isinstance(ser, list) and ser:
        n = len(cats)
        keep_s = []
        for s in ser:
            if not isinstance(s, dict):
                continue
            left = [v for v in (s.get("values") or []) if v is not None and v != ""]
            if len(left) >= 2 or len(ser) == 1:
                keep_s.append(s)
        b["series"] = keep_s or [s for s in ser if isinstance(s, dict)]
        if n < 2:
            s0 = b["series"][0] if b["series"] else {}
            items = [{"label": str(c), "value": v} for c, v in zip(cats, s0.get("values") or []) if v is not None]
            return {"type": "kpis", "title": b.get("title") or "", "items": items,
                    "src": b.get("src"), "facts": b.get("facts")} if items else None
        return b
    vals = b.get("values")
    if isinstance(vals, list) and cats:
        keep = [i for i in range(min(len(cats), len(vals))) if vals[i] is not None]
        b["categories"], b["values"] = [cats[i] for i in keep], [vals[i] for i in keep]
        n = len(b["categories"])
        if n < 2:
            items = [{"label": str(c), "value": v} for c, v in zip(b["categories"], b["values"])]
            return {"type": "kpis", "title": b.get("title") or "", "items": items,
                    "src": b.get("src"), "facts": b.get("facts")} if items else None
    return b


def _plain_title(t) -> str:
    return re.sub(r"^#+\s*", "", str(t or "")).strip()


def _proved_title(pg: dict, pr: deck_like.Proof, every: list, where: str) -> str:
    """A title the facts support: never empty. Fallback is the planned title, never a markdown heading."""
    planned = _plain_title(pg.get("planned") or (pg.get("std") or {}).get("title") or "")
    if planned and pr.ok(planned, every, f"{where} title"):
        return planned
    for k in ("message", "takeaway", "subtitle"):
        t = str(pg.get(k) or "").strip()
        if t and pr.ok(t, every, f"{where} {k}"):
            return t
    if planned:
        return planned
    for b in pg.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        t = str(b.get("title") or "").strip()
        if t and pr.ok(t, b.get("src") or every, f"{where} title"):
            return t
    for i in every or list(pr.facts):
        f = pr.facts.get(i) or {}
        t = _plain_title(str(f.get("text") or "").split("\uff1a")[0].split(":")[0])
        if t.startswith("#") or not t:
            continue
        if pr.ok(t, [i], f"{where} title"):
            return t[:80]
    return _plain_title(pg.get("point") or pg.get("chapter") or "") or "Overview"


def prove(pg: dict, pr: deck_like.Proof, where: str, last: bool) -> list[str]:
    """Checks a page in place. What is not proved is named; on the last round it is also taken out."""
    n0, every = len(pr.off), sorted({i for b in pg.get("blocks") or [] if isinstance(b, dict) for i in b.get("src") or []})
    blocks = []
    for j, b in enumerate(pg.get("blocks") or []):
        if not isinstance(b, dict):
            continue
        keep = True
        for path, v in list(leaves(b)):
            text = deck_like._num(v) if isinstance(v, (int, float)) else v
            if not pr.ok(text, b.get("src") or every, f"{where} block {j + 1}") and last and keep:
                keep = _drop(b, path)
        if keep:
            b = _clean(b)
            if b.get("type") == "chart" or b.get("chart"):
                b = _align_chart(b)
                if not b:
                    continue
            blocks.append(b)
    pg["blocks"] = blocks
    if pg.get("title") and not pr.ok(pg["title"], every, f"{where} title") and last:
        stripped = re.sub(r"[，,：:]?[^，,：:]*\d[^，,：:]*", "", pg["title"]).strip(" ，,:-")
        pg["title"] = stripped if stripped and pr.ok(stripped, every, f"{where} title") else _proved_title(pg, pr, every, where)
    for k in ("subtitle", "message", "takeaway"):
        if pg.get(k) and not pr.ok(pg[k], every, f"{where} {k}") and last:
            pg[k] = ""
    if not str(pg.get("title") or "").strip():
        pg["title"] = _proved_title(pg, pr, every, where)
    return [f'"{o["text"][:70]}": {o["why"]}' for o in pr.off[n0:]]


_PAIR = re.compile(r"(.+?)\s*[=:：]\s*([+-]?\d[\d,]*(?:\.\d+)?%?)")
_NUM = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?")


def parse_data(text: str) -> dict | None:
    """A [data] fact -> categories/values or series. Only a markdown table with a header
    row, or a clean label:value list. Anything else is None (no guess from prose)."""
    from .. import visuals
    raw = str(text or "").strip()
    if not raw:
        return None
    title, sep, body = raw.partition("\uff1a")
    if not sep:
        title, sep, body = raw.partition(":")
    if not sep:
        body, title = raw, ""
    title, body = title.strip(), body.strip()
    md = _md_table(raw) or _md_table(body)
    if md:
        if title and not md.get("title"):
            md["title"] = title
        return md
    return _pair_table(title, body) or _pair_table(title, raw)


def _md_table(text: str) -> dict | None:
    """Pipe table with a header row and a dash separator. None if that shape is missing."""
    from .. import visuals
    lines = [ln.strip() for ln in str(text or "").splitlines() if "|" in ln]
    if len(lines) < 3:
        return None
    rows = []
    for ln in lines:
        i = ln.find("|")
        rows.append([c.strip() for c in ln[i:].strip().strip("|").split("|")])
    head, sep, data = rows[0], rows[1], rows[2:]
    if len(head) < 2 or not data:
        return None
    if not all(re.fullmatch(r":?-{1,}:?", (c or "-").replace(" ", "")) for c in sep):
        return None
    width = len(head)
    data = [(r + [""] * width)[:width] for r in data if any(c.strip() for c in r)]
    if not data:
        return None
    cats = [r[0] for r in data]
    series = []
    for i, name in enumerate(head[1:], 1):
        vals = [visuals._num(r[i]) for r in data]
        if any(v is None for v in vals):
            continue
        series.append({"name": name or f"s{i}", "values": vals})
    if not series:
        return None
    out = {"title": "" if visuals._num(head[0]) else (head[0] or ""), "categories": cats}
    if len(series) == 1:
        out["values"] = series[0]["values"]
    else:
        out["series"] = series
    return out


def _pair_table(title: str, body: str) -> dict | None:
    """label = value or label: value items, one number each. Aligned keys become series."""
    from .. import visuals
    chunks = [x.strip() for x in re.split(r"[；;]\s*", body) if x.strip()] or [body.strip()]
    rows = [r for r in (_PAIR.findall(c) for c in chunks) if r]
    if not rows:
        rows = [r for r in [_PAIR.findall(body)] if r]
    if not rows or any(visuals._num(b) is None for r in rows for _, b in r):
        return None
    if all(len(r) == 1 for r in rows) and len(rows) >= 2:
        return {"title": title, "categories": [a.strip() for r in rows for a, _ in r],
                "values": [visuals._num(b) for r in rows for _, b in r]}
    if len(rows) >= 2 and all(len(r) >= 2 for r in rows):
        keys = [a.strip(" ，,") for a, _ in rows[0]]
        if keys and all([a.strip(" ，,") for a, _ in r] == keys for r in rows):
            return {"title": title, "categories": [str(i + 1) for i in range(len(rows))],
                    "series": [{"name": k, "values": [visuals._num(r[i][1]) for r in rows]}
                               for i, k in enumerate(keys)]}
    pairs = [p for r in rows for p in r]
    if len(rows) == 1 and len(pairs) >= 2:
        return {"title": title, "categories": [a.strip() for a, _ in pairs],
                "values": [visuals._num(b) for _, b in pairs]}
    return None


def fill_chart(b: dict, parsed: dict) -> dict:
    """Put the [data] figures on the chart the model chose. Categories the model named are kept when they match."""
    cats, vals, series = parsed.get("categories") or [], parsed.get("values"), parsed.get("series")
    want = b.get("categories") or cats
    if cats and isinstance(vals, list) and vals and not isinstance(vals[0], list):
        by = {str(c): v for c, v in zip(cats, vals)}
        if want and all(str(c) in by for c in want):
            b["categories"], b["values"] = list(want), [by[str(c)] for c in want]
        else:
            b["categories"], b["values"] = cats, vals
        b.pop("series", None)
    elif series:
        b["categories"] = cats or b.get("categories") or []
        b["series"] = series
        b.pop("values", None)
    elif isinstance(vals, list) and b.get("categories") and len(vals) == len(b["categories"]):
        b["values"] = vals
        b.pop("series", None)
    return b


def fill_table(b: dict, parsed: dict) -> dict:
    if parsed.get("rows") and parsed.get("columns"):
        rows = parsed["rows"]
        if not any(str(v or "").strip() for r in rows for v in (r.values() if isinstance(r, dict) else r)):
            return b
        b["columns"], b["rows"] = parsed["columns"], rows
        return b
    cats, vals = parsed.get("categories") or [], parsed.get("values") or []
    if cats and vals and not isinstance(vals[0], list) and any(v is not None and str(v).strip() for v in vals):
        b["columns"] = [{"key": "a", "label": parsed.get("title") or ""}, {"key": "b", "label": "", "format": "num"}]
        b["rows"] = [{"a": c, "b": v} for c, v in zip(cats, vals)]
    return b


def bind_block(b: dict, facts: dict) -> dict:
    """Charts and tables take their numbers from the cited [data] fact; the model only chose the form."""
    src = [i for i in (b.get("src") or b.get("facts") or []) if i in facts]
    data = next((facts[i] for i in src if facts[i].get("type") == "data"), None)
    if not data:
        return b
    parsed = parse_data(data.get("text") or "")
    if not parsed:
        return b
    t = b.get("type")
    if t == "chart" or b.get("chart"):
        return fill_chart(b, parsed)
    if t == "table":
        return fill_table(b, parsed)
    return b


def bind_page(got: dict, facts: dict) -> dict:
    got = dict(got or {})
    got["blocks"] = [bind_block(b, facts) if isinstance(b, dict) else b for b in got.get("blocks") or []]
    return got


def asked_pages(request: str = "", pages: int | None = None) -> int | None:
    """The page count the person asked for, from the argument or the request text."""
    if pages:
        try:
            n = int(pages)
            if 1 <= n <= MOST:
                return n
        except (TypeError, ValueError):
            pass
    m = re.search(r"(\d{1,2})\s*-?\s*(?:页|pages?\b)", request or "", re.I)
    if m:
        n = int(m.group(1))
        if 2 <= n <= MOST:
            return n
    return None


def _cover_title(plan: dict | None, facts: list[dict], request: str = "") -> str:
    """Cover title from a planned title or the notes, never the request text."""
    req = str(request or "").strip()
    t = str((plan or {}).get("title") or "").strip()
    if t and t not in req and (not req or t[:24] not in req):
        return t[:80]
    for f in facts or []:
        line = str(f.get("text") or "").strip().split("\n")[0].strip()
        if line and line not in req and (not req or line[:24] not in req):
            return line[:80]
    return "Overview"


def floor_plan(facts: list[dict], request: str, n: int | None = None) -> dict:
    """Pages from the facts when the model did not plan any. Honours a requested page count."""
    facts = list(facts or [])
    pages = []
    if n and facts:
        n = min(max(int(n), 1), MOST)
        q, r = divmod(len(facts), n)
        i = 0
        for k in range(n):
            take = q + (1 if k < r else 0)
            chunk = facts[i:i + take] or facts[i % len(facts):i % len(facts) + 1]
            i += take
            pages.append({"chapter": "", "title": str((chunk[0].get("text") if chunk else "") or "Overview")[:80],
                          "point": "", "facts": [f["id"] for f in chunk], "shows": ["points"], "pics": []})
    else:
        step = 6
        for i in range(0, max(len(facts), 1), step):
            chunk = facts[i:i + step] or facts[:1]
            pages.append({"chapter": "", "title": str((chunk[0].get("text") if chunk else "") or "Overview")[:80],
                          "point": "", "facts": [f["id"] for f in chunk], "shows": ["points"], "pics": []})
    return {"title": _cover_title({}, facts, request), "subtitle": "", "meta": [], "pages": pages, "asks": []}


def page_from_facts(p: dict, mine: list[dict], pr: deck_like.Proof, i: int) -> dict:
    """A planned page with content taken from the facts assigned to it."""
    blocks, used = [], set()
    for f in mine:
        if f.get("type") != "data":
            continue
        parsed = parse_data(f.get("text") or "")
        if not parsed or len(parsed.get("categories") or []) < 2:
            continue
        b = fill_chart({"type": "chart", "chart": "column", "src": [f["id"]], "title": str(p.get("title") or "")}, parsed)
        if len(b.get("categories") or []) >= 2 and (b.get("values") or b.get("series")):
            blocks.append(b)
            used.add(f["id"])
    hide = _hide_ids(mine, "\n".join(pr.lines.values()))
    items = [_card_item(f, hide) for f in mine if f["id"] not in used]
    if len(items) < 2:
        extra = str(p.get("point") or p.get("title") or (mine[0]["text"] if mine else "") or "Overview")
        while len(items) < 2:
            items.append({"title": str(p.get("chapter") or ""), "text": extra[:180]})
    blocks.append({"type": "cards", "src": [f["id"] for f in mine if f["id"] not in used], "items": items[:8]})
    title = str(p.get("title") or (mine[0]["text"][:60] if mine else "") or "Overview")
    got = {"title": title, "subtitle": "", "message": str(p.get("point") or ""), "takeaway": "", "notes": "",
           "blocks": blocks, "_hide": hide}
    fill_deltas(got)
    prove(got, pr, f"page {i + 1}", True)
    if not str(got.get("title") or "").strip():
        got["title"] = title
    if not got.get("blocks"):
        got["blocks"] = [{"type": "cards", "src": [f["id"] for f in mine], "items": items[:8]}]
    return got


def _unit_of(text: str, fallback: str = "") -> str:
    """The unit a series or category is in: %, a parenthetical, or the chart's unit field."""
    s = str(text or "")
    if "%" in s or re.search(r"\bpct\b|percent", s, re.I):
        return "%"
    m = re.search(r"\(([^)]+)\)", s)
    if m:
        return m.group(1).strip().lower()
    return str(fallback or "").strip().lower()


def _unmix_chart(b: dict) -> dict:
    """Drop series/points whose *named* unit conflicts with the first named unit.
    A series with no unit in its name is kept. A combo keeps two axes."""
    if not isinstance(b, dict) or b.get("chart") == "combo":
        return b

    def keep(rows, name):
        kinds = [_unit_of(name(x), "") for x in rows]
        main = next((k for k in kinds if k), "")
        if not main:
            return rows
        return [x for x, k in zip(rows, kinds) if not k or k == main]

    ser = [s for s in (b.get("series") or []) if isinstance(s, dict)]
    if len(ser) >= 2:
        got = keep(ser, lambda s: s.get("name"))
        if got:
            b["series"] = got
    pts = [p for p in (b.get("points") or []) if isinstance(p, dict)]
    if len(pts) >= 2:
        got = keep(pts, lambda p: p.get("label") or p.get("name") or "")
        if got:
            b["points"] = got
    return b


def _waterfall_baseline(b: dict) -> dict:
    """First bar is the starting level; later same-magnitude values are levels turned into steps."""
    vals = list(b.get("values") or [])
    n = len(vals)
    if n < 2 or any(not isinstance(v, (int, float)) for v in vals):
        if n and 0 not in set(b.get("totals") or []):
            b["totals"] = sorted(set(b.get("totals") or []) | {0, n - 1})
        elif "totals" not in b and n:
            b["totals"] = [0, n - 1]
        return b
    rest = [abs(v) for v in vals[1:-1]] or [abs(v) for v in vals[1:]]
    first = abs(vals[0])
    if first and rest and min(rest) > first * 0.25:
        end = vals[-1]
        b["values"] = [vals[0]] + [vals[i] - vals[i - 1] for i in range(1, n - 1)] + [end]
        b["totals"] = [0, n - 1]
        return b
    b["totals"] = sorted(set(b.get("totals") or []) | {0, n - 1})
    return b


def _delta_text(cur, base, pct_unit: bool, unit: str = "") -> str:
    if not isinstance(cur, (int, float)) or not isinstance(base, (int, float)):
        return ""
    if pct_unit:
        d = cur - base
        n = f"{d:+.0f}" if abs(d - round(d)) < 0.05 else f"{d:+.1f}"
        return n + "pt"
    u = str(unit or "").strip()
    if u and u not in ("%", "pt", "pct"):
        d = cur - base
        n = f"{d:+.0f}" if abs(d - round(d)) < 0.05 else f"{d:+.1f}"
        if " " not in u and len(u) <= 4:
            return n + u
        return f"{n} {u}"
    if not base:
        return ""
    d = (cur - base) / abs(base) * 100
    n = f"{d:+.0f}" if abs(d - round(d)) < 0.5 else f"{d:+.1f}"
    return n + "%"


def _unit_kind(u: str) -> str:
    s = str(u or "").strip().lower().replace("％", "%")
    if s in ("%", "pct", "percent"):
        return "%"
    if s in ("pt", "pp"):
        return "pt"
    return s


def _item_unit(x: dict) -> str:
    u = str(x.get("unit") or "").strip()
    if u:
        return u
    if "%" in str(x.get("value") or ""):
        return "%"
    return ""


def _skip_delta_num(blob: str, start: int, val, raw: str) -> bool:
    before = blob[max(0, start - 12):start]
    if re.search(r"(?:目标|target|指标|差|缺口|gap|short(?:age)?)\s*[:=]?\s*$", before, re.I):
        return True
    try:
        if deck_like._year(float(val)) and "," not in raw and "%" not in raw:
            return True
    except (TypeError, ValueError):
        pass
    return False


def _unit_after(blob: str, end: int, want: str = "") -> str:
    rest = blob[end:]
    if want:
        m = re.match(r"\s*" + re.escape(want), rest, re.I)
        if m:
            return want
        if _unit_kind(want) == "%" and re.match(r"\s*%", rest):
            return "%"
    m = re.match(r"\s*([%a-zA-Z\u3400-\u9fff]{1,8}(?:\s+of\s+\d+)?)", rest)
    return (m.group(1).strip() if m else "")


def _stated_deltas(blob: str, want: str) -> list[str]:
    """Signed deltas written in the notes, not a gap after 差/target."""
    out = []
    for m in re.finditer(r"([+\-＋－])\s*(" + _NUM.pattern + r")", blob):
        v = visuals._num(m.group(2))
        if v is None or _skip_delta_num(blob, m.start(), v, m.group(2)):
            continue
        u = _unit_after(blob, m.end(), want)
        if want and u and _unit_kind(u) not in (_unit_kind(want), "%"):
            continue
        sign = "-" if m.group(1) in "-－" else "+"
        n = f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}"
        if _unit_kind(u or want) == "%":
            out.append(f"{sign}{n}%")
        else:
            d = _delta_text(v if sign == "+" else -v, 0, False, u or want)
            out.append(d if d else f"{sign}{n}{u}")
    return out


def _baselines(blob: str, want: str, cur) -> list[tuple]:
    """Numbers in the notes that share the item's unit. A pt gap is never a baseline."""
    found = []
    for m in _NUM.finditer(blob):
        v = visuals._num(m.group())
        if v is None or _skip_delta_num(blob, m.start(), v, m.group()):
            continue
        if cur is not None and abs(v - cur) < 1e-9:
            continue
        u = _unit_after(blob, m.end(), want)
        kind = _unit_kind(u)
        if kind == "pt":
            continue
        if want:
            if not kind:
                if _unit_kind(want) == "%" and "%" in m.group():
                    u = "%"
                else:
                    continue
            elif kind != _unit_kind(want):
                continue
        elif not kind:
            continue
        found.append((v, u or want))
    if not want:
        kinds = {_unit_kind(u) for _, u in found if u}
        if len(kinds) != 1:
            return []
    return found


def fill_deltas(pg: dict) -> None:
    """A delta only when the notes state it, or current and baseline share a unit. Else none."""
    for b in pg.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        for x in b.get("items") or []:
            if not isinstance(x, dict):
                continue
            cur = visuals._num(x.get("value"))
            blob = " ".join(str(x.get(k) or "") for k in ("foot", "note", "text"))
            unit = _item_unit(x)
            bases = _baselines(blob, unit, cur) if blob else []
            if len(bases) == 1 and cur is not None:
                base, bu = bases[0]
                d = _delta_text(cur, base, _unit_kind(unit or bu) == "%", unit or bu)
                if d:
                    x["delta"] = d
                    continue
            stated = _stated_deltas(blob, unit) if blob else []
            if len(stated) == 1:
                x["delta"] = stated[0]
                continue
            x.pop("delta", None)


def _target_off(claim: str, cited: str) -> bool:
    """True when the claim says a target was met but the cited current figure is short of it."""
    if not re.search(r"达标|达到目标|已达|met.{0,24}target|hit.{0,24}target|on target", claim, re.I):
        return False
    if re.search(r"未达标|未达|missed (the )?target|below target|short of", claim, re.I):
        return False
    tm = re.search(r"(?:目标|target)\s*[:=]?\s*(\d[\d,]*(?:\.\d+)?)", cited, re.I)
    if not tm:
        return False
    try:
        target = float(tm.group(1).replace(",", ""))
    except ValueError:
        return False
    nums = []
    for x in deck_like._figs(deck_like._undated(cited)):
        try:
            nums.append(float(x))
        except ValueError:
            continue
    cur = next((v for v in nums if abs(v - target) > 1e-6), None)
    return cur is not None and cur < target


def _growth_off(claim: str, cited: str) -> bool:
    """True when a percent-change claim does not match the cited numbers."""
    if not re.search(r"grew|grow|growth|rise|rose|fell|fall|increased|decreased|\bup\b|\bdown\b|增|降|涨|下滑|增长", claim, re.I):
        return False
    pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", claim)]
    if not pcts:
        return False
    if any(re.search(rf"{re.escape(str(int(p) if p == int(p) else p))}\s*%", cited) for p in pcts):
        return False
    nums = []
    for x in deck_like._figs(deck_like._undated(cited)):
        try:
            nums.append(float(x))
        except ValueError:
            continue
    if len(nums) < 2:
        return True
    ch = []
    for i, a in enumerate(nums):
        if not a:
            continue
        for b in nums[i + 1:]:
            ch.append(abs(b - a) / abs(a) * 100)
    return not any(abs(p - c) <= 1.5 for p in pcts for c in ch)


def ground(pages: list[dict], facts: list[dict], ask, log=lambda t: None) -> None:
    """One batched check: titles and claims must follow the facts they cite. Headings stay as planned titles."""
    had = {f["id"]: f for f in facts}
    claims, locs = [], []

    def add(text, loc, src, force=False):
        t = str(text or "").strip()
        if not t:
            return
        if not force and (deck_like._figs(deck_like._undated(t)) or deck_like._date_keys(t)):
            return
        claims.append(t)
        locs.append((loc, src))

    for i, pg in enumerate(pages):
        src = pg.get("facts") or []
        house = bool(pg.get("ref"))
        add(pg.get("title"), ("title", i), src, True)
        add(pg.get("message"), ("chrome", i, "message"), src)
        add(pg.get("takeaway"), ("chrome", i, "takeaway"), src)
        for b in pg.get("blocks") or []:
            if not isinstance(b, dict):
                continue
            bsrc = b.get("src") or b.get("facts") or src
            add(b.get("title"), ("block_title", b), bsrc, house)
            if house:
                for path, v in leaves(b):
                    if len(claims) >= 80:
                        break
                    add(v, ("leaf", b, path), bsrc, True)
            for x in b.get("items") or []:
                if isinstance(x, dict):
                    add(x.get("text"), ("item", x, "text"), bsrc)
                    add(x.get("title"), ("item", x, "title"), bsrc, house)
                    if house:
                        add(x.get("delta"), ("item", x, "delta"), bsrc, True)
                        add(x.get("unit"), ("item", x, "unit"), bsrc, True)
                        add(x.get("value"), ("item", x, "value"), bsrc, True)
    if not claims:
        return
    blob, cited_at = [], []
    for n, t in enumerate(claims):
        ids = locs[n][1]
        cited = "\n".join(f"{k} {had[k]['text']}" for k in ids if k in had) or "(none)"
        cited_at.append(cited)
        blob.append(f"{n}. CLAIM: {t}\nFACTS:\n{cited}")
    auto = {n for n, t in enumerate(claims) if _growth_off(t, cited_at[n]) or _target_off(t, cited_at[n])}
    try:
        got = ask(GROUND, "\n\n".join(blob), "bad") or {}
    except Exception as e:          # noqa: BLE001  (a miss leaves the claims; the deck still stands)
        log(f"grounding skipped: {type(e).__name__}: {str(e)[:80]}")
        got = {}
    bad = set(auto)
    for x in got.get("bad") or []:
        try:
            bad.add(int(x if not isinstance(x, dict) else x.get("i")))
        except (TypeError, ValueError):
            pass
    for n in bad:
        if 0 <= n < len(locs):
            loc, _ = locs[n]
            if loc[0] == "title":
                pg = pages[loc[1]]
                t = _plain_title(pg.get("planned") or (pg.get("std") or {}).get("title") or pg.get("message") or "")
                pages[loc[1]]["title"] = t or "Overview"
            elif loc[0] == "chrome":
                pages[loc[1]][loc[2]] = ""
            elif loc[0] == "block_title":
                loc[1]["title"] = ""
            elif loc[0] == "item":
                loc[1][loc[2]] = ""
            elif loc[0] == "leaf":
                _drop(loc[1], loc[2])


# ------------------------------------------------------------------ the shape a model gives -> the shape the engine takes

STATES = (("bad", re.compile("^高|^high|未|没|不|坏|过期|逾期|阻塞|取消|延|晚|open|late|block|overdue|not ", re.I)), ("warn", re.compile("中|^medium|待|计划|部分|进行|pending|progress|plan", re.I)), ("good", re.compile("^低|^low|完成|已|正常|通过|关闭|done|closed|ok|pass|ready", re.I)))
_CALC_NOTE = re.compile(r"（系统按[^）]*算出）|\s*\(worked out:\s*[^)]*\)")
_SHOWN = frozenset({"title", "subtitle", "message", "takeaway", "notes", "kicker", "text", "label",
                    "caption", "name", "head", "alt", "credit"})


def _hide_ids(facts, papers: str) -> tuple:
    """Fact ids that are not words in the source papers (so H1 as a half-year stays)."""
    blob = papers or ""
    out = []
    for f in facts or []:
        hid = str(f.get("id") or "")
        if not (hid.startswith("H") and hid[1:].isdigit()):
            continue
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(hid)}(?![A-Za-z0-9])", blob):
            continue
        out.append(hid)
    return tuple(out)


def _public(s, hide=()):
    """Drop this deck's unused fact ids and system sum notes. Other strings stay as they are."""
    if not isinstance(s, str):
        return s
    t = _CALC_NOTE.sub("", s)
    if hide:
        raw = t.strip()
        if raw in hide:
            return ""
        for hid in sorted(hide, key=len, reverse=True):
            t2 = re.sub(rf"^{re.escape(hid)}\s*[:：]\s*", "", t)
            if t2 != t:
                t = t2
                break
    if t == s:
        return s
    return t.strip()


def _card_item(f: dict, hide=()) -> dict:
    """A card: a short label that is not the start of the body, or an empty title."""
    raw = _public(str(f.get("text") or ""), hide)
    when = str(f.get("when") or "").strip()[:24]
    if "：" in raw:
        lab, rest = raw.split("：", 1)
    elif ":" in raw:
        lab, rest = raw.split(":", 1)
    else:
        lab, rest = "", raw
    lab, rest = lab.strip()[:24], rest.strip()[:180]
    title = when or lab
    body = rest or raw[:180]
    if title and body.startswith(title):
        title = ""
    return {"title": title, "text": body}


def _scrub_shown(obj, hide=()):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("facts", "src", "id", "ref", "_hide"):
                out[k] = v
            elif k in _SHOWN and isinstance(v, str):
                out[k] = _public(v, hide)
            else:
                out[k] = _scrub_shown(v, hide)
        return out
    if isinstance(obj, list):
        return [_scrub_shown(x, hide) for x in obj]
    return obj


def _chart_values(b: dict) -> bool:
    """True when a chart has at least one plotted number (empty series must not become a table)."""
    if not isinstance(b, dict):
        return False
    if b.get("chart") in ("scatter", "bubble"):
        return any(isinstance(p, dict) and p.get("x") is not None for p in b.get("points") or [])
    if b.get("chart") == "sankey":
        return any(isinstance(f, dict) and f.get("value") is not None and f.get("value") != ""
                   for f in b.get("flows") or [])
    if b.get("chart") == "gantt":
        return any(v is not None and v != "" for v in list(b.get("start") or []) + list(b.get("end") or []))
    vals = list(b.get("values") or [])
    for s in b.get("series") or []:
        if isinstance(s, dict):
            vals.extend(s.get("values") or [])
    return any(v is not None and v != "" for v in vals)


def tidy(b: dict, pics: dict) -> dict | None:
    """A block a model wrote, put right where the meaning is clear. None when it cannot be drawn: a broken block costs
    itself, never the deck (one chart without its name ended an 8 minute run)."""
    try:
        return _tidy(b, pics)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        LOG.warning("block left out, its shape cannot be read: %s %s", b.get("type"), type(e).__name__)
        return None


def _tidy(b: dict, pics: dict) -> dict | None:
    b = _clean(copy.deepcopy(b))
    t = b.get("type")
    if t in visuals.FORMS or t in visuals.FIXED:                    # the form given as the type
        kind = "chart" if t in _charts() else "diagram" if t in _diagrams() else None
        if kind:
            b = {**b, "type": kind, kind: t}
            t = kind
    if t in ("image", "picture"):
        p = pics.get(b.get("pic"))
        about = p.get("about") or ""
        lic = "Pexels" if "pexels" in about.lower() else ("CC0" if re.search(r"https?://", about) else "own")
        url = re.search(r"https?://\S+", about)
        credit = about if not url else ((about[: about.find(url.group(0))].strip(" ;") + "; source " + url.group(0)).strip("; ") if len(about) > 400 else about)
        return {"type": "image", "src": p["uri"], "licence": lic, "kind": "screenshot" if p.get("whole") else "photo", "frame": "border" if p.get("whole") else "rounded", **({"fit": "whole"} if p.get("whole") else {}), "caption": str(b.get("caption") or "")[:40], "credit": credit, "facts": b.get("src")} if p else None
    if t == "tiles":
        t = b["type"] = "kpis"
    if t == "icons":
        t = b["type"] = "bullets"
    b["facts"] = b.pop("src", None)
    if t == "chart":
        k = b.get("chart")
        if k in ("bar", "pie", "treemap"):
            if k == "treemap":
                return {"type": "diagram", "diagram": "treemap", "title": b.get("title", ""), "unit": b.get("unit", ""), "items": [{"label": c, "value": v} for c, v in zip(b.get("categories") or [], b.get("values") or [])], "facts": b["facts"]}
            b["chart"] = {"bar": "hbar", "pie": "donut"}[k]
        elif k not in _charts():                    # no name or an unknown one: labels with one or more rows of values are columns
            b["chart"] = "grouped" if len(b.get("series") or []) > 1 else "column"
        cats = b.get("categories") or []
        num = lambda v: visuals._num(v)                                # noqa: E731
        for s in [b, *[s for s in b.get("series") or [] if isinstance(s, dict)]]:
            for key in ("values", "targets"):
                if isinstance(s.get(key), list):
                    s[key] = [num(v) for v in s[key]]
                    if cats:
                        s[key] = (s[key] + [None] * len(cats))[:len(cats)]
        if b.get("series"):
            b["series"] = [s for s in b["series"] if isinstance(s, dict) and isinstance(s.get("values"), list)]
            for s in b["series"]:
                if cats:
                    s["values"] = (list(s["values"]) + [None] * len(cats))[:len(cats)]
            if cats and not all(len(s["values"]) == len(cats) for s in b["series"]):
                return None
        if b.get("chart") in ("gantt", "scatter", "bubble", "sankey"):
            if b.get("chart") in ("scatter", "bubble"):
                b = _unmix_chart(b)
            return b if _chart_values(b) else None
        if not b.get("series") and (not isinstance(b.get("values"), list) or len(b["values"]) != len(cats) or len(cats) < 2):
            return None
        if len(b.get("series") or []) == 1 and b["chart"] != "radar":
            b["values"] = b.pop("series")[0]["values"]
        b = _unmix_chart(b)
        if not _chart_values(b):
            return None
        if b.get("chart") == "waterfall":
            b = _waterfall_baseline(b)
        return b
    if t == "table":
        cols = [c if isinstance(c, dict) else {"label": str(c)} for c in b.get("columns") or b.get("cols") or []][:8]
        for i, c in enumerate(cols):
            c.setdefault("key", f"k{i}")
            c.setdefault("label", "")
            if c.get("format") not in ("num", "pct", "status", "delta", "mark", "heat", "bar"):
                c.pop("format", None)
        rows = [r if isinstance(r, dict) else dict(zip([c["key"] for c in cols], r)) for r in b.get("rows") or [] if isinstance(r, (dict, list))][:12]
        for c in cols:                  # a number column with words in it is a text column
            if c.get("format") in ("num", "pct", "delta", "bar", "heat"):
                val = [visuals._num(r.get(c["key"])) for r in rows]
                if any(v is None and visuals._s(r.get(c["key"])) for v, r in zip(val, rows)):
                    c.pop("format")
                    c.pop("unit", None)
                else:
                    for r, v in zip(rows, val):
                        r[c["key"]] = v
        for c in cols:                  # words nobody marked as a state read as plain text, not as a grey pill
            if c.get("format") == "status" and not c.get("tones") and not any(str(r.get(c["key"])).lower() in ("ok", "on track", "watch", "risk", "off track") for r in rows):
                tone = {str(r.get(c["key"])): next((t for t, rx in STATES if rx.search(str(r.get(c["key"])))), "neutral") for r in rows}
                if len(set(tone.values())) > 1 and max(map(len, tone)) <= 6:
                    c["tones"] = tone
                else:
                    c.pop("format")
        rows = [{k: ("" if v is None else v) if not isinstance(v, (list, dict)) else "；".join(map(str, v)) for k, v in r.items()} for r in rows]
        if len(cols) < 2 or not rows:
            return None
        keys = [c["key"] for c in cols]
        body = keys[1:] if len(keys) > 1 else keys
        if not any(str(r.get(k) or "").strip() for r in rows for k in body):
            return None
        return {**{k: v for k, v in b.items() if k in ("title", "takeaway", "facts")}, "type": "table", "columns": cols, "rows": rows}
    if t in ("cards", "kpis"):
        for x in b.get("items") or []:              # 1684365 reads as 1,684,365; a year or a number without a unit stays
            if isinstance(x, dict) and x.get("unit") and re.fullmatch(r"\d{5,}(\.\d+)?", str(x.get("value") or "").strip()):
                x["value"] = visuals._show(visuals._num(x["value"]))
    if t == "cards":
        it = [x if isinstance(x, dict) else {"title": str(x)} for x in b.get("items") or []][:8]
        for x in it:
            x["title"] = _public(x.get("title") or "")
            x["text"] = _public(x.get("text") or "")
            x["points"] = [_public(str(p)) for p in x.get("points") or [] if str(p).strip()][:4]
            x["points"] = [p for p in x["points"] if p]
            if not x["points"]:
                x.pop("points")
        b["items"] = it
        return b if len(it) > 1 else None
    if t in ("bullets", "kpis", "timeline", "events"):
        b["items"] = [x if isinstance(x, dict) or t == "bullets" else {"label": str(x)} for x in b.get("items") or []][:7]
        for x in b["items"]:
            if t == "kpis" and isinstance(x, dict):
                x["value"] = visuals._show(x["value"]) if isinstance(x.get("value"), (int, float)) else str(x.get("value") or "")
        if t == "bullets":
            b.setdefault("cards", True)
        return b if b["items"] else None
    if t == "diagram":
        if b.get("diagram") == "swimlane":
            b["lanes"] = [str(x.get("label") if isinstance(x, dict) else x) for x in b.get("lanes") or []]
        if b.get("diagram") == "matrix" and len(b.get("items") or []) != 4:
            return visuals.swap({"type": "cards", "title": b.get("title", ""), "items": b.get("items") or []}, "cards") if len(b.get("items") or []) > 1 else None
        if b.get("diagram") == "fishbone":
            bones = [x for x in (b.get("bones") or []) if x]
            if len(bones) > 8:
                b["bones"] = bones[:8]
            elif len(bones) < 3:
                return _as_cards({**b, "bones": bones})
        return b if b.get("diagram") in _diagrams() else None
    return b if t in ("text", "callout", "big_number") else None


def _as_cards(b: dict) -> dict:
    """A drawable stand-in when a diagram or chart cannot be kept."""
    items = []
    if isinstance(b, dict):
        if b.get("bones"):
            for x in b["bones"]:
                if isinstance(x, dict):
                    items.append({"title": str(x.get("label") or ""),
                                  "text": " ".join(str(i) for i in (x.get("items") or []))[:180]})
                else:
                    items.append({"title": str(x), "text": ""})
        elif b.get("items"):
            items = [x if isinstance(x, dict) else {"title": str(x), "text": ""} for x in b["items"]]
        elif b.get("categories"):
            vals = b.get("values") or []
            items = [{"title": str(c), "text": "" if i >= len(vals) or vals[i] is None else str(vals[i])}
                     for i, c in enumerate(b["categories"])]
        t = str(b.get("title") or b.get("head") or "")
        if t and not items:
            items = [{"title": t, "text": t}]
    while len(items) < 2:
        items.append({"title": "", "text": (items[0]["text"] if items else " ")})
    return {"type": "cards", "title": str((b or {}).get("title") or (b or {}).get("head") or ""),
            "items": items[:8], "facts": (b or {}).get("facts"), "src": (b or {}).get("src")}


def normalise_block(b: dict) -> dict | None:
    """Fishbone bone counts and series lengths the engine will accept, or cards."""
    if not isinstance(b, dict):
        return None
    b = dict(b)
    if b.get("type") == "diagram" and b.get("diagram") == "fishbone":
        bones = [x for x in (b.get("bones") or []) if x]
        if len(bones) > 8:
            b["bones"] = bones[:8]
            return b
        if len(bones) < 3:
            return _as_cards({**b, "bones": bones})
    if b.get("type") == "chart" or b.get("chart"):
        return _pad_series(b)
    return b


def _apply_block(spec: dict, fn) -> None:
    for sl in spec.get("slides") or []:
        if not isinstance(sl, dict):
            continue
        if isinstance(sl.get("blocks"), list):
            sl["blocks"] = [fn(x) or x for x in sl["blocks"] if isinstance(x, dict)]
        for bx in sl.get("boxes") or []:
            if not isinstance(bx, dict):
                continue
            if isinstance(bx.get("block"), dict):
                bx["block"] = fn(bx["block"]) or bx["block"]
            if isinstance(bx.get("chart"), dict):
                got = fn({**bx["chart"], "type": "chart"})
                if got and got.get("type") == "cards":
                    bx["block"] = got
                    bx.pop("chart", None)
                elif got:
                    bx["chart"] = {k: v for k, v in got.items() if k != "type"}


def normalise_spec(spec: dict) -> dict:
    """In-place: invalid blocks become drawable before preview."""
    spec = spec or {}
    _apply_block(spec, normalise_block)
    return spec


def _salvage_slide(sl: dict, msg: str, force: bool = False) -> bool:
    """Drop or replace one bad box/block on a slide. True if the slide changed."""
    bm = re.search(r"boxes\[(\d+)\]", msg)
    km = re.search(r"blocks\[(\d+)\]", msg)
    if bm and isinstance(sl.get("boxes"), list):
        k = int(bm.group(1))
        if 0 <= k < len(sl["boxes"]):
            bx = sl["boxes"][k]
            if isinstance(bx.get("block"), dict):
                bx["block"] = _as_cards(bx["block"])
                return True
            if isinstance(bx.get("chart"), dict):
                bx["block"] = _as_cards(bx["chart"])
                bx.pop("chart", None)
                return True
            sl["boxes"].pop(k)
            return True
    if km and isinstance(sl.get("blocks"), list):
        k = int(km.group(1))
        if 0 <= k < len(sl["blocks"]):
            sl["blocks"][k] = _as_cards(sl["blocks"][k] if isinstance(sl["blocks"][k], dict) else {})
            return True
    if not force:
        return False
    for i, bs in enumerate(sl.get("blocks") or []):
        if isinstance(bs, dict) and (bs.get("diagram") == "fishbone" or bs.get("type") == "chart"):
            sl["blocks"][i] = _as_cards(bs)
            return True
    for bx in sl.get("boxes") or []:
        if not isinstance(bx, dict):
            continue
        if isinstance(bx.get("block"), dict) and (
                bx["block"].get("diagram") == "fishbone" or bx["block"].get("type") in ("chart", "diagram")):
            bx["block"] = _as_cards(bx["block"])
            return True
        if isinstance(bx.get("chart"), dict):
            bx["block"] = _as_cards(bx["chart"])
            bx.pop("chart", None)
            return True
    return False


def salvage_spec(spec: dict, err) -> bool:
    """Drop or replace the block named in the error so preview can retry. True if the spec changed."""
    msgs = list(getattr(err, "errors", None) or []) or [str(err)]
    msg = " ".join(str(x) for x in msgs)
    slides = spec.get("slides") or []
    m = re.search(r"slides\[(\d+)\]", msg)
    i = int(m.group(1)) if m else None
    if i is None:
        before = json.dumps(spec, default=str)
        normalise_spec(spec)
        if json.dumps(spec, default=str) != before:
            return True
        for sl in reversed(slides):
            if isinstance(sl, dict) and _salvage_slide(sl, msg, force=True):
                return True
        return False
    if not (0 <= i < len(slides)):
        return False
    return _salvage_slide(slides[i], msg, force=True)


def safe_preview(spec: dict, shots=None, width: int = 960, until: float | None = None) -> dict:
    """engine.preview after normalising invalid blocks; one bad block is dropped and the rest is retried.

    `until` is the model-call deadline. It does not abort Chrome: leftover LLM time of 0 is why
    5-slide runs saved 4-byte placeholders. Draw anyway; salvage still retries a bad block."""
    spec = normalise_spec(spec)
    last = None
    for _ in range(8):
        try:
            return engine.preview(spec, shots, width)
        except TimeoutError:
            raise
        except Exception as e:          # noqa: BLE001  (a bad block is replaced; the deck is retried)
            last = e
            if not salvage_spec(spec, e):
                break
    if last:
        raise last
    raise engine.SpecError(["preview failed"])


def drawable(b: dict) -> dict | None:
    """A block the engine can draw: as it is, or its content in the first form that validates."""
    from ..schema import validate
    ok = lambda x: not validate({"kind": "deck", "slides": [{"layout": "stack", "title": "x", "blocks": [x]}]})       # noqa: E731
    try:
        b = normalise_block(copy.deepcopy(b)) or b
        if (b.get("type") == "chart" or b.get("chart")) and not _chart_values(b):
            return None
        if ok(b):
            return b
        m = visuals.matter(b)
        return next((n for f, _ in visuals.forms(m, 9) if ok(n := visuals.make(f, m))), None) if m else None
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):       # a shape nobody expected from a model
        return None


def _charts():
    from .. import charts
    return charts.KINDS


def _diagrams():
    from .. import diagrams
    return diagrams.KINDS


# ------------------------------------------------------------------ arranging

LONG = {"process", "timeline", "steps", "band", "stairs", "roadmap", "swimlane"}       # read from left to right: they want the width
FLAT = {"process", "timeline", "steps"}                                                # and are content with a third of the height


def arrange(blocks: list[dict], k: int) -> tuple[str, list[dict]]:
    """(layout, blocks with their places). k picks among the arrangements that suit these blocks."""
    bs = [{a: v for a, v in b.items() if a not in ("col", "col_weight", "across", "weight")} for b in blocks]
    strip = [b for b in bs if b["type"] == "kpis"][:1]
    rest = [b for b in bs if not strip or b is not strip[0]]
    if not rest:
        return "stack", bs
    forms = [visuals.form(b) for b in rest]
    if len(rest) == 1:
        return "stack" if not strip else "panels", [*strip, *rest]
    long = next((i for i, f in enumerate(forms) if f in LONG), None)
    if long is not None and (len(rest) > 2 or forms[long] in FLAT or k % 3 == 1):
        band, side = rest[long], [b for i, b in enumerate(rest) if i != long]
        if forms[long] in FLAT or len(side) > 1:
            band["across"] = "top" if (k + long) % 2 == 0 or long == 0 else "bottom"
            for i, b in enumerate(side):
                b["col"] = min(i, 2)
                b["col_weight"] = 1.25 if i == 0 and len(side) == 2 else 1
            return "panels", [*strip, band, *side]
        return "stack", [*strip, {**band, "weight": 1.25}, *side]
    main, side = rest[0], rest[1:]
    heavy = visuals.form(main) in LONG | {"table", "heat", "decision", "org", "mindmap", "fishbone", "gantt", "versus", "arch"}
    w = (1.75, 1.5, 1.3)[k % 3] if heavy else (1.35, 1.1, 1.55)[k % 3]
    left = (k // 3 + k) % 2 == 0
    tall = next((b for b in side if b["type"] == "table" and len(b.get("rows") or []) + bool(b.get("total")) >= 5), None)
    if strip and len(side) == 2 and tall and all(b["type"] in ("chart", "diagram") for b in rest if b is not tall):
        # under key figures a long table and a chart on top of each other cut the last rows off: a column each
        line = [b for b in rest if b is not tall]
        line.insert(0 if k % 3 == 1 else 2, tall)
        for i, b in enumerate(line):
            b["col"], b["col_weight"] = i, 1.2 if b is main else 1
        return "panels", [*strip, *line]
    if len(side) == 3 and k % 3 != 2:           # two by two
        for b, c in zip(rest, (0, 1, 0, 1)):
            b["col"] = c
        rest[0]["col_weight"] = rest[1]["col_weight"] = 1
        return "panels", [*strip, *rest]
    for b in side:
        b["col"] = 1 if left else 0
    main["col"], main["col_weight"], side[0]["col_weight"] = (0 if left else 1), w, 1
    return "panels", [*strip, *([main, *side] if left else [*side, main])]


def _wide(blocks: list[dict], layout: str) -> list[float]:
    """About how wide each box is against its height, before it is drawn."""
    out = []
    cols = max([b.get("col", 0) for b in blocks] + [0]) + 1
    for b in blocks:
        if b["type"] == "kpis" and "col" not in b:
            out.append(9.0)
        elif b.get("across") or layout == "stack" and len(blocks) > 1:
            out.append(4.2)
        else:
            mates = sum(q.get("col", 0) == b.get("col", 0) and not q.get("across") and q["type"] != "kpis" for q in blocks)
            tot = sum({q.get("col", 0): q.get("col_weight", 1) for q in blocks if not q.get("across")}.values()) or 1
            share = next((q.get("col_weight", 1) for q in blocks if q.get("col", 0) == b.get("col", 0) and "col_weight" in q), 1) / tot if cols > 1 else 1
            out.append(2.2 * share * mates)
    return out


ENGINE = {"facts"}


def order(pg: dict) -> list[int]:
    """Which block of the page stands at each place of the slide's block list."""
    return [b["_i"] for b in arrange([{**b, "_i": i} for i, b in enumerate(pg["blocks"])], pg["k"])[1]]


ICON_FALLBACK = ("target", "flag", "layers", "compass", "star", "puzzle", "checklist", "info", "chart-bar", "gauge")


def _icons(b: dict) -> None:
    """Every item in a row keeps an icon: a match if there is one, else an unused fallback, never drop the whole row."""
    from .. import iconpick, icons
    it = [x for x in b.get({"cards": "items", "bullets": "items", "kpis": "items", "diagram": "steps"}.get(b["type"], "-")) or [] if isinstance(x, dict)]
    if not it or b["type"] == "diagram" and b.get("diagram") != "process":
        return
    used, got = set(), []
    for x in it:
        i = x.get("icon") if x.get("icon") in icons.PATHS and x.get("icon") not in used else iconpick.pick(str(x.get("title") or x.get("label") or ""), "", str(x.get("text") or ""), used)[0]
        if not i or i in used:
            i = next((n for n in ICON_FALLBACK if n in icons.PATHS and n not in used), None)
        got.append(i)
        if i:
            used.add(i)
    for x, i in zip(it, got):
        if i:
            x["icon"] = i
        else:
            x.pop("icon", None)


def _frac(b: dict) -> dict | None:
    try:
        x, y, w, h = float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-0.05 <= x <= 1.05 and -0.05 <= y <= 1.05 and 0.03 <= w <= 1.05 and 0.03 <= h <= 1.05):
        return None
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def _overlap(a: dict, b: dict) -> bool:
    from . import craft
    return craft.overlap(a, b)


def needed(pg: dict, source: str = "") -> list[str]:
    """Chrome roles that must appear as canvas boxes so F_canvas draws them."""
    out = ["title"]
    if pg.get("subtitle"):
        out.append("subtitle")
    if pg.get("message"):
        out.append("message")
    if pg.get("takeaway"):
        out.append("takeaway")
    if pg.get("chapter"):
        out.append("kicker")
    if source:
        out.append("source")
    return out


def _face(b: dict, box: dict) -> dict:
    """Keep the model's type, colour, fill and shape on a geometry box."""
    for k in ("size", "bold", "color", "fill", "backing", "shape", "align", "valign", "line_color", "line_w", "radius", "opacity", "form"):
        if b.get(k) not in (None, ""):
            box[k] = b[k]
    return box


def placed(got: dict, pg: dict, source: str = "") -> list[dict] | None:
    """Canvas boxes from a model's {boxes}. None when a content block is missing (never drop one silently)."""
    raw = got.get("boxes") if isinstance(got, dict) else None
    n = len(pg.get("blocks") or [])
    if not isinstance(raw, list) or not n:
        return None
    used, roles, boxes = set(), set(), []
    for b in raw:
        if not isinstance(b, dict):
            continue
        box = _frac(b)
        if not box:
            continue
        role = str(b.get("role") or "")
        i = b.get("i")
        if role in ("title", "subtitle", "message", "takeaway", "kicker", "source") and role not in roles:
            roles.add(role)
            boxes.append(_face(b, {**box, "role": role}))
        elif isinstance(i, int) and 0 <= i < n and i not in used:
            used.add(i)
            boxes.append(_face(b, {**box, "i": i}))
        elif role == "panel" or b.get("shape") or b.get("fill") and "text" not in b and i is None:
            boxes.append(_face(b, {**box, "role": "panel"}))
    if len(used) != n:
        return None
    boxes = fill_missing(boxes, pg, source)
    have = {b.get("role") for b in boxes}
    if any(r not in have for r in needed(pg, source)):
        return None
    return boxes


def fill_missing(boxes: list[dict], pg: dict, source: str = "") -> list[dict]:
    """Add omitted chrome only in genuinely free space. Never stack it on content."""
    have = {b.get("role") for b in boxes}
    add = []
    slots = [
        ("kicker", pg.get("chapter"), 0.04, 0.035, 16),
        ("title", pg.get("title"), 0.08, 0.09, 36),
        ("subtitle", pg.get("subtitle"), 0.17, 0.04, 16),
        ("message", pg.get("message"), 0.22, 0.05, 16),
        ("takeaway", pg.get("takeaway"), 0.88, 0.07, 18),
        ("source", source, 0.955, 0.03, 14),
    ]
    occupied = list(boxes)
    for role, text, y, h, size in slots:
        if role not in needed(pg, source) or role in have or not text:
            continue
        cand = None
        tries = [(0.05, 0.9, y)]
        for yy in (i / 100 for i in range(4, 97)):
            tries.append((0.05, 0.9, yy))
            tries.append((0.05, 0.44, yy))
            tries.append((0.51, 0.44, yy))
        for x, w, yy in tries:
            c = {"role": role, "x": x, "y": yy, "w": w, "h": h, "size": size, "bold": role == "title"}
            if not any(_overlap(c, b) for b in occupied):
                cand = c
                break
        if cand is None:
            continue
        add.append(cand)
        occupied.append(cand)
    return add + boxes


def brief_block(b: dict, j: int) -> dict:
    """What the designer sees of one block: real content, its size, and sister forms."""
    matter = {k: v for k, v in b.items() if k != "facts"}
    blob = json.dumps(matter, ensure_ascii=False)
    if len(blob) > 900:
        matter = {k: (str(v)[:200] if isinstance(v, str) else v) for k, v in matter.items()}
    also = []
    try:
        also = [f for f, auto in visuals.forms(visuals.matter({k: v for k, v in b.items() if k != "facts"}), 4) if auto][:6]
    except Exception:
        pass
    chars = sum(len(str(v)) for _, v in leaves({k: v for k, v in b.items() if k != "facts"}))
    return {"i": j, "type": b.get("type"), "form": visuals.form(b), "chars": chars, "also": also, "content": matter}


def inspire(pg: dict, variant: int, request: str = "", look: dict | None = None, unlike: str = "",
            concept: str = "") -> str:
    """House and skill as references. A variant's concept is the model's own direction, not Attempt N."""
    tips = _house_tips(hash((pg.get("title") or "", variant)) & 0xFFFF)
    pack = (look or {}).get("pack") or ""
    dens = (look or {}).get("density") or "dense"
    req = re.sub(r"\s+", " ", request or "")[:160]
    lines = ["Invent any skeleton that fits this page.",
             f"Skill look: pack {pack or 'huawei-red'}, density {dens}."]
    if concept:
        lines.append("This variant's direction: " + concept[:240])
    if req:
        lines.append(f"Request (shapes the look): {req}")
    if tips:
        lines.append("House density: " + " ".join(tips))
    if unlike:
        lines.append("Be visibly different from this layout: " + unlike[:400])
    kb = _kb_tips()
    if kb:
        lines.append("KB patterns (inspiration only): " + ", ".join(kb))
    return " ".join(lines)


def directions(pages: list[dict], n: int, ask, request: str = "") -> list[str]:
    """One planning call: n contrasting concepts the model proposes for this content."""
    brief = [{"title": p.get("title"), "kinds": [b.get("type") for b in p.get("blocks") or []]} for p in pages[:8]]
    got = {}
    try:
        got = ask(DIRECTIONS.replace("N", str(n)).replace("PAGES", json.dumps(brief, ensure_ascii=False)[:3000]),
                  (request or "")[:200], "concepts") or {}
    except Exception:
        got = {}
    rows = [x for x in (got.get("concepts") or []) if isinstance(x, dict) and (x.get("idea") or x.get("name"))]
    out = []
    for i in range(n):
        if i < len(rows):
            name = str(rows[i].get("name") or "").strip()[:40]
            idea = str(rows[i].get("idea") or "").strip()[:180]
            out.append((name + ": " + idea).strip(": "))
        else:
            out.append(SPLITS[i % len(SPLITS)])
    return out


def describe(pg: dict) -> str:
    """A short layout note another compose can avoid copying."""
    bits = []
    for b in (pg.get("own") or {}).get("boxes") or []:
        if isinstance(b.get("i"), int) or b.get("form"):
            bits.append(f"i{b.get('i')} {b.get('form') or ''} at "
                        f"({round(float(b.get('x') or 0), 2)},{round(float(b.get('y') or 0), 2)}) "
                        f"{round(float(b.get('w') or 0), 2)}x{round(float(b.get('h') or 0), 2)}")
        elif b.get("role") == "title":
            bits.append(f"title at ({round(float(b.get('x') or 0), 2)},{round(float(b.get('y') or 0), 2)})")
    return "; ".join(bits)[:400]


def _house_tips(salt: int) -> list[str]:
    p = Path(__file__).resolve().parents[1] / "house.json"
    try:
        rows = json.loads(p.read_text(encoding="utf-8")).get("principles") or []
    except (OSError, ValueError):
        return []
    if not rows:
        return []
    i = salt % len(rows)
    return [str(rows[i])[:180], str(rows[(i + 3) % len(rows)])[:180]]


def _kb_tips() -> list[str]:
    root = os.environ.get("DECK_STUDIO_STORE")
    if not root:
        return []
    try:
        from .work import hand
        return [str(t.get("pattern") or t.get("ref") or "")[:40] for t in hand.designs(Path(root))[:3] if t]
    except Exception:
        return []


def _palette(style: dict | None) -> str:
    from ..style import load_pack
    try:
        c = load_pack((style or {}).get("pack") or "huawei-red").get("colors") or {}
    except Exception:
        c = {}
    return " ".join(f"{k} {v}" for k, v in list(c.items())[:10] if isinstance(v, str) and v.startswith("#"))


def bind_boxes(pg: dict, source: str) -> list[dict]:
    """Geometry from own, live words and blocks from the page (so repair/vary cannot leave stale copies)."""
    from . import craft
    boxes = []
    for bx in (pg.get("own") or {}).get("boxes") or []:
        b = {k: copy.deepcopy(v) for k, v in bx.items() if k not in ("block", "text")}
        role = bx.get("role")
        if role == "title":
            b.update(text=pg.get("title") or "", role="title", bold=True, size=max(14, float(b.get("size") or 36)), wrap=True)
        elif role == "subtitle":
            b.update(text=pg.get("subtitle") or "", role="subtitle", size=max(16, float(b.get("size") or 18)), wrap=True)
        elif role == "message":
            b.update(text=pg.get("message") or "", role="message", size=max(16, float(b.get("size") or 18)), wrap=True)
        elif role == "takeaway":
            b.update(text=pg.get("takeaway") or "", role="takeaway", size=max(16, float(b.get("size") or 18)), wrap=True,
                     fill=b.get("fill") or "#FDF0F1")
        elif role == "kicker":
            b.update(text=pg.get("chapter") or "", role="kicker", size=max(14, float(b.get("size") or 16)),
                     color=b.get("color") or "#C7000B", wrap=True)
        elif role == "source":
            b.update(text=source or "", role="source", size=max(14, float(b.get("size") or 14)),
                     color=b.get("color") or "#585860", wrap=True)
        elif isinstance(bx.get("i"), int) and 0 <= bx["i"] < len(pg.get("blocks") or []):
            blk = {k: copy.deepcopy(v) for k, v in pg["blocks"][bx["i"]].items() if k not in ENGINE}
            form = bx.get("form")
            if form and form != visuals.form(blk):
                try:
                    new = visuals.swap({k: v for k, v in blk.items() if k != "facts"}, form)
                    if new:
                        blk = new
                except Exception:
                    pass
            b["block"] = blk
        elif role == "panel" or b.get("shape") or b.get("fill"):
            b.setdefault("role", "panel")
            if "text" not in b:
                b["shape"] = b.get("shape") or "round"
        else:
            continue
        if role in craft.CHROME and b.get("fill"):
            b.setdefault("ground", b["fill"])
        if b.get("role") in craft.CHROME and not str(b.get("text") or "").strip():
            continue
        boxes.append(b)
    return boxes


def n_designs() -> int:
    """How many distinct layouts one request should try (DECK_STUDIO_DESIGNS, default 3, 1-6)."""
    try:
        return max(1, min(6, int(os.environ.get("DECK_STUDIO_DESIGNS") or 3)))
    except ValueError:
        return 3


def design_tries() -> int:
    """Max full-deck placement passes for one request. Default equals n_designs(); no retry+extra pile-on."""
    try:
        return max(1, min(6, int(os.environ.get("DECK_STUDIO_DESIGN_TRIES") or n_designs())))
    except ValueError:
        return n_designs()


def time_budget() -> float:
    """Seconds for placement plus house-design (DECK_STUDIO_TIME, default 180, 30-600)."""
    try:
        return max(30.0, min(600.0, float(os.environ.get("DECK_STUDIO_TIME") or 180)))
    except ValueError:
        return 180.0


def house_reserve(budget: float | None = None) -> float:
    """Seconds held back from placement so house-design still runs."""
    b = time_budget() if budget is None else budget
    return max(8.0, min(90.0, b * 0.35))


def layout_reserve(n_pages: int = 8, budget: float | None = None) -> float:
    """Seconds held so the engine layout check still runs on a long deck."""
    b = time_budget() if budget is None else budget
    need = 16.0 + 2.0 * min(max(int(n_pages or 1), 1), 24)
    return max(18.0, min(b * 0.4, need))


def compose(pg: dict, ask, tongue: str, hint: str, i: int = 0, seed: int = 0, variant: int = 0, source: str = "", style: dict | None = None, rounds: int = 2, retries: int = 1) -> dict:
    """Ask the model to design this page on a canvas. On a miss, the page is unchanged (arrange later)."""
    from pathlib import Path
    from . import craft, harness
    blocks = pg.get("blocks") or []
    if not blocks:
        return pg
    listed = [brief_block(b, j) for j, b in enumerate(blocks)]
    chrome = {k: pg.get(k) or "" for k in ("title", "subtitle", "message", "takeaway", "chapter") if pg.get(k)}
    if source:
        chrome["source"] = source
    prompt = "Chrome:\n" + json.dumps(chrome, ensure_ascii=False) + "\nBlocks:\n" + json.dumps(listed, ensure_ascii=False)
    system = (DESIGN.replace("LANG", tongue).replace("HINT", hint)
              .replace("PALETTE", _palette(style)).replace("TIPS", hint))

    def check(out):
        geom = placed(out if isinstance(out, dict) else {}, pg, source)
        if not geom:
            return 0, ["a content block is missing"]
        geom = craft.mend(geom, pg)
        trial = {**pg, "own": {"layout": "canvas", "boxes": geom}}
        boxes = bind_boxes(trial, source)
        n, bad = craft.score(boxes, need=needed(pg, source), n_blocks=len(blocks))
        return n, bad

    def fn():
        return ask(system, prompt, "boxes")

    def repair(out, issues):
        prev = json.dumps(out if isinstance(out, dict) else {}, ensure_ascii=False)[:3500]
        return ask(system, prompt + "\nPrevious attempt:\n" + prev + "\nWrong:\n" + "\n".join(f"- {x}" for x in issues), "boxes")

    key = {"title": pg.get("title"), "blocks": listed, "seed": seed, "v": variant, "hint": hint[:160], "source": source}
    try:
        root = Path(os.environ["DECK_STUDIO_STORE"]) if os.environ.get("DECK_STUDIO_STORE") else None
        run = harness.Run("deck", key, root=root, log=lambda *_: None)
        got = run.step(f"place-{i}-v{variant}", fn, check=check, repair=repair, target=80, rounds=rounds, retries=retries, route_name="fast")
    except Exception:                    # noqa: BLE001  (a miss keeps arrange(); never ends the deck)
        return pg
    geom = placed(got if isinstance(got, dict) else {}, pg, source)
    if geom:
        geom = craft.mend(geom, pg)
        trial = {**pg, "own": {"layout": "canvas", "boxes": geom}}
        n, bad = craft.score(bind_boxes(trial, source), need=needed(pg, source), n_blocks=len(blocks))
        if n >= 80 or not any(x in craft.FAIL for x in bad):
            pg["own"] = trial["own"]
    return pg


def split_page(pg: dict, variant: int) -> dict:
    """Reflow a canvas onto SPLITS[variant]. Last resort when the model did not design a distinct alternative."""
    from . import craft
    own = pg.get("own") or {}
    boxes = [dict(b) for b in (own.get("boxes") or [])]
    if not boxes or variant % len(SPLITS) == 0:
        return pg
    v, out, body = variant % len(SPLITS), [], [b for b in boxes if isinstance(b.get("i"), int)]
    n = max(1, len(body))
    for b in boxes:
        b, role, i = dict(b), b.get("role"), b.get("i")
        if v == 1:
            if role in ("title", "subtitle", "message", "kicker"):
                b["x"], b["w"] = 0.04, 0.26
                b["y"], b["h"] = {"kicker": (0.06, 0.04), "title": (0.12, 0.16),
                                  "subtitle": (0.30, 0.06), "message": (0.38, 0.16)}[role]
            elif role == "takeaway":
                b.update(x=0.34, y=0.88, w=0.62, h=0.07)
            elif role == "source":
                b.update(x=0.34, y=0.96, w=0.62, h=0.03)
            elif isinstance(i, int):
                slot = next((k for k, x in enumerate(body) if x.get("i") == i), i)
                b.update(x=0.34, w=0.62, h=min(float(b.get("h") or 0.2), 0.70 / n),
                         y=round(0.08 + slot * (0.76 / n), 4))
            elif role == "panel":
                b.update(x=0.32, y=0.06, w=0.64, h=0.80)
        else:
            if role in ("kicker", "title"):
                b.update(x=0.05, w=0.90, y=0.04 if role == "kicker" else 0.08)
            elif role in ("subtitle", "message"):
                b.update(x=0.05, w=0.90, y=0.18 if role == "subtitle" else 0.22)
            elif role == "takeaway":
                b.update(x=0.05, y=0.88, w=0.90, h=0.07)
            elif role == "source":
                b.update(x=0.05, y=0.96, w=0.90, h=0.03)
            elif isinstance(i, int):
                form = str(b.get("form") or (b.get("block") or {}).get("type") or "")
                if form in ("kpis", "kpi", "tiles"):
                    b.update(x=0.05, y=0.28, w=0.90, h=0.12)
                else:
                    b.update(x=0.05 if i % 2 == 0 else 0.52, w=0.43, y=0.42, h=0.42)
            elif role == "panel":
                continue
        out.append(b)
    return {**pg, "own": {**own, "layout": "canvas", "boxes": craft.mend(out, pg)}}


def cheap_design(pages: list[dict], variant: int) -> list[dict]:
    """A second look from already-written pages: a bumped arrange seed. Not a split of the same canvas."""
    out = [copy.deepcopy(p) for p in pages]
    if any_canvas(out):
        return out
    for p in out:
        p["k"] = int(p.get("k") or 0) + 11 * max(1, variant)
        p.pop("own", None)
    return out


def canvas_alt(pages: list[dict]) -> bool:
    """True when every page is a model canvas. An arrange() fallback is not a designed alternative."""
    return bool(pages) and all((p.get("own") or {}).get("layout") == "canvas"
                               and (p.get("own") or {}).get("boxes") for p in pages)


def any_canvas(pages: list[dict]) -> bool:
    """True when at least one page is a model canvas. Mixed canvas/arrange is still a designed alternative."""
    return any((p.get("own") or {}).get("layout") == "canvas" and (p.get("own") or {}).get("boxes") for p in pages or [])


def ensure_variety(designed: list[list[dict]]) -> list[list[dict]]:
    """Keep model-designed alternatives that are actually distinct. Do not invent a split copy."""
    from . import craft
    if len(designed) < 2:
        return designed
    main = designed[0]
    out = [main]
    for pages in designed[1:]:
        if craft.distinct(pages, main):
            out.append(pages)
    return out


def own_slide(pg: dict, source: str) -> dict:
    """A page that keeps the layout it was given (a design of the knowledge base, or a model canvas)."""
    hide = pg.get("_hide") or ()
    own = pg["own"]
    if own.get("layout") == "canvas" and own.get("boxes"):
        boxes = bind_boxes(pg, source)
        for bx in boxes:
            if isinstance(bx.get("block"), dict):
                _icons(bx["block"])
        out = {"layout": "canvas", "boxes": boxes, "kicker": pg.get("chapter") or "", "title": pg.get("title") or "",
               "subtitle": pg.get("subtitle") or "", "message": pg.get("message") or "", "source": source, "notes": pg.get("notes") or ""}
        return {a: v for a, v in _scrub_shown(out, hide).items() if v}
    out = {"kicker": pg.get("chapter") or "", **own, **{k: pg.get(k) or "" for k in ("title", "subtitle", "message")}, "source": source, "notes": pg.get("notes") or ""}
    out["blocks"] = [{k: copy.deepcopy(v) for k, v in b.items() if k not in ENGINE} for b in pg["blocks"]]
    return {a: v for a, v in _scrub_shown(out, hide).items() if v}


def slide(pg: dict, k: int, source: str) -> dict:
    """The page as the engine takes it."""
    if pg.get("own"):
        return own_slide(pg, source)
    hide = pg.get("_hide") or ()
    layout, bs = arrange(pg["blocks"], k)
    bs = [copy.deepcopy({a: v for a, v in b.items() if a not in ENGINE}) for b in bs]
    for b, w in zip(bs, _wide(bs, layout)):
        _icons(b)
        n = len(b.get("items") or [])
        if b["type"] == "cards" and layout == "panels" and "col" in b and not b.get("connect") and w < 1.25 and n < 7:       # a narrow column: one under the other, or two by two
            b["cols"] = 1 if n < 4 else 2
        if b["type"] == "table":
            b["grow"] = True
        if b["type"] in ("table", "chart", "diagram", "timeline") and len(bs) > 1:
            b.setdefault("panel", "filled" if pg["k"] % 2 else "outline")
    if pg.get("takeaway"):
        bs.append({"type": "callout", "label": pg.get("lead") or "", "text": pg["takeaway"]})
        if not bs[-1]["label"]:
            bs[-1].pop("label")
    out = {"layout": layout, "kicker": pg.get("chapter") or "", "title": pg["title"], "subtitle": pg.get("subtitle") or "", "message": pg.get("message") or "", "blocks": bs, "source": source, "notes": pg.get("notes") or ""}
    return {a: v for a, v in _scrub_shown(out, hide).items() if v}


# ------------------------------------------------------------------ checking

def _bad(report: dict) -> dict[int, list[dict]]:
    """slide index -> what the engine finds wrong with it, fails first. Craft findings drive repair even as warns."""
    extra = ("coverage", "empty_area", "sparse", "too_much", "squeezed_chart", "title") + CRAFT_RULES
    out = {}
    for s in report.get("slides") or []:
        got = sorted((x for x in s.get("issues") or [] if x.get("severity") == "fail" or x.get("rule") in extra),
                     key=lambda x: x.get("severity") != "fail")
        if got:
            out[s["i"]] = got
    return out


def _open_line(i: int, issues: list[dict], first: int, n_pages: int, lang: str) -> str:
    rule = (issues[0] or {}).get("rule") if issues else ""
    msg = (issues[0] or {}).get("msg") or ""
    said = (SAID if lang == "zh" else SAID_EN).get(rule, msg)
    n = i + 1 + first
    return f"第 {n} 页：{said}" if lang == "zh" else f"page {n}: {said}"


def pick_designs(kept: list[dict]) -> tuple[dict, list[dict]]:
    """Main design plus alternatives that are distinct and not worse on fails."""
    from . import craft
    if not kept:
        raise ValueError("no designs")
    kept = sorted(kept, key=lambda r: (1 if (r.get("report") or {}).get("timed_out") else 0,
                                       int((r.get("report") or {}).get("fails") or 0),
                                       -craft.deck_score(r["pages"])))
    main, alts = kept[0], []
    mf = int((main.get("report") or {}).get("fails") or 0)
    for k in kept[1:]:
        if (k.get("report") or {}).get("timed_out"):
            continue
        if not craft.distinct(k["pages"], main["pages"]):
            continue
        if int((k.get("report") or {}).get("fails") or 0) > mf:
            continue
        alts.append(k)
    return main, alts


def _worth(issues: list[dict] | None) -> tuple:
    return (sum(x.get("severity") == "fail" for x in issues or []), len(issues or []))


def _budgets(i: int, spec: dict, report: dict, lang: str) -> list[str]:
    st, out = budget.style_for({"lang": lang, "pack": spec["style"].get("pack"), "density": spec["style"].get("density")}), []
    recs = {b.get("j"): b["box"] for b in (report.get("boxes") or {}).get(i, [])}
    for j, b in enumerate(spec["slides"][i].get("blocks") or []):
        if j in recs:
            try:
                out += budget.block_lines(i, j, b, recs[j], st, lang == "zh")
            except Exception:                   # a form the budget does not know: the finding itself still stands
                pass
    return out


def write(files: list[tuple[str, str]], photos: list[tuple[str, bytes, str]], request: str, ask, lang: str = "zh", facts: list[dict] | None = None, known: str = "", guide: str = "", pages: int | None = None,
          style: dict | None = None, seed: int = 0, log=lambda t: None, like: dict | None = None, rounds: int = 2, design: bool | None = None, until: float | None = None) -> dict:
    """{"spec", "pages", "plan", "report"}. known: what is remembered about the person and the project. guide: the skill for this kind of deck.
    like: a deck made before ({"pages", "plan"}): the same pages in the same order with the same visuals, for new papers."""
    from doc_studio.like import number
    lines, cut = number(files, "")
    if sum(map(len, lines.values())) < 20:
        raise deck_like.DeckLikeError("add your own papers first: reports, a spreadsheet, notes")
    facts = facts or deck_like.collect(lines, request, ask, log)
    if not facts:
        raise deck_like.DeckLikeError("nothing in these papers fits the request: say in one line what the deck is for")
    tongue, pr, pics = LANGS[lang], deck_like.Proof(facts, lines, lang), deck_like.pictures(photos)
    for p in pics.values():
        p["uri"] = _uri(p["blob"])
    told = "\n".join(f"{f['id']} [{f['type']}] {f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in facts)
    shown = "\n".join(f"{k} {p['name']} ({p['size']}): {p['about']}" for k, p in pics.items()) or "none"
    about = (f"\n\nWhat is known about the person and the project (follow it, never quote it as a source):\n{known}" if known else "") + (f"\n\nHow this kind of deck is made here (story, questions, rules):\n{guide}" if guide else "")
    log("想好每页讲什么" if lang == "zh" else "planning the pages")
    need = asked_pages(request, pages)
    if like:
        n = f"Write exactly {len(like['pages'])} content pages: the pages of last time, in the same order, with the same chapter and the same \"shows\"; only facts and figures are new. Leave a page out only when these facts have nothing for it."
        about += "\n\nThe pages of last time:\n" + "\n".join(f"{i}. [{p.get('chapter') or ''}] {p['title']} | shows: {', '.join(dict.fromkeys(visuals.family(b) or 'points' for b in p['blocks']))}" for i, p in enumerate(like["pages"], 1))
    else:
        n = f"Write {need} content pages." if need else "Write 6 to 14 content pages: as many as the facts carry, never a page that is half empty."
    from . import provider
    was_cap = provider.call_cap
    hold = layout_reserve(need or 8)
    try:
        if until is not None:
            provider.deadline = until - hold
            provider.call_cap = max(60.0, (until - hold) - time.time())
        plan = ask(PLAN.replace("LANG", tongue).replace("FAMILIES", visuals.families_told()).replace("PAGES", n), f"Request: {request}{about}\n\nFacts:\n{told}\n\nPictures:\n{shown}", "pages") or {}
    except Exception as e:          # noqa: BLE001  (a budget miss still yields a deck from the facts)
        log(f"planning: {type(e).__name__}: {e}")
        why = e.__cause__ or e.__context__
        if why is not None and why is not e:
            log(f"planning cause: {type(why).__name__}: {why}")
        plan = {}
    finally:
        provider.call_cap = was_cap
    todo = [p for p in plan.get("pages") or [] if isinstance(p, dict) and p.get("title")][:MOST]
    if not todo:
        floor = floor_plan(facts, request, need)
        plan = {**floor, **{k: plan[k] for k in ("title", "asks", "meta", "subtitle") if plan.get(k)}}
        if request and str(plan.get("title") or "")[:24] in request:
            plan["title"] = _cover_title({}, facts, request)
        todo = plan["pages"]
    if not like and not need:
        todo = gather(todo, {f["id"]: f for f in facts})
    if not like:
        todo = share_facts(todo, {f["id"]: f for f in facts}, need)
    main = []
    for i, p in enumerate(todo):                    # two pages in a row never ask for the same thing
        want = [f for f in p.get("shows") or [] if f in visuals.FAMILIES] or ["points"]
        if main and want[0] == main[-1] and len(want) > 1:
            want = [*want[1:], want[0]]
        p["shows"] = want
        main.append(want[0])
    whole, had = " / ".join(f"{i}. {p['title']}" for i, p in enumerate(todo, 1)), {f["id"]: f for f in facts}
    done = [0]
    spare = [f for f in facts if not any(f["id"] in (p.get("facts") or []) for p in todo)]
    hold = layout_reserve(len(todo) or 8)
    if until is not None:
        provider.deadline = until - hold

    def _from_facts(i, p, mine):
        got = page_from_facts(p, mine, pr, i)
        blocks = [x for x in (tidy(b, pics) for b in got.get("blocks") or [] if isinstance(b, dict)) if x][:5]
        done[0] += 1
        log(f"写好 {done[0]} / {len(todo)} 页" if lang == "zh" else f"wrote {done[0]} of {len(todo)} pages")
        return {"title": str(got.get("title") or p.get("title") or "Overview"), "subtitle": "",
                "message": str(got.get("message") or ""), "blocks": blocks or got.get("blocks") or [],
                "takeaway": str(got.get("takeaway") or ""), "notes": "", "chapter": str(p.get("chapter") or ""),
                "facts": [f["id"] for f in mine], "k": seed + i, "planned": str(p.get("title") or "")}

    def one(job):
        i, p = job
        mine = [had[h] for h in p.get("facts") or [] if h in had]
        if not mine:
            mine = [f for f in facts if not any(f["id"] in (q.get("facts") or []) for q in todo)][:6]
        if not mine:
            return None
        if until is not None and time.time() >= until - hold:
            return _from_facts(i, p, mine)
        try:
            return _one_page(i, p, mine)
        except Exception as e:          # noqa: BLE001  (a broken page is filled from its facts)
            log(f"page {i + 1}: {type(e).__name__}: {str(e)[:80]}")
            return _from_facts(i, p, mine)

    def _one_page(i, p, mine):
        avoid = [visuals.PER_FAMILY[main[i - 1]][0]] if i and main[i - 1] in visuals.PER_FAMILY else []
        shows = p.get("shows") or ["points"]
        forms = visuals.told(shows[:2], avoid).split("\n")
        lead = [ln for ln in forms if any(ln.startswith(f"- {f}:") for k in shows[:2] for f in visuals.PER_FAMILY[k])]
        system = WRITE.replace("LANG", tongue).replace("@MAIN@", "MAIN\n" + "\n".join(lead)).replace("@OTHERS@", "OTHERS\n" + "\n".join(ln for ln in forms if ln not in lead))
        old = like["pages"][i] if like and i < len(like["pages"]) else None
        if old:
            lead, forms = [], [ln for ln in visuals.told([], (), True).split("\n") if any(ln.startswith(f"- {visuals.form(b)}:") for b in old["blocks"])] or forms
            system = WRITE.replace("LANG", tongue).replace("@MAIN@", "The same blocks as last time, in this order: " + "; ".join(f"{visuals.form(b)} \"{b.get('title') or ''}\"" for b in old["blocks"])).replace("@OTHERS@", "\n".join(forms))
        got_pics = [f"{q} {pics[q]['name']} ({pics[q]['size']}): {pics[q]['about']}" for q in p.get("pics") or [] if q in pics]
        prompt = (f"The deck: {plan.get('title') or request}\nAll pages: {whole}\n\nPage {i + 1}: {p['title']}{' (two topics on one page: write ONE new title that covers both, and a block for each)' if p.get('both') else ''}\nTo remember: {p.get('point') or ''}\nShows: {', '.join(shows)}"
                  f"{chr(10) + 'Always: ' + known if known else ''}\n\nFacts:\n" + "\n".join(f"{f['id']} {'[' + f['type'] + '] ' if f['type'] in ('data', 'sum') else ''}{f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in mine) + "\n\nPictures:\n" + ("\n".join(got_pics) or "none"))
        got = {}
        try:
            got = ask(system, prompt, "blocks") or {}
        except Exception as e:          # noqa: BLE001  (this page is filled from its facts; the rest of the deck goes on)
            log(f"page {i + 1}: {type(e).__name__}: {str(e)[:80]}")
        if not (got.get("blocks") and got.get("title")):
            try:
                got2 = ask(FIX.replace("LANG", tongue), f"Page:\n{json.dumps(got, ensure_ascii=False)}\n\nWrong:\n- the page has no blocks\n\nFacts:\n" + "\n".join(f"{f['id']} {f['text']}" for f in mine), "blocks") or {}
            except Exception:           # noqa: BLE001
                got2 = {}
            got = got2 if got2.get("blocks") else got
        got = bind_page(got, {f["id"]: f for f in mine})
        fill_deltas(got)
        prove(got, pr, f"page {i + 1}", True)
        ready = lambda g: once([x for x in (tidy(b, pics) for b in g.get("blocks") or [] if isinstance(b, dict)) if x][:5], g)      # noqa: E731
        blocks = ready(got)
        if not blocks:
            got = page_from_facts(p, mine, pr, i)
            blocks = ready(got) or [x for x in (tidy(b, pics) for b in got.get("blocks") or [] if isinstance(b, dict)) if x]
        if want_dense(request, style):
            have_chart = {i for b in blocks for i in (b.get("facts") or b.get("src") or []) if b.get("type") == "chart"}
            for f in mine:
                if f.get("type") != "data" or f["id"] in have_chart:
                    continue
                parsed = parse_data(f.get("text") or "")
                if parsed and (parsed.get("categories") or parsed.get("series")):
                    ch = fill_chart({"type": "chart", "chart": "column", "src": [f["id"]],
                                     "facts": [f["id"]], "title": parsed.get("title") or ""}, parsed)
                    ch = tidy(ch, pics) or ch
                    if ch:
                        blocks.insert(0, ch)
                        have_chart.add(f["id"])
            blocks = blocks[:5]
            for b in blocks:
                _icons(b)
        if not old and thin(blocks) and got.get("blocks") and (until is None or until - time.time() > hold):
            more = mine + spare[i % max(len(todo), 1)::max(len(todo), 1)][:4]
            try:
                got2 = ask(FIX.replace("LANG", tongue), f"Page:\n{json.dumps(got, ensure_ascii=False)}\n\nWrong:\n- The page is half empty. Keep its blocks and add 1 or 2 more that support its claim with what these facts say and the page does not say yet: a table of the details, cards with 2 points each, the reasons, the open points, who does what. Nothing twice.\n\nForms:\n" + "\n".join(forms)
                           + "\n\nFacts:\n" + "\n".join(f"{f['id']} {f['when'] + ' ' if f['when'] else ''}{f['text']}" for f in more), "blocks") or {}
                prove(got2, pr, f"page {i + 1}", True)
                b2 = ready(got2)
                if sum(map(size, b2)) > sum(map(size, blocks)):
                    got, blocks = {**got, **{k: v for k, v in got2.items() if v}}, b2
            except Exception as e:      # noqa: BLE001
                log(f"page {i + 1} fill: {type(e).__name__}: {str(e)[:80]}")
        body = [b for b in blocks if b["type"] != "kpis"]
        if not old and len(body) == 1 and visuals.form(body[0]) in FLAT:      # a chain alone leaves the page empty: the same steps in a form with height
            may = [f for f, auto in visuals.forms(visuals.matter(body[0]), 3) if auto and f in ("steps", "roadmap", "swimlane", "numbered", "table")]
            if may:
                keep = body[0].get("facts")
                new = visuals.swap({k: v for k, v in body[0].items() if k != "facts"}, may[0])
                blocks[blocks.index(body[0])] = {**new, "facts": keep}
        done[0] += 1
        log(f"写好 {done[0]} / {len(todo)} 页" if lang == "zh" else f"wrote {done[0]} of {len(todo)} pages")
        title = str(got.get("title") or p.get("title") or "").strip() or "Overview"
        return {"title": title, "subtitle": str(got.get("subtitle") or ""), "message": str(got.get("message") or ""), "blocks": blocks, "takeaway": str(got.get("takeaway") or ""),
                "notes": str(got.get("notes") or ""), "chapter": str(p.get("chapter") or ""), "facts": [f["id"] for f in mine],
                "k": old["k"] if old else seed + i, "planned": str(p.get("title") or title)}
    pr_before = 0
    made = []
    for pg in deck_like.together(one, list(enumerate(todo))):
        if not pg:
            continue
        if not pg.get("blocks"):
            p = todo[len(made)] if len(made) < len(todo) else {"title": pg.get("title"), "facts": pg.get("facts")}
            mine = [had[h] for h in (p.get("facts") or []) if h in had] or facts[:8]
            filled = page_from_facts(p, mine, pr, len(made))
            filled["blocks"] = once([x for x in (tidy(b, pics) for b in filled.get("blocks") or [] if isinstance(b, dict)) if x][:5], filled) or filled.get("blocks") or []
            pg = {**pg, **filled, "chapter": str(p.get("chapter") or pg.get("chapter") or ""),
                  "facts": filled.get("facts") or [f["id"] for f in mine], "k": pg.get("k") or seed + len(made),
                  "planned": str(p.get("title") or pg.get("planned") or "")}
        made.append(pg)
    if not made:
        floor = floor_plan(facts, request, need)
        for i, p in enumerate(floor["pages"]):
            mine = [had[h] for h in p.get("facts") or [] if h in had] or facts[:8]
            pg = page_from_facts(p, mine, pr, i)
            pg["blocks"] = once([x for x in (tidy(b, pics) for b in pg.get("blocks") or [] if isinstance(b, dict)) if x][:5], pg) or pg.get("blocks") or []
            pg.update(chapter="", facts=[f["id"] for f in mine], k=seed + i, planned=str(p.get("title") or ""))
            made.append(pg)
        plan = {**floor, **{k: plan[k] for k in ("title", "asks", "meta", "subtitle") if plan.get(k)}}
    ground(made, facts, ask, log)
    if want_dense(request, style):
        stamp_chapters(made, lang)
        for p in made:
            fill_deltas(p)
            for b in p.get("blocks") or []:
                if isinstance(b, dict):
                    _icons(b)
    dropped = pr.off[pr_before:]
    if pics:
        web_pics = [k for k, p in pics.items() if re.search(r"https?://", p.get("about") or "")]
        if web_pics and made and not any(b.get("type") == "image" for p in made for b in p["blocks"]):
            k = web_pics[0]
            p = pics[k]
            src_url = re.search(r"https?://\S+", p.get("about") or "")
            about = p.get("about") or ""
            lic = "CC-BY" if "CC-BY" in about else ("Pexels" if "pexels" in about.lower() else "CC0")
            credit = (src_url.group(0) if src_url else about)
            made[0]["blocks"].append({"type": "image", "src": p["uri"], "licence": lic, "kind": "photo",
                                      "alt": p["name"][:80], "caption": (p.get("name") or "")[:80],
                                      "credit": credit})
    if design is None:
        design = os.environ.get("DECK_STUDIO_DESIGN", "1") != "0"
    src = _source(files, lang, facts)
    hide = _hide_ids(facts, "\n".join(lines.values()))
    for p in made:
        p["_hide"] = hide

    def mend(pg, wrong):
        if (pg.get("own") or {}).get("layout") == "canvas":
            return compose(pg, ask, tongue, "Fix these faults from the page review: " + "; ".join(wrong[:8]),
                           seed=seed, source=src, style=style or {})
        return _repair(pg, wrong, ask, tongue, pr, pics, had)

    want = 1 if like or not design else n_designs()
    look = style or {}
    hold = layout_reserve(len(made))
    from . import craft
    was_dead = provider.deadline
    try:
        if until is not None:
            provider.deadline = until - hold
        if not like and design and (until is None or until - time.time() > hold + 8):
            log("每页自己排版" if lang == "zh" else "placing each page")

            def one_job(job):
                i, pg = job
                if until is not None and time.time() >= until - hold:
                    return i, pg
                q = copy.deepcopy(pg)
                q.pop("own", None)
                hint = inspire(q, 0, request, look, concept="")
                try:
                    q = compose(q, ask, tongue, hint, i, seed=seed, variant=0, source=src, style=look,
                                rounds=1, retries=0)
                except Exception as e:      # noqa: BLE001  (this layout miss keeps the arranged page)
                    log(f"layout page {i + 1}: {type(e).__name__}: {str(e)[:80]}")
                return i, q

            jobs = list(enumerate(made))
            placed_rows = deck_like.together(one_job, jobs) if len(jobs) > 1 else [one_job(j) for j in jobs]
            composed = copy.deepcopy(made)
            for i, pg in placed_rows:
                composed[i] = pg
            designed = [composed]
        else:
            designed = [made]
        if want > 1 and not like:
            alt = cheap_design(designed[0], 1)
            if craft.distinct(alt, designed[0]):
                designed.append(alt)
    finally:
        provider.deadline = was_dead
    kept = []
    for v, pages in enumerate(designed):
        if until is not None and kept and (time.time() >= until or (v and until - time.time() < hold)):
            break
        knob = KNOBS[v % len(KNOBS)] if (look.get("pack") or LOOKS[0]) in HOW else {}
        st = {**look, **knob, "seed": seed + v * 17}
        n_tries = 0 if like else (1 if until is not None else 5)
        if until is not None and until - time.time() < hold:
            n_tries = 0
        got = finish(pages, plan, lang, st, seed + v * 17, src, log, mend,
                     1 if until is not None else rounds, vary=not like, tries=n_tries, until=until)
        kept.append({**got, "plan": plan})
        if len(kept) >= max(want, 1):
            break
    if not kept:
        st = {**look, **(KNOBS[0] if (look.get("pack") or LOOKS[0]) in HOW else {}), "seed": seed}
        kept.append({**finish(made, plan, lang, st, seed, src, log, mend,
                              1 if until is not None else rounds, vary=not like,
                              tries=0, until=until), "plan": plan})
    out, alts = pick_designs(kept)
    if want > 1 and not alts:
        from . import craft
        alt_pages = cheap_design(out["pages"], 1)
        if craft.distinct(alt_pages, out["pages"]):
            st = {**look, **(KNOBS[1 % len(KNOBS)] if (look.get("pack") or LOOKS[0]) in HOW else {}), "seed": seed + 17}
            spec = build_spec(alt_pages, plan, lang, st, seed + 17, src)
            mf = int((out.get("report") or {}).get("fails") or 0)
            alts = [{"spec": spec, "pages": alt_pages, "boxes": [],
                     "first": len(spec["slides"]) - len(alt_pages),
                     "report": {"ok": True, "pages": len(spec["slides"]), "score": 0, "fails": mf,
                                "open": [], "slides": [], "deck_issues": [], "timed_out": False},
                     "plan": plan}]
    seen = set()
    out["report"].update(facts=len(facts), lines=len(lines), cut=cut, asks=plan.get("asks") or [], dropped=[d for d in dropped if not (d["text"] in seen or seen.add(d["text"]))][:20], pictures_unused=[p["name"] for k, p in pics.items() if not any(k in (q.get("pics") or []) for q in todo)][:12], designs=1 + len(alts))
    return {**out, "plan": plan, "alts": alts}


def size(b: dict) -> int:
    """About how much of a page a block fills with its own content: characters, and more for what is drawn."""
    n = sum(len(str(v)) for _, v in leaves({k: v for k, v in b.items() if k != "facts"}))
    return n + {"chart": 110, "diagram": 70, "image": 160, "table": 50}.get(b["type"], 0)


def thin(blocks: list[dict]) -> bool:
    body = [b for b in blocks if b["type"] != "kpis"]
    wide = any("\u3400" < c < "\u9fff" for b in blocks for _, v in leaves(b) for c in str(v))
    return not body or sum(map(size, blocks)) < (230 if wide else 420) or len(body) == 1 and visuals.form(body[0]) in FLAT


def once(blocks: list[dict], pg: dict) -> list[dict]:
    """Nothing stands twice: a key figure that a card also shows, a point that repeats the text above it, one figure alone in a strip."""
    said = {f"{x.get('value')}" for b in blocks if b["type"] == "cards" for x in b.get("items") or [] if x.get("value") not in (None, "")}
    for b in blocks:
        for x in b.get("items") or [] if b["type"] in ("cards", "bullets") else []:
            if isinstance(x, dict) and x.get("points"):
                t = re.sub(r"\W", "", str(x.get("text") or "") + str(x.get("title") or ""))
                x["points"] = [p for p in x["points"] if re.sub(r"\W", "", str(p)) not in t]
                if not x["points"]:
                    x.pop("points")
        if b["type"] == "chart" and b.get("chart") in ("column", "hbar", "line", "lollipop") and len(b.get("categories") or []) == 2 and b.get("values"):
            new = visuals.make("tiles", visuals.matter(b))
            facts = b.get("facts")
            b.clear()
            b.update(new, facts=facts)
        if b["type"] == "chart" and b.get("chart") in ("column", "hbar", "lollipop", "donut") and b.get("values") and len(b["categories"]) > 3 and not b.get("series"):
            v, c = b["values"], b["categories"]
            for i, n in enumerate(c):               # a total among its parts makes every part look small
                if re.fullmatch(r"\s*(合计|总计|总额|小计|total|sum)\s*", str(n), re.I) and isinstance(v[i], (int, float)):
                    b["values"], b["categories"] = v[:i] + v[i + 1:], c[:i] + c[i + 1:]
                    b["title"] = f"{b.get('title') or ''} ({str(n).strip()} {visuals._show(v[i])}{b.get('unit') or ''})".strip()
                    b.pop("highlight", None)
                    break
            if b["chart"] in ("hbar", "column") and visuals.close(b["values"]) and not visuals.TIME.match(str(b["categories"][0])):
                b["chart"] = "lollipop"
    out = []
    for b in blocks:
        if b["type"] == "kpis" and len(blocks) > 1:
            b["items"] = [x for x in b["items"] if str(x.get("value")) not in said]
            words = json.dumps([o for o in blocks if o is not b], ensure_ascii=False) + str(pg.get("title")) + str(pg.get("message"))
            if not b["items"] or len(b["items"]) == 1 and str(b["items"][0].get("value")) in words:
                continue
        out.append(b)
    kp = [b for b in out if b["type"] == "kpis"]
    for b in kp[1:]:                                # two strips are one
        if len(kp[0]["items"]) + len(b["items"]) <= 6:
            kp[0]["items"] += b["items"]
            kp[0]["facts"] = sorted({*(kp[0].get("facts") or []), *(b.get("facts") or [])})
            out.remove(b)
    return out


def want_dense(request: str = "", style: dict | None = None) -> bool:
    if (style or {}).get("density") == "dense":
        return True
    return bool(re.search(r"dense|packed|密集|详实|复盘|经营分析|work.?report", request or "", re.I))


def share_facts(todo: list[dict], had: dict, cap: int | None = None) -> list[dict]:
    """Each fact, and every [data] table, is on one page. Unused tables get a page of their own."""
    taken, out = set(), []
    for p in todo:
        if cap and len(out) >= cap:
            break
        p = dict(p)
        keep = []
        for h in p.get("facts") or []:
            if h in taken or h not in had:
                continue
            keep.append(h)
            taken.add(h)
        if not keep:
            rest = [i for i in had if i not in taken]
            if not rest:
                continue
            keep, taken = [rest[0]], taken | {rest[0]}
        p["facts"] = keep
        out.append(p)
    for hid, f in had.items():
        if cap and len(out) >= cap:
            break
        if f.get("type") == "data" and hid not in taken:
            title = str(f.get("text") or "").split("\uff1a")[0].split(":")[0].strip()[:80] or hid
            out.append({"chapter": "", "title": title, "point": "", "facts": [hid], "shows": ["trend"], "pics": []})
            taken.add(hid)
    return out or list(todo)


def stamp_chapters(pages: list[dict], lang: str = "zh") -> list[dict]:
    """Long decks get section names so build_spec can add an agenda page."""
    if len(pages) < 8:
        return pages
    n_ch = len({p.get("chapter") for p in pages if p.get("chapter")})
    if 3 <= n_ch <= 7:
        return pages
    bands = 4 if len(pages) < 12 else 5
    size = max(1, (len(pages) + bands - 1) // bands)
    for i, p in enumerate(pages):
        if p.get("chapter"):
            continue
        head = pages[(i // size) * size]
        label = str(head.get("chapter") or head.get("title") or "")[:16]
        p["chapter"] = label or (f"第{i // size + 1}部分" if lang == "zh" else f"Part {i // size + 1}")
    return pages


def gather(todo: list[dict], had: dict) -> list[dict]:
    """Pages with too little to say are put together with a neighbour before anybody writes them."""
    def load(p):
        return sum({"data": 3, "sum": 1.2}.get(had[h]["type"], 1 + (len(had[h]["text"]) > 70) * .5) for h in p.get("facts") or [] if h in had) + 1.5 * len(p.get("pics") or [])
    todo = [dict(p) for p in todo]
    while len(todo) > 3:
        w = [load(p) for p in todo]
        may = [(w[i] + w[j], i, j) for i in range(len(todo)) for j in (i + 1,) if j < len(todo) and min(w[i], w[j]) < 4 and w[i] + w[j] <= 8.5 and not (todo[i].get("both") and todo[j].get("both"))]
        if not may:
            break
        _, i, j = min(may, key=lambda x: (x[0] + 2 * (todo[x[1]].get("chapter") != todo[x[2]].get("chapter")), x[1]))
        a, b = todo[i], todo[j]
        lead, more = (a, b) if w[i] >= w[j] else (b, a)
        cut = lambda k: list(dict.fromkeys([*(lead.get(k) or []), *(more.get(k) or [])]))        # noqa: E731
        todo[i:j + 1] = [{**lead, "title": f"{lead['title']} + {more['title']}", "point": f"{lead.get('point') or ''} + {more.get('point') or ''}", "facts": cut("facts"), "shows": cut("shows")[:3], "pics": cut("pics"), "both": True}]
    return todo


def _source(files: list[tuple[str, str]], lang: str, facts: list[dict] | None = None) -> str:
    """A footer from the papers' tables and periods, never the uploaded file name."""
    prefix = "资料来源：" if lang == "zh" else "Source: "
    bits = []
    for f in facts or []:
        if f.get("type") == "data":
            t = str(f.get("text") or "").split("\uff1a")[0].split(":")[0].strip()
            if 2 < len(t) <= 40:
                bits.append(t)
        w = str(f.get("when") or "").strip()
        if w:
            bits.append(w)
    bits = list(dict.fromkeys(bits))[:3]
    if bits:
        return prefix + ("、" if lang == "zh" else ", ").join(bits)
    return prefix + ("所附材料" if lang == "zh" else "the papers")


def _uri(blob: bytes) -> str:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob)))
    im = im.convert("RGB") if im.mode != "RGBA" else Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
    im.thumbnail((1500, 1500))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=86)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def _repair(pg: dict, wrong: list[str], ask, tongue: str, pr, pics: dict, had: dict) -> dict:
    """The page put right by the model; pictures stay out of the prompt."""
    slim = {k: v for k, v in pg.items() if k in ("title", "subtitle", "message", "takeaway", "notes")}
    hold = {}
    slim["blocks"] = []
    for b in pg["blocks"]:
        c = {k: v for k, v in b.items() if k != "facts"}
        c["src"] = b.get("facts") or pg["facts"]
        if b["type"] == "image":
            c = {"type": "image", "pic": f"X{len(hold)}", "caption": b.get("caption", ""), "src": c["src"]}
            hold[c["pic"]] = b
        slim["blocks"].append(c)
    got = bind_page(ask(FIX.replace("LANG", tongue), f"Page:\n{json.dumps(slim, ensure_ascii=False)}\n\nWrong:\n" + "\n".join(f"- {w}" for w in wrong) + "\n\nFacts:\n" + "\n".join(f"{h} {had[h]['text']}" for h in pg["facts"] if h in had), "blocks"), had)
    prove(got, pr, "repair", True)
    blocks = [hold.get(b.get("pic")) or tidy(b, pics) for b in got.get("blocks") or [] if isinstance(b, dict)]
    return {**pg, **{k: str(got.get(k) or pg.get(k) or "") for k in ("title", "subtitle", "message", "takeaway", "notes")}, "blocks": [b for b in blocks if b] or pg["blocks"]}


def rewrite(pg: dict, words: str, ask, lang: str, facts: list[dict], lines: dict[str, str], photos: list, shows: list[str] | None = None) -> tuple[dict, list[dict]]:
    """One page changed the way the person says. Every figure is proved as before; (page, what was left out)."""
    pr, pics = deck_like.Proof(facts, lines, lang), deck_like.pictures(photos)
    for p in pics.values():
        p["uri"] = _uri(p["blob"])
    had = {f["id"]: f for f in facts}
    wrong = [f"The person asks: {words}", "Do what the person asks, also when it means other blocks, another form or other facts.", "Forms you may use:\n" + visuals.told(shows or [], (), True)]
    if pics:
        wrong.append("Pictures you may use ({\"type\": \"image\", \"pic\": \"P1\"}): " + "; ".join(f"{k} {p['about'][:60]}" for k, p in pics.items()))
    return _repair({**pg, "facts": list(had)}, wrong, ask, LANGS[lang], pr, pics, had), pr.off


def build_spec(pages: list[dict], plan: dict, lang: str, style: dict | None, seed: int, source: str) -> dict:
    zh = lang == "zh"
    art, how = COVERS[seed % len(COVERS)]
    slides = [{"layout": "cover", "variant": {"cover": how}, **({"image": {"art": art, "hero": True}} if art else {}), "title": plan.get("title") or pages[0]["title"], "subtitle": plan.get("subtitle") or "", "meta": [{"label": str(m.get("label") or ""), "value": str(m.get("value") or "")} for m in plan.get("meta") or [] if isinstance(m, dict) and m.get("value")][:4]}]
    if len(pages) >= 8:
        names = list(dict.fromkeys(p["chapter"] for p in pages if p.get("chapter")))
        items = [{"title": c, "text": next(p["title"] for p in pages if p.get("chapter") == c)} for c in names] if 3 <= len(names) <= 7 else []
        if items:
            slides.append({"layout": "agenda", "title": "目录" if zh else "Contents", "items": items})
    slides += [slide(p, p["k"], source) for p in pages]
    pack = (style or {}).get("pack") or LOOKS[0]
    how = HOW.get(pack, {})
    return {"kind": "deck", "meta": {"title": slides[0]["title"], "lang": lang, "source": source, "cover_photo": not art},
            "style": {"pack": pack, "density": "dense", "variety": True, **how, "seed": seed,
                      "visual_qc": "warn", "craft": "pitch", **(style or {})}, "slides": slides}


def _preview(spec: dict, until: float | None = None) -> dict:
    """engine.preview, stopped when the time budget is gone so the best deck so far can still be saved."""
    return safe_preview(spec, shots=[], width=960, until=until)


def finish(pages: list[dict], plan: dict, lang: str, style: dict | None, seed: int, source: str, log=lambda t: None, repair=None, rounds: int = 2, vary: bool = True, tries: int = 5, until: float | None = None) -> dict:
    """Pages -> a spec that passes the engine's checks, or the best one found. No model unless `repair` is given."""
    pages = copy.deepcopy(pages)
    for p in pages:
        if p.get("own"):
            continue
        drawn = [{**n, "facts": b.get("facts")} for b in p.get("blocks") or []
                 if (n := drawable({k: v for k, v in b.items() if k != "facts"}))]
        if drawn:
            p["blocks"] = drawn
        else:
            text = str(p.get("message") or p.get("point") or p.get("title") or "Overview")
            extra = str(p.get("takeaway") or p.get("subtitle") or text)
            p["blocks"] = [{"type": "cards", "items": [{"title": "", "text": text[:180]},
                                                       {"title": "", "text": extra[:180]}],
                            "facts": p.get("facts")}]
    changed = []
    if vary:
        boxed, free = [], [p for p in pages if not p.get("own")]
        for p in free:
            lay, bs = arrange(p["blocks"], p["k"])
            w = {json.dumps({a: v for a, v in b.items() if a not in ("col", "col_weight", "across", "weight")}, sort_keys=True, ensure_ascii=False, default=str): x for b, x in zip(bs, _wide(bs, lay))}
            boxed.append([(b, w.get(json.dumps(b, sort_keys=True, ensure_ascii=False, default=str), 1.8)) for b in p["blocks"]])
        facts = [[b.get("facts") for b in p["blocks"]] for p in free]
        changed = visuals.vary(boxed, seed)
        for p, fs in zip(free, facts):
            for b, f in zip(p["blocks"], fs):
                b["facts"] = f

    def look(ps):
        spec = build_spec(ps, plan, lang, style, seed, source)
        first = len(spec["slides"]) - len(ps)
        try:
            got = _preview(spec, until)
        except TimeoutError:
            log("排版检查超时，先保存已有结果" if lang == "zh" else "layout check ran out of time; saving the best so far")
            nfail = max(1, len(ps))
            return spec, {"ok": False, "pages": len(spec["slides"]), "score": None, "fails": nfail,
                          "open": ["preview timed out; layout was not checked"], "slides": [], "deck_issues": [],
                          "boxes": {}, "timed_out": True}, {}
        rep = got["report"]
        return spec, rep, {i - first: x for i, x in _bad(rep).items() if i >= first}
    log("排版、检查" if lang == "zh" else "laying out and checking")
    spec, rep, bad = look(pages)
    timed = bool(rep.get("timed_out"))
    best, _last = [(copy.deepcopy(p), _worth(bad.get(i))) for i, p in enumerate(pages)], dict(bad)
    now = [w for _, w in best]
    all_canvas = bool(pages) and all(p.get("own") for p in pages)
    extra = 0 if timed or not tries else tries
    if extra and not any(_worth(x)[0] for x in bad.values()):
        extra = 0
    if extra and until is not None and until - time.time() < 15:
        extra = 0
    start = 5 if all_canvas and repair else 0
    for turn in range(start, 5 + rounds) if extra else ():
        if until is not None and time.time() >= until:
            break
        fail_i = [i for i, (bp, w) in enumerate(best) if w[0] or turn < 3 and w[1] > 1 or turn > 4 and w[1] > 2]
        layout_i = [i for i in fail_i if not best[i][0].get("own")]
        canvas_i = [i for i in fail_i if best[i][0].get("own")]
        todo = layout_i if turn < 5 else fail_i
        if turn > 4 and not repair:
            break
        cand = [copy.deepcopy(p) for p, _ in best]
        did = False
        if turn < 3 and todo:
            did = True
            for i in todo:
                cand[i]["k"] += 1 + turn
        elif turn < 5 and todo:
            did = True
            for i in todo:
                hit = {order(cand[i])[int(j)] for x in _last.get(i, []) for j in re.findall(r"blocks\[(\d+)\]", x.get("msg", "")) if int(j) < len(cand[i]["blocks"])}
                for j in hit or range(len(cand[i]["blocks"])):
                    old = cand[i]["blocks"][j]
                    if visuals.form(old) in ("tiles", "rings"):
                        continue
                    may = [f for f, auto in visuals.forms(visuals.matter({k: v for k, v in old.items() if k != "facts"}), 1.4) if auto and f != visuals.form(old)]
                    if may:
                        cand[i]["blocks"][j] = {**visuals.swap({k: v for k, v in old.items() if k != "facts"}, may[(turn - 3) % len(may)]), "facts": old.get("facts")}
        mend_i = fail_i if turn >= 5 else (canvas_i if repair else [])
        if repair and mend_i:
            did = True
            log("改不合适的页" if lang == "zh" else "repairing pages")
            first = len(spec["slides"]) - len(cand)
            bspec, brep, bbad = look(cand)

            def mend(i):
                from . import craft
                room = _budgets(i + first, bspec, brep, lang)
                wrong = [f"{x.get('rule')}: {x.get('msg')}" for x in bbad.get(i, [])][:6] + room[:12]
                wrong += [str(x) for x in (cand[i].get("_review_issues") or [])][:6]
                if cand[i].get("_judge_why"):
                    wrong.append(str(cand[i]["_judge_why"]))
                out = repair(cand[i], wrong) if wrong else cand[i]
                if (out.get("own") or {}).get("layout") == "canvas" and (out.get("own") or {}).get("boxes"):
                    out["own"] = {**out["own"], "boxes": craft.mend(out["own"]["boxes"], out)}
                return out
            for i, new in zip(mend_i, deck_like.together(mend, mend_i)):
                cand[i] = new
            todo = sorted(set(todo) | set(mend_i))
        if not did:
            continue
        try:
            spec, rep, bad = look(cand)
        except engine.SpecError:
            continue
        if rep.get("timed_out"):
            break
        for i in todo:
            w = _worth(bad.get(i))
            if w < best[i][1]:
                best[i], _last[i] = (copy.deepcopy(cand[i]), w), bad.get(i, [])
    if (not timed) and ([w for _, w in best] != now or [p for p, _ in best] != pages):
        if until is None or time.time() + 8 < until:
            pages = [p for p, _ in best]
            spec, rep, bad = look(pages)
            timed = bool(rep.get("timed_out"))
    forms, first = [[visuals.form(b) for b in p["blocks"]] for p in pages], len(spec["slides"]) - len(pages)
    boxes = []
    for i, p in enumerate(pages):
        at = {b.get("j"): b["box"] for b in (rep.get("boxes") or {}).get(i + first, [])}
        boxes.append({n: [round(v / d, 4) for v, d in zip(at[j], (1920, 1080, 1920, 1080))] for j, n in enumerate(range(len(p["blocks"])) if p.get("own") else order(p)) if j in at})
    open_ = [_open_line(i, x, first, len(pages), lang) for i, x in bad.items() if _worth(x)[0]]
    fails = int(rep.get("fails") or 0)
    if timed:
        fails = max(1, fails, len(pages))
        open_ = open_ + ["preview timed out; layout was not checked"]
    return {"spec": spec, "pages": pages, "boxes": boxes, "first": first,
            "report": {"ok": (not timed) and fails == 0 and not any(_worth(x)[0] for x in bad.values()),
                       "pages": len(spec["slides"]),
                       "score": None if timed else rep.get("score"), "fails": fails, "open": open_,
                       "slides": [] if timed else rep.get("slides"),
                       "deck_issues": [] if timed else (rep.get("deck_issues") or []),
                       "forms": forms, "varied": changed, "timed_out": timed}}
