"""Block renderers. Each one fills an exact w x h box. Text carries data-x="text" so the
PPTX exporter makes it a native, editable text box; shapes carry data-x="box"."""
from __future__ import annotations

import base64
import math
import mimetypes
import re
from pathlib import Path

from . import art, charts, diagrams, icons
from .util import image_ref, esc, fmt_num, rich, est_lines, text_width, mix, luminance, hex_rgb

TYPES = ("kpis", "chart", "table", "bullets", "text", "callout", "image", "image_cards",
         "big_number", "events", "diagram", "timeline", "quote", "spacer", "cards")
TONES = ("accent", "accent2", "good", "bad", "warn", "neutral", "ink")
TINTS = {"lavender": "#EEEAF7", "cream": "#FBF3E9", "blue": "#E9F0FA", "pink": "#FBEAEC", "green": "#EAF5EC",
         "peach": "#FDEDE0", "grey": "#F2F2F4"}   # zone tints measured on the reference pages (one hue per group)

PANEL_HEAD = 46  # px reserved for a panel header line


# ---------------------------------------------------------------- panels

def panel_style(b: dict, st) -> str:
    if b.get("panel") is False:
        return "bare"
    if b["type"] in ("kpis", "callout", "image", "image_cards", "big_number", "quote", "spacer", "cards"):
        return "bare"
    if b["type"] == "diagram" and b.get("diagram") in ("house", "matrix", "layers", "arch", "delta"):
        return "bare"
    return b.get("panel") or st.card


def panel_inner(b, w, h, st):
    """Inner box size after panel padding and header."""
    ps = panel_style(b, st)
    pad = {"bare": 0, "none": 0, "strip": 14, "filled": 20, "outline": 20, "glass": 22, "fade": 18, "halo": 20, "lift": 20}.get(ps, 18)
    head = (PANEL_HEAD if ps != "strip" else 42) if (b.get("title") or b.get("note")) and ps != "bare" else 0
    if ps == "bare" and b.get("title") and b["type"] not in ("callout", "quote"):
        head = PANEL_HEAD
    border = 2 if ps in ("strip", "outline", "glass", "fade") else 0      # 1px border top and bottom
    lift = 8 if head and ps in ("filled", "outline", "glass", "halo", "lift") else 0  # .p-head margin-top
    rule = 6 if head and ps in ("none", "bare") else 0               # .p-head margin-bottom
    take = take_height(b, w - 2 * max(pad, 14), st)
    return w - 2 * pad - border, h - head - 2 * pad - border - lift - rule - take, ps, pad, head


TAKE_TYPES = ("chart", "table", "diagram", "text", "image", "events", "timeline")


def take_height(b, w, st) -> float:
    """A one-line takeaway under an exhibit: what the reader should see in it."""
    if not b.get("takeaway") or b.get("type") not in TAKE_TYPES:
        return 0.0
    lines = min(3, est_lines(b["takeaway"], st.t["small"], w - 24, bold=True))
    return lines * st.t["small"] * 1.4 + 24


def wrap_panel(b, w, h, st, inner_html):
    _, _, ps, pad, head = panel_inner(b, w, h, st)
    head_html = ""
    if head:
        note = f'<span data-x="text" class="p-note">{esc(b.get("note", ""))}</span>' if b.get("note") else ""
        num = f'<span data-x="box" class="p-num">{esc(b["num"])}</span>' if b.get("num") else ""
        fade = ""
        if ps == "fade":   # grey strip fading to clear behind a red bar (measured: alpha 100 to 10)
            r, g, b_ = hex_rgb(st.c["card"])
            fade = f"background:linear-gradient(90deg, rgb({r},{g},{b_}) 0%, rgba({r},{g},{b_},0.1) 100%);"
        head_html = (f'<div class="p-head p-head-{ps}" style="{fade}height:{head}px">{num}'
                     f'<span data-x="text" class="p-title">{rich(b.get("title", ""))}</span>{note}</div>')
    take_html = ""
    th = take_height(b, w - 2 * max(pad, 14), st)
    if th:
        side = max(pad, 14)
        take_html = (f'<div class="p-take" data-fit style="height:{th:.0f}px;margin:0 {side}px">'
                     f'<span data-x="box" class="p-take-mark"></span><span data-x="text" class="p-take-text">{rich(b["takeaway"])}</span></div>')
    box = "" if ps in ("bare", "none") else ' data-x="box"'
    tint = TINTS.get(b.get("tint", ""))
    extra, tstyle = "", ""
    if tint:   # a pastel zone that groups what is inside it
        box = ' data-x="box"'
        extra = f' panel-tint" data-bg="{tint}'
        tstyle = f"background:{tint};border-color:{tint};"
    return (f'<div class="panel panel-{ps}{extra}"{box} style="{tstyle}width:{w:.0f}px;height:{h:.0f}px">'
            f'{head_html}<div class="p-body" style="padding:{pad}px;{"padding-top:" + str(pad) + "px;" if ps != "strip" else ""}">'
            f'{inner_html}</div>{take_html}</div>')


def render(b: dict, w: float, h: float, st, ctx) -> str:
    t = b.get("type")
    if t not in TYPES:
        raise ValueError(f"block type '{t}' not in {TYPES}")
    iw, ih, *_ = panel_inner(b, w, h, st)
    inner = globals()["_" + t](b, iw, ih, st, ctx)
    return wrap_panel(b, w, h, st, inner)


# ---------------------------------------------------------------- images

