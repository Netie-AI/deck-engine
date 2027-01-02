"""Archetypes: where blocks go. Every archetype computes absolute boxes on the 1920x1080 canvas,
so charts are drawn at their real size and the PPTX exporter gets exact positions.

Seeded art direction lives here: side swaps, column ratios, cover and section compositions.
The pack limits the options; the seed picks among them."""
from __future__ import annotations

import base64
import math
import re
from pathlib import Path

from . import archetypes as ARCH
from . import blocks as B
from .util import SLIDE_W, SLIDE_H, Rng, contrast, esc, kicker_html, rich, est_lines, hex_rgb, text_width

ARCH_CONTENT = tuple(x for x in ARCH.ALL_ARCHETYPES if x not in ("sky-banner-cover", "glass-card-agenda"))
ARCH_FULL = ("sky-banner-cover", "glass-card-agenda")

CONTENT = ("auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework",
           "diagram_side", "columns", "grid", "split", "stack", "panels",
           "icon_grid", "kpi_icons", "process_icons", "chart_callout", "bento", "photo_kpi_overlay") + ARCH_CONTENT
FULL = ("cover", "hero_image", "section", "statement", "agenda", "closing", "quote", "canvas") + ARCH_FULL
LAYOUT_PRESETS = ("hero_image", "icon_grid", "kpi_icons", "process_icons", "chart_callout", "photo_kpi_overlay", "bento") + ARCH.ALL_ARCHETYPES
ARCHETYPES = CONTENT + FULL

FAMILY = {  # visual family, used by the rhythm rule (no three in a row)
    "dashboard": "dashboard", "kpi_icons": "dashboard", "kpi-tile-band-rings": "dashboard",
    "full-bleed-photo-gold-numbers": "dashboard",
    "exhibits": "evidence", "chart_drivers": "evidence", "chart_callout": "evidence",
    "table": "table", "spotlight": "image", "photo_kpi_overlay": "image",
    "photo-grid-numbered-tiles": "image", "circular-photo-crops": "image", "sliced-photo-strips": "image",
    "wavy-photo-mask": "image", "angled-photo-cards-callouts": "image", "section-divider": "transition",
    "framework": "diagram", "diagram_side": "diagram", "process_icons": "diagram",
    "strategy-house": "diagram", "central-hub-radial": "diagram",
    "columns": "grid", "grid": "grid", "icon_grid": "grid", "four-column-pillars": "grid",
    "bento": "panels", "3d-podium-platform-stack": "panels", "sky-banner-content-panel": "panels",
    "split": "split", "stack": "split", "vs-comparison": "split", "twin-tower": "split",
    "panels": "panels", "cover": "cover", "hero_image": "cover", "sky-banner-cover": "cover",
    "section": "transition", "statement": "statement", "agenda": "toc",
    "closing": "closing", "path-roadmap-numbered-stations": "closing", "glass-card-agenda": "closing",
    "quote": "statement",
    "canvas": "canvas",
}


# ---------------------------------------------------------------- frame

def head_height(slide, st, width) -> float:
    t = st.t
    h = 0.0
    if slide.get("kicker") and st.title_style in ("kicker", "band", "number"):
        h += t["small"] * 1.5 + 8
    if st.title_style == "number" and not slide.get("kicker"):
        h += t["small"] * 1.5 + 8
    if st.title_style == "band":
        h += 34
    lines = min(2, est_lines(slide.get("title", ""), t["title"], width, bold=True))
    h += lines * t["title"] * 1.18
    if slide.get("subtitle"):
        h += 8 + est_lines(slide["subtitle"], t["subtitle"], width) * t["subtitle"] * 1.4
    h += {"rule": 22, "bar": 14, "plain": 10, "kicker": 12, "band": 18, "rail": 14, "number": 12}.get(st.title_style, 12)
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
    return (f'<img class="{cls}" data-x="image" data-kind="logo" data-path="{esc(st.logo["data_uri"])}" src="{esc(st.logo["data_uri"])}" '
            f'alt="{esc(st.brand.get("name", "logo"))}" style="width:{w:.0f}px;height:{h:.0f}px;{style}">')


def frame(slide, st):
    m = st.margin
    my = st.pack.get("margin_y")   # a pack may set its own top and bottom margin (hw-report: 52 over 90 at the sides)
    top = my if my else m * (0.6 if st.density == "packed" else 0.75 if st.density == "dense" else 0.85)
    right_reserved = 0
    label = slide.get("kicker") and st.title_style in ("plain", "rule", "bar", "rail") and not (st.chrome.get("tabs") and slide.get("_tabs"))      # html.head_html writes it in the corner
    if st.chrome.get("tabs_bar"):       # the tabs sit in a slim bar above the head, the title keeps the full width but for a label in the corner
        right_reserved = text_width(str(slide["kicker"]), st.t["foot"]) * 1.2 + 36 if label else 0
    elif st.chrome.get("tabs") and slide.get("_tabs"):
        right_reserved = 120 * len(slide["_tabs"]) + 20
    elif label:
        right_reserved = 280
    if logo_place(st) == "top-right" and not (st.chrome.get("tabs") and slide.get("_tabs")):
        right_reserved = max(right_reserved, LOGO_HEAD[0] + 24 + (300 if slide.get("kicker") and st.title_style in ("plain", "rule", "bar", "rail") else 0))
    title_w = SLIDE_W - 2 * m - right_reserved
    centre = st.title_align == "center"
    if centre:   # mirror the reserved right side, so the title centres on the slide; wide section tabs leave no room for that
        mirrored = title_w - right_reserved
        centre = mirrored >= 0.55 * (SLIDE_W - 2 * m)
        title_w = mirrored if centre else title_w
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
    return {"head": (m, top, SLIDE_W - 2 * m, hh), "title_w": title_w, "centre": centre, "msg": msg,
            "body": (m, body_y, SLIDE_W - 2 * m, body_bottom - body_y),
            "foot": (m, SLIDE_H - bottom - 22, SLIDE_W - 2 * m, 30)}


MSG_LABEL_W = 150  # px kept for the key-message label ("Key message", 核心观点)


