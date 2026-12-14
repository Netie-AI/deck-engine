"""Archetypes: where blocks go. Every archetype computes absolute boxes on the 1920x1080 canvas,
so charts are drawn at their real size and the PPTX exporter gets exact positions.

Seeded art direction lives here: side swaps, column ratios, cover and section compositions.
The pack limits the options; the seed picks among them."""
from __future__ import annotations

import base64
import math
from pathlib import Path

from . import blocks as B
from .util import SLIDE_W, SLIDE_H, Rng, esc, rich, est_lines, hex_rgb

CONTENT = ("auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework",
           "diagram_side", "columns", "grid", "split", "stack", "panels")
FULL = ("cover", "section", "statement", "agenda", "closing", "quote", "canvas")
ARCHETYPES = CONTENT + FULL

FAMILY = {  # visual family, used by the rhythm rule (no three in a row)
    "dashboard": "dashboard", "exhibits": "evidence", "chart_drivers": "evidence", "table": "table",
    "spotlight": "image", "framework": "diagram", "diagram_side": "diagram", "columns": "grid",
    "grid": "grid", "split": "split", "stack": "split", "panels": "panels", "cover": "cover", "section": "transition",
    "statement": "statement", "agenda": "toc", "closing": "closing", "quote": "statement", "canvas": "canvas",
}


# ---------------------------------------------------------------- frame

def head_height(slide, st, width) -> float:
    t = st.t
    h = 0.0
    if slide.get("kicker") and st.title_style in ("kicker", "band"):
        h += t["small"] * 1.5 + 8
    if st.title_style == "band":
        h += 34
    lines = min(2, est_lines(slide.get("title", ""), t["title"], width, bold=True))
    h += lines * t["title"] * 1.18
    if slide.get("subtitle"):
        h += 8 + est_lines(slide["subtitle"], t["subtitle"], width) * t["subtitle"] * 1.4
    h += {"rule": 22, "bar": 14, "plain": 10, "kicker": 12, "band": 18}.get(st.title_style, 12)
    return h


LOGO_HEAD = (180, 44)    # max logo box in the title row, px
LOGO_FOOT = (140, 26)
LOGO_COVER = (300, 72)


def logo_place(st) -> str:
    """Where the brand logo goes on content slides: top-right (default), footer, or none."""
    if not st.logo:
        return "none"
    return st.brand.get("logo_place") or "top-right"


def logo_box_w(st, max_wh) -> float:
    from .brand import logo_box
    return logo_box(st.logo, *max_wh)[0] if st.logo else 0


def logo_img(st, max_wh, cls="brand-logo", style="") -> str:
    from .brand import logo_box
    w, h = logo_box(st.logo, *max_wh)
    return (f'<img class="{cls}" data-x="image" data-kind="logo" data-path="{st.logo["data_uri"]}" src="{st.logo["data_uri"]}" '
            f'alt="{esc(st.brand.get("name", "logo"))}" style="width:{w:.0f}px;height:{h:.0f}px;{style}">')


def frame(slide, st):
    m = st.margin
    my = st.pack.get("margin_y")   # a pack may set its own top and bottom margin (hw-report: 52 over 90 at the sides)
    top = my if my else m * (0.6 if st.density == "packed" else 0.75 if st.density == "dense" else 0.85)
    right_reserved = 0
    if st.chrome.get("tabs_bar"):
        pass   # the tabs sit in a slim bar above the head, the title keeps the full width
    elif st.chrome.get("tabs") and slide.get("_tabs"):
        right_reserved = 120 * len(slide["_tabs"]) + 20
    elif slide.get("kicker") and st.title_style in ("plain", "rule", "bar"):
        right_reserved = 280
    if logo_place(st) == "top-right" and not (st.chrome.get("tabs") and slide.get("_tabs")):
        right_reserved = max(right_reserved, LOGO_HEAD[0] + 24 + (300 if slide.get("kicker") and st.title_style in ("plain", "rule", "bar") else 0))
    title_w = SLIDE_W - 2 * m - right_reserved
    hh = head_height(slide, st, title_w)
    foot_h = 34
    body_y = top + hh + st.gap * 0.6
    msg = None
    mh = msg_height(slide, st, SLIDE_W - 2 * m)
    if mh:
        msg = (m, body_y, SLIDE_W - 2 * m, mh)
        body_y += mh + st.gap * 0.8
    bottom = my * 0.7 if my else max(m * 0.62, 40)
    body_bottom = SLIDE_H - bottom - foot_h
    return {"head": (m, top, SLIDE_W - 2 * m, hh), "title_w": title_w, "msg": msg,
            "body": (m, body_y, SLIDE_W - 2 * m, body_bottom - body_y),
            "foot": (m, SLIDE_H - bottom - 22, SLIDE_W - 2 * m, 30)}


MSG_LABEL_W = 150  # px kept for the key-message label ("Key message", 核心观点)


def msg_height(slide, st, width) -> float:
    """The key-message bar under the title: one sentence that says what the page proves."""
    if not slide.get("message"):
        return 0.0
    label_w = MSG_LABEL_W if slide.get("message_label", True) != "" else 0
    lines = min(3, est_lines(slide["message"], st.t["body"], width - label_w - 64, bold=True))
    return lines * st.t["body"] * 1.4 + 26


# ---------------------------------------------------------------- helpers

def hsplit(box, fracs, gap):
    x, y, w, h = box
    avail = w - gap * (len(fracs) - 1)
    tot = sum(fracs)
    out = []
    for f in fracs:
        ww = avail * f / tot
        out.append((x, y, ww, h))
        x += ww + gap
    return out


EXHIBITS = ("chart", "diagram")
PLOT_MIN = 184       # px of plot a chart needs to read: 280 with a panel title, padding and border
PLOT_READ = 115      # px of plot inside the chart's own legend, labels and axis titles (a plain column chart
                     # spends 65-69px on them, so PLOT_MIN holds about this much plot)
SHAPES_MIN = 250     # px a cycle, pyramid, funnel, matrix or house needs inside its panel
DONOR_MIN = 220      # other blocks that give height to notes keep at least this much
GIVER_MIN = 120      # notes, tables and cards give way to an exhibit down to this (their text fits by shrinking)


