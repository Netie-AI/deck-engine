"""Page variety: deal a page type to every storyline slide, keep the chrome per page type, warn on repeats.

The engine already has many page patterns (house.json, frames.py, arch.py, timelines, big numbers, statements).
A writer that is told "use the patterns that match" keeps choosing the same dashboard: a key-message bar, a KPI
strip, a chart with cards and a band at the bottom. So the choice is made here, before the writer:

    deal(plan, seed, art)        one archetype per slide, fitting the claim, seeded, no two neighbours alike,
                                 as many distinct page shapes as the pool allows
    plan_text(rows, plan)        the "Page plan" part of the writer prompt: the dealt archetype per slide, its
                                 chrome (key-message bar, bottom band) and the field example of each type
    apply_chrome(spec, rows)     the written spec loses the bar and the band the plan did not give that page
    check(report, spec)          governance: page_repeat (two neighbours the same shape) and page_variety
                                 (8+ slides with fewer than 5 page shapes), each with a concrete fix

A page shape is what a reader sees across the room: the layout and the blocks, not the words (shape_of).
Every example is a slide of house.json or a small one written here with fictional data.
"""
from __future__ import annotations

import copy
import json
import re
from collections import Counter
from functools import lru_cache

from .. import skills
from ..util import Rng
from . import prompts

FIXED = {"cover", "section", "agenda", "closing", "quote", "hero_image"}   # kept as the storyline names them
MIN_SHAPES, LONG_DECK = 5, 8

# words of a slide (either language) that point at a kind of claim; the studio's own kinds plus the ones a page shape needs
KINDS = {
    **prompts.KINDS,
    "trend": ("trend", "growth", "grew", "monthly", "quarter", "quarterly", "yearly", "over time", "increase", "decline", "趋势", "增长", "季度", "月度", "同比"),
    "process": ("process", "workflow", "step", "steps", "flow", "handoff", "cycle", "流程", "环节", "步骤"),
    "maturity": ("maturity", "level", "levels", "stage", "capability", "成熟", "阶段", "能力"),
    "scenario": ("scenario", "scenarios", "coverage", "segment", "segments", "场景", "覆盖"),
    "headline": ("headline", "number", "single", "只有", "一个数"),
}

SK = "Kind of fields: take the structure; the words and figures are fictional."


def _a(house=None, fits=(), data=False, art=False, message=True, band=False, ex=None, slot="content", deck=(), shape=None, kb=()):
    return {"house": house, "fits": set(fits), "needs_data": data, "needs_art": art, "message": message, "band": band, "ex": ex,
            "slot": slot, "deck": set(deck), "shape": shape, "kb": list(kb)}


