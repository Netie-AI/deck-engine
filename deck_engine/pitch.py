"""Pitch templates: story order plus a fitting layout per beat.

A template is a named variant of `classic-pitch`, not a new story mode and not a colour pack.
`story: "pitch-yc-ten"` (and the other template ids) still resolves to classic-pitch; the extra
name picks the beat list and the default layout for each beat. Optional `pitch` on a spec does
the same when `story` is already `classic-pitch`.

Examples in `examples/pitch-*.json` are fictional companies and figures, labelled as examples.
"""
from __future__ import annotations

import copy
import json
import re

from .util import plain

# Core Sequoia / YC beats (legacy classic-pitch). Templates may add market, model, competition,
# financials and an appendix after the ask.
CORE = ("purpose", "problem", "solution", "product", "traction", "team", "ask")
EXTRA = ("market", "model", "competition", "financials", "appendix")

# Suggested layout when the blocks can carry it. Compose falls back if they cannot.
DEFAULT_LAYOUTS = {
    "purpose": "hero_image",
    "problem": "spotlight",
    "solution": "split",
    "product": "process_icons",
    "market": "statement",
    "model": "process_icons",
    "traction": "chart_callout",
    "competition": "exhibits",
    "team": "stack",
    "financials": "dashboard",
    "ask": "closing",
    "appendix": "exhibits",
}