def floor_height(b, w, st) -> float:
    """The least height an exhibit can be drawn at and still read, panel chrome included: a chart
    keeps PLOT_MIN (280px with a title), more when its legend, value labels or axis titles leave under
    PLOT_READ of plot inside it, a process or layers diagram the height its steps
    and items need, other frameworks SHAPES_MIN. A chart's takeaway line comes on top of its plot (a
    takeaway taken out of the plot left 130px and flat bars); a diagram's comes out of its shapes.
    0 for notes, tables and cards: they fit by shrinking."""
    t = b.get("type")
    if t not in EXHIBITS:
        return 0.0
    chrome = 1000 - B.panel_inner(b if t == "chart" else {**b, "takeaway": None}, w, 1000, st)[1]   # head, padding, border
    if t == "diagram" and b.get("diagram") in ("process", "layers"):
        content = B.min_height(b, w, st) - (B.PANEL_HEAD if b.get("title") else 0)
    else:
        content = SHAPES_MIN
        if t == "chart":   # a legend, value labels or axis titles come out of the plot: count them
            from . import charts
            content = max(PLOT_MIN, PLOT_READ + charts.plot_overhead(b, B.panel_inner(b, w, 1000, st)[0], st))
    return content + chrome


def _shift(heights, takers, givers, floors):
    """Move height from givers (down to their floors) to takers (up to their targets), pro rata."""
    for i, target in takers.items():
        short = target - heights[i]
        spare = sum(heights[j] - floors[j] for j in givers if heights[j] > floors[j])
        take = min(short, spare)
        if take <= 0:
            continue
        for j in givers:
            if heights[j] > floors[j]:
                heights[j] -= take * (heights[j] - floors[j]) / spare
        heights[i] += take


def _squeeze(amounts, floors, room):
    """Scale amounts down so they sum to room; each keeps its floor while the floors fit."""
    base = {k: min(floors.get(k, 0), v) for k, v in amounts.items()}
    fb = sum(base.values())
    if fb >= room:
        tot = sum(amounts.values()) or 1
        return {k: v * room / tot for k, v in amounts.items()}
    extra = sum(v - base[k] for k, v in amounts.items()) or 1
    return {k: base[k] + (v - base[k]) * (room - fb) / extra for k, v in amounts.items()}


def vstack(blist, box, st):
    """Stack blocks vertically. Fixed blocks (kpis, callout) get what they need; flexible blocks
    share the rest by weight. Charts and diagrams are first raised to the height they read at
    (floor_height); notes, tables and cards then take what they need from what is left."""
    x, y, w, h = box
    gap = st.gap
    fixed = {i: B.min_height(b, w, st) for i, b in enumerate(blist) if b["type"] in ("kpis", "callout") or b.get("fixed")}
    flex = [i for i in range(len(blist)) if i not in fixed]
    remain = h - sum(fixed.values()) - gap * (len(blist) - 1)
    wts = {i: blist[i].get("weight", 1) for i in flex}
    if flex:
        need = {i: B.min_height(blist[i], w, st) for i in flex if blist[i]["type"] in ("bullets", "text", "table", "events", "cards")}
        floors = {i: max(DONOR_MIN, floor_height(blist[i], w, st)) if i not in need else GIVER_MIN for i in flex}
        tot_w = sum(wts.values())
        heights = {i: remain * wts[i] / tot_w for i in flex}
        # an exhibit below its floor takes height from the notes, tables and cards in the stack
        low = {i: floors[i] for i in flex if blist[i]["type"] in EXHIBITS and heights[i] < floors[i]}
        _shift(heights, low, list(need), floors)
        # give text-like blocks at least their estimated need when exhibits can spare it
        _shift(heights, {i: nh for i, nh in need.items() if heights[i] < nh and "weight" not in blist[i]},
               [j for j in flex if j not in need], floors)
        # a table never gets more height than its rows use while a chart or text beside it can take the rest
        takers = [j for j in flex if blist[j]["type"] != "table"]
        for i in flex:
            if blist[i]["type"] == "table" and "weight" not in blist[i] and takers:
                nh = B.min_height(blist[i], w, st)
                if heights[i] > nh * 1.08:
                    extra = heights[i] - nh * 1.08
                    heights[i] -= extra
                    for j in takers:
                        heights[j] += extra / len(takers)
    if not flex and remain > 0:
        growers = [i for i in fixed if blist[i]["type"] == "kpis"]
        if growers:  # a column of KPI tiles fills the column
            for i in growers:
                fixed[i] += remain / len(growers)
        else:       # nothing can grow: centre the stack instead of leaving a hole at the bottom
            y += remain / 2
    out = []
    for i, b in enumerate(blist):
        hh = fixed.get(i) if i in fixed else heights[i]
        out.append((x, y, w, hh, b))
        y += hh + gap
    return out


def rng_for(st, slide):
    return Rng(slide["seed"]) if slide.get("seed") is not None else st.rng


def _pick(st, key, opts, slide):
    v = slide.get("variant", {}).get(key) if isinstance(slide.get("variant"), dict) else None
    return v if v is not None else rng_for(st, slide).pick(f"{key}:{slide.get('_i')}", opts)


# ---------------------------------------------------------------- auto chooser

def choose(slide) -> str:
    bl = slide.get("blocks", [])
    types = [b["type"] for b in bl]
    charts = [b for b in bl if b["type"] == "chart"]
    if "image_cards" in types or (("image" in types) and len(bl) >= 3):
        return "spotlight"
    if any(b["type"] == "diagram" and b.get("diagram") == "house" for b in bl):
        return "framework"
    if "kpis" in types and len(bl) >= 2:
        return "dashboard"
    if "cards" in types:
        return "stack"   # a card row reads across the page: exhibits above it, the takeaway under it
    if len(charts) >= 3:
        return "exhibits"
    if "diagram" in types:
        return "diagram_side" if len(bl) > 1 else "framework"
    if len(charts) == 1 and "bullets" in types and len(bl) <= 3:
        return "chart_drivers"
    if types and types[0] == "table" and len([t for t in types if t != "callout"]) == 1:
        return "table"
    core = [t for t in types if t != "callout"]
    if sorted(core) == ["chart", "table"]:
        t = next(b for b in bl if b["type"] == "table")
        if len(t.get("rows", [])) + (1 if t.get("total") else 0) <= 6:
            return "stack"  # a short table beside a chart leaves half its card empty; put it under the chart
    if len(core) in (3, 4) and len(set(core)) == 1:
        return "columns"
    if len(core) == 2:
        return "split"
    if len(core) >= 4:
        return "grid"
    return "stack"


