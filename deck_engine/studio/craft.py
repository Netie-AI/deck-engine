"""Deterministic visual quality of a canvas page. The model explores; this keeps pages beautiful.

Used as harness check() in pagewise.compose, then the vision judge looks at JPEGs. No model here.
Scores 0-100. A single fail-class fault (overlap, off-slide, missing content, contrast, unreadability)
drops the score below the compose target. Names: alignment, spacing, hierarchy, density, readability,
empty, clutter, consistency, overlap, offslide, missing, contrast.
"""
from __future__ import annotations

from ..util import contrast, text_width

GRID = 0.02
CHROME = ("title", "subtitle", "message", "takeaway", "kicker", "source")
FAIL = {"overlap", "offslide", "missing", "contrast", "readability"}


def area(b: dict) -> float:
    return max(0.0, float(b.get("w") or 0)) * max(0.0, float(b.get("h") or 0))


def content(boxes: list[dict]) -> list[dict]:
    return [b for b in boxes or [] if b.get("block") or b.get("role") in CHROME or (b.get("text") and b.get("role") != "panel")]


def layout_boxes(boxes: list[dict]) -> list[dict]:
    """Boxes that shape the page, including unbound `i`/`form` blocks (own.boxes before bind)."""
    return [b for b in boxes or [] if b.get("block") or isinstance(b.get("i"), int) or b.get("form")
            or b.get("role") in CHROME]


def _is_text(b: dict) -> bool:
    return bool(b.get("text") or b.get("role") in CHROME)


def issues(boxes: list[dict], peers: list[list[dict]] | None = None, need: list[str] | None = None, n_blocks: int | None = None) -> list[str]:
    """Named faults on one page. peers: other pages' boxes, for deck consistency."""
    out: list[str] = []
    body = layout_boxes(boxes) or content(boxes)
    if not body:
        return ["empty", "missing"]
    roles = {str(b.get("role") or "") for b in boxes or []}
    if need:
        if any(r not in roles for r in need):
            out.append("missing")
    if n_blocks is not None:
        got = sum(1 for b in boxes or [] if b.get("block") or isinstance(b.get("i"), int))
        if got < n_blocks:
            out.append("missing")
    for b in boxes or []:
        x, y, w, h = (float(b.get(k) or 0) for k in ("x", "y", "w", "h"))
        if x < -0.01 or y < -0.01 or x + w > 1.01 or y + h > 1.01:
            out.append("offslide")
            break
    hit = False
    for i, a in enumerate(body):
        for b in body[i + 1:]:
            if overlap(a, b):
                hit = True
    if hit:
        out.append("overlap")
    xs = sorted({round(float(b.get("x") or 0) / GRID) * GRID for b in body})
    ys = sorted({round(float(b.get("y") or 0) / GRID) * GRID for b in body})
    if len(body) >= 3 and (len(xs) > 5 or len(ys) > 6):
        out.append("alignment")
    gap_ok = True
    for i, a in enumerate(body):
        for b in body[i + 1:]:
            if overlap(a, b):
                continue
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
    if _unreadable(boxes or []):
        out.append("readability")
    if _poor_contrast(boxes or []):
        out.append("contrast")
    if _empty_band(body):
        out.append("empty")
    if peers:
        gutters = [round(float((content(p) or [{}])[0].get("x") or 0.05), 2) for p in peers if content(p)]
        mine = round(float(body[0].get("x") or 0.05), 2)
        if gutters and sum(1 for g in gutters if abs(g - mine) > 0.06) > len(gutters) / 2:
            out.append("consistency")
    return list(dict.fromkeys(out))


def overlap(a: dict, b: dict, slack: float | None = None) -> bool:
    """True when two boxes collide. Chrome/text uses slack 0 so a 0.005 overlap is a fail.
    1e-4 covers float noise and a shared edge; those are not a collision."""
    if slack is None:
        slack = 0.0 if _is_text(a) or _is_text(b) else 0.01
    slack = max(float(slack), 1e-4)
    return not (a["x"] + a["w"] <= b["x"] + slack or b["x"] + b["w"] <= a["x"] + slack
                or a["y"] + a["h"] <= b["y"] + slack or b["y"] + b["h"] <= a["y"] + slack)


