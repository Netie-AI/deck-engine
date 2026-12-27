"""Pitch templates: story order plus a fitting layout per beat.

A template is a named variant of `classic-pitch`, not a new story mode and not a colour pack.
`story: "pitch-yc-ten"` (and the other template ids) still resolves to classic-pitch; the extra
name picks the beat list and the default layout for each beat. Optional `pitch` on a spec does
the same when `story` is already `classic-pitch`.

Examples in `examples/pitch-*.json` are fictional companies and figures, labelled as examples.
"""
from __future__ import annotations

from .util import plain

# Core Sequoia / YC beats (legacy classic-pitch). Templates may add market, model, competition,
# financials and an appendix after the ask.
CORE = ("purpose", "problem", "solution", "product", "traction", "team", "ask")
EXTRA = ("market", "model", "competition", "financials", "appendix")

# Suggested layout when the blocks can carry it. Compose falls back if they cannot.
DEFAULT_LAYOUTS = {
    "purpose": "hero_image",
    "problem": "icon_grid",
    "solution": "columns",
    "product": "process_icons",
    "market": "statement",
    "model": "process_icons",
    "traction": "kpi_icons",
    "competition": "framework",
    "team": "icon_grid",
    "financials": "chart_callout",
    "ask": "closing",
    "appendix": "exhibits",
}

TEMPLATES: dict[str, dict] = {
    "yc-ten": {
        "id": "yc-ten",
        "aliases": ["pitch-yc-ten", "ten-slide", "investor-ten"],
        "label": "Investor ten-slide",
        "about": "The ten-slide investor order: intro, problem, solution, market, model, traction, competition, team, financials, ask.",
        "pack": "cinematic-blue",
        "density": "airy",
        "slides": "10",
        "open": "purpose",
        "circle": False,
        "max_main": 12,
        "word_warn": 110,
        "required": ["purpose", "problem", "solution", "market", "model", "traction", "competition", "team", "financials", "ask"],
        "beats": [
            {"beat": "purpose", "layout": "hero_image", "kicker": "The company"},
            {"beat": "problem", "layout": "icon_grid", "kicker": "The problem"},
            {"beat": "solution", "layout": "columns", "kicker": "The solution"},
            {"beat": "market", "layout": "statement", "kicker": "The market"},
            {"beat": "model", "layout": "process_icons", "kicker": "How we make money"},
            {"beat": "traction", "layout": "kpi_icons", "kicker": "Traction"},
            {"beat": "competition", "layout": "framework", "kicker": "Why us"},
            {"beat": "team", "layout": "icon_grid", "kicker": "The team"},
            {"beat": "financials", "layout": "chart_callout", "kicker": "The plan"},
            {"beat": "ask", "layout": "closing", "kicker": "The ask"},
        ],
    },
    "traction-first": {
        "id": "traction-first",
        "aliases": ["pitch-traction-first", "traction-open"],
        "label": "Traction-first open",
        "about": "Lead with the strongest number, then market, then the problem the number proves you can fix.",
        "pack": "netie-dark",
        "density": "airy",
        "slides": "8 to 10",
        "open": "traction",
        "circle": False,
        "max_main": 12,
        "word_warn": 110,
        "required": ["purpose", "traction", "problem", "solution", "team", "ask"],
        "beats": [
            {"beat": "purpose", "layout": "hero_image", "kicker": "The company"},
            {"beat": "traction", "layout": "statement", "kicker": "Traction"},
            {"beat": "market", "layout": "kpi_icons", "kicker": "The market"},
            {"beat": "problem", "layout": "icon_grid", "kicker": "The problem"},
            {"beat": "solution", "layout": "columns", "kicker": "The solution"},
            {"beat": "product", "layout": "process_icons", "kicker": "How it works"},
            {"beat": "team", "layout": "icon_grid", "kicker": "The team"},
            {"beat": "ask", "layout": "closing", "kicker": "The ask"},
        ],
    },
    "problem-circle": {
        "id": "problem-circle",
        "aliases": ["pitch-problem-circle", "problem-first"],
        "label": "Problem-first, full-circle close",
        "about": "Name the pain first, prove the fix, and bring the same pain back on the ask so the close is a full circle.",
        "pack": "editorial",
        "density": "airy",
        "slides": "8 to 10",
        "open": "problem",
        "circle": True,
        "max_main": 12,
        "word_warn": 110,
        "required": ["purpose", "problem", "solution", "traction", "team", "ask"],
        "beats": [
            {"beat": "purpose", "layout": "hero_image", "kicker": "The company"},
            {"beat": "problem", "layout": "icon_grid", "kicker": "The problem"},
            {"beat": "solution", "layout": "statement", "kicker": "The solution"},
            {"beat": "product", "layout": "process_icons", "kicker": "How it works"},
            {"beat": "traction", "layout": "kpi_icons", "kicker": "Proof"},
            {"beat": "team", "layout": "icon_grid", "kicker": "The team"},
            {"beat": "ask", "layout": "closing", "kicker": "The ask"},
        ],
    },
    "demo-day": {
        "id": "demo-day",
        "aliases": ["pitch-demo-day", "demo-day-short"],
        "label": "Demo-day short",
        "about": "Seven to eight slides for a live room: purpose, problem, solution, traction, team, ask. Cut anything that does not move the ask.",
        "pack": "consult",
        "density": "airy",
        "slides": "7 to 8",
        "open": "purpose",
        "circle": False,
        "max_main": 10,
        "word_warn": 100,
        "required": ["purpose", "problem", "solution", "traction", "team", "ask"],
        "beats": [
            {"beat": "purpose", "layout": "hero_image", "kicker": "The company"},
            {"beat": "problem", "layout": "icon_grid", "kicker": "The problem"},
            {"beat": "solution", "layout": "columns", "kicker": "The solution"},
            {"beat": "traction", "layout": "kpi_icons", "kicker": "Traction"},
            {"beat": "team", "layout": "icon_grid", "kicker": "The team"},
            {"beat": "ask", "layout": "closing", "kicker": "The ask"},
        ],
    },
}

