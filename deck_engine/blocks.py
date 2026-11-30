"""Block renderers. Each one fills an exact w x h box. Text carries data-x="text" so the
PPTX exporter makes it a native, editable text box; shapes carry data-x="box"."""
from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

from . import art, charts, diagrams
from .util import image_ref, esc, fmt_num, rich, est_lines, text_width, mix, luminance

TYPES = ("kpis", "chart", "table", "bullets", "text", "callout", "image", "image_cards",
         "big_number", "events", "diagram", "timeline", "quote", "spacer")

PANEL_HEAD = 46  # px reserved for a panel header line


# ---------------------------------------------------------------- panels

def panel_style(b: dict, st) -> str:
    if b.get("panel") is False:
        return "bare"
    if b["type"] in ("kpis", "callout", "image", "image_cards", "big_number", "quote", "spacer"):
        return "bare"
    if b["type"] == "diagram" and b.get("diagram") in ("house", "matrix", "layers"):
        return "bare"
    return b.get("panel") or st.card


def panel_inner(b, w, h, st):
    """Inner box size after panel padding and header."""
    ps = panel_style(b, st)
    pad = {"bare": 0, "none": 0, "strip": 14, "filled": 20, "outline": 20, "glass": 22}.get(ps, 18)
    head = (PANEL_HEAD if ps != "strip" else 42) if (b.get("title") or b.get("note")) and ps != "bare" else 0
    if ps == "bare" and b.get("title") and b["type"] not in ("callout", "quote"):
        head = PANEL_HEAD
    border = 2 if ps in ("strip", "outline", "glass") else 0      # 1px border top and bottom
    lift = 8 if head and ps in ("filled", "outline", "glass") else 0  # .p-head margin-top
    rule = 6 if head and ps in ("none", "bare") else 0               # .p-head margin-bottom
    return w - 2 * pad - border, h - head - 2 * pad - border - lift - rule, ps, pad, head


def wrap_panel(b, w, h, st, inner_html):
    _, _, ps, pad, head = panel_inner(b, w, h, st)
    head_html = ""
    if head:
        note = f'<span data-x="text" class="p-note">{esc(b.get("note", ""))}</span>' if b.get("note") else ""
        num = f'<span data-x="box" class="p-num">{esc(b["num"])}</span>' if b.get("num") else ""
        head_html = (f'<div class="p-head p-head-{ps}" style="height:{head}px">{num}'
                     f'<span data-x="text" class="p-title">{rich(b.get("title", ""))}</span>{note}</div>')
    box = "" if ps in ("bare", "none") else ' data-x="box"'
    return (f'<div class="panel panel-{ps}"{box} style="width:{w:.0f}px;height:{h:.0f}px">'
            f'{head_html}<div class="p-body" style="padding:{pad}px;{"padding-top:" + str(pad) + "px;" if ps != "strip" else ""}">'
            f'{inner_html}</div></div>')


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
            f'src="{src}" style="width:{w:.0f}px;height:{h:.0f}px;object-fit:cover;object-position:{focus};'
            f'{"filter:grayscale(1);" if gray else ""}" alt="{esc(img.get("alt", ""))}">')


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
    style = b.get("style") if b.get("style") in ("card", "rule") else st.rng.pick(f"kpi:{ctx.get('slide')}", ["card", "card", "rule"] if st.card != "none" else ["rule"])
    out = []
    for i, it in enumerate(items):
        x, y = (0, i * (th + gap)) if stack else (i * (tw + gap), 0)
        # the number gets whatever height is left after padding, label row and foot, so tiles never overflow
        label_h = max(st.t["small"] * 1.3, st.t["foot"] * 1.25 + 10)
        foot_h = st.t["foot"] * 1.4 + 8 if it.get("foot") else 0
        pad_v = 34 if style == "card" else 23
        val_px = int(max(22, min(st.t["kpi"], (th - pad_v - label_h - 10 - foot_h) / 1.18)))  # 1.18 = .kpi-val line-height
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
            f'<div class="kpi-top"><span data-x="text" class="kpi-label">{rich(it.get("label", ""))}</span>{dl}</div>'
            f'<div class="kpi-mid"><div data-x="text" class="kpi-val" style="font-size:{val_px}px">{esc(it.get("value", ""))}{unit}</div>{spark}</div>'
            f'{foot}</div>')
    return f'<div class="kpis" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _chart(b, w, h, st, ctx):
    ctx["chart_n"] = ctx.get("chart_n", 0) + 1
    return charts.render(b, w, h, st, chart_id=f'{ctx.get("slide")}-{ctx["chart_n"]}')