# Abstract filler art when a spotlight beat has no picture. Never a screenshot or browser chrome.
ART = {
    "problem": "mesh",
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
            {"beat": "problem", "layout": "spotlight", "kicker": "The problem"},
            {"beat": "solution", "layout": "split", "kicker": "The solution"},
            {"beat": "market", "layout": "statement", "kicker": "The market"},
            {"beat": "model", "layout": "process_icons", "kicker": "How we make money"},
            {"beat": "traction", "layout": "chart_callout", "kicker": "Traction"},
            {"beat": "competition", "layout": "exhibits", "kicker": "Why us"},
            {"beat": "team", "layout": "stack", "kicker": "The team"},
            {"beat": "financials", "layout": "dashboard", "kicker": "The plan"},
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
            {"beat": "problem", "layout": "spotlight", "kicker": "The problem"},
            {"beat": "solution", "layout": "split", "kicker": "The solution"},
            {"beat": "product", "layout": "process_icons", "kicker": "How it works"},
            {"beat": "team", "layout": "stack", "kicker": "The team"},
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
            {"beat": "problem", "layout": "spotlight", "kicker": "The problem"},
            {"beat": "solution", "layout": "statement", "kicker": "The solution"},
            {"beat": "product", "layout": "process_icons", "kicker": "How it works"},
            {"beat": "traction", "layout": "chart_callout", "kicker": "Proof"},
            {"beat": "team", "layout": "stack", "kicker": "The team"},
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
            {"beat": "problem", "layout": "spotlight", "kicker": "The problem"},
            {"beat": "solution", "layout": "split", "kicker": "The solution"},
            {"beat": "traction", "layout": "kpi_icons", "kicker": "Traction"},
            {"beat": "team", "layout": "stack", "kicker": "The team"},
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


def _block_list(slide: dict) -> list[dict]:
    return [b for b in (slide.get("blocks") or []) if isinstance(b, dict)]


def _types(slide: dict) -> set[str]:
    return {b.get("type") for b in _block_list(slide)}


def _has_blocks(slide: dict) -> bool:
    return bool(_block_list(slide))


def _n_type(slide: dict, kind: str) -> int:
    return sum(1 for b in _block_list(slide) if b.get("type") == kind)


def _core(slide: dict) -> list[dict]:
    """Blocks still to place after a layout peels callouts to the takeaway band."""
    return [b for b in _block_list(slide) if b.get("type") != "callout"]


def compatible(slide: dict, layout: str) -> bool:
    """True when this layout draws every block and field the slide carries.

    Full-bleed layouts (statement, cover, closing, ...) never place `blocks`.
    statement is only big or facts and no blocks; kpis go to kpi_icons (one strip).
    split peels callouts then splits the rest: callout-only slides take stack.
    Layouts that keep only the first kpis strip refuse a second kpis block.
    """
    kinds = _types(slide)
    blocks = _has_blocks(slide)
    if layout in _FULL:
        if blocks:
            return False
        if layout == "statement":
            return bool(slide.get("big") or slide.get("facts"))
        if layout in ("cover", "hero_image"):
            return True
        if layout == "closing":
            return True
        return not blocks
    if layout == "spotlight":
        return bool(slide.get("image") or "image" in kinds or "image_cards" in kinds or blocks)
    if layout == "icon_grid":
        return "cards" in kinds or "bullets" in kinds
    if layout == "process_icons":
        return "cards" in kinds or any(b.get("diagram") == "process" for b in _block_list(slide))
    if layout == "kpi_icons":
        if _n_type(slide, "kpis") > 1:
            return False
        return "kpis" in kinds or bool(slide.get("kpis"))
    if layout == "chart_callout":
        return "chart" in kinds
    if layout == "framework":
        return "diagram" in kinds
    if layout == "columns":
        return "cards" in kinds or "bullets" in kinds
    if layout in ("exhibits", "dashboard"):
        if layout == "dashboard" and _n_type(slide, "kpis") > 1:
            return False
        return "chart" in kinds or "table" in kinds or "kpis" in kinds or "diagram" in kinds
    if layout == "split":
        return bool(_core(slide))
    if layout == "stack":
        return blocks
    return True


def pick_layout(slide: dict, want: str | None, force: bool = False) -> str:
    cur = slide.get("layout") or "auto"
    if cur in _FULL and cur != "statement":
        return cur
    if want and compatible(slide, want) and (force or cur in (None, "auto", want)):
        return want
    kinds = _types(slide)
    if "table" in kinds:
        return "exhibits"
    if "chart" in kinds:
        return "chart_callout"
    if "kpis" in kinds or slide.get("kpis"):
        if _n_type(slide, "kpis") > 1:
            return "stack"
        return "kpi_icons"
    if slide.get("big") or slide.get("facts"):
        return "statement" if not kinds else "stack"
    if any(b.get("diagram") == "process" for b in (slide.get("blocks") or []) if isinstance(b, dict)):
        return "process_icons"
    if "diagram" in kinds:
        return "framework"
    if slide.get("image") or "image" in kinds:
        return "spotlight"
    if kinds:
        return "stack"
    return cur


def _fold_full_fields(slide: dict) -> None:
    """Move statement-only fields into blocks so a content layout still draws them."""
    if (slide.get("layout") or "auto") in _FULL:
        return
    blocks = [b for b in (slide.get("blocks") or []) if isinstance(b, dict)]
    big = slide.get("big")
    if isinstance(big, dict) and (big.get("value") not in (None, "") or big.get("label")):
        if not any(b.get("type") == "big_number" for b in blocks):
            blocks.insert(0, {"type": "big_number", **{k: v for k, v in big.items()}})
        slide.pop("big", None)
    facts = slide.get("facts")
    if facts and not any(b.get("type") == "kpis" for b in blocks):
        items = [({"label": f} if isinstance(f, str) else dict(f)) for f in facts]
        blocks.insert(0, {"type": "kpis", "items": items})
        slide.pop("facts", None)
    if blocks:
        slide["blocks"] = blocks


_ALT = {
    "icon_grid": "stack", "columns": "split", "process_icons": "framework",
    "kpi_icons": "chart_callout", "spotlight": "split", "stack": "split",
    "split": "framework", "chart_callout": "dashboard", "exhibits": "dashboard",
    "framework": "split", "dashboard": "exhibits",
}


def _is_open(slide: dict) -> bool:
    return (slide.get("layout") or "auto") in ("", "auto")


def _mark_open(slides: list) -> None:
    for s in slides:
        if isinstance(s, dict):
            s["_pitch_open"] = _is_open(s)


def _clear_open(slides: list) -> None:
    for s in slides:
        if isinstance(s, dict):
            s.pop("_pitch_open", None)


def apply_layouts(slides: list[dict], tid: str | None) -> None:
    """Set layout only when the author left it missing or auto."""
    for s in slides:
        if not isinstance(s, dict):
            continue
        beat = s.get("beat")
        want = layout_of(str(beat), tid) if beat else None
        cur = s.get("layout") or "auto"
        if cur in _FULL and cur != "statement":
            continue
        if cur in (None, "", "auto"):
            s["layout"] = pick_layout(s, want)
            if s["layout"] not in _FULL:
                _fold_full_fields(s)


def apply_story(slides: list[dict], tid: str | None) -> None:
    """Compose helper: fill auto slides, leave author layouts and copy alone."""
    _mark_open(slides)
    apply_layouts(slides, tid)
    for s in slides:
        if isinstance(s, dict):
            _fill_beat(s, s.get("beat"))
    _dedupe(slides)
    _clear_open(slides)


def _card_items(block: dict) -> list[dict]:
    return [it for it in (block.get("items") or []) if isinstance(it, dict)]


def _bits(it: dict) -> list[str]:
    out = []
    for k in ("title", "text", "value", "label", "unit", "icon"):
        v = it.get(k)
        if v not in (None, ""):
            out.append(str(v))
    for p in it.get("points") or []:
        if p not in (None, ""):
            out.append(str(p))
    return out


def _carries(new, items: list[dict]) -> bool:
    blob = json.dumps(new, ensure_ascii=False)
    return all(s in blob for it in items for s in _bits(it))


def _to_process(cards: dict) -> dict | None:
    """Cards -> process only when every title, text, point, value, label and icon survives."""
    items = _card_items(cards)
    if not 2 <= len(items) <= 6:
        return None
    if any(it.get(k) for it in items for k in ("tags", "chart", "highlight", "foot", "before")):
        return None
    steps = []
    for it in items:
        title = it.get("title") or ""
        if not str(title).strip():
            return None
        step: dict = {"label": title}
        if it.get("icon"):
            step["icon"] = it["icon"]
        if it.get("text"):
            step["text"] = it["text"]
        if it.get("points"):
            step["items"] = list(it["points"])
        if it.get("value") not in (None, ""):
            step["figure"] = it["value"]
            lab = " ".join(x for x in (str(it["unit"]) if it.get("unit") else "", it.get("label") or "") if x).strip()
            if lab:
                step["figure_label"] = lab
        elif it.get("label") or it.get("unit"):
            return None
        steps.append(step)
    out = {"type": "diagram", "diagram": "process", "steps": steps}
    return out if _carries(out, items) else None


def _to_versus(cards: dict) -> dict | None:
    """Versus needs 3-8 named aspect rows. Generic cards have none, so this never invents labels or a winner."""
    items = _card_items(cards)
    if len(items) != 2:
        return None
    left, right = items
    rows = []
    for it in (left, right):
        for p in it.get("points") or []:
            if isinstance(p, dict) and str(p.get("label") or "").strip():
                rows.append({"label": p["label"], "left": p.get("left") or p.get("text") or "",
                             "right": p.get("right") or ""})
    if not 3 <= len(rows) <= 8:
        return None
    out = {"type": "diagram", "diagram": "versus",
           "left": {"title": left.get("title") or ""},
           "right": {"title": right.get("title") or ""},
           "rows": rows}
    if not (out["left"]["title"] and out["right"]["title"]):
        return None
    return out if _carries(out, items) else None


def _to_table(cards: dict) -> dict | None:
    """Table only when titles, text, points, values and labels all survive. No invented row names. Highlight only author marks."""
    items = _card_items(cards)
    if not 2 <= len(items) <= 6:
        return None
    if any(it.get(k) for it in items for k in ("icon", "tags", "chart", "foot", "before")):
        return None
    cols = [{"key": f"c{i}", "label": it.get("title") or ""} for i, it in enumerate(items)]
    if any(not c["label"] for c in cols):
        return None
    rows: list[dict] = []
    if any(it.get("text") for it in items):
        rows.append({f"c{i}": it.get("text") or "" for i, it in enumerate(items)})
    if any(it.get("value") not in (None, "") for it in items):
        rows.append({f"c{i}": " ".join(x for x in (
            str(it["value"]) if it.get("value") not in (None, "") else "",
            str(it["unit"]) if it.get("unit") else "",
            it.get("label") or "") if x) for i, it in enumerate(items)})
    elif any(it.get("label") or it.get("unit") for it in items):
        return None
    npts = max((len(it.get("points") or []) for it in items), default=0)
    for j in range(npts):
        rows.append({f"c{i}": ((it.get("points") or [])[j] if j < len(it.get("points") or []) else "")
                     for i, it in enumerate(items)})
    if not rows:
        return None
    tab: dict = {"type": "table", "columns": cols, "rows": rows}
    hl = [i for i, it in enumerate(items) if it.get("highlight")]
    if hl:
        tab["highlight_cols"] = hl
    return tab if _carries(tab, items) else None


def _replace_cards(slide: dict, new) -> None:
    out, done = [], False
    added = new if isinstance(new, list) else [new]
    for b in slide.get("blocks") or []:
        if not done and isinstance(b, dict) and b.get("type") == "cards":
            out.extend(added)
            done = True
        else:
            out.append(b)
    if not done:
        out = added + out
    slide["blocks"] = out


def _fill_beat(slide: dict, beat: str | None) -> None:
    """Fill an auto slide. Author-named layouts and copy stay put."""
    if not beat or not slide.get("_pitch_open"):
        return
    if slide.get("layout") in ("cover", "hero_image", "closing", "quote"):
        return
    if slide.get("layout") == "statement" and beat in ("solution", "traction", "market", "purpose"):
        return
    blocks = [b for b in (slide.get("blocks") or []) if isinstance(b, dict)]
    cards = next((b for b in blocks if b.get("type") == "cards"), None)
    kinds = {b.get("type") for b in blocks}
    has_process = any(b.get("diagram") == "process" for b in blocks)
    has_versus = any(b.get("diagram") == "versus" for b in blocks)

    if beat == "problem":
        if not slide.get("image") and "image" not in kinds:
            slide["image"] = {"art": ART["problem"], "kind": "art"}
        slide["layout"] = "spotlight"
        return

    if beat == "solution" and cards and not has_versus and slide.get("layout") != "statement":
        vs = _to_versus(cards)
        if vs:
            _replace_cards(slide, vs)
            slide["layout"] = "framework"
        return

    if beat in ("product", "model") and cards and not has_process:
        proc = _to_process(cards)
        if proc:
            _replace_cards(slide, proc)
        slide["layout"] = "process_icons"
        return

    if beat == "competition" and cards and "table" not in kinds and not has_versus:
        tab = _to_table(cards)
        if tab:
            _replace_cards(slide, tab)
            slide["layout"] = "exhibits"
        return

    if beat == "team" and cards:
        cards["cols"] = 1
        slide["layout"] = "stack"
        return

    if beat == "traction":
        if "chart" in kinds:
            slide["layout"] = "chart_callout"
        return

    if beat == "market":
        kbs = [b for b in blocks if b.get("type") == "kpis"]
        if len(kbs) == 1:
            n = len([it for it in (kbs[0].get("items") or []) if isinstance(it, dict)])
            if n >= 4 and not kbs[0].get("cols"):
                kbs[0]["cols"] = 2
            if compatible(slide, "kpi_icons"):
                slide["layout"] = "kpi_icons"
        return

    if beat == "financials" and "chart" in kinds and compatible(slide, "dashboard"):
        slide["layout"] = "dashboard"
        return


def _dedupe(slides: list[dict]) -> None:
    """Swap consecutive same layouts only on slides the author left auto."""
    prev = None
    for s in slides:
        if not isinstance(s, dict):
            continue
        lay = s.get("layout")
        if s.get("_pitch_open") and prev and lay == prev and lay not in ("cover", "hero_image", "closing"):
            alt = _ALT.get(lay)
            if alt and compatible(s, alt):
                s["layout"] = alt
                lay = alt
        prev = lay


def prepare(spec: dict) -> dict:
    """Copy a named pitch spec. Rewrite only auto slides, and only when copy survives. Idempotent."""
    if not isinstance(spec, dict) or spec.get("_pitch_prepared"):
        return spec
    tid = of_spec(spec)
    if not tid:
        return spec
    out = copy.deepcopy(spec)
    slides = out.get("slides") or []
    from . import story as ST
    from . import schema as SCH
    n = len(slides)
    for i, s in enumerate(slides):
        if not isinstance(s, dict):
            continue
        if not s.get("beat"):
            s["beat"] = ST._infer_beat(s, i, n, "classic-pitch")
    apply_story(slides, tid)
    out["_pitch_prepared"] = True
    checkable = {k: v for k, v in out.items() if not str(k).startswith("_")}
    if SCH.validate(checkable):
        return spec
    _restore_lost_slides(spec, out)
    return out


_BIT_SKIP = {
    "icon", "tone", "style", "type", "chart", "diagram", "tint", "src", "licence",
    "frame", "kind", "generator", "prompt_note", "art", "beat", "layout", "cols",
    "highlight", "good", "morph", "result_id", "auto_kicker", "data", "connect",
    "numbered", "icon_size", "icon_tile", "panel", "cards", "weight", "fill",
}


def slide_bits(slide: dict) -> list[str]:
    """Author strings and figures a layout must still draw."""
    out: list[str] = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).startswith("_") or k in _BIT_SKIP:
                    continue
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
        elif isinstance(o, bool) or o is None:
            return
        elif isinstance(o, (int, float)):
            s = str(int(o)) if float(o) == int(o) else str(o)
            if s:
                out.append(s)
        elif isinstance(o, str):
            s = o.replace("==", "").strip()
            if s and (re.search(r"\d", s) or len(s) >= 2):
                out.append(s)

    walk(slide)
    return out


