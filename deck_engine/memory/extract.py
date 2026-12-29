"""Extract candidate memories, then add / update / delete. A model is optional; rules always run."""
from __future__ import annotations

import re

from .jsonutil import JsonError, loads, notes_of
from .secrets import blocked
from .store import Store
from .types import KIND_TO_TYPE, SCOPES, TYPES, clean_text

KEEP = re.compile(
    r"(?:^|[。；;\n，,])\s*(?:请)?(?:帮我)?(?:记住|记一下|记得|remember(?: that)?)[，,:： ]*([^。；;\n]{4,160})"
    r"|(?:^|[。；;\n])\s*((?:以后|今后|每次|所有(?:的)?(?:胶片|文档|报告)|always|from now on)[^。；;\n]{4,160})",
    re.I)
PREF = re.compile(r"(?:我(?:喜欢|习惯|偏好)|i (?:prefer|always|never)|不要|don't|do not)\s*([^。；;\n]{4,120})", re.I)
CORRECT = re.compile(r"(?:不对|错了|改成|应该是|that's wrong|should be)\s*[:：]?\s*([^。；;\n]{4,120})", re.I)

ASK = """You keep the memory of a work assistant. Read what the person said and note what will still be true next month.
Keep: who they are and how they want things made (preference, style, correction); project facts, people, words, open points.
Leave out: the task itself, one-file wishes, praise, moods, health, private money, keys, passwords, ID numbers, paper contents.
JSON only: {"notes":[{"op":"add|update|delete","type":"preference","scope":"user|project|session","text":"","subject":"","importance":0.6,"replaces":""}]}
At most 5 notes. None is a good answer. One sentence each."""


def by_rules(text: str, *, project: str = "", session: str = "") -> list[dict]:
    out = []
    for m in KEEP.finditer(text or ""):
        t = clean_text(m[1] or m[2] or "")
        if len(t) < 4 or blocked(t):
            continue
        wide = bool(re.search(r"以后|今后|每次|所有|always|from now on|我(?:是|叫|的)", m[0], re.I))
        scope = "user" if wide or not project else "project"
        typ = "preference" if scope == "user" else "fact"
        out.append({"op": "add", "type": typ, "scope": scope, "text": t, "subject": "", "importance": 0.8, "replaces": ""})
    for m in PREF.finditer(text or ""):
        t = clean_text(m.group(0))
        if len(t) >= 4 and not blocked(t):
            out.append({"op": "add", "type": "preference", "scope": "user", "text": t, "subject": "", "importance": 0.7, "replaces": ""})
    for m in CORRECT.finditer(text or ""):
        t = clean_text(m.group(0))
        if len(t) >= 4 and not blocked(t):
            scope = "project" if project else "user"
            out.append({"op": "add", "type": "correction", "scope": scope, "text": t, "subject": "", "importance": 0.75, "replaces": ""})
    # unique by text
    seen, uniq = set(), []
    for x in out:
        k = x["text"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return uniq[:5]


def _clean_note(x: dict, project: str, session: str) -> dict | None:
    text = clean_text(x.get("text") or "")
    if len(text) < 4 or blocked(text):
        return None
    op = str(x.get("op") or "add").lower()
    if op not in ("add", "update", "delete", "none"):
        op = "add"
    typ = str(x.get("type") or "").lower()
    if typ not in TYPES:
        typ = KIND_TO_TYPE.get(str(x.get("kind") or ""), "fact")
    scope = str(x.get("scope") or x.get("for") or "").lower()
    if scope in ("me", "user", ""):
        scope = "user" if (x.get("for") == "me" or not project or typ in ("preference", "style", "correction")) else "project"
    if scope not in SCOPES:
        scope = "project" if project else "user"
    if scope == "project" and not project:
        scope = "user"
    if scope == "session" and not session:
        scope = "project" if project else "user"
    try:
        imp = float(x.get("importance") if x.get("importance") is not None else 0.6)
    except (TypeError, ValueError):
        imp = 0.6
    return {"op": op, "type": typ, "scope": scope, "text": text, "subject": str(x.get("subject") or ""),
            "importance": imp, "replaces": str(x.get("replaces") or "")}


def by_model(text: str, ask, known: str, *, project: str = "", session: str = "") -> list[dict] | None:
    """Ask a model. None means the reply was unusable after one repair."""
    user = f"Known already:\n{known or 'nothing'}\n\nWhat the person said:\n{text[-6000:]}"
    last = ""
    for turn in range(2):
        try:
            raw = ask(ASK, user + last)
        except Exception:
            return None
        if isinstance(raw, dict):
            got = raw
        else:
            try:
                got = loads(str(raw))
            except JsonError:
                last = "\n\nYour last answer was not JSON. Reply with one JSON object {\"notes\":[...]} only."
                continue
        try:
            rows = notes_of(got)
        except JsonError:
            last = "\n\nJSON needs a notes list. Reply with {\"notes\":[...]} only."
            continue
        out = []
        for x in rows[:5]:
            n = _clean_note(x, project, session)
            if n:
                out.append(n)
        return out
    return None


def apply(store: Store, notes: list[dict], *, project: str = "", session: str = "",
          provenance: dict | None = None) -> list[dict]:
    kept = []
    prov = dict(provenance or {})
    for n in notes:
        scope, sid = n["scope"], ""
        if scope == "project":
            sid = project
        elif scope == "session":
            sid = session
        if n["op"] == "delete":
            target = n.get("replaces") or ""
            if target and store.forget(target):
                kept.append({"id": target, "op": "delete", "text": n["text"]})
            continue
        if n["op"] == "none":
            continue
        got = store.write(n["text"], typ=n["type"], scope=scope, scope_id=sid, subject=n.get("subject") or "",
                          importance=n.get("importance") or 0.6, provenance=prov, replace=n.get("replaces") or "")
        if got:
            kept.append({**got, "op": n["op"]})
    return kept


def extract(store: Store, text: str, *, ask=None, project: str = "", session: str = "",
            provenance: dict | None = None, papers: bool = False, papers_ok: bool = False) -> list[dict]:
    """Extract then apply. Model first when given; rules when the model is missing or JSON is bad.
    Paper text is sent to a model only when papers_ok (Ascend / intranet)."""
    notes = None
    use_model = bool(ask) and len((text or "").strip()) >= 12 and (papers_ok or not papers)
    if use_model:
        known = "\n".join(f"{r['id']} [{r['scope']}/{r['type']}] {r['text']}" for r in store.live()[:60])
        notes = by_model(text, ask, known, project=project, session=session)
    if notes is None:
        notes = by_rules(text, project=project, session=session)
    prov = dict(provenance or {"by": "learned"})
    if papers:
        prov["papers"] = True
        prov.setdefault("source", "papers")
    return apply(store, notes, project=project, session=session, provenance=prov)


def heard(store: Store, text: str, *, project: str = "", where: str = "") -> list[dict]:
    """What the person asks to keep in so many words. No model."""
    notes = by_rules(text, project=project)
    return apply(store, notes, project=project, provenance={"by": "said", "where": where[:80]})