def _fmt_cell(col, v, st, colmax):
    f = col.get("format", "text")
    if v is None or v == "":
        return '<span class="ct-empty"></span>', ""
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
        return (f'<span class="cbar"><span data-x="box" class="cbar-fill" style="width:{frac * 100:.1f}%"></span></span>'
                f'<span data-ct class="cbar-val">{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>'), "barcell"
    if f == "spark":
        return charts.sparkline(v, 120, 30, st.c["accent2"] if st.pack["name"] in ("consult", "research") else st.c["accent"], st, dot=True), "sparkcell"
    if f == "status":
        tone = {"ok": "good", "on track": "good", "watch": "warn", "risk": "bad", "below hurdle": "bad", "off track": "bad"}.get(str(v).lower(), col.get("tones", {}).get(v, "neutral"))
        return f'<span data-x="box" class="pill pill-{tone}">{esc(v)}</span>', "pillcell"
    return f'<span data-ct>{rich(v)}</span>', ""


def _table(b, w, h, st, ctx):
    cols = b.get("columns", [])
    rows = b.get("rows", [])
    total = b.get("total")
    n = len(rows) + (1 if total else 0)
    head_h = 44
    row_h = max(26, min(58, (h - head_h) / max(n, 1)))
    fs = st.t["body"] if row_h >= 46 else (st.t["small"] if row_h >= 34 else max(14, st.t["foot"]))
    hl = set(b.get("highlight_rows", []))
    weights = [c.get("width", 1) for c in cols]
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


def _bullets(b, w, h, st, ctx):
    items = b.get("items", [])
    style = b.get("style", "dot")
    out = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            it = {"text": it}
        mark = ""
        if style == "numbered":
            mark = f'<span data-x="box" class="bl-num">{it.get("num", i + 1)}</span>'
        elif style == "check":
            mark = '<span class="bl-check">&#10003;</span>'
        elif style == "dot":
            mark = '<span data-x="box" class="bl-dot"></span>'
        val = f'<span data-x="text" class="bl-val">{esc(it.get("value", ""))}</span>' if it.get("value") not in (None, "") else ""
        title = f'<div data-x="text" class="bl-title">{rich(it["title"])}</div>' if it.get("title") else ""
        text = f'<div data-x="text" class="bl-text">{rich(it.get("text", ""))}</div>' if it.get("text") else ""
        card = " bl-card" if b.get("cards") else ""
        out.append(f'<li class="bl-item bl-s-{style}{card}"{" data-x=\"box\"" if b.get("cards") else ""}>{mark}<div class="bl-body">{title}{text}</div>{val}</li>')
    spread = " bl-spread" if b.get("spread", True) and len(items) <= 6 else ""
    grow = " data-grow" if b.get("grow", True) else ""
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
        rows.append(f'<li class="ev"><span data-x="box" class="ev-dot dot-{tone}"></span>'
                    f'<div class="ev-body"><span data-x="text" class="ev-t">{rich(it.get("title", ""))}</span> '
                    f'<span data-x="text" class="ev-x">{rich(it.get("text", ""))}</span></div>'
                    + (f'<span data-x="text" class="ev-v v-{tone}">{esc(it["value"])}</span>' if it.get("value") else "") + '</li>')
    return f'<ul class="evs" data-fit data-grow style="width:{w:.0f}px;height:{h:.0f}px">{"".join(rows)}</ul>'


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
        return max(150 if st.density == "dense" else 168, 34 + label_h + min(st.t["kpi"], 64) + 14)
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
        tot = 0
        for it in items:
            it = {"text": it} if isinstance(it, str) else it
            tot += est_lines(it.get("title", ""), st.t["body"], w - 60, True) * st.t["body"] * 1.35
            tot += est_lines(it.get("text", ""), st.t["small"], w - 60) * st.t["small"] * 1.45 + 14
        return tot + (PANEL_HEAD + 30 if b.get("title") else 0)
    if t == "table":
        return 44 + 40 * (len(b.get("rows", [])) + (1 if b.get("total") else 0)) + (PANEL_HEAD + 30 if b.get("title") else 0)
    if t == "image":
        return 240
    return 200