def msg_height(slide, st, width) -> float:
    """The key-message bar under the title: one sentence that says what the page proves."""
    if not slide.get("message"):
        return 0.0
    label_w = MSG_LABEL_W if slide.get("message_label", True) != "" else 0
    inner = max(width - label_w - 64, 80)
    msg = slide["message"]
    lines = est_lines(msg, st.t["body"], inner, bold=True)
    # CJK is one em wide. A bold estimate that under-counts would leave the bar one line short
    # and the first content row would paint over the wrapped key-message line.
    cjk = sum(1 for ch in msg if "\u3400" <= ch <= "\u9fff")
    if cjk:
        per = max(1, int(inner / max(st.t["body"] * 1.2, 1)))
        lines = max(lines, (cjk + per - 1) // per)
    lines = min(3, max(1, lines))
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
    if t == "diagram" and b.get("diagram") in ("process", "layers", "tree"):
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
        rest = k[1:] + rest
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
            b["_num_auto"] = True   # the engine's ordinal, not a figure of the spec (page_text markers)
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
    if not bl:
        return out   # peeled callout already in out; nothing left to split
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
    for b in [b for b in bl if b.get("across") in ("top", "bottom")]:      # a band over or under all panels, as high as it needs
        x, y, w, h = box
        bh = min(h * .42, B.min_height(b, w, st) * 1.15 + 20)
        out.append((x, y if b["across"] == "top" else y + h - bh, w, bh, b))
        box = (x, y + bh + st.gap if b["across"] == "top" else y, w, h - bh - st.gap)
        bl = [q for q in bl if q is not b]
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


def _as_cards_block(bl: list[dict], icon_size: int = 56, connect: str | None = None, numbered: bool = False) -> tuple[dict, list[dict]]:
    """Coerce a `cards` or `bullets` block into a rich icon-card block, preserving extra blocks."""
    for idx, b in enumerate(bl):
        if b["type"] == "cards":
            nb = dict(b, icon_size=b.get("icon_size", icon_size))
            if connect and "connect" not in nb:
                nb["connect"] = connect
            if numbered and "numbered" not in nb:
                nb["numbered"] = True
            return nb, [x for k, x in enumerate(bl) if k != idx]
        if b["type"] == "bullets":
            items = []
            for k, it in enumerate(b.get("items") or []):
                d = {"title": it} if isinstance(it, str) else dict(it)
                if not d.get("title") and d.get("text"):
                    txt = str(d["text"])
                    parts = txt.split(":", 1) if ":" in txt[:40] else [txt]
                    if len(parts) == 2:
                        d["title"], d["text"] = parts[0].strip(), parts[1].strip()
                    else:
                        d["title"], d["text"] = f"Point {k + 1:02d}", txt
                items.append(d)
            nb = {"type": "cards", "items": items, "icon_size": icon_size, "_j": b.get("_j")}
            if b.get("title"):
                nb["title"] = b["title"]
            if connect:
                nb["connect"] = connect
            if numbered:
                nb["numbered"] = True
            return nb, [x for m, x in enumerate(bl) if m != idx]
    return bl[0], bl[1:]


def L_icon_grid(s, box, st):
    """3 to 6 cards in a balanced grid, each carrying a large icon tile/badge, title and concise copy."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    if not bl:
        return out
    x, y, w, h = box
    kpis = [b for b in bl if b["type"] == "kpis"]
    if kpis and len(bl) > 1:
        kh = B.min_height(kpis[0], w, st)
        out.append((x, y, w, kh, kpis[0]))
        y += kh + st.gap
        h -= kh + st.gap
        bl = [b for b in bl if b is not kpis[0]]
    main, rest = _as_cards_block(bl, icon_size=72)
    if main["type"] == "cards":
        n = len(main.get("items") or [])
        if "cols" not in main and n in (4, 6):
            main["cols"] = 2 if n == 4 and h > 420 else (3 if n == 6 else n)
    if not rest:
        out.append((x, y, w, h, main))
        return out
    out += vstack([main, *rest], (x, y, w, h), st)
    return out


def L_kpi_icons(s, box, st):
    """KPI strip or 2x2 / 2x3 icon-KPI grid, balanced cleanly with quotes, callouts or exhibits."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    x, y, w, h = box
    k_blocks = [b for b in bl if b["type"] == "kpis"]
    rest = [b for b in bl if b not in k_blocks]
    if not k_blocks:
        return out + vstack(bl, box, st)
    rest = k_blocks[1:] + rest
    kb = dict(k_blocks[0], icon_tile=b_tile if (b_tile := k_blocks[0].get("icon_tile")) is not None else True, _j=k_blocks[0].get("_j"))
    if st.card != "none" and "style" not in kb:
        kb["style"] = "card"
    n_items = len(kb.get("items") or [])
    if not rest:
        if n_items >= 4 and "cols" not in kb:
            kb["cols"] = 2 if n_items == 4 else 3
        out.append((x, y, w, h, kb))
        return out
    has_heavy = any(r["type"] in ("chart", "table", "diagram", "cards", "image", "image_cards") for r in rest)
    if not has_heavy:
        # KPIs are the main visual (e.g. 4 big proof figures + a customer quote below): give the tiles generous room.
        kh = min(h * 0.56, max(240, h - sum(B.min_height(r, w, st) for r in rest) - st.gap * len(rest) - 40))
        out.append((x, y, w, kh, kb))
        ry, rh = y + kh + st.gap, h - kh - st.gap
        out += vstack(rest, (x, ry, w, rh), st)
        return out
    kh = max(B.min_height(kb, w, st), 182 if st.density != "packed" else 140)
    out.append((x, y, w, kh, kb))
    ry, rh = y + kh + st.gap, h - kh - st.gap
    if len(rest) == 1:
        out.append((x, ry, w, rh, rest[0]))
    else:
        a, b = hsplit((x, ry, w, rh), [0.58, 0.42], st.gap)
        out.append((*a, rest[0]))
        out += vstack(rest[1:], b, st)
    return out


def L_process_icons(s, box, st):
    """3 to 6 connected process steps (chevrons or arrow-joined icon cards), plus optional support below."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    if not bl:
        return out
    x, y, w, h = box
    diag = next((b for b in bl if b["type"] == "diagram" and b.get("diagram") == "process"), None)
    if diag is not None:
        rest = [b for b in bl if b is not diag]
        if not rest:
            out.append((x, y, w, h, diag))
            return out
        ph = min(h * 0.52, max(220, B.min_height(diag, w, st) * 1.25))
        out.append((x, y, w, ph, diag))
        out += vstack(rest, (x, y + ph + st.gap, w, h - ph - st.gap), st)
        return out
    proc_cards, rest = _as_cards_block(bl, icon_size=68, connect="arrow", numbered=True)
    if not rest:
        out.append((x, y, w, h, proc_cards))
        return out
    if len(rest) == 1 and rest[0]["type"] == "timeline":
        th = min(215.0, h * 0.30)
        ph = h - th - st.gap
    else:
        ph = h * 0.62 if len(rest) == 1 and rest[0]["type"] in ("kpis", "events", "bullets", "text") else h * 0.54
    out.append((x, y, w, ph, proc_cards))
    out += vstack(rest, (x, y + ph + st.gap, w, h - ph - st.gap), st)
    return out


def L_chart_callout(s, box, st):
    """One highlighted message chart paired with 2 to 3 icon insight cards on the side."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    if not bl:
        return out
    chart = next((b for b in bl if b["type"] == "chart"), bl[0])
    if chart["type"] == "chart" and "highlight" not in chart and isinstance(chart.get("values"), list) and len(chart["values"]) >= 2:
        vals = [v if isinstance(v, (int, float)) else float("-inf") for v in chart["values"]]
        chart = dict(chart, highlight=[max(range(len(vals)), key=lambda idx: vals[idx])], _j=chart.get("_j"))
    side_raw = [b for b in bl if b is not bl[bl.index(next((b for b in bl if b["type"] == "chart"), bl[0]))]]
    side = []
    for b_ in side_raw:
        if b_["type"] == "bullets":
            nb = dict(b_, cards=True, panel=False, _j=b_.get("_j"))
            side.append(nb)
        elif b_["type"] == "cards":
            nb = dict(b_, cols=1, icon_size=b_.get("icon_size", 44), _j=b_.get("_j"))
            side.append(nb)
        else:
            side.append(b_)
    if not side:
        return out + [(*box, chart)]
    ratio = _pick(st, "cc_ratio", [0.58, 0.60, 0.56], s)
    a, b = hsplit(box, [ratio, 1 - ratio], st.gap * 1.3)
    out.append((*a, chart))
    out += vstack(side, b, st)
    return out


def L_bento(s, box, st):
    """Asymmetric Bento modular grid (12x6 concept): hero tile gets the largest box, peers get compact tiles."""
    bl, box, out = _peel_callout(s["blocks"], box, st)
    x, y, w, h = box
    gap = st.gap
    n = len(bl)
    if n == 1:
        return out + [(x, y, w, h, bl[0])]
    if n == 2:
        a, b = hsplit(box, [0.58, 0.42], gap)
        return out + [(*a, bl[0]), (*b, bl[1])]
    if n == 3:
        left, right = hsplit(box, [0.56, 0.44], gap)
        rx, ry, rw, rh = right
        th = (rh - gap) / 2
        return out + [(*left, bl[0]), (rx, ry, rw, th, bl[1]), (rx, ry + th + gap, rw, th, bl[2])]
    if n == 4:
        if bl[0]["type"] == "kpis":
            kh = B.min_height(bl[0], w, st)
            out.append((x, y, w, kh, bl[0]))
            sub = (x, y + kh + gap, w, h - kh - gap)
            left, right = hsplit(sub, [0.54, 0.46], gap)
            rx, ry, rw, rh = right
            th = (rh - gap) / 2
            return out + [(*left, bl[1]), (rx, ry, rw, th, bl[2]), (rx, ry + th + gap, rw, th, bl[3])]
        left, right = hsplit(box, [0.52, 0.48], gap)
        rx, ry, rw, rh = right
        top_h = (rh - gap) * 0.52
        bot_h = rh - gap - top_h
        b1, b2 = hsplit((rx, ry + top_h + gap, rw, bot_h), [0.5, 0.5], gap)
        return out + [(*left, bl[0]), (rx, ry, rw, top_h, bl[1]), (*b1, bl[2]), (*b2, bl[3])]
    # 5+ blocks: top row (2 asymmetric) + bottom row (remaining)
    top_h = (h - gap) * 0.52
    bot_h = h - gap - top_h
    for c, blk in zip(hsplit((x, y, w, top_h), [0.58, 0.42], gap), bl[:2]):
        out.append((*c, blk))
    rest = bl[2:]
    for c, blk in zip(hsplit((x, y + top_h + gap, w, bot_h), [1] * len(rest), gap), rest):
        out.append((*c, blk))
    return out


CONTENT_FN = {"dashboard": L_dashboard, "exhibits": L_exhibits, "chart_drivers": L_chart_drivers, "table": L_table,
              "spotlight": L_spotlight, "framework": L_framework, "diagram_side": L_diagram_side, "columns": L_columns,
              "grid": L_grid, "split": L_split, "stack": L_stack, "panels": L_panels,
              "icon_grid": L_icon_grid, "kpi_icons": L_kpi_icons, "process_icons": L_process_icons,
              "chart_callout": L_chart_callout, "bento": L_bento}


def place(slide, st):
    layout = slide.get("layout", "auto")
    if layout == "auto":
        layout = choose(slide)
    fr = frame(slide, st)
    return layout, fr, _snug(CONTENT_FN[layout](slide, fr["body"], st), st)


SNUG = 1.7   # a content-sized block given more than this times what it draws is sized to it
JOIN = 56    # px across the round arrow that joins two linked panels (slide `links`)


def joins(placed, slide, st):
    """Slide `links` [{from, to}] (block indexes): an arrow from one panel to its neighbour, for cause and
    effect or before and after. The two must sit side by side (sharing at least JOIN + 40px of height) or
    one above the other (sharing that much width). The gutter between them widens to JOIN + 20px; every
    block on the same edge moves with them, so the columns stay aligned. Returns (placed, joins, skipped):
    joins are (cx, cy, direction) with direction right|left|down|up; skipped are the links that could not
    be drawn, with the reason, for governance to report."""
    links = [l for l in (slide.get("links") or []) if isinstance(l, dict)]
    if not links:
        return placed, [], []
    blocks = slide.get("blocks") or []
    boxes = [list(p[:4]) for p in placed]
    where = {id(p[4]): k for k, p in enumerate(placed)}
    by_j = {p[4].get("_j"): k for k, p in enumerate(placed) if p[4].get("_j") is not None}   # a layout may place a copy of a block
    need = JOIN + 20
    out, skipped = [], []
    for ln in links:
        a, b = ln.get("from"), ln.get("to")
        ka = where.get(id(blocks[a]), by_j.get(a)) if isinstance(a, int) and 0 <= a < len(blocks) else None
        kb = where.get(id(blocks[b]), by_j.get(b)) if isinstance(b, int) and 0 <= b < len(blocks) else None
        if ka is None or kb is None or ka == kb:
            skipped.append((ln, "names no two placed blocks"))
            continue
        A, B = boxes[ka], boxes[kb]
        ov_y = min(A[1] + A[3], B[1] + B[3]) - max(A[1], B[1])
        ov_x = min(A[0] + A[2], B[0] + B[2]) - max(A[0], B[0])
        near = st.gap * 1.5 + 2     # neighbours: no other block between them, only the gutter
        if ov_y >= JOIN + 40 and (0 <= B[0] - (A[0] + A[2]) <= near or 0 <= A[0] - (B[0] + B[2]) <= near):
            L, R = (A, B) if B[0] >= A[0] + A[2] else (B, A)
            edge_l, edge_r = L[0] + L[2], R[0]
            d = max(0.0, (need - (edge_r - edge_l)) / 2)
            if d:
                for bx in boxes:     # the whole column on each side of the gutter gives way
                    if abs(bx[0] + bx[2] - edge_l) < 1.5:
                        bx[2] -= d
                    elif abs(bx[0] - edge_r) < 1.5:
                        bx[0] += d
                        bx[2] -= d
            cy = (max(A[1], B[1]) + min(A[1] + A[3], B[1] + B[3])) / 2
            out.append(((L[0] + L[2] + R[0]) / 2, cy, "right" if L is A else "left"))
        elif ov_x >= JOIN + 40 and (0 <= B[1] - (A[1] + A[3]) <= near or 0 <= A[1] - (B[1] + B[3]) <= near):
            T, U = (A, B) if B[1] >= A[1] + A[3] else (B, A)
            edge_t, edge_u = T[1] + T[3], U[1]
            d = max(0.0, (need - (edge_u - edge_t)) / 2)
            if d:
                for bx in boxes:
                    if abs(bx[1] + bx[3] - edge_t) < 1.5:
                        bx[3] -= d
                    elif abs(bx[1] - edge_u) < 1.5:
                        bx[1] += d
                        bx[3] -= d
            cx = (max(A[0], B[0]) + min(A[0] + A[2], B[0] + B[2])) / 2
            out.append((cx, (T[1] + T[3] + U[1]) / 2, "down" if T is A else "up"))
        else:
            skipped.append((ln, "the two blocks are not side by side or one above the other"))
    return [(*bx, p[4]) for bx, p in zip(boxes, placed)], out, skipped


def _snug(placed, st):
    """A process row, a layers stack or a timeline draws its steps at the top of its box. Given far more
    height than that, the box and its panel stand mostly empty (a short process row in a page-tall grey
    panel). Size such a block to what it draws, with some air, and centre it in the space it was given;
    the empty-area check still sees the space, so a model repair can fill it with content.
    A process that draws step cards (diagrams.step_cards) keeps its box: the cards run down to the bottom."""
    from . import diagrams
    out = []
    for x, y, w, h, b in placed:
        t = b.get("type")
        kind = b.get("diagram") if t == "diagram" else None
        if t == "timeline" or kind == "layers" or (kind == "process" and not diagrams.step_cards(b, st)):
            need = B.min_height(b, w, st) * 1.35
            if need > 0 and h > need * SNUG:
                nh = max(need, h * 0.5)
                y, h = y + (h - nh) / 2, nh
        elif getattr(st, "pitch_tpl", None) and st.density == "airy" and t == "cards" and not b.get("rows"):
            need = B.min_height(b, w, st)
            if need > 0 and h > need * SNUG:
                h = min(h, need * 1.35)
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
                    f'<div data-x="text" class="cv-meta-l source" data-role="source" style="color:{muted}">{esc(m.get("label", ""))}</div></div>' for m in meta)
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
    kicker = f'<div data-x="text" class="cv-kicker">{kicker_html(s.get("kicker", ""), s.get("_kicker_auto"))}</div>' if s.get("kicker") else ""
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
        extra_scrim, eff_bg = B.auto_scrim(img, st.hero.get("ink", "#FFFFFF"), st, ctx, min_ratio=4.6)
        return (f'<div class="cv cv-full" data-bg="{eff_bg}">{im}<div data-x="pic" class="cv-scrim"></div>{extra_scrim}'
                f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.7:.0f}px">{brand}{conf}</div>'
                f'<div class="cv-text" style="left:{m}px;top:{SLIDE_H * 0.30:.0f}px;width:{SLIDE_W * 0.56:.0f}px">{kicker}{title}{sub}</div>'
                f'<div style="position:absolute;left:{m}px;bottom:{m * 0.8:.0f}px;right:{m}px">{_meta_row(meta, "var(--hero-ink)", "rgba(255,255,255,.75)", st)}</div>'
                f'<div style="position:absolute;right:{m}px;bottom:{m * 0.35:.0f}px">{credit}</div></div>')
    if comp == "split":
        iw = SLIDE_W * 0.48
        im = B.img_tag(img, iw, SLIDE_H, st, ctx, "cv-side")
        edge_fade = ""
        if st.dark:
            pr, pg, pb = hex_rgb(st.c["paper"])
            edge_fade = (f'<div data-x="box" style="position:absolute;right:{iw - iw * 0.38:.0f}px;top:0;width:{iw * 0.38 + 2:.0f}px;height:{SLIDE_H}px;'
                         f'background:linear-gradient(90deg, rgb({pr},{pg},{pb}) 0%, rgba({pr},{pg},{pb},0) 100%)"></div>')
        return (f'<div class="cv cv-split"><div style="position:absolute;right:0;top:0">{im}</div>{edge_fade}'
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
            f'<div data-x="text" class="sc-tag">{kicker_html(s.get("kicker", ""), s.get("_kicker_auto"))}</div>{title}{sub}</div></div>')


