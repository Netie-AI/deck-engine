"""Private knowledge folder: glossary, review criteria, standards, guides, memory.jsonl.

Location: DECK_ENGINE_PRIVATE_KNOWLEDGE or <store>/knowledge/. Unknown terms: web search when
the provider can (look_up / web_research), else a question for the person. Saved unconfirmed
until they say so. Memory answers are reused on the next run of the same project_type and topic.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .catalog import store_root

SECRET = re.compile(
    r"(?:api[ _-]?key|token|password|passwd|secret)\s*(?:is|[:：=])\s*\S{4,}"
    r"|\bsk-[A-Za-z0-9_-]{8,}",
    re.I,
)
WORD = re.compile(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}")


def root(store: Path | None = None) -> Path:
    env = (os.environ.get("DECK_ENGINE_PRIVATE_KNOWLEDGE") or "").strip()
    if env:
        return Path(env).expanduser()
    return store_root(store) / "knowledge"


def _lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def glossary(store: Path | None = None) -> list[dict]:
    return [g for g in _lines(root(store) / "glossary.jsonl") if g.get("term")]


def add_term(store: Path | None, term: str, meaning: str = "", *, aliases: list | None = None,
             context: str = "", source: str = "", confirmed: bool = False) -> dict:
    row = {
        "term": str(term).strip()[:80],
        "aliases": [str(a).strip()[:80] for a in (aliases or []) if str(a).strip()][:12],
        "meaning": str(meaning).strip()[:400],
        "context": str(context).strip()[:200],
        "source": str(source).strip()[:120],
        "confirmed": bool(confirmed),
    }
    if not row["term"] or SECRET.search(json.dumps(row)):
        raise ValueError("term empty or looks like a secret")
    _append(root(store) / "glossary.jsonl", row)
    return row


def find_term(store: Path | None, word: str) -> dict | None:
    w = (word or "").strip().lower()
    if not w:
        return None
    for g in glossary(store):
        names = [g.get("term") or ""] + list(g.get("aliases") or [])
        if any(w == n.lower() or w in n.lower() or n.lower() in w for n in names if n):
            return g
    return None


def prompt_glossary(store: Path | None = None, limit: int = 40) -> str:
    rows = glossary(store)[:limit]
    if not rows:
        return ""
    lines = ["## Glossary (use these words; aliases mean the same thing)"]
    for g in rows:
        als = ", ".join(g.get("aliases") or [])
        flag = "" if g.get("confirmed") else " [unconfirmed]"
        lines.append(f"- {g['term']}" + (f" ({als})" if als else "") + f": {g.get('meaning') or ''}{flag}")
    return "\n".join(lines)


def _front(text: str) -> tuple[dict, str]:
    m = re.match(r"\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)(.*)\Z", text.replace("\r\n", "\n"), re.S)
    if not m:
        return {}, text
    meta = {}
    for ln in m.group(1).split("\n"):
        kv = re.match(r"([A-Za-z0-9_\-]+)\s*:\s*(.*)$", ln)
        if kv:
            meta[kv.group(1).lower()] = kv.group(2).strip().strip("\"'")
    return meta, m.group(2)


def criteria(store: Path | None, project_type: str = "", product: str = "") -> str:
    """Review criteria whose front matter matches project_type or product/topic keywords."""
    d = root(store) / "criteria"
    if not d.is_dir():
        return ""
    want = {w.lower() for w in WORD.findall(f"{project_type} {product}")}
    hits = []
    for f in sorted(d.glob("*.md")):
        meta, body = _front(f.read_text("utf-8", errors="replace"))
        keys = {w.lower() for w in WORD.findall(" ".join(str(meta.get(k) or "") for k in ("project_type", "applies_when")))}
        if not want or (meta.get("project_type", "").lower() == (project_type or "").lower()) or (keys & want):
            hits.append(body.strip())
    return "\n\n".join(hits[:4])


def standards(store: Path | None, kind: str = "deck") -> str:
    f = root(store) / "standards" / f"{kind}.md"
    return f.read_text("utf-8", errors="replace").strip() if f.is_file() else ""


def guides(store: Path | None = None) -> list[tuple[str, str]]:
    d = root(store) / "guides"
    if not d.is_dir():
        return []
    return [(f.stem, f.read_text("utf-8", errors="replace").strip()) for f in sorted(d.glob("*.md"))]


def memory_path(store: Path | None = None) -> Path:
    return root(store) / "memory.jsonl"


def remember(store: Path | None, project_type: str, topic: str, question: str, answer: str,
             source: str = "") -> dict | None:
    if SECRET.search(answer or "") or SECRET.search(question or ""):
        return None
    row = {
        "project_type": str(project_type or "")[:80],
        "topic": str(topic or "")[:120],
        "question": str(question or "")[:240],
        "answer": str(answer or "")[:400],
        "source": str(source or "")[:120],
        "at": int(time.time()),
    }
    if len(row["question"]) < 4 or len(row["answer"]) < 2:
        return None
    _append(memory_path(store), row)
    return row


def recall(store: Path | None, project_type: str = "", topic: str = "") -> list[dict]:
    """Same project_type and overlapping topic: later answers win for the same question."""
    pt, top = (project_type or "").lower(), set(WORD.findall((topic or "").lower()))
    last: dict[str, dict] = {}
    for row in _lines(memory_path(store)):
        if pt and (row.get("project_type") or "").lower() != pt:
            continue
        words = set(WORD.findall((row.get("topic") or "").lower()))
        if top and not (words & top) and (row.get("topic") or "").lower() != (topic or "").lower():
            continue
        q = (row.get("question") or "").strip().lower()
        if q:
            last[q] = row
    return list(last.values())


def lookup(store: Path | None, term: str, *, web: bool = False) -> dict:
    """Known glossary, else web when allowed, else a question. New terms are saved unconfirmed."""
    got = find_term(store, term)
    if got:
        return {"term": term, "meaning": got.get("meaning") or "", "source": "glossary",
                "confirmed": bool(got.get("confirmed")), "ask": ""}
    if web:
        from .. import look_up, web_research
        ok, why = web_research.can_search()
        if ok:
            try:
                hits = look_up.search(term)[:3]
            except Exception:
                hits = []
            meaning = "; ".join(h.get("about") or h.get("title") or "" for h in hits if isinstance(h, dict))[:400]
            if meaning:
                add_term(store, term, meaning, source="web", confirmed=False)
                return {"term": term, "meaning": meaning, "source": "web", "confirmed": False, "ask": ""}
            return {"term": term, "meaning": "", "source": "", "confirmed": False,
                    "ask": f"What does '{term}' mean in this project?"}
        return {"term": term, "meaning": "", "source": "", "confirmed": False,
                "ask": f"What does '{term}' mean in this project?", "why": why}
    return {"term": term, "meaning": "", "source": "", "confirmed": False,
            "ask": f"What does '{term}' mean in this project?"}


def prompt_text(store: Path | None, project_type: str = "", product: str = "", kind: str = "deck") -> str:
    parts = [prompt_glossary(store), criteria(store, project_type, product), standards(store, kind)]
    mem = recall(store, project_type, product)
    if mem:
        parts.append("## Remembered for this kind of work\n" + "\n".join(
            f"- {m['question']}: {m['answer']}" + (f" (source: {m['source']})" if m.get("source") else "")
            for m in mem[:12]))
    return "\n\n".join(p for p in parts if p).strip()


# ---- figures, tables, columns with no stated source

NEED_SRC = re.compile(r"source|origin|from where|where .* from|来源|出处|哪来|从哪", re.I)


def source_questions(brief: dict, recalled: list[dict] | None = None) -> list[dict]:
    """Ask where unsourced figures/tables/columns come from, or reuse a remembered answer."""
    recalled = recalled or []
    by_q = {(m.get("question") or "").strip().lower(): m for m in recalled}
    lang = brief.get("lang") or "en"
    zh = lang == "zh" or bool(re.search(r"[\u4e00-\u9fff]", str(brief.get("request") or brief.get("title") or "")))
    qs = []
    if zh:
        q = "数字、表格和列是从哪份材料来的？没有写来源的请补上，或把支撑文件放进来。"
        opts = ["已经在资料里，按文件名引用", "我补一份支撑材料", "先按资料里有的写，缺的先空着"]
    else:
        q = "Where do the figures, tables and columns come from? Name the supporting file, or upload it."
        opts = ["They are in the papers already; cite the file names", "I will add a supporting document",
                "Write from what is there; leave gaps blank"]
    known = by_q.get(q.lower())
    if known:
        qs.append({"q": q, "options": opts, "default": known.get("answer"), "from_memory": True})
    else:
        qs.append({"q": q, "options": opts})
    return qs
