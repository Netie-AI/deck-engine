"""A scattered plan told on two pages and in one workbook, in the words of the model.

The model sorts the plan once: things with a name, the steps of each thing in time order, what is still missing. The same names stand on both pages
and in the workbook, so nothing needs a number to be found. The code never words, orders, dates or groups anything. It measures (room, words over words),
proves (figures, dates and states against the lines of the plan) and asks again for the one thing or the one box that fails. An answer that is not
better than the one before is not taken. What still fails is named in the report, never put right in silence."""
from __future__ import annotations

import calendar
import io
import json
import re
from collections.abc import Callable
from datetime import date, timedelta

from . import ask_schema, same_map
from . import deck_like as DL

ROUNDS = 3
SOFT = re.compile(r"^half empty")                           # worth one question, never a fault: empty is better than unrelated
PART = 9_000                                                # characters of a plan read in one question
STATES = {"done": "已完成", "doing": "进行中", "todo": "未开始", "ongoing": "持续跟进"}
STATES_EN = {"done": "Done", "doing": "In progress", "todo": "Not started", "ongoing": "Ongoing"}
_FIELDS = ask_schema.example_of(ask_schema.SCHEMAS["sort"])
STEP = tuple(_FIELDS["things"][0]["steps"][0])              # the prompt, the reader and the workbook use this one list
BEFORE = timedelta(days=120)                               # work done shortly before the first day a plan names
CODE = re.compile(r"(?<![A-Za-z0-9])[PLH]\d{1,3}(?![A-Za-z0-9])")
SAID_DONE = re.compile(r"已通过|已完成|已经完成|已闭环|\b(?:passed|done|completed)\b", re.I)
SAID_OPEN = re.compile(r"计划中|备考中|未开始|待完成|未完成|部分完成|进行中|(?:通过|完成|合格)后(?:才|再)?开始|\b(?:planned|not started|in progress)\b", re.I)
FULL = re.compile(r"(20\d\d)\s*[-/.年]\s*(\d{1,2})(?:\s*[-/.月]\s*(\d{1,2}))?")
MD = re.compile(r"(?<![\d.])(\d{1,2})\s*[-/月]\s*(\d{1,2})(?![\d.]|\s*月)")
MONTH = re.compile(r"(?<!\d)(\d{1,2})\s*月")

SORT = """You sort somebody's plan so that two pages and a workbook can tell it. The plan is scattered: the same matter stands in several tables (goals, dates, courses, exams, work done). Bring it together under one name. Lines are numbered L1, L2 ...; "#" lines are headings, "|" lines are rows of a table.
Language of every text: LANG.
"things": SPREAD matters a manager follows by name, in the order you would tell them.
- "name": the words the plan uses, at most NAME Chinese characters (two Latin letters count as one). Every customer and every project the plan names is a thing of its own under its own name, never hidden behind "customers" or "projects". Never a number or a code.
- "group": the heading it belongs under; 3 to 5 groups in all. GROUPS
- "steps": what was done and what is to do, in time order. Steps that are one matter are one step (a list of courses is one step with its count).
  "what": what counts as done, in one short line with its figure. "due": the time exactly as the plan writes it, or "". "date": that time as YYYY-MM-DD, the last day of a span, "" when the plan gives no day or month. The plan runs from START to END: give each date the year that lies inside, or shortly before.
  "status": done, doing, todo or ongoing (no end date, followed all along). "proof": the paper or result that shows it, or "". "src": the lines it stands on.
"gaps": for each ability what is there now and what is wanted. "goal": what the person wants to reach, one sentence. "title": the title of the pages, without a colon, at most 20 characters. "people": persons named in the plan (no customers, no companies).
Every row of every table stands in the src of a step or of a gap. A row that you leave out on purpose goes to "skip" with the reason.
Say nothing the lines do not say: every figure of a step stands in its src lines."""


class SortError(ValueError):
    pass


# ------------------------------------------------------------------ the plan as lines

