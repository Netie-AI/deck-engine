"""Two pages from a sorted plan: first what stands where, then the words, then an editor who reads the finished pages.

Layout, words and changes are the model's. The code measures room, proves figures, gives the page the lanes the layout asks for, and takes a change back
when the pages are worse with it. No score of likeness steers anything."""
from __future__ import annotations

import json
import re
from collections.abc import Callable

from . import ask_schema, page_flaws, same_map
from . import deck_like as DL
from .plan_sort import STATES, STATES_EN, SortError, _around, _obj, when, wide

ROUNDS = 3
EDITS = 4                                                   # times the editor reads the pages; it stops earlier when its list holds
SOFT = re.compile(r"^half empty")                           # worth one question, never a fault: empty is better than unrelated


# ------------------------------------------------------------------ facts of the pages

def facts_of(got: dict, quarters: bool = False, lang: str = "zh") -> list[dict]:
    said, out = STATES if lang == "zh" else STATES_EN, []

    def put(kind, text, src, at="", name=""):
        out.append({"id": f"H{len(out) + 1}", "type": kind, "text": text, "when": at, "src": src, "name": name})
    if got["goal"]["text"]:
        put("person", got["goal"]["text"], got["goal"]["src"])
    for g in got["gaps"]:
        put("open", f"{g['about']}：{g['now']} -> {g['wanted']}", g["src"])
    for t in got["things"]:
        steps = "；".join(f"{s['what']}（{'，'.join(q for q in (when(s, quarters), said.get(s['status'], ''), s['proof']) if q)}）" for s in t["steps"])
        put("work" if all(s["status"] == "done" for s in t["steps"]) else "plan", f"【{t['name']}】{t['group']}：{steps}", list(dict.fromkeys(i for s in t["steps"] for i in s["src"])), name=t["name"])
    return out


STORY = """REQUEST
How these two pages tell it:
- A fact that opens with 【name】 is one thing. Write its name exactly so, without the brackets, wherever it stands: the reader follows it by its name into a workbook. Never write H1, L1 or any other number or code for a thing.
- A card is one thing, under its name. Its lines, 2 to 4, short, each makes sense alone: what is done, how much of it (the figure or the paper that proves it), and alone on the last line the time or the state.
- A box answers its label or its heading and nothing else. What stands in a card is not said again in a box: a box says what the cards do not say.
- A box about gaps says the gaps themselves, from the facts marked [open]: what is there and what is missing, the largest first.
- No line that would be true for anybody's plan, none about the page itself ("see the table", "everything has a proof").
- Table: a row is one kind of work; its cell has a line for each of its things, "**name**：what will be reached, with its figure". The time column has a line for each of these lines, in the same order. A column holds one kind of thing. No cell stays empty.
- Say a thing as somebody who did it would tell a colleague. A state is the state the facts give."""


# ------------------------------------------------------------------ what stands where

LAYOUT = """You decide what stands where on two pages, before a word is written. The pages keep the look of a sample; how many lanes and what each part means is yours, from what this plan and this request need.
Language of names and labels: LANG.
Page 1
- "lanes": SHAPE Each lane holds one kind of thing; its "name" says which kind and to what end, at most 12 characters. "things": the names of its cards, the most important first. Customers and running projects have a card each; what is finished and leads to nothing more has none.
- "rows": exactly ROWS, from top to bottom: "label" at most 4 characters, "says" the question it answers. The first is the row of cards. The others answer what the cards leave open: what is done already, what is missing, how it is measured. Every lane must be able to give an answer of the same kind, so check it for each lane before you choose; a row of the sample whose question this plan cannot answer in every lane gets another question. Names of people only when the plan names a person for that very work in every lane.
- "boxes" (both pages): one for each of these other places: BOXES. "about": a label or heading that is true of what stands there, and what each place says. A label "gap" stands before what is missing, never before the goal. It is what it says that no card and no row says: how the goal is reached, how success is measured, what rhythm the work has. Two places never say the same.
- "main": the one or two things the reader asks about first, the first one first: what the person named first in an answer or in the request, else the largest running customer matter. Only these stand out in colour, so two at most.
Page 2
- "columns": for each column of the table (HEADS; column WIDE is the widest and holds the lines of the things) its head in new words and the one kind of thing it holds in every row: only customers and projects, or only proofs, or only dates, never a mixture. Go through your rows: a column that some of them cannot fill ("customer" for a course) is the wrong column, take one that all can (the proof, the next date with the person, what it helps).
- "table": groups of rows; a row has a "kind" (at most 5 characters) and its "things", 1 to 4 names that are all of that kind (a course does not stand in a row of customers). Every thing that is not finished stands in exactly one row. At most TABLEROWS rows, and TABLELINES things in all.
Use the names exactly as given. A thing may stand on both pages, never twice on one."""


