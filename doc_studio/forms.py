"""Reports people write every week, the same good shape every time: 周报, 会议纪要, 学习总结.

The model never lays anything out. It returns the content of a fixed form, each entry with the lines of the material it rests on;
code proves every entry, puts back what was left out, and draws two files from one record:
  Word    the full report: key message, number boxes, tables, numbered sections
  Excel   sheet 1 is the short table to paste into a mail; then one sheet per list (actions with status list and days left)
So two runs on the same notes differ in wording, never in shape, and a small model reaches the same standard as a big one.

A form is a declaration (FORMS): sections in order, each "info", "text", "nums", "rows" or "blocks". A new report type is a new entry here.
"""
from __future__ import annotations

import datetime as dt
import difflib
import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor

from . import like

STATES = {"zh": ["已完成", "进行中", "未开始", "延期", "待确认"], "en": ["Done", "In progress", "Not started", "Delayed", "To confirm"]}
SURE = {"zh": "待确认", "en": "To confirm"}

_ACTION = {"t": ("事项", "Action", 46, "text"), "who": ("责任人", "Owner", 14, "owner"), "when": ("完成时间", "Due", 16, "date"), "out": ("交付物", "Output", 26, "opt"), "state": ("状态", "Status", 11, "state")}

FORMS: dict[str, dict] = {
    "minutes": {
        "zh": "会议纪要", "en": "Meeting minutes", "skill": "minutes", "sub": ("会议纪要", "Meeting minutes"),
        "info": [("时间", "Time"), ("地点 / 形式", "Place"), ("主持", "Chair"), ("参会人", "Attendees"), ("记录", "Recorder"), ("主题", "Topic")],
        "types": "decision (agreed in the room), action (somebody will do something), point (a fact, a figure or a view that matters, with who said it), open (raised, not settled)",
        "sections": [
            {"id": "lead", "zh": "写在前面", "en": "In short", "kind": "text", "need": "one or two short paragraphs for somebody who was not there: what the meeting was for, what was settled, what is still open"},
            {"id": "nums", "zh": "关键数字", "en": "Key figures", "kind": "nums", "need": "the 3 or 4 figures a leader would remember; none when the notes hold no figure worth it"},
            {"id": "decisions", "zh": "会议决定", "en": "Decisions", "kind": "rows", "take": "decision",
             "cols": {"t": ("决定", "Decision", 52, "text"), "why": ("依据或条件", "Reason or condition", 34, "opt"), "who": ("谁定的", "Decided by", 14, "opt-owner")}, "need": "each thing agreed, one sentence, with the reason or condition that was said"},
            {"id": "actions", "zh": "待办事项", "en": "Actions", "kind": "rows", "take": "action", "cols": _ACTION, "need": "every promise to do something: a verb and an output; one owner; the date as it was said"},
            {"id": "topics", "zh": "讨论要点", "en": "Discussion", "kind": "blocks", "need": "2 to 6 topics; per topic 2 to 5 points: who said what, with the figure, the reason, the other view"},
            {"id": "opens", "zh": "未决问题与风险", "en": "Open points and risks", "kind": "rows", "take": "open",
             "cols": {"t": ("问题", "Open point", 48, "text"), "effect": ("影响", "Effect", 28, "opt"), "who": ("谁跟进", "Follows up", 14, "opt-owner")}, "need": "raised and not closed"},
        ],
    },
    "weekly": {
        "zh": "工作与学习周报", "en": "Weekly work and learning report", "skill": "weekly", "sub": ("Weekly Learning and Working Report", ""),
        "info": [("人员", "Name"), ("团队", "Team"), ("主管 | 导师", "Supervisor | Mentor"), ("报告周期", "Period")], "keep": ("人员", "Name", "团队", "Team", "主管 | 导师", "Supervisor | Mentor"),
        "types": "done (work or learning of this week, finished or moving), plan (what comes next week), issue (a problem, a risk, support needed), insight (what the writer thought or learned from it)",
        "sections": [
            {"id": "lead", "zh": "本周结论", "en": "This week in short", "kind": "text", "need": "two or three sentences: what moved most, where it is stuck, what the reader has to do (or nothing)"},
            {"id": "nums", "zh": "关键数字", "en": "Key figures", "kind": "nums", "need": "the 3 or 4 figures that show the week; none when there are none"},
            {"id": "done", "zh": "本周工作与学习总结", "en": "Summary of work and learning", "kind": "blocks", "state": True, "take": "done",
             "need": "3 to 6 items grouped by subject, not by day; the heading names the result; 2 to 4 points each with a number, a name, a result or a decision; what was learned is written as knowledge (how it works, what decides it), not as attendance"},
            {"id": "review", "zh": "上周计划完成情况", "en": "Last week's plan", "kind": "rows", "cols": {"t": ("上周计划", "Planned", 48, "text"), "state": ("状态", "Status", 11, "state"), "why": ("结果或原因", "Result or reason", 40, "opt")}, "need": "only when the material holds last week's plan: every planned item, honest"},
            {"id": "issues", "zh": "问题与需要的支持", "en": "Issues and support needed", "kind": "rows", "take": "issue",
             "cols": {"t": ("问题", "Issue", 40, "text"), "effect": ("影响", "Effect", 28, "opt"), "ask": ("需要的支持", "Support needed", 32, "opt"), "who": ("找谁", "Who", 12, "opt-owner")}, "need": "only real ones from the material"},
            {"id": "insight", "zh": "个人思考", "en": "Reflections", "kind": "blocks", "take": "insight", "need": "1 to 3 takeaways that stand in the material; the heading is the thought itself. Nothing in the material: leave it out"},
            {"id": "plan", "zh": "下周计划", "en": "Plan for next week", "kind": "rows", "take": "plan", "cols": {**_ACTION, "t": ("计划", "Plan", 46, "text"), "who": ("配合人", "With", 14, "opt-owner"), "out": ("完成标准", "Measure", 26, "opt")}, "need": "checkable work, a verb first; the date only when it was said"},
        ],
    },
    "learning": {
        "zh": "学习总结", "en": "Learning summary", "skill": "learning", "sub": ("Learning Summary", ""),
        "info": [("人员", "Name"), ("团队", "Team"), ("主管 | 导师", "Supervisor | Mentor"), ("日期", "Date"), ("主讲", "Speakers"), ("形式", "Format")], "keep": ("人员", "Name", "团队", "Team", "主管 | 导师", "Supervisor | Mentor"),
        "types": "point (knowledge: a method, a figure, a case, with who said it), question (asked, with the answer), insight (what the writer thinks), action (what the writer will do)",
        "sections": [
            {"id": "lead", "zh": "写在前面", "en": "In short", "kind": "text", "need": "one or two paragraphs: what it was, what the core was, what it changes in the writer's work"},
            {"id": "nums", "zh": "关键数字", "en": "Key figures", "kind": "nums", "need": "3 or 4 figures worth remembering; none when there are none"},
            {"id": "content", "zh": "学习内容总结", "en": "Key learnings", "kind": "blocks", "take": "point", "plain": True, "need": "3 to 6 topics, not in the order of speaking; 2 to 5 points each: how it works, what decides it, the figure, the case; \"plain\": the topic in one everyday sentence"},
            {"id": "qa", "zh": "提问与回答", "en": "Questions and answers", "kind": "rows", "take": "question", "cols": {"t": ("问题", "Question", 40, "text"), "a": ("回答", "Answer", 52, "opt"), "state": ("状态", "Status", 11, "state")}, "need": "questions that were asked, with the answer or the promised follow-up"},
            {"id": "insight", "zh": "收获与思考", "en": "Reflections", "kind": "blocks", "take": "insight", "need": "1 to 3 thoughts that stand in the material; none: leave it out"},
            {"id": "plan", "zh": "下一步计划", "en": "Next steps", "kind": "rows", "take": "action", "cols": {"t": ("行动", "Action", 48, "text"), "term": ("短期 / 长期", "Term", 12, "opt"), "when": ("时间", "Due", 16, "date"), "state": ("状态", "Status", 11, "state")}, "need": "what the writer will do; the date only when it was said"},
        ],
    },
}