_ALIAS = {}
for _tid, _t in TEMPLATES.items():
    _ALIAS[_tid] = _tid
    for _a in _t.get("aliases") or []:
        _ALIAS[str(_a).strip().lower()] = _tid


def resolve(name: str | None) -> str | None:
    """Template id if `name` names one, else None. `classic-pitch` / `yc` / `sequoia` stay untemplated."""
    if not name or not isinstance(name, str):
        return None
    return _ALIAS.get(name.strip().lower())


def get(tid: str | None) -> dict | None:
    return TEMPLATES.get(tid or "")


def list_templates() -> list[dict]:
    return [{"id": t["id"], "aliases": list(t.get("aliases") or []), "label": t["label"], "about": t["about"],
             "pack": t["pack"], "density": t["density"], "slides": t["slides"],
             "beats": [b["beat"] for b in t["beats"]], "layouts": {b["beat"]: b["layout"] for b in t["beats"]}}
            for t in TEMPLATES.values()]


def aliases() -> dict[str, str]:
    """template-name-or-alias -> classic-pitch, for story.resolve_story / schema."""
    return {a: "classic-pitch" for a in _ALIAS}


def of_spec(spec: dict) -> str | None:
    """Named template on this spec, if any."""
    if not isinstance(spec, dict):
        return None
    for raw in (spec.get("pitch"), spec.get("story"),
                (spec.get("meta") or {}).get("story") if isinstance(spec.get("meta"), dict) else None,
                (spec.get("style") or {}).get("story") if isinstance(spec.get("style"), dict) else None):
        tid = resolve(raw if isinstance(raw, str) else None)
        if tid:
            return tid
    return None


def layout_of(beat: str, tid: str | None = None) -> str:
    tpl = get(tid)
    if tpl:
        for b in tpl["beats"]:
            if b["beat"] == beat:
                return b["layout"]
    return DEFAULT_LAYOUTS.get(beat, "auto")


# --- compose: pick a layout the blocks can actually fill ---

_FULL = {"cover", "hero_image", "section", "statement", "agenda", "closing", "quote"}


def _types(slide: dict) -> set[str]:
    return {b.get("type") for b in (slide.get("blocks") or []) if isinstance(b, dict)}


