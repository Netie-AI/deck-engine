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
FAIL = {"overlap", "offslide", "missing", "contrast", "readability", "empty"}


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
    if _empty_band(body) or _stretched_table(boxes or []):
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
        if _block_wont_fit(b):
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


def _block_wont_fit(b: dict) -> bool:
    """True when the engine would shrink inner text below 14px (budget at fit 0.85)."""
    blk = b.get("block") if isinstance(b.get("block"), dict) else {}
    if not blk:
        return False
    from . import budget
    st = budget.style_for({"pack": "hw-report", "density": "dense"})
    w_px = max(8.0, float(b.get("w") or 0) * 1920)
    h_px = max(8.0, float(b.get("h") or 0) * 1080)
    t = blk.get("type")
    if t == "cards":
        items = [it if isinstance(it, dict) else {"title": str(it)} for it in (blk.get("items") or [])]
        if not items:
            return False
        blob = "".join(str(it.get("title") or "") + str(it.get("text") or "") for it in items)
        geo = budget.cards_block(items, w_px, h_px, st, budget.is_cjk(blob))
        for k, it in enumerate(items):
            cap = geo["per_card"][k]
            if budget._len(it.get("text")) > cap["body"] or budget._len(it.get("title")) > cap["title"]:
                return True
            pts = it.get("points") or []
            if len(pts) > cap["points"]:
                return True
    elif t == "table":
        cols, rows = blk.get("columns") or [], blk.get("rows") or []
        cap = budget.table(w_px, h_px, st, False, max(len(cols), 1))
        if len(rows) > cap["rows"]:
            return True
    elif t in ("kpis", "kpi") and float(b.get("h") or 0) < 0.10:
        return True
    return False


def _cards_need_h(blk: dict, w_frac: float) -> float:
    items = [it if isinstance(it, dict) else {"title": str(it)} for it in (blk.get("items") or [])]
    if not items:
        return 0.16
    from . import budget
    st = budget.style_for({"pack": "hw-report", "density": "dense"})
    w_px = max(8.0, float(w_frac or 0.3) * 1920)
    blob = "".join(str(it.get("title") or "") + str(it.get("text") or "") for it in items)
    cjk = budget.is_cjk(blob)
    for h in (0.16, 0.20, 0.24, 0.28, 0.34, 0.42, 0.52, 0.62):
        geo = budget.cards_block(items, w_px, h * 1080, st, cjk)
        if all(budget._len(it.get("text")) <= geo["per_card"][k]["body"]
               and budget._len(it.get("title")) <= geo["per_card"][k]["title"]
               for k, it in enumerate(items)):
            return h
    return 0.52


def _v_overlap(a: dict, b: dict) -> bool:
    return not (float(a.get("y") or 0) + float(a.get("h") or 0) <= float(b.get("y") or 0) + 1e-3
                or float(b.get("y") or 0) + float(b.get("h") or 0) <= float(a.get("y") or 0) + 1e-3)


def _h_overlap(a: dict, b: dict) -> bool:
    return not (float(a.get("x") or 0) + float(a.get("w") or 0) <= float(b.get("x") or 0) + 1e-3
                or float(b.get("x") or 0) + float(b.get("w") or 0) <= float(a.get("x") or 0) + 1e-3)


def _grow_w(b: dict, boxes: list[dict], need: float) -> None:
    x, w = float(b.get("x") or 0), float(b.get("w") or 0)
    extra = need - w
    if extra <= 0:
        return
    right = x + w
    nbrs = [o for o in boxes if o is not b and _v_overlap(b, o) and float(o.get("x") or 0) >= right - 0.02]
    room = min((float(o["x"]) - right for o in nbrs), default=0.96 - right)
    take = min(extra, max(0.0, room - 0.02))
    if take > 0:
        b["w"] = round(w + take, 4)
        extra -= take
        right = float(b["x"]) + float(b["w"])
    if extra <= 0.001:
        return
    if nbrs:
        o = min(nbrs, key=lambda n: float(n.get("x") or 0))
        ox, ow = float(o.get("x") or 0), float(o.get("w") or 0)
        gap = extra + 0.02
        shift = min(gap, max(0.0, ow - 0.20))
        o["x"] = round(ox + shift, 4)
        o["w"] = round(max(0.18, ow - shift), 4)
        b["w"] = round(min(need, float(o["x"]) - 0.02 - x), 4)
    else:
        b["w"] = round(min(need, 0.96 - x), 4)


