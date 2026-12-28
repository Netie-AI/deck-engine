"""Tiny calls the shared files make. One import surface so other branches can merge against it."""
from __future__ import annotations

from pathlib import Path

from . import catalog, fit, knowledge, variety


def after_brief(store: Path, brief: dict, pdir: Path | None) -> dict:
    """Add source questions, glossary/criteria into the plan card. Never drops existing questions."""
    variety.apply_to_brief(brief)
    pt = str(brief.get("kind") or brief.get("project_type") or "")
    topic = str(brief.get("about") or brief.get("title") or "")
    recalled = knowledge.recall(store, pt, topic)
    if recalled:
        brief["memory"] = [{"q": m["question"], "a": m["answer"], "source": m.get("source") or ""} for m in recalled]
    qs = list(brief.get("questions") or [])
    have = {str(q.get("q") or "").strip().lower() for q in qs if isinstance(q, dict)}
    for q in knowledge.source_questions(brief, recalled):
        if str(q.get("q") or "").strip().lower() not in have:
            qs.append(q)
    brief["questions"] = qs[:5]
    extra = knowledge.prompt_text(store, pt, topic, brief.get("make") or "deck")
    if extra:
        brief["knowledge"] = extra[:4000]
    return brief


def guide(store: Path, kind: str = "") -> str:
    return knowledge.prompt_text(store, kind, kind, "deck")[:2000]


def after_answers(store: Path, brief: dict) -> None:
    """Keep source answers for the next run of this project type and topic."""
    pt = str(brief.get("kind") or brief.get("project_type") or "")
    topic = str(brief.get("about") or brief.get("title") or "")
    for a in brief.get("answers") or []:
        if not isinstance(a, dict):
            continue
        q, ans = str(a.get("q") or a.get("question") or ""), str(a.get("a") or a.get("answer") or "")
        if q and ans:
            knowledge.remember(store, pt, topic, q, ans, str(a.get("source") or "said"))


def after_kb_first(store: Path, result: dict, seed: int, lang: str) -> dict:
    """Record catalog picks on the report. Does not replace hand.dress."""
    cards = catalog.load(store)
    pages = result.get("pages") or []
    wants = [{"topic": p.get("title") or p.get("chapter") or "", "role": catalog.role_of(str(p.get("shows") or p.get("k") or ""))}
             for p in pages]
    picked = catalog.pick_pages(cards, wants, seed) if cards else []
    result.setdefault("report", {})
    result["report"]["catalog"] = {
        "seed": seed, "lang": lang,
        "picked": [c["ref"] if c else None for c in picked],
        "usable": sum(1 for c in cards if c.get("usable")),
        "n": len(cards),
    }
    return result


def after_layout(spec: dict, report: dict, seed: int = 0) -> tuple[dict, dict]:
    variety.annotate(spec, report)
    fit.apply(spec, report)
    st = spec.setdefault("style", {})
    st.setdefault("seed", seed)
    return spec, report


def after_outline(slots: list[dict]) -> list[dict]:
    """Keep original wording on each sample slot as context. Never delete it here."""
    for s in slots:
        if not isinstance(s, dict):
            continue
        was = s.get("was")
        if isinstance(was, list):
            original = " ".join(str(x) for x in was)
        else:
            original = str(was or "")
        if original and not s.get("original"):
            s["original"] = original[:300]
        s.setdefault("hint", "advisory: what data could go in this slot")
        s.setdefault("pattern_confirmed", False)
    return slots