# name -> what the page is, which claims it fits, whether it needs rows to show figures, and its chrome.
# message = the tinted key-message bar under the title; band = the callout band at the bottom.
ARCHETYPES: dict[str, dict] = {
    "summary_kpis":   _a("tldr-banner-kpis-pillars", ("summary", "kpi", "general"), data=True, band=True),
    "trend_notes":    _a("icon-stats-plus-annotated-chart", ("trend", "kpi", "waterfall"), data=True),
    "drivers_cards":  _a("waterfall-bridge-drivers", ("waterfall", "before", "trend"), data=True, band=True),
    "scatter_comment": _a("scatter-plus-comment-box", ("scatter", "compare", "kpi"), data=True),
    "funnel_bars":    _a("conversion-funnel-plus-stage-bars", ("funnel", "process"), data=True),
    "process_chain":  _a("process-chain-plus-side-rail", ("process", "funnel", "roadmap"), band=True),
    "before_after":   _a("before-after-rows", ("before",), data=True, band=True),
    "delta":          _a(None, ("before", "trend", "kpi"), data=True, ex="delta"),
    "big_number":     _a("big-number-statement-facts", ("headline", "kpi", "summary"), data=True, message=False),
    "metric_tiles":   _a("metric-tile-bento", ("kpi", "summary", "general"), data=True, band=True),
    "architecture":   _a(None, ("architecture",), message=False, ex="arch"),
    "layers":         _a("layered-architecture-bands", ("architecture",), message=False),
    "blueprint":      _a("blueprint-row-matrix", ("architecture", "team", "compare", "general")),
    "roles":          _a("iron-triangle-role-cards", ("team", "scenario"), message=False),
    "hub":            _a(None, ("scenario", "team", "architecture"), ex="hub"),
    "stairs":         _a(None, ("maturity", "roadmap", "process"), ex="stairs"),
    "timeline":       _a("milestone-stepper-cards", ("roadmap", "process", "status"), band=True),
    "status_matrix":  _a("status-matrix-table", ("compare", "status", "general")),
    "register":       _a("register-table-status-pills", ("status", "risk", "decision", "roadmap", "general"), band=True),
    "options":        _a("option-compare-cards", ("compare", "decision", "general"), band=True),
    "risk_cards":     _a("risk-register-cards", ("risk", "status", "general")),
    "next_steps":     _a("three-horizon-next-steps", ("roadmap", "decision", "summary"), band=True),
    "statement":      _a(None, ("summary", "decision", "headline", "general"), message=False, ex="statement"),
    "image_split":    _a(None, ("summary", "scenario", "team", "general"), art=True, message=False, ex="image"),
}
NEEDS_DATA = {k for k, v in ARCHETYPES.items() if v["needs_data"] and v["slot"] == "content"}

# The cover, the section pages and the closing are dealt too: no fixed shape. A cover or section differs by the composition the
# layout already has (variant); a closing is a page of its own kind. `deck` says which kind of deck a closing suits.
COVERS = ("split", "band", "type", "wash", "full-bleed")
SECTIONS = ("watermark", "split")
for _v in COVERS:
    ARCHETYPES[f"cover_{_v}"] = _a(slot="cover", message=False, ex="cover", shape=f"cover:{_v}", kb=("cover",))
for _v in SECTIONS:
    ARCHETYPES[f"section_{_v}"] = _a(slot="section", message=False, ex="section", shape=f"section:{_v}", kb=("section",))
ARCHETYPES["section_statement"] = _a(slot="section", message=False, ex="section_statement", shape="statement", kb=("section", "text"))
DECKS = ("decision", "review", "pitch", "training")
ARCHETYPES.update({
    "close_decision_table": _a(slot="closing", message=False, ex="close_decision_table", deck=("decision", "review", "pitch"), shape="table", kb=("table", "closing")),
    "close_next_timeline":  _a(slot="closing", message=False, band=False, ex="close_next_timeline", deck=("decision", "review", "pitch", "training"), shape="timeline", kb=("closing", "cards")),
    "close_ask_kpis":       _a(slot="closing", message=False, ex="close_ask_kpis", deck=("decision", "review", "pitch"), shape="kpis", kb=("closing", "cards")),
    "close_roadmap_strip":  _a(slot="closing", message=False, ex="close_roadmap_strip", deck=("review", "pitch", "training", "decision"), shape="diagram:process", kb=("closing", "drawing")),
    "close_recap_grid":     _a(slot="closing", message=False, ex="close_recap_grid", deck=("review", "training", "pitch"), shape="cards", kb=("closing", "cards")),
    "close_big_ask":        _a(slot="closing", message=False, ex="close_big_ask", deck=("decision", "pitch"), art=True, shape="cover:full-bleed", kb=("closing", "cover", "picture")),
    "close_qa_contact":     _a(slot="closing", message=False, ex="close_qa_contact", deck=("training",), shape="statement", kb=("closing", "text")),
    "close_plain":          _a(slot="closing", message=False, ex="close_plain", deck=DECKS, shape="closing", kb=("closing",)),
})
KB = {   # the template archetype (studio/learn.archetype, the `archetype` field of a KB template) each content page type reads as
    "summary_kpis": "cards", "trend_notes": "chart", "drivers_cards": "chart", "scatter_comment": "chart", "funnel_bars": "chart",
    "process_chain": "cards", "before_after": "cards", "delta": "chart", "big_number": "text", "metric_tiles": "cards",
    "architecture": "drawing", "layers": "drawing", "blueprint": "cards", "roles": "cards", "hub": "drawing", "stairs": "drawing",
    "timeline": "cards", "status_matrix": "table", "register": "table", "options": "cards", "risk_cards": "cards",
    "next_steps": "cards", "statement": "text", "image_split": "picture"}
