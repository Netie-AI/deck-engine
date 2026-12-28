"""Same-mode memory: a run becomes a reusable project type or a style, grouped by topic.

Stores in the existing cases kinds, work memory and skillbook. Structure only: no sample
sentences, company names or logos. Project types and styles stay separate (`class`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
from pathlib import Path

from . import skillbook
from .cases import desk, share
from .cases import papers as P
from .work import memory as M

SLUG = re.compile(r"[a-z0-9]+")
CJK = re.compile(r"[\u3400-\u9fff]+")
STOP = {"the", "a", "an", "of", "and", "or", "for", "to", "in", "on", "with", "de", "la", "the",
        "一份", "这个", "那个", "关于", "以及", "或者", "胶片", "文档", "报告", "the"}


def remember(store: Path, pid: str, run: dict, sample: dict, pages: list[dict] | None = None,
             struct: list[dict] | None = None, topic: str = "", ask=None) -> dict:
    """After a same-mode run: a type, a style, a topic bucket, a skill, a memory line. Returns what was kept."""
    pages = pages or []
    struct = struct or []
    derived = derive(struct, pages, run.get("request") or "", ask)
    topic = topic or derived["topic"]
    style = save_style(store, sample, struct, topic, derived)
    kind = save_type(store, sample, pages, run, topic, derived)
    skill = save_skill(store, kind)
    add_topic(store, topic, kind["id"], style["id"], pid, run)
    note = M.add(store, None, "how", f"照着「{kind['zh']}」做时用学会的页面和样子", "learned", "same")
    return {"type": _card(kind), "style": _card(style), "skill": skill.get("slug"), "topic": topic,
            "memory": note["id"] if note else None}


def load_style(store: Path) -> dict | None:
    """A private house style from the user's store. Structure only: no sample words."""
    rows = [x for x in _store_kinds(store) if x.get("class") == "style" and isinstance(x.get("style"), dict)]
    if not rows:
        return None
    k = max(rows, key=lambda x: int(x.get("seen") or 0))
    st = k["style"]
    keep = ("palette", "type_scale", "density", "table", "diagram", "title", "align")
    return {q: st[q] for q in keep if q in st} or None


def kinds(store: Path, which: str = "") -> list[dict]:
    """Selectable types and styles, the way DTRB and probation defence already appear."""
    out = []
    for k in desk.kinds(store):
        full = P.kind(k["id"], store)
        row = {**k, "class": full.get("class") or "type", "topic": full.get("topic") or "",
               "origin": full.get("origin") or ("builtin" if k["id"] in ("dtrb", "defence") else "store"),
               "ideas": [x.get("zh") for x in full.get("ideas") or full.get("pages") or []][:12],
               "needs": [s.get("zh") for s in full.get("sources") or []][:12]}
        if which and row["class"] != which:
            continue
        out.append(row)
    return out


def needs_of(store: Path, kid: str, lang: str = "zh") -> dict:
    """What to fetch, and which ideas belong, when this type is chosen. Domain-free: taken from the sample's pages."""
    k = P.kind(kid, store)
    from .cases import needs as N
    reqs = N.build(k, {"fields": {}, "tables": {}, "lists": {}}, [])
    ideas = k.get("ideas") or [{"id": p.get("id"), "zh": p.get("zh"), "en": p.get("en") or p.get("zh")} for p in k.get("pages") or []]
    where = []
    for s in k.get("sources") or []:
        where.append({"id": s["id"], "zh": s.get("zh"), "en": s.get("en") or s.get("zh"), "why": s.get("why") or "",
                      "where": [{"tool": w.get("tool"), "name": N.TOOLS.get(w.get("tool"), w.get("tool")),
                                 "ask": w.get("ask") or w.get("prompt") or "", "search": w.get("search") or ""} for w in s.get("where") or []]})
    return {"id": k["id"], "zh": k["zh"], "en": k.get("en") or k["zh"], "class": k.get("class") or "type",
            "ideas": ideas, "sources": where, "requests": reqs, "pack": N.pack(k["zh"], reqs) if reqs else ""}


