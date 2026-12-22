"""What a dense page must satisfy, checked slide by slide (the deck battle reports it).

The rules come from the governance that already exists, gathered in one place:
- critic.py: coverage against the pack's target, empty_area (the largest blank rectangle of the body),
  min_font (14px on the 1920 slide), overflow, source lines on slides with numbers, thin (zones and units
  below story.PACKED for the density);
- house.json: "Content pages carry 3-8 zones (dense pages 6-15)", "every page with figures has a source line",
  peer cards aligned on one grid, no card more than 40% empty;
- exemplars.json: packed pages fill the body to the footer with a KPI strip, exhibits, reading cards and a band.

    fill            the body is covered to the pack's target (no coverage or thin finding)
    empty_quarter   no blank rectangle of a quarter of the body or more
    min_font        no text under 14px
    overlap         no two blocks overlap (planned boxes, more than 2% of the smaller one)
    aligned         blocks share edges: each block's left or right edge lines up with another's (within 6px)
    blocks          distinct blocks (zones): 6+ on dense and packed pages, 3+ on standard ones
    source          a slide with figures or data blocks names its source
    chart_height    no chart shorter than 35% of the content height unless another block sits beside it

Cover, section, agenda, statement, quote and closing slides are listed as n/a, not checked.
On dense and packed decks build.problems turns every failed check into a fail with a concrete fix (fails()),
scales the score by the share of content slides that pass (apply()), and the writer gets the dense patterns up
front (guide()).
"""
from __future__ import annotations

CHECKS = {"fill": "covered to the pack's target", "empty_quarter": "no blank quarter of the body",
          "min_font": "no text under 14px", "overlap": "no overlapping blocks", "aligned": "block edges on a shared grid",
          "blocks": "6+ distinct blocks (3+ on standard pages)", "source": "a source line when the slide has figures",
          "chart_height": "no chart under 35% of the content height unless paired"}
BODY = (60, 140, 1800, 880)        # the content area of a 1920x1080 slide, for placing what is empty
NOT_CONTENT = ("cover", "section", "agenda", "statement", "quote", "closing", "hero_image")
DATA_BLOCKS = ("chart", "table", "kpis", "big_number", "cards")
NEED = {"dense": 6, "packed": 6, "standard": 3, "airy": 2}
FULL_COVER, FULL_EMPTY = 0.85, 0.10     # a covered page: 85% of the body inked, no blank rect over 10%


def _overlap(a, b) -> float:
    w = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    small = max(1.0, min(a[2] * a[3], b[2] * b[3]))
    return w * h / small


def _lines_up(b, others: list) -> bool:
    """b's left or right edge matches another block's (within 6px), or b sits in the gutter next to one (24px)."""
    l, r = b[0], b[0] + b[2]
    return any(abs(l - o[0]) <= 6 or abs(r - o[0] - o[2]) <= 6 or abs(l - o[0] - o[2]) <= 24 or abs(r - o[0]) <= 24
               for o in others)


def _aligned(boxes: list) -> bool:
    if len(boxes) < 2:
        return True
    ok = sum(1 for k, b in enumerate(boxes) if _lines_up(b, [o for j, o in enumerate(boxes) if j != k]))
    return ok >= 0.8 * len(boxes)


def _where(r: dict) -> str:
    cx, cy = r["x"] + r["w"] / 2, r["y"] + r["h"] / 2
    col = "left" if cx < 1920 / 3 else "right" if cx > 2 * 1920 / 3 else "centre"
    row = "top" if cy < 1080 / 3 else "bottom" if cy > 2 * 1080 / 3 else "middle"
    return f"{row} {col}".replace("middle centre", "centre")


def _short_charts(blocks: list[dict]) -> list[int]:
    """Charts under 35% of the content height with no block beside them (a side note or table pairs a strip)."""
    out = []
    for k, b in enumerate(blocks):
        if b.get("type") != "chart" or not b.get("box"):
            continue
        x, y, w, h = b["box"]
        beside = any(o is not b and o.get("box") and o["box"][1] < y + h and o["box"][1] + o["box"][3] > y
                     and (o["box"][0] >= x + w - 8 or o["box"][0] + o["box"][2] <= x + 8) for o in blocks)
        if h < 0.35 * BODY[3] and not beside:
            out.append(k)
    return out