def lines_of(docx: bytes) -> dict[str, dict]:
    """{"L12": {text, head, row}}: headings and paragraphs, and every table row with its column names, in the order of the document."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d, out, head = Document(io.BytesIO(docx)), {}, ""

    def put(text: str, **k) -> None:
        out[f"L{len(out) + 1}"] = {"text": text, "head": head, "row": False, **k}
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            p = Paragraph(el, d)
            t = re.sub(r"\s+", " ", p.text).strip()
            if t:
                if len(t) <= 40 and not re.search(r"[。；;]$", t):
                    head = t
                    put("# " + t)
                else:
                    put(t)
        elif el.tag == qn("w:tbl"):
            rows = []
            for r in Table(el, d).rows:
                cells, last = [], None
                for c in r.cells:
                    if c._tc is not last:
                        cells.append(re.sub(r"\s+", " ", c.text).strip())
                    last = c._tc
                if any(cells):
                    rows.append(cells)
            for r in rows[1:] or rows:
                named = rows[1:] and len(r) == len(rows[0])
                put("| " + " | ".join(f"{h}: {c}" if named and h else c for h, c in zip(rows[0] if named else r, r) if c), row=True)
    return out


def span_of(lines: dict[str, dict]) -> tuple[date, date] | None:
    """First and last day the plan names with a year."""
    days = []
    for x in lines.values():
        for y, m, d in FULL.findall(x["text"]):
            y, m = int(y), int(m)
            if 1 <= m <= 12:
                last = calendar.monthrange(y, m)[1]
                days += [date(y, m, min(int(d), last))] if d and 1 <= int(d) else [date(y, m, 1), date(y, m, last)]
    return (min(days), max(days)) if days else None


def _around(x: dict) -> str:
    return x["text"] + " " + x["head"]


# ------------------------------------------------------------------ what the model sorted, measured

def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(str(text or "").strip())
    except ValueError:
        return None


def date_fault(step: dict, cited: str, span) -> str:
    """Why this date cannot be the one the lines give, or ""."""
    raw = str(step.get("date") or "").strip()
    if not raw:
        return ""
    d = _day(raw)
    if not d:
        return f"date \"{raw}\" is not YYYY-MM-DD"
    pairs = {(int(m), int(q)) for m, q in MD.findall(cited)} | {(int(m), int(q)) for _, m, q in FULL.findall(cited) if q}
    months = {int(m) for m in MONTH.findall(cited)} | {int(m) for _, m, q in FULL.findall(cited)}
    last = d.day == calendar.monthrange(d.year, d.month)[1]
    if (d.month, d.day) not in pairs and not (last and d.month in months):
        return f"date {raw} does not stand in its lines"
    if span and not span[0] - BEFORE <= d <= span[1]:
        return f"date {raw} lies outside the plan ({span[0]} to {span[1]}): check the year"
    return ""


def step_faults(step: dict, lines: dict, span) -> list[str]:
    src = [i for i in step.get("src") or [] if i in lines]
    if not str(step.get("what") or "").strip():
        return ["a step has no \"what\""]
    if not src:
        return ["names no line of the plan in src"]
    cited, out = " ".join(_around(lines[i]) for i in src), []
    held = DL._figs(cited) | {str(len(c)) for i in src for q in lines[i]["text"].split(" | ") if len(c := re.split(r"[、;；]", q)) > 2}      # a list counted is a figure of the plan
    for key in ("what", "due", "proof"):
        bad = {f for f in DL._figs(str(step.get(key) or "")) if f not in held and not (key == "what" and DL._yearish(f))}
        if bad:
            out.append(f"{key}: {', '.join(sorted(bad))} does not stand in {', '.join(src)}: name the line that has it, or leave it out")
    if f := date_fault(step, cited, span):
        out.append(f)
    if step.get("status") not in STATES:
        out.append(f"status \"{step.get('status')}\" is none of {', '.join(STATES)}")
    rows = [_around(lines[i]) for i in src if lines[i]["row"]] or [_around(lines[i]) for i in src]
    if step.get("status") == "done" and all(SAID_OPEN.search(t) for t in rows):
        out.append("status done, but its lines say it is still open")
    if step.get("status") in ("todo", "doing") and all(SAID_DONE.search(t) and not SAID_OPEN.search(t) for t in rows):
        out.append("status open, but its lines say it is done")
    return out


def wide(name: str) -> float:
    return DL.width(name, 1)


def thing_faults(t: dict, lines: dict, span, room: float, groups: list[str] | None = None) -> list[str]:
    name = str(t.get("name") or "").strip()
    out = [] if name else ["a thing has no name"]
    if wide(name) > room + .3:
        out.append(f"the name is {wide(name):.0f} characters wide, there is room for {room:.0f}")
    if CODE.fullmatch(name):
        out.append("the name is a code: use the words of the plan")
    if groups and t.get("group") not in groups:
        out.append(f"the group \"{t.get('group')}\" is none of the ones the request names: {', '.join(groups)}")
    if not t.get("steps"):
        out.append("has no steps")
    for n, s in enumerate(t.get("steps") or [], 1):
        out += [f"step {n}: {f}" for f in step_faults(s, lines, span)]
    return out


def _read(got: dict) -> dict:
    """The answer in the shape of the field list. Nothing is reworded: a value of the wrong type is taken as its text or left empty."""
    as_list = lambda v: v if isinstance(v, list) else [v] if v else []      # noqa: E731
    src = lambda v: list(dict.fromkeys(i for q in as_list(v) for i in re.findall(r"L\d+", str(q))))      # noqa: E731
    say = lambda v: "" if v is None else re.sub(r"\s+", " ", str(v)).strip()      # noqa: E731
    back = {v: k for q in (STATES, STATES_EN) for k, v in q.items()}
    out = {"title": say(got.get("title")), "goal": {"text": "", "src": []}, "people": [], "gaps": [], "things": [], "skip": []}
    goal = got.get("goal")
    out["goal"] = {"text": say(goal.get("text")), "src": src(goal.get("src"))} if isinstance(goal, dict) else {"text": say(goal), "src": []}
    out["people"] = [{"name": say(q.get("name")), "role": say(q.get("role"))} if isinstance(q, dict) else {"name": say(q), "role": ""} for q in as_list(got.get("people"))]
    out["gaps"] = [{**{k: say(q.get(k)) for k in ("about", "now", "wanted")}, "src": src(q.get("src"))} for q in as_list(got.get("gaps")) if isinstance(q, dict)]
    out["skip"] = [{"src": src(q.get("src") if isinstance(q, dict) else q), "why": say(q.get("why")) if isinstance(q, dict) else ""} for q in as_list(got.get("skip"))]
    for t in as_list(got.get("things")):
        if not isinstance(t, dict):
            continue
        steps = [{**{k: say(q.get(k)) for k in STEP if k != "src"}, "src": src(q.get("src"))} for q in as_list(t.get("steps")) if isinstance(q, dict)]
        for q in steps:
            q["status"] = back.get(q["status"], q["status"].lower())
        out["things"].append({"name": say(t.get("name")), "group": say(t.get("group")), "steps": steps})
    return out


def _obj(got) -> dict:
    """The object of an answer. A model that answers with words gives nothing, and nothing is made of it."""
    if isinstance(got, str):
        try:
            got = ask_schema.read(got)
        except Exception:
            return {}
    return got if isinstance(got, dict) else {}


def _unused(got: dict, lines: dict) -> list[str]:
    used = {i for t in got["things"] for s in t["steps"] for i in s["src"]} | {i for k in ("gaps", "skip") for q in got[k] for i in q["src"]} | set(got["goal"]["src"])
    return [i for i, x in lines.items() if x["row"] and i not in used]


def sort_plan(lines: dict[str, dict], request: str, ask, room: float = 6, cards: int = 0, lang: str = "zh", log=lambda t: None, groups: list[str] | None = None, no_names: bool = False) -> tuple[dict, list[str]]:
    """(the sorted plan, what is still open). Only what fails is asked again; what passed is not touched."""
    span = span_of(lines)
    head = (SORT.replace("LANG", "Simplified Chinese" if lang == "zh" else "English").replace("NAME", f"{room:.0f}")
            .replace("SPREAD", f"{max(6, cards)} to {max(14, cards * 2)}" if len(lines) > 24 else "as many as the plan has")
            .replace("START to END", f"{span[0]} to {span[1]}" if span else "its first to its last date")
            .replace("GROUPS", f"The groups are {', '.join(groups)}: these words, in this order." if groups else
                     "A group is a kind of work (for example learning, training, customer projects, reviews, a side project); goal, action, time and proof are no groups, every step has them."))
    parts, cur = [], []
    for i, x in lines.items():
        if cur and sum(len(lines[k]["text"]) for k in cur) + len(x["text"]) > PART:
            parts.append(cur)
            cur = []
        cur.append(i)
    parts.append(cur)
    got: dict = _read({})
    for n, part in enumerate(parts, 1):
        far = "\n\nThings sorted so far from the lines before (use the same name when a line is about one of them): " + "、".join(t["name"] for t in got["things"]) if got["things"] else ""
        new = _read(_obj(ask(head, f"Request of the person:\n{request}{far}\n\nThe plan:\n" + "\n".join(f"{i} {lines[i]['text']}" for i in part) + "\n\n" + ask_schema.prompt_of("sort"), "sort")))
        got = _join(got, new, more=True)
        log(f"sorted part {n} of {len(parts)}: {len(got['things'])} things")
    if not got["things"]:
        raise SortError("the model sorted nothing out of this plan")
    asked = ""

    def named(*texts: str) -> list[str]:
        """Persons named where the request wants none."""
        return [q["name"] for q in got["people"] if len(q["name"]) > 1 and any(q["name"] in t for t in texts)] if no_names else []

    def faulty(t: dict) -> list[str]:
        who = named(t["name"], t["group"], *(s[k] for s in t["steps"] for k in ("what", "due", "proof")))
        return thing_faults(t, lines, span, room, groups) + [f"{n} is a person's name and the request wants none: say the role" for n in who]
    for _ in range(2):
        bad = {t["name"]: f for t in got["things"] if (f := faulty(t))}
        top = named(got["title"], got["goal"]["text"])
        free = _unused(got, lines)
        if not bad and not free and not top:
            break
        q = "These things have faults. Return them again under \"things\", each complete with all its steps, only the faults put right. Return no other thing.\n" if bad else ""
        q += "\n".join(json.dumps(t, ensure_ascii=False) + "\n" + "\n".join(f"  - {f}" for f in bad[t["name"]]) for t in got["things"] if t["name"] in bad)
        if free:
            q += "\n\nThese rows of the plan are used nowhere. Put each into the thing it belongs to (return that thing complete), into a new thing, or into \"skip\" with the reason:\n" + "\n".join(f"{i} {lines[i]['text']}" for i in free)
        if top:
            q += f"\n\n\"title\" and \"goal\" name {', '.join(top)} and the request wants no names. Return both again without a name. Now: {got['title']} / {got['goal']['text']}"
        want = {i for t in got["things"] if t["name"] in bad for s in t["steps"] for i in s["src"]} | set(free)
        near = [i for i in lines if i in want or lines[i]["head"] in {lines[k]["head"] for k in want if k in lines}]
        q += "\n\nAll things: " + json.dumps([{"name": t["name"], "group": t["group"]} for t in got["things"]], ensure_ascii=False)
        q += "\n\nLines:\n" + "\n".join(f"{i} {lines[i]['text']}" for i in near) + "\n\n" + ask_schema.prompt_of("sort")
        if q == asked:                                      # the same question gets the same answer
            break
        asked = q
        log(f"asking again for {len(bad)} things and {len(free)} rows")
        try:
            new = _read(_obj(ask(head, q, "sort")))
        except Exception as e:                              # the first answer stands and its faults are named
            log(f"no second answer: {e}")
            break
        if top and new["title"] and new["goal"]["text"]:
            got = {**got, "title": new["title"], "goal": new["goal"]}
        was = {t["name"]: t for t in got["things"]}
        worse = {t["name"] for t in new["things"] if t["name"] in was and (len(faulty(t)) > len(bad.get(t["name"], [])) or len(t["steps"]) < len(was[t["name"]]["steps"]) and t["name"] not in bad)}
        new["things"] = [t for t in new["things"] if t["name"] not in worse]
        gone = [n for n in bad if n not in {t["name"] for t in new["things"]} | worse]
        fresh = [t for t in new["things"] if t["name"] not in was]
        for n in gone:                                      # a new name for the same steps takes the place of the old thing
            mine = {i for s in was[n]["steps"] for i in s["src"]}
            twin = next((t for t in fresh if mine & {i for s in t["steps"] for i in s["src"]}), None)
            if twin:
                got["things"][next(k for k, t in enumerate(got["things"]) if t["name"] == n)] = twin
                fresh.remove(twin)
                new["things"].remove(twin)
        got = _join(got, new)
    open_ = []
    for t in got["things"]:
        keep = []
        for s in t["steps"]:
            f = step_faults(s, lines, span)
            if any(q.startswith(("date", "due")) for q in f):
                s = {**s, "date": ""}
            if any(q.startswith(("what", "names no line", "a step has")) for q in f):
                open_.append(f"{t['name']}: left out, not proved: {s['what'][:60]}")
                continue
            open_ += [f"{t['name']}: {q}" for q in f]
            keep.append(s)
        t["steps"] = keep
    got["things"] = [t for t in got["things"] if t["steps"]]
    open_ += [f"{t['name']}: \"{t['group']}\" is none of the named steps" for t in got["things"] if groups and t["group"] not in groups]
    open_ += [f"row of the plan used nowhere: {lines[i]['text'][:60]}" for i in _unused(got, lines)]
    return got, open_


def _join(a: dict, b: dict, more: bool = False) -> dict:
    """b on top of a. more: b read other lines, so a thing both have gets the steps of both."""
    out = {**a, "title": a["title"] or b["title"], "goal": a["goal"] if a["goal"]["text"] else b["goal"]}
    out["people"] = a["people"] + [q for q in b["people"] if q["name"] not in {p["name"] for p in a["people"]}]
    out["gaps"] = a["gaps"] + [g for g in b["gaps"] if g not in a["gaps"]] if more or not a["gaps"] else a["gaps"]
    out["skip"] = a["skip"] + b["skip"]
    things = list(a["things"])
    for t in b["things"]:
        k = next((i for i, q in enumerate(things) if q["name"] == t["name"]), None)
        if k is None:
            things.append(t)
        else:
            things[k] = {**things[k], "steps": things[k]["steps"] + t["steps"]} if more else {**t, "group": t["group"] or things[k]["group"]}
    out["things"] = things
    return out


# ------------------------------------------------------------------ facts of the pages

def when(s: dict, quarters: bool = False, lang: str = "zh") -> str:
    d = _day(s["date"])
    if quarters:
        return f"{d.year} Q{(d.month - 1) // 3 + 1}" if d else "" if re.search(r"\d", s["due"]) else s["due"]
    return s["due"] or (s["date"][5:] if d else "")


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
- A fact that opens with 【name】 is one thing. Write its name exactly so, without the brackets, on both pages and in the table: the reader follows it by its name into a workbook. Never write H1, L1 or any other number or code for a thing.
- Page 1, cards: one card is one thing, its name is the name of the thing. Every customer and every project has a card. When there are more things than cards, the rest is named in the longer boxes. The lines of a card: what, how much, by when, in 2 to 4 short lines that each make sense alone.
- What is ahead matters more than what is done. A thing that is done is said once, in the box for what is there already.
- The boxes on the left name what the request wants to see, row by row, and every box of a row answers its label. Headings are new words for this plan, unless the sample's word is true for it.
- A box about gaps says the gaps themselves, from the facts marked [open]: what is there and what is missing, two or three lines, the largest first. Never write that something stands in the table below or elsewhere.
- Page 2, table: a row is one ability or kind of work; its cell may hold two or three things, a line each, "**name**：what will be reached". The time column has a line for each of these lines, in the same order. A column about projects or customers names customers and projects of the plan, or in a row that has none the result it leaves. No cell stays empty.
- Say a thing as somebody who did it would tell a colleague. A state is the state the facts give."""