def export_kind(store: Path, kid: str, out: Path, who: str = "") -> dict:
    """Structure only. Leak-gate of share.py; sample content and file names never leave. SKILL.md is in the zip."""
    k = P.kind(kid, store)
    k = _safe_export_kind(k)
    old = _read(store / "cases" / "kinds" / kid / "old.json", {})
    clean, _gone = share.clean_kind(_exportable(k), old)
    bad = share.leaks(clean, old) + _name_leaks(clean)
    if bad:
        raise ValueError(f"{k['zh']}: still holds {', '.join(bad[:5])}")
    rec = share.give(store, out, kinds=[kid], who=who)
    text = skill_md(k)
    import zipfile
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"skills/{k['id']}/SKILL.md", text)
    rec["skill"] = k["id"]
    rec["class"] = k.get("class") or "type"
    return rec


def install_kind(store: Path, blob: bytes) -> dict:
    """A pack from a colleague: share.install (kinds) and skillbook.import (SKILL.md)."""
    from . import skillbook as SB
    kinds_got = {"installed": [], "refused": [], "kept_yours": []}
    try:
        kinds_got = share.install(store, blob)
    except ValueError:
        kinds_got = {"installed": [], "refused": [{"kind": "", "why": ["not a cases-pack"]}], "kept_yours": []}
    skills = {"installed": [], "dropped": []}
    try:
        skills = SB.import_zip(store, blob, "pack.zip")
    except SB.SkillError:
        pass
    return {"kinds": kinds_got, "skills": skills}


def topics(store: Path) -> list[dict]:
    root = store / "same" / "topics"
    if not root.is_dir():
        return []
    got = [_read(p, {}) for p in root.glob("*.json")]
    return sorted((g for g in got if g.get("slug")), key=lambda x: -(x.get("at") or 0))


FIRM = re.compile(r"(?i)\b(corp|ltd|inc|llc|gmbh|company|customer|huawei|jpmorgan)\b|有限|公司")


def topic_of(text: str) -> str:
    """A slug from the words of the job or the page titles. Never from an uploaded file name."""
    text = FIRM.sub(" ", text or "")
    words = [w for w in SLUG.findall(text.lower()) if w not in STOP and len(w) >= 2 and not FIRM.search(w)]
    cjk = "".join(CJK.findall(text))
    if not words:
        if cjk:
            return "zh-" + hashlib.sha1(cjk.encode("utf-8")).hexdigest()[:10]
        return "topic"
    slug = re.sub(r"[^a-z0-9]+", "-", "-".join(words[:3])).strip("-")[:40]
    return slug or "topic"


