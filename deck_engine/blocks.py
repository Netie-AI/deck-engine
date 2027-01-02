"""Block renderers. Each one fills an exact w x h box. Text carries data-x="text" so the
PPTX exporter makes it a native, editable text box; shapes carry data-x="box"."""
from __future__ import annotations

import base64
import io
import math
import mimetypes
import re
from pathlib import Path

from PIL import Image, ImageStat

from . import art, charts, diagrams, icons
from .util import image_ref, esc, fmt_num, plain, rich, est_lines, text_width, mix, luminance, hex_rgb, contrast, on_color, rgb_hex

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
    if b["type"] == "diagram" and b.get("diagram") in ("house", "matrix", "layers", "arch", "delta", "panorama"):
        return "bare"
    return b.get("panel") or st.card


def panel_inner(b, w, h, st):
    """Inner box size after panel padding and header."""
    ps = panel_style(b, st)
    pad = {"bare": 0, "none": 0, "strip": 14, "filled": 20, "outline": 20, "glass": 22, "fade": 18, "halo": 20, "lift": 20, "top": 20}.get(ps, 18)
    head = (PANEL_HEAD if ps != "strip" else 42) if (b.get("title") or b.get("note")) and ps != "bare" else 0
    if ps == "bare" and b.get("title") and b["type"] not in ("callout", "quote"):
        head = PANEL_HEAD
    border = 2 if ps in ("strip", "outline", "glass", "fade") else 6 if ps == "top" else 0      # 1px border top and bottom (top: 5px + 1px)
    lift = 8 if head and ps in ("filled", "outline", "glass", "halo", "lift", "top") else 0  # .p-head margin-top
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
        auto = " data-ordinal" if b.get("_num_auto") else ""
        num = f'<span data-x="box"{auto} class="p-num">{esc(b["num"])}</span>' if b.get("num") else ""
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


def record_image(img: dict, ctx: dict) -> str:
    """Record image provenance for report.json ('photo' | 'screenshot' | 'art' | 'ai')."""
    if not isinstance(img, dict):
        return "art"
    lic = str(img.get("licence") or "").strip()
    ikind = img.get("kind")
    if not ikind:
        if img.get("art") and not img.get("src"):
            ikind = "art"
        elif lic.lower() == "ai":
            ikind = "ai"
        elif img.get("frame") or lic.lower() == "own":
            ikind = "screenshot"
        else:
            ikind = "photo"
    entry = {"slide": int(ctx.get("slide", 0)) + 1 if isinstance(ctx.get("slide"), int) else ctx.get("slide"),
             "kind": ikind}
    if lic:
        entry["licence"] = lic
    if img.get("generator"):
        entry["generator"] = str(img["generator"])
    if img.get("prompt_note"):
        entry["prompt_note"] = str(img["prompt_note"])
    if img.get("art"):
        entry["art"] = str(img["art"])
    used = ctx.setdefault("images_used", [])
    if entry not in used:
        used.append(entry)
    return ikind


def image_bg_hex(img: dict, st, ctx: dict) -> str:
    """Approximate average hex colour of an image or procedural art, used to verify text contrast and auto-scrim."""
    if not isinstance(img, dict):
        return st.c["paper"]
    if img.get("art"):
        ak = img["art"]
        if ak in ("facade", "skyline-line", "gradient"):
            return (img.get("palette") or {}).get("paper") or st.c["paper"]
        if ak in ("containers", "aisles"):
            return "#8A94A0"
        hb = st.hero.get("bg", "") if img.get("hero") else ""
        if hb.startswith("#") and len(hb) == 7:
            return hb
        return "#0B1628" if (img.get("hero") and st.hero.get("scrim")) or st.dark else st.c["accent2"]
    try:
        ref = image_ref(img.get("src", ""), ctx.get("base_dir"))
        raw = None
        if isinstance(ref, Path) and ref.is_file():
            raw = ref.read_bytes()
        elif isinstance(ref, str) and ref.startswith("data:image/") and ";base64," in ref and not ref.startswith("data:image/svg"):
            raw = base64.b64decode(ref.split(",", 1)[1])
        if raw:
            im = Image.open(io.BytesIO(raw)).convert("RGB").resize((24, 24))
            mr, mg, mb = ImageStat.Stat(im).mean
            return rgb_hex(mr, mg, mb)
    except Exception:
        pass
    return "#808080"


def auto_scrim(img: dict, text_hex: str, st, ctx: dict, min_ratio: float = 4.8) -> tuple[str, str]:
    """Ensure `text_hex` over `img` passes WCAG contrast; return (scrim_html, effective_bg_hex).
    Uses a single linear-gradient on a data-x="box" div so PowerPoint exports a native gradient shape."""
    bg = image_bg_hex(img, st, ctx)
    if not (isinstance(text_hex, str) and text_hex.startswith("#") and len(text_hex) == 7):
        text_hex = "#FFFFFF" if st.dark else st.c["ink"]
    if contrast(text_hex, bg) >= min_ratio and not img.get("scrim"):
        return "", bg
    want_dark_scrim = luminance(text_hex) > 0.45
    scrim_hex = "#060A12" if want_dark_scrim else "#FFFFFF"
    alpha = float(img["scrim"]) if isinstance(img.get("scrim"), (int, float)) else 0.52
    for step in range(20):
        eff = mix(bg, scrim_hex, alpha)
        if contrast(text_hex, eff) >= min_ratio:
            break
        alpha = min(0.90, alpha + 0.04)
    eff = mix(bg, scrim_hex, alpha)
    r, g, b = hex_rgb(scrim_hex)
    a_hi = min(0.94, alpha + 0.12)
    a_mid = max(0.32, alpha - 0.08)
    grad = f"linear-gradient(180deg, rgba({r},{g},{b},{a_hi:.2f}) 0%, rgba({r},{g},{b},{a_mid:.2f}) 52%, rgba({r},{g},{b},{a_hi:.2f}) 100%)"
    html = f'<div data-x="box" class="auto-scrim" style="position:absolute;inset:0;background:{grad}"></div>'
    return html, eff


SMART_CROP = 0.30   # smart fit crops at most this share of a picture's long side


FITS = ("cover", "contain", "fill", "none", "scale-down")
FOCUS = re.compile(r"[a-z0-9.%+-]+(?: [a-z0-9.%+-]+){0,3}")         # 50% 30%, left top, right 10px center


def natural_size(src: str) -> tuple[int, int] | None:
    """Pixel size of a raster data: URI, or None (art, SVG, remote, unreadable)."""
    if not src.startswith("data:image/") or src.startswith("data:image/svg"):
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1]))) as im:
            return im.size
    except Exception:
        return None


def natural_of(img: dict, ctx: dict) -> tuple[int, int] | None:
    """Pixel size of a spec picture (file or data: URI) without building its data URI."""
    if not isinstance(img, dict) or img.get("art") or not img.get("src"):
        return None
    try:
        p = image_ref(img.get("src", ""), ctx.get("base_dir"))
    except Exception:
        return None
    if isinstance(p, str):
        return natural_size(p)
    try:
        with Image.open(p) as im:
            return im.size
    except Exception:
        return None