for _k, _v in KB.items():
    ARCHETYPES[_k]["kb"] = [_v]

PHRASE = {   # a page shape in words a repair line can use
    "timeline": "a timeline", "table+cards": "a comparison table", "table": "a register table", "statement": "a statement page with one big figure",
    "diagram:delta": "a before/after (delta) page", "diagram:stairs": "a staircase page", "diagram:hub": "a hub page",
    "diagram:arch": "a layered architecture page", "diagram:layers": "a layered architecture page", "diagram:cycle": "a role-cycle page",
    "diagram:funnel": "a funnel page", "process-cards": "a process chain", "row-matrix": "a row matrix", "image-split": "a picture-led page",
    "kpis+cards": "a KPI and cards page", "cards": "a card grid", "chart+notes": "a chart with reading notes", "chart+cards": "a chart with cards",
}


# ---------------------------------------------------------------- examples

def _compact(name: str, art: str) -> dict:
    if name == "cover":
        return {"layout": "cover", "title": "Deck title", "subtitle": "Audience and date", "image": {"art": art or "mountains", "hero": True}}
    if name == "section":
        return {"layout": "section", "kicker": "02", "title": "Part title", "subtitle": "One line on what this part shows"}
    ex = {
        "close_decision_table": {"layout": "table", "title": "We recommend option B: lowest risk at mid cost", "blocks": [
            {"type": "table", "columns": [{"key": "option", "label": "Option"}, {"key": "cost", "label": "Cost"}, {"key": "risk", "label": "Risk"},
                                          {"key": "rec", "label": "Recommended"}],
             "rows": [{"option": "A: keep", "cost": "Low", "risk": "High", "rec": "No"}, {"option": "B: pilot", "cost": "Mid", "risk": "Low", "rec": "Yes"}],
             "highlight_rows": [1]}]},
        "close_next_timeline": {"layout": "stack", "title": "Next steps: three owners, three dates", "blocks": [
            {"type": "timeline", "items": [{"when": "Jan 15", "title": "Kick-off", "text": "Owner: Ops lead"}, {"when": "Feb 28", "title": "Pilot live", "text": "Owner: IT lead"}]},
            {"type": "cards", "cols": 3, "items": [{"title": "Ops lead", "text": "Confirms the site list by Jan 15"}]}]},
        "close_ask_kpis": {"layout": "auto", "title": "Approve the pilot budget this week", "blocks": [
            {"type": "callout", "at": "top", "label": "Ask", "text": "Approve the pilot budget and name one owner."},
            {"type": "kpis", "items": [{"label": "Target 1", "value": "12%"}, {"label": "Target 2", "value": "34"}, {"label": "Target 3", "value": "5 days"}]}]},
        "close_roadmap_strip": {"layout": "stack", "title": "Now, next, later: what we do in each phase", "blocks": [
            {"type": "diagram", "diagram": "process", "active": 0, "steps": [{"label": "Now", "text": "Pilot in two sites"}, {"label": "Next", "text": "Roll out to ten sites"}, {"label": "Later", "text": "Integrate with finance"}]}]},
        "close_recap_grid": {"layout": "auto", "title": "Six numbers to remember", "blocks": [
            {"type": "cards", "cols": 3, "style": "band", "items": [{"title": "Metric", "figure": "12%", "text": "One line on what it means"}]}]},
        "close_big_ask": {"layout": "cover", "title": "Approve phase one by 31 January", "subtitle": "One line on why now",
                          "variant": {"cover": "full-bleed"}, "image": {"art": art or "mountains", "hero": True}},
        "close_qa_contact": {"layout": "statement", "kicker": "Questions", "big": {"value": "Q&A", "label": "Ask now or write to us"},
                             "title": "Questions and where to find the material", "facts": [{"value": "Owner", "label": "Name, team"}, {"value": "Mail", "label": "name@example.com"}]},
        "close_plain": {"layout": "closing", "title": "Decisions and next steps", "items": [{"title": "Approve X", "owner": "Name", "date": "Date"}]},
        "section_statement": {"layout": "statement", "kicker": "Part 2", "title": "One sentence that opens this part"},
        "delta": {"layout": "stack", "title": "Cycle time fell from 34 to 21 days", "message": "Every step got shorter", "blocks": [
            {"type": "diagram", "diagram": "delta", "cols": 3, "items": [
                {"title": "Approval", "unit": "days", "from": {"label": "2025", "value": "34"}, "to": {"label": "2026", "value": "21"},
                 "rate": "-38%", "note": "Fictional data"}]}]},
        "arch": {"layout": "panels", "title": "Four layers carry the platform", "blocks": [
            {"type": "diagram", "diagram": "arch", "bands": [
                {"label": "Apps", "style": "tint", "tone": "blue", "groups": [{"title": "Portal", "chips": ["Search", {"text": "Alerts", "n": 1}]}]},
                {"label": "Data", "style": "dashed", "groups": [{"title": "Store", "chips": ["Lake", "Index"]}]}],
             "side": {"title": "Operations", "items": ["Security", "Audit"]}, "legend": [{"n": 1, "text": "New in 2026"}]}]},
        "hub": {"layout": "stack", "title": "One platform serves three scenarios", "message": "Each scenario uses the same core", "blocks": [
            {"type": "diagram", "diagram": "hub", "center": {"label": "Resident", "icon": "user"},
             "sectors": ["School", "Home", "Transit"], "items": [{"title": "Smart school", "text": "Fictional example"}]}]},
        "stairs": {"layout": "stack", "title": "Three of five stages are done", "message": "The next stage needs shared data", "blocks": [
            {"type": "diagram", "diagram": "stairs", "stages": [{"label": "Basic", "text": "Reports by hand, 2024"}, {"label": "Linked", "text": "One source, 2026"}],
             "x": {"label": "breadth", "marks": [{"char": "P", "label": "scene"}]}, "y": {"label": "depth", "levels": [{"icon": "flow", "label": "process"}]}}]},
        "statement": {"layout": "statement", "kicker": "In one sentence", "title": "We can finish in March if the review starts this week",
                      "text": "One supporting sentence; no figures that are not in the data.", "source": "Fictional"},
        "image": {"layout": "spotlight", "title": "The site at a glance", "image": {"art": art or "mountains"},
                  "blocks": [{"type": "bullets", "items": [{"text": "Point one"}, {"text": "Point two"}]}, {"type": "kpis", "items": [{"label": "Sites", "value": "12"}]}]},
    }
    return ex[name]