def derive(struct: list[dict], pages: list[dict], request: str = "", ask=None) -> dict:
    """Topic, readable name, per-page ideas and documents to fetch. Uses the LLM when `ask` is given."""
    titles = [t for t in _page_titles(struct, pages) if t and not re.fullmatch(r"page \d+", t, re.I)]
    if not titles:
        titles = _from_request(request) or ["封面"]
    blob = " ".join(x for x in [request, *titles] if x)
    got = {}
    if ask is not None:
        try:
            from . import jsonfix
            raw = ask(
                "From these slide titles and the request, name the topic, a short type name (zh and en), "
                "what idea each page covers, and which concrete documents to fetch. No file names, no company names. "
                'JSON only: {"topic":"slug","zh":"","en":"","ideas":[{"zh":"","en":"","tell":""}],'
                '"sources":[{"zh":"","en":"","ask":""}]}\n\n'
                f"Request: {request[:400]}\nPages:\n" + "\n".join(f"{i+1}. {t}" for i, t in enumerate(titles))
            )
            got = jsonfix.json_from(raw if isinstance(raw, str) else json.dumps(raw))
        except Exception:
            got = {}
    topic = topic_of(str(got.get("topic") or request or blob or "deck"))
    zh = _clean_label(got.get("zh") or (titles[0] if titles else request or "学会的类型"))
    en = _clean_label(got.get("en") or zh)
    ideas = []
    raw_ideas = got.get("ideas") if isinstance(got.get("ideas"), list) else []
    bits = _from_request(request)
    for i, title in enumerate(titles or ["封面"], 1):
        row = raw_ideas[i - 1] if i - 1 < len(raw_ideas) and isinstance(raw_ideas[i - 1], dict) else {}
        role = ("封面", "要点", "趋势", "行动", "证据", "附录")[i - 1] if i <= 6 else f"第{i}页"
        bit = bits[i - 1] if i - 1 < len(bits) else (request or title)
        fallback_zh = f"{role}: {bit}" if (request or bits) else title
        fallback_tell = ". ".join(p for p in (title, request) if p) or fallback_zh
        tell = row.get("tell") or fallback_tell
        ideas.append({"id": f"p{i}", "zh": _clean_label(row.get("zh") or fallback_zh)[:40],
                      "en": _clean_label(row.get("en") or row.get("zh") or fallback_zh)[:40],
                      "tell": _clean_label(tell)[:80]})
    sources = []
    raw_src = got.get("sources") if isinstance(got.get("sources"), list) else []
    if raw_src:
        for i, s in enumerate(raw_src[:12], 1):
            if not isinstance(s, dict):
                continue
            sources.append(_source_row(f"s{i}", _clean_label(s.get("zh") or s.get("en") or f"source {i}"),
                                       _clean_label(s.get("en") or s.get("zh") or ""),
                                       _clean_label(s.get("ask") or s.get("zh") or "")))
    sources = _dedupe_sources(sources)
    if not sources:
        if ideas:
            extra = f" ({request})" if request else ""
            sources = _dedupe_sources([
                _source_row(f"s{i}", x["zh"], x.get("en") or x["zh"],
                            f"Please provide the report, minutes or table that covers: {x['zh']}{extra}"[:120])
                for i, x in enumerate(ideas[:6], 1)])
        else:
            ask_line = (f"Please provide the reports, minutes or tables named in: {request}"
                        if request else "Please provide the report, minutes or table this type needs")
            sources = [_source_row("s1", "资料", "papers", ask_line[:120])]
    return {"topic": topic, "zh": zh[:40], "en": en[:40], "ideas": ideas, "sources": sources, "titles": titles}


def match_text(store: Path, text: str) -> dict | None:
    """The learned type or style named in the person's words (按「…」 or Using \"…\")."""
    m = re.search(r"(?:[按用][「\"“]|Using\s+[\"“'])(.+?)[」\"”']", text or "")
    want = (m.group(1) if m else "").strip().rstrip(",")
    if not want:
        return None
    for k in kinds(store):
        if want in (k.get("zh") or "", k.get("en") or "", k.get("id") or ""):
            return k
    return None


def apply_pick(store: Path, kid: str) -> dict:
    """What the next deck uses when this type or style is chosen."""
    k = P.kind(kid, store)
    return {"id": k["id"], "class": k.get("class") or "type", "zh": k.get("zh"), "topic": k.get("topic"),
            "guide": skill_md(k) if k.get("class") != "style" else "",
            "look": (k.get("style") or {}) if k.get("class") == "style" else {}}


# ------------------------------------------------------------------ write kinds