def compatible(slide: dict, layout: str) -> bool:
    """True when this slide's blocks can fill the named layout without looking empty."""
    if layout in ("cover", "hero_image"):
        return slide.get("layout") in ("cover", "hero_image", None, "auto") and not slide.get("blocks")
    if layout == "closing":
        return True
    if layout == "statement":
        return bool(slide.get("big") or slide.get("facts") or "kpis" in _types(slide) or "big_number" in _types(slide))
    kinds = _types(slide)
    if layout == "icon_grid":
        return "cards" in kinds or "bullets" in kinds
    if layout == "process_icons":
        return "cards" in kinds or any(b.get("diagram") == "process" for b in (slide.get("blocks") or []) if isinstance(b, dict))
    if layout == "kpi_icons":
        return "kpis" in kinds or bool(slide.get("kpis"))
    if layout == "chart_callout":
        return "chart" in kinds
    if layout == "framework":
        return "diagram" in kinds
    if layout == "columns":
        return "cards" in kinds or "bullets" in kinds
    if layout == "exhibits":
        return "chart" in kinds or "table" in kinds
    return True


def pick_layout(slide: dict, want: str | None) -> str:
    cur = slide.get("layout") or "auto"
    if cur in _FULL and cur != "statement":
        return cur
    if want and (cur in (None, "auto") or cur == want) and compatible(slide, want):
        return want
    kinds = _types(slide)
    if "chart" in kinds:
        return "chart_callout"
    if "kpis" in kinds or slide.get("kpis") or slide.get("big"):
        return "kpi_icons" if "kpis" in kinds or slide.get("kpis") else "statement"
    if any(b.get("diagram") == "process" for b in (slide.get("blocks") or []) if isinstance(b, dict)):
        return "process_icons"
    if "diagram" in kinds:
        return "framework"
    if "cards" in kinds:
        return "icon_grid"
    return cur


def apply_layouts(slides: list[dict], tid: str | None) -> None:
    """Set layout (when still auto) and keep beat, for a composed or drafted pitch."""
    for s in slides:
        if not isinstance(s, dict):
            continue
        beat = s.get("beat")
        want = layout_of(str(beat), tid) if beat else None
        new = pick_layout(s, want)
        if s.get("layout") in (None, "auto") or (tid and s.get("layout") == "auto"):
            s["layout"] = new


# --- checks a machine can run ---

_STOP = {
    "the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "our", "we", "is", "are",
    "this", "that", "it", "as", "at", "by", "from", "be", "its", "into", "than", "then", "so",
    "still", "just", "not", "no", "can", "you", "your", "they", "their", "how", "what", "why",
}


def _words(text: str) -> list[str]:
    t = plain(text).replace("\n", " ")
    return [w for w in __import__("re").findall(r"[A-Za-z][A-Za-z0-9'-]*", t.lower())]


def _title_len(title: str) -> tuple[int, str]:
    """(count, unit) for one-idea: English words or CJK characters."""
    t = plain(title).replace("\n", " ").strip()
    cjk = sum(1 for ch in t if "\u4e00" <= ch <= "\u9fff")
    if cjk >= 8:
        return cjk, "chars"
    return len(_words(t)), "words"


def _slide_text(slide: dict) -> str:
    parts = [slide.get("kicker") or "", slide.get("title") or "", slide.get("subtitle") or "",
             slide.get("message") or "", slide.get("text") or ""]
    return " ".join(plain(p) for p in parts)


def _has_figure(slide: dict) -> bool:
    import re
    chunks = [_slide_text(slide)]
    big = slide.get("big")
    if isinstance(big, dict):
        chunks.append(str(big.get("value") or ""))
    for key in ("facts", "kpis", "items"):
        for it in slide.get(key) or []:
            if isinstance(it, dict):
                chunks.append(str(it.get("value") or ""))
                chunks.append(str(it.get("text") or ""))
            else:
                chunks.append(str(it))
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") in ("kpis", "chart", "table", "big_number"):
            return True
        for it in b.get("items") or []:
            if isinstance(it, dict) and (it.get("value") not in (None, "") or re.search(r"\d", str(it.get("text") or ""))):
                return True
    return bool(re.search(r"\d", " ".join(chunks)))


def _has_visual(slide: dict) -> bool:
    if slide.get("image") or slide.get("big") or slide.get("facts") or slide.get("kpis"):
        return True
    if slide.get("layout") in ("cover", "hero_image", "statement", "quote"):
        return True
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") in ("chart", "diagram", "kpis", "table", "image", "image_cards", "cards"):
            return True
        items = b.get("items") or b.get("steps") or []
        if any(isinstance(it, dict) and it.get("icon") for it in items):
            return True
    for it in slide.get("items") or []:
        if isinstance(it, dict) and it.get("icon"):
            return True
    return False


