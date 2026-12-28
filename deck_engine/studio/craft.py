"""Deterministic visual quality of a canvas page. The model explores; this keeps pages beautiful.

Used as harness check() in pagewise.compose, then the vision judge looks at JPEGs. No model here.
Scores 0-100. Names: alignment, spacing, hierarchy, density, readability, empty, clutter, consistency.
"""
from __future__ import annotations

GRID = 0.02


def area(b: dict) -> float:
    return max(0.0, float(b.get("w") or 0)) * max(0.0, float(b.get("h") or 0))


def content(boxes: list[dict]) -> list[dict]:
    return [b for b in boxes or [] if b.get("block") or b.get("role") in ("body", "chart", "table")]


def issues(boxes: list[dict], peers: list[list[dict]] | None = None) -> list[str]:
    """Named faults on one page. peers: other pages' boxes, for deck consistency."""
    out: list[str] = []
    body = content(boxes)
    if not body:
        return ["empty"]
    xs = sorted({round(float(b.get("x") or 0) / GRID) * GRID for b in body})
    ys = sorted({round(float(b.get("y") or 0) / GRID) * GRID for b in body})
    if len(body) >= 3 and (len(xs) > 5 or len(ys) > 6):
        out.append("alignment")
    gap_ok = True
    for i, a in enumerate(body):
        for b in body[i + 1:]:
            dx = max(0, max(a["x"] + a["w"], b["x"] + b["w"]) - min(a["x"], b["x"]))
            dy = max(0, max(a["y"] + a["h"], b["y"] + b["h"]) - min(a["y"], b["y"]))
            if dx < a["w"] + b["w"] - 0.005 and dy < a["h"] + b["h"] - 0.005:
                gx = min(abs((a["x"] + a["w"]) - b["x"]), abs((b["x"] + b["w"]) - a["x"]))
                gy = min(abs((a["y"] + a["h"]) - b["y"]), abs((b["y"] + b["h"]) - a["y"]))
                if 0 < min(gx, gy) < 0.015:
                    gap_ok = False
    if not gap_ok:
        out.append("spacing")
    main = max(body, key=area)
    if area(main) < 0.12:
        out.append("hierarchy")
    used = sum(area(b) for b in body)
    if used < 0.35:
        out.append("density")
    if used > 0.92:
        out.append("clutter")
    for b in boxes or []:
        if b.get("role") == "title" and float(b.get("h") or 0) < 0.05:
            out.append("readability")
            break
        if b.get("block") and float(b.get("h") or 0) < 0.07:
            out.append("readability")
            break
    if _empty_band(body):
        out.append("empty")
    if peers:
        gutters = [round(float((content(p) or [{}])[0].get("x") or 0.05), 2) for p in peers if content(p)]
        mine = round(float(body[0].get("x") or 0.05), 2)
        if gutters and sum(1 for g in gutters if abs(g - mine) > 0.06) > len(gutters) / 2:
            out.append("consistency")
    return list(dict.fromkeys(out))


def _empty_band(body: list[dict]) -> bool:
    """True when a third of the content band (y 0.18-1.0) has no box."""
    run = best = 0
    for i in range(4, 20):
        y = i / 20
        if any(float(b.get("y") or 0) <= y <= float(b.get("y") or 0) + float(b.get("h") or 0) for b in body):
            run = 0
        else:
            run += 1
            best = max(best, run)
    return best >= 7


def score(boxes: list[dict], peers: list[list[dict]] | None = None) -> tuple[int, list[str]]:
    bad = issues(boxes, peers)
    return max(0, 100 - 16 * len(bad)), bad


def deck_score(pages: list[dict]) -> int:
    rows = []
    boxes = [(p.get("own") or {}).get("boxes") or [] for p in pages]
    for i, b in enumerate(boxes):
        if not b:
            rows.append(70)
            continue
        n, _ = score(b, boxes[:i] + boxes[i + 1:])
        rows.append(n)
    return int(sum(rows) / len(rows)) if rows else 0


def layout_sig(pg: dict) -> str:
    """A short fingerprint of where boxes sit, so two designs can be told apart."""
    import hashlib
    import json
    boxes = (pg.get("own") or {}).get("boxes") or []
    if not boxes:
        return f"arrange-{int(pg.get('k') or 0)}"
    body = [(round(float(b.get("x") or 0), 2), round(float(b.get("y") or 0), 2),
             round(float(b.get("w") or 0), 2), round(float(b.get("h") or 0), 2),
             ((b.get("block") or {}).get("type") or b.get("role") or "")) for b in boxes]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]


def distinct(a: list[dict], b: list[dict]) -> bool:
    """True when at least half the pages sit differently."""
    if not a or len(a) != len(b):
        return True
    same = sum(layout_sig(x) == layout_sig(y) for x, y in zip(a, b))
    return same <= len(a) / 2