def _grow_h(b: dict, boxes: list[dict], need: float) -> None:
    y, h = float(b.get("y") or 0), float(b.get("h") or 0)
    extra = need - h
    if extra <= 0:
        return
    bot = y + h
    nbrs = [o for o in boxes if o is not b and _h_overlap(b, o) and float(o.get("y") or 0) >= bot - 0.02]
    room = min((float(o["y"]) - bot for o in nbrs), default=0.94 - bot)
    take = min(extra, max(0.0, room - 0.02))
    if take > 0:
        b["h"] = round(h + take, 4)
        extra -= take
        bot = float(b["y"]) + float(b["h"])
    if extra <= 0.001:
        return
    if nbrs:
        o = min(nbrs, key=lambda n: float(n.get("y") or 0))
        oy, oh = float(o.get("y") or 0), float(o.get("h") or 0)
        gap = extra + 0.02
        shift = min(gap, max(0.0, oh - 0.06))
        o["y"] = round(oy + shift, 4)
        o["h"] = round(max(0.05, oh - shift), 4)
        b["h"] = round(min(need, float(o["y"]) - 0.02 - y), 4)
    else:
        b["h"] = round(min(need, 0.94 - y), 4)


def mend(geom: list[dict], pg: dict | None = None) -> list[dict]:
    """Widen a too-narrow table, grow a box that cannot hold its text, reflow neighbours. Copy, not in-place."""
    boxes = [dict(b) for b in geom or []]
    blocks = (pg or {}).get("blocks") or []
    for b in boxes:
        blk = b.get("block") if isinstance(b.get("block"), dict) else {}
        if not blk and isinstance(b.get("i"), int) and 0 <= b["i"] < len(blocks):
            blk = blocks[b["i"]] if isinstance(blocks[b["i"]], dict) else {}
        form = str(b.get("form") or blk.get("type") or "")
        if form == "table" or blk.get("type") == "table":
            cols = len(blk.get("columns") or []) or 3
            need = max(0.28, 0.09 * cols)
            if float(b.get("w") or 0) < need:
                _grow_w(b, boxes, need)
        if form == "cards" or blk.get("type") == "cards":
            need_h = _cards_need_h(blk, float(b.get("w") or 0.3))
            if float(b.get("h") or 0) < need_h:
                _grow_h(b, boxes, need_h)
        if form in ("kpis", "tiles", "kpi") or blk.get("type") in ("kpis", "kpi"):
            n = max(1, len(blk.get("items") or []))
            need_h = 0.12 if n <= 4 else 0.18
            if float(b.get("h") or 0) < need_h:
                _grow_h(b, boxes, need_h)
        if form == "table" or blk.get("type") == "table":
            rows = len(blk.get("rows") or []) or 3
            cap = 0.05 + 0.05 * rows
            if float(b.get("h") or 0) > cap + 0.08:
                b["h"] = round(cap, 4)
        role, px = str(b.get("role") or ""), float(b.get("size") or 0)
        if role in ("message", "subtitle", "takeaway") and (not px or px < 16):
            b["size"] = 16
        elif (role in CHROME or b.get("text")) and (not px or px < 14):
            b["size"] = 14
    body = [b for b in boxes if isinstance(b.get("i"), int) or b.get("role") in CHROME or b.get("form")]
    for i, a in enumerate(body):
        for b in body[i + 1:]:
            if not overlap(a, b):
                continue
            ay, ah = float(a.get("y") or 0), float(a.get("h") or 0)
            by, bh = float(b.get("y") or 0), float(b.get("h") or 0)
            if by >= ay:
                b["y"] = round(min(0.90, ay + ah + 0.02), 4)
                if float(b["y"]) + bh > 0.96:
                    b["h"] = round(max(0.04, 0.96 - float(b["y"])), 4)
            else:
                a["y"] = round(min(0.90, by + bh + 0.02), 4)
                if float(a["y"]) + ah > 0.96:
                    a["h"] = round(max(0.04, 0.96 - float(a["y"])), 4)
    return boxes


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
    """True when a quarter of the content band (y 0.20-1.0) has no box."""
    run = best = 0
    for i in range(4, 20):
        y = i / 20
        if any(float(b.get("y") or 0) <= y <= float(b.get("y") or 0) + float(b.get("h") or 0) for b in body):
            run = 0
        else:
            run += 1
            best = max(best, run)
    return best >= 5


def _stretched_table(boxes: list[dict]) -> bool:
    """True when a table box is tall enough that each row is a blank band."""
    for b in boxes:
        blk = b.get("block") if isinstance(b.get("block"), dict) else {}
        if not (blk.get("type") == "table" or b.get("form") == "table"):
            continue
        rows = len(blk.get("rows") or []) or 3
        if float(b.get("h") or 0) > 0.10 + 0.12 * rows:
            return True
    return False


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