def image_src(img: dict, w: int, h: int, st, ctx) -> tuple[str, str]:
    """Return (src for HTML, kind) where kind is 'file' or 'art'."""
    if img.get("art"):
        if img.get("hero"):
            hb = st.hero.get("bg", "")
            deep = hb if hb.startswith("#") and len(hb) == 7 else ("#07142A" if st.hero.get("scrim") else st.c["accent2"])
            if not st.hero.get("scrim"):
                deep = st.c["accent2"] if st.c["accent2"].startswith("#") else "#0A3D91"
            pal = {"paper": st.c["paper"], "accent": st.hero.get("accent", st.c["accent"]), "deep": deep,
                   "glow": mix(st.hero.get("accent", st.c["accent"]), deep, 0.55), "line": st.c["line"]}
        else:
            pal = {"paper": st.c["paper"], "accent": st.c["accent"],
                   "deep": st.c["paper"] if st.dark else st.c["accent2"],
                   "glow": st.c["accent"], "line": st.c["line"]}
        if img.get("palette"):
            pal.update(img["palette"])
        return art.data_uri(img["art"], max(int(w), 200), max(int(h), 200), pal, f'{st.seed}:{ctx.get("slide")}:{img["art"]}'), "art"
    p = image_ref(img.get("src", ""), ctx.get("base_dir"))
    if isinstance(p, str):
        return p, "file"
    mime = mimetypes.guess_type(str(p))[0] or "image/jpeg"
    ctx.setdefault("image_files", {})[str(p)] = True
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode(), "file"


def img_tag(img: dict, w, h, st, ctx, cls="img") -> str:
    src, kind = image_src(img, w, h, st, ctx)
    gray = img.get("filter", st.photo_filter) == "grayscale" and kind == "file"
    focus = img.get("focus", "50% 50%")
    path = img.get("src", "") if kind == "file" else ""
    if path and not path.startswith(("http", "data:")) and ctx.get("base_dir") and not Path(path).is_absolute():
        path = str(Path(ctx["base_dir"]) / path)
    return (f'<img class="{cls}" data-x="image" data-kind="{kind}" data-path="{esc(path)}" data-gray="{1 if gray else 0}" '
            f'src="{src}" style="width:{w:.0f}px;height:{h:.0f}px;object-fit:{"contain" if img.get("fit") == "contain" else "cover"};object-position:{focus};'
            f'{"filter:grayscale(1);" if gray else ""}" alt="{esc(img.get("alt", ""))}">')


def tone_color(tone, st, default="accent") -> str:
    t = tone if tone in TONES else default
    return st.c["muted"] if t == "neutral" else st.c.get(t, st.c["accent"])


def icon_html(name, px, st, tone="accent", tile=True, cls="") -> str:
    """A line icon (our own set, icons.py). In a soft tile it reads as a marker; bare it sits inline.
    PPTX: the tile is a native shape, the glyph a small picture listed in pptx_fallbacks."""
    if not name:
        return ""
    color = tone_color(tone, st)
    if not tile:
        return f'<span class="ico-bare {cls}">{icons.svg(name, px, color, 1.75)}</span>'
    return (f'<span data-x="box" class="ico-tile ico-{tone if tone in TONES else "accent"} {cls}" style="width:{px:.0f}px;height:{px:.0f}px">'
            f'{icons.svg(name, px * 0.56, color, 1.8)}</span>')


# ---------------------------------------------------------------- blocks

def _kpis(b, w, h, st, ctx):
    items = b.get("items", [])
    n = max(len(items), 1)
    gap = st.gap
    stack = b.get("style") == "stack" or (n > 1 and (w - gap * (n - 1)) / n < 240 and h > n * 120)
    if stack:  # narrow side column: tiles one above the other
        tw, th = w, (h - gap * (n - 1)) / n
    else:
        tw, th = (w - gap * (n - 1)) / n, h
    compact = th < 150
    if b.get("style") == "ring":
        return _kpi_rings(b, w, h, st, ctx)
    style = b.get("style") if b.get("style") in ("card", "rule") else st.rng.pick(f"kpi:{ctx.get('slide')}", ["card", "card", "rule"] if st.card != "none" else ["rule"])
    out = []
    for i, it in enumerate(items):
        x, y = (0, i * (th + gap)) if stack else (i * (tw + gap), 0)
        # the number gets whatever height is left after padding, label row and foot, so tiles never overflow
        label_h = max(st.t["small"] * 1.3, st.t["foot"] * 1.25 + 10)
        foot_h = st.t["foot"] * 1.4 + 8 if it.get("foot") else 0
        pad_v = 34 if style == "card" else 23
        # a tall tile (stacked side column) lets the number grow instead of leaving it stranded at the bottom
        cap = st.t["kpi"] * (1.6 if th > 220 and not it.get("spark") else 1.0)
        val_px = int(max(22, min(cap, (th - pad_v - label_h - 10 - foot_h) / 1.18)))  # 1.18 = .kpi-val line-height
        delta = it.get("delta")
        tone = it.get("tone") or ("good" if (isinstance(delta, str) and delta.strip().startswith("+")) or (isinstance(delta, (int, float)) and delta > 0) else "bad")
        if it.get("good") is False:
            tone = "bad" if tone == "good" else "good"
        dl = ""
        if delta not in (None, ""):
            dtxt = delta if isinstance(delta, str) else fmt_num(delta, it.get("decimals"), it.get("delta_unit", ""), sign=True)
            dl = f'<span data-x="box" class="pill pill-{tone}">{esc(dtxt)}</span>'
        spark = ""
        sw = tw - 40
        if it.get("spark") and not compact:
            spark = charts.sparkline(it["spark"], sw * 0.55, 46, st.c["accent"] if tone == "good" or st.dark else st.c["accent"], st, fill=True)
        unit = f'<span class="kpi-unit">{esc(it.get("unit", ""))}</span>' if it.get("unit") else ""
        foot = f'<div data-x="text" class="kpi-foot">{rich(it.get("foot", ""))}</div>' if it.get("foot") else ""
        cls = "kpi kpi-card" if style == "card" else "kpi kpi-rule"
        boxattr = ' data-x="box"' if style == "card" else ""
        out.append(
            f'<div class="{cls}"{boxattr} style="left:{x:.0f}px;top:{y:.0f}px;width:{tw:.0f}px;height:{th:.0f}px">'
            f'<div class="kpi-top">{icon_html(it.get("icon"), 30, st, it.get("icon_tone", "accent2"), tile=False, cls="kpi-ico")}'
            f'<span data-x="text" class="kpi-label">{rich(it.get("label", ""))}</span>{dl}</div>'
            f'<div class="kpi-mid"{" style=\"align-items:center\"" if th > 220 else ""}><div data-x="text" class="kpi-val" style="font-size:{val_px}px">{esc(it.get("value", ""))}{unit}</div>{spark}</div>'
            f'{foot}</div>')
    return f'<div class="kpis" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _kpi_rings(b, w, h, st, ctx):
    """Circled figures: each value sits in an accent ring, its label and note beside or under it."""
    items = b.get("items", [])
    n = max(len(items), 1)
    gap = st.gap
    tw = (w - gap * (n - 1)) / n
    side = tw >= 2.1 * min(h, 190)      # wide tile: ring left, words right; else ring on top
    d = min(h - 16, 190, tw * (0.42 if side else 0.8)) if side else min(h * 0.58, 170, tw * 0.8)
    out = []
    for i, it in enumerate(items):
        val = str(it.get("value", ""))
        px = max(20, min(d * 0.34, d * 1.5 / max(len(val), 1)))
        tone = it.get("tone", "accent" if i == 0 else "accent2")
        unit = f'<span class="kr-unit">{esc(it.get("unit", ""))}</span>' if it.get("unit") else ""
        ring = (f'<div data-x="box" class="kr-ring kr-{tone if tone in TONES else "accent"}" style="width:{d:.0f}px;height:{d:.0f}px">'
                f'<span data-x="text" class="kr-val v-{tone if tone in TONES else "accent"}" style="font-size:{px:.0f}px">{esc(val)}{unit}</span></div>')
        words = (f'<div class="kr-words" data-fit>'
                 + (f'<div data-x="text" class="kr-label">{rich(it.get("label", ""))}</div>' if it.get("label") else "")
                 + (f'<div data-x="text" class="kr-foot">{rich(it["foot"])}</div>' if it.get("foot") else "") + '</div>')
        out.append(f'<div class="kr{" kr-side" if side else ""}" style="left:{i * (tw + gap):.0f}px;width:{tw:.0f}px;height:{h:.0f}px">{ring}{words}</div>')
    return f'<div class="kpis" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _chart(b, w, h, st, ctx):
    ctx["chart_n"] = ctx.get("chart_n", 0) + 1
    lang = (ctx.get("meta") or {}).get("lang")
    return charts.render(dict(b, _lang=lang) if lang else b, w, h, st, chart_id=f'{ctx.get("slide")}-{ctx["chart_n"]}')