SKILL = {
    "weekly": """How a good weekly report is written. The reader is a supervisor with two minutes.
1. Result first: the heading of an item says what came out ("回归测试完成，9 个缺陷关闭 7 个"), not what was attended.
2. Each point carries a fact: a figure, a name, a result, a decision. No "进一步加深了理解", no "收获很大".
3. Learning is written as knowledge from the week's real work. Leave out retakes, leave, timesheets, travel claims and other admin.
4. Late or stuck is said as it is, with the reason that was given. Nothing is made to look finished.
5. A date or deadline nobody gave stays open. Never work one out.
6. One fact stands once. What is in the summary is not said again under reflections.""",
    "learning": """How a good learning summary is written. The reader was not there and wants the knowledge, not the programme.
1. Group by subject. Each point can be used without the slides: how it works, what decides it, when it does not hold.
2. Claims and benchmarks somebody quoted keep who said them; an internal claim says so (内部口径).
3. "plain" explains the topic to somebody from another field in one sentence, without a new term.
4. Reflections are the writer's own and stand in the material. No slogans.""",
}

WRITE = """You fill in a fixed form from the material. The layout is done for you: you give only content. Language of every text: LANG.
SKILL

THE FORM (give the sections in this order; leave a list empty when the material has nothing for it)
OUTLINE

RULES
- "src": the lines (L4, L9) an entry rests on. An entry without lines is thrown away. Every figure and date of an entry stands in those lines.
- Names, product names, versions and conditions exactly as in the material. Owner, decided by, follows up: a name from the material or "".
- A date stays as it was said (下周五, 12月18日 前). "" when none was said.
- "state" is one of STATES; "" when the material does not tell.
- A cell the material says nothing about is "". Never "N/A", never a guess, never "to be confirmed": the form writes that itself.
- One entry per thing, one sentence per cell. No markdown, no numbering, no dashes as decoration. **bold** only for the few words that carry a point.
- "title": what it is about, at most 24 Chinese characters or 9 words, without the word for the report type and without a date.
- "fixes": words the speech-to-text got wrong and you put right with certainty. "asks": at most 5 short questions the material leaves open that the reader would ask.
JSON only: SHAPE"""