def shape_of(blob: bytes, name: float = 0) -> dict:
    """What a layout may ask of the sample: its lanes, the rows below them, the other headed places, the table."""
    from .same_hand import Hand
    d = Hand(blob)
    n = next((k for k in range(1, len(d.s.pages) + 1) if d.lanes(k)), 0)
    top = d.s.pages[n - 1] if n else next((q for q in d.s.pages if q.get("map")), d.s.pages[0])
    m, by = top.get("map") or {}, {x.id: x for x in top["slots"]}
    lanes = d.lanes(n) if n else []
    inside = {c["name"].id for q in lanes for c in q["cards"]}
    table = next((x for q in d.s.pages for x in q["slots"] if x.kind == "table"), None)
    left = min((q["x"] for q in lanes), default=0)
    held = {k for ks in (m.get("heads") or {}).values() for k in ks} | {b for _, b in m.get("cards") or []}
    free = [x for x in top["slots"] if x.kind == "text" and x.id not in held | inside and all(x is not q["head"] and x not in q["under"] for q in lanes)] if lanes else []

    def beside(slots: list, edge: float, least: int, skip: set) -> dict[str, list[str]]:
        """A label on the left and the places it stands before."""
        got = {}
        for x in slots:
            if x.rect[0] + x.rect[2] <= edge + 4 and x.id not in skip:
                by_it = [q for q in slots if q.rect[0] >= edge - 4 and x.rect[1] - 4 <= q.rect[1] + min(q.rect[3], 30) / 2 <= x.rect[1] + x.rect[3] + 4]
                if len(by_it) >= least:
                    got[x.id] = [q.id for q in sorted(by_it, key=lambda q: q.rect[0])]
        return got
    bands = beside(free, left, 2, {i for i, _ in m["rows"]}) if lanes else {}
    side = {}                                               # the same on the page of the table
    for q in d.s.pages:
        if table is not None and any(x is table for x in q["slots"]) and q is not top:
            slots = [x for x in q["slots"] if x.kind == "text" and x.id != q["title"]]
            labels = [x for x in slots if x.rect[2] < d.s.W * .2 and x.rect[0] < d.s.W * .12]
            if labels:
                side = beside(slots, max(x.rect[0] + x.rect[2] for x in labels), 1, set())
    out = {"page": n or top["n"], "lanes": [len(q["cards"]) for q in lanes], "cards": 0 if lanes else len(m.get("cards") or []), "most": 0,
           "rows": [i for i, _ in sorted(m.get("rows") or [], key=lambda r: by[r[0]].rect[1])] if lanes else [],
           "boxes": {**{i: [by[k].was[0][:14] for k in ks] for i, ks in (m.get("heads") or {}).items()}, **({a: [by[b].was[0][:14]] for a, b in m.get("cards") or [] if a not in inside} if lanes else {})}, "bands": bands, "side": side,
           "say": {x.id: " ".join(x.was)[:30] for q in d.s.pages for x in q["slots"] if x.kind == "text"}, "table": None}
    if lanes:
        from .same_hand import most_cards
        out["most"] = most_cards(lanes, name)
    if table is not None:
        z = max(9.0, min(table.looks.values(), default=11) * .9)
        rows = min(len(table.was) + 1, 10)
        out["table"] = {"id": table.id, "heads": [c for c in table.was[0]["c"] if c], "rows": rows, "lines": max(len(table.was) - 1, int((table.room - 8 * rows) / (z * DL.LINE)) - 1),
                        "open": [q["open"] for q in table.was], "wide": 1 + max(range(len(table.shape.table.columns)), key=lambda k: table.shape.table.columns[k].width)}
    return out


def _clean(got: dict) -> dict:
    said = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()      # noqa: E731
    some = lambda v: v if isinstance(v, list) else []      # noqa: E731
    names = lambda v: [said(q.get("name") if isinstance(q, dict) else q) for q in some(v)]      # noqa: E731
    dicts = lambda v: [q for q in some(v) if isinstance(q, dict)]      # noqa: E731
    return {"lanes": [{"name": said(q.get("name")), "things": names(q.get("things"))} for q in dicts(got.get("lanes"))], "rows": [{"label": said(q.get("label")), "says": said(q.get("says"))} for q in dicts(got.get("rows"))],
            "boxes": [{"box": said(q.get("box")), "about": said(q.get("about"))} for q in dicts(got.get("boxes"))], "main": names(got.get("main")),
            "columns": [{"head": said(q.get("head")), "holds": said(q.get("holds"))} for q in dicts(got.get("columns"))],
            "table": [{"group": said(g.get("group")), "rows": [{"kind": said(r.get("kind")), "things": names(r.get("things"))} for r in dicts(g.get("rows"))]} for g in dicts(got.get("table"))]}


def layout_faults(y: dict, shape: dict, things: list[dict], bans: list[Callable[[str], str]] | None = None) -> list[str]:
    known, out = {t["name"] for t in things}, []
    cards, rows = [n for q in y["lanes"] for n in q["things"]], [r for g in y["table"] for r in g["rows"]]
    placed = [n for r in rows for n in r["things"]]
    if missing := [i for i in [*shape["bands"], *shape["boxes"], *shape["side"]] if i not in {q["box"] for q in y["boxes"] if q["about"]}]:
        out.append(f"boxes: nothing said about {', '.join(missing)}")
    for where, names in (("lanes", cards), ("table", placed)):
        if odd := [n for n in dict.fromkeys(names) if n not in known]:
            out.append(f"{where}: {', '.join(odd)} is no name of the list")
        if twice := [n for n in dict.fromkeys(names) if names.count(n) > 1]:
            out.append(f"{where}: {', '.join(twice)} stands there twice")
    if shape["lanes"]:
        if not 2 <= len(y["lanes"]) <= 5 or not all(q["things"] and q["name"] for q in y["lanes"]):
            out.append("2 to 5 lanes, each with a name and cards")
        if len(cards) > shape["most"]:
            out.append(f"{len(cards)} cards side by side cannot be read: at most {shape['most']}. The others stand in the table")
        if len(y["rows"]) != len(shape["rows"]):
            out.append(f"rows: {len(y['rows'])}, the page has {len(shape['rows'])}")
    elif shape["cards"] and len(cards) != min(shape["cards"], len(known)):
        out.append(f"{len(cards)} cards, the page has {shape['cards']}")
    if shape["table"]:
        if len(rows) > shape["table"]["rows"]:
            out.append(f"table: {len(rows)} rows, there is room for {shape['table']['rows']}")
        if len(placed) > shape["table"]["lines"]:
            out.append(f"table: {len(placed)} things, there is room for {shape['table']['lines']} lines")
    gone = [t["name"] for t in things if any(s["status"] != "done" for s in t["steps"]) and t["name"] not in cards + placed]
    if gone:
        out.append(f"{', '.join(gone)}: not finished and on neither page")
    out += [f"\"{t[:30]}\": {w}" for t in [*(q["name"] for q in y["lanes"]), *(q["label"] for q in y["rows"]), *(q["about"] for q in y["boxes"]), *(q["head"] for q in y["columns"])] for ban in bans or [] if (w := ban(t))]
    if odd := [n for n in y["main"] if n not in known]:
        out.append(f"main: {', '.join(odd)} is no name of the list")
    return out