def example(name: str, art: str | None = None) -> dict:
    """The field example of an archetype: a house.json slide or a small one written here, with no `exemplar` key."""
    a = ARCHETYPES[name]
    if a["ex"]:
        e = copy.deepcopy(_compact(a["ex"], art or ""))
        if name.startswith("cover_"):
            e["variant"] = {"cover": name[6:]}
        elif name in ("section_watermark", "section_split"):
            e["variant"] = {"section": name[8:]}
        return e
    page = next(p for p in skills.house()["pages"] if p["id"] == a["house"])
    return copy.deepcopy(page["slide"])


def shape_of(slide: dict) -> str | None:
    """What the page looks like across the room, from layout and blocks: None for cover, section, agenda, closing."""
    lay = slide.get("layout", "auto")
    if lay in FIXED:
        return None
    if lay == "statement":
        return "statement"
    bl = [b for b in slide.get("blocks") or [] if isinstance(b, dict)]
    t = [b.get("type") for b in bl]
    if lay == "spotlight" or "image" in t or "image_cards" in t or (isinstance(slide.get("image"), dict) and slide.get("image") and not bl):
        return "image-split"
    for b in bl:
        if b.get("type") == "diagram":
            return f"diagram:{b.get('diagram') or 'process'}"
    if "timeline" in t:
        return "timeline"
    cards = [b for b in bl if b.get("type") == "cards"]
    if "table" in t:
        return "table+cards" if cards else "table"
    if "chart" in t:
        return "chart+cards" if cards else "chart+notes"
    if cards:
        if any(c.get("rows") for c in cards):
            return "row-matrix"
        if any(c.get("connect") for c in cards):
            return "process-cards"
        return "kpis+cards" if "kpis" in t else "cards"
    if "kpis" in t:
        return "kpis"
    return "text" if bl else lay