# ------------------------------------------------------------------ the pages

def _said(v) -> str:
    """All words of one answered slot."""
    if not isinstance(v, list):
        return ""
    return "\n".join(str(q["text"]) if "text" in q else "\n".join(str(c) for c in q.get("c") or [] if c) for q in v)


class Pages:
    """Two pages of answers, each with its faults box by box. A box is a text slot, a card (name and lines) or a table."""

    def __init__(self, blob: bytes, sorted_: dict, facts: list[dict], lines: dict, request: str, ask, lang: str, bans: list[Callable[[str], str]], log, steps: list[str] | None = None):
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
        return DL.build(DL.Sample(self.blob), json.loads(json.dumps(self.val)), {}, self.lang, {})

    def printed(self, blob: bytes) -> dict[tuple[int, str], list[str]]:
        """{(page, box): faults} measured in the finished file, without those the sample has in the same box."""
        out: dict[tuple[int, str], list[str]] = {}
        for n, u, k, why in self._spots(blob, lambda n, x: _said(self.val[n]["slots"].get(x.id))):
            if (n, u, k) not in self.own and f"{why}: fewer words" not in out.get((n, u), []):
                out.setdefault((n, u), []).append(f"{why}: fewer words")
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
        return sy, base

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

    # ---- where a thing stands
    def where(self, name: str) -> list[str]:
        """The heading a reader finds the thing under, page by page. "" when it is not there."""
        out = []
        for n, page in enumerate(self.s.pages):
            slots, m, hit = self.val[n].get("slots", {}), page.get("map") or {}, ""
            first = lambda i: DL._plain(_said(slots.get(i))).split("\n")[0].strip()      # noqa: B023, E731
            for x in page["slots"]:
                if same(name) not in same(_said(slots.get(x.id))):
                    continue
                if x.kind == "table":
                    label = ""
                    for q in slots[x.id]:
                        cells = [str(c) if c is not None else "" for c in q.get("c") or []]
                        label = next((c for c in reversed(cells[:2]) if c), label).split("\n")[0]
                        if same(name) in same("\n".join(cells)):
                            hit = DL._plain(label)
                            break
                else:
                    card = self.unit(n, x.id)
                    over = next((h for h, c in (m.get("columns") or {}).items() if card.split("+")[0] in c["cards"] or x.id in c["under"]), None)
                    hit = first(over) if over else first(x.id)
                if hit:
                    break
            if hit and same(hit) == same(name):             # it is its own heading there: say which kind of place it is
                hit = ("表格" if x.kind == "table" else "卡片") if self.lang == "zh" else "table" if x.kind == "table" else "card"
            out.append(hit[:24])
        return out


