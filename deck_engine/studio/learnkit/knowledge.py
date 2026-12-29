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
SOURCE_Q = re.compile(r"where (do|does)|come from|supporting file|source|出处|来源|从哪|哪份材料", re.I)
STOP = {"the", "and", "for", "with", "from", "this", "that", "what", "where", "when", "deck", "page",
        "review", "report", "title", "north", "south", "east", "west", "capacity", "monthly",
        "数字", "表格", "材料", "来源", "文件", "项目", "本次", "关于"}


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


def prompt_glossary(store: Path | None = None, limit: int = 40, request: str = "") -> str:
    rows = glossary(store)
    hay = (request or "").lower()
    if hay:
        hit = []
        for g in rows:
            names = [g.get("term") or ""] + list(g.get("aliases") or [])
            if any(n and n.lower() in hay for n in names if n):
                hit.append(g)
        rows = hit
    rows = rows[:limit]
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
    """Typed criteria match project_type exactly. Shared words like 'review' do not pull in a neighbour."""
    d = root(store) / "criteria"
    if not d.is_dir():
        return ""
    pt_want = (project_type or "").strip().lower()
    prod = {w.lower() for w in WORD.findall(product or "")}
    hits = []
    for f in sorted(d.glob("*.md")):
        meta, body = _front(f.read_text("utf-8", errors="replace"))
        pt = (meta.get("project_type") or "").strip().lower()
        applies = {w.lower() for w in WORD.findall(str(meta.get("applies_when") or ""))}
        if pt_want:
            if pt == pt_want:
                hits.append(body.strip())
            elif not pt and prod and (applies & prod):
                hits.append(body.strip())
        elif not pt:
            hits.append(body.strip())
    return "\n\n".join(hits[:4])


def standards(store: Path | None, kind: str = "deck") -> str:
    f = root(store) / "standards" / f"{kind}.md"
    return f.read_text("utf-8", errors="replace").strip() if f.is_file() else ""


def guides(store: Path | None = None, project_type: str = "", kind: str = "") -> list[tuple[str, str]]:
    d = root(store) / "guides"
    if not d.is_dir():
        return []
    want = {w.lower() for w in WORD.findall(f"{project_type} {kind}")}
    out = []
    for f in sorted(d.glob("*.md")):
        raw = f.read_text("utf-8", errors="replace")
        meta, body = _front(raw)
        keys = {w.lower() for w in WORD.findall(f.stem + " " + " ".join(str(meta.get(k) or "") for k in ("project_type", "applies_when", "kind")))}
        pt = (meta.get("project_type") or "").lower()
        if want:
            if pt and pt != (project_type or "").lower() and not (keys & want):
                continue
        elif pt:
            continue
        if body.strip():
            out.append((f.stem, body.strip()))
    return out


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
    """Same project_type and overlapping topic (not exact match). Later answers win for one question."""
    from .catalog import _words
    pt, top = (project_type or "").lower(), _words(topic or "")
    last: dict[str, dict] = {}
    for row in _lines(memory_path(store)):
        if pt and (row.get("project_type") or "").lower() != pt:
            continue
        words = _words(row.get("topic") or "")
        if top and words and not (words & top) and (row.get("topic") or "").lower() != (topic or "").lower():
            continue
        if top and not words:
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


def prompt_text(store: Path | None, project_type: str = "", product: str = "", kind: str = "deck",
                request: str = "", budget: int = 0) -> str:
    """Each section keeps its own share of the budget so criteria and standards always arrive."""
    k = {"doc": "doc", "sheet": "doc", "app": "app", "poster": "deck"}.get(kind, kind or "deck")
    if k not in ("deck", "doc", "app"):
        k = "deck"
    hay = request or f"{project_type} {product}"
    gloss = prompt_glossary(store, request=hay)
    crit = criteria(store, project_type, product)
    std = standards(store, k) or standards(store, "deck")
    gds = "\n\n".join(f"## Guide: {name}\n{body[:1200]}" for name, body in guides(store, project_type, k)[:4] if body)
    mem = recall(store, project_type, product)
    remembered = ""
    if mem:
        remembered = "## Remembered for this kind of work\n" + "\n".join(
            f"- {m['question']}: {m['answer']}" + (f" (source: {m['source']})" if m.get("source") else "")
            for m in mem[:12])
    chunks = [
        (gloss, 0.22),
        (crit, 0.30),
        (std, 0.25),
        (gds, 0.16),
        (remembered, 0.07),
    ]
    cap = int(budget) if budget else 0
    if cap <= 0:
        return "\n\n".join(p for p, _ in chunks if p).strip()
    parts = []
    for text, share in chunks:
        if not text:
            continue
        n = max(120, int(cap * share))
        parts.append(text.strip()[:n])
    return "\n\n".join(parts).strip()


FIG_LABEL = re.compile(
    r"(?:Figure|Fig\.|Table|Chart|Exhibit|图|表)\s*[\dA-Z.]+(?:\s*[:：.\-]\s*[^\n,;]{2,48})?",
    re.I,
)
NAMED_FIG = re.compile(
    r"\b((?:[A-Z][A-Za-z]+(?:\s+[A-Z][a-z]+){0,3})\s+(?:Q[1-4]|FY\d{2,4}|20\d{2})(?:[^\n]{0,24}\d[\d.,]*\s*%?)?)",
)