def save_type(store: Path, sample: dict, pages: list[dict], run: dict, topic: str,
              derived: dict | None = None) -> dict:
    derived = derived or derive([], pages, run.get("request") or "")
    name = derived.get("zh") or "学会的类型"
    kid = _new_id(store, _slug(name) or "learned-type")
    ideas = derived.get("ideas") or _ideas(pages, sample)
    sources = derived.get("sources") or _sources(ideas)
    k = skeleton(kid, name, "Learned page structure from a sample. No sample sentences.", topic, "type")
    k["en"] = (derived.get("en") or name)[:40]
    k["pages"] = [{"id": x["id"], "section": x["zh"], "moment": "body", "zh": x["zh"], "en": x.get("en") or x["zh"],
                   "names": [x["zh"]], "needs": [], "tell": x.get("tell") or x["zh"]} for x in ideas]
    k["ideas"] = ideas
    k["sources"] = sources
    k["roles"] = _roles(ideas)
    k["detect"] = re.escape((derived.get("en") or name)[:30]) or kid
    k["template"] = {"pages": [{"n": i + 1, "zh": p["zh"], "kind": "page", "section": p.get("section") or "",
                                 "use": "always", "fields": [], "tables": [], "pictures": 0, "attachments": 0,
                                 "words": 0, "guide": [], "in": 1, "of": 1} for i, p in enumerate(k["pages"])],
                     "homes": []}
    existing = _find_type(store, name, topic)
    if existing:
        kid = existing["id"]
        k["id"] = kid
        k["version"] = dt.datetime.now().strftime("%Y.%m.%d.%H%M%S")
        k["seen"] = int(existing.get("seen") or 1) + 1
        # later decks on the same topic add pages the first one did not have
        have = {P.norm(p["zh"]) for p in existing.get("pages") or []}
        for p in k["pages"]:
            if P.norm(p["zh"]) not in have:
                existing.setdefault("pages", []).append(p)
                existing.setdefault("ideas", []).append(next(x for x in ideas if x["id"] == p["id"]))
        k = {**existing, **{a: k[a] for a in ("sources", "roles", "template", "version", "seen", "topic") if a in k}}
    _write_kind(store, k)
    return k