def lay_out(sorted_: dict, shape: dict, request: str, ask, lang: str = "zh", log=lambda t: None, bans: list[Callable[[str], str]] | None = None) -> dict | None:
    """What stands where, or None when the model finds no layout that holds: then the pages are written as the sample is cut."""
    said = STATES if lang == "zh" else STATES_EN
    n, t = len(shape["lanes"]), shape["table"]
    system = (LAYOUT.replace("LANG", "Simplified Chinese" if lang == "zh" else "English")
              .replace("SHAPE", f"the sample has {n} lanes with {', '.join(map(str, shape['lanes']))} cards. Yours may have 2 to 5 lanes, and at most {shape['most']} cards in all." if n
                       else f"the page has {shape['cards']} cards and no lanes: give one lane with exactly {min(shape['cards'], len(sorted_['things']))} things.")
              .replace("TABLEROWS", str(t["rows"] if t else 0)).replace("ROWS", f"{len(shape['rows'])} (the sample says: {', '.join(shape['say'].get(i, '') for i in shape['rows'])})" if shape["rows"] else "none, []")
              .replace("BOXES", "; ".join([*(f"{i} (label on the left of a row of {len(k)} places, the sample says: {shape['say'].get(i, '')}: {', '.join(shape['say'].get(q, '')[:12] for q in k)}; say what the row is about and what each place says)" for i, k in shape["bands"].items()), *(f"{i} (page 2, label before {len(k)} place{'s' if len(k) > 1 else ''}, the sample says: {shape['say'].get(i, '')})" for i, k in shape["side"].items()), *(f"{i} (heading over {len(k)} boxes, the sample says: {shape['say'].get(i, '')})" for i, k in shape["boxes"].items())]) or "none, []")
              .replace("HEADS", " | ".join(t["heads"]) if t else "no table: []").replace("WIDE", str(t["wide"] if t else 0)).replace("TABLELINES", str(t["lines"] if t else 0)))
    base = (f"Request of the person:\n{request}\n\nGoal: {sorted_['goal']['text']}\n\nThings:\n"
            + "\n".join(f"- {q['name']} ({q['group']}): " + "; ".join(f"{s['what'][:50]} [{said.get(s['status'], '')}{' ' + when(s) if when(s) else ''}]" for s in q["steps"]) for q in sorted_["things"])
            + "\n\nGaps:\n" + "\n".join(f"- {g['about']}: {g['now']} -> {g['wanted']}" for g in sorted_["gaps"]))
    tail = "\n\n" + ask_schema.prompt_of("layout")
    more, best = "", None
    for _ in range(3):
        try:
            y = _clean(_obj(ask(system, base + more + tail, "layout")))
        except Exception as e:                              # no layout is no reason to have no pages
            log(f"no layout: {e}")
            return None
        bad = layout_faults(y, shape, sorted_["things"], bans)
        if not bad:
            log("the pages are laid out: " + " / ".join(f"{q['name']} {len(q['things'])}" for q in y["lanes"]))
            return y
        if best == bad:
            break
        best = bad
        more = f"\n\nYour last answer:\n{json.dumps(y, ensure_ascii=False)}\n\nReturn it again, complete, with this put right:\n" + "\n".join(f"- {f}" for f in bad)
    log("no layout held: the pages keep the parts of the sample")
    return None


def reshape(blob: bytes, y: dict, shape: dict) -> tuple[bytes, dict, dict]:
    """(the sample with the lanes the layout asks for, the layout and the shape in the ids of that file)."""
    from .same_hand import Hand, HandError, relane
    if not shape["lanes"]:
        return blob, y, shape
    d = Hand(blob)
    try:
        relane(d, shape["page"], [len(q["things"]) for q in y["lanes"]])
    except HandError as e:
        raise SortError(f"the sample cannot take these lanes: {e}") from e
    new = shape_of(d.blob)
    if [len(new[k]) for k in ("rows", "bands", "boxes", "side")] != [len(shape[k]) for k in ("rows", "bands", "boxes", "side")]:
        raise SortError("the page does not read the same with these lanes")
    ids = dict(zip([*shape["bands"], *shape["boxes"], *shape["side"]], [*new["bands"], *new["boxes"], *new["side"]], strict=True))
    return d.blob, {**y, "boxes": [{**q, "box": ids.get(q["box"], q["box"])} for q in y["boxes"]]}, new


# ------------------------------------------------------------------ the pages

def _said(v) -> str:
    """All words of one answered slot."""
    if not isinstance(v, list):
        return ""
    return "\n".join(str(q["text"]) if "text" in q else "\n".join(str(c) for c in q.get("c") or [] if c) for q in v)