def same(t: str) -> str:
    return re.sub(r"[\s*=【】]+", "", str(t)).lower()


def raw_items(x, v) -> list[dict]:
    if v is None:
        return []
    if x.kind == "table":
        return [q for q in DL._table_items(v, list((x.was[0].get("c") or []) if x.was else [])) if isinstance(q, dict)]
    return DL._items(v) if x.kind == "text" else []


# ------------------------------------------------------------------ one run

BOX = (("too long", "字太多"), ("lines too many", "表格太高"), ("past the page", "表格超出页面"), ("printed over", "字压着字"), (" needs ", "字比框高"), ("pt wide", "字比框宽"), ("is a code", "写了编号，没写名字"),
       ("the request wants quarters", "写了日期，没写季度"), ("is not in the facts", "有个数字在计划里找不到"), ("empty", "有空框"), ("says the same", "和另一张卡片说的一样"),
       ("same name as card", "两张卡片同名"), ("not about", "内容和标题对不上"), ("does not say so", "没写是哪件事"), ("wants none", "出现了人名"))


def plainly(n: int, name: str, why: str, lang: str) -> str:
    """A fault in the words of the person who opens the file: which page, which box, what is wrong."""
    at = f"第 {n} 页「{name}」" if lang == "zh" else f"page {n}, \"{name}\""
    return f"{at}：{next((zh for key, zh in BOX if key in why), why)}" if lang == "zh" else f"{at}: {why}"