# ---------------------------------------------------------------- content archetypes

def _peel_callout(bl, box, st):
    """Callouts go to the bottom, full width (the takeaway). `at: "top"` makes one the lead band instead."""
    calls = [b for b in bl if b["type"] == "callout"]
    rest = [b for b in bl if b["type"] != "callout"]
    x, y, w, h = box
    placed = []
    for c in [c for c in calls if c.get("at") == "top"]:
        ch = B.min_height(c, w, st)
        placed.append((x, y, w, ch, c))
        y += ch + st.gap
        h -= ch + st.gap
    for c in reversed([c for c in calls if c.get("at") != "top"]):
        ch = B.min_height(c, w, st)
        placed.append((x, y + h - ch, w, ch, c))
        h -= ch + st.gap
    return rest, (x, y, w, h), placed


def L_dashboard(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    x, y, w, h = box
    k = [b for b in bl if b["type"] == "kpis"]
    rest = [b for b in bl if b["type"] != "kpis"]
    if k:
        kh = B.min_height(k[0], w, st)
        out.append((x, y, w, kh, k[0]))
        y += kh + st.gap
        h -= kh + st.gap
    if not rest:
        return out
    main, side = rest[0], rest[1:]
    if not side:
        out.append((x, y, w, h, main))
        return out
    ratio = _pick(st, "dash_ratio", [0.62, 0.64, 0.58], s)
    left_main = _pick(st, "dash_side", [True, True, False], s)
    a, b = hsplit((x, y, w, h), [ratio, 1 - ratio] if left_main else [1 - ratio, ratio], st.gap)
    mbox, sbox = (a, b) if left_main else (b, a)
    out.append((*mbox, main))
    out += vstack(side, sbox, st)
    return out


def L_exhibits(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    charts = [b for b in bl if b["type"] in ("chart", "image", "diagram")]
    if not charts:   # no picture-like exhibit: the tables are the exhibits (or the last block)
        charts = [b for b in bl if b["type"] == "table"] or bl[-1:]
    rail = [b for b in bl if b not in charts]
    x, y, w, h = box
    if rail:
        rw = w * _pick(st, "rail", [0.26, 0.28], s)
        left = _pick(st, "rail_side", [True, True, False], s)
        r_box = (x, y, rw, h) if left else (x + w - rw, y, rw, h)
        g_box = (x + rw + st.gap, y, w - rw - st.gap, h) if left else (x, y, w - rw - st.gap, h)
        out += vstack(rail, r_box, st)
    else:
        g_box = box
    n = len(charts)
    cols = 1 if n == 1 else 2 if n in (2, 4) else 3
    rows = math.ceil(n / cols)
    gx, gy, gw, gh = g_box
    cw = (gw - st.gap * (cols - 1)) / cols
    ch = (gh - st.gap * (rows - 1)) / rows
    for i, c in enumerate(charts):
        r, q = divmod(i, cols)
        out.append((gx + q * (cw + st.gap), gy + r * (ch + st.gap), cw, ch, c))
    return out


def L_chart_drivers(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    main = next((b for b in bl if b["type"] in ("chart", "table", "diagram", "image")), bl[0])
    side = [b for b in bl if b is not main]
    ratio = _pick(st, "cd_ratio", [0.6, 0.62, 0.56], s)
    left = _pick(st, "cd_side", [True, True, False], s)
    a, b = hsplit(box, [ratio, 1 - ratio] if left else [1 - ratio, ratio], st.gap * 1.4)
    mb, sb = (a, b) if left else (b, a)
    out.append((*mb, main))
    for b_ in side:
        if b_["type"] == "bullets" and st.card not in ("none",):
            b_.setdefault("cards", True)
            b_.setdefault("panel", False)
    out += vstack(side, sb, st)
    return out


def L_table(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    t = bl[0]
    others = bl[1:]
    if others:
        a, b = hsplit(box, [0.72, 0.28], st.gap)
        out.append((*a, t))
        out += vstack(others, b, st)
    else:
        out.append((*box, t))
    return out


def L_spotlight(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    imgs = [b for b in bl if b["type"] == "image"]
    cards = [b for b in bl if b["type"] == "image_cards"]
    if not imgs and not cards and isinstance(s.get("image"), dict) and (s["image"].get("src") or s["image"].get("art")):
        imgs = [{**s["image"], "type": "image"}]   # a slide-level picture (the cover form) is the spotlight's picture
    if not imgs and not cards:
        return out + vstack(bl, box, st)           # nothing to spotlight: no empty picture column
    texts = [b for b in bl if b["type"] in ("text", "bullets", "events")]
    rest = [b for b in bl if b not in imgs + cards + texts]
    ratio = _pick(st, "sp_ratio", [0.42, 0.40, 0.45], s)
    left_img = _pick(st, "sp_side", [True, True, False], s)
    a, b = hsplit(box, [ratio, 1 - ratio] if left_img else [1 - ratio, ratio], st.gap * 1.3)
    lb, rb = (a, b) if left_img else (b, a)
    lx, ly, lw, lh = lb
    # text goes under the picture only when the other column has blocks of its own to hold; beside a lone
    # KPI strip it joins that column, so neither column is one block stretched over the full height
    if imgs and texts and len(cards + rest) >= 2:
        th = max(B.min_height(t, (lw - st.gap) / len(texts), st) for t in texts[:2])
        th = min(max(th, lh * 0.28), lh * 0.45)
        out.append((lx, ly, lw, lh - th - st.gap, imgs[0]))
        cols = hsplit((lx, ly + lh - th, lw, th), [1] * min(2, len(texts)), st.gap)
        for c, t in zip(cols, texts[:2]):
            out.append((*c, t))
        texts = texts[2:]
    elif imgs:
        out.append((*lb, imgs[0]))
    right = cards + rest + texts + imgs[1:]
    if right:
        for r_ in right:
            if r_["type"] == "image_cards":
                r_.setdefault("weight", 1.15)
        out += vstack(right, rb, st)
    return out


def L_framework(s, box, st):
    """One framework across the body. More blocks stack under it (never dropped): a process over a
    house, a framework over a table."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    if len(bl) == 1:
        return out + [(*box, bl[0])]
    return out + vstack(bl, box, st)


def L_diagram_side(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    main = next((b for b in bl if b["type"] == "diagram"), bl[0])
    side = [b for b in bl if b is not main]
    ratio = _pick(st, "ds_ratio", [0.56, 0.6, 0.52], s)
    left = _pick(st, "ds_side", [True, False], s)
    a, b = hsplit(box, [ratio, 1 - ratio] if left else [1 - ratio, ratio], st.gap * 1.5)
    mb, sb = (a, b) if left else (b, a)
    out.append((*mb, main))
    if side:
        out += vstack(side, sb, st)
    return out


def L_columns(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    for i, b in enumerate(bl):
        if st.card == "strip" and not b.get("num"):
            b.setdefault("num", f"{i + 1:02d}")
        if b["type"] == "bullets" and st.card != "none" and len(b.get("items", [])) <= 5:
            b.setdefault("cards", True)  # tall columns: items become tiles that share the height
    for c, b in zip(hsplit(box, [b.get("weight", 1) for b in bl], st.gap), bl):
        out.append((*c, b))
    return out


def L_grid(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    n = len(bl)
    cols = 2 if n <= 4 else 3
    rows = math.ceil(n / cols)
    x, y, w, h = box
    rh = (h - st.gap * (rows - 1)) / rows
    for r in range(rows):
        row = bl[r * cols:(r + 1) * cols]
        for c, b in zip(hsplit((x, y + r * (rh + st.gap), w, rh), [b.get("weight", 1) for b in row], st.gap), row):
            out.append((*c, b))
    return out


def L_split(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    if len(bl) == 1:
        return out + [(*box, bl[0])]
    wts = [b.get("weight") for b in bl[:2]]
    if None in wts:
        r = _pick(st, "split", [0.5, 0.56, 0.44], s)
        wts = [r, 1 - r]
    left, right = hsplit(box, wts, st.gap * 1.4)
    out.append((*left, bl[0]))
    out += vstack(bl[1:], right, st)   # blocks after the second stack in the right column, never dropped
    return out


def L_stack(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    return out + vstack(bl, box, st)


FITTED = ("bullets", "text", "events", "table", "kpis", "cards")  # take the height they need; exhibits take the rest


def L_panels(s, box, st):
    """Side-by-side panels, each one a stack: the exhibit on top, its reading notes under it.
    A block's `col` (0, 1, 2) picks its panel; `col_weight` on a panel's first block sets its width.
    Notes and tables get the height they need (at most 45% of the panel); charts and diagrams share the rest."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    strip = [b for b in bl if b["type"] == "kpis" and "col" not in b]  # a KPI strip without `col` spans the page
    if strip:
        x, y, w, h = box
        kh = B.min_height(strip[0], w, st)
        out.append((x, y, w, kh, strip[0]))
        box = (x, y + kh + st.gap, w, h - kh - st.gap)
        bl = [b for b in bl if b is not strip[0]]
    cols = sorted({b.get("col", 0) for b in bl})
    groups = [[b for b in bl if b.get("col", 0) == c] for c in cols]
    for (x, y, w, h), g in zip(hsplit(box, [g[0].get("col_weight", 1) for g in groups], st.gap), groups):
        hard = lambda b: b["type"] in ("table", "diagram")   # cannot reflow: needs its rows
        fitted = [b for b in g if b["type"] in FITTED or (b["type"] == "diagram" and b.get("diagram") in ("process", "layers"))]
        k = 1.15 if st.density == "packed" else 1.4   # packed: notes sit tight, the freed height carries more zones
        need = {id(b): min(h * (0.62 if hard(b) else 0.45), B.min_height(b, w - 40, st) * (1.0 if hard(b) else k) + (44 if hard(b) else 56))
                for b in fitted}
        rest = [b for b in g if id(b) not in need]
        avail = h - st.gap * (len(g) - 1)
        if rest:      # exhibits keep their floor (a chart with a title 280px), at least 240px each
            room = avail - sum(max(240, floor_height(b, w, st)) for b in rest)
            if fitted:
                room = max(room, avail * 0.25)   # exhibits that cannot all fit still leave the notes a quarter
        else:         # a panel without an exhibit: the last block takes what is left, never less than it needs
            room = avail
        tot_need = sum(need.values())
        if tot_need > room > 0:   # blocks that cannot reflow keep their height: a process or layers diagram its steps,
            # a table or timeline its rows; notes scale. When those alone do not fit, all scale alike.
            # Next to a chart a table gives up to 15% (its type shrinks to fit) so the chart keeps a plot that reads.
            give = 0.85 if rest else 1.0
            keep = {id(b): (need[id(b)] * give if b["type"] in ("table", "events") else floor_height(b, w, st)) for b in fitted}
            need = _squeeze(need, keep, room)
        if not rest:
            last = g[-1]
            need[id(last)] += avail - sum(need.values())
        free = avail - sum(need.values())
        tot = sum(b.get("weight", 1) for b in rest) or 1
        for b in g:
            bh = need.get(id(b)) or free * b.get("weight", 1) / tot
            out.append((x, y, w, bh, b))
            y += bh + st.gap
    return out


CONTENT_FN = {"dashboard": L_dashboard, "exhibits": L_exhibits, "chart_drivers": L_chart_drivers, "table": L_table,
              "spotlight": L_spotlight, "framework": L_framework, "diagram_side": L_diagram_side, "columns": L_columns,
              "grid": L_grid, "split": L_split, "stack": L_stack, "panels": L_panels}


def place(slide, st):
    layout = slide.get("layout", "auto")
    if layout == "auto":
        layout = choose(slide)
    fr = frame(slide, st)
    return layout, fr, _snug(CONTENT_FN[layout](slide, fr["body"], st), st)


SNUG = 1.7   # a content-sized block given more than this times what it draws is sized to it


def _snug(placed, st):
    """A process row, a layers stack or a timeline draws its steps at the top of its box. Given far more
    height than that, the box and its panel stand mostly empty (a short process row in a page-tall grey
    panel). Size such a block to what it draws, with some air, and centre it in the space it was given;
    the empty-area check still sees the space, so a model repair can fill it with content."""
    out = []
    for x, y, w, h, b in placed:
        t = b.get("type")
        if t == "timeline" or (t == "diagram" and b.get("diagram") in ("process", "layers")):
            need = B.min_height(b, w, st) * 1.35
            if need > 0 and h > need * SNUG:
                nh = max(need, h * 0.5)
                y, h = y + (h - nh) / 2, nh
        out.append((x, y, w, h, b))
    return out


# ---------------------------------------------------------------- full-bleed archetypes

META_LABELS = {"org": ("单位", "Organisation"), "dept": ("部门", "Department"), "department": ("部门", "Department"),
               "date": ("日期", "Date"), "author": ("汇报人", "Presenter"), "presenter": ("汇报人", "Presenter"),
               "by": ("汇报人", "Presenter"), "place": ("地点", "Place"), "version": ("版本", "Version")}


def meta_cells(meta) -> list[dict]:
    """Cover meta as cells [{value, label}]. Also takes the forms callers write by habit: a dict
    ({org, date}) or plain strings, so a cover never crashes on its meta row."""
    if isinstance(meta, dict):
        zh = any("一" <= ch <= "鿿" for v in meta.values() for ch in str(v))
        return [{"value": str(v), "label": META_LABELS.get(k, (k, k))[0 if zh else 1]}
                for k, v in meta.items() if isinstance(v, (str, int, float)) and str(v).strip() and k != "cover_photo"]
    if isinstance(meta, (list, tuple)):
        out = []
        for m in meta:
            if isinstance(m, dict):
                out.append({"value": str(m.get("value", "")), "label": str(m.get("label", ""))})
            elif isinstance(m, (str, int, float)):
                out.append({"value": str(m), "label": ""})
        return out
    return [{"value": str(meta), "label": ""}] if isinstance(meta, (str, int, float)) and str(meta).strip() else []


def _meta_row(meta, color, muted, st):
    meta = meta_cells(meta)
    cells = "".join(f'<div class="cv-meta-cell"><div data-x="text" class="cv-meta-v">{esc(m.get("value", ""))}</div>'
                    f'<div data-x="text" class="cv-meta-l" style="color:{muted}">{esc(m.get("label", ""))}</div></div>' for m in meta)
    return f'<div class="cv-meta" style="color:{color}">{cells}</div>'


_PHOTOS: dict[str, str] = {}


def pack_photo(st, ctx) -> dict | None:
    """The pack's own cover photo (hero.photo, a CC0 file in assets/) when the deck asks for it with
    meta.cover_photo. It is read here and sent as a data: URI, so it works under the asset lock."""
    ph = st.hero.get("photo")
    if not ph or not (ctx.get("meta") or {}).get("cover_photo"):
        return None
    src = ph.get("src", "")
    if src not in _PHOTOS:
        f = (Path(__file__).resolve().parent.parent / "assets" / src).resolve()
        if f.suffix.lower() not in (".jpg", ".jpeg", ".png") or not f.is_file():
            return None
        mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
        _PHOTOS[src] = f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()
    return {**ph, "src": _PHOTOS[src]}


def _photo_or_own(s, st, ctx) -> dict | None:
    """The slide's own picture, unless it is drawn art and the deck asked for the pack's photo."""
    own = s.get("image") if isinstance(s.get("image"), dict) else None
    if own and own.get("src"):
        return own
    return pack_photo(st, ctx) or own


def F_cover(s, st, ctx):
    comp = s.get("variant", {}).get("cover") if isinstance(s.get("variant"), dict) else None
    allowed = st.hero.get("covers") or (["full-bleed", "split"] if st.hero.get("scrim") else ["split", "band", "type"])
    img = _photo_or_own(s, st, ctx)
    if img and img.get("tone") == "light" and not comp:
        comp = "wash"   # a bright photo: white wash on the text side, dark type
    comp = comp or rng_for(st, s).pick("cover", allowed)
    img = img or {"art": rng_for(st, s).pick("cover-art", st.hero.get("art", ["gradient"])), "hero": True}
    m = st.margin
    kicker = f'<div data-x="text" class="cv-kicker">{esc(s.get("kicker", ""))}</div>' if s.get("kicker") else ""
    title = f'<h1 data-x="text" class="cv-title">{rich(s.get("title", ""))}</h1>'
    sub = f'<div data-x="text" class="cv-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else ""
    brand_name = ctx["meta"].get("brand") or st.brand.get("name", "")
    brand = f'<div data-x="text" class="cv-brand">{esc(brand_name)}</div>' if brand_name else ""
    if st.logo and st.brand.get("logo_place") != "none":
        brand = f'<div class="cv-logo">{logo_img(st, LOGO_COVER)}</div>'
    conf = f'<div data-x="box" class="cv-conf">{esc(ctx["meta"].get("label", ""))}</div>' if ctx["meta"].get("label") else ""
    credit = f'<div data-x="text" class="cv-credit">{esc(img.get("credit", ""))}</div>' if img.get("credit") else ""
    meta = s.get("meta", [])
    if comp == "wash":
        im = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, "cv-bg")
        return (f'<div class="cv cv-wash">{im}<div data-x="pic" class="cv-wash-fade"></div>'
                f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.7:.0f}px">{brand}{conf}</div>'
                f'<div data-x="box" class="cv-accentbar" style="left:{m}px;top:{SLIDE_H * 0.30 - 30:.0f}px"></div>'
                f'<div class="cv-text dark" style="left:{m}px;top:{SLIDE_H * 0.30:.0f}px;width:{SLIDE_W * 0.52:.0f}px">{kicker}{title}{sub}</div>'
                f'<div style="position:absolute;left:{m}px;bottom:{m * 0.8:.0f}px;width:{SLIDE_W * 0.52:.0f}px">{_meta_row(meta, "var(--ink)", "var(--muted)", st)}</div>'
                f'<div style="position:absolute;right:{m}px;bottom:{m * 0.35:.0f}px">{credit}</div></div>')
    if comp == "full-bleed":
        im = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, "cv-bg")
        return (f'<div class="cv cv-full">{im}<div data-x="pic" class="cv-scrim"></div>'
                f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.7:.0f}px">{brand}{conf}</div>'
                f'<div class="cv-text" style="left:{m}px;top:{SLIDE_H * 0.30:.0f}px;width:{SLIDE_W * 0.56:.0f}px">{kicker}{title}{sub}</div>'
                f'<div style="position:absolute;left:{m}px;bottom:{m * 0.8:.0f}px;right:{m}px">{_meta_row(meta, "var(--hero-ink)", "rgba(255,255,255,.7)", st)}</div>'
                f'<div style="position:absolute;right:{m}px;bottom:{m * 0.35:.0f}px">{credit}</div></div>')
    if comp == "split":
        iw = SLIDE_W * 0.48
        im = B.img_tag(img, iw, SLIDE_H, st, ctx, "cv-side")
        return (f'<div class="cv cv-split"><div style="position:absolute;right:0;top:0">{im}</div>'
                f'<div class="cv-top" style="left:{m}px;width:{SLIDE_W - iw - 2 * m:.0f}px;top:{m * 0.8:.0f}px">{brand}{conf}</div>'
                f'<div class="cv-text dark" style="left:{m}px;top:{SLIDE_H * 0.28:.0f}px;width:{SLIDE_W - iw - 2 * m:.0f}px">{kicker}{title}{sub}</div>'
                f'<div style="position:absolute;left:{m}px;bottom:{m * 0.8:.0f}px;width:{SLIDE_W - iw - 2 * m:.0f}px">{_meta_row(meta, "var(--ink)", "var(--muted)", st)}</div>'
                f'<div data-x="box" class="cv-accentbar" style="left:{m}px;top:{SLIDE_H * 0.28 - 26:.0f}px"></div></div>')
    if comp == "band":
        ih = SLIDE_H * 0.62
        im = B.img_tag(img, SLIDE_W, ih, st, ctx, "cv-band-img")
        return (f'<div class="cv cv-band">{im}'
                f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.6:.0f}px">{brand}{conf}</div>'
                f'<div class="cv-text dark" style="left:{m}px;top:{ih + 46:.0f}px;width:{SLIDE_W * 0.62:.0f}px">{kicker}{title}{sub}</div>'
                f'<div style="position:absolute;right:{m}px;top:{ih + 56:.0f}px;width:{SLIDE_W * 0.26:.0f}px">{_meta_row(meta, "var(--ink)", "var(--muted)", st)}</div>'
                f'<div data-x="box" class="cv-bracket" style="left:{m - 18}px;top:{ih + 30:.0f}px"></div></div>')
    # type: hero background, art faint, big type
    im = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, "cv-bg cv-faint")
    return (f'<div class="cv cv-type" style="background:var(--hero-bg)">{im}'
            f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.7:.0f}px">{brand}{conf}</div>'
            f'<div class="cv-text" style="left:{m}px;top:{SLIDE_H * 0.32:.0f}px;width:{SLIDE_W * 0.6:.0f}px">{kicker}{title}{sub}</div>'
            f'<div style="position:absolute;left:{m}px;bottom:{m * 0.8:.0f}px;right:{m}px">{_meta_row(meta, "var(--hero-ink)", "rgba(255,255,255,.7)", st)}</div></div>')


