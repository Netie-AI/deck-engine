"""Idea-layer governance: is this a correct deck, not only a tidy one?

evidence   every number a slide title claims must be visible in that slide's own data
storyline  the titles alone tell the story (ghost deck): answer early, signposts in long decks,
           no repeated claims, and the deck ends on a decision or next step, not on a chart
"""
from __future__ import annotations

import re

from .util import plain

# ASCII lookbehind: in Python `\w` also matches CJK, so `升至99%` used to hide its 99 from the evidence rule.
NUM = re.compile(r"(?<![A-Za-z0-9_.])[-+−]?\d[\d,]*(?:\.\d+)?")
CONTENT = {"auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework", "diagram_side",
           "columns", "grid", "split", "stack", "panels"}
ASK_WORDS = ("decision", "decide", "approve", "next step", "ask", "recommend", "we propose", "action",
             "决策", "审批", "建议", "下一步", "请", "行动", "落实")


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
    # inside blocks a title is shown on the slide (panel heads, diagram boxes), so its numbers count;
    # only the slide's own title, kicker and subtitle are the claim being checked
    pool = set(_walk(slide.get("blocks", []), skip=("notes", "seed", "variant", "layout", "source", "licence", "src", "art")))
    pool |= set(_walk({k: v for k, v in slide.items() if k in ("items", "stats", "meta", "number", "value")}))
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


# Floors for a page, by density. The five private reference pages (deck_engine/exemplars.json)
# carry 4 to 6 zones and about 360 to 550 units (counted by eye); the floor is half of the leanest one.
PACKED = {"dense": {"zones": 3, "units": 180}, "packed": {"zones": 5, "units": 320}}
_SKIP = {"type", "chart", "diagram", "format", "key", "style", "tone", "align", "col", "col_weight", "weight", "at",
         "highlight", "highlight_rows", "totals", "decimals", "width", "art", "src", "licence", "panel", "layout"}


def density(slide) -> dict:
    """How much a slide says. zones = blocks; numbers = figures shown (data values and figures in
    text); chars = reading text (a CJK character counts 1, a Latin word 2); units = chars + 8 per number."""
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
    walk(slide.get("message") or "")  # the key-message bar is a zone, like a callout at the top
    def _zones(b):
        if b.get("type") == "diagram":
            # a framework's own parts are its zones: evidence cells, stages, bands, levels, sectors
            parts = (b.get("items") or b.get("stages") or b.get("bands") or b.get("levels")
                     or b.get("rows") or b.get("layers") or b.get("steps") or b.get("nodes") or [])
            return max(1, min(len(parts), 9))
        if b.get("type") == "cards":   # every card has its own header: a zone each (at most 9 counted)
            n = sum(len(r.get("items", [])) for r in b["rows"] if isinstance(r, dict)) if b.get("rows") else len(b.get("items", []))
            return max(1, min(n, 9))
        return 1
    zones = sum(_zones(b) for b in blocks)
    zones += 1 if slide.get("message") else 0
    return {"zones": zones, "numbers": nums, "chars": chars, "units": chars + 8 * nums}


def _is_year(x) -> bool:
    return x.is_integer() and 1900 <= x <= 2100


NA = re.compile(r"不适用|不涉及|无此项|\bn/a\b|not applicable|does not apply", re.I)


def _strings(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("icon", "tone", "style", "type", "chart", "diagram", "tint", "src", "licence"):
                yield from _strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings(v)
    elif isinstance(obj, str):
        yield obj


def _not_applicable(slide) -> bool:
    """The blocks say little more than 'not applicable' (real review decks carry whole slides of it)."""
    body = " ".join(plain(t) for t in _strings(slide.get("blocks", [])))
    if not NA.search(body):
        return False
    return len(re.sub(r"[\s\W_]", "", NA.sub("", body))) < 12


def check(spec: dict) -> dict:
    slides = spec.get("slides", [])
    per = {i: [] for i in range(len(slides))}
    ghost = []
    deck = []
    for i, s in enumerate(slides):
        lay = s.get("layout", "auto")
        title = plain(s.get("title", "")).replace("\n", " ").strip()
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
    if len(content) >= 4:
        first = content[0]
        t = plain(slides[first].get("title", ""))
        if not re.search(r"\d", t) and len(t) < 12:
            per[first].append({"rule": "answer_first", "severity": "warn",
                               "msg": "the first content slide should state the answer (pyramid: conclusion first, then support)"})
    if len(slides) > 10 and not any(s.get("layout") in ("section", "agenda") for s in slides):
        deck.append({"rule": "signpost", "severity": "warn", "msg": f"{len(slides)} slides and no agenda or section slides; add signposts"})
    titles = [plain(s.get("title", "")).strip().lower() for s in slides if s.get("title")]
    dup = sorted({t for t in titles if titles.count(t) > 1})
    for t in dup:
        deck.append({"rule": "repeat_claim", "severity": "warn", "msg": f"two slides make the same claim: '{t[:60]}'"})
    if len(slides) >= 5:
        last = slides[-1]
        text = " ".join(plain(x) for x in [last.get("title", ""), last.get("subtitle", "")] + [str(b) for b in last.get("blocks", [])]).lower()
        if last.get("layout") != "closing" and not any(w in text for w in ASK_WORDS):
            deck.append({"rule": "ending", "severity": "warn", "msg": "the deck ends without a decision, ask or next step"})
    return {"slides": per, "deck": deck, "ghost": ghost}
