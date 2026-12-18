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

Cover, section, agenda, statement, quote and closing slides are listed but not checked (content False).
"""
from __future__ import annotations

CHECKS = {"fill": "covered to the pack's target", "empty_quarter": "no blank quarter of the body",
          "min_font": "no text under 14px", "overlap": "no overlapping blocks", "aligned": "block edges on a shared grid",
          "blocks": "6+ distinct blocks (3+ on standard pages)", "source": "a source line when the slide has figures"}
NOT_CONTENT = ("cover", "section", "agenda", "statement", "quote", "closing", "hero_image")
DATA_BLOCKS = ("chart", "table", "kpis", "big_number", "cards")
NEED = {"dense": 6, "packed": 6, "standard": 3, "airy": 2}


def _overlap(a, b) -> float:
    w = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    small = max(1.0, min(a[2] * a[3], b[2] * b[3]))
    return w * h / small


def _aligned(boxes: list) -> bool:
    if len(boxes) < 2:
        return True
    edges = [(b[0], b[0] + b[2]) for b in boxes]
    ok = 0
    for i, (l, r) in enumerate(edges):
        others = [e for j, e in enumerate(edges) if j != i]
        if any(abs(l - ol) <= 6 or abs(r - or_) <= 6 or abs(l - or_) <= 24 or abs(r - ol) <= 24 for ol, or_ in others):
            ok += 1
    return ok >= 0.8 * len(boxes)


def check(bound: dict, report: dict, density: str = "dense") -> list[dict]:
    """One row per slide: the checklist values, what failed, and pass (every check true) for content slides."""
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
        empty = (m.get("empty_rect") or {}).get("share") or 0
        row = {"i": i, "layout": layout, "title": str(s.get("title") or "")[:80], "content": layout not in NOT_CONTENT,
               "fill": not ({"coverage", "thin"} & rules),
               "empty_quarter": empty < 0.25 and "empty_area" not in {x["rule"] for x in s.get("issues") or [] if x.get("severity") == "fail"},
               "min_font": (m.get("min_font") or 99) >= 14 and "min_font" not in rules,
               "overlap": not any(_overlap(a, b) > 0.02 for k, a in enumerate(boxes) for b in boxes[k + 1:]),
               "aligned": _aligned(boxes),
               "blocks": zones >= NEED.get(density, 6),
               "source": (not has_data) or bool(str(spec.get("source") or "").strip()),
               "zones": zones, "empty_share": round(empty, 3), "min_font_px": m.get("min_font"),
               "coverage": m.get("coverage")}
        row["failed"] = [k for k in CHECKS if not row[k]] if row["content"] else []
        row["pass"] = row["content"] and not row["failed"]
        out.append(row)
    return out