MONTH = re.compile(r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*|Q[1-4]|FY)\s", re.I)


def _named_gaps(brief: dict) -> list[str]:
    """Figures, tables and columns that have a name and no source."""
    names = []
    for row in list(brief.get("figures") or []) + list(brief.get("tables") or []) + list(brief.get("columns") or []):
        if not isinstance(row, dict):
            continue
        if str(row.get("source") or "").strip():
            continue
        name = str(row.get("title") or row.get("name") or row.get("label") or row.get("column") or "").strip()
        if name:
            names.append(name[:80])
    return names[:8]


def harvest_names(brief: dict, pdir: Path | None = None) -> list[str]:
    """Figures and tables the request or the plan names and no paper holds. What stands in a paper has its source: that paper. A month is not a figure."""
    names = list(_named_gaps(brief))
    seen = {n.lower() for n in names}
    blob = " ".join(str(brief.get(k) or "") for k in ("request", "said", "about", "title", "need"))
    rows = []
    for key in ("plan", "pages"):
        raw = brief.get(key)
        if isinstance(raw, list):
            rows.extend(raw)
    for p in rows:
        if not isinstance(p, dict):
            continue
        blob += " " + " ".join(str(p.get(k) or "") for k in ("title", "claim", "message", "subtitle"))
        for f in (p.get("facts") or [])[:12]:
            blob += " " + (f if isinstance(f, str) else json.dumps(f, ensure_ascii=False)[:160])
    held = ""
    if pdir:
        files = Path(pdir) / "files"
        if files.is_dir():
            for f in list(files.glob("*.txt"))[:16]:
                try:
                    held += " " + re.sub(r"\s+", " ", f.read_text("utf-8", errors="replace")[:400_000]).lower()
                except OSError:
                    pass
    ranked = []
    for m in FIG_LABEL.findall(blob or ""):
        n = re.sub(r"\s+", " ", m).strip()[:80]
        if n and n.lower() not in seen:
            ranked.append(n)
            seen.add(n.lower())
    for m in NAMED_FIG.findall(blob or ""):
        n = re.sub(r"\s+", " ", m).strip()[:80]
        if n and n.lower() not in seen and n.lower() not in STOP:
            ranked.append(n)
            seen.add(n.lower())
    return [n for n in names + ranked if n.lower() not in held and not MONTH.match(n)][:5]


def is_source_answer(question: str) -> bool:
    return bool(SOURCE_Q.search(question or ""))


def source_questions(brief: dict, recalled: list[dict] | None = None,
                     pdir: Path | None = None) -> list[dict]:
    """Ask for the most important unsourced figures on the front page. Reuse memory when topics overlap."""
    recalled = recalled or []
    names = harvest_names(brief, pdir)
    if not names:
        return []
    by_q = {(m.get("question") or "").strip().lower(): m for m in recalled}
    lang = brief.get("lang") or "en"
    zh = lang == "zh" or bool(re.search(r"[\u4e00-\u9fff]", str(brief.get("request") or brief.get("title") or "")))
    listed = "、".join(names) if zh else ", ".join(names)
    if zh:
        q = f"{listed} 还没有来源。是从哪份材料来的？"
        opts = ["已经在资料里，按文件名引用", "我补一份支撑材料", "先空着"]
    else:
        q = f"Where does {listed} come from? Name the supporting file, or upload it."
        opts = ["They are in the papers already; cite the file names", "I will add a supporting document",
                "Leave these blank"]
    known = next((m for m in recalled if is_source_answer(m.get("question") or "")), by_q.get(q.lower()))
    if known:
        return [{"q": q, "options": opts, "default": known.get("answer"), "from_memory": True, "names": names}]
    return [{"q": q, "options": opts, "names": names}]


ABBR = re.compile(r"(?<![A-Za-z0-9-])(?:[A-Z][A-Za-z]{0,4}[A-Z][A-Za-z]?|[A-Z][A-Za-z]*-[A-Z0-9][A-Za-z0-9]*)(?![A-Za-z0-9-])")      # OTIF, Unit-Z
PLAIN = frozenset("PPT PPTX PDF KPI KPIS OKR AI IT HR CEO CTO CFO PO SOW BOQ SLA CRM ERP API SQL CSV XLSX DOCX WORD EXCEL OK USD EUR SGD CNY RMB MYR HKD QA FAQ VIP CT DC GPU CPU NPU LLM DTRB SRB UI UX PM B2B B2C TODO ASAP FYI EN ZH".split())


def term_questions(store: Path | None, brief: dict) -> list[dict]:
    """Unknown words in the request: one question each, skipped when the glossary already has them."""
    text = str(brief.get("request") or brief.get("said") or brief.get("title") or "")
    zh = (brief.get("lang") or "en") == "zh" or bool(re.search(r"[\u4e00-\u9fff]", text))
    out = []
    for w in dict.fromkeys(ABBR.findall(text)):                  # only a short form can be unknown: a run of Chinese characters is a sentence, not a term
        if w.lower() in STOP or w.upper() in PLAIN or find_term(store, w):
            continue
        out.append({"q": f"「{w}」指什么？" if zh else f"What does {w} stand for?", "term": w,
                    "options": ["是一个名字", "不用解释"] if zh else ["It is a name", "Leave it"]})
        break                                                    # one is enough: every question costs the person time
    return out