def _in_html(s: str, html: str) -> bool:
    if s in html:
        return True
    if all(p in html for p in s.split() if p):
        return True
    if re.fullmatch(r"[\d,.]+", s) and s.replace(",", "") in html.replace(",", ""):
        return True
    return False


def _put_back(orig_slides: list, slides: list, i: int | None = None) -> None:
    """Restore the exact original slide. Do not re-assign a layout."""
    if i is None:
        for j, a in enumerate(orig_slides):
            if j < len(slides):
                slides[j] = copy.deepcopy(a)
        return
    if 0 <= i < len(orig_slides) and i < len(slides):
        slides[i] = copy.deepcopy(orig_slides[i])


def _restore_lost_slides(orig: dict, out: dict) -> None:
    """If a rewrite cannot build, or dropped a string or figure, keep the original slide as-is."""
    from . import html as H
    probe = copy.deepcopy(out)
    probe["auto_icons"] = False
    slides = out.get("slides") or []
    orig_slides = orig.get("slides") or []
    try:
        doc, _ = H.build(probe)
    except Exception:
        _put_back(orig_slides, slides)
        return
    parts = re.findall(r"<section\b[^>]*>.*?</section>", doc, re.S | re.I)
    if len(parts) != len(slides) or len(orig_slides) != len(slides):
        _put_back(orig_slides, slides)
        return
    for i, (a, html) in enumerate(zip(orig_slides, parts)):
        missing = [s for s in slide_bits(a) if not _in_html(s, html)]
        if missing:
            _put_back(orig_slides, slides, i)