def F_hero_image(s, st, ctx):
    """Cover or section hero with a large image/art, title, lead, and 2 to 4 icon fact chips."""
    mode = (s.get("variant") or {}).get("hero") if isinstance(s.get("variant"), dict) else None
    if not mode:
        mode = "full-bleed" if st.image_use in ("stage-hero", "blurred-divider") else "split"
    img = _photo_or_own(s, st, ctx) or {"art": rng_for(st, s).pick("hero-art", st.hero.get("art", ["topology"])), "hero": True}
    m = st.margin
    brand_name = ctx["meta"].get("brand") or st.brand.get("name", "")
    brand = f'<div data-x="text" class="cv-brand">{esc(brand_name)}</div>' if brand_name else ""
    if st.logo and st.brand.get("logo_place") != "none":
        brand = f'<div class="cv-logo">{logo_img(st, LOGO_COVER)}</div>'
    conf = f'<div data-x="box" class="cv-conf">{esc(ctx["meta"].get("label", ""))}</div>' if ctx["meta"].get("label") else ""
    credit = f'<div data-x="text" class="cv-credit">{esc(img.get("credit", ""))}</div>' if img.get("credit") else ""
    kicker = f'<div data-x="text" class="cv-kicker">{kicker_html(s.get("kicker", ""), s.get("_kicker_auto"))}</div>' if s.get("kicker") else ""
    title = f'<h1 data-x="text" class="cv-title cv-hero-title">{rich(s.get("title", ""))}</h1>'
    sub = f'<div data-x="text" class="cv-sub cv-hero-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else ""
    raw_facts = list(s.get("facts") or s.get("items") or [])[:4]
    fact_cards = []
    for f in raw_facts:
        fd = {"label": f} if isinstance(f, str) else dict(f)
        ico = B.icon_html(fd.get("icon"), 50, st, fd.get("tone", "accent"), cls="hf-ico") if fd.get("icon") else ""
        val = f'<span data-x="text" class="hf-val">{esc(fd["value"])}{esc(fd.get("unit", ""))}</span>' if fd.get("value") not in (None, "") else ""
        lab = f'<div data-x="text" class="hf-label">{rich(fd.get("label") or fd.get("title") or "")}</div>' if (fd.get("label") or fd.get("title")) else ""
        txt = f'<div data-x="text" class="hf-text">{rich(fd["text"])}</div>' if fd.get("text") else ""
        fact_cards.append(f'<div data-x="box" class="hf-card">{ico}<div class="hf-body">{val}{lab}{txt}</div></div>')
    facts_html = f'<div class="hero-facts" style="grid-template-columns:repeat({max(len(fact_cards), 1)},minmax(0,1fr))">{"".join(fact_cards)}</div>' if fact_cards else ""
    meta = s.get("meta", [])
    if mode == "full-bleed":
        im = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, "cv-bg")
        scrim, eff_bg = B.auto_scrim(img, "#F8FAFC", st, ctx, min_ratio=5.0)
        if not scrim:
            scrim = '<div data-x="box" class="auto-scrim" style="position:absolute;inset:0;background:linear-gradient(90deg, rgba(6,10,18,0.92) 0%, rgba(6,10,18,0.72) 55%, rgba(6,10,18,0.35) 100%)"></div>'
            eff_bg = "#0C121E"
        return (
            f'<div class="cv cv-full cv-hero-fb" data-bg="{eff_bg}">{im}{scrim}'
            f'<div class="cv-top" style="left:{m}px;right:{m}px;top:{m * 0.65:.0f}px">{brand}{conf}</div>'
            f'<div class="cv-text" data-fit style="left:{m}px;top:{SLIDE_H * 0.20:.0f}px;width:{SLIDE_W * 0.62:.0f}px;max-height:{SLIDE_H * 0.64:.0f}px">{kicker}{title}{sub}{facts_html}</div>'
            f'<div style="position:absolute;left:{m}px;bottom:{m * 0.65:.0f}px;right:{m}px">{_meta_row(meta, "#F8FAFC", "rgba(255,255,255,.78)", st)}</div>'
            f'<div style="position:absolute;right:{m}px;bottom:{m * 0.30:.0f}px">{credit}</div></div>'
        )
    iw = SLIDE_W * 0.43
    lw = SLIDE_W - iw - 2 * m
    im = B.framed_img(img, iw, SLIDE_H, st, ctx, cls="cv-side") if img.get("frame") else B.img_tag(img, iw, SLIDE_H, st, ctx, "cv-side")
    edge_fade = ""
    if st.dark and not img.get("frame"):
        pr, pg, pb = hex_rgb(st.c["paper"])
        edge_fade = (f'<div data-x="box" style="position:absolute;right:{iw - iw * 0.36:.0f}px;top:0;width:{iw * 0.36 + 2:.0f}px;height:{SLIDE_H}px;'
                     f'background:linear-gradient(90deg, rgb({pr},{pg},{pb}) 0%, rgba({pr},{pg},{pb},0) 100%)"></div>')
    return (
        f'<div class="cv cv-split cv-hero-sp"><div style="position:absolute;right:0;top:0">{im}</div>{edge_fade}'
        f'<div class="cv-top" style="left:{m}px;width:{lw:.0f}px;top:{m * 0.7:.0f}px">{brand}{conf}</div>'
        f'<div data-x="box" class="cv-accentbar" style="left:{m}px;top:{SLIDE_H * 0.19 - 22:.0f}px"></div>'
        f'<div class="cv-text dark" data-fit style="left:{m}px;top:{SLIDE_H * 0.19:.0f}px;width:{lw:.0f}px;max-height:{SLIDE_H * 0.66:.0f}px">{kicker}{title}{sub}{facts_html}</div>'
        f'<div style="position:absolute;left:{m}px;bottom:{m * 0.65:.0f}px;width:{lw:.0f}px">{_meta_row(meta, "var(--ink)", "var(--muted)", st)}</div>'
        f'<div style="position:absolute;right:{m * 0.5:.0f}px;bottom:{m * 0.3:.0f}px">{credit}</div></div>'
    )


