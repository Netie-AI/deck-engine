"""Idea-layer governance: is this a correct deck, not only a tidy one?

evidence   every number a slide title claims must be visible in that slide's own data
storyline  the titles alone tell the story (ghost deck): answer early, signposts in long decks,
           no repeated claims, and the deck ends on a decision or next step, not on a chart
"""
from __future__ import annotations

import re

from .util import plain

NUM = re.compile(r"(?<![\w.])[-+−]?\d[\d,]*(?:\.\d+)?")
CONTENT = {"auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework", "diagram_side",
           "columns", "grid", "split", "stack"}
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


def _walk(obj, skip=("title", "subtitle", "kicker", "notes", "seed", "variant", "layout", "source", "licence", "src", "art")):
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
    pool = set(_walk(slide.get("blocks", [])))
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
    return pool


def _found(x, pool) -> bool:
    ax = abs(x)
    for p in pool:
        for cand in (p, abs(p)):
            if abs(ax - cand) <= max(0.051, 0.006 * ax):
                return True
    return False


def _is_year(x) -> bool:
    return x.is_integer() and 1900 <= x <= 2100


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