HARVEST = """You read notes, logs or a transcript line by line and collect what a report needs. Lines are numbered L1, L2 ...
Types: TYPES.
One item per thing, in the language of the material. Keep figures, names, versions and conditions exactly as they stand. Give the lines each comes from. Miss nothing somebody did, decided, promised or asked. Leave out small talk and admin.
JSON only: {"items": [{"type": "TYPE", "text": "", "who": "", "when": "", "src": ["L3"]}]}"""


def kind_of(text: str, skill: str = "") -> str:
    """The form a request asks for, or ""."""
    if skill in ("weekly-report", "minutes"):
        return {"weekly-report": "weekly"}.get(skill, skill)
    t = (text or "").lower()
    t = re.sub(r"(?:根据|按照?|基于|参考|用|从|把|将|看完?|based on|from|using)(?:(?![成写做变出])[^，。,.;；\n]){0,16}?(?:周报|纪要|weekly reports?|minutes)", " ", t)          # those are the papers, not the wish
    if re.search(r"周报|weekly", t):
        return "weekly"
    if re.search(r"纪要|minutes|会议记录|会议总结", t):
        return "minutes"
    if re.search(r"学习总结|学习报告|培训总结|培训报告|学习心得|learning (?:summary|report)", t):
        return "learning"
    return ""


def _i(lang: str) -> int:
    return 0 if lang == "zh" else 1


def _w(sec: dict, lang: str) -> str:
    return sec["zh" if lang == "zh" else "en"]


def shape(form: str) -> dict:
    out: dict = {"title": "", "info": [{"k": "", "v": "", "src": []}]}
    for s in FORMS[form]["sections"]:
        out[s["id"]] = {"text": [{"t": "", "src": []}], "nums": [{"v": "", "u": "", "t": "", "src": []}], "rows": [{**{k: "" for k in s.get("cols", {})}, "src": []}],
                        "blocks": [{"h": "", **({"state": ""} if s.get("state") else {}), **({"plain": ""} if s.get("plain") else {}), "points": [{"t": "", "src": []}]}]}[s["kind"]]
    return {**out, "fixes": [{"was": "", "now": ""}], "asks": [""]}


def outline(form: str, lang: str) -> str:
    f = FORMS[form]
    rows = [f'- info: details of the head, one entry each when the material tells: {", ".join(x[_i(lang)] for x in f["info"])}.' + (f' {f["info"][-1][_i(lang)]}: the first and the last day this report covers, taken from the dated entries of the week.' if form == "weekly" else "")]
    for s in f["sections"]:
        cols = f' Columns: {", ".join(f"{k} = {c[_i(lang)]}" for k, c in s["cols"].items())}.' if s.get("cols") else ""
        extra = " v = the figure alone (126, 1.8), u = its unit, t = what it is, at most 10 characters." if s["kind"] == "nums" else ""
        rows.append(f"- {s['id']} ({_w(s, lang)}): {s['need']}.{cols}{extra}")
    return "\n".join(rows)


def _system(form: str, lang: str) -> str:
    sk = SKILL.get(FORMS[form]["skill"]) or like.skill(FORMS[form]["skill"])
    return (WRITE.replace("SKILL", sk).replace("OUTLINE", outline(form, lang)).replace("STATES", ", ".join(STATES[lang][:4])).replace("SHAPE", json.dumps(shape(form), ensure_ascii=False))
            .replace("LANG", "Simplified Chinese (keep product names)" if lang == "zh" else "English"))


# ------------------------------------------------------------------ proof

def _flat(t) -> str:
    return re.sub(r"\s", "", str(t)).lower()


def _clean(t) -> str:
    t = re.sub(r"\s+", " ", str(t if t is not None else "")).strip().replace("\u2014\u2014", "，").replace("\u2014", "，")
    t = re.sub(r"^\s*(?:[-•·●▪]|\d{1,2}[.、）)](?!\d)|[一二三四五六七八九十]、)\s*", "", t)
    return "" if t.lower() in ("n/a", "na", "none", "无", "-", "待确认", "待定", "to be confirmed", "to confirm", "tbd", "unknown", "未知", "未说明") else t


def _names(t: str, flat: str) -> str:
    """The people of a cell the material never names."""
    return "、".join(w.strip() for w in re.split(r"[、,，/;；&和及\n|]+", re.sub(r"[（(].*?[)）]", "", t)) if w.strip() and _flat(w) not in flat)


def _state(t: str, lang: str) -> str:
    t = _clean(t)
    if t in STATES[lang]:
        return t
    for rx, n in ((r"延期|delay|late|逾期", 3), (r"未开始|not start|待启动|planned|计划", 2), (r"进行|progress|ongoing|部分|partly", 1), (r"完成|关闭|done|closed|finish|complete", 0)):
        if re.search(rx, t, re.I) and not (n == 0 and re.search(r"未完成|没完成|not (?:done|finish)", t, re.I)):
            return STATES[lang][n]
    return ""


