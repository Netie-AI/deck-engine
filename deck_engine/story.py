"""Idea-layer governance: is this a correct deck, not only a tidy one?

evidence          every number a slide title claims must be visible in that slide's own data
storyline         the titles alone tell the story (ghost deck), checked against the chosen story
                  structure (`pyramid` / `action-title`, `strategic-narrative` (Raskin's 5 steps),
                  or `classic-pitch` (Sequoia / YC, with named pitch templates)), orthogonal to the
                  visual preset.
"""
from __future__ import annotations

import re

from . import pitch as PITCH
from .util import plain

# ASCII lookbehind: in Python `\w` also matches CJK, so `升至99%` used to hide its 99 from the evidence rule.
NUM = re.compile(r"(?<![A-Za-z0-9_.])[-+−]?\d[\d,]*(?:\.\d+)?")
CONTENT = {
    "auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework", "diagram_side",
    "columns", "grid", "split", "stack", "panels",
    "icon_grid", "kpi_icons", "process_icons", "chart_callout", "bento", "photo_kpi_overlay",
    "strategy-house", "3d-podium-platform-stack", "four-column-pillars", "central-hub-radial",
    "kpi-tile-band-rings", "vs-comparison", "twin-tower",
    "sky-banner-content-panel", "full-bleed-photo-gold-numbers", "photo-grid-numbered-tiles",
    "circular-photo-crops", "sliced-photo-strips",
}
ASK_WORDS = ("decision", "decide", "approve", "next step", "ask", "recommend", "we propose", "action",
             "pilot", "partner", "call", "quote", "contact", "start",
             "决策", "审批", "建议", "下一步", "请", "行动", "落实", "合作", "试点")

STORY_STRUCTURES: dict[str, dict] = {
    "pyramid": {
        "name": "pyramid",
        "aliases": ["action-title", "minto", "scqa"],
        "label": "Pyramid / Action-title (Minto SCQA: answer first, grouped evidence, decision close)",
        "beats": ["answer", "context", "evidence", "ask"],
    },
    "strategic-narrative": {
        "name": "strategic-narrative",
        "aliases": ["raskin", "narrative-sales"],
        "label": "Strategic narrative (Andy Raskin's 5 steps: change, winners/losers, promised land, magic gifts, evidence + ask)",
        "beats": ["change", "stakes", "promised_land", "magic_gifts", "evidence", "ask"],
    },
    "classic-pitch": {
        "name": "classic-pitch",
        "aliases": ["yc", "sequoia", "startup-pitch"],
        "label": "Classic pitch (purpose, problem, solution, product, traction/results, team, ask; templates add market, model, competition, financials)",
        "beats": ["purpose", "problem", "solution", "product", "market", "model", "traction", "competition", "team", "financials", "ask"],
    },
}

_STORY_ALIAS = {a: k for k, v in STORY_STRUCTURES.items() for a in [k, *v["aliases"]]}
_STORY_ALIAS.update(PITCH.aliases())


def resolve_story(name: str | None) -> str:
    if not name or not isinstance(name, str):
        return "pyramid"
    return _STORY_ALIAS.get(name.strip().lower(), "pyramid")


def list_stories() -> list[dict]:
    out = []
    for v in STORY_STRUCTURES.values():
        row = {"name": v["name"], "aliases": v["aliases"], "label": v["label"], "beats": v["beats"]}
        if v["name"] == "classic-pitch":
            row["templates"] = PITCH.list_templates()
        out.append(row)
    return out


def _nums(text) -> list[float]:
    out = []
    for m in NUM.finditer(plain(text).replace("−", "-")):
        s = m.group(0).replace(",", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


# Block and item titles are shown on the slide (funnel levels, house rows, card heads), so they count.
def _walk(obj, skip=("subtitle", "kicker", "notes", "seed", "variant", "layout", "source", "licence", "src", "art")):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip:
                continue
            yield from _walk(v, skip)
    elif isinstance(obj, (list, tuple)):
        yield len(obj)
        for v in obj:
            yield from _walk(v, skip)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, str):
        yield from _nums(obj)


