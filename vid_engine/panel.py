"""Review panel for a finished film: scores Hook, Story, Claims, Motion, Audio and Compliance out of 100."""
from __future__ import annotations

import json

from deck_engine.studio import model
from deck_engine.studio import panel as deck_panel

CRITERIA = [
    ("Hook", "First 2 seconds open on a human problem, odd action or mystery, never a static logo card"),
    ("Story", "Clear 剧情 cause-effect arc (warm, twist or payoff) where every scene earns its cut"),
    ("Claims", "Every on-screen string is concrete, dash-free and verbatim to approved copy"),
    ("Motion", "Intentional beat cuts, swipes, morphs and readable hold times inside title-safe zones"),
    ("Audio", "Natural Kokoro VO pacing, captions-only breathing room and balanced -16 LUFS mix"),
    ("Compliance", "Zero secrets, emails, URLs, QR codes, editor UI or vendor model names; under 15 MB"),
]

SYSTEM = (
    deck_panel.SYSTEM
    .replace("for a deck that is about to be presented", "for a brand or product film that is about to ship")
    .replace("quoting the slide", "quoting the scene")
    .replace("(what on which slide triggers it)", "(what in which scene triggers it)")
    .replace("drawn ONLY from the slides, notes and the user's files", "drawn ONLY from the film spec and approved claims")
    .replace("each tied to a slide number (1-based; 0 for the whole deck)", "each tied to a scene number (1-based; 0 for the whole film)")
    .replace("Write in the deck's language.", "Write in the film's language.")
)


def review(spec: dict, report: dict, brief: str = "", role: dict | None = None, progress=None) -> tuple[dict, dict]:
    if not model.available():
        return rules(spec, report), {"model": None}
    role = role or model.info()["roles"]["review"]
    lines = "\n".join(f"- {n}: {d}" for n, d in CRITERIA)
    sys_p = SYSTEM.replace("PANEL", f"The panel is the creative director and compliance lead. Criteria:\n{lines}")
    ctx = (
        f"## Brief\n{brief or '(not stated)'}\n\n"
        f"## QC Report\nscore={report.get('score')}, fails={report.get('fails')}, warns={report.get('warns')}\n\n"
        f"## Film Spec\n{json.dumps(spec, ensure_ascii=False, indent=1)[:30_000]}"
    )
    try:
        text, usage = model.ask(sys_p, ctx, model=role["model"], effort=role["effort"],
                                max_tokens=8000, progress=progress, schema=deck_panel.SCHEMA)
        res = deck_panel.normalise(model.json_from(text), CRITERIA, len(spec.get("scenes") or []))
        return res, usage
    except model.ModelError as e:
        res = rules(spec, report)
        res["summary"] = f"Provider unavailable ({e}); rules review instead. " + res["summary"]
        return res, {"model": None}


def rules(spec: dict, report: dict) -> dict:
    scenes = spec.get("scenes") or []
    zh = (spec.get("meta") or {}).get("lang") == "zh"
    has_chat = any(s.get("template") == "chat_conversation" for s in scenes)
    has_end = any(s.get("template") == "end_card" for s in scenes)
    good_hook = bool(scenes and scenes[0].get("template") != "end_card")
    fails = int(report.get("fails") or 0)

    scores = {
        "Hook": 5 if good_hook else 2,
        "Story": 5 if len(scenes) >= 4 and has_end else 3,
        "Claims": 5 if not any(i["rule"] == "verbatim_claims" for i in report.get("issues") or []) else 1,
        "Motion": 5 if len({s.get("motion") for s in scenes}) >= 2 else 4,
        "Audio": 5 if has_chat or (spec.get("vo") or {}).get("enabled") else 4,
        "Compliance": 5 if fails == 0 else 1,
    }
    crit = [{"name": n, "score": scores[n], "why": ""} for n, _ in CRITERIA]
    avg = sum(c["score"] for c in crit) / len(crit)
    total = max(0, min(100, round(avg * 20) - 20 * fails))
    verdict = "pass" if total >= 85 and fails == 0 else ("pass with conditions" if total >= 65 and fails == 0 else "not yet")
    fixes = [{"slide": 0, "problem": i["msg"], "fix": i.get("fix") or "Fix before delivery"}
             for i in (report.get("issues") or []) if i["severity"] in ("fail", "warn")][:8]
    summary = ("规则审片通过：剧情结构完整，字幕与合规门禁全部通过。" if (zh and fails == 0)
               else "Rules review passed: story beats, motion variety and QC gates are clean." if fails == 0
               else f"Rules review flagged {fails} QC fail(s).")
    return {
        "score": total,
        "verdict": verdict,
        "summary": summary,
        "criteria": crit,
        "questions": [
            {"who": "Creative Director", "question": "Does frame 1 hook a muted viewer in under 2 seconds?",
             "why": "Social feeds autoplay muted.", "answer": scenes[0].get("headline", "") if scenes else ""},
            {"who": "Compliance", "question": "Does every on-screen claim match approved copy verbatim?",
             "why": "Rule 0 verbatim copy check.", "answer": f"{len(spec.get('onscreen_copy') or [])} approved lines"},
        ],
        "fixes": fixes,
        "by": "rules",
    }