for _n, _a_ in ARCHETYPES.items():     # a content page's shape is read from its own example, so the dealer and the checker agree
    if _a_["slot"] == "content":
        _a_["shape"] = None
_SHAPES_READY = False


def _shapes() -> dict[str, str]:
    global _SHAPES_READY
    if not _SHAPES_READY:
        for n, a in ARCHETYPES.items():
            if a["slot"] == "content":
                a["shape"] = shape_of(example(n, "mountains"))
        _SHAPES_READY = True
    return {n: a["shape"] for n, a in ARCHETYPES.items()}


def fits(name: str, kinds) -> bool:
    f = ARCHETYPES[name]["fits"]
    return bool(f & set(kinds)) or "general" in f


# ---------------------------------------------------------------- the deal

def kinds_of(row: dict, first: bool = False) -> list[str]:
    words = prompts.tokens_of(" ".join(str(row.get(x) or "") for x in ("kicker", "title", "message")))
    got = {k for k, ws in KINDS.items() if any(w in words or any(w in x for x in words if len(x) > len(w)) for w in ws)}
    if first:
        got.add("summary")
    return sorted(got) or ["general"]


def look_of(pack: str | None) -> dict:
    """What a pack offers the dealer: its first hero art (None: no picture-led page) and the cover compositions it allows."""
    try:
        from .. import style
        hero = style.load_pack(pack).get("hero") or {} if pack else {}
    except Exception:
        hero = {}
    art = hero.get("art") or []
    covers = [c for c in (hero.get("covers") or (["full-bleed", "split"] if hero.get("scrim") else ["split", "band", "type"])) if c in COVERS]
    return {"art": art[0] if art else None, "covers": covers or ["split", "band", "type"]}


def art_of(pack: str | None) -> str | None:
    return look_of(pack)["art"]


def deck_kind(plan: dict | None, brief: str = "") -> str:
    """decision | review | pitch | training: what the closing page has to do for this deck."""
    slides = (plan or {}).get("slides") or []
    words = prompts.tokens_of(" ".join([str((plan or {}).get("title") or ""), brief] + [str(x.get("title") or "") for x in slides[:2]]))
    low = " ".join(words)
    for kind, keys in (("training", ("training", "course", "workshop", "lesson", "class", "培训", "课程", "小课")),
                       ("pitch", ("pitch", "investor", "proposal", "融资", "提案"))):
        if any(k in low for k in keys):
            return kind
    last = slides[-1] if slides else {}
    return "decision" if "decision" in kinds_of(last) else "review"