def _fmt_cell(col, v, st, colmax):
    f = col.get("format", "text")
    if v is None or v == "":
        return '<span class="ct-empty"></span>', ""
    if isinstance(v, str) and f in ("delta", "bar", "heat"):
        # a bound total row arrives as text ("2,040" from {{totals.cost:,.0f}}): read it back as the number it shows
        n = _str_num(v)
        if n is None:
            return f'<span data-ct>{rich(v)}</span>', ""
        v = n
    if f == "num":
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>', ""
    if f == "pct":
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals", 1), "%"))}</span>', ""
    if f == "heat":
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>', "heatcell"
    if f == "delta":
        good = (v >= 0) if col.get("higher_is_better", True) else (v <= 0)
        cls = "pos" if good else "neg"
        return f'<span data-ct class="{cls}">{esc(fmt_num(v, col.get("decimals", 1), col.get("unit", "%"), sign=True))}</span>', ""
    if f == "bar":
        frac = max(0.0, min(1.0, (v or 0) / (colmax or 1)))
        vw = col.get("_vw")     # the column's widest value: the number keeps that width, the bar takes the rest
        bs, vs = (f' style="width:calc(100% - {vw + 12:.0f}px)"', f' style="width:{vw:.0f}px"') if vw else ("", "")
        return (f'<span class="cbar"{bs}><span data-x="box" class="cbar-fill" style="width:{frac * 100:.1f}%"></span></span>'
                f'<span data-ct class="cbar-val"{vs}>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>'), "barcell"
    if f == "spark":
        return charts.sparkline(v, 120, 30, st.c["accent2"] if st.pack["name"] in ("consult", "research") else st.c["accent"], st, dot=True), "sparkcell"
    if f == "status":
        tone = {"ok": "good", "on track": "good", "watch": "warn", "risk": "bad", "below hurdle": "bad", "off track": "bad"}.get(str(v).lower(), col.get("tones", {}).get(v, "neutral"))
        return f'<span data-x="box" class="pill pill-{tone}">{esc(v)}</span>', "pillcell"
    return f'<span data-ct>{rich(v)}</span>', ""


_TOKEN = re.compile(r"[A-Za-z0-9.,%+\-()/:'_&]+|\S")    # a run of Latin letters, digits and signs, or one other character


def _longest(s, px, bold=False) -> float:
    """The widest piece of s that cannot break: a Latin word or a formatted number; CJK breaks anywhere."""
    return max((text_width(t, px, bold) for t in _TOKEN.findall(str(s))), default=0.0)


