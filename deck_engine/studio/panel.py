"""The panel: a strict review of a finished deck, as the people in the room would give it.

For a probation defence the panel is the line manager (results and effectiveness: what came out of the
time spent), the mentor (growth: what was learned and what changed because of it) and HR (evidence,
behaviour, honesty about gaps). For other formats it is the decision makers the deck is for. The
panel reads every slide (text and picture), the speaker notes and the user's files, then returns a
score out of 100 with a verdict, a score per criterion, the questions it would ask with an answer
drawn from the files, and fixes per slide. The fixes can go straight back to the deck call.

Without a model key the same shape comes from rules: structure checks on the deck and a fixed bank
of panel questions. It is harsher than governance on purpose: governance asks "can this ship",
the panel asks "will this convince".
"""
from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path

from . import formats, jsonfix, model

CRITERIA = {
    "defense": [
        ("Results", "Outcomes with numbers, and what was the person's own part"),
        ("Effectiveness", "Output for the time spent: plans finished, priorities, where the time went"),
        ("Evidence", "Every claim backed by a figure, a date or a named file; nothing vague"),
        ("Growth", "What was learned, and what changed because of it (before and after)"),
        ("Honesty", "Gaps and misses owned, with cause and a fix already started"),
        ("Plan", "Next steps as actions with a measure and a date; a clear ask"),
        ("Story", "Answer first, claim titles that tell the story alone, fits the time slot"),
    ],
    "default": [
        ("Answer", "The answer or ask is clear by slide 2"),
        ("Evidence", "Every claim backed by data or a named source"),
        ("Logic", "Titles alone tell a story that holds together"),
        ("Relevance", "Every slide earns its place for this audience"),
        ("Action", "Ends on a decision or next step with owner and date"),
        ("Craft", "Readable, not crowded, not empty; charts fit the point"),
    ],
}