def check(bound: dict, report: dict, density: str = "dense") -> list[dict]:
    """One row per slide: the checklist values, status pass | fail | n/a, what failed and how to fix it."""
    from .. import html as H
    try:
        _doc, info = H.build(bound)
        planned = {r["i"]: r for r in info["slides"]}
    except Exception:  # noqa: BLE001  (the report still holds what the critic measured)
        planned = {}
    out = []
    slides = bound.get("slides") or []
    for s in report.get("slides") or []:
        i = s.get("i", 0)
        spec = slides[i] if i < len(slides) else {}
        layout = s.get("layout") or spec.get("layout", "auto")
        rules = {x.get("rule") for x in s.get("issues") or []}
        m = s.get("metrics") or {}
        blocks = (planned.get(i) or {}).get("blocks") or []
        boxes = [b["box"] for b in blocks if b.get("box")]
        zones = (m.get("density") or {}).get("zones")
        if zones is None:
            zones = len(blocks) + len([b for b in spec.get("boxes") or []])
        numbers = (m.get("density") or {}).get("numbers", 0)
        has_data = any(b.get("type") in DATA_BLOCKS for b in spec.get("blocks") or []) or bool(numbers)
        er = m.get("empty_rect") or {}
        empty = er.get("share") or 0
        need = NEED.get(density, 6)
        short = _short_charts(blocks)
        row = {"i": i, "layout": layout, "title": str(s.get("title") or "")[:80], "content": layout not in NOT_CONTENT,
               "fill": not ({"coverage", "thin"} & rules),
               "empty_quarter": empty < 0.25 and "empty_area" not in {x["rule"] for x in s.get("issues") or [] if x.get("severity") == "fail"},
               "min_font": (m.get("min_font") or 99) >= 14 and "min_font" not in rules,
               "overlap": not any(_overlap(a, b) > 0.02 for k, a in enumerate(boxes) for b in boxes[k + 1:]),
               "aligned": _aligned(boxes),
               # a page already covered to the footer passes with 2 fewer zones: asking it for more blocks only made
               # the writer overflow it, and the next repair cut them again (round 4: 18, 40, 18 problems)
               "blocks": zones >= need or (zones >= need - 2 and empty < FULL_EMPTY and (m.get("coverage") or 0) >= FULL_COVER
                                           and not ({"coverage", "thin"} & rules)),
               "source": (not has_data) or bool(str(spec.get("source") or "").strip()),
               "chart_height": not short,
               "zones": zones, "empty_share": round(empty, 3), "min_font_px": m.get("min_font"),
               "coverage": m.get("coverage")}
        row["failed"] = [k for k in CHECKS if not row[k]] if row["content"] else []
        row["pass"] = row["content"] and not row["failed"]
        row["status"] = "n/a" if not row["content"] else ("pass" if row["pass"] else "fail")
        misaligned = [k for k, b in enumerate(boxes) if len(boxes) > 1 and not _lines_up(b, [o for j, o in enumerate(boxes) if j != k])]
        pairs = [(a, b) for a in range(len(boxes)) for b in range(a + 1, len(boxes)) if _overlap(boxes[a], boxes[b]) > 0.02]
        fix = {
            "fill": f"the content covers {round(100 * (m.get('coverage') or 0))}% of the body; a {density} page fills it to the "
                    "footer: add evidence blocks (KPI cards, a table, takeaway cards, a callout) where it stands empty",
            "empty_quarter": (f"a blank {er.get('w')}x{er.get('h')}px area ({round(100 * empty)}% of the body) at the "
                              f"{_where(er)}: put a block there (a table column, KPI cards, reading notes) or widen a neighbour")
                             if er else "a quarter of the body stands blank: fill it with a block",
            "min_font": f"text at {m.get('min_font')}px; nothing goes under 14px: shorten the words or drop items",
            "overlap": "blocks " + ", ".join(f"{a + 1} and {b + 1}" for a, b in pairs[:3]) + " overlap: give each its own cell",
            "aligned": "block" + ("s " if len(misaligned) > 1 else " ") + ", ".join(str(k + 1) for k in misaligned[:4])
                       + " sit off the grid: line their left and right edges up with the blocks above or beside them",
            "blocks": f"{zones} distinct block(s); a {density} page carries {need}+: add {max(1, need - zones)} "
                      "(a KPI strip, a table, takeaway cards, a callout band, an icon row) on the same grid",
            "source": "the slide shows figures but names no source: add a source line",
            "chart_height": "chart" + ("s " if len(short) > 1 else " ") + ", ".join(str(k + 1) for k in short)
                            + " is a strip (under 35% of the content height) with nothing beside it: make it taller or put "
                              "a table or reading cards beside it"}
        row["fix"] = {k: fix[k] for k in row["failed"]}
        out.append(row)
    return out