def _overlap(a: dict, b: dict) -> bool:
    return overlap(a, b)


def _unreadable(boxes: list[dict]) -> bool:
    for b in boxes:
        px = float(b.get("size") or (28 if b.get("role") == "title" else 18 if b.get("text") else 0))
        prose = b.get("role") in ("message", "subtitle", "takeaway")
        if b.get("text") and px and px < (16 if prose else 14):
            return True
        blk = b.get("block") if isinstance(b.get("block"), dict) else {}
        if (blk or b.get("form") == "table") and float(b.get("h") or 0) < 0.07:
            return True
        if (blk.get("type") == "table" or b.get("form") == "table"):
            cols = len(blk.get("columns") or []) or 3
            if float(b.get("w") or 0) < max(0.28, 0.09 * cols):
                return True
        text = str(b.get("text") or "")
        if not text or not px:
            continue
        w_px = max(8.0, float(b.get("w") or 0) * 1920)
        h_px = max(8.0, float(b.get("h") or 0) * 1080)
        lines = max(1.0, h_px / (px * 1.25))
        if text_width(text, px, bool(b.get("bold"))) / lines > w_px * 1.08:
            return True
    return False


def _poor_contrast(boxes: list[dict]) -> bool:
    for b in boxes:
        fg = b.get("color")
        bg = b.get("fill") or b.get("backing")
        if not fg or not bg:
            continue
        try:
            if contrast(str(fg), str(bg)) < 4.5:
                return True
        except (TypeError, ValueError):
            continue
    return False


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


def score(boxes: list[dict], peers: list[list[dict]] | None = None, need: list[str] | None = None, n_blocks: int | None = None) -> tuple[int, list[str]]:
    bad = issues(boxes, peers, need, n_blocks)
    fails = sum(1 for x in bad if x in FAIL)
    warns = len(bad) - fails
    return max(0, 100 - 35 * fails - 10 * warns), bad


def deck_score(pages: list[dict]) -> int:
    rows = []
    boxes = [_own_boxes(p) for p in pages]
    for i, b in enumerate(boxes):
        if not b:
            rows.append(70)
            continue
        n, _ = score(b, boxes[:i] + boxes[i + 1:])
        rows.append(n)
    return int(sum(rows) / len(rows)) if rows else 0


def _own_boxes(pg: dict) -> list[dict]:
    return (pg.get("own") or {}).get("boxes") or []


def skeleton(pg: dict) -> tuple:
    """Layout structure only: quantized boxes of content and title, not fills. A 0.01 shift is the same."""
    boxes = layout_boxes(_own_boxes(pg))
    if not boxes:
        return ("arrange", int(pg.get("k") or 0))
    title = next((b for b in boxes if b.get("role") == "title"), {})
    tq = (round(float(title.get("x") or 0) * 4), round(float(title.get("y") or 0) * 4))
    parts = []
    for b in boxes:
        tag = str(b.get("form") or (b.get("block") or {}).get("type") or
                  (f"i{b['i']}" if isinstance(b.get("i"), int) else "") or "")
        if not tag:
            continue
        parts.append((round(float(b.get("x") or 0) * 6), round(float(b.get("y") or 0) * 6),
                      round(float(b.get("w") or 0) * 6), round(float(b.get("h") or 0) * 6), tag[:12]))
    cols = len({p[0] for p in parts}) if parts else 0
    return (tq, cols, tuple(sorted(parts)))


def layout_sig(pg: dict) -> str:
    return str(skeleton(pg))


def distinct(a: list[dict], b: list[dict]) -> bool:
    """True when at least half the pages have a visibly different skeleton (not a 0.01 nudge)."""
    if not a or len(a) != len(b):
        return True
    same = sum(skeleton(x) == skeleton(y) for x, y in zip(a, b))
    return same <= len(a) / 2