def F_section(s, st, ctx):
    comp = (s.get("variant") or {}).get("section") if isinstance(s.get("variant"), dict) else None
    comp = comp or rng_for(st, s).pick(f"section:{s.get('_i')}", ["watermark", "split"])
    m = st.margin
    num = esc(s.get("number", ""))
    title = f'<h1 data-x="text" class="sc-title">{rich(s.get("title", ""))}</h1>'
    sub = f'<div data-x="text" class="sc-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else ""
    if comp == "split":
        img = _photo_or_own(s, st, ctx) or {"art": rng_for(st, s).pick(f"sec-art:{s.get('_i')}", st.hero.get("art", ["gradient"])), "hero": True}
        iw = SLIDE_W * 0.38
        return (f'<div class="sc sc-split"><div style="position:absolute;right:0;top:0">{B.img_tag(img, iw, SLIDE_H, st, ctx)}</div>'
                f'<div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.3:.0f}px;width:{SLIDE_W - iw - 2 * m:.0f}px">'
                f'<div data-x="text" class="sc-num">{num}</div>{title}{sub}</div></div>')
    # The watermark number sits inside the slide (the off-slide check measures every text box) and is
    # faint through its colour's alpha, not CSS opacity, so the PPTX text carries the same 7% ink.
    r, g, b = hex_rgb(st.hero.get("ink", st.c["ink"]))
    wm =f'<div data-x="text" class="sc-wmnum" style="color:rgba({r},{g},{b},.07)">{num}</div>' if num else ""
    return (f'<div class="sc sc-wm" style="background:var(--hero-bg)">{wm}'
            f'<div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.36:.0f}px;width:{SLIDE_W * 0.7:.0f}px">'
            f'<div data-x="text" class="sc-tag">{esc(s.get("kicker", ""))}</div>{title}{sub}</div></div>')