def deal(plan: dict | None, seed=None, art: str | None = None, covers=None, kind: str | None = None) -> list[dict]:
    """One row per storyline slide: {i, layout, title, slot, archetype, shape, kb, kinds, message, band, variant}. Cover, section
    and closing slides are dealt from their own pools (composition per cover and section, a page type per closing); agenda, quote
    and a layout the user named stay as they are (archetype None). Content slides: neighbours never share a shape; an unused shape
    that fits the claim is preferred, then an unused general one, then the least used."""
    shapes = _shapes()
    slides = (plan or {}).get("slides") or []
    rng = Rng(seed if seed not in (None, "") else (plan or {}).get("title", ""))
    kind = kind or deck_kind(plan)
    covers = [c for c in (covers or ["split", "band", "type"]) if c in COVERS] or ["split"]
    used: Counter = Counter()
    out: list[dict] = []
    prev_shape, prev_band, first, run, prev_sec = None, False, True, 0, None
    n = len(slides)
    for i, row in enumerate(slides):
        lay = str(row.get("layout") or "auto")
        base = {"i": i, "layout": lay, "title": str(row.get("title") or ""), "slot": "content", "archetype": None, "shape": None,
                "kb": [], "kinds": [], "message": True, "band": False, "variant": None}

        def edge(name, layout=None, variant=None):
            a = ARCHETYPES[name]
            ex = example(name, art)
            return {**base, "slot": a["slot"], "archetype": name, "shape": a["shape"], "kb": a["kb"], "kinds": [],
                    "layout": layout or ex.get("layout", lay), "message": False, "band": False, "variant": variant or ex.get("variant")}

        if lay == "cover" or (i == 0 and lay in ("cover", "hero_image")):
            out.append(edge(f"cover_{rng.pick('cover', covers)}", "cover"))
            continue
        if lay == "section":
            names = [x for x in ("section_watermark", "section_split", "section_statement") if x != prev_sec]
            prev_sec = rng.pick(f"section:{i}", names)
            out.append(edge(prev_sec))
            prev_shape = None
            continue
        if lay == "closing":
            cand = [x for x, a in ARCHETYPES.items() if a["slot"] == "closing" and kind in a["deck"] and x != "close_plain"
                    and (art or not a["needs_art"]) and (x != "close_big_ask" or "full-bleed" in covers) and a["shape"] != prev_shape]
            out.append(edge(rng.pick("closing", sorted(cand or ["close_plain"]))))
            continue
        if lay == "statement":
            out.append({**base, "archetype": "statement", "shape": "statement", "kb": ["text"], "kinds": kinds_of(row), "message": False})
            used["statement"] += 1
            prev_shape, prev_band, first, run = "statement", False, False, 0
            continue
        # a layout the outline model named (model_layout, unchanged since) is a hint, not a choice: real runs kept
        # "dashboard" on every page and dealt 1 or 2 shapes. A layout the user set or pinned, or a fixed slot, stays
        if lay in FIXED or row.get("pinned") or (lay not in ("auto", "") and lay != row.get("model_layout")):
            out.append(base)
            if lay not in FIXED:
                prev_shape = None
            continue
        kinds = kinds_of(row, first)
        data = bool(str(row.get("evidence") or "").strip())
        avail = [x for x, a in ARCHETYPES.items() if a["slot"] == "content" and (data or not a["needs_data"]) and (art or not a["needs_art"])]
        fit = [x for x in avail if ARCHETYPES[x]["fits"] & set(kinds)]
        gen = [x for x in avail if "general" in ARCHETYPES[x]["fits"] and x not in fit]
        free = lambda ns: [x for x in ns if shapes[x] != prev_shape]
        tiers = [[x for x in free(fit) if used[shapes[x]] == 0], [x for x in free(gen) if used[shapes[x]] == 0]]
        for pool in (free(fit), free(gen), free(avail)):
            if pool:
                low = min(used[shapes[x]] for x in pool)
                tiers.append([x for x in pool if used[shapes[x]] == low])
        cand = next((t for t in tiers if t), avail)
        name = rng.pick(f"deal:{i}", sorted(cand))
        a = ARCHETYPES[name]
        band = a["band"] and not prev_band
        msg = a["message"] and run < 2        # the key-message bar on at most two pages in a row
        out.append({**base, "archetype": name, "shape": shapes[name], "kb": a["kb"], "kinds": kinds, "message": msg, "band": band})
        used[shapes[name]] += 1
        prev_shape, prev_band, first, run = shapes[name], band, False, run + 1 if msg else 0
    return out