def _floor_widths(cols, rows, weights, w, fs, st):
    """(weights, body font px, columns) such that no column is narrower than its widest unbreakable piece:
    the longest word of its header (caps, letter-spaced), a formatted number, a status pill, a bar's number
    plus a short bar. A table cell hides what does not fit, so a narrower column cuts it off (governance:
    overflow). Columns with room to spare give it up in proportion. When the floors are wider than the
    table, the body font steps down through the pack's smaller sizes (never under 14px); when even that
    does not fit, the weights stay as they were and the measure reports the clipped cells. Bar columns get
    _vw, the width of their widest number, so the bar and not the number gives way."""
    if not cols or w <= 0:
        return weights, fs, cols
    hpx = max(14, st.t["foot"])

    def text_of(c, v):
        f = c.get("format")
        if f in ("num", "pct", "delta", "heat", "bar") and isinstance(v, (int, float)):
            return fmt_num(v, c.get("decimals", 1 if f in ("pct", "delta") else None),
                           {"pct": "%", "delta": c.get("unit", "%")}.get(f, c.get("unit", "")), sign=f == "delta")
        return None

    def floors(px):
        mins, vws = [], []
        for i, c in enumerate(cols):
            lab = str(c.get("label", "")).upper()
            need = max((text_width(t, hpx, True) + len(t) * hpx * 0.06 for t in _TOKEN.findall(lab)), default=0.0)
            f, vw = c.get("format"), 0.0
            for r in rows:
                v = (r or {}).get(c["key"])
                if v is None:
                    continue
                txt = text_of(c, v)
                if f == "status":
                    need = max(need, text_width(str(v), hpx, True) + 22)
                elif f == "bar" and txt is not None:
                    vw = max(vw, text_width(txt, px, True))   # bold: the total row
                elif txt is not None:
                    need = max(need, text_width(txt, px, f == "delta"))
                elif f != "spark":
                    need = max(need, _longest(v, px, c is cols[0]))
            if f == "bar" and vw:
                need = max(need, vw + 12 + 36)       # the number and a bar of at least 36px
            mins.append(need + (14 if i == 0 else 20) + 4)   # cell padding (the first cell keeps 4px on its left)
            vws.append(vw)
        return mins, vws

    sizes = [fs] + [x for x in (st.t["small"], st.t["foot"]) if 14 <= x < fs]
    for px in sizes:
        mins, vws = floors(px)
        if sum(mins) <= w:
            break
    else:
        mins, vws = floors(fs)
        return weights, fs, [dict(c, _vw=vw) if vw else c for c, vw in zip(cols, vws)]
    cols = [dict(c, _vw=vw) if vw else c for c, vw in zip(cols, vws)]
    tw = sum(weights) or 1
    if all(wt / tw * w >= m - 0.5 for wt, m in zip(weights, mins)):
        return weights, px, cols
    fixed = [None] * len(cols)
    for _ in range(len(cols)):
        left = w - sum(f for f in fixed if f is not None)
        free = [i for i, f in enumerate(fixed) if f is None]
        fw = sum(weights[i] for i in free) or 1
        short = [i for i in free if weights[i] / fw * left < mins[i]]
        if not short:
            break
        for i in short:
            fixed[i] = mins[i]
    left = w - sum(f for f in fixed if f is not None)
    free = [i for i, f in enumerate(fixed) if f is None]
    fw = sum(weights[i] for i in free) or 1
    return [fixed[i] if fixed[i] is not None else weights[i] / fw * left for i in range(len(cols))], px, cols


def _str_num(s: str):
    t = s.strip().replace(",", "").replace("−", "-").rstrip("%").strip()
    try:
        x = float(t)
    except ValueError:
        return None
    return int(x) if x.is_integer() and "." not in t else x


def _table(b, w, h, st, ctx):
    cols = b.get("columns", [])
    rows = b.get("rows", [])
    total = b.get("total")
    n = len(rows) + (1 if total else 0)
    head_h = 44
    # 1px cell borders add a pixel per row; rows are fixed heights, so text shrinking can not win it back
    row_h = max(26, min(58, (h - head_h - 3 - n) / max(n, 1)))
    fs = st.t["body"] if row_h >= 46 else (st.t["small"] if row_h >= 34 else max(14, st.t["foot"]))
    hl = set(b.get("highlight_rows", []))
    weights = [c.get("width", 1) for c in cols]
    if cols and not any("width" in c for c in cols):
        # an equal share that would wrap a short label (2026年11月, a name) gives way: each column gets what
        # its short labels need, and what is left is shared out evenly
        need = [max((text_width(str(x), fs, True) for x in [c.get("label", "")] + [r.get(c["key"]) for r in rows]
                     if x is not None and len(str(x)) <= 12), default=0) + 30 for c in cols]
        if any(nd > w / len(cols) for nd in need) and sum(need) <= w:
            weights = [nd + (w - sum(need)) / len(cols) for nd in need]
    weights, fs, cols = _floor_widths(cols, rows + ([total] if total else []), weights, w, fs, st)
    tw = sum(weights)
    colmax = {c["key"]: max((abs(r.get(c["key"]) or 0) for r in rows if isinstance(r.get(c["key"]), (int, float))), default=1) for c in cols}
    heat = {c["key"]: _heat_range(c, rows) for c in cols if c.get("format") == "heat"}
    th = "".join(f'<th style="width:{wt / tw * 100:.2f}%;text-align:{c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "heat") else "left")}">{esc(c.get("label", ""))}</th>'
                 for c, wt in zip(cols, weights))
    body = []
    for i, r in enumerate(rows + ([total] if total else [])):
        is_total = total is not None and i == len(rows)
        cls = "tr-total" if is_total else ("tr-hl" if i in hl else "")
        tds = []
        for c in cols:
            inner, ccls = _fmt_cell(c, r.get(c["key"]), st, colmax[c["key"]])
            al = c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "heat") else "left")
            tint = _heat_style(c, r.get(c["key"]), heat.get(c["key"]), st) if not is_total else ""
            tds.append(f'<td class="{ccls}" style="text-align:{al}{tint}">{inner}</td>')
        body.append(f'<tr class="{cls}" style="height:{row_h:.0f}px">{"".join(tds)}</tr>')
    return (f'<table class="tbl tbl-{b.get("style", "lines")}" data-x="table" style="width:{w:.0f}px;font-size:calc({fs}px*var(--fit,1))">'
            f'<thead><tr style="height:{head_h}px">{th}</tr></thead><tbody>{"".join(body)}</tbody></table>')


def _heat_range(col, rows):
    vals = [r.get(col["key"]) for r in rows]
    vals = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return (min(vals), max(vals)) if vals else None