def scale_type(st) -> None:
    """Pitch decks read from a room: bump type, never under 22px body / 48px title."""
    bump = {"title": 1.18, "subtitle": 1.12, "h3": 1.16, "body": 1.14, "small": 1.08, "kpi": 1.12, "big": 1.06}
    for k, m in bump.items():
        if k in st.t:
            st.t[k] = round(st.t[k] * m)
    st.t["title"] = max(st.t["title"], 48)
    st.t["h3"] = max(st.t["h3"], 24)
    st.t["body"] = max(st.t["body"], 22)
    st.t["small"] = max(st.t["small"], 16)


def shape_of(slide: dict) -> str:
    """What a neighbour sees: layout family plus the main exhibit, so two 3-card rows match."""
    lay = slide.get("layout") or "auto"
    if lay in ("cover", "hero_image", "closing", "statement", "quote", "agenda", "section"):
        return lay
    kinds = _types(slide)
    if "diagram" in kinds:
        d = next((b.get("diagram") for b in (slide.get("blocks") or [])
                  if isinstance(b, dict) and b.get("type") == "diagram"), "diagram")
        return f"diagram-{d}"
    if "table" in kinds:
        return "table"
    if "chart" in kinds:
        return "chart"
    if "image" in kinds or slide.get("image"):
        return "image"
    if "kpis" in kinds:
        return "kpis"
    if "cards" in kinds:
        cards = next(b for b in (slide.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "cards")
        n = len(cards.get("items") or [])
        cols = cards.get("cols") or (1 if n <= 1 else n)
        return "cards-stack" if cols == 1 else "cards-row"
    return lay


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
    """Append pitch-quality warns onto story.check's per-slide and deck lists.

    Named pitch templates only. Untemplated classic-pitch keeps its existing score.
    """
    tid = of_spec(spec)
    if not tid:
        return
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

    shown = slides
    if tid:
        shown = prepare({"story": spec.get("story"), "pitch": spec.get("pitch") or tid,
                         "slides": copy.deepcopy(slides)}).get("slides") or slides
    prev_shape = None
    for i, s in enumerate(shown):
        sh = shape_of(s)
        if prev_shape and sh == prev_shape and (s.get("layout") or "") not in ("cover", "hero_image", "closing"):
            per[i].append({"rule": "pitch_repeat", "severity": "warn",
                           "msg": f"slide {i + 1} repeats the previous slide's {sh} layout; give this beat a different page"})
        prev_shape = sh
        if (s.get("layout") or "") in ("cover", "hero_image", "closing", "statement", "quote"):
            continue
        empty = 0
        for b in s.get("blocks") or []:
            if not isinstance(b, dict) or b.get("type") != "cards":
                continue
            for it in b.get("items") or []:
                if not isinstance(it, dict):
                    continue
                text = str(it.get("text") or "")
                if (it.get("value") in (None, "") and not it.get("points") and not it.get("tags")
                        and not it.get("chart") and len(text) < 40):
                    empty += 1
        if empty:
            per[i].append({"rule": "pitch_empty", "severity": "warn",
                           "msg": f"{empty} card(s) are mostly empty (short text, no figure, points or tags); size the card to its content or add a figure"})