class Pages:
    """Two pages of answers, each with its faults box by box. A box is a text slot, a card (name and lines) or a table."""

    def __init__(self, blob: bytes, sorted_: dict, facts: list[dict], lines: dict, request: str, ask, lang: str, bans: list[Callable[[str], str]], log, steps: list[str] | None = None, lay: dict | None = None, shape: dict | None = None):
        self.lay, self.shape = lay, shape or {}
        self.blob, self.lang, self.ask, self.log, self.bans, self.steps = blob, lang, ask, log, bans, steps or []
        self.s = DL.Sample(blob)
        self.pr = DL.Proof(facts, {i: _around(x) for i, x in lines.items()}, lang)
        self.names = [f["name"] for f in facts if f["name"]]
        self.of = {f["id"]: f["name"] for f in facts if f["name"]}
        every = [f["id"] for f in facts]
        title = sorted_["title"]
        self.plan = {"story": STORY.replace("REQUEST", request), "pages": [{"like": p["n"], "title": title, "point": sorted_["goal"]["text"] if p["n"] == 1 else "", "facts": every} for p in self.s.pages]}
        self.left_out: dict[str, str] = {}                 # things the writer keeps off the pages on purpose, with its reason
        self.raw: list[dict] = [{} for _ in self.s.pages]
        self.val: list[dict] = [{} for _ in self.s.pages]
        self.own = {(n, u, k) for n, u, k, _ in self._spots(blob, lambda n, x: "\n".join(x.was) if x.kind == "text" else "")}      # what the sample does to itself is not a fault of the new words
        self.style = page_flaws.own_of(blob)
        page = self.s.pages[self.shape["page"] - 1] if lay else {}
        m = page.get("map") or {}
        by = {x.id: x for x in page.get("slots") or []}
        heads = sorted(m.get("columns") or {}, key=lambda i: by[i].rect[0]) if lay else []
        cards = [[f"{a}+{b}" for c in m["columns"][h]["cards"] for a, b in m["cards"] if a == c] for h in heads] or [[f"{a}+{b}" for a, b in m.get("cards") or []]]
        self.place = {u: t for q, us in zip((lay or {}).get("lanes") or [], cards, strict=False) for u, t in zip(us, q["things"], strict=False)}      # {card: its thing}
        self.heads = heads
        for u, t in self.place.items():                     # the layout left room for whole names: the writer is not told to cut them
            x = self.s.slots[u.split("+")[0]]
            x.cap = max(x.cap, int(wide(t) + .99))

    def unit(self, n: int, slot: str) -> str:
        m = self.s.pages[n].get("map")
        return next((f"{a}+{b}" for a, b in (m["cards"] if m else []) if slot in (a, b)), slot)

    def _prove(self, n: int, raw: dict) -> tuple[dict, dict[str, list[str]]]:
        """(what may stand on the page, {box: faults})."""
        mark = len(self.pr.off)
        val, fix = DL.prove(self.s, self.s.pages[n], {"slots": raw, "add": [], "notes": ""}, self.pr, {}, False, self.plan["pages"][n])
        del self.pr.off[mark:]
        out: dict[str, list[str]] = {}
        for f in fix:
            ids, _, why = f.partition(": ")
            for i in re.findall(r"[tgcp]\d+", ids):
                out.setdefault(self.unit(n, i), []).append(why)
        seen: dict[str, str] = {}
        for x in self.s.pages[n]["slots"]:
            t = _said(raw_items(x, raw.get(x.id)))
            for ban in self.bans:
                if why := ban(t):
                    out.setdefault(self.unit(n, x.id), []).append(why)
        for a, b in (self.s.pages[n].get("map") or {}).get("cards") or []:
            name = _said(raw_items(self.s.slots[a], raw.get(a)))
            cited = {self.of[i] for q in raw_items(self.s.slots[a], raw.get(a)) for i in q.get("src") or [] if i in self.of}
            if len(cited) == 1 and (c := cited.pop()) not in name + _said(raw_items(self.s.slots[b], raw.get(b))) and wide(c) <= self.s.slots[a].cap + .5:
                out.setdefault(f"{a}+{b}", []).append(f"it is about {c} and does not say so: its name is {c}")
            if (due := self.place.get(f"{a}+{b}")) and same(due) not in same(name) and wide(due) <= self.s.slots[a].cap + .5:
                out.setdefault(f"{a}+{b}", []).append(f"this card is {due}: that is its name")
            k = re.sub(r"\W", "", name)
            if k and k in seen:
                out.setdefault(f"{a}+{b}", []).append(f"has the same name as card {seen[k]}: one of them is another thing")
            seen.setdefault(k, f"{a}+{b}")
        return val, out

    def _spots(self, blob: bytes, said: Callable) -> list[tuple[int, str, str, str]]:
        """(page, box, kind of harm, in words) for everything measured in a finished file. said: the words of a slot in that file."""
        from .same_hand import Hand
        out = []
        for key, (pts, why) in Hand(blob).harm().items():
            n = key[0] - 1
            for x in self.s.pages[n]["slots"] if n < len(self.s.pages) else []:
                t = re.sub(r"\*\*|==", "", said(n, x)).strip()
                if key[1] == "tall" and x.kind == "text" and x.rect[3] + pts <= x.room * 1.02:
                    continue                                # taller than its own frame, still inside the panel it stands on
                if x.kind == "table" and key[1] == "table" or x.kind == "text" and t and t.split("\n")[0][:16] in key[2:]:
                    out.append((n, self.unit(n, x.id), key[1], why))
        return out

    def build(self) -> bytes:
        s = DL.Sample(self.blob)
        for page in s.pages:                                # nothing is set smaller than the smallest words the sample has on that page
            small = min((k["size"] for x in page["slots"] if x.kind == "text" for k in x.looks.values()), default=9)
            for x in page["slots"]:
                x.least = max(9, small)
        return DL.build(s, json.loads(json.dumps(self.val)), {}, self.lang, {})

    def printed(self, blob: bytes) -> dict[tuple[int, str], list[str]]:
        """{(page, box): faults} measured in the finished file, without those the sample has in the same box."""
        out: dict[tuple[int, str], list[str]] = {}
        for n, u, k, why in self._spots(blob, lambda n, x: _said(self.val[n]["slots"].get(x.id))):
            if (n, u, k) not in self.own and f"{why}: fewer words" not in out.get((n, u), []):
                out.setdefault((n, u), []).append(f"{why}: fewer words")
        for f in page_flaws.flaws(blob, self.style):
            n = f["page"] - 1
            for x in self.s.pages[n]["slots"]:
                if f["words"][:12] and f["words"][:12] in re.sub(r"\s+", " ", _said(self.val[n]["slots"].get(x.id))) or f["kind"] == "hollow" and x.kind == "table":
                    out.setdefault((n, self.unit(n, x.id)), []).append(f["why"])
                    break
        return out

    # ---- asking
    def brief(self, n: int) -> tuple[str, str]:
        sy, base = DL.brief(self.s, self.pr, self.plan, self.plan["pages"], n + 1, self.lang, "")
        for x in self.s.pages[n]["slots"]:
            if x.kind == "table":                           # a writer that knows the room does not have to be sent back
                z = max(9.0, min(x.looks.values(), default=11) * .9)
                rows = len(x.was)
                at = [round((c.width / DL.EMU - 15) / z) for c in x.shape.table.columns]
                base += (f"\n\n{x.id}: with {rows} rows there is room for {int((x.room - 8 * rows) / (z * DL.LINE))} lines of text, its head included; a row counts as many lines as its fullest cell. "
                         f"One line holds about {' | '.join(map(str, at))} characters, column by column.")
        return sy, base + self._decided(n)

    def _decided(self, n: int) -> str:
        """What the layout says about this page, in the ids the writer answers with."""
        if not self.lay:
            return ""
        out, y, t = [], self.lay, self.shape["table"]
        if n == self.shape["page"] - 1:
            out += [f"- lane {h}: {q['name']}" for h, q in zip(self.heads, y["lanes"], strict=False)] + [f"- card {u}: {t_}" for u, t_ in self.place.items()]
            for i, q in zip(self.shape["rows"], y["rows"], strict=False):
                under = next((k for r_, k in self.s.pages[n]["map"]["rows"] if r_ == i), [])
                out.append(f"- label {i}: \"{q['label']}\"" + (f"; {', '.join(under)} each answer for their own lane: {q['says']}" if under and under != ["the cards"] else ""))
            heads = {**self.shape["bands"], **(self.s.pages[n]["map"].get("heads") or {}), **{a: [b] for a, b in self.s.pages[n]["map"]["cards"] if f"{a}+{b}" not in self.place}}
            out += [f"- {q['box']} with {', '.join(heads[q['box']])}: {q['about']}" for q in y["boxes"] if q["box"] in heads]
        here = {x.id for x in self.s.pages[n]["slots"]}
        out += [f"- {q['box']} before {', '.join(self.shape['side'][q['box']])}: {q['about']}" for q in y["boxes"] if q["box"] in here and q["box"] in self.shape["side"]]
        if t and t["id"] in here:
            out += [f"- column {k}: \"{c['head']}\" holds {c['holds']}" for k, c in enumerate(y["columns"], 1)]
            out.append(f"- in every row: column 1 is the group, column 2 the kind of work, column {t['wide']} has one line for each thing of the row (\"**name**：what will be reached\"), the time column one line for each of these lines")
            start = next((k for k in range(1, len(t["open"]) - 1) if t["open"][k][0] and not t["open"][k + 1][0]), 0)
            alone = next((k for k in range(len(t["open"]) - 1, 0, -1) if t["open"][k][0] and (k + 1 == len(t["open"]) or t["open"][k + 1][0])), start or 1)
            for g in y["table"]:
                for k, q in enumerate(g["rows"]):
                    like = (start if len(g["rows"]) > 1 and start else alone) if not k else start + 1 if start else alone
                    out.append(f"- row {{\"like\": {like}}}: {'group ' + json.dumps(g['group'], ensure_ascii=False) if not k or not start else 'same group, null in its first cell'}, kind \"{q['kind']}\", things: {'、'.join(q['things'])}")
        return "\n\nWhat stands where is decided. Keep to it:\n" + "\n".join(out) if out else ""

    def first(self, n: int) -> None:
        sy, base = self.brief(n)
        if self._table(n) and any(self.raw):                # the page with the table is written last and knows what stands on the others
            said = same("\n".join(_said(raw_items(self.s.slots[i], v)) for q in self.raw for i, v in q.items()))
            here = [t for t in self.names if same(t) in said]
            base += (f"\n\nOn the other page stand already: {'、'.join(here) or 'none'}. Not there yet, so each of these needs a line in the table: "
                     f"{'、'.join(t for t in self.names if t not in here) or 'none'}.")
        self.raw[n] = dict(DL._shape(same_map.spread(self.s.pages[n], _obj(self.ask(sy, base, "slots")))).get("slots") or {})
        if not self.raw[n]:
            raise SortError(f"the model wrote nothing for page {n + 1}")
        self.log(f"wrote page {n + 1}")

    def again(self, n: int, faults: dict[str, list[str]], extra: str = "") -> dict:
        """New words for the boxes that fail, and for no other."""
        sy, base = self.brief(n)
        now = {u: ({"name": _said(raw_items(self.s.slots[u.split("+")[0]], self.raw[n].get(u.split("+")[0]))), "lines": _said(raw_items(self.s.slots[u.split("+")[1]], self.raw[n].get(u.split("+")[1]))).split("\n")}
                   if "+" in u else self.raw[n].get(u)) for u in faults}
        q = (base + "\n\nThe page is written. The other boxes are right and stay. Return ONLY these boxes again (cards under \"cards\", the others under \"slots\"), with the fault put right:\n"
             + "\n".join(f"{u}\n  now: {json.dumps(now[u], ensure_ascii=False)}\n" + "\n".join(f"  - {f}" for f in fs) for u, fs in faults.items()) + extra
             + "\n\nNames that stand in the other cards already: " + "、".join(_said(raw_items(self.s.slots[a], self.raw[n].get(a))) for a, b in (self.s.pages[n].get("map") or {}).get("cards") or [] if f"{a}+{b}" not in faults))
        got = _obj(self.ask(sy, q, "slots"))
        out = got.get("left_out")
        for x in out if isinstance(out, list) else []:
            name = str(x.get("name") if isinstance(x, dict) else x).strip()
            if name in self.names:
                self.left_out[name] = str(x.get("why") or "").strip()[:80] if isinstance(x, dict) else ""
        new = DL._shape(same_map.spread(self.s.pages[n], got)).get("slots") or {}
        return {i: v for i, v in new.items() if i in self.s.slots and self.unit(n, i) in faults}

    def missing(self, names: list[str] | None = None) -> list[str]:
        """Things (or the steps the request names) that stand on no page, by their name."""
        said = same("\n".join(_said(v) for p in self.val for v in p.get("slots", {}).values()))
        return [t for t in (self.names if names is None else names) if same(t) not in said]

    def write(self) -> tuple[bytes, dict[tuple[int, str], list[str]]]:
        """(the file, the faults that are left). New words for a box are taken only when the pages are better with them."""
        count = range(len(self.s.pages))
        DL.together(self.first, [n for n in count if not self._table(n)])
        DL.together(self.first, [n for n in count if self._table(n)])
        fix: list[dict] = [{} for _ in count]
        for n in count:
            self.val[n], fix[n] = self._page(n, self.raw[n])
        hard = lambda fs: sum(not SOFT.search(f) for f in fs)      # noqa: E731
        homeless = lambda: [t for t in self.missing() if t not in self.left_out]      # noqa: E731

        def cost(f: list[dict], h: dict) -> tuple[int, int]:
            said = [fs for q in f for fs in q.values()]
            return sum(map(hard, said)) + sum(map(len, h.values())) + len(homeless()) + len(self.missing(self.steps)), sum(map(len, said))
        blob = self.build()
        hurt = self.printed(blob)
        table = next(((n, x.id) for n in reversed(count) for x in self.s.pages[n]["slots"] if x.kind == "table"), None)
        asked: set[str] = set()
        for r in range(ROUNDS):
            todo = {n: {u: [*fix[n].get(u, []), *hurt.get((n, u), [])] for u in dict.fromkeys([*fix[n], *(u for m, u in hurt if m == n)])} for n in count}
            todo = {n: {u: fs for u, fs in q.items() if hard(fs) or not r and fs} for n, q in todo.items()}
            if r < 2 and table and (gone := homeless()):
                todo[table[0]].setdefault(table[1], []).append(
                    f"these things of the plan stand on neither page: {'、'.join(gone)}. Give each a line in the row it belongs to, or, when two pages are better without it, "
                    'name it beside "slots" in "left_out": [{"name": "", "why": ""}]')
            if table and (gone := self.missing(self.steps)):
                todo[table[0]].setdefault(table[1], []).append(f"the request names the steps {'、'.join(self.steps)}; on no page stands: {'、'.join(gone)}. Say which rows belong to it, in its words")
            for n, q in todo.items():                       # a box that came back no better is not asked the same thing again
                for u in [u for u, fs in q.items() if (k := json.dumps([n, u, fs, [self.raw[n].get(i) for i in u.split("+")]], ensure_ascii=False, default=str)) in asked or asked.add(k)]:
                    del q[u]
            work = [n for n in count if todo[n]]
            if not work:
                break
            self.log(f"asking again for {sum(len(todo[n]) for n in work)} boxes")
            answers = dict(zip(work, DL.together(lambda n: self._try(n, todo[n]), work)))      # noqa: B023
            took = False
            for n in work:
                for u in todo[n]:
                    part = {i: v for i, v in answers[n].items() if self.unit(n, i) == u}
                    if not part:
                        continue
                    was, had = (self.raw[n], self.val[n]), cost(fix, hurt)
                    self.raw[n] = {**was[0], **part}
                    self.val[n], f = self._page(n, self.raw[n])
                    new = self.build()
                    pain = self.printed(new)
                    now = [f if k == n else q for k, q in enumerate(fix)]
                    if cost(now, pain) < had:
                        fix, blob, hurt, took = now, new, pain, True
                    else:                                   # a step back
                        self.raw[n], self.val[n] = was
            if not took:
                break
        left = {(n, u): fs for n in count for u, q in fix[n].items() if (fs := [f for f in q if not SOFT.search(f)])}
        for k, fs in hurt.items():
            left[k] = [*left.get(k, []), *fs]
        return blob, left

    def _try(self, n: int, faults: dict) -> dict:
        try:
            return self.again(n, faults)
        except Exception as e:                              # the page as it was stands
            self.log(f"no second answer for page {n + 1}: {e}")
            return {}

    def _table(self, n: int) -> bool:
        return any(x.kind == "table" for x in self.s.pages[n]["slots"])

    def _page(self, n: int, raw: dict) -> tuple[dict, dict[str, list[str]]]:
        val, f = self._prove(n, raw)
        return {"like": n + 1, "new": False, **val}, f


