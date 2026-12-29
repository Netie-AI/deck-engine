"""What each studio call sends: sized, trimmed to what the call needs, guarded, logged.

The writer used to get the whole skills pack (about 120k characters: every house pattern, every exemplar, the preset
catalog, the document rules) plus the full data and, in a repair, the whole deck again. This module builds the system text
from parts, picks only the house patterns and exemplars that match the storyline, keeps the field reference to the
blocks and layouts in use, and measures every call.

    parts = writer_system(opts, plan)        # system parts: director, fields, catalog, rules, exemplars, house, example, output
    parts += user parts from build           # brief, guides, budgets, data, storyline, binding
    parts, cuts = guard(parts, WRITER_TOKENS)  # over the target: cut the lowest priority parts first, say what went
    system, user = assemble(parts)
    record("write", parts, cuts)             # one line per call in LOG (and in DECK_STUDIO_PROMPT_LOG as JSON lines)

A part has a priority: the bigger the number, the sooner it is cut. Parts of priority 3 or less are never cut (the brief,
the storyline, the binding rules, the output rule, the repair lines). A part may carry a shorter form that is tried before the
part is dropped. The target is 40k tokens in for a writer call and 20k for a repair (the Ascend plaza models read 64k).
Tokens are estimated (no tokenizer here): 3.2 characters per token for Latin text and JSON, 1.2 tokens per Chinese character.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import skills

WRITER_TOKENS = int(os.environ.get("DECK_STUDIO_WRITER_TOKENS", "40000"))
REPAIR_TOKENS = int(os.environ.get("DECK_STUDIO_REPAIR_TOKENS", "20000"))
KEEP = 3                      # parts with a priority up to this are never cut
CJK = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")
LOG: list[dict] = []
PENDING: dict = {}


def est_tokens(text: str) -> int:
    t = str(text or "")
    c = len(CJK.findall(t))
    return round(c * 1.2 + (len(t) - c) / 3.2)


@dataclass
class Part:
    name: str
    text: str
    prio: int = 5
    group: str = "user"            # system | user
    short: str | None = None       # a smaller form tried before the part is dropped
    group_name: str = ""

    @property
    def tokens(self) -> int:
        return est_tokens(self.text)


def assemble(parts: list[Part]) -> tuple[str, str]:
    sys_ = "\n\n".join(p.text for p in parts if p.group == "system" and p.text)
    usr = "\n\n".join(p.text for p in parts if p.group == "user" and p.text)
    return sys_, usr


def total(parts: list[Part]) -> int:
    return sum(p.tokens for p in parts)


def guard(parts: list[Part], limit: int) -> tuple[list[Part], list[dict]]:
    """Cut the lowest priority parts (biggest number first, the biggest of a priority first) until the call fits `limit`
    tokens; a part with a shorter form is shortened before it is dropped. Returns the parts and what was cut."""
    parts = [Part(**{**p.__dict__}) for p in parts]
    cuts = []
    while total(parts) > limit:
        cand = [p for p in parts if p.prio > KEEP and p.text]
        if not cand:
            cuts.append({"part": "(nothing left to cut)", "over_by": total(parts) - limit})
            break
        p = max(cand, key=lambda q: (q.prio, q.tokens))
        before = p.tokens
        if p.short is not None and p.short != p.text:
            p.text, p.short = p.short, None
            cuts.append({"part": p.name, "action": "shortened", "from": before, "to": p.tokens})
        else:
            p.text = ""
            cuts.append({"part": p.name, "action": "dropped", "from": before, "to": 0})
    return [p for p in parts if p.text], cuts


def record(kind: str, parts: list[Part], cuts: list[dict] | None = None, system: str = "", user: str = "") -> dict:
    """One prompt-size line. With parts, the system and user text come from them."""
    if parts:
        system, user = assemble(parts)
    by: dict[str, int] = {}
    for p in parts:
        by[p.name] = by.get(p.name, 0) + p.tokens
    row = {"kind": kind, "system_chars": len(system), "user_chars": len(user), "tokens": est_tokens(system) + est_tokens(user),
           "parts": by, "cuts": cuts or [], "at": time.strftime("%H:%M:%S")}
    LOG.append(row)
    path = os.environ.get("DECK_STUDIO_PROMPT_LOG")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return row


def expect(kind: str, parts: list[Part], cuts: list[dict]) -> None:
    PENDING.clear()
    PENDING.update({"kind": kind, "parts": parts, "cuts": cuts})


def log_call(system: str, user) -> None:
    """Called by model.ask for every request: logs it with the parts a builder announced, else just its sizes."""
    u = user if isinstance(user, str) else json.dumps(user, ensure_ascii=False, default=str)
    if PENDING:
        record(PENDING["kind"], PENDING["parts"], PENDING["cuts"])
        PENDING.clear()
    else:
        record("other", [], None, system, u)


def flush_pending() -> None:
    """A fake or wrapped model.ask that never reached log_call: log what the builder announced."""
    if PENDING:
        record(PENDING["kind"], PENDING["parts"], PENDING["cuts"])
        PENDING.clear()


def table(rows: list[dict] | None = None) -> str:
    rows = LOG if rows is None else rows
    names = []
    for r in rows:
        for k in r["parts"]:
            if k not in names:
                names.append(k)
    lines = ["| # | Call | System chars | User chars | Est. tokens | Cut |", "|---|---|---|---|---|---|"]
    for n, r in enumerate(rows, 1):
        cut = "; ".join(f"{c['part']} {c.get('action', '')}" for c in r["cuts"]) or "-"
        lines.append(f"| {n} | {r['kind']} | {r['system_chars']:,} | {r['user_chars']:,} | {r['tokens']:,} | {cut} |")
    if names:
        lines += ["", "Tokens by part:", "", "| # | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        for n, r in enumerate(rows, 1):
            lines.append(f"| {n} | " + " | ".join(str(r["parts"].get(k, "")) or "" for k in names) + " |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- matching the storyline to patterns

STOP = set("the and for with from that this into over than then are was were has have not but you your our can will per a an of to in on by is it as at or".split())
KINDS = {                      # words of a slide (either language) that point at a kind of page
    "risk": ("risk", "risks", "mitigation", "风险", "隐患", "应对"),
    "decision": ("decision", "ask", "approve", "approval", "decide", "决策", "决定", "请求", "批准"),
    "roadmap": ("milestone", "roadmap", "plan", "phase", "timeline", "next", "里程碑", "计划", "分期", "下一步", "路线"),
    "compare": ("compare", "comparison", "option", "options", "versus", "vs", "alternative", "对比", "方案", "比较", "选项"),
    "before": ("before", "after", "baseline", "improve", "improvement", "改善", "前后", "提升"),
    "funnel": ("funnel", "conversion", "stage", "pipeline", "漏斗", "转化"),
    "waterfall": ("bridge", "waterfall", "driver", "drivers", "variance", "驱动", "桥", "差异"),
    "scatter": ("scatter", "correlation", "relationship", "outlier", "相关", "散点"),
    "architecture": ("architecture", "layer", "layers", "stack", "platform", "架构", "分层", "平台"),
    "status": ("status", "progress", "register", "tracker", "owner", "进展", "状态", "台账", "责任"),
    "kpi": ("kpi", "metric", "metrics", "revenue", "margin", "growth", "share", "指标", "收入", "增速", "占比"),
    "summary": ("summary", "overview", "answer", "tldr", "总结", "概述", "结论"),
    "team": ("role", "roles", "team", "owner", "responsibility", "角色", "团队", "分工"),
}
DEFAULT_HOUSE = ("tldr-banner-kpis-pillars", "icon-stats-plus-annotated-chart", "decision-ask-register")
PLAIN_LAYOUTS = {"cover", "section", "agenda", "statement", "quote", "closing", "hero_image"}


def tokens_of(text: str) -> set[str]:
    t = str(text or "").lower()
    out = {w for w in re.findall(r"[a-z]{3,}", t) if w not in STOP}
    ch = CJK.findall(t)
    out |= {a + b for a, b in zip(ch, ch[1:])}
    return out


def kinds_of(words: set[str]) -> set[str]:
    return {k for k, ws in KINDS.items() if any(w in words or any(w in x for x in words if len(x) > len(w)) for w in ws)}


def match(plan: dict | None, pages: list[dict], k: int = 3, skip: set | None = None) -> list[dict]:
    """The k patterns (house or exemplars) whose use and moves read like the storyline's content slides; each content slide
    takes the best pattern not yet taken. With nothing matching, the defaults."""
    rows = [s for s in (plan or {}).get("slides") or [] if (s.get("layout") or "auto") not in PLAIN_LAYOUTS]
    skip = skip or set()
    cand = [p for p in pages if p["id"] not in skip and (p.get("slide") or {}).get("layout") not in PLAIN_LAYOUTS]
    scored = []
    for s in rows:
        words = tokens_of(" ".join(str(s.get(x) or "") for x in ("kicker", "title", "message", "evidence", "layout")))
        want = kinds_of(words)
        for p in cand:
            ptxt = tokens_of(p["id"].replace("-", " ") + " " + str(p.get("pattern")) + " " + str(p.get("use_when")) + " " + " ".join(p.get("moves") or []))
            have = kinds_of(tokens_of(p["id"].replace("-", " ") + " " + str(p.get("pattern")) + " " + str(p.get("use_when"))))
            score = len(words & ptxt) + 3 * len(want & have)
            if s.get("layout") and s.get("layout") == (p.get("slide") or {}).get("layout"):
                score += 2
            if s.get("evidence") and any(b.get("type") in ("chart", "table") for b in (p.get("slide") or {}).get("blocks") or []):
                score += 1
            scored.append((score, p["id"]))
    best: dict[str, int] = {}
    for sc, pid in scored:
        best[pid] = max(best.get(pid, 0), sc)
    order = [pid for pid, sc in sorted(best.items(), key=lambda kv: (-kv[1], kv[0])) if sc > 0]
    picked = order[:k]
    for pid in DEFAULT_HOUSE:
        if len(picked) >= min(k, 2) or pid in picked:
            continue
        if any(p["id"] == pid for p in cand):
            picked.append(pid)
    by = {p["id"]: p for p in cand}
    return [by[i] for i in picked if i in by][:k]


# words that ask for a drawing of words: a flow, roles, a choice, causes, a structure, two sides, phases
DRAWN = ("workflow", "process", "swimlane", "responsib", "raci", "decision tree", "escalat", "org chart", "organisation", "root cause", "why ", " versus ",
         "roadmap", "phases", "流程", "分工", "职责", "判断", "升级", "组织", "原因", "根因", "对照", "二选一", "路线", "阶段", "分层", "体系")


def used_blocks(plan: dict | None) -> set[str]:
    """Block types the storyline is likely to use: every plain block, plus those its layouts and evidence name."""
    base = {"kpis", "cards", "chart", "table", "bullets", "text", "callout"}
    lays = {str(s.get("layout") or "auto") for s in (plan or {}).get("slides") or []}
    text = " ".join(str(s.get(x) or "") for s in (plan or {}).get("slides") or [] for x in ("title", "message", "layout")).lower()
    if lays & {"diagram_side", "strategy-house", "central-hub-radial", "layered-architecture-bands"} or "architecture" in text or "架构" in text:
        base.add("diagram")
    if lays & {"framework"} or any(w in text for w in DRAWN):
        base.add("diagram")
    if lays & {"photo_kpi_overlay", "hero_image", "circular-photo-crops", "photo-grid-numbered-tiles"}:
        base |= {"image", "image_cards"}
    if "timeline" in text or "milestone" in text or "里程碑" in text:
        base |= {"events", "timeline"}
    return base


# ---------------------------------------------------------------- the system parts

KEEP_SECTIONS = ("1.", "2.", "3.", "4.", "6.", "9.", "10.")      # director sections the writer needs; 5, 7, 8, 8b, 8c go
DOC_ONLY_FIELDS = {"presets", "layout_presets", "panels", "transition", "flow", "panel", "image", "image_cards", "diagram", "quote_block"}


def sections(text: str) -> dict[str, str]:
    parts = re.split(r"(?m)^(?=## )", text)
    out = {}
    for s in parts:
        m = re.match(r"## (\d+[a-z]?)\.", s)
        out[m.group(1) + "." if m else "head"] = s.strip()
    return out


def fields_text(fields: dict, blocks: set[str]) -> str:
    keep = {k: v for k, v in fields.items() if k not in DOC_ONLY_FIELDS or k in blocks}
    return "\n".join(f"- {k}: {v}" for k, v in keep.items())


def writer_system(opts: dict, plan: dict | None) -> list[Part]:
    """The system parts of a writer call, trimmed to this deck: its pack, its blocks, the patterns that match its storyline."""
    p = skills.pack("deck")
    dense = opts.get("density") in ("dense", "packed")
    sec = sections(p["director"])
    keep = [s for s in KEEP_SECTIONS if s in sec and (s != "6." or dense)]
    director = "\n\n".join([sec.get("head", "")] + [sec[s] for s in keep])
    blocks = used_blocks(plan)
    cat = p["catalog"]
    pack = opts.get("pack") or "consult"
    packs = [x for x in cat["packs"] if x["name"] == pack]
    others = ", ".join(x["name"] for x in cat["packs"] if x["name"] != pack)
    catalog = {k: v for k, v in cat.items() if k in ("layouts", "story_structures", "blocks", "charts", "diagrams")}
    if "diagram" not in blocks:
        catalog.pop("diagrams", None)
    lays = {str(s.get("layout") or "auto") for s in (plan or {}).get("slides") or []}
    lay = dict(catalog.get("layouts") or {})
    for g in ("content", "full"):    # a layout the storyline names, plus the plain ones
        if lay.get(g) and lays - {"auto"}:
            lay[g] = [x for x in lay[g] if x in lays or x in ("auto", "dashboard", "exhibits", "columns", "grid", "split", "stack", "cover", "section", "closing", "agenda", "statement")]
    catalog["layouts"] = lay
    pitch = "pitch" in str((plan or {}).get("story") or opts.get("story") or "").lower()                      # the pitch templates and their rules are for a pitch
    if not pitch and isinstance(catalog.get("story_structures"), list):
        catalog["story_structures"] = [{k: v for k, v in x.items() if k != "templates"} for x in catalog["story_structures"]]
    rules = "\n".join(f"- {r['rule']} ({r['severity']}): {r['fix']}" for r in p["rules"] if "docs" not in str(r["severity"]) and (pitch or not str(r["rule"]).startswith("pitch_")) and not str(r["rule"]).startswith(("docx", "font_fallback", "caption", "heading_skip")))
    parts = [
        Part("skills:director", director, 6, "system", short=sec.get("head", "") + "\n\n" + "\n\n".join(sec[s] for s in ("1.", "2.", "3.", "9.") if s in sec)),
        Part("skills:fields", "## Field reference\n" + fields_text(p["fields"], blocks), 3, "system"),
        Part("skills:packs", "## Packs\n" + "\n".join(f"- {x['name']}: {x['label']}" for x in packs) + (f"\nOther packs: {others}" if others else ""), 3, "system"),
        Part("skills:catalog", "## Catalog\n" + json.dumps(catalog, ensure_ascii=False), 5, "system"),
        Part("skills:rules", "## What the checker refuses, and the fix\n" + rules, 4, "system"),
        Part("skills:example", "## Example\n" + json.dumps(p["example"], ensure_ascii=False), 3, "system"),
        Part("skills:output", "## Output\n" + p["output"], 1, "system"),
    ]
    h, e = p.get("house"), p.get("exemplars")
    if h:
        mt = [x for x in h["pages"]]
        dealt = opts.get("_pages")
        pick = [] if dealt else match(plan, mt, 3)      # a dealt page plan carries its own examples (pages.plan_text)
        head = (f"## House library (pack {h['style'].get('pack', 'hw-report')}): the patterns that match this storyline\n{h['about']}\n\n"
                "Principles:\n" + "\n".join(f"- {x}" for x in h["principles"][:8])
                + ("\n\nEvery page passes:\n" + "\n".join(f"- {x}" for x in h["rules"][:8]) if h["rules"] else ""))
        pages = "\n".join(f"### {x['id']}\n{x['pattern']}\nUse when: {x['use_when']}\nMoves: {' '.join(x['moves'])}\n"
                          f"{json.dumps(x['slide'], ensure_ascii=False)}" for x in pick)
        short = head + "\n\n" + "\n".join(f"### {x['id']}\nUse when: {x['use_when']}\nBlocks: {skills._sketch(x['slide'])}" for x in pick)
        parts.append(Part("house", head + ("\n\n" + pages if pages else ""), 7, "system", short=short if pick else head))
    if opts.get("_pages"):
        from . import pages as page_plan
        parts.append(Part("page plan", page_plan.plan_text(opts["_pages"], plan, opts.get("_art")), 2, "system"))
    if e and dense:
        pick = match(plan, e["pages"], 1)
        if pick:
            x = pick[0]
            parts.append(Part("exemplars", f"## Packed-page exemplar\n{e['about']}\n\n### {x['id']}\n{x['pattern']}\nUse when: {x['use_when']}\n"
                                           f"Moves: {' '.join(x['moves'])}\n{json.dumps(x['slide'], ensure_ascii=False)}", 8, "system"))
    return parts


# ---------------------------------------------------------------- repairs by patch

SLIDE_REF = re.compile(r"slide (\d+)")
LINE = re.compile(r"^(fail|warn) slide (\d+) \((\w+)\)")
FIT_RULES = ("overflow", "shrunk", "min_font", "too_much", "squeezed_chart")
PATCH_RULE = ("Reply with one JSON object and nothing else, in this shape: {\"patch\": {\"<slide number>\": <slide spec> | [<slide spec>, ...]}, "
              "\"data\": {optional new derived datasets}}. Send only the slides that were listed as failing, each fully corrected; "
              "a list replaces that slide with those slides in order (use it to split a slide that holds too much). "
              "Slides you do not list stay exactly as they are. Keep bindings ({{...}}, \"data\" names) as they were.")


def failing_slides(lines: list[str], res: dict, n: int) -> list[int]:
    """The 0-based slides a repair has to touch: every slide a repair line names or the checker marked with a fail."""
    out = set()
    for ln in lines:
        for m in SLIDE_REF.finditer(ln[:60]):
            out.add(int(m.group(1)) - 1)
    for s in (res.get("report") or {}).get("slides") or []:
        if any(x.get("severity") == "fail" for x in s.get("issues") or []):
            out.add(s.get("i", 0))
    for u in res.get("untraced") or []:
        if isinstance(u.get("slide"), int):
            out.add(u["slide"])
    return sorted(i for i in out if 0 <= i < n)


def patchable(res: dict, spec: dict, lines: list[str], limit: int | None = None) -> tuple[list[int] | None, list[str]]:
    """(slides to patch, the repair lines for them). None when the repair is not slide by slide (data or spec errors, no slide
    named). When the failing slides together are more than a repair call can carry, the worst go first (a slide that does not
    fit before one that is merely thin) and the rest wait for the next round; their lines wait with them."""
    if res.get("stage") != "checked":
        return None, lines
    slides = spec.get("slides") or []
    idx = failing_slides(lines, res, len(slides))
    if not idx:
        return None, lines
    limit = int((limit or REPAIR_TOKENS) * 0.45)
    heat = {i: 0 for i in idx}
    for ln in lines:
        m = LINE.match(ln)
        if m and int(m.group(2)) - 1 in heat:
            heat[int(m.group(2)) - 1] += 10 if m.group(3) in FIT_RULES + ("fit_first", "budget") else 1
    order = sorted(idx, key=lambda i: (-heat[i], i))
    chosen, used = [], 0
    for i in order:
        t = est_tokens(json.dumps(slides[i], ensure_ascii=False))
        if chosen and used + t > limit:
            continue
        chosen.append(i)
        used += t
    chosen.sort()
    keep = set(chosen)
    out = []
    for ln in lines:
        m = LINE.match(ln)
        if m and int(m.group(2)) - 1 not in keep:
            continue
        out.append(ln)
    return chosen, out


def merge_patch(spec: dict, reply: dict, idx: list[int] | None = None) -> dict | None:
    """The previous spec with the model's patches put in; None when the reply is not a patch (a whole spec then replaces it)."""
    patch = reply.get("patch") if isinstance(reply, dict) else None
    if not isinstance(patch, dict):
        return None
    import copy
    out = copy.deepcopy(spec)
    slides = out.get("slides") or []
    edits = []
    for k, v in patch.items():
        m = re.search(r"\d+", str(k))
        if not m:
            continue
        i = int(m.group()) - 1
        if 0 <= i < len(slides):
            edits.append((i, v))
    for i, v in sorted(edits, key=lambda e: -e[0]):      # from the back, so a split does not move the later slides
        new = [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
        if new:
            slides[i:i + 1] = new
    out["slides"] = slides
    if isinstance(reply.get("data"), dict) and reply["data"]:
        out["data"] = {**(out.get("data") or {}), **reply["data"]}
    return out


def repair_system(opts: dict, spec: dict, idx: list[int], rules_hit: set[str]) -> list[Part]:
    """The system parts of a patch repair: the output rule, the field reference of the blocks on the failing slides, the
    rules that fired. Nothing else (no house library, no catalog of presets, no director)."""
    p = skills.pack("deck")
    used = {b.get("type") for i in idx for b in (spec["slides"][i].get("blocks") or []) if isinstance(b, dict)} | {"kpis", "cards", "chart", "table", "bullets", "text", "callout"}
    rules = "\n".join(f"- {r['rule']} ({r['severity']}): {r['fix']}" for r in p["rules"] if r["rule"] in rules_hit)
    return [
        Part("skills:output", "You repair a slide deck spec for the deck engine. Fix only what the checker found; keep the claims, the bindings and "
                              "every figure's source. " + PATCH_RULE, 1, "system"),
        Part("skills:fields", "## Field reference\n" + fields_text(p["fields"], used), 3, "system"),
        Part("skills:rules", "## The rules that fired, and the fix\n" + rules, 4, "system"),
    ]


def outline_system(opts: dict) -> list[Part]:
    """The system parts of the storyline call: the idea layer of the director, the layouts and the packs. No field reference,
    no house library: the outline names layouts and evidence, not blocks."""
    p = skills.pack("deck")
    sec = sections(p["director"])
    director = "\n\n".join([sec.get("head", "")] + [sec[x] for x in ("1.", "2.", "3.", "9.") if x in sec])
    lay = (p["catalog"].get("layouts") or {}).get("content") or []
    return [Part("skills:director", director, 3, "system"),
            Part("skills:catalog", "## Layouts\n" + ", ".join(lay[:20]) + "\nStory structures: " + json.dumps(p["catalog"].get("story_structures"), ensure_ascii=False)[:600], 4, "system")]