def evidence_pool(slide) -> set[float]:
    """Every number the slide shows, plus the obvious derived ones (series change, totals)."""
    pool = set(_walk(slide.get("blocks", []), skip=("notes", "seed", "variant", "layout", "source", "licence", "src", "art")))
    pool |= set(_walk({k: v for k, v in slide.items() if k in ("items", "stats", "meta", "number", "value", "facts", "kpis", "offer")}))
    for b in slide.get("blocks", []):
        series = b.get("series") or ([{"values": b["values"]}] if isinstance(b.get("values"), list) else [])
        for s in series:
            v = [x for x in s.get("values", []) if isinstance(x, (int, float))]
            if len(v) >= 2:
                pool.add(round(v[-1] - v[0], 4))
                pool.add(round(abs(v[-1] - v[0]), 4))
                if v[0]:
                    pool.add(round((v[-1] / v[0] - 1) * 100, 4))
                pool.add(round(sum(v), 4))
        if b.get("chart") == "stacked" or (b.get("chart") == "combo" and b.get("stacked") is True):
            bars = [s.get("values", []) for s in series if s.get("type") != "line"]
            for col in zip(*bars):          # the stack totals the chart draws over each column
                pool.add(round(sum(x for x in col if isinstance(x, (int, float))), 4))
        if b.get("chart") == "payback" and series:
            from .charts import cumulative, payback_point
            vals = [x if isinstance(x, (int, float)) else 0 for x in series[0].get("values", [])]
            pool |= {round(c, 4) for c in cumulative(vals)}
            pt = payback_point(vals)
            if pt is not None:          # the pill shows one decimal
                pool.add(round(pt, 1))
    return pool


def _found(x, pool) -> bool:
    ax = abs(x)
    for p in pool:
        for cand in (p, abs(p)):
            if abs(ax - cand) <= max(0.051, 0.006 * ax):
                return True
    return False


# Floors for a page, by density.
PACKED = {"dense": {"zones": 3, "units": 180}, "packed": {"zones": 5, "units": 320}}
_SKIP = {"type", "chart", "diagram", "format", "key", "style", "tone", "align", "col", "col_weight", "weight", "at",
         "highlight", "highlight_rows", "totals", "decimals", "width", "art", "src", "licence", "panel", "layout",
         "frame", "kind", "generator", "prompt_note", "span"}


def density(slide) -> dict:
    """How much a slide says. zones = blocks; numbers = figures shown; chars = reading text; units = chars + 8 per number."""
    nums = chars = 0

    def walk(o, key=""):
        nonlocal nums, chars
        if isinstance(o, dict):
            for k, v in o.items():
                if k not in _SKIP:
                    walk(v, k)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v, key)
        elif isinstance(o, bool):
            return
        elif isinstance(o, (int, float)):
            nums += 1
        elif isinstance(o, str):
            t = plain(o)
            nums += len(re.findall(r"\d[\d,.]*", t))
            chars += sum(1 for ch in t if "\u4e00" <= ch <= "\u9fff") + 2 * len(re.findall(r"[A-Za-z]{2,}", t))

    blocks = slide.get("blocks", [])
    walk(blocks)
    walk(slide.get("message") or "")
    def _zones(b):
        if b.get("type") == "diagram" and b.get("diagram") == "tree":
            # an org tree reads as one column per line of work under the root
            kids = [c for c in ((b.get("root") or {}).get("children") or []) if isinstance(c, dict)]
            return max(1, min(len(kids), 9))
        if b.get("type") == "diagram":
            parts = (b.get("items") or b.get("stages") or b.get("bands") or b.get("levels")
                     or b.get("rows") or b.get("layers") or b.get("steps") or b.get("nodes") or [])
            return max(1, min(len(parts), 9))
        if b.get("type") in ("cards", "image_cards"):
            n = sum(len(r.get("items", [])) for r in b["rows"] if isinstance(r, dict)) if b.get("rows") else len(b.get("items", []))
            return max(1, min(n, 9))
        return 1
    zones = sum(_zones(b) for b in blocks)
    zones += 1 if slide.get("message") else 0
    return {"zones": zones, "numbers": nums, "chars": chars, "units": chars + 8 * nums}


