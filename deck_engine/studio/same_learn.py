"""Same-mode memory: a run becomes a reusable project type or a style, grouped by topic.

Stores in the existing cases kinds, work memory and skillbook. Structure only: no sample
sentences, company names or logos. Project types and styles stay separate (`class`).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

from . import skillbook
from .cases import desk, share
from .cases import papers as P
from .work import memory as M

SLUG = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "of", "and", "or", "for", "to", "in", "on", "with", "de", "la", "the",
        "一份", "这个", "那个", "关于", "以及", "或者", "胶片", "文档", "报告", "the"}


def remember(store: Path, pid: str, run: dict, sample: dict, pages: list[dict] | None = None,
             struct: list[dict] | None = None, topic: str = "") -> dict:
    """After a same-mode run: a type, a style, a topic bucket, a skill, a memory line. Returns what was kept."""
    pages = pages or []
    struct = struct or []
    topic = topic_of(topic or sample.get("name") or run.get("request") or "deck")
    style = save_style(store, sample, struct, topic)
    kind = save_type(store, sample, pages, run, topic)
    skill = save_skill(store, kind)
    add_topic(store, topic, kind["id"], style["id"], pid, run)
    note = M.add(store, None, "how", f"照着「{kind['zh']}」做时用学会的页面和样子", "learned", "same")
    return {"type": _card(kind), "style": _card(style), "skill": skill.get("slug"), "topic": topic,
            "memory": note["id"] if note else None}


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
    """Structure only. Leak-gate of share.py; sample content never leaves."""
    k = P.kind(kid, store)
    old = _read(store / "cases" / "kinds" / kid / "old.json", {})
    clean, _gone = share.clean_kind(_exportable(k), old)
    bad = share.leaks(clean, old)
    if bad:
        raise ValueError(f"{k['zh']}: still holds {', '.join(bad[:5])}")
    rec = share.give(store, out, kinds=[kid], who=who)
    skill = skillbook.get(store, k["id"]) if _has_skill(store, k["id"]) else None
    if skill:
        rec["skill"] = skill["slug"]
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


def topic_of(text: str) -> str:
    """A slug from the words of the job. No fixed list of domains: any topic gets its own bucket."""
    words = [w for w in SLUG.findall(re.sub(r"[\u3400-\u9fff]+", lambda m: " " + m[0] + " ", (text or "").lower()))
             if w not in STOP and len(w) >= 2]
    cjk = re.findall(r"[\u3400-\u9fff]{2,8}", text or "")
    parts = (cjk[:2] and [_pinyin_slug(c) for c in cjk[:2]] or words[:3] or ["topic"])
    slug = re.sub(r"[^a-z0-9]+", "-", "-".join(parts)).strip("-")[:40]
    return slug or "topic"


# ------------------------------------------------------------------ write kinds

def save_type(store: Path, sample: dict, pages: list[dict], run: dict, topic: str) -> dict:
    name = f"learned-{topic}"[:40]
    kid = _new_id(store, _slug(name) or "type")
    ideas = _ideas(pages, sample)
    sources = _sources(ideas)
    k = skeleton(kid, name, "Learned page structure from a sample. No sample sentences.", topic, "type")
    k["pages"] = [{"id": x["id"], "section": x["zh"], "moment": "body", "zh": x["zh"], "en": x.get("en") or x["zh"],
                   "names": [x["zh"]], "needs": [], "tell": x.get("tell") or x["zh"]} for x in ideas]
    k["ideas"] = ideas
    k["sources"] = sources
    k["roles"] = _roles(ideas)
    k["detect"] = re.escape(name)[:80] or kid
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


def save_style(store: Path, sample: dict, struct: list[dict], topic: str) -> dict:
    pal = []
    for s in struct:
        pal.extend(s.get("palette") or [])
    hexes = [p["hex"] for p in pal[:8]]
    tag = hexes[0].lstrip("#")[:6].lower() if hexes else "plain"
    kid = _new_id(store, f"style-{tag}")
    existing = next((x for x in _store_kinds(store) if x.get("class") == "style" and x.get("style", {}).get("palette") == hexes[:5]), None)
    k = skeleton(kid, f"learned-look-{tag}"[:40], "visual style learned from a sample", topic, "style")
    k["style"] = {"palette": hexes[:8], "align": (struct[0].get("align") if struct else {}) or {}}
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
        # keep the kind id as the slug when free, else a new one
        try:
            return skillbook.save(store, k["id"], text)
        except Exception:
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
    """Page roles only: cover, chart, table, page. Sample sentences never become idea names."""
    names = {"cover": ("封面", "cover"), "chart": ("图表页", "chart page"), "table": ("表格页", "table page"), "page": ("内容页", "content page")}
    out = []
    for i, p in enumerate(pages or [], 1):
        role = p.get("role") or ("cover" if i == 1 else "chart" if p.get("charts") else "table" if p.get("tables") else "page")
        zh, en = names.get(role, names["page"])
        label = f"{zh}{i}"
        out.append({"id": f"p{i}", "zh": label, "en": f"{en} {i}", "tell": label})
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
            "why": f"papers for this page: {x['zh']}",
            "where": [
                {"tool": "person", "ask": f"Please provide documents for this page: {x['zh']}"},
                {"tool": "weknow", "ask": f"Please find reference documents for this page: {x['zh']}"},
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
    if s:
        return s[:32]
    cjk = "".join(re.findall(r"[\u3400-\u9fff]", t))[:8]
    return _pinyin_slug(cjk) if cjk else ""


def _pinyin_slug(t: str) -> str:
    """Keep CJK as a short hex tag so the id stays [a-z0-9-]."""
    return "t" + t.encode("utf-8").hex()[:10]


def _card(k: dict) -> dict:
    return {"id": k["id"], "zh": k.get("zh"), "class": k.get("class"), "topic": k.get("topic"), "pages": len(k.get("pages") or [])}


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