def distinct(rows: list[dict]) -> int:
    """Page shapes among the content slides."""
    return len({r["shape"] for r in rows if r.get("archetype") and r.get("slot") == "content"})


# ---------------------------------------------------------------- the writer prompt

def plan_text(rows: list[dict], plan: dict | None, art: str | None = None) -> str:
    """The "Page plan" part of the writer prompt: one line per slide, then the field example of each dealt type once."""
    slides = (plan or {}).get("slides") or []
    lines = []
    for r in rows:
        title = r["title"][:70]
        if r["archetype"] and r["slot"] != "content":
            v = f" variant {json.dumps(r['variant'])}" if r.get("variant") else ""
            lines.append(f"{r['i'] + 1}. {r['archetype']} ({r['slot']} page): {title} | layout {r['layout']}{v}")
        elif r["archetype"]:
            a = ARCHETYPES[r["archetype"]]
            lines.append(f"{r['i'] + 1}. {r['archetype']} ({r['shape']}): {title} | key-message bar: {'yes' if r['message'] else 'NO'} | "
                         f"bottom callout band: {'yes' if r['band'] else 'NO'} | layout {example(r['archetype'], art).get('layout', 'auto')}")
        else:
            lines.append(f"{r['i'] + 1}. {r['layout']}: {title}" if slides else f"{r['i'] + 1}. {r['layout']}")
    seen, ex = set(), []
    for r in rows:
        n = r["archetype"]
        if n and n not in seen:
            seen.add(n)
            e = example(n, art)
            e.pop("source", None)
            ex.append(f"#### {n}\n{json.dumps(e, ensure_ascii=False, separators=(',', ':'))}")
    return ("## Page plan (dealt for this deck: write each slide as the page type named for it, keep its claim and order)\n"
            "Each slide gets its own page type so the deck does not look like one template. Take the type's structure from its example below; "
            "the words and figures come from the storyline and the data, never from the example. 'key-message bar' is the slide's \"message\" field; "
            "'bottom callout band' is a callout block at the bottom. Where the plan says NO, leave that element out; where it says yes, include it. "
            "Do not put a KPI strip, a callout or a message bar on a page just because an example has one. "
            "The cover, the section pages and the closing are dealt too: use the layout and variant named, and write the closing as its own page type, "
            "not as a statement with three action cards.\n"
            + "\n".join(lines) + "\n\n### Field examples\n" + "\n".join(ex))


def apply_chrome(spec: dict, rows: list[dict] | None) -> dict:
    """The written spec loses the key-message bar and the bottom band that the plan did not give that page. Slides map to the
    plan by position when the counts match, else by title; a slide the plan does not know is left alone."""
    if not rows:
        return spec
    spec = copy.deepcopy(spec)
    slides = spec.get("slides") or []
    by_title = {re.sub(r"\W+", "", r["title"]).lower(): r for r in rows if r.get("archetype") and r.get("title")}
    for i, s in enumerate(slides):
        if not isinstance(s, dict):
            continue
        r = rows[i] if len(rows) == len(slides) else by_title.get(re.sub(r"\W+", "", str(s.get("title") or "")).lower())
        if r and r.get("variant") and r.get("slot") in ("cover", "section") and s.get("layout") == r["layout"]:
            s["variant"] = {**(r["variant"]), **(s.get("variant") if isinstance(s.get("variant"), dict) else {})}   # a look the user set wins
        if not r or not r.get("archetype") or r.get("slot") != "content" or s.get("layout") in FIXED:
            continue
        if not r["message"]:
            s.pop("message", None)
            s.pop("message_label", None)
        if not r["band"] and s.get("blocks"):
            keep = [b for b in s["blocks"] if not (isinstance(b, dict) and b.get("type") == "callout" and b.get("at") != "top")]
            if keep:
                s["blocks"] = keep
    return spec