def same(t: str) -> str:
    return re.sub(r"[\s*=【】]+", "", str(t)).lower()


def raw_items(x, v) -> list[dict]:
    if v is None:
        return []
    if x.kind == "table":
        return [q for q in DL._table_items(v, list((x.was[0].get("c") or []) if x.was else [])) if isinstance(q, dict)]
    return DL._items(v) if x.kind == "text" else []


# ------------------------------------------------------------------ the editor

LIST = """1. Every card says what is done, how much of it or what proves it, and when, or its state.
2. Every row asks its question of every lane and gets an answer of the same kind in each; else the row gets another question, in its label and in all its boxes. A person is named only where the facts name that person for that very work.
3. No line that would be true for anybody's plan, no line about the page itself.
4. Every label and heading is true of what stands in its boxes: before "gap" stands what is missing, not the goal; a figure alone is no proof, it says of what.
5. Every lane and every column of the table holds one kind of thing: a column does not mix proofs, customers and certificates.
6. The reader sees the main things first, by name, and what is asked of them next.
7. No box is nearly empty beside a full one, and nothing is said twice on a page, in a card and in a box below it neither.
8. A reader who never saw the plan understands each line; every date and state is the same on both pages."""

EDIT = """You are the editor of two finished pages. You read them as the person who gets them, against this list:
LIST
Take the points one by one. Where one does not hold, change the box with a tool: the smallest change that puts it right, with words from the facts. A point that holds is left alone; do not polish. Never take a name off the pages, never add a figure, a date or a claim the facts do not have.
Language of words on the page: LANG. Tools:
TOOLS
A step that does harm is taken back and you are told why: do it another way or leave it.
Boxes whose words do not fit are named below the pages with their exact room. They come first: write them shorter, or move one of their lines to a card, a row or a box that has room.
"open": the points of the list that still do not hold after your calls, with their page and the place, each in one short LANG sentence for the person; [] when all hold. Words that do not fit are not listed there. No calls and "done": true when the list holds.
JSON only: {"calls": [{"tool": "", "args": {}}], "open": [{"page": 1, "what": ""}], "done": false}"""
HANDS = ("words", "line", "row", "card")
WHICH = """Two versions of one page of a presentation, A and B, as text by box. You are the person who has to stand in front of it. Hold both against this list:
LIST
Which one would you hand over? Name the points of the list where they differ, then decide. Shorter is not better and longer is not better.
JSON only: {"differ": [""], "better": "A or B"}"""