def save_style(store: Path, sample: dict, struct: list[dict], topic: str, derived: dict | None = None) -> dict:
    pal = []
    for s in struct:
        pal.extend(s.get("palette") or [])
    hexes = [p["hex"] for p in pal[:8]]
    accent = _accent(hexes)
    bg = hexes[0] if hexes else "#FFFFFF"
    tag = _look_name(accent, bg)
    kid = _new_id(store, f"style-{_slug(tag) or 'look'}")
    existing = next((x for x in _store_kinds(store) if x.get("class") == "style" and (
        (x.get("style") or {}).get("palette") == hexes[:5] or x.get("zh") == tag[:40])), None)
    k = skeleton(kid, tag[:40], "visual style learned from a sample", topic, "style")
    k["en"] = tag[:40]
    sizes = [float(t.get("size") or 0) for s in struct for t in s.get("texts") or [] if t.get("size")]
    title_sz = max(sizes) if sizes else 28
    body_sz = sorted(sizes)[len(sizes) // 2] if sizes else 14
    ntxt = sum(len(s.get("texts") or []) for s in struct)
    density = "high" if ntxt / max(1, len(struct) or 1) > 12 else "low" if ntxt / max(1, len(struct) or 1) < 5 else "mid"
    k["style"] = {
        "palette": hexes[:8],
        "align": (struct[0].get("align") if struct else {}) or {},
        "type_scale": {"title": title_sz, "body": body_sz},
        "density": density,
        "title": {"size": title_sz, "place": "top"},
        "table": {"has_tables": any(s.get("tables") for s in struct)},
        "diagram": {"connectors": any(s.get("connectors") for s in struct)},
    }
    k["pages"] = []
    k["ideas"] = []
    k["sources"] = []
    if existing:
        k["id"] = existing["id"]
        k["seen"] = int(existing.get("seen") or 1) + 1
        k["version"] = dt.datetime.now().strftime("%Y.%m.%d.%H%M%S")
    _write_kind(store, k)
    return k


def save_skill(store: Path, k: dict) -> dict:
    """A SKILL.md the front page can pick, same shape as dtrb and probation."""
    text = skill_md(k)
    try:
        if _has_skill(store, k["id"]):
            return skillbook.save(store, k["id"], text)
        return skillbook.save(store, k["id"], text)
    except skillbook.SkillError:
        try:
            return skillbook.save(store, None, text)
        except skillbook.SkillError:
            return {}


def skill_md(k: dict) -> str:
    pages = k.get("ideas") or k.get("pages") or []
    src = k.get("sources") or []
    lines = [
        "---",
        f"name: {k.get('zh') or k['id']}",
        f"description: {k.get('note') or k.get('en') or k.get('zh') or k['id']}. Learned structure, no sample content.",
        f"triggers: {k['id'][:40]}, {(k.get('topic') or 'learned')[:40]}",
        "output: deck",
        "---",
        k.get("note") or k.get("zh") or k["id"],
        "",
        "## 页面",
    ]
    for i, p in enumerate(pages, 1):
        lines.append(f"{i}. {p.get('zh') or p.get('id')}: {p.get('tell') or p.get('zh') or ''}")
    if not pages:
        lines.append("1. 封面")
    lines += ["", "## 要准备的资料", "选这个类型时请准备："]
    for s in src:
        where = "；".join((w.get("ask") or w.get("search") or w.get("tool") or "") for w in s.get("where") or [])
        lines.append(f"- {s.get('zh')}: {s.get('why') or ''} {where}".strip())
    if not src:
        lines.append("- 和这个题目有关的报告、纪要、表格")
    lines += ["", "## 问题", "- 手上有哪些资料？缺的先补", "", "## 规则",
              "- 数字只能来自资料。", "- 页面顺序照技能里的列表。", "- 不要把样例里的旧内容抄进新文件。", ""]
    return "\n".join(lines)


def skeleton(kid: str, zh: str, note: str, topic: str, klass: str) -> dict:
    return {
        "id": kid, "zh": zh[:40], "en": zh[:40], "version": dt.datetime.now().strftime("%Y.%m.%d.%H%M%S"),
        "status": "draft", "note": (note or "Learned from a sample. Structure only.")[:400],
        "detect": kid, "class": klass, "topic": topic, "origin": "same", "seen": 1,
        "roles": {"other": {"zh": "其他", "en": "Other", "detect": "$^", "file": "$^"}},
        "fields": [], "tables": [], "lists": [], "pairs": [], "pages": [], "checks": [],
        "ideas": [], "sources": [], "template": {"pages": [], "homes": []},
    }


# ------------------------------------------------------------------ topic + helpers

def add_topic(store: Path, slug: str, type_id: str, style_id: str, pid: str, run: dict) -> dict:
    d = store / "same" / "topics"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{slug}.json"
    t = _read(p, {"slug": slug, "zh": slug, "at": time.time(), "types": [], "styles": [], "runs": []})
    if type_id not in t["types"]:
        t["types"].append(type_id)
    if style_id not in t["styles"]:
        t["styles"].append(style_id)
    t["runs"] = ([{"pid": pid, "at": run.get("at") or time.time(), "sample": run.get("sample"), "request": (run.get("request") or "")[:80]}]
                 + [x for x in t.get("runs") or [] if not (x.get("pid") == pid and x.get("sample") == run.get("sample"))])[:40]
    t["at"] = time.time()
    _write(p, t)
    return t


def _ideas(pages: list[dict], sample: dict) -> list[dict]:
    """What each page covers, from its title. Sample file names never become idea names."""
    out = []
    for i, p in enumerate(pages or [], 1):
        title = _clean_label(p.get("title") or p.get("zh") or p.get("tell") or "")
        if not title:
            role = p.get("role") or ("cover" if i == 1 else "chart" if p.get("charts") else "table" if p.get("tables") else "page")
            title = {"cover": "封面", "chart": "图表页", "table": "表格页"}.get(role, "内容页")
        out.append({"id": f"p{i}", "zh": title[:40], "en": title[:40], "tell": title[:80]})
    if not out:
        out = [{"id": "p1", "zh": "封面", "en": "cover", "tell": "cover"}]
    return out


def _sources(ideas: list[dict]) -> list[dict]:
    """One fetch item per idea. Tools are the generic ones in cases/needs.py. No domain list."""
    out = []
    for x in ideas:
        out.append({
            "id": x["id"], "zh": x["zh"], "en": x.get("en") or x["zh"], "pages": [x["id"]],
            "when": {"always": True}, "back": ["other"],
            "why": f"source for: {x['zh']}",
            "where": [
                {"tool": "person", "ask": f"Please provide the report, minutes or table that covers: {x['zh']}"},
                {"tool": "weknow", "ask": f"Please find the document that covers: {x['zh']}"},
            ],
            "match": re.escape(x["zh"])[:60],
        })
    return out


def _roles(ideas: list[dict]) -> dict:
    roles = {"other": {"zh": "其他", "en": "Other", "detect": "$^", "file": "$^"}}
    for x in ideas[:12]:
        slug = _slug(x["zh"]) or x["id"]
        if slug == "other" or slug in roles:
            continue
        word = re.escape(x["zh"])[:40] or slug
        roles[slug[:20]] = {"zh": x["zh"], "en": x.get("en") or x["zh"], "detect": word, "file": word}
    return roles


def _exportable(k: dict) -> dict:
    keep = {x: k[x] for x in (*share.KEYS, "sources", "ideas", "topic", "class", "style", "origin") if x in k}
    keep.setdefault("fields", [])
    keep.setdefault("tables", [])
    keep.setdefault("lists", [])
    keep.setdefault("pages", k.get("pages") or [])
    keep.setdefault("checks", [])
    keep.setdefault("roles", k.get("roles") or {"other": {"zh": "其他", "en": "Other", "detect": "$^", "file": "$^"}})
    keep.setdefault("template", k.get("template") or {"pages": [], "homes": []})
    return keep


def _write_kind(store: Path, k: dict) -> None:
    d = store / "cases" / "kinds" / k["id"]
    d.mkdir(parents=True, exist_ok=True)
    desk._write(d / "kind.json", k)
    if not (d / "old.json").is_file():
        desk._write(d / "old.json", {"names": [], "fields": {}})
    try:
        P._kind.cache_clear()
    except Exception:
        pass


def _store_kinds(store: Path) -> list[dict]:
    root = store / "cases" / "kinds"
    if not root.is_dir():
        return []
    out = []
    for f in list(root.glob("*.json")) + list(root.glob("*/kind.json")):
        k = _read(f, {})
        if k.get("id"):
            out.append(k)
    return out


def _find_type(store: Path, name: str, topic: str) -> dict | None:
    want = P.norm(name)
    for k in _store_kinds(store):
        if k.get("class") == "style" or k.get("origin") != "same":
            continue
        if P.norm(k.get("zh") or "") == want or (topic and k.get("topic") == topic):
            return k
    return None


def _new_id(store: Path, want: str) -> str:
    base = re.sub(r"[^a-z0-9-]+", "-", want.lower()).strip("-")[:36] or "learned"
    if not re.fullmatch(r"[a-z0-9-]{3,40}", base):
        base = "k-" + re.sub(r"[^a-z0-9]", "", base)[:20] or "learned"
    taken = {k["id"] for k in P.kinds(store)} | {k["id"] for k in _store_kinds(store)}
    slug, n = base, 1
    while slug in taken:
        n += 1
        slug = f"{base[:32]}-{n}"
    return slug


def _slug(t: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    return s[:32] if s else ""


def _card(k: dict) -> dict:
    return {"id": k["id"], "zh": k.get("zh"), "class": k.get("class"), "topic": k.get("topic"), "pages": len(k.get("pages") or [])}


def _from_request(request: str) -> list[str]:
    t = (request or "").strip()
    if not t:
        return []
    parts = [p.strip() for p in re.split(r"[。；;|\n]| and ", t) if len(p.strip()) >= 4]
    return [p[:40] for p in (parts or [t])][:8]


def _page_titles(struct: list[dict], pages: list[dict]) -> list[str]:
    out = []
    for i, s in enumerate(struct or []):
        texts = s.get("texts") or []
        top = max(texts, key=lambda t: float(t.get("size") or 0), default=None) if texts else None
        title = _clean_label((top or {}).get("text") or "")
        if not title and i < len(pages or []):
            title = _clean_label((pages[i] or {}).get("title") or "")
        out.append(title or f"page {i + 1}")
    if len(out) < len(pages or []):
        for i, p in enumerate((pages or [])[len(out):], len(out) + 1):
            out.append(_clean_label(p.get("title") or p.get("zh") or f"page {i}"))
    if not out:
        for i, p in enumerate(pages or [], 1):
            out.append(_clean_label(p.get("title") or p.get("zh") or f"page {i}"))
    return [t for t in out if t]


def _clean_label(t: str) -> str:
    t = FIRM.sub(" ", t or "")
    t = re.sub(r"[\r\n]+", " ", t)
    t = re.sub(r"\.(png|jpe?g|pdf|pptx|docx|xlsx)\b", " ", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -_")
    return t[:60]


def _source_row(sid: str, zh: str, en: str, ask: str) -> dict:
    return {
        "id": sid, "zh": zh[:40], "en": (en or zh)[:40], "pages": [sid],
        "when": {"always": True}, "back": ["other"],
        "why": f"source for: {zh}",
        "where": [{"tool": "person", "ask": ask[:120]}],
        "match": re.escape(zh)[:60],
    }


def _dedupe_sources(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for s in rows:
        k = tuple((w.get("ask") or "").strip().lower() for w in s.get("where") or [])
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


def _safe_export_kind(k: dict) -> dict:
    k = dict(k)
    k["zh"] = _clean_label(k.get("zh") or k.get("id") or "type")
    k["en"] = _clean_label(k.get("en") or k["zh"])
    k["topic"] = topic_of(k.get("topic") or k["zh"])
    k["detect"] = k.get("id") or "learned"
    return k


def _name_leaks(k: dict) -> list[str]:
    blob = json.dumps(k, ensure_ascii=False)
    out = []
    if FIRM.search(blob):
        out.append("company name")
    if re.search(r"\.(png|jpe?g|pdf|pptx)\b", blob, re.I):
        out.append("file name")
    return out


def _accent(hexes: list[str]) -> str:
    def rgb(h):
        h = (h or "").lstrip("#")
        try:
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except ValueError:
            return 31, 78, 121

    def chroma(h):
        r, g, b = rgb(h)
        return max(r, g, b) - min(r, g, b)

    rest = hexes[1:] or hexes
    return max(rest, key=chroma) if rest else "#1F4E79"


def _look_name(accent: str, bg: str = "") -> str:
    def rgb(h):
        h = (h or "").lstrip("#")
        try:
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except ValueError:
            return 31, 78, 121

    def lum(h):
        r, g, b = rgb(h)
        return (r * 299 + g * 587 + b * 114) / 1000

    def hue(h):
        r, g, b = rgb(h)
        if r > 160 and g > 80 and g < r - 20 and b < 90:
            return "橙色"
        if r > g + 20 and r > b + 20:
            return "红色"
        if r > 80 and b > 80 and abs(r - b) < 90 and g < min(r, b) - 10:
            return "紫色"
        if b > r + 10 and b >= g:
            return "蓝色"
        if g > r + 15 and g > b:
            return "绿色"
        if lum(h) < 50:
            return "深色"
        return "灰色"

    ground = "深色底" if lum(bg) < 80 else ("米色底" if lum(bg) < 210 else "浅底")
    return f"{ground}{hue(accent)}样子"


def _has_skill(store: Path, slug: str) -> bool:
    try:
        skillbook.get(store, slug)
        return True
    except (skillbook.SkillError, FileNotFoundError, ValueError):
        return False


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, o) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(json.dumps(o, ensure_ascii=False, indent=1), "utf-8")
    t.replace(p)
