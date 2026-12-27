"""The review panel for a finished document: the readers it is for, strict, with a score out of 100.

Same shape as the deck panel (deck_engine/studio/panel.py: SCHEMA, the verdicts, the normalising), with
criteria per document format and fixes tied to a section instead of a slide. Without a key the score
comes from rules on the spec: the sections the format needs, figures and dates where they belong,
owners on actions, length, and the governance report.
"""
from __future__ import annotations

import json
import re

from deck_engine.studio import jsonfix, model
from deck_engine.studio import panel as deck_panel

from . import formats as F

CRITERIA = {
    "learning": [("Content", "What was learned is specific: named topics, not 'many things'"),
                 ("Application", "How each point will be used in the job"),
                 ("Evidence", "Assessments and results with figures; a failed attempt owned"),
                 ("Reflection", "Insights in the writer's own words, not slogans"),
                 ("Plan", "Next steps with a date and an output each"),
                 ("Craft", "Structure, headings that say something, readable length")],
    "weekly": [("Progress", "Each item has a status and evidence"),
               ("Plan check", "Last week's plan reviewed item by item, misses explained"),
               ("Issues", "Blockers raised with the support asked for"),
               ("Plan", "Next week's items each with a due date and a measure"),
               ("Brevity", "Fits one or two pages, no padding"),
               ("Craft", "Readable at a glance: tables where there are lists of items")],
    "minutes": [("Record", "Date, place, chair, attendees and topic are there"),
                ("Decisions", "Decisions are explicit and numbered"),
                ("Actions", "Every action has an owner and a due date"),
                ("Accuracy", "Only what the notes say; nothing added"),
                ("Brevity", "Short enough to be read in two minutes"),
                ("Craft", "Topics as headings, tables where they help")],
    "probation": [(n, d) for n, d in deck_panel.CRITERIA["defense"]],
}
PEOPLE = {"learning": "the supervisor and the mentor who sent the writer to the training",
          "weekly": "the supervisor who reads this weekly report",
          "minutes": "the meeting's chair and an attendee checking the record",
          "probation": "the line manager, the mentor and an HR partner at a probation review"}

SYSTEM = deck_panel.SYSTEM.replace("for a deck that is about to be presented", "for a document that is about to be sent") \
    .replace("quoting the slide", "quoting the section") \
    .replace("(what on which slide triggers it)", "(what in which section triggers it)") \
    .replace("drawn ONLY from the slides, notes and the user's files", "drawn ONLY from the document and the user's files") \
    .replace("each tied to a slide number (1-based; 0 for the whole deck)", "each tied to a section number (1-based, the level-1 headings in order; 0 for the whole document)") \
    .replace("(a better\ntitle with its number, a missing chart, a cut)", "(a better heading, a missing table, a cut)") \
    .replace("Write in the deck's language.", "Write in the document's language.")


def system(fmt: str) -> str:
    crit = CRITERIA.get(fmt, CRITERIA["learning"])
    lines = "\n".join(f"- {n}: {d}" for n, d in crit)
    return SYSTEM.replace("PANEL", f"The panel is {PEOPLE.get(fmt, 'its readers')}. Criteria:\n{lines}")


def sections(spec: dict) -> list[dict]:
    """The document as sections: each level-1 heading with the blocks under it."""
    out: list[dict] = []
    for b in spec.get("body") or []:
        if b.get("type") == "heading" and b.get("level", 1) == 1:
            out.append({"title": b.get("text", ""), "blocks": []})
        else:
            if not out:
                out.append({"title": "", "blocks": []})
            out[-1]["blocks"].append(b)
    return out