def render_photo_kpi_overlay(s, st, ctx, slide_idx: int, total_slides: int, deck_meta: dict) -> tuple[str, list[dict]]:
    """Full-bleed image + automatic contrast scrim + 2 to 4 translucent glass KPI cards + optional quote/callout."""
    m = st.margin
    bl = [dict(b, _j=j) for j, b in enumerate(s.get("blocks") or [])]
    img = _photo_or_own(s, st, ctx)
    if not img:
        img_blk = next((b for b in bl if b["type"] == "image"), None)
        img = img_blk or {"art": rng_for(st, s).pick("pko-art", st.hero.get("art", ["mountains"])), "hero": True}
    im = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, "cv-bg")
    # Directional left-heavy scrim so the right half of full-bleed scenery stays vivid while text reads >= 5.5:1
    scrim = ('<div data-x="box" class="auto-scrim" style="position:absolute;inset:0;'
             'background:linear-gradient(90deg, rgba(5,8,15,0.88) 0%, rgba(5,8,15,0.68) 52%, rgba(5,8,15,0.34) 100%)"></div>')
    eff_bg = "#0C111C"
    card_bg_hex = "#0F1624"
    fr = frame(s, st)
    hx, hy, hw, hh = fr["head"]
    kick = f'<div data-x="text" class="hd-kick" style="color:{st.hero.get("accent", "#6EFBCB")}">{kicker_html(s["kicker"], s.get("_kicker_auto"))}</div>' if s.get("kicker") else ""
    head = (
        f'<div class="hd" style="left:{hx:.0f}px;top:{hy:.0f}px;width:{hw:.0f}px;height:{hh:.0f}px">'
        f'{kick}<div data-x="text" class="hd-title" style="color:#F8FAFC;max-width:{fr["title_w"]:.0f}px">{rich(s.get("title", ""))}</div>'
        + (f'<div data-x="text" class="hd-sub" style="color:rgba(248,250,252,0.82);max-width:{fr["title_w"]:.0f}px">{rich(s["subtitle"])}</div>' if s.get("subtitle") else "")
        + '</div>'
    )
    bx, by, bw, bh = fr["body"]
    kpi_blk = next((b for b in bl if b["type"] == "kpis"), None)
    if kpi_blk is None and s.get("kpis"):
        kpi_blk = {"type": "kpis", "items": s["kpis"], "_j": None}
    others = [b for b in bl if b is not kpi_blk and b["type"] != "image"]
    import copy as _copy
    st_dark = _copy.copy(st)
    st_dark.c = {**st.c, "paper": card_bg_hex, "card": card_bg_hex, "ink": "#F8FAFC", "muted": "#CBD5E1",
                 "card_line": "#334155", "dark": True}
    rec_blocks = []
    body_parts = []
    if kpi_blk:
        kb = dict(kpi_blk, style="glass", data_bg=card_bg_hex, icon_tile=True)
        kh = bh * 0.56 if others else min(bh * 0.72, 340)
        ky = by + (0 if others else (bh - kh) * 0.35)
        bk = f' data-bk="blocks[{kb["_j"]}] kpis"' if kb.get("_j") is not None else ' data-bk="kpis"'
        body_parts.append(f'<div class="abs blk"{bk} data-type="kpis" style="left:{bx:.0f}px;top:{ky:.0f}px;width:{bw:.0f}px;height:{kh:.0f}px">'
                          f'{B.render(kb, bw, kh, st_dark, ctx)}</div>')
        rec_blocks.append({"type": "kpis", "j": kb.get("_j"), "box": [round(bx), round(ky), round(bw), round(kh)], "has_source": bool(kb.get("source"))})
        if others:
            oy, oh = ky + kh + st.gap, bh - kh - st.gap
            for ox, oy2, ow2, oh2, ob in vstack(others, (bx, oy, bw, oh), st_dark):
                obk = f' data-bk="blocks[{ob.get("_j")}] {ob["type"]}"' if ob.get("_j") is not None else f' data-bk="{ob["type"]}"'
                body_parts.append(f'<div class="abs blk" data-bg="{eff_bg}"{obk} data-type="{ob["type"]}" style="left:{ox:.0f}px;top:{oy2:.0f}px;width:{ow2:.0f}px;height:{oh2:.0f}px">'
                                  f'{B.render(ob, ow2, oh2, st_dark, ctx)}</div>')
                rec_blocks.append({"type": ob["type"], "j": ob.get("_j"), "box": [round(ox), round(oy2), round(ow2), round(oh2)], "has_source": bool(ob.get("source"))})
    fx, fy, fw, fh = fr["foot"]
    src_txt = s.get("source")
    src_el = f'<span data-x="text" class="ft-src" style="color:rgba(248,250,252,0.78)">{esc("Source: " if src_txt and ":" not in str(src_txt)[:12] else "")}{rich(src_txt)}</span>' if src_txt else '<span class="ft-src"></span>'
    foot = f'<div class="ft" style="left:{fx:.0f}px;top:{fy:.0f}px;width:{fw:.0f}px;height:{fh:.0f}px">{src_el}<span data-x="text" class="ft-page" style="color:#F8FAFC">{slide_idx + 1}</span></div>'
    html = f'<div class="cv pko-wrap" data-bg="{eff_bg}">{im}{scrim}{head}{"".join(body_parts)}{foot}</div>'
    return html, rec_blocks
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
        ico = B.icon_html(f["icon"], 34, st, "accent", cls="st-fact-ico") if f.get("icon") else ""
        out.append(f'<div data-x="box" class="st-fact" data-fit style="left:{x:.0f}px;top:{y + i * (fh + gap):.0f}px;width:{w:.0f}px;height:{fh:.0f}px">'
                   + (f'<div class="st-fact-top">{ico}<div data-x="text" class="st-fact-val" style="font-size:{val_px}px">{esc(f.get("value", ""))}{unit}</div></div>'
                      if f.get("value") not in (None, "") else ico)
                   + (f'<div data-x="text" class="st-fact-label">{rich(f["label"])}</div>' if f.get("label") else "")
                   + (f'<div data-x="text" class="st-fact-text">{rich(f["text"])}</div>' if f.get("text") else "")
                   + '</div>')
    return "".join(out)