def check(spec: dict, slides: list, beats: list[dict], per: dict, deck: list) -> None:
    """Append pitch-quality warns onto story.check's per-slide and deck lists."""
    tid = of_spec(spec)
    tpl = get(tid)
    n = len(slides)
    if n == 0:
        return
    beat_of = {i: (beats[i]["beat"] if i < len(beats) else "") for i in range(n)}
    main_idx = [i for i, s in enumerate(slides) if beat_of.get(i) != "appendix"]
    main_n = len(main_idx)
    cap = int((tpl or {}).get("max_main") or 15)
    if main_n > cap:
        deck.append({"rule": "pitch_length", "severity": "warn",
                     "msg": f"pitch story is {main_n} slides before any appendix; keep the main deck at {cap} or fewer"})
    elif not tid and main_n > 15:
        deck.append({"rule": "pitch_length", "severity": "warn",
                     "msg": f"{main_n} slides before any appendix; a pitch stays near 10, and detail goes after the ask"})

    # ask is last before appendix
    if main_idx:
        last = main_idx[-1]
        last_beat = beat_of.get(last)
        last_slide = slides[last]
        if last_beat != "ask" and last_slide.get("layout") != "closing":
            deck.append({"rule": "pitch_ask_last", "severity": "warn",
                         "msg": "the ask belongs on the last slide before any appendix"})

    # appendix only after the ask
    ask_i = next((i for i in main_idx if beat_of.get(i) == "ask" or slides[i].get("layout") == "closing"), None)
    for i, s in enumerate(slides):
        if beat_of.get(i) == "appendix" and ask_i is not None and i < ask_i:
            per[i].append({"rule": "pitch_appendix", "severity": "warn",
                           "msg": "appendix slides go after the ask, not before it"})

    present = {beat_of[i] for i in range(n)}
    if tpl:
        missing = [b for b in tpl["required"] if b not in present]
        if missing:
            deck.append({"rule": "pitch_beats", "severity": "warn",
                         "msg": f"template '{tid}' is missing: " + ", ".join(missing)})
        if tpl.get("open") == "traction":
            first_content = next((i for i, s in enumerate(slides)
                                  if s.get("layout") not in ("cover", "hero_image", "agenda", "section")
                                  or i > 0), 0)
            window = slides[: max(2, first_content + 1)]
            if not any(_has_figure(s) for s in window):
                deck.append({"rule": "pitch_open", "severity": "warn",
                             "msg": "traction-first opens with a concrete figure on the cover or the next slide"})
        if tpl.get("circle"):
            prob = next((slides[i] for i in range(n) if beat_of.get(i) == "problem"), None)
            ask = slides[main_idx[-1]] if main_idx else slides[-1]
            if prob is not None:
                stems = [w for w in _words(prob.get("title") or "") if w not in _STOP and len(w) > 3]
                ask_txt = (_slide_text(ask) + " " + " ".join(
                    str(it.get("title") or it) if isinstance(it, dict) else str(it)
                    for it in (ask.get("items") or []))).lower()
                if stems and not any(w in ask_txt for w in stems):
                    deck.append({"rule": "pitch_circle", "severity": "warn",
                                 "msg": "problem-circle brings a word from the problem title back onto the ask"})

    word_cap = int((tpl or {}).get("word_warn") or 0)
    from . import story as ST
    for i, s in enumerate(slides):
        lay = s.get("layout") or "auto"
        if lay in ("cover", "hero_image", "agenda", "section", "quote"):
            continue
        title = s.get("title") or ""
        count, unit = _title_len(title)
        limit = 34 if unit == "chars" else 14
        if count > limit:
            per[i].append({"rule": "pitch_one_idea", "severity": "warn",
                           "msg": f"title is {count} {unit} (cap {limit} for one idea); cut it to one claim"})
        if lay not in ("closing",) and not _has_visual(s):
            per[i].append({"rule": "pitch_plain", "severity": "warn",
                           "msg": "content slide has no icon, chart, diagram, image or KPI; add one visual"})
        if word_cap:
            wc = ST.word_count(s)
            if wc > word_cap:
                per[i].append({"rule": "pitch_words", "severity": "warn",
                               "msg": f"{wc} words on this slide (cap {word_cap} for this pitch template); cut body text"})