def doc_text(spec: dict) -> str:
    meta = spec.get("meta") or {}
    parts = [f"# {meta.get('title', '')}" + (f"\n{meta['subtitle']}" if meta.get("subtitle") else "")]
    for i, s in enumerate(sections(spec), 1):
        lines = [f"### Section {i}: {s['title']}"]
        for b in s["blocks"]:
            t = b.get("type")
            if t in ("paragraph", "callout", "quote"):
                lines.append(("" if t == "paragraph" else f"[{t}] ") + str(b.get("text", "")))
            elif t == "heading":
                lines.append(f"## {b.get('text', '')}")
            elif t == "bullets":
                lines += [f"- {x}" for x in b.get("items") or []]
            else:
                lines.append(f"[{t}] " + json.dumps({k: v for k, v in b.items() if k != "type"}, ensure_ascii=False)[:1500])
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def review(spec: dict, report: dict, fmt: str, files_text: str, role: dict, brief: str = "", progress=None) -> tuple[dict, dict]:
    if not model.available():
        return rules(spec, report, fmt), {"model": None}
    crit = CRITERIA.get(fmt, CRITERIA["learning"])
    ctx = [f"## What the document is for\n{brief.strip() or '(not stated)'}",
           f"## Format\n{F.label(fmt, 'en')}: {F.FORMATS[fmt]['guide']}",
           f"## Governance report\nscore {report.get('score')}, {report.get('fails', 0)} fail(s), {report.get('warns', 0)} warning(s), "
           f"{report.get('pages', '?')} page(s)",
           f"## The document\n{doc_text(spec)}"]
    if files_text.strip():
        ctx.append(f"## The user's files (masked)\n{files_text[:40_000]}")
    text, usage = model.ask(system(fmt), "\n\n".join(ctx), model=role["model"], effort=role["effort"], max_tokens=16000,
                            progress=progress, schema=deck_panel.SCHEMA)
    return deck_panel.normalise(jsonfix.json_from(text), crit, len(sections(spec))), usage


# ---------------------------------------------------------------- no model

NUM = re.compile(r"\d")
DATE = re.compile(r"\d{4}[-/.年]\d{1,2}|\d{1,2}月\d{1,2}日|\d{1,2}[-/]\d{1,2}|\b(?:mon|tue|wed|thu|fri)\w*\b|周[一二三四五六日]|第\s*\d+\s*周|"
                  r"\bweek\s*\d+|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b|截止|due|by\b", re.I)
OWNER = re.compile(r"负责|owner|@|[(（][^)）]{2,20}[)）]", re.I)


def _has(spec: dict, rx: re.Pattern, keys: tuple[str, ...]) -> bool:
    blob = json.dumps([b for b in spec.get("body") or [] if b.get("type") in keys], ensure_ascii=False)
    return bool(rx.search(blob))