def fit_plan(img: dict, w: float, h: float, natural) -> tuple[str, float, float, str | None]:
    """How a picture fills its slot: (object-fit, box w, box h, focus or None).

    fit "cover" and "contain" are kept as asked. "whole" crops nothing: the box takes the picture's shape
    and is centred in the slot (screenshots, comics, drawings with dimensions). The default, "smart", fills the slot (no bars) when that
    crops at most SMART_CROP of the picture; past that it crops SMART_CROP of the long side and shrinks
    the box on the other side to the picture's shape, centred in the slot, so nothing important is cut
    off and no white bars show. Tall pictures keep their top (headers, titles), wide ones their centre."""
    fit = img.get("fit") or "smart"
    if fit == "whole" and natural and min(natural) > 0 and w > 0 and h > 0:
        k = min(w / natural[0], h / natural[1])
        return "cover", natural[0] * k, natural[1] * k, None
    if fit == "whole":
        fit = "contain"
    if fit != "smart":
        return fit, w, h, None
    if not natural or w <= 0 or h <= 0 or natural[0] <= 0 or natural[1] <= 0:
        return "cover", w, h, None
    r_img, r_box = natural[0] / natural[1], w / h
    tall = r_img < r_box
    top = "50% 0%" if img.get("kind") == "screenshot" else "50% 30%"
    cut = 1 - min(r_img, r_box) / max(r_img, r_box)
    if cut <= SMART_CROP:
        return "cover", w, h, (top if tall else None)
    if tall:
        return "cover", h * r_img / (1 - SMART_CROP), h, top
    return "cover", w, w / (r_img * (1 - SMART_CROP)), None


def img_tag(img: dict, w, h, st, ctx, cls="img") -> str:
    record_image(img, ctx)
    src, kind = image_src(img, w, h, st, ctx)
    gray = img.get("filter", st.photo_filter) == "grayscale" and kind == "file"
    fit, bw, bh, auto_focus = fit_plan(img, w, h, natural_of(img, ctx) if kind == "file" else None)
    fit = fit if fit in FITS else "cover"                       # both go into the style attribute
    focus = next(f for f in (img.get("focus"), auto_focus, "50% 50%") if FOCUS.fullmatch(str(f or "")))
    path = img.get("src", "") if kind == "file" else ""
    if path and not path.startswith(("http", "data:")) and ctx.get("base_dir") and not Path(path).is_absolute():
        path = str(Path(ctx["base_dir"]) / path)
    tag = (f'<img class="{cls}" data-x="image" data-kind="{kind}" data-path="{esc(path)}" data-gray="{1 if gray else 0}" '
           f'src="{esc(src)}" style="width:{bw:.0f}px;height:{bh:.0f}px;object-fit:{fit};object-position:{focus};'
           f'{"filter:grayscale(1);" if gray else ""}" alt="{esc(img.get("alt", ""))}">')
    if round(bw) < round(w) or round(bh) < round(h):   # smart fit shrank the box: centre it in the slot
        return (f'<div style="width:{w:.0f}px;height:{h:.0f}px;display:flex;align-items:center;'
                f'justify-content:center">{tag}</div>')
    return tag


def framed_img(img: dict, w, h, st, ctx, cls="img", default_frame=None) -> str:
    """Render an image with optional product-screenshot framing ('browser' | 'rounded' | 'border')."""
    fr = img.get("frame")
    if fr is None:
        fr = default_frame or ("rounded" if img.get("kind") == "screenshot" else None)
    if not fr or fr == "none":
        return img_tag(img, w, h, st, ctx, cls=cls)
    if fr == "browser":
        bar_h = max(22, min(30, round(h * 0.09)))
        inner_w = max(20, w - 2)
        inner_h = max(20, h - bar_h - 2)
        url_txt = img.get("window_title") or img.get("url") or ""
        url_el = f'<span data-x="text" class="img-burl source" data-role="source">{esc(url_txt)}</span>' if url_txt else ""
        dots = (
            '<span data-x="box" class="img-bdot"></span>'
            '<span data-x="box" class="img-bdot"></span>'
            '<span data-x="box" class="img-bdot"></span>'
        )
        return (
            f'<div data-x="box" class="img-frame img-browser" style="width:{w:.0f}px;height:{h:.0f}px">'
            f'<div data-x="box" class="img-bbar" style="height:{bar_h}px">{dots}{url_el}</div>'
            f'<div class="img-bbody" style="width:{inner_w:.0f}px;height:{inner_h:.0f}px">'
            f'{img_tag(img, inner_w, inner_h, st, ctx, cls=cls)}</div></div>'
        )
    pad = 4 if fr in ("rounded", True) else 2
    iw, ih = max(20, w - 2 * pad - 2), max(20, h - 2 * pad - 2)
    rad = max(st.radius, 12) if fr in ("rounded", True) else max(st.radius, 4)
    fit, bw, bh, focus = fit_plan(img, iw, ih, natural_of(img, ctx))
    if fit == "cover" and (round(bw) < round(iw) or round(bh) < round(ih)):   # the frame hugs the picture, no empty frame
        inner = dict(img, fit="cover", focus=img.get("focus") or focus or "50% 50%")
        fw, fh = bw + 2 * pad + 2, bh + 2 * pad + 2
        return (
            f'<div style="width:{w:.0f}px;height:{h:.0f}px;display:flex;align-items:center;justify-content:center">'
            f'<div data-x="box" class="img-frame img-bordered" style="width:{fw:.0f}px;height:{fh:.0f}px;padding:{pad}px;border-radius:{rad}px">'
            f'{img_tag(inner, bw, bh, st, ctx, cls=cls)}</div></div>'
        )
    return (
        f'<div data-x="box" class="img-frame img-bordered" style="width:{w:.0f}px;height:{h:.0f}px;padding:{pad}px;border-radius:{rad}px">'
        f'{img_tag(img, iw, ih, st, ctx, cls=cls)}</div>'
    )


def tone_color(tone, st, default="accent") -> str:
    t = tone if tone in TONES else default
    return st.c["muted"] if t == "neutral" else st.c.get(t, st.c["accent"])


def icon_html(name, px, st, tone="accent", tile=True, cls="") -> str:
    """A line icon (`house` or `lucide` per `st.icon_set`), drawn as a soft tile, filled circle badge, or bare glyph.
    PPTX: the tile/badge is a native shape, the glyph a small picture listed in pptx_fallbacks."""
    if not name:
        return ""
    iset = getattr(st, "icon_set", "house")
    istyle = getattr(st, "icon_style", "soft")
    scale = getattr(st, "icon_scale", 1.0)
    color = tone_color(tone, st)
    if not tile:
        s_px = px * min(max(scale, 0.8), 1.65)
        return f'<span class="ico-bare {cls}">{icons.svg(name, s_px, color, 1.9, icon_set=iset)}</span>'
    if istyle == "bare":
        s_px = px * 0.88 * min(max(scale, 0.8), 1.75)
        return f'<span class="ico-bare {cls}">{icons.svg(name, s_px, color, 2.15, icon_set=iset)}</span>'
    t_px = px * min(max(scale, 0.8), 1.85)
    if istyle == "badge":
        glyph = "#FFFFFF" if luminance(color) < 0.45 else "#0B1018"
        return (f'<span data-x="box" class="ico-tile ico-badge ico-{tone if tone in TONES else "accent"} {cls}" '
                f'style="width:{t_px:.0f}px;height:{t_px:.0f}px;background:{color};border-radius:50%">'
                f'{icons.svg(name, t_px * 0.60, glyph, 2.1, icon_set=iset)}</span>')
    return (f'<span data-x="box" class="ico-tile ico-{tone if tone in TONES else "accent"} {cls}" style="width:{t_px:.0f}px;height:{t_px:.0f}px">'
            f'{icons.svg(name, t_px * 0.60, color, 2.0, icon_set=iset)}</span>')


