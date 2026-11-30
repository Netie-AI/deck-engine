"""Archetypes: where blocks go. Every archetype computes absolute boxes on the 1920x1080 canvas,
so charts are drawn at their real size and the PPTX exporter gets exact positions.

Seeded art direction lives here: side swaps, column ratios, cover and section compositions.
The pack limits the options; the seed picks among them."""
from __future__ import annotations

import math

from . import blocks as B
from .util import SLIDE_W, SLIDE_H, Rng, esc, rich, est_lines

CONTENT = ("auto", "dashboard", "exhibits", "chart_drivers", "table", "spotlight", "framework",
           "diagram_side", "columns", "grid", "split", "stack")
FULL = ("cover", "section", "statement", "agenda", "closing", "quote")
ARCHETYPES = CONTENT + FULL

FAMILY = {  # visual family, used by the rhythm rule (no three in a row)
    "dashboard": "dashboard", "exhibits": "evidence", "chart_drivers": "evidence", "table": "table",
    "spotlight": "image", "framework": "diagram", "diagram_side": "diagram", "columns": "grid",
    "grid": "grid", "split": "split", "stack": "split", "cover": "cover", "section": "transition",
    "statement": "statement", "agenda": "toc", "closing": "closing", "quote": "statement",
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


def frame(slide, st):
    m = st.margin
    top = m * (0.75 if st.density == "dense" else 0.85)
    right_reserved = 0
    if st.chrome.get("tabs") and slide.get("_tabs"):
        right_reserved = 120 * len(slide["_tabs"]) + 20
    elif slide.get("kicker") and st.title_style in ("plain", "rule", "bar"):
        right_reserved = 280
    title_w = SLIDE_W - 2 * m - right_reserved
    hh = head_height(slide, st, title_w)
    foot_h = 34
    body_y = top + hh + st.gap * 0.6
    body_bottom = SLIDE_H - max(m * 0.62, 40) - foot_h
    return {"head": (m, top, SLIDE_W - 2 * m, hh), "title_w": title_w,
            "body": (m, body_y, SLIDE_W - 2 * m, body_bottom - body_y),
            "foot": (m, SLIDE_H - max(m * 0.62, 40) - 22, SLIDE_W - 2 * m, 30)}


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


def vstack(blist, box, st):
    """Stack blocks vertically. Fixed blocks (kpis, callout) get what they need;
    flexible blocks share the rest by weight."""
    x, y, w, h = box
    gap = st.gap
    fixed = {i: B.min_height(b, w, st) for i, b in enumerate(blist) if b["type"] in ("kpis", "callout") or b.get("fixed")}
    flex = [i for i in range(len(blist)) if i not in fixed]
    remain = h - sum(fixed.values()) - gap * (len(blist) - 1)
    wts = {i: blist[i].get("weight", 1) for i in flex}
    if flex:
        # give text-like blocks at least their estimated need when charts can spare it
        need = {i: B.min_height(blist[i], w, st) for i in flex if blist[i]["type"] in ("bullets", "text", "table", "events")}
        tot_w = sum(wts.values())
        heights = {i: remain * wts[i] / tot_w for i in flex}
        for i, nh in need.items():
            if heights[i] < nh and "weight" not in blist[i]:
                donors = [j for j in flex if j not in need]
                spare = sum(heights[j] - 220 for j in donors if heights[j] > 220)
                take = min(nh - heights[i], spare)
                if take > 0:
                    heights[i] += take
                    for j in donors:
                        if heights[j] > 220:
                            heights[j] -= take * (heights[j] - 220) / spare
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
    if len(charts) >= 3:
        return "exhibits"
    if "diagram" in types:
        return "diagram_side" if len(bl) > 1 else "framework"
    if len(charts) == 1 and "bullets" in types and len(bl) <= 3:
        return "chart_drivers"
    if types and types[0] == "table" and len([t for t in types if t != "callout"]) == 1:
        return "table"
    core = [t for t in types if t != "callout"]
    if len(core) in (3, 4) and len(set(core)) == 1:
        return "columns"
    if len(core) == 2:
        return "split"
    if len(core) >= 4:
        return "grid"
    return "stack"


# ---------------------------------------------------------------- content archetypes

def _peel_callout(bl, box, st):
    """Callouts go to the bottom, full width."""
    calls = [b for b in bl if b["type"] == "callout"]
    rest = [b for b in bl if b["type"] != "callout"]
    x, y, w, h = box
    placed = []
    for c in reversed(calls):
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
    texts = [b for b in bl if b["type"] in ("text", "bullets", "events")]
    rest = [b for b in bl if b not in imgs + cards + texts]
    ratio = _pick(st, "sp_ratio", [0.42, 0.40, 0.45], s)
    left_img = _pick(st, "sp_side", [True, True, False], s)
    a, b = hsplit(box, [ratio, 1 - ratio] if left_img else [1 - ratio, ratio], st.gap * 1.3)
    lb, rb = (a, b) if left_img else (b, a)
    lx, ly, lw, lh = lb
    if imgs and texts:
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
    bl, box, out = _peel_callout(s["blocks"], box, st)
    main = bl[0]
    out.append((*box, main))
    return out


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
    for c, b in zip(hsplit(box, wts, st.gap * 1.4), bl[:2]):
        out.append((*c, b))
    if len(bl) > 2:
        out[-1] = out[-1]  # extra blocks are ignored by split; the critic reports them
    return out


def L_stack(s, box, st):
    bl, box, out = _peel_callout(s["blocks"], box, st)
    return out + vstack(bl, box, st)


CONTENT_FN = {"dashboard": L_dashboard, "exhibits": L_exhibits, "chart_drivers": L_chart_drivers, "table": L_table,
              "spotlight": L_spotlight, "framework": L_framework, "diagram_side": L_diagram_side, "columns": L_columns,
              "grid": L_grid, "split": L_split, "stack": L_stack}


def place(slide, st):
    layout = slide.get("layout", "auto")
    if layout == "auto":
        layout = choose(slide)
    fr = frame(slide, st)
    return layout, fr, CONTENT_FN[layout](slide, fr["body"], st)


# ---------------------------------------------------------------- full-bleed archetypes

def _meta_row(meta, color, muted, st):
    cells = "".join(f'<div class="cv-meta-cell"><div data-x="text" class="cv-meta-v">{esc(m.get("value", ""))}</div>'
                    f'<div data-x="text" class="cv-meta-l" style="color:{muted}">{esc(m.get("label", ""))}</div></div>' for m in meta)
    return f'<div class="cv-meta" style="color:{color}">{cells}</div>'


def F_cover(s, st, ctx):
    comp = s.get("variant", {}).get("cover") if isinstance(s.get("variant"), dict) else None
    allowed = st.hero.get("covers") or (["full-bleed", "split"] if st.hero.get("scrim") else ["split", "band", "type"])
    comp = comp or rng_for(st, s).pick("cover", allowed)
    img = s.get("image") or {"art": rng_for(st, s).pick("cover-art", st.hero.get("art", ["gradient"])), "hero": True}
    m = st.margin
    kicker = f'<div data-x="text" class="cv-kicker">{esc(s.get("kicker", ""))}</div>' if s.get("kicker") else ""
    title = f'<h1 data-x="text" class="cv-title">{rich(s.get("title", ""))}</h1>'
    sub = f'<div data-x="text" class="cv-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else ""
    brand = f'<div data-x="text" class="cv-brand">{esc(ctx["meta"].get("brand", ""))}</div>' if ctx["meta"].get("brand") else ""
    conf = f'<div data-x="box" class="cv-conf">{esc(ctx["meta"].get("label", ""))}</div>' if ctx["meta"].get("label") else ""
    credit = f'<div data-x="text" class="cv-credit">{esc(img.get("credit", ""))}</div>' if img.get("credit") else ""
    meta = s.get("meta", [])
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
        img = s.get("image") or {"art": rng_for(st, s).pick(f"sec-art:{s.get('_i')}", st.hero.get("art", ["gradient"])), "hero": True}
        iw = SLIDE_W * 0.38
        return (f'<div class="sc sc-split"><div style="position:absolute;right:0;top:0">{B.img_tag(img, iw, SLIDE_H, st, ctx)}</div>'
                f'<div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.3:.0f}px;width:{SLIDE_W - iw - 2 * m:.0f}px">'
                f'<div data-x="text" class="sc-num">{num}</div>{title}{sub}</div></div>')
    return (f'<div class="sc sc-wm" style="background:var(--hero-bg)"><div data-x="text" class="sc-wmnum">{num}</div>'
            f'<div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.36:.0f}px;width:{SLIDE_W * 0.7:.0f}px">'
            f'<div data-x="text" class="sc-tag">{esc(s.get("kicker", ""))}</div>{title}{sub}</div></div>')


def F_statement(s, st, ctx):
    m = st.margin
    img = s.get("image")
    tw = SLIDE_W * (0.5 if img else 0.8)
    bn = s.get("big", {})
    big = B._big_number({"type": "big_number", **bn}, tw - m, SLIDE_H * 0.5, st, ctx) if bn else ""
    out = [f'<div class="st-wrap" style="position:absolute;left:{m}px;top:{m:.0f}px;width:{tw - m:.0f}px;height:{SLIDE_H - 2 * m:.0f}px">'
           + (f'<div data-x="text" class="st-kicker">{esc(s.get("kicker", ""))}</div>' if s.get("kicker") else "")
           + f'<div style="height:{SLIDE_H * 0.5:.0f}px">{big}</div>'
           + f'<div data-x="text" class="st-text" data-fit>{rich(s.get("title", ""))}</div>'
           + (f'<div data-x="text" class="st-note">{rich(s.get("text", ""))}</div>' if s.get("text") else "")
           + '</div>']
    if img:
        side = SLIDE_H - 2 * m - 70
        x = SLIDE_W - m - side
        out.append(f'<div style="position:absolute;left:{x:.0f}px;top:{m:.0f}px">{B.img_tag(img, side, side, st, ctx)}'
                   + (f'<div data-x="text" class="img-cap" style="width:{side:.0f}px;margin-top:12px">{rich(img.get("caption", ""))}</div>' if img.get("caption") else "")
                   + '</div>')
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
    lst = "".join(f'<li data-x="text">{rich(i)}</li>' for i in items)
    return (f'<div class="cl" style="background:var(--hero-bg)"><div style="position:absolute;left:{m}px;top:{SLIDE_H * 0.3:.0f}px;width:{SLIDE_W * 0.7:.0f}px">'
            f'<h1 data-x="text" class="cl-title">{rich(s.get("title", "Thank you"))}</h1>'
            + (f'<div data-x="text" class="cl-sub">{rich(s.get("subtitle", ""))}</div>' if s.get("subtitle") else "")
            + (f'<ul class="cl-list">{lst}</ul>' if lst else "") + '</div></div>')


def F_quote(s, st, ctx):
    m = st.margin
    return (f'<div class="qs"><div style="position:absolute;left:{m * 2}px;top:{SLIDE_H * 0.22:.0f}px;width:{SLIDE_W - 4 * m:.0f}px">'
            f'<div class="qt-mark big">&#8220;</div><div data-x="text" class="qs-text">{rich(s.get("title", ""))}</div>'
            + (f'<div data-x="text" class="qs-by">{esc(s.get("by", ""))}</div>' if s.get("by") else "") + '</div></div>')


FULL_FN = {"cover": F_cover, "section": F_section, "statement": F_statement, "agenda": F_agenda,
           "closing": F_closing, "quote": F_quote}