def prove(form: str, got: dict, lines: dict[str, str], lang: str) -> tuple[dict, list[dict]]:
    """(the record that may be printed, what was taken off and why)."""
    f, off, flat = FORMS[form], [], _flat(" ".join(lines.values()))
    allfigs = like._figs(" ".join(lines.values()))

    def src(x) -> list[str]:
        return [i for i in (x.get("src") or []) if i in lines] if isinstance(x, dict) else []

    def text(t, ids, where) -> str:
        t = _clean(t)
        bad = "" if not t else "no line of the material named" if not ids else like.unproved(t, ids, lines)
        if bad:
            off.append({"text": f"{where}: {t}"[:200], "why": bad if bad.startswith("no line") else f"{bad} is not in the lines it names"})
            return ""
        return t

    def many(v) -> list:
        return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []
    title = _clean(got.get("title"))
    out: dict = {"title": "" if like._figs(title) - allfigs else title[:60], "info": []}
    want = {k: n for n, pair in enumerate(f["info"]) for k in pair}
    for x in many(got.get("info")):
        k, v = str(x.get("k") or "").strip(), _clean(x.get("v"))
        if k in want and v and not any(y["k"] == f["info"][want[k]][_i(lang)] for y in out["info"]):
            if like._figs(v) - allfigs:
                off.append({"text": f"{k}: {v}"[:200], "why": "a figure is not in the material"})
                continue
            out["info"].append({"k": f["info"][want[k]][_i(lang)], "v": v, "n": want[k]})
    out["info"].sort(key=lambda x: x["n"])
    for s in f["sections"]:
        keep, name = [], _w(s, lang)
        for x in many(got.get(s["id"])):
            ids = src(x)
            if s["kind"] == "text":
                if t := text(x.get("t"), ids, name):
                    keep.append({"t": t, "src": ids})
            elif s["kind"] == "nums":
                v, lab = _clean(x.get("v")), _clean(x.get("t"))
                held = like._figs(" ".join(lines[i] for i in _near(ids, lines)))
                if v and lab and like._figs(v) and like._figs(v) <= held and len(v) <= 10:
                    keep.append({"v": v, "u": _clean(x.get("u"))[:8], "t": lab[:24], "src": ids})
                elif v:
                    off.append({"text": f"{name}: {v} {lab}", "why": "the figure is not in the lines it names"})
            elif s["kind"] == "rows":
                row = {"src": ids}
                for k, (_, _, _, role) in s["cols"].items():
                    v = _state(x.get(k), lang) if role == "state" else _clean(x.get(k))
                    if role == "state":
                        row[k] = v or STATES[lang][2 if s["id"] in ("actions", "plan") else 4]
                        continue
                    if v and ids and role == "date" and (bad := like._figs(v) - like._figs(" ".join(lines[i] for i in _near(ids, lines)))):
                        off.append({"text": f"{name}: {x.get('t')} | {v}"[:200], "why": f"the date {'、'.join(sorted(bad))} is not in the lines it names"})
                        v = ""
                    elif v and role in ("owner", "opt-owner") and (bad := _names(v, flat)):
                        off.append({"text": f"{name}: {v}"[:200], "why": f"{bad} is not named in the material"})
                        v = ""
                    elif v and role not in ("owner", "opt-owner", "date"):
                        v = text(v, ids, name)
                    row[k] = v or ("" if role.startswith("opt") else SURE[lang])
                if row["t"] and row["t"] != SURE[lang]:
                    keep.append(row)
            else:
                pts = [{"t": t, "src": src(p)} for p in many(x.get("points")) if (t := text(p.get("t"), src(p) or ids, name))]
                every = sorted({i for p in pts for i in p["src"]} | set(ids), key=lambda i: int(i[1:]))
                h = text(x.get("h"), every, name) if pts else ""
                if pts:
                    b = {"h": h or pts[0]["t"][:24], "points": pts, "src": every}
                    if s.get("state"):
                        b["state"] = _state(x.get("state"), lang) or STATES[lang][4]
                    if s.get("plain") and (pl := text(x.get("plain"), every, name)):
                        b["plain"] = pl
                    keep.append(b)
        out[s["id"]] = keep[:4] if s["kind"] == "nums" else keep
    if len(out.get("nums") or []) < 2:          # one box alone is no strip
        out["nums"] = []
    out["fixes"] = [{"was": str(x["was"])[:40], "now": str(x["now"])[:40]} for x in many(got.get("fixes")) if x.get("was") and x.get("now") and _flat(x["was"]) in flat and x["was"] != x["now"]][:20]
    out["asks"] = [str(a.get("ask") if isinstance(a, dict) else a)[:160] for a in got.get("asks") or [] if a][:5]
    return out, off


def _near(ids: list[str], lines: dict) -> list[str]:
    return [k for k in dict.fromkeys(f"L{int(i[1:]) + d}" for i in ids for d in (-2, -1, 0, 1, 2)) if k in lines]


def _used(rec: dict) -> set[str]:
    return {i for v in rec.values() if isinstance(v, list) for x in v if isinstance(x, dict) for i in [*(x.get("src") or []), *(i for p in x.get("points") or [] for i in p["src"])]}


def missed(form: str, items: list[dict], rec: dict) -> list[dict]:
    """What was collected and stands nowhere in the section it belongs to (points of a talk may be left out; promises may not)."""
    out = []
    for s in FORMS[form]["sections"]:
        if not s.get("take") or s["take"] == "point" or s["take"] == "insight":
            continue
        have = _used({s["id"]: rec.get(s["id"]) or []})
        said = [_flat(x.get("t") or " ".join([x.get("h", ""), *(p["t"] for p in x.get("points") or [])])) for x in rec.get(s["id"]) or []]
        for h in items:
            if h["type"] != s["take"] or have & set(h["src"]) or any(difflib.SequenceMatcher(None, _flat(h["text"]), t).ratio() > .6 for t in said):
                continue
            out.append({**h, "sec": s["id"]})
    return out