def _heat_style(col, v, rng, st) -> str:
    """Heat-map cell: the largest value is the strongest tint of the accent, the smallest the palest.
    Magnitude, not goodness: a risk or cost column reads darkest where it is highest."""
    if rng is None or not isinstance(v, (int, float)) or isinstance(v, bool):
        return ""
    lo, hi = rng
    t = (v - lo) / ((hi - lo) or 1)
    k = 0.08 + 0.72 * t

    def ratio(fg, bg):
        a, b = sorted((luminance(fg), luminance(bg)))
        return (b + 0.05) / (a + 0.05)
    inks = ("#FFFFFF", "#111418", st.c["ink"])
    bg = mix(st.c["paper"], st.c["accent"], k)
    ink = max(inks, key=lambda c: ratio(c, bg))
    # Mid tints sit near the crossover; move the tint away from the text colour until it reads (4.5:1).
    want_darker = luminance(ink) > luminance(bg)
    accent_darker = luminance(st.c["accent"]) < luminance(st.c["paper"])
    step = 0.03 if want_darker == accent_darker else -0.03
    while ratio(ink, bg) < 4.5 and 0 <= k + step <= 1:
        k += step
        bg = mix(st.c["paper"], st.c["accent"], k)
    return f";background:{bg};color:{ink}"


def bullet_cols(b, w, st) -> int:
    """Short points in a wide box sit side by side (2 to 4 of them, each in two lines at most), so three
    deliverables do not stand in the left third of a page-wide panel. 0: stack them."""
    items = [{"text": it} if isinstance(it, str) else it for it in b.get("items", [])]
    n = len(items)
    if b.get("row") is False or b.get("cards") or not 2 <= n <= 4 or w < 1100:
        return 0
    cw = w / n - 70
    if any(est_lines(it.get("title", ""), st.t["body"] * 1.15, cw, True) > 2 or est_lines(it.get("text", ""), st.t["body"] * 1.15, cw) > 2
           for it in items):
        return 0
    return n


def _bullets(b, w, h, st, ctx):
    items = b.get("items", [])
    style = b.get("style", "dot")
    out = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            it = {"text": it}
        mark = ""
        if it.get("icon") or (style == "icon" and b.get("icon")):
            mark = icon_html(it.get("icon") or b.get("icon"), 52 if b.get("cards") else 42, st, it.get("tone", "accent"), cls="bl-ico")
        elif style == "numbered":
            mark = f'<span data-x="box" class="bl-num">{it.get("num", i + 1)}</span>'
        elif style == "check":
            mark = '<span data-x="text" class="bl-check">&#10003;</span>'
        elif style == "dot":
            mark = '<span data-x="box" class="bl-dot"></span>'
        val = f'<span data-x="text" class="bl-val">{esc(it.get("value", ""))}</span>' if it.get("value") not in (None, "") else ""
        tag = f' <span data-x="box" class="cd-tag bl-tag">{esc(it["tag"])}</span>' if it.get("tag") else ""
        title = f'<div data-x="text" class="bl-title">{rich(it["title"])}{tag}</div>' if it.get("title") else ""
        text = f'<div data-x="text" class="bl-text">{rich(it.get("text", ""))}</div>' if it.get("text") else ""
        card = " bl-card" if b.get("cards") else ""
        out.append(f'<li class="bl-item bl-s-{style}{card}"{" data-x=\"box\"" if b.get("cards") else ""}>{mark}<div class="bl-body">{title}{text}</div>{val}</li>')
    spread = " bl-spread" if b.get("spread", True) and len(items) <= 6 else ""
    if bullet_cols(b, w, st):
        spread = " bl-row"
    grow = " data-grow" if b.get("grow", True) else ""
    flow = b.get("flow")
    if flow is None:
        # a short numbered list in a wide, low box reads as a timeline across, not a column hugging the left
        flow = style == "numbered" and 2 <= len(items) <= 6 and w >= 2.4 * h and not b.get("cards")
    if flow:
        n = len(items)
        cw = w / n
        est = 0.0
        for it in items:
            it = {"text": it} if isinstance(it, str) else it
            e = 54 + (st.t["h3"] * 1.3 if it.get("title") else 0)
            if it.get("text"):
                e += est_lines(it["text"], st.t["body"], cw - 18) * st.t["body"] * 1.45 + 3
            est = max(est, e)
        pad = max(6.0, (h - est) / 2)
        rail = (f'<span data-x="box" class="bl-rail" style="top:{pad + 21:.0f}px;left:{cw / 2:.0f}px;width:{w - cw:.0f}px"></span>'
                if n > 1 else "")
        return (f'<ul class="bl bl-flow" data-fit style="width:{w:.0f}px;height:{h:.0f}px;padding-top:{pad:.0f}px;grid-template-columns:repeat({n},1fr)">'
                f'{rail}{"".join(out)}</ul>')
    return f'<ul class="bl{spread}" data-fit{grow} style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</ul>'


def _text(b, w, h, st, ctx):
    paras = b.get("text", "")
    if isinstance(paras, str):
        paras = [paras]
    lead = f'<p data-x="text" class="tx-lead">{rich(b["lead"])}</p>' if b.get("lead") else ""
    ps = "".join(f'<p data-x="text">{rich(p)}</p>' for p in paras)
    return f'<div class="tx" data-fit style="width:{w:.0f}px;height:{h:.0f}px">{lead}{ps}</div>'


def _callout(b, w, h, st, ctx):
    tone = b.get("tone", "accent")
    label = f'<span data-x="box" class="co-label">{esc(b["label"])}</span>' if b.get("label") else ""
    return (f'<div class="callout co-{tone}" data-x="box" data-fit style="width:{w:.0f}px;height:{h:.0f}px">'
            f'{label}<div data-x="text" class="co-text">{rich(b.get("text", ""))}</div></div>')


def _image(b, w, h, st, ctx):
    cap = b.get("caption")
    cap_h = 0
    if cap:
        cap_h = est_lines(cap, st.t["foot"], w) * (st.t["foot"] * 1.4) + 10
    img = img_tag(b, w, h - cap_h, st, ctx)
    capt = f'<div data-x="text" class="img-cap" style="height:{cap_h:.0f}px">{rich(cap)}</div>' if cap else ""
    return f'<figure class="fig" style="width:{w:.0f}px;height:{h:.0f}px">{img}{capt}</figure>'