def _tight(paras: list[tuple], w: float) -> float:
    """How tall words are when the last characters of a full line go to the next: fonts differ, and between Chinese and a figure a program leaves a little air."""
    return DL.height([(re.sub(r"(?<=[\u4e00-\u9fff])( ?)(?=[A-Za-z0-9])|(?<=[A-Za-z0-9%])( ?)(?=[\u4e00-\u9fff])", lambda m: m[0] + " ", t), *q) for t, *q in paras], w)


def spills(blob: bytes, own: dict | None = None) -> list[dict]:
    """[{page, at, by, words, why}]: every box and table whose words need more room than there is. own: {place: how much too tall the sample itself is there}."""
    s, out = DL.Sample(blob), []
    for n, page in enumerate(s.pages, 1):
        for x in page["slots"]:
            at = (n, round(x.rect[0] / 6), round(x.rect[1] / 6))
            free = (own or {}).get(at, 0)
            if x.kind == "table":
                from .same_hand import _need
                over = x.rect[1] + sum(max(r.height / DL.EMU, _need(x, i)) for i, r in enumerate(x.shape.table.rows)) - s.H * .985
                if over > free:
                    out.append({"page": n, "at": at, "by": over, "slot": x.id, "words": "", "why": f"page {n}, the table: {-(-over // (min(x.looks.values()) * DL.LINE)):.0f} lines too many"})
            elif x.kind == "text" and not x.vertical and (q := same_map.ink(x, _tight, DL.width, DL._side)):
                z = min(k["size"] for k in x.looks.values())
                has = max(x.rect[3], x.room)
                if x.shape.text_frame._txBody.find(DL.A + "bodyPr").get("wrap") == "none" and q[2] * 1.05 - x.rect[2] > free and len(x.was) == 1:
                    out.append({"page": n, "at": at, "by": q[2] * 1.05 - x.rect[2], "slot": x.id, "words": x.was[0][:60], "why": f"page {n}, \"{x.was[0][:60]}\": one line of {len(x.was[0])} characters, there is room for {int(x.rect[2] * .95 // z)}"})
                elif q[3] - has > free + z * .6:              # half a line is within what fonts differ by
                    lines, room = round(q[3] / (z * DL.LINE)), max(1, int(has / (z * DL.LINE)))
                    out.append({"page": n, "at": at, "by": q[3] - has, "slot": x.id, "words": " / ".join(x.was)[:60], "why": f"page {n}, \"{' / '.join(x.was)[:60]}\": takes {lines} lines, there is room for {room} of {int(x.rect[4] // z)} characters each"})
    return out


def settle(blob: bytes) -> bytes:
    """Rows of a table give back the air they do not need, so that the table ends on the page."""
    from .same_hand import Hand, _settle
    d = Hand(blob)
    for x in [x for p in d.s.pages for x in p["slots"] if x.kind == "table"]:
        _settle(d, x)
    d.save()
    return d.blob