ADMIN = re.compile(r"工时|考勤|打卡|报销|请假|调休|重考|补考|第二次通过|timesheet|time sheet|travel claim|expense claim|annual leave|sick leave|retake|resit", re.I)


def put_back(form: str, rec: dict, lost: list[dict], lines: dict, lang: str) -> list[dict]:
    """What the writer left out twice is set in as it was collected, proved like the rest."""
    by, out = {s["id"]: s for s in FORMS[form]["sections"]}, []
    for h in lost:
        s = by[h["sec"]]
        x = {"t": h["text"], "who": h["who"], "when": h["when"], "src": h["src"]} if s["kind"] == "rows" else {"h": h["text"], "points": [{"t": h["text"], "src": h["src"]}]}
        new, _ = prove(form, {s["id"]: [x]}, lines, lang)
        if new[s["id"]]:
            rec[s["id"]] += new[s["id"]]
            out.append(h)
    return out


def gaps(form: str, rec: dict, lang: str) -> list[str]:
    out = []
    for s in FORMS[form]["sections"]:
        for x in rec.get(s["id"]) or []:
            out += [f"{s['cols'][k][_i(lang)]}: {x['t'][:40]}" for k in s.get("cols", {}) if x.get(k) == SURE[lang] or (k == "state" and x.get(k) == STATES[lang][4])]
            if s.get("state") and x.get("state") == STATES[lang][4]:
                out.append(f"{'状态' if lang == 'zh' else 'Status'}: {x['h'][:40]}")
    return out


# ------------------------------------------------------------------ write

def write(form: str, files: list[tuple[str, str]], request: str, ask, lang: str = "zh", log=lambda t: None, head: list | None = None, last: dict | None = None, wish: str = "") -> dict:
    """{"record", "docx spec", "xlsx", "report"}. head: [[label, value]] kept from the report before. last + wish: change the last version, keep the rest."""
    f = FORMS[form]
    lines, cut = like.number(files, request)
    body = [t for n, t in files if t.strip()]
    if sum(map(len, body)) < 20:
        raise like.LikeError("add the material first: notes, a transcript, a log, last week's report")
    system, material = _system(form, lang), "Material:\n" + "\n".join(f"{i} {t}" for i, t in lines.items())
    if last and wish:
        material += f"\n\nThe last version of the form:\n{json.dumps(last, ensure_ascii=False)}\n\nWhat has to change:\n{wish}\n\n" \
                    f'Add "changes" to your answer: the ids of only those sections the wish is about ({", ".join(["title", "info", *(x["id"] for x in f["sections"])])}). Give these sections complete; leave the others empty, they are kept as they are.'
    log("读资料，写内容" if lang == "zh" else "reading and writing")
    with ThreadPoolExecutor(2) as ex:                       # two readers at once: one writes the form, one only collects
        collect = ex.submit(_harvest, form, lines, ask)
        got = ask(system, material, "changes" if last and wish else "info")
        items = collect.result()
    rec, off = prove(form, got, lines, lang)
    if last and wish:                                       # code, not the model, keeps what nobody wanted changed
        rec, off = _merge(form, last, rec, got.get("changes")), []
    if form == "weekly":                                    # admin is left out on purpose: it is not "forgotten"
        items = [h for h in items if not ADMIN.search(h["text"])]
    lost = [] if last else missed(form, items, rec)
    rounds = 0
    if off or lost:
        rounds = 1
        log(f"核对：漏了 {len(lost)} 条，{len(off)} 处对不上原文" if lang == "zh" else f"checking: {len(lost)} left out, {len(off)} without proof")
        more = ask(system, material + "\n\nYour last answer:\n" + json.dumps(got, ensure_ascii=False) + "\n\nReturn it again, complete, with these put right.\n"
                   + "\n".join([f"- left out of {h['sec']}: {h['text']} ({', '.join(h['src'])})" for h in lost] + [f"- not proved: {x['text']} ({x['why']})" for x in off]), "info")
        rec2, off2 = prove(form, more, lines, lang)
        lost2 = [] if last else missed(form, items, rec2)
        if len(lost2) * 2 + len(off2) <= len(lost) * 2 + len(off) and _size(rec2) >= _size(rec) * .7:
            got, rec, off, lost = more, rec2, off2, lost2
    back = put_back(form, rec, [h for h in lost if h["type"] != "done"], lines, lang)       # a promise is set in by code; work the writer left out twice is told to the person
    for k, v in head or []:
        if not any(x["k"] == k for x in rec["info"]):
            n = next((n for n, p in enumerate(f["info"]) if k in p), None)
            if n is not None:
                rec["info"].append({"k": f["info"][n][_i(lang)], "v": v, "n": n, "kept": True})
    rec["info"].sort(key=lambda x: x["n"])
    empty = not any(rec.get(s["id"]) for s in f["sections"] if s["kind"] in ("rows", "blocks"))
    if empty:
        raise like.LikeError("nothing in the material fits this report" if lang != "zh" else "资料里没有找到能写进这份报告的内容，请再放一些记录")
    left = [h["text"] for h in lost if h not in back and h["type"] != "done"]
    skipped = [h["text"] for h in lost if h["type"] == "done"]
    return {"record": rec, "spec": spec(form, rec, lang), "xlsx": xlsx(form, rec, lang),
            "report": {"ok": not left and not cut, "form": form, "rounds": rounds, "dropped": off, "put_back": [h["text"] for h in back], "missed": left, "skipped": skipped, "confirm": gaps(form, rec, lang), "asks": [{"ask": a, "who": ""} for a in rec["asks"]],
                       "fixes": rec["fixes"], "cut": cut, "lines": len(lines), "counts": {s["id"]: len(rec.get(s["id"]) or []) for s in f["sections"]}}}