def _facts(facts, x, y, w, h, st):
    """Fact tiles down the right of a statement: the figures that back the sentence."""
    facts = facts[:4]
    n = max(len(facts), 1)
    gap = st.gap
    fh = min(250, (h - gap * (n - 1)) / n)
    y += (h - (n * fh + gap * (n - 1))) / 2  # the column of tiles sits centred against the statement
    val_px = int(max(34, min(76, fh * 0.32)))
    out = []
    for i, f in enumerate(facts):
        f = {"label": f} if isinstance(f, str) else f
        unit = f'<span class="st-fact-unit">{esc(f["unit"])}</span>' if f.get("unit") else ""
        out.append(f'<div data-x="box" class="st-fact" data-fit style="left:{x:.0f}px;top:{y + i * (fh + gap):.0f}px;width:{w:.0f}px;height:{fh:.0f}px">'
                   + (f'<div data-x="text" class="st-fact-val" style="font-size:{val_px}px">{esc(f.get("value", ""))}{unit}</div>' if f.get("value") not in (None, "") else "")
                   + (f'<div data-x="text" class="st-fact-label">{rich(f["label"])}</div>' if f.get("label") else "")
                   + (f'<div data-x="text" class="st-fact-text">{rich(f["text"])}</div>' if f.get("text") else "")
                   + '</div>')
    return "".join(out)