def word_count(slide: dict) -> int:
    """Approximate content word count on a slide (excluding footer source and speaker notes)."""
    total = 0
    for s in _strings({k: v for k, v in slide.items() if k not in ("source", "notes", "kicker")}):
        t = plain(s)
        cjk = sum(1 for ch in t if "\u4e00" <= ch <= "\u9fff")
        latin = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", t))
        total += latin + round(cjk * 0.6)
    return total


def _is_year(x) -> bool:
    return x.is_integer() and 1900 <= x <= 2100


NA = re.compile(r"不适用|不涉及|无此项|\bn/a\b|not applicable|does not apply", re.I)


def _strings(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("icon", "tone", "style", "type", "chart", "diagram", "tint", "src", "licence",
                         "frame", "kind", "generator", "prompt_note", "art"):
                yield from _strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings(v)
    elif isinstance(obj, str):
        yield obj


def _not_applicable(slide) -> bool:
    body = " ".join(plain(t) for t in _strings(slide.get("blocks", [])))
    if not NA.search(body):
        return False
    return len(re.sub(r"[\s\W_]", "", NA.sub("", body))) < 12


def _infer_beat(slide: dict, idx: int, total: int, mode: str) -> str:
    if slide.get("beat"):
        return str(slide["beat"])
    lay = slide.get("layout", "auto")
    txt = (plain(slide.get("kicker", "")) + " " + plain(slide.get("title", ""))).lower()
    if mode == "classic-pitch" and any(w in txt for w in ("appendix", "backup", "附录", "备查")):
        return "appendix"
    if idx == 0 or lay in ("cover", "hero_image"):
        return "purpose" if mode == "classic-pitch" else ("change" if mode == "strategic-narrative" else "cover")
    if idx == total - 1 or lay == "closing":
        return "ask"
    if mode == "strategic-narrative":
        if any(w in txt for w in ("shift", "change", "world", "era", "趋势", "变革", "变化")):
            return "change"
        if any(w in txt for w in ("winner", "loser", "problem", "pain", "cost of", "old", "gap", "问题", "痛点", "落后")):
            return "stakes"
        if any(w in txt for w in ("promised", "future", "should", "goal", "target", "how it works", "目标", "愿景")):
            return "promised_land"
        if any(w in txt for w in ("result", "proof", "evidence", "case", "programme", "customer", "成效", "案例", "结果")):
            return "evidence"
        return "magic_gifts"
    if mode == "classic-pitch":
        if any(w in txt for w in ("appendix", "backup", "附录", "备查")):
            return "appendix"
        if any(w in txt for w in ("problem", "pain", "challenge", "broken", "问题", "痛点")):
            return "problem"
        if any(w in txt for w in ("competitor", "competition", "versus", " vs ", "why us", "why we", "竞争", "对手")):
            return "competition"
        if any(w in txt for w in ("forecast", "projection", "financial", "runway", "p&l", "财务", "预测")):
            return "financials"
        if any(w in txt for w in ("market", "tam", "sam", "som", "audience", "opportunity", "市场")):
            return "market"
        if any(w in txt for w in ("pricing", "business model", "how we make", "revenue stream", "模式", "定价", "收费")):
            return "model"
        if any(w in txt for w in ("product", "platform", "demo", "how it works", "产品", "平台", "如何运作")):
            return "product"
        if any(w in txt for w in ("result", "traction", "growth", "revenue", "programme", "mom", "成效", "业绩", "结果")):
            return "traction"
        if any(w in txt for w in ("team", "founder", "who we are", "团队")):
            return "team"
        if any(w in txt for w in ("solution", "we fix", "we built", "方案", "解决")):
            return "solution"
        return "solution"
    return "answer" if idx == 1 else "evidence"


def _has_proof(slide: dict) -> bool:
    if slide.get("kpis") or slide.get("facts") or slide.get("big"):
        return True
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") in ("kpis", "chart", "table", "big_number", "image_cards"):
            return True
        if b.get("type") == "cards" and any(isinstance(it, dict) and it.get("value") not in (None, "") for it in (b.get("items") or [])):
            return True
    return False


def check(spec: dict) -> dict:
    slides = spec.get("slides", [])
    raw_story = spec.get("story") or (spec.get("meta") or {}).get("story") or (spec.get("style") or {}).get("story")
    mode = resolve_story(raw_story)
    per = {i: [] for i in range(len(slides))}
    ghost = []
    deck = []
    beats = []
    for i, s in enumerate(slides):
        lay = s.get("layout", "auto")
        title = plain(s.get("title", "")).replace("\n", " ").strip()
        beat = _infer_beat(s, i, len(slides), mode)
        beats.append({"slide": i + 1, "beat": beat, "layout": lay})
        ghost.append(f"{i + 1:>2}. [{lay}] {title}")
        if lay in CONTENT and s.get("blocks"):
            pool = evidence_pool(s)
            missing = [x for x in _nums(title) if not _is_year(x) and not (x.is_integer() and 0 < x <= 12) and not _found(x, pool)]
            if missing:
                shown = ", ".join(f"{m:g}" for m in missing[:3])
                per[i].append({"rule": "evidence", "severity": "warn",
                               "msg": f"title claims {shown} but no block on this slide shows it; show the number or fix the title"})
        if lay in CONTENT and s.get("blocks") and _not_applicable(s):
            per[i].append({"rule": "not_applicable", "severity": "warn",
                           "msg": "this slide only says a section does not apply; list such sections in one table instead"})
    content = [i for i, s in enumerate(slides) if s.get("layout", "auto") in CONTENT]
    if mode == "pyramid":
        if len(content) >= 4:
            first = content[0]
            t = plain(slides[first].get("title", ""))
            if not re.search(r"\d", t) and len(t) < 12:
                per[first].append({"rule": "answer_first", "severity": "warn",
                                   "msg": "the first content slide should state the answer (pyramid: conclusion first, then support)"})
    elif mode == "strategic-narrative":
        if content:
            first = content[0]
            first_txt = (plain(slides[first].get("kicker", "")) + " " + plain(slides[first].get("title", ""))).lower()
            if any(w in first_txt for w in ("our product", "features", "architecture", "pricing")) and "change" not in first_txt:
                per[first].append({"rule": "narrative_opening", "severity": "warn",
                                   "msg": "strategic-narrative opens with the shift in the buyer's world, not product features"})
        if len(slides) >= 5 and not any(_has_proof(s) for s in slides):
            deck.append({"rule": "narrative_evidence", "severity": "warn",
                         "msg": "strategic-narrative needs an evidence slide (customer figures or a labelled product demo)"})
    elif mode == "classic-pitch":
        if len(slides) >= 5 and not any(_has_proof(s) for s in slides):
            deck.append({"rule": "pitch_traction", "severity": "warn",
                         "msg": "classic-pitch needs a results or traction slide with concrete figures"})
        if PITCH.of_spec(spec):
            PITCH.check(spec, slides, beats, per, deck)
    if len(slides) > 10 and not any(s.get("layout") in ("section", "agenda") for s in slides):
        deck.append({"rule": "signpost", "severity": "warn", "msg": f"{len(slides)} slides and no agenda or section slides; add signposts"})
    titles = [plain(s.get("title", "")).strip().lower() for s in slides if s.get("title")]
    dup = sorted({t for t in titles if titles.count(t) > 1})
    for t in dup:
        deck.append({"rule": "repeat_claim", "severity": "warn", "msg": f"two slides make the same claim: '{t[:60]}'"})
    if len(slides) >= 5:
        last = slides[-1]
        if mode == "classic-pitch":
            main = [s for i, s in enumerate(slides) if beats[i]["beat"] != "appendix"]
            if main:
                last = main[-1]
        text = " ".join(plain(x) for x in [last.get("title", ""), last.get("subtitle", "")] + [str(b) for b in last.get("blocks", [])]).lower()
        if last.get("layout") not in ("closing", "path-roadmap-numbered-stations", "glass-card-agenda") and not any(w in text for w in ASK_WORDS):
            deck.append({"rule": "ending", "severity": "warn", "msg": "the deck ends without a decision, ask or next step"})
    return {"slides": per, "deck": deck, "ghost": ghost, "structure": {"mode": mode, "beats": beats, "pitch": PITCH.of_spec(spec) if mode == "classic-pitch" else None}}