def _merge(form: str, last: dict, new: dict, changes) -> dict:
    """The last version with only the named sections taken from the new one."""
    ids = {"title", "info", *(s["id"] for s in FORMS[form]["sections"])}
    take = {str(c) for c in changes or [] if str(c) in ids}
    if not take:                                            # nothing named: what came back filled counts
        take = {k for k in ids if new.get(k)}
    out = {**last, **{k: new.get(k) or ([] if k != "title" else last.get("title", "")) for k in take}}
    return {**out, "asks": new.get("asks") or last.get("asks") or [], "fixes": last.get("fixes") or []}


def _size(rec: dict) -> int:
    return len(json.dumps(rec, ensure_ascii=False))


def _harvest(form: str, lines: dict, ask) -> list[dict]:
    types = FORMS[form]["types"]
    return like.harvest(lines, ask, prompt=HARVEST.replace("TYPES", types).replace("TYPE", "|".join(re.findall(r"(\w+) \(", types))))


# ------------------------------------------------------------------ Word

def spec(form: str, rec: dict, lang: str) -> dict:
    """The record as a document of the engine."""
    f, i = FORMS[form], _i(lang)
    col = lambda c: c[i]                                                     # noqa: E731
    body: list[dict] = []
    if rec["info"]:
        body.append({"type": "table", "plain": True, "look": "band", "columns": [{"key": "k", "label": "项目" if not i else "Item", "width": .55}, {"key": "v", "label": "内容" if not i else "Details", "width": 2.6}], "rows": [{"k": x["k"], "v": x["v"]} for x in rec["info"]]})
    for s in f["sections"]:
        v = rec.get(s["id"]) or []
        if not v:
            continue
        if s["kind"] == "text":
            body.append({"type": "callout", "label": _w(s, lang), "text": "\n".join(x["t"] for x in v)})
            continue
        if s["kind"] == "nums":
            body.append({"type": "kpis", "items": [{"label": x["t"], "value": x["v"], **({"unit": x["u"]} if x["u"] else {})} for x in v]})
            continue
        body.append({"type": "heading", "level": 1, "text": _w(s, lang)})
        if s["kind"] == "rows":
            use = [k for k in s["cols"] if any(x.get(k) for x in v)]
            body.append({"type": "table", "plain": True, "look": "band", "columns": [{"key": "no", "label": "#", "width": .22}] + [{"key": k, "label": col(s["cols"][k]), "width": round(s["cols"][k][2] / 22, 2), **({"format": "status"} if s["cols"][k][3] == "state" else {})} for k in use],
                         "rows": [{"no": str(n), **{k: x.get(k) or "" for k in use}} for n, x in enumerate(v, 1)]})
            continue
        for x in v:
            body.append({"type": "heading", "level": 2, "text": x["h"] + (f"（{x['state']}）" if x.get("state") and not i else f" ({x['state']})" if x.get("state") else "")})
            body.append({"type": "bullets", "items": [p["t"] for p in x["points"]]})
            if x.get("plain"):
                body.append({"type": "callout", "label": "通俗地说" if not i else "In plain words", "text": x["plain"]})
    when = next((x["v"] for x in rec["info"] if x["k"] in ("时间", "Time", "报告周期", "Period", "日期", "Date")), "")
    who = next((x["v"] for x in rec["info"] if x["k"] in ("团队", "Team")), "")
    return {"kind": "doc", "meta": {"lang": lang, "title": title(form, rec, lang), "org": who or f["sub"][0 if not i else 1] or f["en"], **({"date": when} if re.search(r"\d", when) else {})}, "style": {"pack": "memo-red"}, "body": body}


def title(form: str, rec: dict, lang: str) -> str:
    name = FORMS[form]["zh" if lang == "zh" else "en"]
    per = next((x["v"] for x in rec["info"] if x["k"] in ("报告周期", "Period")), "")
    if form == "weekly":
        return f"{name}（{per}）" if per and lang == "zh" else f"{name} ({per})" if per else name
    t = rec.get("title") or ""
    if form == "minutes" and lang == "zh":
        return re.sub(r"(会议?|评审)?$", lambda m: {"会": "会纪要", "会议": "会议纪要"}.get(m[0], m[0] + "会议纪要"), t, count=1) if t else name
    return (f"{t}{name}" if form == "minutes" else f"{name}：{t}") if t and lang == "zh" else f"{t}: {name.lower()}" if t else name


# ------------------------------------------------------------------ Excel

YH, BAR, LAB, RED = "Microsoft YaHei", "DAE9F7", "F2F2F2", "9B1C1C"
TONE = ((("进行中", "部分", "待确认", "In progress", "To confirm"), "FFEB9C", "9C5700"), (("未通过", "未开始", "延期", "Not started", "Delayed"), "FFC7CE", "9C0006"), (("通过", "已完成", "完成", "Done"), "C6EFCE", "006100"))