def trim(blob: bytes, own: dict | None = None) -> tuple[bytes, list[str]]:
    """The last resort: whole lines at the end of a box that still does not fit come off, and each one is named to the person. Nothing is cut inside a line."""
    from .same_hand import Hand, _need, _paras, _text
    d, gone = Hand(settle(blob) if any(not f["words"] for f in spills(blob, own)) else blob), []
    for _ in range(40):
        did = False
        for f in spills(d.blob, own):
            if not f["words"]:                              # a table: the last line of its tallest row, in every column that has a line for it
                t = d.s.slots[f["slot"]].shape.table
                cells = [(k, [c.find(DL.A + "txBody") for c in r._tr.findall(DL.A + "tc")]) for k, r in enumerate(t.rows)]
                k, n = max(((k, max(len(_paras(b)) for b in bs)) for k, bs in cells), key=lambda q: q[1])
                if n > 1:
                    last = [_paras(b)[-1] for b in cells[k][1] if len(_paras(b)) == n]
                    gone.append("，".join(dict.fromkeys(map(_text, last))))
                    for q in last:
                        q.getparent().remove(q)
                    t.rows[k].height = int(_need(d.s.slots[f["slot"]], k) * DL.EMU)
                    did = True
                continue
            body = d.s.slots[f["slot"]].shape.text_frame._txBody
            ps = _paras(body)
            if len(ps) > 1:                                 # the last line of a card is its time or its state: that stays as long as another line can go
                off = ps[-2] if len(ps) > 2 else ps[-1]
                gone.append(f"{_text(ps[0])[:14]}：{_text(off)}")
                off.getparent().remove(off)
                did = True
        if not did:
            break
        d.save()
    return d.blob, gone


def edit(blob: bytes, names: list[str], main: list[str], facts: list[dict], request: str, known: str, ask, lang: str, bans: list[Callable[[str], str]], log=lambda t: None, look: Callable | None = None, own: dict | None = None, style: set | None = None) -> dict:
    """{"pptx", "steps", "tried", "open", "rounds", "back"}. look(blob) -> what somebody who saw the pictures of the pages would trip over."""
    from . import same_hand as H
    d = H.Hand(blob, lang, known, request)
    system = (EDIT.replace("LIST", LIST).replace("LANG", "Simplified Chinese" if lang == "zh" else "English")
              .replace("TOOLS", "\n".join(f"- {n}({', '.join(f'{k}: {v}' for k, v in H.TOOLS[n]['args'].items())}): {H.TOOLS[n]['about']}" for n in HANDS)))
    told = "\n".join(f"{f['id']} {f['text']}" for f in facts)

    def loss() -> set[tuple[str, str]]:
        """What must not get worse: names that are gone, words that may not stand there."""
        texts = [q[1] for n in range(1, len(d.s.pages) + 1) for q in d.spots(n)]
        whole = same("\n".join(texts))
        return {("gone", n) for n in names if same(n) not in whole} | {("ban", w) for t in texts for ban in bans if (w := ban(t))}
    count, first = range(1, len(d.s.pages) + 1), d.blob
    past, tried, open_, r, asked, before_, states = [], [], {}, 0, "", None, [(first, 0, {})]
    for r in range(1, EDITS + 1):
        seen, full = look(d.blob) if look else "", [f["why"] for f in spills(d.blob, own)] + [f"page {f['page']}, \"{f['words']}\": {f['why']}" for f in page_flaws.flaws(d.blob, style)]
        q = (f"Request of the person:\n{request}\n\nMain things: {'、'.join(main) or 'not said'}\n\n{H.view(d)}" + (f"\n\nSomebody who saw the pictures of the pages says:\n{seen}" if seen else "")
             + ("\n\nWords that do not fit, and what a reader trips over at once:\n" + "\n".join(f"- {f}" for f in full) if full else "") + f"\n\nFacts:\n{told}" + ("\n\nYour steps so far:\n" + "\n".join(past[-24:]) if past else ""))
        if q == asked:
            break
        asked = q
        try:
            got = _obj(ask(system, q, "calls"))
        except Exception as e:                              # the pages as they are stand
            log(f"the editor gave no answer: {e}")
            break
        open_ = {n: [] for n in count}
        for x in got["open"] if isinstance(got.get("open"), list) else []:
            what, n = (x.get("what"), x.get("page")) if isinstance(x, dict) else (x, None)
            if str(what or "").strip():
                open_[int(n) if str(n).isdigit() and int(n) in open_ else 1].append(str(what).strip()[:160])
        calls = [c for c in got.get("calls") or [] if isinstance(c, dict) and c.get("tool")][:12]
        if not calls and not full or calls and calls == before_:
            break
        before_ = calls
        if not calls:
            past.append("you sent no calls, and there are still words that do not fit or places a reader trips over")
            continue
        log(f"the editor changes {len(calls)} places")
        for c in calls:
            short, was, before = f"{c['tool']}({json.dumps(c.get('args') or {}, ensure_ascii=False)[:160]})", d.blob, loss()
            try:
                if c["tool"] not in HANDS:
                    raise H.HandError(f"there is no tool {c['tool']} here")
                said = H.call(d, c["tool"], c.get("args"))
                if worse := loss() - before:
                    d.blob = was
                    d.load()
                    d.steps.pop()
                    raise H.HandError("taken back: " + "; ".join(f"{w} would be gone" if k == "gone" else w for k, w in worse))
                past.append(f"{short}: done, {said}")
            except H.HandError as e:
                past.append(f"{short}: NOT done, {e}")
                tried.append(f"{c['tool']}: {e}")
        states.append((d.blob, len(d.steps), open_))
        if got.get("done") and not spills(d.blob, own) and not page_flaws.flaws(d.blob, style) and not any("NOT done" in t for t in past[-len(calls):]):
            break
    back, kept = [], dict.fromkeys(count, len(d.steps))
    for n in count:                                         # a page whose list does not hold is held against what it was before
        if d.blob == first or not (open_.get(n) or _faults(d.blob, n, own, style)):
            continue
        best = min(_faults(b, n, own, style) for b, *_ in states)
        good = [q for q in states if _faults(q[0], n, own, style) == best]
        pick, now = good[0], good[-1]
        old, new = (H.view(H.Hand(b)).split("PAGE ")[n] for b, *_ in (pick, now))
        if old != new and not _better(old, new, request, told, ask, log):
            now = pick
        if H.view(H.Hand(now[0])).split("PAGE ")[n] == H.view(d).split("PAGE ")[n]:
            continue
        was, before = d.blob, loss()
        d.blob = _with_page(d.blob, now[0], n)
        d.load()
        if loss() - before:                                 # a line had moved between the pages: they go together
            d.blob = was
            d.load()
        else:
            back.append(n)
            kept[n] = now[1]
            open_[n] = (now[2] or {}).get(n) or [f"第 {n} 页改过之后没有更好，放回了改之前的样子，请看一眼" if lang == "zh" else f"page {n} did not get better with the changes and is back as it was: please look at it"]
            log(f"page {n} is taken back to its better state")
    steps = [t for i, t in enumerate(d.steps) if not any(t.startswith((f"第 {n} 页：", f"page {n}: ")) and i >= kept[n] for n in back)]
    return {"pptx": d.blob, "steps": steps, "tried": tried, "open": [q for n in count for q in open_.get(n, [])], "rounds": r, "back": back}