def F_statement(s, st, ctx):
    m = st.margin
    facts = s.get("facts") or []
    img = None if facts else s.get("image")
    tw = SLIDE_W * (0.5 if (img or facts) else 0.8)
    bn = s.get("big", {})
    big_h = SLIDE_H * (0.34 if facts else 0.5)
    big = B._big_number({"type": "big_number", **bn}, tw - m, big_h, st, ctx) if bn else ""
    out = [f'<div class="st-wrap{" st-center" if facts else ""}" style="position:absolute;left:{m}px;top:{m:.0f}px;width:{tw - m:.0f}px;height:{SLIDE_H - 2 * m - 40:.0f}px">'
           + (f'<div data-x="text" class="st-kicker">{esc(s.get("kicker", ""))}</div>' if s.get("kicker") else "")
           + f'<div class="st-big" style="height:{big_h:.0f}px;flex:none">{big}</div>'
           + f'<div data-x="text" class="st-text" data-fit>{rich(s.get("title", ""))}</div>'
           + (f'<div data-x="text" class="st-note">{rich(s.get("text", ""))}</div>' if s.get("text") else "")
           + '</div>']
    if img:
        side = SLIDE_H - 2 * m - 70
        x = SLIDE_W - m - side
        out.append(f'<div style="position:absolute;left:{x:.0f}px;top:{m:.0f}px">{B.img_tag(img, side, side, st, ctx)}'
                   + (f'<div data-x="text" class="img-cap" style="width:{side:.0f}px;margin-top:12px">{rich(img.get("caption", ""))}</div>' if img.get("caption") else "")
                   + '</div>')
    if facts:
        fx = SLIDE_W * 0.56
        out.append(_facts(facts, fx, m, SLIDE_W - m - fx, SLIDE_H - 2 * m - 40, st))
    return f'<div class="stmt">{"".join(out)}</div>'


