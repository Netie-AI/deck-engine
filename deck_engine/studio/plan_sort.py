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
from datetime import date, timedelta

from . import ask_schema
from . import deck_like as DL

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


ASK = """Somebody wants two pages and a workbook made from the plan below. Before you write, you may ask at most three questions. Ask only what neither the request nor the plan says and what would change the pages:
who reads them and what that person decides with them; which two or three matters count most for that reader; told by kind of work or by stages in time; something that surely exists and the plan does not name (a running customer matter, a meeting rhythm).
Each question is one short sentence with 2 to 4 likely answers taken from this plan, the likeliest first. Never ask what stands in the request or the plan, nothing about colours or format, and nothing whose answer would change nothing. No question is a good answer too.
Language: LANG."""


class SortError(ValueError):
    pass


def questions(lines: dict[str, dict], request: str, ask, lang: str = "zh") -> list[dict]:
    """[{"q", "options"}], at most three, before anything is written. A question without real choices is not asked."""
    got = _obj(ask(ASK.replace("LANG", "Simplified Chinese" if lang == "zh" else "English"),
                   f"Request of the person:\n{request}\n\nThe plan:\n" + "\n".join(x["text"] for x in lines.values()) + "\n\n" + ask_schema.prompt_of("questions"), "questions"))
    out = []
    for x in got.get("questions") or []:
        q = str(x.get("q") or "").strip()[:120] if isinstance(x, dict) else ""
        choices = list(dict.fromkeys(str(o).strip()[:40] for o in x.get("options") or [] if str(o).strip())) if q else []
        if len(choices) > 1 and q not in {o["q"] for o in out}:
            out.append({"q": q, "options": choices[:4]})
    return out[:3]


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
        if new["title"] and named(got["title"]):
            got = {**got, "title": new["title"]}
        if new["goal"]["text"] and named(got["goal"]["text"]):
            got = {**got, "goal": new["goal"]}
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


def when(s: dict, quarters: bool = False, lang: str = "zh") -> str:
    d = _day(s["date"])
    if quarters:
        return f"{d.year} Q{(d.month - 1) // 3 + 1}" if d else "" if re.search(r"\d", s["due"]) else s["due"]
    return s["due"] or (s["date"][5:] if d else "")
