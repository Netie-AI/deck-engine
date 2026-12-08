"""The review panel for a finished app: the people who will use it, strict, with a score out of 100.

Same shape as the deck panel (deck_engine/studio/panel.py: SCHEMA, the verdicts, the normalising). With a
Cursor key a fresh agent (not the one that built the app), else the studio model (any key), reads the files and the governance report; fixes
are tied to a file (1-based, in the order listed; 0 for the whole app). Without a key the score comes from
rules on the app's data, files and report.
"""
from __future__ import annotations

import json
import re

from deck_engine.studio import jsonfix, model
from deck_engine.studio import panel as deck_panel

from . import check, cursor, formats as F

CRITERIA = [("Purpose", "The first screen does the job the app is for, for the people named"),
            ("Data", "Shows the user's data faithfully: every figure computed from data.js, nothing typed or invented"),
            ("Usability", "Search, sort or filter where there are many items; clear empty states; keyboard reachable"),
            ("Clarity", "Plain labels in the user's language, a title that says what it is, nothing cryptic"),
            ("Robustness", "Runs with no network and no storage, no script errors, handles empty data"),
            ("Craft", "Fits a phone and a laptop, light and dark, quick to load, consistent")]
LEGACY = {"insights": "dashboard", "crm": "tracker", "tracker": "tracker", "research": "dashboard", "handbook": "knowledge",
          "quiz": "quiz", "dashboard": "dashboard", "knowledge": "knowledge"}   # the rules below still speak the first four kinds
PEOPLE = {"crm": "the reps who update deals every day and the sales manager who reads the pipeline every week",
          "insights": "the managers who read these figures every week and the analyst who answers for them",
          "research": "the decision maker who acts on the findings and the analyst who checks every source",
          "handbook": "a new team member looking something up and the person who wrote the material",
          "dashboard": "the people who read this dashboard every week and the manager who asked for it",
          "tracker": "the people who update the items every day and the lead who checks them",
          "knowledge": "a new team member looking something up and the person who wrote the material",
          "quiz": "a learner revising with it and the trainer who set the material"}

SYSTEM = deck_panel.SYSTEM.replace("for a deck that is about to be presented", "for a small web app that is about to be shared") \
    .replace("you look for numbers, own contribution, effect of the time spent, and proof.",
             "you look for whether it does its job, shows the data faithfully, and works for the people who use it.") \
    .replace("quoting the slide", "quoting the file or screen") \
    .replace("(what on which slide triggers it)", "(what in which file or screen triggers it)") \
    .replace("drawn ONLY from the slides, notes and the user's files", "drawn ONLY from the app and the user's files") \
    .replace("each tied to a slide number (1-based; 0 for the whole deck)", "each tied to a file number (1-based, in the order the files are listed; 0 for the whole app)") \
    .replace("(a better\ntitle with its number, a missing chart, a cut)", "(a missing filter, a clearer label, a fix to the code)") \
    .replace("Write in the deck's language.", "Write in the app's language.") \
    .replace("(weight evidence and results highest)", "(weight purpose and data highest)") \
    .replace("Reply with the JSON object only.",
             "Reply with ONE JSON object and nothing else, shaped {\"score\": int, \"verdict\": str, \"summary\": str, "
             "\"criteria\": [{\"name\", \"score\", \"why\"}], \"questions\": [{\"who\", \"question\", \"why\", \"answer\"}], "
             "\"fixes\": [{\"slide\": int, \"problem\", \"fix\"}]} (\"slide\" holds the file number). Do not create or edit files.")


def system(kind: str) -> str:
    lines = "\n".join(f"- {n}: {d}" for n, d in CRITERIA)
    return SYSTEM.replace("PANEL", f"The panel is {PEOPLE.get(kind, 'the people who will use it')}. Criteria:\n{lines}")


def file_list(files: dict) -> list[str]:
    return [p for p in sorted(files, key=lambda p: (p != "index.html", p)) if p != "data.js"]