def F_agenda(s, st, ctx):
    m = st.margin
    items = s.get("items", [])
    cur = s.get("current")
    n = max(len(items), 1)
    top = SLIDE_H * 0.26
    rh = min(120, (SLIDE_H - top - m * 1.4) / n)
    rows = []
    for i, it in enumerate(items):
        it = {"title": it} if isinstance(it, str) else it
        on = cur == i
        rows.append(f'<div class="ag-row{" on" if on else ""}" style="top:{top + i * rh:.0f}px;height:{rh - 10:.0f}px;left:{SLIDE_W * 0.38:.0f}px;width:{SLIDE_W * 0.62 - m:.0f}px">'
                    f'<span data-x="text" class="ag-num">{i + 1:02d}</span><div><div data-x="text" class="ag-title">{rich(it.get("title", ""))}</div>'
                    + (f'<div data-x="text" class="ag-text">{rich(it["text"])}</div>' if it.get("text") else "") + '</div></div>')
    return (f'<div class="ag"><div style="position:absolute;left:{m}px;top:{top:.0f}px;width:{SLIDE_W * 0.3:.0f}px">'
            f'<h1 data-x="text" class="ag-h">{rich(s.get("title", "Agenda"))}</h1><div data-x="box" class="ag-bar"></div>'
            + (f'<div data-x="text" class="ag-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else "")
            + f'</div>{"".join(rows)}</div>')


def F_closing(s, st, ctx):
    m = st.margin
    items = s.get("items", [])
    if items and (st.density == "dense" or any(isinstance(i, dict) for i in items)):
        return _closing_actions(s, st, items)
    lst = "".join(f'<li data-x="text">{rich(i)}</li>' for i in items)
    return (f'<div class="cl" style="background:var(--hero-bg)"><div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.3:.0f}px;width:{SLIDE_W * 0.7:.0f}px">'
            f'<h1 data-x="text" class="cl-title">{rich(s.get("title", "Thank you"))}</h1>'
            + (f'<div data-x="text" class="cl-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else "")
            + (f'<ul class="cl-list">{lst}</ul>' if lst else "") + _closing_left(s, st, SLIDE_W * 0.7) + '</div></div>')


def _closing_left(s, st, w: float) -> str:
    """What backs the ask, under it on the left: up to four figures (kpis) and a short list (points).
    The figures never wrap, so one size is chosen that fits the longest of them in its column."""
    figs = [f if isinstance(f, dict) else {"value": f} for f in (s.get("kpis") or [])[:4]]
    out = ""
    if figs:
        cols = 2 if len(figs) == 4 else len(figs)
        cell = (w - 22 * (cols - 1)) / cols - 8
        ems = max(0.58 * len(str(f.get("value", ""))) + 0.26 * len(str(f.get("unit") or "")) + (0.2 if f.get("unit") else 0)
                  for f in figs)
        px = int(max(26, min(st.t["kpi"], cell / max(ems, 1))))
        tiles = "".join(
            f'<div data-x="box" class="cl-kpi">'
            f'<div data-x="text" class="cl-kpi-v{" on" if i == 0 else ""}" style="font-size:calc({px}px * var(--fit,1))">{esc(f.get("value", ""))}'
            + (f'<span class="cl-kpi-u">{esc(f["unit"])}</span>' if f.get("unit") else "") + '</div>'
            + (f'<div data-x="text" class="cl-kpi-l">{rich(f["label"])}</div>' if f.get("label") else "")
            + '</div>' for i, f in enumerate(figs))
        out += f'<div class="cl-kpis" style="grid-template-columns:repeat({cols},minmax(0,1fr))">{tiles}</div>'
    pts = [p for p in (s.get("points") or [])[:5] if p]
    if pts:
        out += '<ul class="cl-list cl-points">' + "".join(f'<li data-x="text">{rich(p)}</li>' for p in pts) + '</ul>'
    return out


def _closing_actions(s, st, items):
    """The ask on the left; each action as a numbered row with its owner and date on the right."""
    m = st.margin
    gap = st.gap
    items = [{"title": i} if isinstance(i, str) else i for i in items[:6]]
    n = len(items)
    left_w = SLIDE_W * 0.36
    rx = m + left_w + 70
    rw = SLIDE_W - m - rx
    avail = SLIDE_H - 2 * m * 1.3
    rh = min(180, (avail - gap * (n - 1)) / n)
    top = (SLIDE_H - (n * rh + gap * (n - 1))) / 2
    rows = []
    for i, it in enumerate(items):
        meta = ""
        if it.get("owner") or it.get("date"):
            meta = ('<div class="cl-meta">'
                    + (f'<span data-x="text" class="cl-owner">{esc(it["owner"])}</span>' if it.get("owner") else "")
                    + (f'<span data-x="text" class="cl-date">{esc(it["date"])}</span>' if it.get("date") else "")
                    + '</div>')
        title = it.get("title") or it.get("text", "")
        text = it.get("text", "") if it.get("title") else ""
        rows.append(f'<div data-x="box" class="cl-act" style="left:{rx:.0f}px;top:{top + i * (rh + gap):.0f}px;width:{rw:.0f}px;height:{rh:.0f}px">'
                    f'<span data-x="text" class="cl-num">{i + 1:02d}</span>'
                    f'<div class="cl-body" data-fit><div data-x="text" class="cl-act-t">{rich(title)}</div>'
                    + (f'<div data-x="text" class="cl-act-x">{rich(text)}</div>' if text else "")
                    + f'</div>{meta}</div>')
    return (f'<div class="cl cl-actions" style="background:var(--hero-bg)">'
            f'<div class="cl-left" data-fit style="position:absolute;left:{m}px;top:{m * 1.3:.0f}px;width:{left_w:.0f}px;height:{SLIDE_H - 2.6 * m:.0f}px">'
            + (f'<div data-x="text" class="cl-kicker">{esc(s["kicker"])}</div>' if s.get("kicker") else "")
            + f'<h1 data-x="text" class="cl-title cl-title-s">{rich(s.get("title", ""))}</h1>'
            + (f'<div data-x="text" class="cl-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else "")
            + _closing_left(s, st, left_w)
            + f'</div>{"".join(rows)}</div>')


def F_quote(s, st, ctx):
    m = st.margin
    return (f'<div class="qs"><div style="position:absolute;left:{m * 2}px;top:{SLIDE_H * 0.22:.0f}px;width:{SLIDE_W - 4 * m:.0f}px">'
            f'<div class="qt-mark big">&#8220;</div><div data-x="text" class="qs-text">{rich(s.get("title", ""))}</div>'
            + (f'<div data-x="text" class="qs-by">{esc(s.get("by", ""))}</div>' if s.get("by") else "") + '</div></div>')


CANVAS_KEYS = ("text", "image", "chart", "block")


def F_canvas(s, st, ctx):
    """A free page: an optional full-bleed background picture (a KB template's art with its words lifted
    off) and boxes placed by fractions of the slide. Each box holds text (native text box in PPTX), a
    picture, or any block (charts and tables stay native). The template's own sizes and colours are kept;
    the user drags and resizes boxes in Deck Studio."""
    out = ['<div class="cvs">']
    bg = s.get("image")
    if bg:
        out.append(f'<div style="position:absolute;left:0;top:0">{B.img_tag(dict(bg, fit=bg.get("fit", "cover")), SLIDE_W, SLIDE_H, st, ctx)}</div>')
    for k, bx in enumerate(s.get("boxes") or []):
        x, y = float(bx.get("x", 0)) * SLIDE_W, float(bx.get("y", 0)) * SLIDE_H
        w, h = max(8.0, float(bx.get("w", 0.2)) * SLIDE_W), max(8.0, float(bx.get("h", 0.1)) * SLIDE_H)
        pos = f"left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px"
        tag = f'data-bk="boxes[{k}] {esc(bx.get("role", "text"))}"'
        if bx.get("backing"):  # a quiet card under a chart or text that sits on busy art (native shape in PPTX)
            out.append(f'<div class="abs" data-x="box" style="left:{x - 14:.0f}px;top:{y - 12:.0f}px;width:{w + 28:.0f}px;'
                       f'height:{h + 24:.0f}px;background:{bx["backing"]};border-radius:12px;'
                       f'box-shadow:0 4px 18px rgba(0,0,0,.08)"></div>')
        if bx.get("image"):
            out.append(f'<div class="abs" {tag} style="{pos}">{B.img_tag(bx["image"], w, h, st, ctx)}</div>')
        elif bx.get("chart") or bx.get("block"):
            b = bx.get("block") or {"type": "chart", **bx["chart"]}
            out.append(f'<div class="abs blk" {tag} data-type="{esc(b.get("type", "chart"))}" style="{pos}">{B.render(b, w, h, st, ctx)}</div>')
        else:
            size = float(bx.get("size") or st.t.get("body", 24))
            align = bx.get("align") if bx.get("align") in ("left", "center", "right") else "left"
            color = bx.get("color") or st.c["ink"]
            weight = 700 if bx.get("bold") else 400
            wrap = "normal" if bx.get("wrap", bx.get("role") == "body") else "nowrap"
            out.append(f'<div class="abs cvs-t" {tag} data-fit style="{pos};display:flex;align-items:center;'
                       f'justify-content:{ {"left": "flex-start", "center": "center", "right": "flex-end"}[align]}">'
                       f'<div data-x="text" style="font-size:{size:.0f}px;line-height:1.2;color:{color};font-weight:{weight};'
                       f'text-align:{align};white-space:{wrap};width:100%">{rich(str(bx.get("text", "")))}</div></div>')
    out.append("</div>")
    return "".join(out)


FULL_FN = {"cover": F_cover, "section": F_section, "statement": F_statement, "agenda": F_agenda,
           "closing": F_closing, "quote": F_quote, "canvas": F_canvas}