def _image_cards(b, w, h, st, ctx):
    items = b.get("items", [])
    n = max(len(items), 1)
    gap = st.gap
    cw = (w - gap * (n - 1)) / n
    ih = h * b.get("image_ratio", 0.5)
    out = []
    for i, it in enumerate(items):
        badge = f'<span data-x="box" class="ic-badge">{esc(it["badge"])}</span>' if it.get("badge") else ""
        out.append(
            f'<div class="ic" style="left:{i * (cw + gap):.0f}px;width:{cw:.0f}px;height:{h:.0f}px">'
            f'<div class="ic-img">{img_tag(it.get("image", {"art": "gradient"}), cw, ih, st, ctx)}{badge}</div>'
            f'<div class="ic-body" data-fit style="height:{h - ih:.0f}px">'
            + (f'<div data-x="text" class="ic-kicker">{esc(it["kicker"])}</div>' if it.get("kicker") else "")
            + f'<div data-x="text" class="ic-title">{rich(it.get("title", ""))}</div>'
            + (f'<div data-x="text" class="ic-text">{rich(it["text"])}</div>' if it.get("text") else "")
            + '</div></div>')
    return f'<div class="icards" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _big_number(b, w, h, st, ctx):
    px = min(st.t["big"], int(h * 0.62), int(w / max(len(str(b.get("value", ""))), 1) / 0.62))
    unit = f'<span data-x="text" class="bn-unit">{esc(b["unit"])}</span>' if b.get("unit") else ""
    return (f'<div class="bn" style="width:{w:.0f}px;height:{h:.0f}px">'
            + (f'<div data-x="text" class="bn-label">{esc(b["label"])}</div>' if b.get("label") else "")
            + f'<div class="bn-row"><span data-x="text" class="bn-val" style="font-size:{px}px;line-height:{px * 0.92:.0f}px">{esc(b.get("value", ""))}</span>{unit}</div>'
            + (f'<div data-x="text" class="bn-text">{rich(b["text"])}</div>' if b.get("text") else "")
            + '</div>')


def _events(b, w, h, st, ctx):
    rows = []
    for it in b.get("items", []):
        tone = it.get("tone", "accent")
        mark = (icon_html(it["icon"], 26, st, tone, tile=False, cls="ev-ico") if it.get("icon")
                else f'<span data-x="box" class="ev-dot dot-{tone}"></span>')
        rows.append(f'<li class="ev{" ev-has-ico" if it.get("icon") else ""}">{mark}'
                    f'<div class="ev-body"><span data-x="text" class="ev-t">{rich(it.get("title", ""))}</span> '
                    f'<span data-x="text" class="ev-x">{rich(it.get("text", ""))}</span></div>'
                    + (f'<span data-x="text" class="ev-v v-{tone}">{esc(it["value"])}</span>' if it.get("value") else "") + '</li>')
    return f'<ul class="evs" data-fit data-grow style="width:{w:.0f}px;height:{h:.0f}px">{"".join(rows)}</ul>'