def review(files: dict[str, bytes], data: dict, report: dict, kind: str, brief: str = "", progress=None) -> tuple[dict, dict]:
    if not cursor.available() and not model.available():
        return rules(files, data, report, kind), {"model": None}
    order = file_list(files)
    shape = {"tables": [{"label": t["label"], "rows": len(t["rows"]), "columns": [c["label"] for c in t["columns"]]} for t in data.get("tables") or []],
             "docs": [{"name": d["name"], "sections": len(d["sections"])} for d in data.get("docs") or []], "qa": len(data.get("qa") or [])}
    ctx = [system(kind), f"## What the app is for\n{brief.strip() or '(not stated)'}",
           f"## Kind\n{F.label(kind, 'en')}: {F.KINDS.get(F.norm(kind) or '', F.KINDS['insights'])['guide']}",
           f"## Governance report\n{check.summary_line(report)}\n" + "\n".join(f"- [{x['severity']}] {x['msg']}" for x in report.get("issues") or []),
           "## The data the app gets (data.js, written by the studio)\n" + json.dumps(shape, ensure_ascii=False),
           "## The files, numbered\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(order, 1)),
           "## The files' content\n" + check.as_json(files, cap=80_000)]
    if not cursor.available():
        # the studio model (any key): the same panel text, the system part as the system prompt
        from . import fullstack
        try:
            reply, usage = model.ask(ctx[0], "\n\n".join(ctx[1:]), max_tokens=16000, schema=deck_panel.SCHEMA)
            res = deck_panel.normalise(jsonfix.json_from(reply), CRITERIA, len(order))
        except model.ModelError as e:
            res = rules(files, data, report, kind)
            res["summary"] = f"The {fullstack.model_label()} did not answer ({e}); a rules review instead. " + res["summary"]
            return res, {"model": None}
        res["by"] = "model"
        return res, {"model": fullstack.model_label()}
    try:
        _agent, reply = cursor.ask("\n\n".join(ctx), progress=progress)
        res = deck_panel.normalise(jsonfix.json_from(reply), CRITERIA, len(order))
    except (cursor.CursorError, model.ModelError) as e:
        res = rules(files, data, report, kind)
        res["summary"] = f"Cursor did not answer ({e}); a rules review instead. " + res["summary"]
        return res, {"model": None}
    res["by"] = "cursor"
    return res, {"model": "cursor"}


# ---------------------------------------------------------------- no model

def _js(files: dict[str, bytes]) -> str:
    return "\n".join(b.decode("utf-8", "replace") for p, b in files.items() if p.endswith((".js", ".html")) and p != "data.js")


