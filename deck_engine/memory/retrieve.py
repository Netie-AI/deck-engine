"""Retrieval by relevance (BM25, optional hashed vectors), recency and importance, inside a token budget."""
from __future__ import annotations

import math
import os
import re
from collections import Counter

from .store import Store
from .types import now

CJK = re.compile(r"[\u3400-\u9fff]")
WORD = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u9fff]")


def tokens(text: str) -> list[str]:
    return [t.lower() for t in WORD.findall(text or "")]


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> list[float]:
    if not docs:
        return []
    n = len(docs)
    df: Counter = Counter()
    for d in docs:
        df.update(set(d))
    avg = sum(len(d) for d in docs) / n or 1.0
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in set(query)}
    out = []
    for d in docs:
        tf = Counter(d)
        s, L = 0.0, len(d) or 1
        for t in query:
            if t not in tf:
                continue
            s += idf.get(t, 0) * (tf[t] * (k1 + 1)) / (tf[t] + k1 * (1 - b + b * L / avg))
        out.append(s)
    return out


def _vec(toks: list[str], dim: int = 64) -> list[float]:
    v = [0.0] * dim
    for t in toks:
        h = 2166136261
        for c in t.encode("utf-8"):
            h ^= c
            h = (h * 16777619) & 0xFFFFFFFF
        v[h % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm(xs: list[float]) -> list[float]:
    m = max(xs) if xs else 0.0
    return [x / m for x in xs] if m > 0 else [0.0] * len(xs)


def chars_of(budget: int) -> int:
    """Token budget to a character cap. CJK is about 1 token per char; Latin about 4 chars per token. Use 3."""
    return max(80, int(budget) * 3)


GENERIC_EDIT = re.compile(
    r"(?:page\s+\d+\s+edited by hand|.+\s+was edited by hand|.+\s+was thrown away)$", re.I)


def from_papers(row: dict) -> bool:
    p = row.get("provenance") or {}
    return bool(p.get("papers") or str(p.get("source") or "") in ("papers", "paper")
                or str(p.get("where") or "") in ("papers", "paper"))


def of_index(row: dict) -> bool:
    """A line the project index copied out of a paper (project/space.py), so that search finds it. It is the paper over again."""
    return (row.get("provenance") or {}).get("agent") == "project" and row.get("type") in ("fact", "style")


def generic_note(row: dict) -> bool:
    """A write-back that only says a page was touched, with none of the change."""
    if row.get("type") not in ("edit", "delete"):
        return False
    return bool(GENERIC_EDIT.search((row.get("text") or "").strip()))


def once_correction(row: dict) -> bool:
    """A correction kept for this file only: stored, not applied to the next file."""
    if row.get("type") != "correction":
        return False
    return (row.get("provenance") or {}).get("keep") != "always"


def always_rule(row: dict) -> bool:
    return row.get("type") == "correction" and (row.get("provenance") or {}).get("keep") == "always"


def retrieve(store: Store, query: str = "", *, scopes: list[tuple[str, str]] | None = None,
             types: list[str] | None = None, budget: int = 800, limit: int = 40,
             papers_ok: bool = False, index: bool = True) -> list[dict]:
    """Live memories ranked for this query. scopes is [(scope, scope_id), ...]; user is always included.
    index False: without the lines copied out of the papers, for a prompt that holds the papers themselves."""
    want = list(scopes or [("user", "")])
    if ("user", "") not in want:
        want.insert(0, ("user", ""))
    rows = []
    seen = set()
    for scope, sid in want:
        for r in store.live(scope=scope, scope_id=sid if scope != "user" else ""):
            if r["id"] in seen:
                continue
            if types and r["type"] not in types:
                continue
            if generic_note(r) or not index and of_index(r):
                continue
            if r.get("type") == "edit":
                continue
            if from_papers(r) and not papers_ok:
                continue
            if once_correction(r):
                continue
            if r.get("folded"):
                continue                      # formbank/taste/lessons stay in their own stores; they are not prompt lines
            seen.add(r["id"])
            rows.append(r)
    if not rows:
        return []
    q = tokens(query)
    docs = [tokens(r["text"] + " " + r["subject"] + " " + r["type"]) for r in rows]
    rel = _norm(bm25(q, docs) if q else [0.0] * len(rows))
    if os.environ.get("DECK_MEMORY_VECTORS", "1") != "0" and q:
        qv = _vec(q)
        vec = _norm([max(0.0, _cos(qv, _vec(d))) for d in docs])
        rel = [0.7 * a + 0.3 * b for a, b in zip(rel, vec)]
    t = now()
    rec = _norm([1.0 / (1.0 + max(0.0, t - float(r["updated"])) / 86400.0) for r in rows])
    imp = [float(r["importance"]) for r in rows]
    scored = []
    for i, r in enumerate(rows):
        # empty query: recency + importance only
        score = (0.55 * rel[i] + 0.25 * rec[i] + 0.20 * imp[i]) if q else (0.55 * rec[i] + 0.45 * imp[i])
        # said by the person beats a learned line of the same score
        if (r.get("provenance") or {}).get("by") == "said":
            score += 0.05
        if always_rule(r):
            score += 0.5
        scored.append((score, r))
    scored.sort(key=lambda x: (0 if always_rule(x[1]) else 1, -x[0]))
    cap, used, out = chars_of(budget), 0, []
    for score, r in scored[: max(limit, 1) * 3]:
        line = f"- [{r['scope']}/{r['type']}] {r['text']}"
        if used + len(line) > cap:
            continue
        out.append({**r, "score": round(score, 4)})
        used += len(line)
        if len(out) >= limit:
            break
    store.touch([r["id"] for r in out])
    return out


def prompt(store: Store, query: str = "", *, project: str = "", session: str = "",
           budget: int = 800, agent: str = "", papers_ok: bool = False) -> str:
    scopes = [("user", "")]
    if project:
        scopes.append(("project", project))
    if session:
        scopes.append(("session", session))
    rows = retrieve(store, query, scopes=scopes, budget=budget, papers_ok=papers_ok)
    if not rows:
        return ""
    head = "Remembered (follow it, never quote it as a source"
    if agent:
        head += f"; for {agent}"
    head += "):"
    lines = []
    for r in rows:
        rule = (r.get("provenance") or {}).get("rule") or r["text"]
        lines.append(f"- Always: {rule}" if always_rule(r) else f"- {r['text']}")
    return head + "\n" + "\n".join(lines)
