"""Tiny calls the shared files make. One import surface so other branches can merge against it."""
from __future__ import annotations

from pathlib import Path

from . import catalog, feedback, fit, ingest, knowledge, pack


def after_brief(store: Path, brief: dict, pdir: Path | None) -> dict:
    """Source questions for unnamed figures only, unknown terms, glossary for decks/docs/apps."""
    try:
        from . import variety
        variety.apply_to_brief(brief)
    except Exception:
        pass
    pt = str(brief.get("kind") or brief.get("project_type") or "")
    topic = str(brief.get("about") or brief.get("title") or "")
    recalled = knowledge.recall(store, pt, topic)
    if recalled:
        brief["memory"] = [{"q": m["question"], "a": m["answer"], "source": m.get("source") or ""} for m in recalled]
    qs = list(brief.get("questions") or [])
    have = {str(q.get("q") or "").strip().lower() for q in qs if isinstance(q, dict)}
    new = [q for q in knowledge.source_questions(brief, recalled, pdir) if str(q["q"]).strip().lower() not in have]
    brief["questions"] = [*new, *qs, *knowledge.term_questions(store, brief)][:3]      # where a figure comes from is asked first; three questions, never more
    extra = knowledge.prompt_text(store, pt, topic, brief.get("make") or "deck",
                                  request=str(brief.get("request") or topic), budget=4000)
    if extra:
        brief["knowledge"] = extra[:4000]
    return brief


def guide(store: Path, kind: str = "", make: str = "deck", request: str = "") -> str:
    mk = "doc" if make in ("doc", "sheet") else ("app" if make == "app" else "deck")
    return knowledge.prompt_text(store, kind, request or kind, mk, request=request or kind, budget=2000)


def after_answers(store: Path, brief: dict) -> None:
    """Store only answers to source questions, for the next run of this type and overlapping topic."""
    pt = str(brief.get("kind") or brief.get("project_type") or "")
    topic = str(brief.get("about") or brief.get("title") or "")
    for a in brief.get("answers") or []:
        if not isinstance(a, dict):
            continue
        q, ans = str(a.get("q") or a.get("question") or ""), str(a.get("a") or a.get("answer") or "")
        if q and ans and knowledge.is_source_answer(q):
            knowledge.remember(store, pt, topic, q, ans, str(a.get("source") or "said"))
        term = next((x.get("term") for x in (brief.get("questions") or [])
                     if isinstance(x, dict) and x.get("term") and x.get("q") == q), None)
        if term and ans and not knowledge.find_term(store, term):
            knowledge.add_term(store, term, ans, source="said", confirmed=False)


def after_kb_first(store: Path, result: dict, seed: int, lang: str) -> dict:
    """Record catalog picks on the report. Dress is the path that uses the pick."""
    try:
        cards = catalog.load(store)
        pages = result.get("pages") or []
        wants = [{"topic": p.get("title") or p.get("chapter") or "",
                  "role": catalog.role_of_page(p)}
                 for p in pages]
        picked = catalog.pick_pages(cards, wants, seed) if cards else []
        result.setdefault("report", {})
        result["report"]["catalog"] = {
            "seed": seed, "lang": lang,
            "picked": [c["ref"] if c else None for c in picked],
            "usable": sum(1 for c in cards if c.get("usable")),
            "n": len(cards),
        }
    except Exception:
        pass
    return result


def after_layout(spec: dict, report: dict, seed: int = 0) -> tuple[dict, dict]:
    try:
        from . import variety
        variety.annotate(spec, report)
    except Exception:
        pass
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


def after_upload(store: Path, filename: str, blob: bytes | None, mode: str = "reference") -> dict | None:
    if not blob:
        return None
    try:
        return ingest.ingest(store, filename, blob, mode=mode)
    except Exception:
        return None


def note_feedback(store: Path | None, pages, action: str, parent: str = "", child: str = "") -> None:
    try:
        feedback.note_pages(store, pages, action, parent=parent, child=child)
    except Exception:
        pass


def note_change(store: Path | None, pages, changed, action: str, parent: str = "", child: str = "") -> None:
    """changed pages go down; other pages of this run that kept their design go up."""
    changed = changed if isinstance(changed, list) else [changed]
    note_feedback(store, changed, action, parent=parent, child=child)
    def _ref(p):
        if not isinstance(p, dict):
            return ""
        return p.get("ref") or ((p.get("front") or {}).get("id") if isinstance(p.get("front"), dict) else "")

    refs = {_ref(p) for p in changed if _ref(p)}
    others = [p for p in (pages or []) if _ref(p) and _ref(p) not in refs]
    note_feedback(store, others, "keep", parent=parent, child=child)


def restore_design(out: dict, old: dict) -> dict:
    try:
        return pack.restore_chrome(out, old)
    except Exception:
        return out