def rules(spec: dict, report: dict, fmt: str) -> dict:
    """A rough read with no model: which sections the format needs are there, and whether they hold figures,
    dates and owners. Scores 1 to 5 per criterion; the score weights them evenly and takes off for fails."""
    if spec.get("kind") == "catalog":
        fails = int(report.get("fails") or 0)
        score = max(0, 100 - 25 * fails)
        return {"score": score, "verdict": "pass" if fails == 0 else "not yet",
                "summary": f"Catalog checks: {fails} fail(s).", "criteria": [],
                "questions": [], "fixes": [], "by": "rules"}
    zh = (spec.get("meta") or {}).get("lang") == "zh"
    secs = sections(spec)
    have = {s["title"] for s in secs}
    need = [(k, zh_ if zh else en) for k, en, zh_, _rx, _n in F.FORMATS[fmt]["sections"]]
    missing = [t for _k, t in need if t not in have]
    words = len(re.sub(r"\s+", "", doc_text(spec))) if zh else len(doc_text(spec).split())
    by_key = {k: next((s for s in secs if s["title"] == t), None) for k, t in need}

    def score_of(sec_key, rx=None):
        s = by_key.get(sec_key)
        if not s or not s["blocks"]:
            return 1
        if rx is None:
            return 4
        return 5 if rx.search(json.dumps(s["blocks"], ensure_ascii=False)) else 3

    fixes = []
    for k, t in need:
        if t in missing:
            fixes.append({"slide": 0, "problem": (f"没有 {t} 一节" if zh else f"No '{t}' section"),
                          "fix": (f"补充 {t}：{_need(fmt, k)}" if zh else f"Add '{t}': {_need(fmt, k)}")})
    crit_scores = {}
    if fmt == "learning":
        crit_scores = {"Content": score_of("content"), "Application": score_of("practice"), "Evidence": score_of("assessment", NUM),
                       "Reflection": score_of("reflection"), "Plan": score_of("next", DATE)}
    elif fmt == "weekly":
        crit_scores = {"Progress": score_of("summary"), "Plan check": score_of("review"), "Issues": score_of("issues"),
                       "Plan": score_of("plan", DATE), "Brevity": 5 if words < (1400 if zh else 900) else 3}
    elif fmt == "minutes":
        crit_scores = {"Record": score_of("info", DATE), "Decisions": score_of("decisions"), "Actions": score_of("actions", OWNER),
                       "Accuracy": 4, "Brevity": 5 if words < (2500 if zh else 1500) else 3}
    else:
        crit_scores = {"Results": score_of("results", NUM), "Effectiveness": score_of("work"), "Evidence": 4 if _has(spec, NUM, ("table", "kpis", "paragraph", "bullets")) else 2,
                       "Growth": score_of("growth"), "Honesty": score_of("gaps"), "Plan": score_of("plan", DATE), "Story": score_of("summary")}
    crit_scores.setdefault("Craft", 4 if not report.get("fails") else 2)
    if fmt == "probation":
        crit_scores.pop("Craft", None)
    crit = [{"name": n, "score": crit_scores.get(n, 3), "why": ""} for n, _d in CRITERIA.get(fmt, CRITERIA["learning"])]
    for c in crit:
        if c["score"] <= 1:
            c["why"] = "缺少这一部分" if zh else "The section is missing."
        elif c["score"] == 3:
            c["why"] = "有内容，但缺少数字、日期或负责人" if zh else "There, but without the figures, dates or owners it needs."
    avg = sum(c["score"] for c in crit) / max(len(crit), 1)
    score = max(0, min(100, round(avg * 20) - 10 * int(report.get("fails") or 0)))
    verdict = "pass" if score >= 80 and not missing else "pass with conditions" if score >= 60 else "not yet"
    qs = [{"who": w, "question": q, "why": y, "answer": ""} for w, q, y in QUESTIONS.get(fmt, [])]
    summary = ((f"规则审阅（无模型密钥）：{len(secs)} 个章节" + (f"，缺少：{'、'.join(missing)}" if missing else "，格式要求的章节齐全") + "。")
               if zh else (f"A rules review (no model key): {len(secs)} section(s)"
                           + (f"; missing: {', '.join(missing)}" if missing else "; every section the format needs is there") + "."))
    return {"score": score, "verdict": verdict, "summary": summary, "criteria": crit, "questions": qs, "fixes": fixes[:10], "by": "rules"}


def _need(fmt: str, key: str) -> str:
    return next(n for k, _e, _z, _r, n in F.FORMATS[fmt]["sections"] if k == key)


QUESTIONS = {
    "learning": [("Supervisor", "Which one thing from the training will you use first, and on which project?", "Learning counts when it changes work."),
                 ("Mentor", "What did you find hardest, and how did you get past it?", "Honesty about the difficult part."),
                 ("Supervisor", "When will we see the first result of it?", "A date makes the plan real.")],
    "weekly": [("Supervisor", "Which item slipped, and what is the new date?", "Plan check."),
               ("Supervisor", "What do you need from me this week?", "Issues need an ask."),
               ("Supervisor", "How will we know next week's main item is done?", "A measure for the plan.")],
    "minutes": [("Chair", "Does every action have an owner and a date?", "Minutes exist for the actions."),
                ("Attendee", "Is this decision what was agreed, word for word?", "Accuracy of the record.")],
    "probation": [(w, q, y) for w, q, y in deck_panel.QUESTIONS["defense"]],
}


def fix_instruction(result: dict, picks: list[int] | None = None) -> str:
    fx = result.get("fixes") or []
    if picks is not None:
        fx = [f for i, f in enumerate(fx) if i in set(picks)]
    lines = [f"- {'Section ' + str(f['slide']) if f.get('slide') else 'Whole document'}: {f['problem']} -> {f['fix']}" for f in fx]
    return ("Apply the review panel's fixes. Keep every figure traceable to the tables and files; where a fix asks for "
            "something the files lack, leave it out and list it in studio_gaps.\n" + "\n".join(lines)) if lines else ""