def _faults(blob: bytes, page: int, own: dict | None, style: set | None) -> int:
    """What a reader of this page trips over at once: the number of flaws and the points of height that are missing, in lines."""
    return sum(1 + round(f.get("by", 0) / 12) for f in [*spills(blob, own), *page_flaws.flaws(blob, style)] if f["page"] == page)


def _better(old: str, new: str, request: str, facts: str, ask, log) -> bool:
    """Is the new version of a page the one to hand over? Asked twice with the places changed: a reader who only likes the first (or the last) says so. The old one goes when both say new."""
    said = []
    for a, b, want in ((old, new, "B"), (new, old, "A")):
        try:
            got = _obj(ask(WHICH.replace("LIST", LIST), f"Request of the person:\n{request}\n\nFacts:\n{facts}\n\nVersion A\n{a}\n\nVersion B\n{b}", "which"))
        except Exception as e:
            log(f"nobody compared the versions: {e}")
            return True
        said.append(str(got.get("better") or "").strip().upper()[:1] == want)
    return all(said)


def _with_page(blob: bytes, source: bytes, page: int) -> bytes:
    """The deck with this one page as it is in the other state of the same deck: the tools of the editor change words, rows and boxes, never a picture."""
    import copy
    import io

    from pptx import Presentation
    a, b = (Presentation(io.BytesIO(x)) for x in (blob, source))
    mine, theirs = a.slides[page - 1]._element, b.slides[page - 1]._element
    for x in list(mine):
        mine.remove(x)
    mine.extend(copy.deepcopy(x) for x in theirs)
    out = io.BytesIO()
    a.save(out)
    return out.getvalue()


def seen_by(see: Callable | None, pictures: Callable) -> Callable | None:
    """A model that sees pictures reads the pages as a person would; without one the editor has the words alone."""
    if see is None:
        return None

    def look(blob: bytes) -> str:
        try:
            return str(see("These are pictures of finished pages. Say in at most 6 short lines what a reader trips over: text over text or cut off, a box that is empty or far too full, "
                           "something that should stand out and does not. Name the place by its words. Nothing about taste. Write \"nothing\" when all is fine.", pictures(blob)) or "").strip()[:1200]
        except Exception:
            return ""
    return look


def where(blob: bytes, names: list[str], lang: str = "zh") -> dict[str, list[str]]:
    """{thing: the heading a reader finds it under, page by page}, read from the finished file. "" when it is not there."""
    from .same_hand import Hand
    d, place = Hand(blob), {"zh": ("卡片", "表格"), "en": ("card", "table")}["zh" if lang == "zh" else "en"]
    out = {n: [] for n in names}
    for p in range(1, len(d.s.pages) + 1):
        lanes, page = d.lanes(p), d.page(p)
        spots = [(q["head"].was[0], c["name"].was + c["body"].was) for q in lanes for c in q["cards"]] + [(q["head"].was[0], x.was) for q in lanes for x in q["under"]]
        for x in page["slots"]:
            if x.kind == "table":
                group = ""
                for r in x.shape.table.rows:
                    cells = ["" if c.is_spanned else c.text for c in r.cells]
                    group = cells[0].split("\n")[0] or group
                    for k, c in enumerate(cells):           # the short words left of a cell name its row
                        spots.append((next((q for q in reversed(cells[:k]) if q.strip() and "\n" not in q and wide(q) <= 8), group), [c]))
        for a, b in (page.get("map") or {}).get("cards") or []:
            spots.append((d.s.slots[a].was[0], d.s.slots[a].was + d.s.slots[b].was))
        spots += [(x.was[0], x.was) for x in page["slots"] if x.kind == "text"]
        for n in names:
            hit = next((h for h, t in spots if same(n) in same("".join(t))), "")
            out[n].append((place[any(x.kind == "table" for x in page["slots"])] if hit and same(hit) == same(n) else re.sub(r"\*\*|==", "", hit).strip())[:24])
    return out


def stand_out(blob: bytes, main: list[str]) -> bytes:
    """The main things keep the colour the sample gives a card's name, the others take the colour of the words under them. The page then shows whose name to read first."""
    import copy

    from .deck_like import A
    from .same_hand import Hand
    d = Hand(blob)
    want, did = {same(n) for n in main[:2]}, False          # an accent on many is an accent on none
    for p in range(1, len(d.s.pages) + 1):
        cards = [c for q in d.lanes(p) for c in q["cards"]]
        on = [same("".join(c["name"].was)) in want for c in cards]
        if not any(on) or all(on):
            continue
        accent = next((r.find(f"{A}solidFill") for c, m in zip(cards, on, strict=True) if m for r in c["name"].shape.text_frame._txBody.iter(A + "rPr") if r.find(f"{A}solidFill") is not None), None)
        for c, is_main in zip(cards, on, strict=True):
            ink = next((r.find(f"{A}solidFill") for r in c["body"].shape.text_frame._txBody.iter(A + "rPr") if r.find(f"{A}solidFill") is not None), None)
            for r in c["name"].shape.text_frame._txBody.iter(A + "rPr") if not is_main else []:
                old = r.find(f"{A}solidFill")
                if old is not None:
                    if ink is not None:
                        old.addprevious(copy.deepcopy(ink))
                    r.remove(old)
                    did = True
        for x in [x for q in d.s.pages for x in q["slots"] if x.kind == "table"] if accent is not None else []:
            for r in x.shape.table._tbl.iter(A + "r"):
                pr = r.find(A + "rPr")
                if pr is not None and pr.get("b") == "1" and same(r.find(A + "t").text).rstrip("：:") in want:
                    old = pr.find(f"{A}solidFill")
                    if old is not None:
                        pr.replace(old, copy.deepcopy(accent))
                    else:
                        pr.insert(1 if pr.find(A + "ln") is not None else 0, copy.deepcopy(accent))
                    did = True
        break                                               # one page has the lanes
    if did:
        d.save()
    return d.blob
