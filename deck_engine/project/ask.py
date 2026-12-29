"""Cited answers from the ontology. A model may write the sentence; every figure must stand in a cited fact."""
from __future__ import annotations

import re

from .harness import ask_json
from .ontology import NUM, _tokens
from .shared_memory import retrieve as memory_retrieve

COUNT = re.compile(r"how many|几[个单条份]?|多少", re.I)
NO = re.compile(r"\bno\b|没有|无|不是", re.I)

ANSWER = """You answer from the numbered facts of one project. Use only those facts. Cite the fact ids you used.
If the papers do not say, say so. No figure that is not in a cited fact.
JSON only: {"answer": "", "src": ["F1"]}"""

SCHEMA = {"type": "object", "required": ["answer", "src"],
          "properties": {"answer": {"type": "string"}, "src": {"type": "array"}}}


def rank(facts: list[dict], query: str, limit: int = 8) -> list[dict]:
    q = _tokens(query)
    scored = []
    for f in facts:
        bag = _tokens(f["text"] + " " + (f.get("quote") or ""))
        n = len(q & bag)
        if n:
            scored.append((n, f))
    scored.sort(key=lambda x: -x[0])
    return [f for _, f in scored[:limit]] or facts[: min(limit, len(facts))]


def cites_of(facts: list[dict], ids: list[str]) -> list[dict]:
    by = {f["id"]: f for f in facts}
    out = []
    for i in ids:
        f = by.get(i)
        if f:
            out.append({"id": f["id"], "file": f.get("name") or "", "loc": f.get("loc") or "", "quote": f.get("quote") or f["text"]})
    return out


def used_of(cites: list[dict], memories: list[dict]) -> list[dict]:
    """What this answer used: paper lines with file and quote, then memory lines."""
    out = []
    for c in cites:
        text = f"{c.get('file') or ''} {c.get('loc') or ''}: {c.get('quote') or ''}".strip()
        out.append({"kind": "paper", "id": c.get("id") or "", "text": text,
                    "file": c.get("file") or "", "loc": c.get("loc") or "", "quote": c.get("quote") or ""})
    for r in memories:
        if r.get("text"):
            out.append({"kind": "memory", "id": r.get("id") or "", "text": r["text"],
                        "scope": r.get("scope") or "", "type": r.get("type") or ""})
    return out


OPEN = re.compile(r"\blater\b|pending|not yet|in progress|稍后|尚未|还没|未完成|migrat", re.I)
FAILED = re.compile(r"not passed|failed|未通过|没通过|不通过|未达标", re.I)
PASSED = re.compile(r"\bpassed\b|通过|达标", re.I)


def contradicts(claim: str, source: str) -> bool:
    """True when the claim flips the source line: later work called a fail, a pass called a fail, or the reverse."""
    c, s = claim or "", source or ""
    if OPEN.search(s) and FAILED.search(c) and not FAILED.search(s):
        return True
    if PASSED.search(s) and FAILED.search(c) and not FAILED.search(s):
        return True
    if FAILED.search(s) and PASSED.search(c) and not PASSED.search(s):
        return True
    return False


def figures_ok(answer: str, facts: list[dict]) -> bool:
    known = set()
    for f in facts:
        known |= set(NUM.findall(f["text"] + " " + (f.get("quote") or "")))
    for n in NUM.findall(answer):
        if n not in known and n.rstrip("%") not in {k.rstrip("%") for k in known}:
            return False
    return True


def rules_answer(query: str, hits: list[dict], lang: str = "en", facts: list[dict] | None = None) -> dict:
    pool = facts if facts is not None else hits
    if COUNT.search(query or ""):
        q = _tokens(query) - {"how", "many", "the", "and", "for"}
        matched = []
        for f in pool:
            bag = _tokens(f["text"] + " " + (f.get("quote") or ""))
            if q & bag and (not NO.search(query) or NO.search(f["text"] + " " + (f.get("quote") or ""))):
                matched.append(f)
        rows = [f for f in matched if "row " in str(f.get("loc") or "")]
        use = rows or matched
        if use:
            n = len(use)
            cites = cites_of(use, [f["id"] for f in use[:6]])
            lines = "; ".join(f["text"] for f in use[:4])
            text = (f"资料里有 {n} 条对得上：{lines}" if lang == "zh" else f"{n} lines in the papers match: {lines}")
            return {"answer": text, "src": [f["id"] for f in use[:6]], "cites": cites, "how": "rules"}
    if not hits:
        text = "这些资料里没有找到能回答的句子。" if lang == "zh" else "The papers in this project do not say that."
        return {"answer": text, "src": [], "cites": [], "how": "rules"}
    lines = [h["text"] for h in hits[:4]]
    cites = cites_of(hits, [h["id"] for h in hits[:4]])
    head = "根据项目资料：" if lang == "zh" else "From the project papers:"
    return {"answer": head + " " + " ".join(lines), "src": [h["id"] for h in hits[:4]], "cites": cites, "how": "rules"}


def answer(onto: dict, query: str, ask=None, project_id: str | None = None, lang: str = "en",
           store=None) -> dict:
    facts = list(onto.get("facts") or [])
    hits = rank(facts, query)
    remembered = memory_retrieve(store, query, project_id or "")
    mem = ("Remembered (follow it, never quote it as a source; for project):\n" + "\n".join(f"- {r['text']}" for r in remembered)) if remembered else ""

    def fallback():
        return rules_answer(query, hits, lang, facts)

    if not ask:
        got = fallback()
    else:
        blob = "\n".join(f"{f['id']} [{f.get('name')} | {f.get('loc')}] {f['text']} || {f.get('quote')}" for f in hits)
        extra = ("\nRemembered:\n" + mem) if mem else ""
        raw = ask_json(ask, ANSWER, f"Question: {query}\n\nFacts:\n{blob}{extra}", "answer", SCHEMA, fallback)
        if raw.get("how") == "rules" or "cites" in raw:
            got = raw if "cites" in raw else fallback()
        else:
            src = [s for s in (raw.get("src") or []) if any(f["id"] == s for f in facts)]
            if not src:
                src = [h["id"] for h in hits[:4]]
            text = str(raw.get("answer") or "").strip()
            used = [f for f in facts if f["id"] in src] or hits
            clash = any(contradicts(text, f.get("quote") or f.get("text") or "") for f in used)
            if not text or not src or not figures_ok(text, used) or clash:
                got = fallback()
                if clash:
                    got["flag"] = "contradicts"
            else:
                got = {"answer": text, "src": src, "cites": cites_of(facts, src), "how": "model"}
    got["cites"] = got.get("cites") or cites_of(facts, got.get("src") or [])
    got["used"] = used_of(got["cites"], remembered)
    if any(contradicts(got.get("answer") or "", c.get("quote") or "") for c in got["cites"]):
        got["flag"] = "contradicts"
    return got