def card_grid(n, w, h, st, cols=None):
    """Columns and rows for n cards: one row up to 4, then 3 or 4 across."""
    cols = int(cols) if cols else (n if n <= 4 else 3 if n in (5, 6, 9) else 4)
    cols = max(1, min(cols, n))
    gap = st.gap
    while cols > 1 and (w - gap * (cols - 1)) / cols < 220:   # a narrow column stacks its cards; never text in thin strips
        cols -= 1
    rows = -(-n // cols)
    return cols, rows, (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows


CARD_STYLES = ("outline", "soft", "band", "top", "float")
ARROW = ('<svg data-x="pic" class="ico cd-arrow" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 24 24" fill="none" stroke="{c}" '
         'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="{d}"/></svg>')


def _card(it, i, x, y, cw, ch, style, b, st, ctx) -> str:
    """One card: marker (icon or number), title, figure, a mini chart, body, sub-points, tags, foot."""
    if isinstance(it, str):
        it = {"title": it}
    tone = it.get("tone", "accent")
    num = it.get("num", f"{i + 1:02d}" if b.get("numbered") else None)
    if it.get("icon") and style == "band":
        mark = f'<span class="ico-bare cd-ico">{icons.svg(it["icon"], 34, st.c["accent_ink"], 1.8)}</span>'
    elif it.get("icon"):
        mark = icon_html(it["icon"], 48, st, tone, cls="cd-ico")
    elif num is not None:
        mark = f'<span data-x="text" class="cd-num">{esc(num)}</span>'
    else:
        mark = ""
    tag1 = f'<span data-x="box" class="cd-tag cd-tag-head">{esc(it["tag"])}</span>' if it.get("tag") else ""
    title = f'<div data-x="text" class="cd-title">{rich(it.get("title", ""))}</div>' if it.get("title") else ""
    head = f'<div class="cd-head">{mark}{title}{tag1}</div>' if (mark or title or tag1) else ""
    band = f'<div data-x="box" class="cd-band">{mark}{title}{tag1}</div>' if style == "band" else ""
    fig = ""
    if it.get("value") not in (None, ""):
        unit = f'<span class="cd-unit">{esc(it.get("unit", ""))}</span>' if it.get("unit") else ""
        lab = f'<span data-x="text" class="cd-lab">{rich(it["label"])}</span>' if it.get("label") else ""
        fig = f'<div class="cd-fig"><span data-x="text" class="cd-val v-{tone if tone in TONES else "accent"}">{esc(it["value"])}{unit}</span>{lab}</div>'
    chart = ""
    if isinstance(it.get("chart"), dict) and it["chart"].get("chart") in charts.KINDS:
        band_h = 62 if style == "band" else 0
        frac = 0.36 if (it.get("text") or it.get("points")) else 0.56
        chh = max(90, (ch - band_h - 40) * frac)
        ctx["chart_n"] = ctx.get("chart_n", 0) + 1
        spec = {"legend": False, **it["chart"]}
        chart = f'<div class="cd-chart" style="height:{chh:.0f}px">{charts.render(spec, cw - 44, chh, st, chart_id=f"{ctx.get("slide")}-{ctx["chart_n"]}")}</div>'
    text = f'<div data-x="text" class="cd-text">{rich(it["text"])}</div>' if it.get("text") else ""
    pts = ""
    if it.get("points"):
        pts = '<ul class="cd-pts">' + "".join(
            f'<li class="cd-pt"><span data-x="box" class="cd-pt-dot"></span><span data-x="text" class="cd-pt-t">{rich(q)}</span></li>'
            for q in it["points"]) + "</ul>"
    tags = ""
    if it.get("tags"):
        tags = '<div class="cd-tags">' + "".join(f'<span data-x="box" class="cd-tag">{esc(t)}</span>' for t in it["tags"]) + "</div>"
    foot = f'<div data-x="text" class="cd-foot">{rich(it["foot"])}</div>' if it.get("foot") else ""
    cls = f"cd cd-s-{style}" + (" cd-hl" if it.get("highlight") else "") + (" cd-dash" if it.get("dashed") else "")
    tint = TINTS.get(it.get("tint", ""))
    if tint and not it.get("highlight"):
        cls += f'" data-bg="{tint}'
        y_style = f"background:{tint};border-color:{tint};"
    else:
        y_style = ""
    body = f'{head if style != "band" else ""}{fig}{chart}{text}{pts}<div class="cd-end">{tags}{foot}</div>'
    return (f'<div class="{cls}" data-x="box" style="{y_style}left:{x:.0f}px;top:{y:.0f}px;width:{cw:.0f}px;height:{ch:.0f}px">'
            f'{band}<div class="cd-in" data-fit data-grow="1.45">{body}</div></div>')


def _arrow(x, y, gw, ch, st, kind="arrow") -> str:
    """An accent arrow (or double chevron) centred in the gutter between two cards."""
    s = min(gw - 6, 30)
    d = "M5 12h13M13 6l6 6-6 6" if kind == "arrow" else "M5 6l6 6-6 6M12 6l6 6-6 6"
    svg = ARROW.format(w=s, h=s, c=st.c["accent"], d=d)
    return f'<div class="cd-join" style="left:{x + (gw - s) / 2:.0f}px;top:{y + (ch - s) / 2:.0f}px;width:{s:.0f}px;height:{s:.0f}px">{svg}</div>'


def _cards(b, w, h, st, ctx):
    """The work-report card row: each card carries a marker (icon or number), a title, an optional
    figure with its caption, a mini chart, a body line, sub-points and tags, so a column is never a
    title in a box. Styles: outline (white, hairline), soft (tinted), band (accent header bar), top
    (accent top rule). `connect` joins cards in a row with arrows; `rows` makes a row-band framework:
    a filled label column on the left, the row's cards to its right."""
    style = b.get("style") if b.get("style") in CARD_STYLES else st.pack.get("card_block", "outline")
    connect = b.get("connect") if b.get("connect") in ("arrow", "chevron") else None
    gap = st.gap
    out = []
    if style == "float":   # room inside the block for the floor shadow, so the panel does not clip it
        w, h = w - 16, h - 20
    if b.get("rows"):
        rows = [r for r in b["rows"] if isinstance(r, dict)]
        nr = max(len(rows), 1)
        cols = max((len(r.get("items", [])) for r in rows), default=1) or 1
        lw = max(120, w * b.get("label_width", 0.11))
        rh = (h - gap * (nr - 1)) / nr
        gx = 44 if connect else gap
        cw = (w - lw - gap - gx * (cols - 1)) / cols
        k = 0
        for r, row in enumerate(rows):
            y = r * (rh + gap)
            tone = row.get("tone", "accent")
            lab_icon = ""
            if row.get("icon"):
                lab_icon = f'<span class="ico-bare rl-ico">{icons.svg(row["icon"], 30, st.c["accent_ink"] if tone != "soft" else st.c["accent"], 1.8)}</span>'
            out.append(f'<div data-x="box" class="rl rl-{tone if tone in ("accent", "ink", "accent2", "soft") else "accent"}" '
                       f'style="left:0;top:{y:.0f}px;width:{lw:.0f}px;height:{rh:.0f}px">{lab_icon}'
                       f'<span data-x="text" class="rl-t">{rich(row.get("label", ""))}</span>'
                       + (f'<span data-x="text" class="rl-s">{rich(row["sub"])}</span>' if row.get("sub") else "") + '</div>')
            for c, it in enumerate(row.get("items", [])):
                x = lw + gap + c * (cw + gx)
                out.append(_card(it, k, x, y, cw, rh, style, b, st, ctx))
                if connect and c < len(row["items"]) - 1:
                    out.append(_arrow(x + cw, y, gx, rh, st, connect))
                k += 1
        return f'<div class="cds" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
    items = b.get("items", [])
    n = max(len(items), 1)
    if connect:
        cols, nrows, _, ch = card_grid(n, w, h, st, b.get("cols"))
        gx = 44
        cw = (w - gx * (cols - 1)) / cols
    else:
        cols, nrows, cw, ch = card_grid(n, w, h, st, b.get("cols"))
        gx = gap
    for i, it in enumerate(items):
        r, c = divmod(i, cols)
        x, y = c * (cw + gx), r * (ch + gap)
        out.append(_card(it, i, x, y, cw, ch, style, b, st, ctx))
        if connect and c < cols - 1 and i < len(items) - 1:
            out.append(_arrow(x + cw, y, gx, ch, st, connect))
    return f'<div class="cds" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _diagram(b, w, h, st, ctx):
    return diagrams.render(b, w, h, st)


def _timeline(b, w, h, st, ctx):
    items = b.get("items", [])
    n = max(len(items), 1)
    cw = w / n
    out = [f'<div data-x="box" class="tl-line" style="top:{38}px;width:{w:.0f}px"></div>']
    for i, it in enumerate(items):
        x = i * cw
        cur = it.get("current")
        out.append(f'<div class="tl-item" style="left:{x:.0f}px;width:{cw - 16:.0f}px;height:{h:.0f}px">'
                   f'<div data-x="text" class="tl-when{" cur" if cur else ""}">{esc(it.get("when", ""))}</div>'
                   f'<span data-x="box" class="tl-dot{" cur" if cur else ""}"></span>'
                   f'<div class="tl-body" data-fit><div data-x="text" class="tl-title">{rich(it.get("title", ""))}</div>'
                   + (f'<div data-x="text" class="tl-text">{rich(it["text"])}</div>' if it.get("text") else "")
                   + '</div></div>')
    return f'<div class="tl" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _quote(b, w, h, st, ctx):
    return (f'<div class="qt" style="width:{w:.0f}px;height:{h:.0f}px"><div class="qt-mark">&#8220;</div>'
            f'<div data-x="text" class="qt-text" data-fit>{rich(b.get("text", ""))}</div>'
            + (f'<div data-x="text" class="qt-by">{esc(b["by"])}</div>' if b.get("by") else "") + '</div>')


def _spacer(b, w, h, st, ctx):
    return ""


def min_height(b, w, st) -> float:
    """Height a block wants when stacked (used by layouts that stack blocks)."""
    t = b.get("type")
    if t == "kpis":
        label_h = max(st.t["small"] * 1.3, st.t["foot"] * 1.25 + 10)
        items = b.get("items", [])
        n = max(len(items), 1)
        if b.get("style") != "ring" and (b.get("style") == "stack" or (n > 1 and (w - st.gap * (n - 1)) / n < 240)):
            # a narrow column stacks the tiles: each needs padding, label, a 40px number and its foot
            foot_h = st.t["foot"] * 1.4 + 8 if any(isinstance(it, dict) and it.get("foot") for it in items) else 0
            return n * (34 + label_h + 10 + foot_h + 40 * 1.18) + st.gap * (n - 1)
        return max(118 if st.density == "packed" else 150 if st.density == "dense" else 168, 34 + label_h + min(st.t["kpi"], 64) + 14)
    if t == "callout":
        lines = est_lines(b.get("text", ""), st.t["body"], w - 200)
        return max(64, 28 + lines * st.t["body"] * 1.4)
    if t == "text":
        paras = b.get("text", "")
        paras = [paras] if isinstance(paras, str) else paras
        lines = sum(est_lines(p, st.t["body"], w) for p in paras) + (2 if b.get("lead") else 0)
        return lines * st.t["body"] * 1.5 + 12 * len(paras) + (PANEL_HEAD if b.get("title") else 0)
    if t == "bullets":
        items = b.get("items", [])
        if bullet_cols(b, w, st):   # side by side: the tallest point
            its = [{"text": it} if isinstance(it, str) else it for it in items]
            cw = w / len(its) - 70
            tall = max(est_lines(it.get("title", ""), st.t["body"], cw, True) * st.t["body"] * 1.35
                       + est_lines(it.get("text", ""), st.t["small"], cw) * st.t["small"] * 1.45 + 14 for it in its)
            return tall + 20 + (PANEL_HEAD + 30 if b.get("title") else 0)
        tot = 0
        for it in items:
            it = {"text": it} if isinstance(it, str) else it
            tot += est_lines(it.get("title", ""), st.t["body"], w - 60, True) * st.t["body"] * 1.35
            tot += est_lines(it.get("text", ""), st.t["small"], w - 60) * st.t["small"] * 1.45 + 14
        return tot + (PANEL_HEAD + 30 if b.get("title") else 0)
    if t == "table":
        n = len(b.get("rows", [])) + (1 if b.get("total") else 0)
        # body-size rows (40px when packed), + panel padding and border, the header line, a takeaway
        row = 40 if st.density == "packed" else 48
        return 44 + row * n + 32 + (PANEL_HEAD + 12 if b.get("title") else 0) + take_height(b, w - 28, st)
    if t == "diagram" and b.get("diagram") == "process":
        lines = max((len(s.get("items") or []) or est_lines(s.get("text", ""), st.t["small"], w / max(len(b.get("steps", [])), 1) - 24)
                     for s in b.get("steps", [])), default=0)
        return 78 + lines * (st.t["small"] * 1.4 + 6) + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "arch":
        from . import arch
        return arch.need(b, w, st) + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "layers":
        return 62 * len(b.get("layers", [])) + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "delta":
        n = len(b.get("items", [])) or 1
        cols = int(b.get("cols") or (3 if n >= 5 else n))
        return math.ceil(n / max(cols, 1)) * 190
    if t == "diagram" and b.get("diagram") == "stairs":
        return 420 + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "hub":
        return 460 + (PANEL_HEAD if b.get("title") else 0)
    if t == "image":
        return 240
    if t == "cards":
        if b.get("rows"):
            rows_ = [r for r in b["rows"] if isinstance(r, dict)]
            cols = max((len(r.get("items", [])) for r in rows_), default=1) or 1
            sub = dict(b, rows=None, cols=cols)
            per = [min_height(dict(sub, items=r.get("items", [])), w - max(120, w * 0.11), st) for r in rows_]
            return sum(per) + st.gap * (len(per) - 1)
        items = [({"title": x} if isinstance(x, str) else x) for x in b.get("items", [])]
        cols, rows, cw, _ = card_grid(max(len(items), 1), w, 1000, st, b.get("cols"))
        inner = cw - 44
        tallest = 0
        for it in items:
            hh = 64 if (it.get("icon") or it.get("title")) else 0
            hh += 58 if it.get("value") not in (None, "") else 0
            hh += est_lines(it.get("text", ""), st.t["body"], inner) * st.t["body"] * 1.45 + 8
            hh += sum(est_lines(p, st.t["small"], inner - 18) * st.t["small"] * 1.4 + 6 for p in it.get("points", []))
            hh += 40 if it.get("tags") or it.get("foot") else 0
            hh += 150 if isinstance(it.get("chart"), dict) else 0
            tallest = max(tallest, hh + 44)
        return rows * tallest + st.gap * (rows - 1) + (PANEL_HEAD if b.get("title") else 0)
    return 200