# ---------------------------------------------------------------- blocks

def _kpis(b, w, h, st, ctx):
    items = b.get("items", [])
    n = max(len(items), 1)
    gap = st.gap
    if b.get("style") == "ring":
        return _kpi_rings(b, w, h, st, ctx)
    cols_override = int(b["cols"]) if b.get("cols") else None
    stack = b.get("style") == "stack" or (not cols_override and n > 1 and (w - gap * (n - 1)) / n < 240 and h > n * 120)
    if cols_override and n > cols_override:
        cols = max(1, min(cols_override, n))
        rows = math.ceil(n / cols)
        tw, th = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
    elif stack:  # narrow side column: tiles one above the other
        cols, rows = 1, n
        tw, th = w, (h - gap * (n - 1)) / n
    else:
        cols, rows = n, 1
        tw, th = (w - gap * (n - 1)) / n, h
    compact = th < 150
    style = b.get("style") if b.get("style") in ("card", "rule", "glass") else st.rng.pick(f"kpi:{ctx.get('slide')}", ["card", "card", "rule"] if st.card != "none" else ["rule"])
    has_preset = bool(getattr(st, "preset", None))
    use_tile = getattr(st, "icon_style", "soft") == "badge" or bool(b.get("icon_tile")) or (has_preset and getattr(st, "icon_style", "soft") != "bare")
    out = []
    for i, it in enumerate(items):
        if cols == 1 and stack:
            x, y = 0, i * (th + gap)
        else:
            r_idx, c_idx = divmod(i, cols)
            x, y = c_idx * (tw + gap), r_idx * (th + gap)
        kpi_ico_px = (68 if th >= 220 else 52) if (has_preset or b.get("icon_tile")) else (34 if use_tile else 30)
        eff_ico_h = round(kpi_ico_px * min(getattr(st, "icon_scale", 1.0), 1.6)) if (use_tile and it.get("icon")) else 0
        # the number gets whatever height is left after padding, label row and foot, so tiles never overflow
        label_h = max(st.t["small"] * 1.3, st.t["foot"] * 1.25 + 10, eff_ico_h)
        foot_h = st.t["foot"] * 1.4 + 8 if it.get("foot") else 0
        pad_v = 34 if style in ("card", "glass") else 23
        # a tall tile (stacked side column or kpi_icons hero) lets the number grow instead of leaving it stranded at the bottom
        cap = st.t["kpi"] * (1.55 if th > 220 and not it.get("spark") else 1.0)
        val_px = int(max(22, min(cap, (th - pad_v - label_h - 10 - foot_h) / 1.18)))  # 1.18 = .kpi-val line-height
        # a low, wide tile: under its label the number would get what is left of the height and end smaller than the words. It stands beside them then.
        words_w = max(text_width(str(it.get("value", "")), 100, bold=True) / 100 + text_width(str(it.get("unit") or ""), 36, bold=True) / 100 + .1, 1)
        beside = int(min(cap, (th - 20) / 1.18, (tw - 60) * .46 / words_w))
        side = val_px < min(cap, st.t["small"] * 1.7) and beside >= val_px * 1.25 and tw >= 300 and not (it.get("spark") and not compact)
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
        cls = "kpi kpi-glass" if style == "glass" else ("kpi kpi-card" if style == "card" else "kpi kpi-rule")
        boxattr = ' data-x="box"' if style in ("card", "glass") else ""
        databg = f' data-bg="{b["data_bg"]}"' if style == "glass" and b.get("data_bg") else ""
        ico = icon_html(it.get("icon"), kpi_ico_px, st, it.get("icon_tone", "accent" if use_tile else "accent2"),
                        tile=use_tile, cls="kpi-ico")
        if side:
            out.append(
                f'<div class="{cls} kpi-side"{boxattr}{databg} style="left:{x:.0f}px;top:{y:.0f}px;width:{tw:.0f}px;height:{th:.0f}px">{ico}'
                f'<div data-x="text" class="kpi-val" style="font-size:{beside}px">{esc(it.get("value", ""))}{unit}</div>'
                f'<div class="kpi-words"><div class="kpi-top"><span data-x="text" class="kpi-label">{rich(it.get("label", ""))}</span>{dl}</div>{foot}</div></div>')
            continue
        out.append(
            f'<div class="{cls}"{boxattr}{databg} style="left:{x:.0f}px;top:{y:.0f}px;width:{tw:.0f}px;height:{th:.0f}px">'
            f'<div class="kpi-top">{ico}'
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


def _chart_look(b, st):
    """The seeded chart style, for a bar chart that does not say how it looks: gridlines, one accent bar, or every value labelled."""
    cs = st.chart_style
    if not cs or b.get("chart", "column") not in ("column", "hbar") or b.get("look"):
        return b
    b = dict(b)
    if cs == "grid":
        b.setdefault("axis", True)
    elif cs == "labels":
        b.setdefault("value_labels", "all")
    elif cs == "focus" and len(b.get("series") or []) == 1 and not b.get("highlight"):
        vals = [v for v in b["series"][0].get("values", []) if isinstance(v, (int, float))]
        if len(vals) > 1:
            b["highlight"] = b["series"][0]["values"].index(max(vals))
    return b


def _chart(b, w, h, st, ctx):
    ctx["chart_n"] = ctx.get("chart_n", 0) + 1
    b = _chart_look(b, st)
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
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>', "numcell"
    if f == "pct":
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals"), "%", usual=1))}</span>', "numcell"
    if f == "heat":
        return f'<span data-ct>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>', "heatcell"
    if f == "delta":
        good = (v >= 0) if col.get("higher_is_better", True) else (v <= 0)
        cls = "pos" if good else "neg"
        return f'<span data-ct class="{cls}">{esc(fmt_num(v, col.get("decimals"), col.get("unit", ""), sign=True, usual=1))}</span>', "numcell"
    if f == "bar":
        frac = max(0.0, min(1.0, (v or 0) / (colmax or 1)))
        vw = col.get("_vw")     # the column's widest value: the number keeps that width, the bar takes the rest
        bs, vs = (f' style="width:calc(100% - {vw + 20:.0f}px)"', f' style="width:{vw + 20:.0f}px"') if vw else ("", "")
        return (f'<span class="cbar"{bs}><span data-x="box" class="cbar-fill" style="width:{frac * 100:.1f}%"></span></span>'
                f'<span data-ct class="cbar-val"{vs}>{esc(fmt_num(v, col.get("decimals"), col.get("unit", "")))}</span>'), "barcell"
    if f == "spark":
        return charts.sparkline(v, 120, 30, st.c["accent2"] if st.pack["name"] in ("consult", "research") else st.c["accent"], st, dot=True), "sparkcell"
    if f == "status":
        tone = {"ok": "good", "on track": "good", "watch": "warn", "risk": "bad", "below hurdle": "bad", "off track": "bad"}.get(str(v).lower(), col.get("tones", {}).get(v, "neutral"))
        if tone == "plain":                 # one value of the column is no state: a page reference among tags
            return f'<span data-ct>{esc(v)}</span>', ""
        return f'<span data-x="box" class="pill pill-{tone}">{esc(v)}</span>', "pillcell"
    if f == "mark":
        chips = _marks(v, col, st)
        if chips:
            return chips, "pillcell"
    return f'<span data-ct>{rich(v)}</span>', ""


MARK_SAME = {"\u221a": "\u2713", "\u2714": "\u2713", "\u00d7": "\u2717", "\u2715": "\u2717", "\u2716": "\u2717", "\u2718": "\u2717",
             "\u25d1": "\u25d0", "\u25d2": "\u25d0", "\u25d3": "\u25d0", "\u26ab": "\u25cf", "\u26aa": "\u25cb", "\u25ef": "\u25cb"}


def _marks(v, col, st) -> str:
    """The chips of a "mark" cell: R A C I letters, dots (full, half, empty), a tick or a cross; "R/C" is two chips.
    '' when the cell holds words, which then read as plain text."""
    parts = [MARK_SAME.get(x.strip(), x.strip()) for x in re.split(r"[/,\s\u3001\uff0c]+", str(v)) if x.strip()]
    if not parts or len(parts) > 3 or any(len(x) > 2 for x in parts):
        return ""
    ground = st.c["card"] if st.dark else st.c["paper"]
    acc, slate = st.c["accent"], st.c.get("accent2") or st.c["neutral"]
    soft = lambda c, k: (mix(c, ground, k), mix(c, st.c["ink"], 0.45))              # noqa: E731
    look = {"R": (acc, on_color(acc)), "A": (slate, on_color(slate)), "C": soft(acc, 0.82), "S": soft(acc, 0.82), "I": soft(slate, 0.84),
            "\u2713": ("#DDEFE3", "#1E6B3A"), "\u2717": ("#FBE3E4", "#A3262E")}
    tones = col.get("tones") or {}
    size = "font-size:max(14px,.82em);line-height:1;width:1.8em;height:1.8em;flex:none;border-radius:50%;box-sizing:border-box;"
    out = []
    for x in parts:
        if x in ("\u25cf", "\u25cb", "\u25d0"):               # drawn, so every font shows the same dot
            c = tone_color(tones[x], st) if x in tones else acc if x != "\u25cb" else slate
            fill = c if x == "\u25cf" else ground if x == "\u25cb" else f"linear-gradient(90deg, {c} 50%, {ground} 50%)"
            out.append(f'<span data-x="box" title="{x}" style="{size}width:1.3em;height:1.3em;background:{fill};border:2px solid {c}"></span>')
            continue
        bg, fg = look.get(x.upper(), soft(slate, 0.84))
        if x in tones:
            bg = tone_color(tones[x], st)
            fg = on_color(bg)
        out.append(f'<span data-x="box" data-bg="{bg}" style="{size}background:{bg};color:{fg};font-weight:700;display:flex;align-items:center;'
                   f'justify-content:center">{esc(x)}</span>')
    al = {"left": "flex-start", "right": "flex-end"}.get(col.get("align", "center"), "center")
    return f'<span style="display:flex;gap:6px;align-items:center;justify-content:{al}">{"".join(out)}</span>'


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
            return fmt_num(v, c.get("decimals"),
                           {"pct": "%", "delta": c.get("unit", "")}.get(f, c.get("unit", "")), sign=f == "delta", usual=1 if f in ("pct", "delta") else None)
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
                need = max(need, vw + 20 + 36)       # the number and a bar of at least 36px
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


ROW_MAX = 58 * 2.2    # a table fills its box: rows grow from 58px to at most 2.2x that


def _table_plan(cols, rows, w, h, st) -> tuple[float, list[float], list[float]]:
    """(type size, column widths, row heights) for a table with "grow": the largest type whose rows fit the box, columns as
    wide as their words need, a tall row for a long cell instead of the same height for all."""
    words = [[str(c.get("label", ""))] + ["" if r.get(c["key"]) is None else plain(str(r.get(c["key"]))) for r in rows] for c in cols]
    size = st.t["body"] * 1.38
    while True:
        full = [max(text_width(x, size, True) for x in ws) + 34 for ws in words]
        if sum(full) <= w:
            wide = [f + (w - sum(full)) / len(full) for f in full]
        else:
            least = [min(f, max([text_width(x, size, True) for x in ws if len(x) <= 7] + [size * 4]) + 34) for f, ws in zip(full, words)]
            more = [max(0.0, f - m) ** .6 for f, m in zip(full, least)]
            spare = w - sum(least)
            wide = [m + max(0.0, spare) * x / (sum(more) or 1) for m, x in zip(least, more)]
        rh = [max(est_lines(ws[i], size, wd - 30, True) for ws, wd in zip(words, wide)) * size * 1.4 + 16 for i in range(1, len(rows) + 1)]
        if sum(rh) + 48 + len(rh) <= h or size <= 15:
            break
        size -= 1
    air = min(size * 1.9, max(0.0, h - 48 - len(rh) * 2 - sum(rh)) / max(1, len(rh)))
    return size, wide, [x + air for x in rh]


def _table(b, w, h, st, ctx):
    cols = b.get("columns", [])
    rows = b.get("rows", [])
    plan = _table_plan(cols, rows, w, h, st) if b.get("grow") and cols and rows and not b.get("total") else None
    total = b.get("total")
    n = len(rows) + (1 if total else 0)
    head_h = 56 if b.get("fill") else 44
    # 1px cell borders add a pixel per row; rows are fixed heights, so text shrinking can not win it back
    cap = h if b.get("fill") else ROW_MAX
    row_h = max(26, min(cap, (h - head_h - 3 - n) / max(n, 1)))   # spare height is shared out, to 2.2x a normal row
    fs = st.t["h3"] if b.get("fill") and row_h >= 80 else (st.t["body"] if row_h >= 46 else (st.t["small"] if row_h >= 34 else max(14, st.t["foot"])))
    hl = set(b.get("highlight_rows", []))
    hcols = set()
    for x in b.get("highlight_cols") or []:
        if isinstance(x, int):
            hcols.add(x if x >= 0 else len(cols) + x)
    weights = [c.get("width", 1) for c in cols]
    if cols and not any("width" in c for c in cols):
        # an equal share that would wrap a short label (2026年11月, a name) gives way: each column gets what
        # its short labels need, and what is left is shared out evenly
        need = [max((text_width(str(x), fs, True) for x in [c.get("label", "")] + [r.get(c["key"]) for r in rows]
                     if x is not None and len(str(x)) <= 12), default=0) + 30 for c in cols]
        if any(nd > w / len(cols) for nd in need) and sum(need) <= w:
            weights = [nd + (w - sum(need)) / len(cols) for nd in need]
    if plan:
        fs, weights = round(plan[0], 1), plan[1]
    elif getattr(st, "variety", False):   # new decks plan by estimate; in every deck the browser gives a column that really cuts its text room (FIT_JS)
        weights, fs, cols = _floor_widths(cols, rows + ([total] if total else []), weights, w, fs, st)
    tw = sum(weights) or 1
    if cols and rows and not plan:
        # A wrapped Chinese label needs a taller row. A one-line row clips the second line, often mid-number.
        fw = w * (weights[0] / tw)
        lines = max((est_lines(plain(str(r.get(cols[0]["key"]) or "")), fs, max(fw - 20, 40), True) for r in rows), default=1)
        if lines > 1:
            row_h = max(row_h, min(cap, lines * fs * 1.4 + 12))
    colmax = {c["key"]: max((abs(r.get(c["key"]) or 0) for r in rows if isinstance(r.get(c["key"]), (int, float))), default=1) for c in cols}
    heat = {c["key"]: _heat_range(c, rows) for c in cols if c.get("format") == "heat"}
    hs = f"font-size:{max(16, fs * .8):.0f}px;" if plan else ""
    th = "".join(
        f'<th style="{hs}width:{wt / tw * 100:.2f}%;text-align:{c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "heat") else "center" if c.get("format") == "mark" else "left")}'
        f'{";background:var(--accent-soft)" if ci in hcols else ""}">{esc(c.get("label", ""))}</th>'
        for ci, (c, wt) in enumerate(zip(cols, weights)))
    body = []
    for i, r in enumerate(rows + ([total] if total else [])):
        is_total = total is not None and i == len(rows)
        cls = "tr-total" if is_total else ("tr-hl" if i in hl else "")
        tds = []
        for ci, c in enumerate(cols):
            inner, ccls = _fmt_cell(c, r.get(c["key"]), st, colmax[c["key"]])
            al = c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "heat") else "center" if c.get("format") == "mark" else "left")
            tint = _heat_style(c, r.get(c["key"]), heat.get(c["key"]), st) if not is_total else ""
            if c.get("format") == "mark" and row_h >= 64:          # tall rows carry larger chips
                tint += ";font-size:1.3em"
            if ci in hcols and not is_total:
                tint += ";background:var(--accent-soft);font-weight:600"
            tds.append(f'<td class="{ccls}" style="text-align:{al}{tint}">{inner}</td>')
        body.append(f'<tr class="{cls}" style="height:{plan[2][i] if plan and not is_total else row_h:.0f}px">{"".join(tds)}</tr>')
    hstyle = f"height:{h:.0f}px;" if b.get("fill") else ""
    house = " tbl-house" if st.c.get("table_header") else ""
    return (f'<table class="tbl tbl-{b.get("style", "lines")}{" tbl-grown" if plan else ""}{house}" data-x="table" style="width:{w:.0f}px;{hstyle}font-size:calc({fs}px*var(--fit,1))">'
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
    flow = b.get("flow")
    if flow is None:
        # a short numbered list in a wide, low box reads as a timeline across, not a column hugging the left
        flow = style == "numbered" and 2 <= len(items) <= 6 and w >= 2.4 * h and not b.get("cards")
    norm_items = [{"text": it} if isinstance(it, str) else it for it in items]
    per_item = (h - 10 * max(len(items) - 1, 0)) / max(len(items), 1)
    tight = not b.get("cards") and not flow and len(items) >= 2 and per_item < 50
    ico_px = max(26, min(42, int(per_item - 6))) if tight else ((34 if per_item < 84 else 52) if b.get("cards") else 42)
    inline = tight and all(
        it.get("title") and it.get("text")
        and (text_width(str(it["title"]), st.t["body"], True) + text_width(str(it["text"]), st.t["small"]) + 24) <= (w - ico_px - 18)
        for it in norm_items
    )
    out = []
    for i, it in enumerate(norm_items):
        mark = ""
        if it.get("icon") or (style == "icon" and b.get("icon")):
            mark = icon_html(it.get("icon") or b.get("icon"), ico_px, st, it.get("tone", "accent"), cls="bl-ico")
        elif style == "numbered" or it.get("num"):
            auto = "" if "num" in it else " data-ordinal"
            mark = f'<span data-x="box"{auto} class="bl-num">{esc(it.get("num", i + 1))}</span>'
        elif style == "check":
            mark = '<span data-x="text" class="bl-check">&#10003;</span>'
        elif style == "dot":
            mark = '<span data-x="box" class="bl-dot"></span>'
        val = f'<span data-x="text" class="bl-val">{esc(it.get("value", ""))}</span>' if it.get("value") not in (None, "") else ""
        tag = f' <span data-x="box" class="cd-tag bl-tag">{esc(it["tag"])}</span>' if it.get("tag") else ""
        title = f'<div data-x="text" class="bl-title">{rich(it["title"])}{tag}</div>' if it.get("title") else ""
        text = f'<div data-x="text" class="bl-text">{rich(it.get("text", ""))}</div>' if it.get("text") else ""
        card = " bl-card" if b.get("cards") else ""
        bcls = "bl-body bl-inline" if inline else "bl-body"
        out.append(f'<li class="bl-item bl-s-{style}{card}"{" data-x=\"box\"" if b.get("cards") else ""}>{mark}<div class="{bcls}">{title}{text}</div>{val}</li>')
    spread = " bl-spread" if b.get("spread", True) and len(items) <= 6 else ""
    if bullet_cols(b, w, st):
        spread = " bl-row"
    grow = " data-grow" if b.get("grow", True) and not tight else ""
    if flow:
        n = len(items)
        cw = w / n
        est = 0.0
        for it in norm_items:
            e = 54 + (st.t["h3"] * 1.3 if it.get("title") else 0)
            if it.get("text"):
                e += est_lines(it["text"], st.t["body"], cw - 18) * st.t["body"] * 1.45 + 3
            est = max(est, e)
        pad = max(6.0, (h - est) / 2)
        rail = (f'<span data-x="box" class="bl-rail" style="top:{pad + 21:.0f}px;left:{cw / 2:.0f}px;width:{w - cw:.0f}px"></span>'
                if n > 1 else "")
        return (f'<ul class="bl bl-flow" data-fit style="width:{w:.0f}px;height:{h:.0f}px;padding-top:{pad:.0f}px;grid-template-columns:repeat({n},1fr)">'
                f'{rail}{"".join(out)}</ul>')
    gap_css = ";gap:calc(8px * var(--fit,1))" if tight else ""
    return f'<ul class="bl{spread}{' bl-tight' if b.get('cards') and per_item < 84 else ''}" data-fit{grow} style="width:{w:.0f}px;height:{h:.0f}px{gap_css}">{"".join(out)}</ul>'


def _text(b, w, h, st, ctx):
    paras = b.get("text", "")
    if isinstance(paras, str):
        paras = [paras]
    lead = f'<p data-x="text" class="tx-lead">{rich(b["lead"])}</p>' if b.get("lead") else ""
    ps = "".join(f'<p data-x="text">{rich(p)}</p>' for p in paras)
    return f'<div class="tx" data-fit style="width:{w:.0f}px;height:{h:.0f}px">{lead}{ps}</div>'


def _callout(b, w, h, st, ctx):
    tone = b.get("tone") or st.callout_style or "accent"
    label = f'<span data-x="box" class="co-label">{esc(b["label"])}</span>' if b.get("label") else ""
    return (f'<div class="callout co-{tone}" data-x="box" data-fit style="width:{w:.0f}px;height:{h:.0f}px">'
            f'{label}<div data-x="text" class="co-text">{rich(b.get("text", ""))}</div></div>')


def _marked(b, w, h, st, ctx):
    """A picture with named marks on it: the whole picture, the marks over it, what they say beside or under it."""
    from . import marks as MK
    where, room = MK.side(b, w, h, st)
    pw, ph = (w - room - st.gap, h) if where == "right" else (w, h - room)
    nat = natural_of(b, ctx) or (16, 9)
    k = min(pw / nat[0], ph / nat[1])
    iw, ih = nat[0] * k, nat[1] * k
    ox, oy = (pw - iw) / 2, (ph - ih) / 2
    src = None if b.get("art") else image_ref(b.get("src", ""), ctx.get("base_dir"))
    field = (f'<div style="position:relative;width:{pw:.0f}px;height:{ph:.0f}px;flex:none"><div style="position:absolute;left:{ox:.1f}px;top:{oy:.1f}px">'
             f'{img_tag({**b, "fit": "cover"}, iw, ih, st, ctx)}</div>{MK.draw(b, ox, oy, iw, ih, pw, ph, st, src)}</div>')
    if not where:
        return field
    text = MK.legend(b, room, h if where == "right" else room, st, where == "right")
    return f'<div style="display:flex;flex-direction:{"row" if where == "right" else "column"};gap:{st.gap if where == "right" else 0}px;width:{w:.0f}px;height:{h:.0f}px">{field}{text}</div>'


def _image(b, w, h, st, ctx):
    cap = b.get("caption")
    cap_h = 0
    if cap:
        cap_h = est_lines(cap, st.t["foot"], w) * (st.t["foot"] * 1.4) + 10
    img = _marked(b, w, h - cap_h, st, ctx) if b.get("marks") else framed_img(b, w, h - cap_h, st, ctx)
    narrow = cap and b.get("fit") == "whole" and fit_plan(b, w, h - cap_h, natural_of(b, ctx))[1] < w * .92      # the words sit under the picture, not at the edge of an empty slot
    capt = f'<div data-x="text" class="img-cap" style="height:{cap_h:.0f}px{";text-align:center" if narrow else ""}">{rich(cap)}</div>' if cap else ""
    return f'<figure class="fig" style="width:{w:.0f}px;height:{h:.0f}px">{img}{capt}</figure>'


def _image_cards(b, w, h, st, ctx):
    items = b.get("items", [])
    n = max(len(items), 1)
    gap = st.gap
    def_frame = b.get("frame")
    out = []
    # Bento product showcase: 1 large hero tile (54% width, full height) + 2 stacked horizontal tiles on the right
    if st.pack.get("name") == "bento-grid" and n == 3 and h >= 360 and w >= 1100:
        lw = (w - gap) * 0.54
        rw = w - gap - lw
        rh = (h - gap) / 2
        coords = [(0, 0, lw, h, False), (lw + gap, 0, rw, rh, True), (lw + gap, rh + gap, rw, rh, True)]
        for it, (ix, iy, iw, ih_card, horiz) in zip(items, coords):
            im_spec = dict(it.get("image") or {"art": "gradient"})
            if it.get("frame") is not None and "frame" not in im_spec:
                im_spec["frame"] = it["frame"]
            badge = f'<span data-x="box" class="ic-badge">{esc(it["badge"])}</span>' if it.get("badge") else ""
            ico = icon_html(it.get("icon"), 46, st, it.get("tone", "accent"), cls="ic-ico") if it.get("icon") else ""
            head_row = f'<div class="ic-head">{ico}<div data-x="text" class="ic-title">{rich(it.get("title", ""))}</div></div>'
            if horiz:
                pic_w = iw * 0.46
                out.append(
                    f'<div class="ic ic-horiz" data-x="box" style="left:{ix:.0f}px;top:{iy:.0f}px;width:{iw:.0f}px;height:{ih_card:.0f}px">'
                    f'<div class="ic-img" style="width:{pic_w:.0f}px;height:{ih_card - 2:.0f}px">{framed_img(im_spec, pic_w, ih_card - 2, st, ctx, default_frame=def_frame)}{badge}</div>'
                    f'<div class="ic-body" data-fit style="width:{iw - pic_w - 2:.0f}px;height:{ih_card - 2:.0f}px">'
                    + (f'<div data-x="text" class="ic-kicker">{esc(it["kicker"])}</div>' if it.get("kicker") else "")
                    + head_row
                    + (f'<div data-x="text" class="ic-text">{rich(it["text"])}</div>' if it.get("text") else "")
                    + '</div></div>')
            else:
                pic_h = ih_card * 0.64
                out.append(
                    f'<div class="ic" data-x="box" style="left:{ix:.0f}px;top:{iy:.0f}px;width:{iw:.0f}px;height:{ih_card:.0f}px">'
                    f'<div class="ic-img">{framed_img(im_spec, iw - 2, pic_h, st, ctx, default_frame=def_frame)}{badge}</div>'
                    f'<div class="ic-body" data-fit style="height:{ih_card - pic_h - 2:.0f}px">'
                    + (f'<div data-x="text" class="ic-kicker">{esc(it["kicker"])}</div>' if it.get("kicker") else "")
                    + head_row
                    + (f'<div data-x="text" class="ic-text">{rich(it["text"])}</div>' if it.get("text") else "")
                    + '</div></div>')
        return f'<div class="icards" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'

    cw = (w - gap * (n - 1)) / n
    ih = h * b.get("image_ratio", 0.56)
    for i, it in enumerate(items):
        im_spec = dict(it.get("image") or {"art": "gradient"})
        if it.get("frame") is not None and "frame" not in im_spec:
            im_spec["frame"] = it["frame"]
        badge = f'<span data-x="box" class="ic-badge">{esc(it["badge"])}</span>' if it.get("badge") else ""
        ico = icon_html(it.get("icon"), 46, st, it.get("tone", "accent"), cls="ic-ico") if it.get("icon") else ""
        head_row = f'<div class="ic-head">{ico}<div data-x="text" class="ic-title">{rich(it.get("title", ""))}</div></div>'
        out.append(
            f'<div class="ic" data-x="box" style="left:{i * (cw + gap):.0f}px;width:{cw:.0f}px;height:{h:.0f}px">'
            f'<div class="ic-img">{framed_img(im_spec, cw - 2, ih, st, ctx, default_frame=def_frame)}{badge}</div>'
            f'<div class="ic-body" data-fit style="height:{h - ih - 2:.0f}px">'
            + (f'<div data-x="text" class="ic-kicker">{esc(it["kicker"])}</div>' if it.get("kicker") else "")
            + head_row
            + (f'<div data-x="text" class="ic-text">{rich(it["text"])}</div>' if it.get("text") else "")
            + '</div></div>')
    return f'<div class="icards" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _big_number(b, w, h, st, ctx):
    overhead = (st.t["small"] * 1.4 + 14 if b.get("label") else 0) + (st.t["small"] * 1.4 + 8 if (b.get("offer") or b.get("before")) else 0)
    if b.get("text"):
        overhead += est_lines(str(b["text"]), st.t["body"], max(w - 8, 80)) * st.t["body"] * 1.5 + 16
    avail_h = max(48.0, h - overhead - 10)
    px = max(40, min(st.t["big"], int(avail_h / 0.96), int(w / max(len(str(b.get("value", ""))) + (1.2 if b.get("unit") else 0), 1) / 0.62)))
    unit = f'<span data-x="text" class="bn-unit">{esc(b["unit"])}</span>' if b.get("unit") else ""
    was = ""
    offer = b.get("offer") if isinstance(b.get("offer"), dict) else None
    if offer and offer.get("before"):
        blab = f'{esc(offer["before_label"])}: ' if offer.get("before_label") else ""
        was = f'<div data-x="text" class="offer-was">{blab}<s>{esc(offer["before"])}</s></div>'
    elif b.get("before"):
        was = f'<div data-x="text" class="offer-was">{esc(b["before"])}</div>'
    return (f'<div class="bn" style="width:{w:.0f}px;height:{h:.0f}px">'
            + (f'<div data-x="text" class="bn-label">{esc(b["label"])}</div>' if b.get("label") else "")
            + was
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


def card_grid(n, w, h, st, cols=None, gap=None):
    """Columns and rows for n cards: one row up to 4, then 3 or 4 across."""
    cols = int(cols) if cols else (n if n <= 4 else 3 if n in (5, 6, 9) else 4)
    cols = max(1, min(cols, n))
    gap = float(gap) if gap is not None else st.gap
    while cols > 1 and (w - gap * (cols - 1)) / cols < 220:   # a narrow column stacks its cards; never text in thin strips
        cols -= 1
    rows = -(-n // cols)
    return cols, rows, (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows


CARD_STYLES = ("outline", "soft", "band", "top", "float")
ARROW = ('<svg data-x="pic" class="ico cd-arrow" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 24 24" fill="none" stroke="{c}" '
         'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="{d}"/></svg>')


def _card(it, i, x, y, cw, ch, style, b, st, ctx, wide=False) -> str:
    """One card: marker (icon or number), title, figure, a mini chart, body, sub-points, tags, foot."""
    if isinstance(it, str):
        it = {"title": it}
    tone = it.get("tone", "accent")
    num = it.get("num", f"{i + 1:02d}" if b.get("numbered") else None)
    iset = getattr(st, "icon_set", "house")
    has_preset = bool(getattr(st, "preset", None))
    default_ico = 84 if (has_preset and ch >= 260) else (64 if has_preset else 48)
    ico_sz = int(b.get("icon_size", default_ico))
    surf = it.get("surface")  # optional Bento colour-blocked tile ('dark' | 'accent' | 'soft')
    ibanner = bool((b.get("icon_banner") or it.get("icon_banner")) and it.get("icon") and style != "band" and ch >= 320 and cw >= 250)
    stack_ico = not ibanner and bool(b.get("icon_top") or (has_preset and style != "band" and it.get("icon") and ch >= 265 and cw >= 250
                                                           and len(it.get("points") or []) <= 2 and not it.get("chart") and not b.get("rows")))
    if it.get("icon") and style == "band":
        band_col = "#FFFFFF" if luminance(st.c["accent"]) < 0.45 else st.c["accent_ink"]
        mark = f'<span class="ico-bare cd-ico">{icons.svg(it["icon"], 46 if has_preset else 34, band_col, 2.1, icon_set=iset)}</span>'
    elif ibanner:
        b_px = min(132, max(96, int(ch * 0.24)))
        if surf in ("dark", "accent"):
            mark = (f'<span data-x="box" class="ico-tile cd-ico" style="width:{b_px}px;height:{b_px}px;border-radius:28px;'
                    f'background:rgba(255,255,255,0.14)">{icons.svg(it["icon"], b_px * 0.62, "#FFFFFF", 2.2, icon_set=iset)}</span>')
        else:
            mark = icon_html(it["icon"], b_px, st, tone, cls="cd-ico")
    elif it.get("icon"):
        if surf in ("dark", "accent"):
            s_px = round((ico_sz + (12 if stack_ico else 0)) * min(getattr(st, "icon_scale", 1.0), 1.5))
            mark = (f'<span data-x="box" class="ico-tile cd-ico" style="width:{s_px}px;height:{s_px}px;border-radius:20px;'
                    f'background:rgba(255,255,255,0.15)">{icons.svg(it["icon"], s_px * 0.62, "#FFFFFF", 2.15, icon_set=iset)}</span>')
        else:
            mark = icon_html(it["icon"], ico_sz + (12 if stack_ico else 0), st, tone, cls="cd-ico")
    elif num is not None:
        auto = "" if "num" in it else " data-ordinal"
        mark = f'<span data-x="text"{auto} class="cd-num">{esc(num)}</span>'
    else:
        mark = ""
    tag1 = f'<span data-x="box" class="cd-tag cd-tag-head">{esc(it["tag"])}</span>' if it.get("tag") else ""
    title = f'<div data-x="text" class="cd-title">{rich(it.get("title", ""))}</div>' if it.get("title") else ""
    banner_el = ""
    if ibanner:
        bh_ban = min(196, max(136, int(ch * 0.35)))
        num_badge = f'<span data-x="text" class="cd-num cd-ban-num">{esc(num)}</span>' if num is not None else ""
        banner_el = f'<div data-x="box" class="cd-ibanner" style="height:{bh_ban}px">{mark}{num_badge}</div>'
        head = f'<div class="cd-head">{title}{tag1}</div>' if (title or tag1) else ""
    elif stack_ico:
        num_badge = f'<span data-x="text" class="cd-num cd-num-right">{esc(num)}</span>' if (num is not None and it.get("icon")) else ""
        head = f'<div class="cd-head cd-head-stack"><div class="cd-toprow">{mark}{num_badge or tag1}</div>{title}</div>'
        if num_badge and tag1:
            head = f'<div class="cd-head cd-head-stack"><div class="cd-toprow">{mark}{num_badge}{tag1}</div>{title}</div>'
    else:
        head = f'<div class="cd-head">{mark}{title}{tag1}</div>' if (mark or title or tag1) else ""
    band = f'<div data-x="box" class="cd-band">{mark}{title}{tag1}</div>' if style == "band" else ""
    fig = ""
    if it.get("value") not in (None, ""):
        unit = f'<span class="cd-unit">{esc(it.get("unit", ""))}</span>' if it.get("unit") else ""
        lab = f'<span data-x="text" class="cd-lab">{rich(it["label"])}</span>' if it.get("label") else ""
        was = f'<span data-x="text" class="offer-was">{esc(it["before"])}</span>' if it.get("before") else ""
        fig = f'<div class="cd-fig">{was}<span data-x="text" class="cd-val v-{tone if tone in TONES else "accent"}">{esc(it["value"])}{unit}</span>{lab}</div>'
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
    if surf == "dark":
        cls += ' cd-surf-dark" data-bg="#111318'
        y_style = "background:#111318;border-color:#1E2430;color:#F8FAFC;"
    elif surf == "accent":
        cls += ' cd-surf-accent" data-bg="#0F766E'
        y_style = "background:#0F766E;border-color:#0F766E;color:#FFFFFF;"
    elif surf == "soft":
        cls += f'" data-bg="{st.c["accent_soft"]}'
        y_style = f'background:{st.c["accent_soft"]};border-color:{st.c["card_line"]};'
    elif tint and not it.get("highlight"):
        cls += f'" data-bg="{tint}'
        y_style = f"background:{tint};border-color:{tint};"
    else:
        y_style = ""
    body = f'{head if style != "band" else ""}{fig}{chart}{text}{pts}<div class="cd-end">{tags}{foot}</div>'
    try:
        pad = float(it.get("pad") or 0)
    except (TypeError, ValueError):
        pad = 0.0
    inner = f' style="padding:{pad:.0f}px"' if pad else ""
    if wide:
        cls += " cd-wide"
        body = (f'<div class="cd-wide-main">{head if style != "band" else ""}{fig}{chart}{text}</div>'
                f'<div class="cd-wide-side">{pts}<div class="cd-end">{tags}{foot}</div></div>')
    return (f'<div class="{cls}" data-x="box" style="{y_style}left:{x:.0f}px;top:{y:.0f}px;width:{cw:.0f}px;height:{ch:.0f}px">'
            f'{band}{banner_el}<div class="cd-in" data-fit data-grow="1.45"{inner}>{body}</div></div>')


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
    if connect is None and b.get("connect") is not False and getattr(st, "connect_cards", None) in ("arrow", "chevron"):
        items_tmp = b.get("items") or []
        if 3 <= len(items_tmp) <= 5 and not b.get("cols"):
            connect = st.connect_cards
    try:
        gap = float(b["gap"]) if b.get("gap") not in (None, "") else st.gap
    except (TypeError, ValueError):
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
        iset = getattr(st, "icon_set", "house")
        for r, row in enumerate(rows):
            y = r * (rh + gap)
            tone = row.get("tone", "accent")
            lab_icon = ""
            if row.get("icon"):
                lab_icon = f'<span class="ico-bare rl-ico">{icons.svg(row["icon"], 30, st.c["accent_ink"] if tone != "soft" else st.c["accent"], 1.8, icon_set=iset)}</span>'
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
    is_bento = st.pack.get("name") == "bento-grid" and not connect and not b.get("cols") and h >= 300 and n in (3, 4, 5)
    if is_bento:
        boxes = _bento_card_boxes(items, w, h, gap)
        for i, (it, (bx, by, bw, bh)) in enumerate(zip(items, boxes)):
            out.append(_card(it, i, bx, by, bw, bh, style, b, st, ctx))
        return f'<div class="cds cds-bento" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'
    if connect:
        cols, nrows, _, ch = card_grid(n, w, h, st, b.get("cols"), gap=gap)
        gx = 44
        cw = (w - gx * (cols - 1)) / cols
    else:
        cols, nrows, cw, ch = card_grid(n, w, h, st, b.get("cols"), gap=gap)
        gx = gap
    wide = bool(getattr(st, "pitch_tpl", None) and cols == 1 and cw >= 880 and not connect)
    for i, it in enumerate(items):
        r, c = divmod(i, cols)
        x, y = c * (cw + gx), r * (ch + gap)
        out.append(_card(it, i, x, y, cw, ch, style, b, st, ctx, wide=wide))
        if connect and c < cols - 1 and i < len(items) - 1:
            out.append(_arrow(x + cw, y, gx, ch, st, connect))
    return f'<div class="cds" style="width:{w:.0f}px;height:{h:.0f}px">{"".join(out)}</div>'


def _bento_card_boxes(items: list, w: float, h: float, gap: float) -> list[tuple[float, float, float, float]]:
    """Mixed-size Bento tile boxes for 3, 4 or 5 cards: emphasised tile gets the hero span."""
    n = len(items)
    if n == 3:
        hl = next((i for i, x in enumerate(items) if isinstance(x, dict) and x.get("highlight")), 0)
        hero_w = (w - gap) * 0.54
        peer_w = w - gap - hero_w
        peer_h = (h - gap) / 2
        boxes: list[tuple[float, float, float, float]] = [(0, 0, 0, 0)] * 3
        peers = [i for i in range(3) if i != hl]
        if hl == 2:
            boxes[peers[0]] = (0, 0, peer_w, peer_h)
            boxes[peers[1]] = (0, peer_h + gap, peer_w, peer_h)
            boxes[hl] = (peer_w + gap, 0, hero_w, h)
        else:
            boxes[hl] = (0, 0, hero_w, h)
            boxes[peers[0]] = (hero_w + gap, 0, peer_w, peer_h)
            boxes[peers[1]] = (hero_w + gap, peer_h + gap, peer_w, peer_h)
        return boxes
    if n == 4:
        rh = (h - gap) / 2
        w1 = (w - gap) * 0.56
        w2 = w - gap - w1
        return [(0, 0, w1, rh), (w1 + gap, 0, w2, rh), (0, rh + gap, w2, rh), (w2 + gap, rh + gap, w1, rh)]
    rh = (h - gap) * 0.52
    bh = h - gap - rh
    w1 = (w - gap) * 0.58
    w2 = w - gap - w1
    cw = (w - 2 * gap) / 3
    return [(0, 0, w1, rh), (w1 + gap, 0, w2, rh),
            (0, rh + gap, cw, bh), (cw + gap, rh + gap, cw, bh), (2 * (cw + gap), rh + gap, cw, bh)]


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
        head = PANEL_HEAD if b.get("title") else 0      # a titled strip needs its title line too, or the figures climb onto their labels
        return head + max(118 if st.density == "packed" else 150 if st.density == "dense" else 168, 34 + label_h + min(st.t["kpi"], 64) + 14)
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
        lines = max(((len(s.get("items") or []) or est_lines(s.get("text", ""), st.t["small"], w / max(len(b.get("steps", [])), 1) - 24))
                     + (1 if s.get("figure") not in (None, "") else 0) for s in b.get("steps", [])), default=0)
        return 78 + lines * (st.t["small"] * 1.4 + 6) + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "arch":
        from . import arch
        return arch.need(b, w, st) + (PANEL_HEAD if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "panorama":
        from . import panorama
        return panorama.need(b, w) + (PANEL_HEAD if b.get("title") else 0)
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
    if t == "diagram":
        from . import diagrams_more
        if b.get("diagram") in diagrams_more.KINDS:
            return diagrams_more.need(b, w, st) + (PANEL_HEAD + 30 if b.get("title") else 0)
    if t == "diagram" and b.get("diagram") == "tree":
        return diagrams.tree_need(b, st, w - 40) + 8 + (PANEL_HEAD if b.get("title") else 0)
    if t == "image":
        return 420 if b.get("marks") else 240
    if t == "cards":
        if b.get("rows"):
            rows_ = [r for r in b["rows"] if isinstance(r, dict)]
            cols = max((len(r.get("items", [])) for r in rows_), default=1) or 1
            sub = dict(b, rows=None, cols=cols)
            per = [min_height(dict(sub, items=r.get("items", [])), w - max(120, w * 0.11), st) for r in rows_]
            return sum(per) + st.gap * (len(per) - 1)
        items = [({"title": x} if isinstance(x, str) else x) for x in b.get("items", [])]
        cols, rows, cw, _ = card_grid(max(len(items), 1), w, 1000, st, b.get("cols"),
                                      gap=float(b["gap"]) if b.get("gap") not in (None, "") else None)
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