SYSTEM = """You are the review panel for a deck that is about to be presented. Be strict and specific, like a panel that
has seen a hundred of these and has twenty minutes. Kind in tone, hard in substance. You never praise vague effort;
you look for numbers, own contribution, effect of the time spent, and proof.

PANEL

Score each criterion 1 to 5 (5 = a panel would have no question about it) with one sentence why, quoting the slide.
"score" is 0 to 100 for the whole deck (weight evidence and results highest). "verdict" is one of: "pass",
"pass with conditions", "not yet". "questions": the 5 to 8 hardest questions the panel will ask, each with who asks it,
why (what on which slide triggers it), and a short strong answer drawn ONLY from the slides, notes and the user's files
(say "not in your files: prepare this" when the files cannot answer it). "fixes": the changes that would most raise
the score, each tied to a slide number (1-based; 0 for the whole deck), the problem and the exact fix (a better
title with its number, a missing chart, a cut). At most 10 fixes, highest value first. Write in the deck's language.
Reply with the JSON object only."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["score", "verdict", "summary", "criteria", "questions", "fixes"],
    "properties": {
        "score": {"type": "integer"},
        "verdict": {"type": "string", "enum": ["pass", "pass with conditions", "not yet"]},
        "summary": {"type": "string"},
        "criteria": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                "required": ["name", "score", "why"],
                                                "properties": {"name": {"type": "string"}, "score": {"type": "integer"},
                                                               "why": {"type": "string"}}}},
        "questions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                 "required": ["who", "question", "why", "answer"],
                                                 "properties": {"who": {"type": "string"}, "question": {"type": "string"},
                                                                "why": {"type": "string"}, "answer": {"type": "string"}}}},
        "fixes": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                             "required": ["slide", "problem", "fix"],
                                             "properties": {"slide": {"type": "integer"}, "problem": {"type": "string"},
                                                            "fix": {"type": "string"}}}},
    },
}

PEOPLE = {"defense": "the line manager, the mentor and an HR partner at a probation defence (or performance review)"}


def _panel_for(fmt: str | None) -> tuple[str, list[tuple[str, str]]]:
    f = formats.get(fmt) or {}
    who = PEOPLE.get(fmt or "", f"the decision makers this {f.get('label', 'deck').lower()} is for")
    return who, CRITERIA.get(fmt or "", CRITERIA["default"])


def system(fmt: str | None) -> str:
    who, crit = _panel_for(fmt)
    lines = "\n".join(f"- {n}: {d}" for n, d in crit)
    return SYSTEM.replace("PANEL", f"The panel is {who}. Criteria:\n{lines}")


def deck_text(spec: dict) -> str:
    """Every slide as text: title, message, block content with numbers, notes."""
    out = []
    for i, s in enumerate(spec.get("slides") or [], 1):
        parts = [f"### Slide {i} ({s.get('layout', 'auto')}): {s.get('title', '')}"]
        for k in ("kicker", "subtitle", "message", "text", "source"):
            if s.get(k):
                parts.append(f"{k}: {s[k]}")
        for b in s.get("blocks") or []:
            parts.append(f"- {b.get('type')}: " + _block_text(b))
        for k in ("items", "facts", "meta"):
            if s.get(k):
                parts.append(f"{k}: " + json.dumps(s[k], ensure_ascii=False)[:800])
        if s.get("notes"):
            parts.append(f"notes: {s['notes']}")
        out.append("\n".join(parts))
    return "\n\n".join(out)


def _block_text(b: dict) -> str:
    keep = {k: v for k, v in b.items() if k not in ("type", "style", "highlight", "decimals", "variant", "image")}
    return json.dumps(keep, ensure_ascii=False)[:1200]


def slide_images(slide_dir: Path, n: int = 12) -> list[dict]:
    from PIL import Image
    blocks = []
    files = sorted(slide_dir.glob("*.png"))[:n]
    for i, f in enumerate(files, 1):
        im = Image.open(f).convert("RGB")
        im = im.resize((960, round(im.height * 960 / im.width)), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, "JPEG", quality=78)
        blocks.append({"type": "text", "text": f"Slide {i} as rendered:"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                   "data": base64.standard_b64encode(b.getvalue()).decode()}})
    return blocks


def review(spec: dict, report: dict, fmt: str | None, files_text: str, slide_dir: Path | None, role: dict,
           brief: str = "", progress=None) -> tuple[dict, dict]:
    """(panel result, usage)."""
    if not model.available():
        return rules(spec, report, fmt), {"model": None}
    who, crit = _panel_for(fmt)
    ctx = [f"## What the deck is for\n{brief.strip() or '(not stated)'}",
           f"## Governance report\nscore {report.get('score')}, {report.get('fails', 0)} fail(s), {report.get('warns', 0)} warning(s)",
           f"## The deck\n{deck_text(spec)}"]
    if files_text.strip():
        ctx.append(f"## The user's files (masked)\n{files_text[:40_000]}")
    blocks = [{"type": "text", "text": "\n\n".join(ctx)}]
    if slide_dir and slide_dir.is_dir():
        blocks += slide_images(slide_dir)
    text, usage = model.ask(system(fmt), blocks, model=role["model"], effort=role["effort"], max_tokens=16000,
                            progress=progress, schema=SCHEMA)
    return normalise(jsonfix.json_from(text), crit, len(spec.get("slides") or [])), usage


def normalise(out: dict, crit: list[tuple[str, str]], n_slides: int) -> dict:
    def clip(x, a, b):
        try:
            return max(a, min(b, int(x)))
        except (TypeError, ValueError):
            return a
    names = {n.lower(): n for n, _ in crit}
    cr = []
    for c in out.get("criteria") or []:
        nm = names.get(str(c.get("name", "")).strip().lower(), str(c.get("name", "")).strip()[:40])
        if nm:
            cr.append({"name": nm, "score": clip(c.get("score"), 1, 5), "why": str(c.get("why") or "")[:400]})
    return {
        "score": clip(out.get("score"), 0, 100),
        "verdict": out.get("verdict") if out.get("verdict") in ("pass", "pass with conditions", "not yet") else "not yet",
        "summary": str(out.get("summary") or "")[:1200],
        "criteria": cr[:10],
        "questions": [{k: str(q.get(k) or "")[:900] for k in ("who", "question", "why", "answer")}
                      for q in out.get("questions") or [] if str(q.get("question") or "").strip()][:8],
        "fixes": [{"slide": clip(f.get("slide"), 0, n_slides), "problem": str(f.get("problem") or "")[:400],
                   "fix": str(f.get("fix") or "")[:600]} for f in out.get("fixes") or [] if str(f.get("fix") or "").strip()][:10],
        "by": "model",
    }


# ---------------------------------------------------------------- no model

NUM = re.compile(r"\d")
DATE = re.compile(r"\b(?:wk|week)\s*\d|\b\d{1,2}[-/]\d{1,2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b|\d+月|第\s*\d+\s*周|due|截止", re.I)
GAP = re.compile(r"gap|miss|fail|late|slip|lesson|improv|weak|不足|改进|教训|差距|延期|反思", re.I)
TIME = re.compile(r"time|hours|week|split|type of work|工时|时间|投入|周", re.I)
SPENT = re.compile(r"hours|time spent|time split|where the time|type of work|工时|时间分配|投入", re.I)


def _length(fmt: str | None) -> tuple[int, int] | None:
    from . import formats
    m = re.match(r"(\d+)\s*to\s*(\d+)", str((formats.get(fmt) or {}).get("slides") or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def rules(spec: dict, report: dict, fmt: str | None) -> dict:
    slides = spec.get("slides") or []
    content = [s for s in slides if s.get("layout") not in ("cover", "section", "agenda", "closing")]
    titled = [s for s in content if NUM.search(str(s.get("title", "")))]
    blob = [json.dumps(s, ensure_ascii=False) for s in slides]
    second = blob[1] if len(blob) > 1 else ""
    has_plan = any(DATE.search(b) and ("table" in b or "timeline" in b) for b in blob[len(blob) // 2:])
    has_gap = any(GAP.search(b) for b in blob)
    has_time = any('"chart"' in b and SPENT.search(b) for b in blob)    # a chart of hours or work by type
    sourced = sum(1 for s in content if s.get("source"))
    fails, warns = report.get("fails", 0), report.get("warns", 0)
    who, crit = _panel_for(fmt)
    share = len(titled) / max(len(content), 1)
    span = _length(fmt)
    short = bool(span and len(slides) < span[0])
    scores = {
        "Results": 4 if NUM.search(second) and share >= 0.6 else 3 if share >= 0.4 else 2,
        "Effectiveness": 4 if has_time else 2,
        "Evidence": 5 if share >= 0.8 and sourced >= len(content) * 0.8 else 3 if share >= 0.5 else 2,
        "Growth": 3 if has_gap else 2,
        "Honesty": 4 if has_gap else 1,
        "Plan": 4 if has_plan else 2,
        "Story": 2 if short else 4 if fails == 0 and NUM.search(second) else 3 if fails == 0 else 2,
        "Answer": 4 if NUM.search(second) else 2,
        "Logic": 4 if share >= 0.6 else 3,
        "Relevance": 3,
        "Action": 4 if has_plan else 2,
        "Craft": 5 if fails == 0 and warns <= 2 else 4 if fails == 0 else 2,
    }
    cr = [{"name": n, "score": scores.get(n, 3), "why": d} for n, d in crit]
    score = round(sum(c["score"] for c in cr) / (5 * len(cr)) * 100)
    fixes = []
    if share < 0.8:
        bad = [i + 1 for i, s in enumerate(slides) if s in content and s not in titled][:4]
        fixes.append({"slide": bad[0] if bad else 0, "problem": f"{len(content) - len(titled)} content slide(s) have no number in the title",
                      "fix": "Make each title a claim with its figure (\"Plans finished rose to 82%\", not \"Progress\")."})
    if fmt == "defense" and not has_time:
        fixes.append({"slide": 0, "problem": "No slide shows where the time went",
                      "fix": "Add a chart of work items or hours by type (learning, applying, sharing, admin) from the weekly reports, and say whether the split was right."})
    if not has_gap:
        fixes.append({"slide": 0, "problem": "No gap or miss is owned",
                      "fix": "Add a slide with 2 to 3 gaps: each with its cause and the fix already started."})
    if not has_plan:
        fixes.append({"slide": len(slides), "problem": "The plan has no measures or dates",
                      "fix": "End with a table of next actions: what, measure, due date; then the support you ask for."})
    if fails:
        fixes.append({"slide": 0, "problem": f"{fails} governance failure(s)", "fix": "Fix the problems the checker lists before presenting."})
    if short:
        fixes.insert(0, {"slide": 0, "problem": f"{len(slides)} slides; this format runs {span[0]} to {span[1]}",
                         "fix": "Cover every part the panel scores: results, where the time went, evidence, gaps owned, the plan and the ask."})
    bank = QUESTIONS.get(fmt or "", QUESTIONS["default"])
    qs = [{"who": w, "question": q, "why": y, "answer": "Prepare this from your files: Claude writes a suggested answer when a model key is set."}
          for w, q, y in bank]
    verdict = "pass" if score >= 80 and not fails else "pass with conditions" if score >= 60 else "not yet"
    if short and fmt == "defense" or (fmt == "defense" and (not has_gap or not has_plan)):
        verdict = "not yet"      # a defence panel does not pass a deck that skips a part it scores
    elif short and verdict == "pass":
        verdict = "pass with conditions"
    return {"score": score, "verdict": verdict,
            "summary": f"Rules review (no model key): {len(titled)} of {len(content)} content slides have a figure in the title; "
                       + ("a plan with dates is there" if has_plan else "no dated plan") + "; "
                       + ("gaps are owned." if has_gap else "no gap is owned."),
            "criteria": cr, "questions": qs, "fixes": fixes[:10], "by": "rules"}


QUESTIONS = {
    "defense": [
        ("Line manager", "What is the one result you are proudest of, in a number, and what was your own part in it?",
         "Panels separate team results from personal contribution."),
        ("Line manager", "Which planned items did you not finish, and why?", "Plan completion is the first effectiveness check."),
        ("Line manager", "Where did your time go, and would you split it the same way again?", "Time spent against output."),
        ("Mentor", "Name one thing you do differently now because of what you learned.", "Learning only counts when it changes work."),
        ("Mentor", "What is your weakest skill for this role today, and what are you doing about it?", "Honesty about gaps."),
        ("HR partner", "Give one example of feedback you received and what you changed after it.", "Behaviour and coachability."),
        ("Line manager", "What do you need from us in the next 90 days?", "A clear ask closes the review."),
    ],
    "default": [
        ("Decision maker", "What exactly do you want us to decide today?", "The ask must be explicit."),
        ("Decision maker", "Where does the key number come from, and how sure are you?", "Evidence and source."),
        ("Finance", "What does it cost, and when do we see the return?", "Cost and payback."),
        ("Sceptic", "What is the strongest argument against this?", "Risks and alternatives."),
        ("Decision maker", "Who owns the next step, and by when?", "Accountability."),
    ],
}


def fix_instruction(result: dict, picks: list[int] | None = None) -> str:
    """The panel's fixes as one change request for the deck call."""
    fx = result.get("fixes") or []
    if picks is not None:
        fx = [f for i, f in enumerate(fx) if i in set(picks)]
    lines = [f"- {'Slide ' + str(f['slide']) if f.get('slide') else 'Whole deck'}: {f['problem']} -> {f['fix']}" for f in fx]
    return ("Apply the review panel's fixes. Keep every figure traceable to the data and files; where a fix asks for a "
            "figure the data lacks, do not invent it, say so in the speaker notes.\n" + "\n".join(lines)) if lines else ""