def score(rows: list[dict]) -> float | None:
    """Share of content slides that pass (None when there are none)."""
    content = [r for r in rows if r["content"]]
    return round(sum(1 for r in content if r["pass"]) / len(content), 3) if content else None


def apply(rep: dict, bound: dict, density: str, severity: str = "fail") -> list[dict]:
    """Dense and packed decks: each failed check is an issue on its slide (rule dense_<check>, the fix in the message).
    As fails (a model writes and repairs) they count and the score is scaled by the share of content slides passing,
    so a packed deck with failing pages cannot finish as good; as warns (no model to repair) they are reported only.
    Returns the rows."""
    rows = check(bound, rep, density)
    by = {s.get("i"): s for s in rep.get("slides") or []}
    n = 0
    for r in rows:
        for k in r["failed"]:
            by[r["i"]].setdefault("issues", []).append({"rule": f"dense_{k}", "severity": severity, "msg": r["fix"][k]})
            n += 1
    share = score(rows)
    rep["dense"] = {"density": density, "score": share, "failing": n,
                    "slides": [{"i": r["i"], "status": r["status"], "failed": r["failed"]} for r in rows]}
    if severity != "fail":
        rep["warns"] = rep.get("warns", 0) + n
        return rows
    if n:
        rep["fails"] = rep.get("fails", 0) + n
        rep["ok"] = False
    if share is not None and rep.get("score") is not None:
        rep["score"] = round(float(rep["score"]) * (0.5 + 0.5 * share), 1)
    return rows


def guide(density: str) -> str:
    """The dense patterns the writer gets up front on a dense or packed deck: the rule, measured figures and the
    house page patterns as block sketches."""
    from .. import skills
    h, e = skills.house() or {}, skills.exemplars()
    need = NEED.get(density, 6)
    lines = [f"## Dense pages ({density}): what every content page must satisfy",
             f"- Fill the content area to the footer with {need}+ distinct blocks (charts, tables, KPI cards, takeaway "
             "cards, callouts, icon rows, side notes) on one aligned grid: shared left and right edges, no overlap.",
             "- No blank quarter of the body; no text under 14px; a source line on every slide with figures.",
             "- No chart shorter than about 35% of the content height unless a table or reading cards sit beside it.",
             "- A typical packed page: KPI rail on top (3-5 cards), one or two exhibits in the middle with notes beside "
             "them, a row of reading cards or a table, a one-line callout band at the bottom."]
    meas = {**(e.get("measured") or {}), **(h.get("measured") or {})}
    for k in ("zones_per_page", "bands", "ink_share_of_page", "bottom_edge", "cards", "card_content"):
        if meas.get(k):
            lines.append(f"- measured {k.replace('_', ' ')}: {meas[k]}")
    lines += [f"- house rule: {r}" for r in (h.get("rules") or [])[:6]]
    pats = [p for p in h.get("pages") or [] if (p.get("slide") or {}).get("layout") not in NOT_CONTENT][:10]
    if pats:
        lines.append("Page patterns to reuse (layout and blocks):")
        lines += [f"- {p.get('id')}: {skills._sketch(p['slide'])}" for p in pats]
    return "\n".join(lines)