def rules(files: dict[str, bytes], data: dict, report: dict, kind: str) -> dict:
    kind = LEGACY.get(kind, "dashboard")
    zh = data.get("lang") == "zh"
    tabs, docs, qa = data.get("tables") or [], data.get("docs") or [], data.get("qa") or []
    nums = any(c["type"] == "number" for t in tabs for c in t["columns"])
    code = _js(files)
    rules_hit = {x["rule"] for x in report.get("issues") or []}
    fixes = []

    def fix(problem_en, problem_zh, fix_en, fix_zh, n=0):
        fixes.append({"slide": n, "problem": problem_zh if zh else problem_en, "fix": fix_zh if zh else fix_en})

    fit = {"dashboard": (bool(tabs) and nums, bool(tabs)), "tracker": (bool(tabs), bool(docs)),
           "knowledge": (bool(docs), bool(tabs)), "quiz": (bool(qa), bool(docs))}[kind]
    purpose = 5 if fit[0] else 3 if fit[1] else 1
    if not fit[0]:
        need = {"dashboard": ("a table with numbers (CSV or Excel)", "带数字的表格（CSV 或 Excel）"),
                "tracker": ("a table of items with a status column", "带状态列的事项表"),
                "knowledge": ("documents with headings", "带标题的文档"),
                "quiz": ("lines that start with 'Q:' and 'A:' (or 问：/答：)", "以 问： 和 答： 开头的问答行")}[kind]
        fix(f"A {F.label(kind, 'en').lower()} needs {need[0]}, and the files have none",
            f"{F.label(kind, 'zh')}需要{need[1]}，文件里没有", f"Add {need[0]}, or pick another kind", f"补充{need[1]}，或换一种应用")
    data_s = 1 if not (tabs or docs or qa) else 2 if "untraced" in rules_hit or "data" in rules_hit else 5 if tabs else 4
    usab = 2 + bool(re.search(r"type\s*=\s*[\"']?search|\.toLowerCase\(\)\.includes|filter\(", code)) \
        + bool(re.search(r"sort\(", code)) + bool(re.search(r"aria-|role\s*=|role:", code))
    title = str(data.get("title") or "")
    clarity = 5 if title and title.lower() not in {F.label(k, l).lower() for k in F.KINDS for l in ("zh", "en")} and data.get("summary") else 4 if title else 2
    if clarity < 5:
        fix("The title is the kind's name, not what the app is about", "标题只是应用类型，没有说明内容",
            "Give the app a title in the request, e.g. title: Site visits 2026", "在请求里写明标题，例如：标题：2026 站点巡检", 1)
    robust = 5 if not rules_hit & {"script", "network", "external", "empty", "run"} else 2
    if "try" not in code and "localStorage" in code:
        robust = min(robust, 3)
        fix("localStorage is used without try/catch", "使用 localStorage 时没有 try/catch",
            "Wrap every storage call in try/catch", "所有存储调用都放进 try/catch")
    craft = 3 + bool(re.search(r"prefers-color-scheme", "\n".join(b.decode("utf-8", "replace") for p, b in files.items() if p.endswith((".css", ".html"))))) \
        + ("viewport" not in rules_hit)
    for x in (report.get("issues") or []):
        if x["severity"] == "fail":
            fix(x["msg"], x["msg"], "Fix it so the app passes the checks", "修复后才能通过检查")
    crit = [{"name": "Purpose", "score": purpose}, {"name": "Data", "score": data_s}, {"name": "Usability", "score": min(5, usab)},
            {"name": "Clarity", "score": clarity}, {"name": "Robustness", "score": robust}, {"name": "Craft", "score": min(5, craft)}]
    for c in crit:
        c["why"] = "" if c["score"] >= 4 else ("需要改进，见下方修改建议" if zh else "Needs work: see the fixes.")
    avg = sum(c["score"] for c in crit) / len(crit)
    score = max(0, min(100, round(avg * 20) - 10 * int(report.get("fails") or 0)))
    verdict = "pass" if score >= 80 and purpose >= 4 else "pass with conditions" if score >= 60 else "not yet"
    qs = [{"who": w, "question": q, "why": y, "answer": ""} for w, q, y in QUESTIONS.get(kind, QUESTIONS["dashboard"])]
    n = (f"{len(tabs)} 张表、{sum(len(d['sections']) for d in docs)} 个章节、{len(qa)} 张卡片" if zh
         else f"{len(tabs)} table(s), {sum(len(d['sections']) for d in docs)} section(s), {len(qa)} card(s)")
    summary = (f"规则审阅（无模型密钥）：{n}；检查 {check.summary_line(report)}。" if zh
               else f"A rules review (no model key): {n}; checks {check.summary_line(report)}.")
    return {"score": score, "verdict": verdict, "summary": summary, "criteria": crit, "questions": qs, "fixes": fixes[:10], "by": "rules"}


QUESTIONS = {
    "dashboard": [("Manager", "Which number do I look at first, and is it today's?", "A dashboard answers one question first."),
                  ("Reader", "Where do these figures come from?", "Trust needs a source.")],
    "tracker": [("Lead", "How do I see what is late?", "A tracker exists for the overdue items."),
                ("Member", "Where are the items I added kept?", "Storage is in this browser only.")],
    "knowledge": [("New staff", "How do I find the answer without knowing the word?", "Search and contents."),
                  ("Author", "How is it kept up to date?", "A rebuild from the files.")],
    "quiz": [("Learner", "Can I go over only the ones I missed?", "Revision of the misses."),
             ("Trainer", "Do the answers match the material word for word?", "Accuracy.")],
}


def fix_instruction(result: dict, files: dict, picks: list[int] | None = None) -> str:
    order = file_list(files)
    fx = result.get("fixes") or []
    if picks is not None:
        fx = [f for i, f in enumerate(fx) if i in set(picks)]

    def where(n):
        return f"File {n} ({order[n - 1]})" if n and 0 < n <= len(order) else "Whole app"
    lines = [f"- {where(f.get('slide'))}: {f['problem']} -> {f['fix']}" for f in fx]
    return ("Apply the review panel's fixes. Keep the data.js contract and every rule; where a fix needs data the files "
            "lack, leave it out and say so in gaps.\n" + "\n".join(lines)) if lines else ""