def run(docx: bytes, sample: bytes, request: str, ask, lang: str = "zh", log=lambda t: None, known: str = "") -> dict:
    """{"pptx", "xlsx", "plan", "report"}. known: what the project and the person's memory say; the request goes before it."""
    from . import plan_book
    from . import require as RQ
    lines, need = lines_of(docx), RQ._parse_rules(request)
    need["quarters"] = need["quarters"] or bool(re.search(r"(?:用|按|写|写成|改成)季度|\buse quarters\b", known, re.I))
    if known.strip():
        request = f"{request}\n\nKnown about the person and the project (the request goes first):\n{known.strip()}"
    s = DL.Sample(sample)
    caps = [x.cap for p in s.pages if p.get("map") for a, _ in p["map"]["cards"] for x in [s.slots[a]]]
    room = max(4, sorted(caps)[len(caps) // 2]) if caps else 12
    got, open_ = sort_plan(lines, request, ask, room, len(caps), lang, log, need["named"], need["no_names"])
    people = [q["name"] for q in got["people"] if len(q["name"]) > 1]
    bans = [lambda t: f"{m[0]} is a code: use the name" if (m := CODE.search(t)) and not any(m[0] in x["text"] for x in lines.values()) else ""]
    if need["no_names"]:
        bans.append(lambda t: next((f"{n} is a person's name and the request wants none" for n in people if n in t), ""))
    if need["quarters"]:
        bans.append(lambda t: f"{m[0]} is a day: the request wants quarters, for example 2027 Q1" if (m := RQ.DATE.search(t)) else "")
    pages = Pages(sample, got, facts_of(got, need["quarters"], lang), lines, request, ask, lang, bans, log, need["named"])
    pptx, left = pages.write()
    spots = {t["name"]: pages.where(t["name"]) for t in got["things"]}
    off = [n for n, w in spots.items() if not any(w)]
    hide = people if need["no_names"] else []
    only = "只在 Excel 里" if lang == "zh" else "in the workbook only"      # what a reader of the pages does not see is said in the answer, thing by thing
    out_ = [f"{n}（{only}{'：' + pages.left_out[n] if pages.left_out.get(n) else ''}）" for n in off]
    out_ += [f"{lines[i]['text'].lstrip('| ')[:50]}{'（' + q['why'] + '）' if q['why'] else ''}" for q in got["skip"] for i in q["src"] if i in lines]
    xlsx = plan_book.build(got, spots, lines, lang, need["xlsx_cols"], need["quarters"], hide)
    was = [t for p in s.pages for x in p["slots"] for t in ([c for r in x.was for c in r["c"]] if x.kind == "table" else x.was)]
    kept = [t for p in pages.val for i, v in p["slots"].items() if v == {"keep": True} for t in s.slots[i].was] + [c for p in pages.val for i, v in p["slots"].items() if isinstance(v, list) for r in v if r.get("keep") for c in s.slots[i].was[r["like"]]["c"]]
    end = DL.check(was, kept, pages.val, pptx, {i: x["text"] for i, x in lines.items()}, list(s.frame.values()))
    head = lambda n, u: ("表格" if lang == "zh" else "table") if s.slots[u.split("+")[0]].kind == "table" else DL._plain(_said(pages.val[n]["slots"].get(u.split("+")[0]))).split("\n")[0][:12]      # noqa: E731
    raw = [f"page {n + 1} {u}: {f}" for (n, u), fs in left.items() for f in fs]
    fails = list(dict.fromkeys(plainly(n + 1, head(n, u), f, lang) for (n, u), fs in left.items() for f in fs))
    fails += [f"sample words left: {t[:40]}" for t in end["left"]] + [f"words lost: {t[:40]}" for t in end["lost"]] + plan_book.check(xlsx, got)
    if need["no_names"]:
        text = RQ.pptx_text(pptx) + "\n" + RQ.xlsx_text(xlsx)
        fails += [f"name {n} is still there" for n in people if n in text]
    book = RQ.xlsx_text(xlsx)
    fails += [f"第 1、2 页都没有写「{n}」" if lang == "zh" else f"step {n} stands on no page" for n in pages.missing(need["named"])]
    fails += [f"Excel 里没有「{c}」这一列" if lang == "zh" else f"column {c} missing" for c in need["xlsx_cols"] if c not in book]
    return {"pptx": pptx, "xlsx": xlsx, "plan": got, "spots": spots,
            "report": {"ok": not fails, "fails": fails, "faults": raw, "open": open_, "off_pages": off, "skipped": out_,
                       "items": sum(len(t["steps"]) for t in got["things"]), "things": len(got["things"])}}