def F_statement(s, st, ctx):
    m = st.margin
    facts = s.get("facts") or []
    img = None if facts else s.get("image")
    tw = SLIDE_W * (0.5 if (img or facts) else 0.8)
    bn = dict(s.get("big") or {})
    if s.get("offer") and "offer" not in bn:
        bn["offer"] = s["offer"]
    big_h = SLIDE_H * (0.34 if facts else 0.5)
    big = B._big_number({"type": "big_number", **bn}, tw - m, big_h, st, ctx) if bn else ""
    out = [f'<div class="st-wrap{" st-center" if facts else ""}" style="position:absolute;left:{m}px;top:{m:.0f}px;width:{tw - m:.0f}px;height:{SLIDE_H - 2 * m - 40:.0f}px">'
           + (f'<div data-x="text" class="st-kicker">{kicker_html(s.get("kicker", ""), s.get("_kicker_auto"))}</div>' if s.get("kicker") else "")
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
    dark = ""
    hbg, hink = st.hero.get("bg", ""), st.hero.get("ink", "#FFFFFF")
    if (st.interlude and not st.dark and all(isinstance(v, str) and len(v) == 7 and v[0] == "#" for v in (hbg, hink))
            and contrast(hbg, "#FFFFFF") >= 4.5):
        r, g, b_ = hex_rgb(hink)      # the hero ink at 74, 10 and 20 percent, as plain rgba (PPTX reads rgb)
        dark = (f' stmt-dark" data-bg="{hbg}" style="--muted:rgba({r},{g},{b_},.74);'
                f'--card-bg:rgba({r},{g},{b_},.1);--line:rgba({r},{g},{b_},.2)')
    return f'<div class="stmt{dark}">{"".join(out)}</div>'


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
                    f'<span data-x="text" data-ordinal class="ag-num">{i + 1:02d}</span><div><div data-x="text" class="ag-title">{rich(it.get("title", ""))}</div>'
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
        mark = B.icon_html(it["icon"], 58, st, it.get("tone", "accent"), cls="cl-ico") if it.get("icon") else f'<span data-x="text" data-ordinal class="cl-num">{i + 1:02d}</span>'
        rows.append(f'<div data-x="box" class="cl-act" style="left:{rx:.0f}px;top:{top + i * (rh + gap):.0f}px;width:{rw:.0f}px;height:{rh:.0f}px">'
                    f'{mark}'
                    f'<div class="cl-body" data-fit><div data-x="text" class="cl-act-t">{rich(title)}</div>'
                    + (f'<div data-x="text" class="cl-act-x">{rich(text)}</div>' if text else "")
                    + f'</div>{meta}</div>')
    offer_el = ""
    if isinstance(s.get("offer"), dict) and s["offer"].get("value"):
        of = s["offer"]
        was_t = f'<span data-x="text" class="offer-was">{esc(of.get("before_label", ""))} <s>{esc(of["before"])}</s></span>' if of.get("before") else ""
        offer_el = (f'<div data-x="box" class="cl-offer">{was_t}'
                    f'<div data-x="text" class="cl-offer-val">{esc(of["value"])}'
                    + (f' <span class="cl-kpi-u">{esc(of["unit"])}</span>' if of.get("unit") else "") + '</div>'
                    + (f'<div data-x="text" class="cl-kpi-l">{rich(of["label"])}</div>' if of.get("label") else "") + '</div>')
    return (f'<div class="cl cl-actions" style="background:var(--hero-bg)">'
            f'<div class="cl-left" data-fit style="position:absolute;left:{m}px;top:{m * 1.3:.0f}px;width:{left_w:.0f}px;height:{SLIDE_H - 2.6 * m:.0f}px">'
            + (f'<div data-x="text" class="cl-kicker">{kicker_html(s["kicker"], s.get("_kicker_auto"))}</div>' if s.get("kicker") else "")
            + f'<h1 data-x="text" class="cl-title cl-title-s">{rich(s.get("title", ""))}</h1>'
            + (f'<div data-x="text" class="cl-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else "")
            + offer_el
            + _closing_left(s, st, left_w)
            + f'</div>{"".join(rows)}</div>')


def F_quote(s, st, ctx):
    m = st.margin
    return (f'<div class="qs"><div style="position:absolute;left:{m * 2}px;top:{SLIDE_H * 0.22:.0f}px;width:{SLIDE_W - 4 * m:.0f}px">'
            f'<div class="qt-mark big">&#8220;</div><div data-x="text" class="qs-text">{rich(s.get("title", ""))}</div>'
            + (f'<div data-x="text" class="qs-by">{esc(s.get("by", ""))}</div>' if s.get("by") else "") + '</div></div>')


CANVAS_KEYS = ("text", "image", "chart", "block")


def _ground(boxes: list, k: int) -> str:
    """The colour the words of box k stand on: its own `ground` (a dark fade inside a picture), else the last filled shape
    drawn before it that holds the whole box, unless a picture was drawn over that shape. Empty when neither is known."""
    bx = boxes[k]
    if bx.get("ground"):
        return str(bx["ground"])
    f = lambda b: (float(b.get("x", 0)), float(b.get("y", 0)), float(b.get("w", 0)), float(b.get("h", 0)))
    x, y, w, h = f(bx)
    for b in reversed([b for b in boxes[:k] if isinstance(b, dict)]):
        a, c, d, e = f(b)
        meets = a < x + w and x < a + d and c < y + h and y < c + e
        if not meets:
            continue
        sp = b.get("shape")
        oval = (sp.get("kind") if isinstance(sp, dict) else sp) == "ellipse"
        fill = (sp.get("fill") if isinstance(sp, dict) and sp.get("opacity") in (None, 1) else b.get("fill") if isinstance(sp, str) and b.get("opacity") in (None, 1) else None) or None
        if oval and abs(a + d / 2 - x - w / 2) + abs(c + e / 2 - y - h / 2) > .02:      # a circle is known ground for the words in its middle only
            fill = None
        if b.get("image") or not (a <= x + .002 and c <= y + .002 and a + d >= x + w - .002 and c + e >= y + h - .002):
            if b.get("image") or fill:
                return ""
            continue
        if fill:
            return str(fill)
    return ""


def F_canvas(s, st, ctx):
    """A free page: an optional full-bleed background picture (a KB template's art with its words lifted
    off) and boxes placed by fractions of the slide. Each box holds text (native text box in PPTX), a
    picture, or any block (charts and tables stay native). The template's own sizes and colours are kept;
    the user drags and resizes boxes in Deck Studio. A text box takes valign top|middle|bottom (default middle),
    font (an Office font name; a metric twin backs it up in the browser) and fit_min (how far it may shrink).
    A box may also be a native shape ("shape": {kind rect|round|ellipse, fill, line, line_w, radius}) or a styled
    table ("table": {cols, rows: [{h, cells: [{t, fill, color, size, bold, font, align, span, borders}]}]})."""
    PH = ctx.get("page_h") or SLIDE_H      # the deck's own page height (meta.slide_size), else 1080
    out = ['<div class="cvs">']
    if any(isinstance(bx, dict) and (bx.get("paras") or bx.get("bullets")) for bx in s.get("boxes") or []):
        out.append('<style>.cvs-p:first-child{margin-top:0!important}</style>')
        out.append('<style>.cvs-p[data-bu]::before{content:attr(data-bu);display:inline-block;min-width:calc(1.25em/var(--bu-s,1));'
                   'margin-left:calc(-1.25em/var(--bu-s,1));color:var(--bu-c,inherit);font-size:calc(var(--bu-s,1)*1em)}</style>')
    bg = s.get("image")
    if bg:
        out.append(f'<div style="position:absolute;left:0;top:0">{B.img_tag(dict(bg, fit=bg.get("fit", "cover")), SLIDE_W, PH, st, ctx)}</div>')
    for k, bx in enumerate(s.get("boxes") or []):
        x, y = float(bx.get("x", 0)) * SLIDE_W, float(bx.get("y", 0)) * PH
        thin = 1.0 if bx.get("shape") and "text" not in bx and not bx.get("paras") else 8.0   # a hairline is a shape: 8px made it a bar
        w, h = max(thin, float(bx.get("w", 0.2)) * SLIDE_W), max(thin, float(bx.get("h", 0.1)) * PH)
        pos = f"left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px"
        tag = f'data-bk="boxes[{k}] {esc(bx.get("role", "text"))}"'
        if bx.get("backing"):  # a quiet card under a chart or text that sits on busy art (native shape in PPTX)
            out.append(f'<div class="abs" data-x="box" style="left:{x - 14:.0f}px;top:{y - 12:.0f}px;width:{w + 28:.0f}px;'
                       f'height:{h + 24:.0f}px;background:{bx["backing"]};border-radius:12px;'
                       f'box-shadow:0 4px 18px rgba(0,0,0,.08)"></div>')
        face = _box_face(bx, w, h)
        if face:  # the editor's fill, line, corner, shadow and shape: a native shape in PPTX
            oval = ' data-oval="1"' if bx.get("shape") == "ellipse" else ""
            out.append(f'<div class="abs" {tag} data-x="box"{oval} style="{pos};{face}"></div>')
        if isinstance(bx.get("shape"), dict):   # an original's filled rectangle, rounded rectangle or ellipse
            out.append(_canvas_shape(bx["shape"], pos, tag, w, h))
        if bx.get("shape") and "text" not in bx and not bx.get("paras"):
            continue
        if bx.get("table"):
            out.append(f'<div class="abs" {tag} style="{pos}">{_canvas_table(bx["table"], w, h, st)}</div>')
        elif bx.get("image"):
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
            line = float(bx["line"]) if _isnum(bx.get("line")) and 0.8 <= float(bx["line"]) <= 3 else 1.2
            extra = ("font-style:italic;" if bx.get("italic") else "") + ("text-decoration:underline;" if bx.get("underline") else "")
            if bx.get("font") in BOX_FONTS:      # an editor name (sans, serif ...) or an original's Office font
                extra += f"font-family:{BOX_FONTS[bx['font']]};"
            elif bx.get("font"):
                extra += f"font-family:{font_stack(bx['font'])};"
            under = ' data-u="1"' if bx.get("underline") else ""
            on = _ground(s["boxes"], k)
            ground = f' data-bg="{esc(on)}"' if re.fullmatch(r"#[0-9A-Fa-f]{6}", on) else ""
            valign = {"top": "flex-start", "bottom": "flex-end"}.get(bx.get("valign"), "center")
            fmin = f' data-fit-min="{float(bx["fit_min"]):.2f}"' if bx.get("fit_min") else ""
            text = str(bx.get("text", "")).replace("\x0b", "\n")
            if bx.get("paras"):
                body = _canvas_paras(bx["paras"], size, color)
            elif bx.get("bullets"):   # editor shorthand: one bullet per line, each its own native paragraph
                body = _canvas_paras([{"t": ln, "bullet": "\u2022"} for ln in text.split("\n") if ln.strip()], size, color)
            else:
                body = rich(text)
            rot = ""
            if _isnum(bx.get("rotate")) and abs(float(bx["rotate"])) >= 1:
                rot = f";transform:rotate({float(bx['rotate']):.1f}deg);transform-origin:center center"
            if bx.get("vert") in ("vert", "eaVert", "vert270"):
                extra += "writing-mode:vertical-rl;"
            out.append(f'<div class="abs cvs-t" {tag} data-fit{fmin} style="{pos};overflow:hidden;display:flex;align-items:{valign};'
                       f'justify-content:{ {"left": "flex-start", "center": "center", "right": "flex-end"}[align]}{rot}">'
                       f'<div data-x="text"{under}{ground} style="font-size:calc({size:.1f}px*var(--fit,1));line-height:{line:g};color:{color};font-weight:{weight};'
                       f'text-align:{align};white-space:{wrap};width:100%;{extra}">{body}</div></div>')
    out.append("</div>")
    return "".join(out)


# Fonts a box may name (studio Format panel): a name, the CSS stack it renders with. PPTX takes the first face.
BOX_FONTS = {"sans": "Inter, 'Segoe UI', Arial, 'Microsoft YaHei', sans-serif",
             "serif": "Georgia, 'Times New Roman', 'Songti SC', serif",
             "mono": "Consolas, 'Courier New', monospace",
             "arial": "Arial, 'Microsoft YaHei', sans-serif",
             "yahei": "'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif",
             "georgia": "Georgia, serif"}
BOX_SHAPES = ("rect", "round", "ellipse")


def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _row_shares(rows: list) -> list[float]:
    """Row height shares. A stored 0 is missing, not a full share of 1 (that collapsed the real rows)."""
    vals = [float(r["h"]) if isinstance(r, dict) and _isnum(r.get("h")) else None for r in rows]
    if not vals:
        return []
    if all(v is None or v <= 0 for v in vals):
        return [1.0] * len(vals)
    avg = sum(v for v in vals if v and v > 0) / max(1, sum(1 for v in vals if v and v > 0))
    return [v if v and v > 0 else avg for v in vals]


def _box_face(bx: dict, w: float, h: float) -> str:
    """CSS for a box's own face: fill, line, corner radius, shadow, opacity. Empty when it has none."""
    css = []
    op = float(bx["opacity"]) if _isnum(bx.get("opacity")) and 0 <= float(bx["opacity"]) < 1 else 1.0
    if bx.get("fill"):   # see-through is the fill's alpha, so PPTX keeps it on the native shape
        r, g, b = hex_rgb(bx["fill"])
        css.append(f"background:rgba({r},{g},{b},{op:.2f})" if op < 1 else f"background:{bx['fill']}")
    if bx.get("line_color") and _isnum(bx.get("line_w", 2)) and float(bx.get("line_w", 2)) > 0:
        dash = "dashed" if bx.get("dash") else "solid"
        css.append(f"border:{float(bx.get('line_w', 2)):g}px {dash} {bx['line_color']};box-sizing:border-box")
    shape = bx.get("shape") if isinstance(bx.get("shape"), str) else None   # a shape object draws itself
    if shape == "ellipse":
        css.append("border-radius:50%")
    elif _isnum(bx.get("radius")) or shape == "round":
        css.append(f"border-radius:{min(float(bx.get('radius', 24)), min(w, h) / 2):.0f}px")
    if bx.get("shadow"):
        css.append("box-shadow:0 8px 24px rgba(0,0,0,.18)")
    if not css and not shape:
        return ""
    return ";".join(css)


def _canvas_run_html(p: dict, size: float, color: str) -> str:
    """A paragraph's text: per-run size, colour and weight when the original mixed them in one box."""
    if p.get("runs"):
        parts = []
        for r in p["runs"]:
            st = []
            if r.get("px") and abs(float(r["px"]) - size) > 0.5:
                st.append(f"font-size:calc({float(r['px']):.1f}px*var(--fit,1))")
            if r.get("color") and r["color"] != color:
                st.append(f"color:{r['color']}")
            if r.get("bold"):
                st.append("font-weight:700")
            inner = rich(str(r.get("t", "")).replace(chr(11), chr(10)))
            parts.append(f'<span style="{";".join(st)}">{inner}</span>' if st else inner)
        return "".join(parts)
    return rich(str(p.get("t", "")).replace(chr(11), chr(10)))


def _canvas_paras(paras: list, size: float = 24.0, color: str = "") -> str:
    """Paragraphs of a canvas text box with their bullets (drawn by CSS, written natively in the PPTX) and levels; a
    soft line break (\\n) stays inside its paragraph. A paragraph may keep its own size, colour and alignment."""
    out = []
    for p in paras:
        lvl = max(0, min(8, int(p.get("level") or 0)))
        bu = p.get("bullet")
        attrs = ' data-soft="1"' + (f' data-bu="{esc(bu)}"' if bu else "") + (f' data-num="{esc(p["num"])}"' if p.get("num") else "") + \
            f' data-lvl="{lvl}"'
        pad = (lvl + (1 if bu else 0)) * 1.25
        css = f"padding-left:{pad:.2f}em"
        if p.get("space_before"):
            css += f";margin-top:calc({float(p['space_before']):.2f}px*var(--fit,1))"
            attrs += f' data-sb="{float(p["space_before"]):.2f}"'
        if p.get("space_after"):
            css += f";margin-bottom:calc({float(p['space_after']):.2f}px*var(--fit,1))"
            attrs += f' data-sa="{float(p["space_after"]):.2f}"'
        if p.get("line"):
            css += f";line-height:{1.2 * float(p['line']):.3f}"
            attrs += f' data-lh="{float(p["line"]):.3f}"'
        elif p.get("line_px"):
            css += f";line-height:calc({float(p['line_px']):.2f}px*var(--fit,1))"
            attrs += f' data-lhpx="{float(p["line_px"]):.2f}"'
        if p.get("bullet_color"):
            css += f";--bu-c:{p['bullet_color']}"
            attrs += f' data-buc="{esc(p["bullet_color"])}"'
        if p.get("bullet_size"):
            css += f";--bu-s:{float(p['bullet_size']):.3f}"
            attrs += f' data-bus="{float(p["bullet_size"]):.3f}"'
        if p.get("size") and abs(float(p["size"]) - size) > 0.5:
            css += f";font-size:calc({float(p['size']):.1f}px*var(--fit,1))"
        if p.get("color") and p["color"] != color:
            css += f";color:{p['color']}"
        if p.get("align") in ("left", "center", "right"):
            css += f";text-align:{p['align']}"
        out.append(f'<div class="cvs-p"{attrs} style="{css}">{_canvas_run_html(p, size, color)}</div>')
    return "".join(out)


# Office fonts and the metric twin a browser can use in their place (same widths, so lines wrap alike).
FONT_TWINS = {"calibri": "Carlito", "cambria": "Caladea", "arial": "Liberation Sans", "helvetica": "Liberation Sans",
              "times new roman": "Liberation Serif", "courier new": "Liberation Mono", "arial narrow": "Liberation Sans Narrow",
              "microsoft yahei": "Noto Sans CJK SC", "simsun": "Noto Serif CJK SC", "simhei": "Noto Sans CJK SC",
              "dengxian": "Noto Sans CJK SC", "等线": "Noto Sans CJK SC", "微软雅黑": "Noto Sans CJK SC", "宋体": "Noto Serif CJK SC"}


def font_stack(name: str) -> str:
    """CSS font-family for an Office font: the font itself first (the PPTX keeps its name), then its metric twin."""
    name = str(name).replace("'", "").replace('"', "").strip()[:60]
    twin = FONT_TWINS.get(name.lower())
    serif = any(k in name.lower() for k in ("times", "cambria", "serif", "song", "宋"))
    return ", ".join(x for x in (f"'{name}'", f"'{twin}'" if twin else "", "serif" if serif else "sans-serif") if x)


def _canvas_shape(sp: dict, pos: str, tag: str, w: float, h: float) -> str:
    """A filled rectangle, rounded rectangle or ellipse from the original, drawn as a box the PPTX writes natively."""
    kind = sp.get("kind", "rect")
    css = [pos]
    if sp.get("fill"):
        css.append(f"background:{sp['fill']}")
    if sp.get("line"):
        css.append(f"border:{max(0.5, float(sp.get('line_w') or 1)):.2f}px solid {sp['line']};box-sizing:border-box")
    if kind == "round":
        css.append(f"border-radius:{float(sp.get('radius', 0.16667)) * min(w, h):.1f}px")
    elif kind == "ellipse":
        css.append("border-radius:50%")
    return f'<div class="abs" data-x="box" {tag} style="{";".join(css)}"></div>'


def _canvas_table(t: dict, w: float, h: float, st) -> str:
    """A table in the original's own look: every cell's fill, borders, font, size, weight, colour and alignment,
    its column widths and row heights, merged cells. Measured from the DOM, it is a native table in the PPTX."""
    cols = [float(c) for c in t.get("cols") or []]
    tot = sum(cols) or 1.0
    colgroup = "".join(f'<col style="width:{c / tot * w:.1f}px">' for c in cols)
    rows = t.get("rows") or []
    shares = _row_shares(rows)
    htot = sum(shares) or 1.0
    body = []
    for r, share in zip(rows, shares):
        rh = share / htot * h
        tds = []
        for c in r.get("cells") or []:
            if c.get("spanned"):
                continue
            css = [f"background:{c['fill']}" if c.get("fill") else "background:transparent",
                   f"color:{c.get('color') or st.c['ink']}", f"font-size:calc({float(c.get('size') or 18):.1f}px*var(--fit,1))",
                   f"font-weight:{700 if c.get('bold') else 400}", f"text-align:{c.get('align') or 'left'}",
                   "vertical-align:middle", "padding:0 9px", "overflow:hidden", "line-height:1.15"]
            if c.get("font"):
                css.append(f"font-family:{font_stack(c['font'])}")
            for side, name in (("t", "top"), ("r", "right"), ("b", "bottom"), ("l", "left")):
                bw, bc = (c.get("borders") or {}).get(side) or [0, None]
                css.append(f"border-{name}:{float(bw):.2f}px solid {bc}" if bw and bc else f"border-{name}:0")
            span = c.get("span") or [1, 1]
            attrs = (f' rowspan="{int(span[0])}"' if int(span[0]) > 1 else "") + (f' colspan="{int(span[1])}"' if int(span[1]) > 1 else "")
            text = esc(str(c.get("t", ""))).replace("\x0b", "\n").replace("\n", "<br>")
            tds.append(f'<td{attrs} style="{";".join(css)}"><span data-ct>{text}</span></td>')
        body.append(f'<tr style="height:{rh:.1f}px">{"".join(tds)}</tr>')
    return (f'<table class="cvs-tbl" data-x="table" data-fit style="width:{w:.0f}px;height:{h:.0f}px;table-layout:fixed;'
            f'border-collapse:collapse;border-spacing:0">{colgroup}{"".join(body)}</table>')


FULL_FN = {"cover": F_cover, "hero_image": F_hero_image, "section": F_section, "statement": F_statement,
           "agenda": F_agenda, "closing": F_closing, "quote": F_quote, "canvas": F_canvas}