# ---------------------------------------------------------------- governance

def _alternatives(slide: dict, taken: set[str], k: int = 2) -> list[str]:
    """Up to k page shapes, in words, that fit this slide's claim and are not on its neighbours."""
    shapes = _shapes()
    data = any(isinstance(b, dict) and b.get("type") in ("chart", "kpis", "table") for b in slide.get("blocks") or [])
    kinds = kinds_of(slide)
    out: list[str] = []
    rank = {x: i for i, x in enumerate(PHRASE)}      # the pages that look least like a dashboard first
    content = [n for n in ARCHETYPES if ARCHETYPES[n]["slot"] == "content"]
    for pool in ([n for n in content if ARCHETYPES[n]["fits"] & set(kinds)], content):
        pool = sorted(pool, key=lambda n: rank.get(shapes[n], 99))
        for n in pool:
            a = ARCHETYPES[n]
            sh = shapes[n]
            if (a["needs_data"] and not data) or a["needs_art"] or sh in taken or sh not in PHRASE or PHRASE[sh] in out:
                continue
            out.append(PHRASE[sh])
        if len(out) >= k:
            break
    return out[:k]


def check(rep: dict, spec: dict) -> int:
    """Add page_repeat (a slide has the shape of the slide before it) and page_variety (8+ slides, fewer than 5 shapes) to a
    render report. Returns how many were added; the report's counts and slide scores follow."""
    slides = spec.get("slides") or []
    sh = [shape_of(s) if isinstance(s, dict) else None for s in slides]
    by = {s.get("i"): s for s in rep.get("slides") or []}
    added = 0
    for i in range(1, len(slides)):
        if sh[i] and sh[i] == sh[i - 1] and i in by:
            near = {x for x in (sh[i - 1], sh[i + 1] if i + 1 < len(sh) else None) if x}
            alt = _alternatives(slides[i], near | {x for x in sh if x})
            alt = alt or _alternatives(slides[i], near)
            by[i].setdefault("issues", []).append({
                "rule": "page_repeat", "severity": "warn",
                "msg": f"slide {i + 1} repeats slide {i}'s {sh[i]} page" + (f": make it {' or '.join(alt)}" if alt else "")})
            added += 1
    content = [x for x in sh if x]
    if len(slides) >= LONG_DECK and len(set(content)) < MIN_SHAPES:
        top, n = Counter(content).most_common(1)[0]
        dups = [i for i, x in enumerate(sh) if x == top][1:]
        alt = _alternatives(slides[dups[0]], set(content)) if dups else []
        nums = " and ".join(f"slide {i + 1}" for i in dups[:2])
        rep.setdefault("deck_issues", []).append({
            "rule": "page_variety", "severity": "warn",
            "msg": f"{nums} repeat the {top} page: {len(set(content))} page types in {len(slides)} slides (want {MIN_SHAPES}+)"
                   + (f"; make them {' or '.join(alt)}" if alt else "")})
        added += 1
    if added:
        for s in rep.get("slides") or []:
            iss = s.get("issues") or []
            s["score"] = max(0, 100 - 25 * sum(x.get("severity") == "fail" for x in iss) - 6 * sum(x.get("severity") == "warn" for x in iss))
        rep["warns"] = rep.get("warns", 0) + added
        if rep.get("score") is not None:
            rep["score"] = round(max(0.0, float(rep["score"]) - 2 * added), 1)
    return added