def day(when: str, near: str) -> dt.date | None:
    """A due date somebody named in full (12月18日前, 2026-12-18). A weekday or "next week" is none."""
    if m := re.search(r"(20\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})", when):
        y, mo, d = map(int, m.groups())
    elif m := re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?", when):
        base = re.search(r"(20\d\d)\s*[-/.年]\s*(\d{1,2})", near)
        if not base:
            return None
        mo, d = int(m[1]), int(m[2])
        y = int(base[1]) + (1 if mo + 6 < int(base[2]) else 0)
    else:
        return None
    try:
        return dt.date(y, mo, d)
    except ValueError:
        return None


def _rows_high(text, width: float, size: float = 11) -> float:
    n = sum(max(1, -(-int(sum(2.0 if ord(c) > 0x2E80 else 1.1 for c in p) * size / 11) // max(1, int(width * .95)))) for p in str(text or "").split("\n"))
    return round(n * size * 1.5 + 6, 1)


def xlsx(form: str, rec: dict, lang: str) -> bytes:
    import openpyxl
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    f, i, zh = FORMS[form], _i(lang), lang == "zh"
    box = Border(*(Side(style="thin", color="BFBFBF"),) * 4)
    font = lambda size=11, **k: Font(name=YH, size=size, **k)                    # noqa: E731
    fill = lambda c: PatternFill("solid", fgColor=c)                             # noqa: E731
    plain = lambda t: re.sub(r"\*\*|==", "", str(t or ""))                       # noqa: E731
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "邮件表" if zh else "Mail table"
    ws.sheet_view.showGridLines = False
    B, C = 74, 30
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 2, B, C
    colour: list[str] = []
    r = 0

    def put(row, c, v, fo, bg=None, ha="left", va="top", sheet=None):
        x = (sheet or ws).cell(row=row, column=c, value=v)
        if isinstance(v, str) and v.startswith("="):            # words of the notes are never a formula
            x.data_type = "s"
        x.font, x.border, x.alignment = fo, box, Alignment(horizontal=ha, vertical=va, wrap_text=True)
        if bg:
            x.fill = fill(bg)
        return x

    def line(a, b="", fa=None, fb=None, bg=None, state=False, va="top", least=0.0):
        nonlocal r
        r += 1
        put(r, 2, a, fa or font(), bg, va=va)
        x = put(r, 3, b, fb or font(10, color="595959"), bg, ha="center" if fb else "left", va="center" if fb else va)
        if state:
            colour.append(x.coordinate)
        ws.row_dimensions[r].height = max(least, _rows_high(a, B), _rows_high(b, C, 10))

    for t, size, c in ((title(form, rec, lang), 18, None), (f["sub"][0] if zh and form != "minutes" else "", 13, "595959")):
        if t:
            r += 1
            ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
            put(r, 2, plain(t), font(size, bold=True, color=c), ha="center", va="center")
            ws.cell(row=r, column=3).border = box
            ws.row_dimensions[r].height = max(36 if size == 18 else 26, _rows_high(t, (B + C) * .62, 18) if size == 18 else 0)
    info = rec["info"]
    for n in range(0, len(info), 2):
        r += 1
        for j, x in enumerate(info[n:n + 2]):
            put(r, 2 + j, CellRichText([TextBlock(InlineFont(rFont=YH, sz=11, b=True), f"{x['k']}\n"), TextBlock(InlineFont(rFont=YH, sz=11), plain(x["v"]))]), font(), LAB, va="center")
        if len(info[n:n + 2]) == 1:
            put(r, 3, "", font(), LAB)
        ws.row_dimensions[r].height = max(_rows_high(f"{x['k']}\n{x['v']}", w) for x, w in zip(info[n:n + 2], (B, C)))
    no = 0
    for s in f["sections"]:
        v = rec.get(s["id"]) or []
        if not v or s["kind"] == "nums":
            continue
        no += 1
        cols = s.get("cols") or {}
        right = ("进展" if form == "weekly" else "") if s["kind"] == "blocks" and s.get("state") else "" if s["kind"] != "rows" else ("责任人 · 时间" if "when" in cols and "who" in cols and any(x.get("who") for x in v) else "时间" if "when" in cols else "状态" if "state" in cols else cols["who"][0] if "who" in cols else "")
        if not zh and right:
            right = {"进展": "Status", "责任人 · 时间": "Owner, due", "时间": "Due", "状态": "Status"}.get(right, cols.get("who", ("", "Who"))[1])
        r += 1
        ws.row_dimensions[r].height = 6
        line(f"{no}. {s['zh']} | {s['en']}" if zh else f"{no}. {s['en']}", right, font(12, bold=True), font(12, bold=True), BAR, va="center", least=30)
        if s["kind"] == "text":
            for x in v:
                line(plain(x["t"]))
        elif s["kind"] == "blocks":
            for n, x in enumerate(v, 1):
                line(f"{n}. {plain(x['h'])}", x.get("state", ""), font(bold=True), font(10, bold=True, color="1F3864"), state=bool(s.get("state")), va="center")
                line("\n".join("• " + plain(p["t"]) for p in x["points"]) + (f"\n{'通俗地说' if zh else 'In plain words'}：{plain(x['plain'])}" if x.get("plain") else ""))
        else:
            for n, x in enumerate(v, 1):
                more = "；".join(f"{cols[k][i]}：{plain(x[k])}" if zh else f"{cols[k][i]}: {plain(x[k])}" for k in cols if k not in ("t", "who", "when", "state") and x.get(k))
                side = " · ".join(plain(x[k]) for k in ("who", "when") if x.get(k)) or (x.get("state") or "")
                line(f"{n}. {plain(x['t'])}" + (f"\n{more}" if more else ""), side, None, font(10, bold=True, color="1F3864"), state="待确认" in side or "To confirm" in side or "when" not in cols and "state" in cols, va="center")
    first = ws.max_row
    ws.print_area = f"B1:C{first}"
    # ---- one sheet per list, to work with
    near = " ".join(x["v"] for x in info)
    for s in f["sections"]:
        v = rec.get(s["id"]) or []
        if not v or s["kind"] in ("text", "nums"):
            continue
        if s["kind"] == "blocks":
            cols = [("主题" if zh else "Topic", 34), ("内容" if zh else "Content", 92)] + ([("状态" if zh else "Status", 12)] if s.get("state") else [])
            rows = [[x["h"], p["t"], *([x["state"]] if s.get("state") else [])] for x in v for p in x["points"]]
            when = None
        else:
            keys = [k for k in s["cols"] if s["cols"][k][3] != "opt" or any(x.get(k) for x in v)]
            cols, when = [(s["cols"][k][i], s["cols"][k][2]) for k in keys], keys.index("when") if "when" in keys else None
            rows = [[x.get(k) or "" for k in keys] for x in v]
        w = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", "", _w(s, lang))[:31])
        w.sheet_view.showGridLines = False
        heads = [("#", 5), *cols] + ([("截止日期" if zh else "Due date", 13), ("剩余天数" if zh else "Days left", 11)] if when is not None else [])
        for c, (h, width) in enumerate(heads, 1):
            put(1, c, h, font(11, bold=True, color="FFFFFF"), RED, ha="center", va="center", sheet=w)
            w.column_dimensions[L(c)].width = width
        w.row_dimensions[1].height = 26
        st = next((c for c, (h, _) in enumerate(heads, 1) if h in ("状态", "Status")), None)
        for n, row in enumerate(rows, 1):
            vals = [n, *map(plain, row)]
            for c, x in enumerate(vals, 1):
                put(n + 1, c, x, font(10), "F7F9FC" if n % 2 == 0 else None, ha="center" if c == 1 or c == st else "left", va="center", sheet=w)
            if when is not None:
                due = day(row[when], near)
                a = put(n + 1, len(vals) + 1, due, font(10), "F7F9FC" if n % 2 == 0 else None, ha="center", va="center", sheet=w)
                a.number_format = "yyyy-mm-dd"
                done = f',{L(st)}{n + 1}<>"{STATES[lang][0]}"' if st else ""
                b = put(n + 1, len(vals) + 2, f'=IF(AND(ISNUMBER({a.coordinate}){done}),{a.coordinate}-TODAY(),"")', font(10), "F7F9FC" if n % 2 == 0 else None, ha="center", va="center", sheet=w)
                b.data_type = "f"
                b.number_format = "0"
            w.row_dimensions[n + 1].height = max(20, *(_rows_high(x, heads[c][1], 10) for c, x in enumerate(vals)))
        end = len(rows) + 1
        if st:
            dv = DataValidation(type="list", formula1='"' + ",".join(STATES[lang]) + '"', allow_blank=True)
            w.add_data_validation(dv)
            dv.add(f"{L(st)}2:{L(st)}{end + 30}")
            _tones(w, [f"{L(st)}2:{L(st)}{end + 30}"], f"{L(st)}2", fill, FormulaRule, Font)
        w.freeze_panes, w.auto_filter.ref = "A2", f"A1:{L(len(heads))}{end}"
        w.page_setup.orientation, w.page_setup.paperSize, w.sheet_properties.pageSetUpPr.fitToPage = "landscape", 9, True
        w.page_setup.fitToWidth, w.page_setup.fitToHeight, w.print_title_rows = 1, 0, "1:1"
    for c in colour:
        _tones(ws, [c], c, fill, FormulaRule, Font)
    ws.page_setup.paperSize, ws.sheet_properties.pageSetUpPr.fitToPage = 9, True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    buf, out = io.BytesIO(), io.BytesIO()
    wb.save(buf)
    with zipfile.ZipFile(buf) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:        # no fixed heights: Excel fits a row again when its text is changed
        for it in zi.infolist():
            d = zi.read(it.filename)
            zo.writestr(it, re.sub(rb'\s*customHeight="1"', b"", d) if it.filename.startswith("xl/worksheets/sheet") else d)
    return out.getvalue()


def _tones(ws, where, cell, fill, Rule, Font) -> None:
    for words, bg, fg in TONE:
        cond = "OR(" + ",".join(f'ISNUMBER(SEARCH("{w}",{cell}))' for w in words) + ")"
        for rng in where:
            ws.conditional_formatting.add(rng, Rule(formula=[cond], fill=fill(bg), font=Font(name=YH, bold=True, color=fg), stopIfTrue=True))
