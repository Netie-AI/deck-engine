"""Set A (`huawei-dense`) and Set B (`pitch-light`) slide archetypes.

Every archetype lays out on the 1920x1080 canvas using live HTML text (`data-x="text"`), native
shapes (`data-x="box"`), native images (`data-x="image"`), and small vector decorations
(`data-x="pic"`), so `pptx_out` exports editable text and shapes while listing every picture 1:1
in `pptx_fallbacks` (law 4). No third-party marks, template artwork, or unverified figures are used;
when `DECK_ENGINE_PRIVATE_ASSETS` is set, `private_assets.pick_image()` supplies local pack images,
falling back cleanly to public CC0 procedural art (`art.py`) when unset.
"""
from __future__ import annotations

import math
from typing import Any

from . import art, blocks as B, icons, private_assets as PA, shapes as SH
from .util import SLIDE_H, SLIDE_W, esc, hex_rgb, luminance, mix, on_color, plain, rich

PITCH_MX, PITCH_GT, PITCH_COL = 108, 24, 120
PITCH_CX = [108 + i * (120 + 24) for i in range(12)]


def _span_w(cols: int) -> int:
    return 144 * cols - 24

SET_A = (
    "strategy-house",
    "3d-podium-platform-stack",
    "four-column-pillars",
    "central-hub-radial",
    "kpi-tile-band-rings",
    "path-roadmap-numbered-stations",
    "vs-comparison",
    "twin-tower",
)

SET_B = (
    "sky-banner-cover",
    "sky-banner-content-panel",
    "full-bleed-photo-gold-numbers",
    "photo-grid-numbered-tiles",
    "glass-card-agenda",
    "circular-photo-crops",
    "sliced-photo-strips",
    "wavy-photo-mask",
    "angled-photo-cards-callouts",
    "section-divider",
)

ALL_ARCHETYPES = SET_A + SET_B


def _short(txt: str, max_words: int = 12) -> str:
    from .aesthetic import DANGLE_LAST, truncated_sentence
    s = plain(str(txt or "")).strip()
    if not s:
        return ""
    words = s.split()
    if len(words) <= max_words and not truncated_sentence(s, False):
        return s
    cut = words[:max_words]
    while cut and cut[-1].strip(".,;:!?").lower() in DANGLE_LAST:
        cut.pop()
    if not cut:
        return s
    out = " ".join(cut).rstrip(",;:")
    if not out.endswith("."):
        out += "."
    return out


def _bg_img(slide: dict, st, ctx: dict, slot: str, archetype: str, fallback_art: str, idx: int = 0) -> dict:
    own = slide.get("image")
    if isinstance(own, dict) and own.get("src"):
        return own
    priv = PA.pick_image(getattr(st, "preset", None) or st.pack.get("name"), slot=slot,
                         archetype=archetype, index=idx, used_log=ctx.setdefault("private_assets", []))
    if priv:
        return priv
    if isinstance(own, dict) and own.get("art"):
        return own
    return {"art": fallback_art, "hero": True}


def _slot_img(st, ctx: dict, archetype: str, fallback_art: str, idx: int = 0) -> dict:
    priv = PA.pick_image(getattr(st, "preset", None) or st.pack.get("name"), slot="tile",
                         archetype=archetype, index=idx, used_log=ctx.setdefault("private_assets", []))
    if priv:
        return priv
    return {"art": fallback_art}


def _dense_canvas_svg(st) -> str:
    """Architectural grid + subtle dot matrix + warm corner glow so Set A dense slides keep crisp surface structure."""
    acc = st.c["accent"]
    paper = st.c["paper"]
    grid_c = acc
    glow_c = mix(paper, acc, 0.16)
    lines = [
        f'<svg data-x="pic" class="bg-tex" width="{SLIDE_W}" height="{SLIDE_H}" viewBox="0 0 {SLIDE_W} {SLIDE_H}" '
        f'style="position:absolute;left:0;top:0" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><radialGradient id="dg1" cx="0.88" cy="0.14" r="0.65">'
        f'<stop offset="0" stop-color="{glow_c}"/><stop offset="1" stop-color="{paper}"/></radialGradient>'
        f'<radialGradient id="dg2" cx="0.10" cy="0.88" r="0.55">'
        f'<stop offset="0" stop-color="{glow_c}" stop-opacity=".85"/><stop offset="1" stop-color="{paper}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dgrid" width="16" height="16" patternUnits="userSpaceOnUse">'
        f'<path d="M 16 0 L 0 0 0 16" fill="none" stroke="{grid_c}" stroke-width="2.2"/>'
        f'<circle cx="8" cy="8" r="2.0" fill="{grid_c}"/></pattern></defs>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dg1)"/>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dg2)"/>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dgrid)"/>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="{acc}" fill-opacity="0.04"/>',
        "</svg>",
    ]
    return (
        "".join(lines)
        + _embed("skyline", 0, 760, 1920, 320, "L1", False, color="#E7B9B7")
        + _embed("orbit_rings", 1480, 120, 400, 400, "L1", True, size=400, color="#A83B33", alpha=0.22)
        + _embed("sparkline", 44, 900, 220, 48, "L1", False, color="#A83B33")
        + _embed("mini_bars", 280, 900, 220, 48, "L1", False, color="#A83B33")
        + _embed("house_roof", 44, 1000, 400, 40, "L1", False, color="#A83B33")
    )


def _dense_header(s: dict, st, idx: int) -> tuple[str, float]:
    """90px Set A dense header strip: red category badge, bold action title, subtitle, and numbered chapter pills."""
    m = 36
    acc, acc2, ink, muted, soft = st.c["accent"], st.c["accent2"], st.c["ink"], st.c["muted"], st.c["accent_soft"]
    kick = s.get("kicker") or f"0{idx + 1}"
    sub = s.get("subtitle") or s.get("message") or ""
    pill_txt = esc(kick[:24])
    badges = "".join(
        f'<span data-x="box" data-visual="badge" style="padding:4px 12px;border-radius:999px;font-family:var(--f-num);'
        f'font-size:18px;font-weight:700;background:{acc if k == idx % 4 else soft};'
        f'color:{"#FFFFFF" if k == idx % 4 else acc};border:1px solid {acc}"'
        f' data-bg="{acc if k == idx % 4 else soft}">0{k + 1}</span>'
        for k in range(4)
    )
    html = (
        f'<div data-x="box" data-surface data-text-plate data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:32px;width:{SLIDE_W - 2 * m}px;height:112px;'
        f'background:#FFFFFF;border:1px solid {st.c["card_line"]};border-left:8px solid {acc};border-radius:10px;'
        f'box-shadow:0 4px 12px rgba(134,36,28,.08);padding:12px 22px;display:flex;align-items:center;gap:18px">'
        f'{_icon_plate("layers", 56, st)}'
        f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="flex:none;padding:6px 14px;border-radius:6px;'
        f'background:{acc};color:#FFFFFF;font-family:var(--f-num);font-size:18px;font-weight:700;letter-spacing:.06em">{pill_txt}</span>'
        f'<div style="flex:1;min-width:0">'
        f'<div data-x="text" class="hd-title" data-role="title" style="font-size:32px;line-height:1.18;color:{ink}">{rich(s.get("title", ""))}</div>'
        + (f'<div data-x="text" style="font-size:18px;color:{muted};margin-top:3px">{rich(_short(sub, 12))}</div>' if sub else "")
        + f'</div><div style="flex:none;display:flex;gap:6px;align-items:center">{badges}</div></div>'
    )
    return html, 156.0


def _dense_ribbon(s: dict, st, idx: int, conclusion: str = "") -> str:
    """Bottom 48px red conclusion ribbon + source/page tag (Set A signature)."""
    m = 36
    acc, acc2 = st.c["accent"], st.c["accent2"]
    conc = conclusion or s.get("message") or ""
    if not conc:
        for b in s.get("blocks") or []:
            if isinstance(b, dict) and b.get("type") == "callout" and b.get("text"):
                conc = str(b["text"])
                break
    if not conc:
        conc = s.get("source") or plain(s.get("title", ""))
    src = s.get("source") or ""
    src_pill = (
        f'<span data-x="text" style="flex:none;font-size:18px;color:rgba(255,255,255,.88);margin-left:auto;padding-left:18px">'
        f'{esc(src[:72])}  |  <span data-ordinal>{idx + 1:02d}</span></span>'
    )
    return (
        f'<div data-takeaway data-x="box" data-bg="{acc}" style="position:absolute;left:{m}px;top:{SLIDE_H - 88}px;width:{SLIDE_W - 2 * m}px;height:40px;'
        f'background:linear-gradient(90deg, {acc2} 0%, {acc} 65%, {acc2} 100%);border-radius:8px;padding:0 20px;'
        f'display:flex;align-items:center;gap:14px;color:#FFFFFF">'
        f'<span data-x="box" data-visual="badge" data-bg="#FFFFFF" style="flex:none;padding:3px 10px;border-radius:4px;'
        f'background:#FFFFFF;color:{acc2};font-size:18px;font-weight:800">TAKEAWAY</span>'
        f'<div data-x="text" style="font-size:18px;font-weight:700;color:#FFFFFF;flex:1;min-width:0">{rich(_short(conc, 16))}</div>'
        f'{src_pill}</div>'
    )


def _dense_summary_band(y: float, h: float, st, items: list[tuple[str, str, str]]) -> str:
    """4-column structured summary tile band above the conclusion ribbon (Set A signature)."""
    m, gap = 36, 14
    W = SLIDE_W - 2 * m
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]
    tw = (W - gap * (len(items) - 1)) / max(len(items), 1)
    out = []
    for k, (ico, label, val) in enumerate(items):
        tx = m + k * (tw + gap)
        out.append(
            f'<div data-x="box" data-visual="chip" data-bg="#FFFFFF" style="position:absolute;left:{tx:.0f}px;top:{y:.0f}px;width:{tw:.0f}px;height:{h:.0f}px;'
            f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-left:6px solid {acc if k % 2 == 0 else acc2};border-radius:10px;'
            f'padding:10px 14px;display:flex;align-items:center;gap:12px;overflow:hidden">'
            f'{_icon_plate(ico, 56, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px">'
            f'<span data-x="text" style="font-size:18px;font-weight:700;color:{muted}">{esc(label)}</span>'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:1px 8px;border-radius:4px;background:{soft};color:{acc2};font-family:var(--f-num);font-size:18px;font-weight:800">0{k + 1}</span></div>'
            f'<div data-x="text" style="font-size:22px;font-weight:800;color:{ink};margin-top:3px">{esc(val)}</div></div></div>'
        )
    return "".join(out)


def _circle_icon(name: str, px: float, bg: str, st, glyph: str = "#FFFFFF") -> str:
    iset = getattr(st, "icon_set", "lucide")
    return (
        f'<span data-x="box" class="ico-tile ico-badge" style="flex:none;width:{px:.0f}px;height:{px:.0f}px;'
        f'border-radius:50%;background:{bg};display:inline-flex;align-items:center;justify-content:center;'
        f'box-shadow:0 3px 8px rgba(0,0,0,.16)">{icons.svg(name or "layers", px * 0.58, glyph, 2.1, icon_set=iset)}</span>'
    )


def _icon_plate(name: str, plate: float, st, glyph: str = "#FFFFFF", overhang: bool = False) -> str:
    plate = 56 if plate < 60 else (64 if plate < 68 else (72 if plate < 84 else 96))
    iset = getattr(st, "icon_set", "lucide")
    g = plate * 0.52
    sw = 2.0 if g <= 48 else 1.75
    oh = ' data-overhang' if overhang else ""
    return (
        f'<span data-x="box" data-plate data-visual="badge" data-layer="L3" class="ico-plate" '
        f'data-icon-set="{iset}"{oh} style="width:{plate:.0f}px;height:{plate:.0f}px">'
        f'{icons.svg(name or "layers", g, glyph, sw, icon_set=iset)}</span>'
    )


def _embed(name: str, x: float, y: float, box_w: float, box_h: float, layer: str = "L1",
           bleed: bool = False, **params) -> str:
    params.pop("w", None)   # the box is the size; a w/h in params would clash with it
    params.pop("h", None)
    return SH.embed(name, x=x, y=y, w=box_w, h=box_h, layer=layer, bleed=bleed, **params)


def _pitch_l1(kind: str = "sky") -> str:
    sun = _embed("bleeding_circle", 1180, -80, 820, 620, "L1", True,
                 cx=0.78, cy=0.22, r=380, color="#FFF4D6", a_in=0.55, a_out=0.0, ring=3, ring_alpha=0.35)
    disc = _embed("bleeding_circle", -120, 640, 520, 520, "L1", True,
                  cx=0.18, cy=0.72, r=210, color="#4986C8", a_in=0.42, a_out=0.0)
    if kind == "night":
        return (_embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False, base="#0B1424")
                + _embed("skyline", 0, 620, 1920, 460, "L1", False, color="#1E3557")
                + sun)
    if kind == "wave":
        return (sun + disc
                + _embed("wave_band", 0, 760, 1920, 320, "L1", True,
                         layers=3, amp=34, periods=1.5, color="#FFFFFF", alpha0=0.50, alpha_step=-0.14))
    return sun + disc


def _pitch_ink(dark: bool = False, skyline_y: int | None = 700) -> str:
    col = "#0E1C34" if dark else "#375787"
    bits = _embed("dot_grid", 0, 0, 1920, 1080, "L1", False, step=10, r=2.8, color=col, alpha=0.55)
    if skyline_y is not None:
        bits = _embed("skyline", 0, skyline_y, 1920, 380, "L1", False, color=col) + bits
    return bits


def _pitch_foot(s: dict, idx: int, dark: bool = False) -> str:
    col = "#E2ECF9" if dark else "#334E73"
    src = s.get("source") or ""
    bg = "#0B1424" if dark else "#EEF4FB"
    return (
        f'<div data-footer data-scrim data-layer="L4" style="position:absolute;left:0;top:1016px;width:1920px;height:64px;'
        f'background:{bg};display:flex;justify-content:space-between;align-items:center;padding:0 108px">'
        f'<span data-x="text" data-role="source" class="source" style="font-size:18px;color:{col}">{esc(src)}</span>'
        f'<span data-x="text" data-ordinal data-role="footer" class="source" style="font-size:18px;font-weight:700;color:{col}">{idx + 1:02d}</span></div>'
    )


def _extract_items(s: dict) -> list[dict]:
    """Pull structured card/step/product/action items from any slide shape so archetypes accept general specs."""
    out: list[dict] = []
    for b in s.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t in ("cards", "bullets", "events", "image_cards", "kpis", "timeline"):
            if b.get("rows") and t == "cards":
                for r in b["rows"]:
                    if isinstance(r, dict):
                        for it in r.get("items") or []:
                            out.append({"title": it} if isinstance(it, str) else dict(it))
            else:
                for it in b.get("items") or []:
                    out.append({"title": it} if isinstance(it, str) else dict(it))
        elif t == "diagram":
            for it in (b.get("steps") or b.get("layers") or b.get("nodes") or b.get("levels") or []):
                if isinstance(it, dict):
                    out.append({"title": it.get("label") or it.get("title", ""), "icon": it.get("icon"),
                                "points": it.get("items"), "text": it.get("text", "")})
    if not out and s.get("items"):
        for it in s["items"]:
            out.append({"title": it} if isinstance(it, str) else dict(it))
    if not out and s.get("facts"):
        for it in s["facts"]:
            out.append({"title": it} if isinstance(it, str) else dict(it))
    return out


def _chips_of(it: dict, fallback_count: int = 3) -> list[str]:
    pts = [str(p).strip() for p in (it.get("points") or it.get("items") or []) if p]
    if it.get("tags"):
        for tg in it["tags"]:
            if len(pts) < fallback_count:
                pts.append(str(tg))
    return pts[:4] or [str(it.get("title") or it.get("label") or "Verified step")]


# ================================================================ SET A: HUAWEI-DENSE

def A_strategy_house(s: dict, st, ctx: dict, idx: int) -> str:
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gap = 36, 14
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    # 1. Perspective Roof Banner (top 116px)
    roof_h = 108
    roof_svg = (
        f'<svg data-x="pic" width="{W}" height="{roof_h}" viewBox="0 0 {W} {roof_h}" '
        f'style="position:absolute;left:{m}px;top:{y0:.0f}px" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><linearGradient id="rfg" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{acc2}"/><stop offset=".5" stop-color="{acc}"/><stop offset="1" stop-color="{acc2}"/></linearGradient></defs>'
        f'<polygon points="{W * 0.5:.0f},2 {W - 8},54 {W - 36},{roof_h - 4} 36,{roof_h - 4} 8,54" fill="url(#rfg)" stroke="#FFFFFF" stroke-width="2"/>'
        f'<line x1="80" y1="{roof_h - 14}" x2="{W - 80}" y2="{roof_h - 14}" stroke="#F8D77B" stroke-width="2" stroke-opacity=".75"/></svg>'
    )
    roof_txt = (
        f'<div data-x="text" data-bg="{acc}" style="position:absolute;left:{m + 140}px;top:{y0 + 34:.0f}px;width:{W - 280}px;height:56px;'
        f'display:flex;align-items:center;justify-content:center;text-align:center;color:#FFFFFF;font-size:24px;font-weight:800">'
        f'{esc(plain(s.get("title", "")))}</div>'
    )

    # 2. Pillars (middle ~60% height, 3 or 4 pillars)
    items = _extract_items(s)[:4]
    while len(items) < 3:
        items.append({"icon": "shield-check", "title": "Governed execution", "points": ["Read-only SQL", "Audit trail"]})
    np = len(items)
    base_h = 148
    pil_y = y0 + roof_h + gap
    pil_h = H - roof_h - base_h - 2 * gap
    pw = (W - gap * (np - 1)) / np
    default_icons = ["users", "key", "trophy", "video", "shield-check"]
    pil_html = []
    for k, it in enumerate(items):
        px = m + k * (pw + gap)
        ico = it.get("icon") or default_icons[k % len(default_icons)]
        title = it.get("title") or it.get("label") or f"Pillar 0{k + 1}"
        chips = _chips_of(it, 3)
        chip_els = "".join(
            f'<div data-x="box" data-visual="chip" data-bg="{soft if c_i % 2 == 0 else "#FFFFFF"}" '
            f'style="padding:10px 14px;border-radius:8px;background:{soft if c_i % 2 == 0 else "#FFFFFF"};'
            f'border:1px solid {st.c["card_line"]};border-left:5px solid {acc if c_i == 0 else "#D8A44A"};'
            f'display:flex;align-items:center;gap:10px">'
            f'<span data-x="box" style="width:8px;height:8px;border-radius:50%;background:{acc};flex:none"></span>'
            f'<span data-x="text" style="font-size:18px;font-weight:600;color:{ink};line-height:1.3">{rich(ch)}</span></div>'
            for c_i, ch in enumerate(chips[:3])
        )
        tag_txt = esc(str(it.get("badge") or (it.get("tags") or [f"P0{k + 1}"])[0]))
        pil_html.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{px:.0f}px;top:{pil_y:.0f}px;width:{pw:.0f}px;height:{pil_h:.0f}px;'
            f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-top:6px solid {acc};border-radius:12px;'
            f'box-shadow:inset 0 0 18px rgba(168,59,51,.05),0 6px 14px rgba(0,0,0,.06);padding:16px 18px;'
            f'display:flex;flex-direction:column;gap:12px;overflow:hidden">'
            f'<div style="display:flex;align-items:center;gap:12px">'
            f'{_circle_icon(ico, 58, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;gap:8px">'
            f'<span data-x="box" data-visual="badge" data-bg="{acc2}" style="padding:2px 9px;border-radius:4px;background:{acc2};color:#FFFFFF;font-family:var(--f-num);font-size:18px;font-weight:700">0{k + 1}</span>'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 9px;border-radius:4px;background:{soft};color:{acc2};font-size:18px;font-weight:700">{tag_txt}</span>'
            f'</div>'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink};margin-top:6px;line-height:1.2">{rich(title)}</div>'
            f'</div></div>'
            f'<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-start;gap:8px;min-height:0">{chip_els}</div></div>'
        )

    # 3. Base Foundation Slabs (2 stacked strips with 4 foundation chips each)
    by = pil_y + pil_h + gap
    sh = (base_h - 10) / 2
    slabs = [
        ("GOVERNED DATA", "database", ["Read-only SQL checks", "Source-row links", "Scoped permissions", "Privacy masking"]),
        ("PRODUCTION OPS", "shield-check", ["Human approval gate", "Full action audit log", "Cloud or on-prem AI", "Client-owned code"]),
    ]
    slab_html = []
    for r_i, (r_lab, r_ico, r_chips) in enumerate(slabs):
        sy = by + r_i * (sh + 10)
        c_els = "".join(
            f'<div data-x="box" data-visual="chip" data-bg="#FFFFFF" style="flex:1;height:{sh - 16:.0f}px;background:#FFFFFF;'
            f'border:1px solid {st.c["card_line"]};border-radius:6px;display:flex;align-items:center;justify-content:center;'
            f'padding:0 12px;gap:8px">'
            f'<span data-x="box" style="width:7px;height:7px;border-radius:50%;background:{acc}"></span>'
            f'<span data-x="text" style="font-size:18px;font-weight:700;color:{ink};white-space:nowrap">{esc(rc)}</span></div>'
            for rc in r_chips
        )
        slab_html.append(
            f'<div data-x="box" data-bg="{soft}" style="position:absolute;left:{m}px;top:{sy:.0f}px;width:{W}px;height:{sh:.0f}px;'
            f'background:{soft};border:1.5px solid {st.c["card_line"]};border-radius:10px;padding:0 14px 0 0;display:flex;align-items:center;gap:14px">'
            f'<div data-x="box" data-bg="{acc2 if r_i else acc}" style="width:220px;height:100%;background:{acc2 if r_i else acc};'
            f'border-radius:8px 0 0 8px;display:flex;align-items:center;justify-content:center;gap:10px;color:#FFFFFF;flex:none">'
            f'{icons.svg(r_ico, 26, "#FFFFFF", 2.0, icon_set=st.icon_set)}'
            f'<span data-x="text" style="font-size:18px;font-weight:800;color:#FFFFFF">{esc(r_lab)}</span></div>'
            f'<div style="flex:1;display:flex;gap:12px;align-items:center">{c_els}</div></div>'
        )
    return bg_svg + head + roof_svg + roof_txt + "".join(pil_html) + "".join(slab_html) + rib


def A_podium_stack(s: dict, st, ctx: dict, idx: int) -> str:
    """3d-podium-platform-stack: module cards with screenshots + icons + chips standing on a glossy 3D elliptical dais."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gap = 36, 16
    W = SLIDE_W - 2 * m
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    items = _extract_items(s)[:4]
    np = max(len(items), 1)
    band_h = 90
    dais_h = 136
    band_y = SLIDE_H - 88 - 16 - band_h
    H_main = band_y - gap - y0
    cards_h = H_main - dais_h + 24
    cw = (W - 40 - gap * (np - 1)) / np

    # Glossy 3D Elliptical Podium / Dais SVG underneath the modules
    dy = y0 + H_main - dais_h
    dais_svg = (
        f'<svg data-x="pic" width="{W}" height="{dais_h}" viewBox="0 0 {W} {dais_h}" '
        f'style="position:absolute;left:{m}px;top:{dy:.0f}px" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><linearGradient id="pd1" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{acc2}"/><stop offset=".5" stop-color="{acc}"/><stop offset="1" stop-color="{acc2}"/></linearGradient>'
        f'<linearGradient id="pd2" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="#FFFFFF" stop-opacity=".92"/><stop offset="1" stop-color="{soft}"/></linearGradient></defs>'
        f'<ellipse cx="{W / 2:.0f}" cy="{dais_h * 0.68:.0f}" rx="{W * 0.49:.0f}" ry="{dais_h * 0.30:.0f}" fill="url(#pd1)"/>'
        f'<ellipse cx="{W / 2:.0f}" cy="{dais_h * 0.54:.0f}" rx="{W * 0.48:.0f}" ry="{dais_h * 0.28:.0f}" fill="url(#pd2)" stroke="{acc}" stroke-width="3"/>'
        f'<ellipse cx="{W / 2:.0f}" cy="{dais_h * 0.52:.0f}" rx="{W * 0.41:.0f}" ry="{dais_h * 0.18:.0f}" fill="none" stroke="{acc}" stroke-dasharray="6 6" stroke-width="1.8"/></svg>'
    )
    dais_badges = "".join(
        f'<span data-x="box" data-visual="badge" data-bg="{acc2}" style="padding:5px 18px;border-radius:999px;'
        f'background:{acc2};color:#FFFFFF;font-size:18px;font-weight:700;border:1.5px solid #F8D77B">{esc(lb)}</span>'
        for lb in ("Read-Only SQL", "Ontology Graph", "Human Sign-Off", "Cell-Traced Output")
    )
    dais_strip = (
        f'<div style="position:absolute;left:{m + 100}px;top:{dy + dais_h * 0.54:.0f}px;width:{W - 200}px;height:40px;'
        f'display:flex;align-items:center;justify-content:space-around">{dais_badges}</div>'
    )
    bot_band = _dense_summary_band(band_y, band_h, st, [
        ("cloud", "Cloud or On-Prem", "Runs inside your VPC or servers"),
        ("plug", "Existing Stack", "Excel, ERP, PostgreSQL, chat"),
        ("lock", "Access Control", "Scoped accounts you switch off"),
        ("clipboard", "Auditability", "Every query and run recorded"),
    ])

    cols_html = []
    art_cycle = ("ui-dms", "topology", "ui-agents", "mesh")
    ico_cycle = ("database-search", "layers", "presentation", "robot")
    for k, it in enumerate(items):
        cx = m + 20 + k * (cw + gap)
        im_spec = it.get("image") if isinstance(it.get("image"), dict) else {"art": art_cycle[k % 4], "kind": "screenshot", "frame": "browser"}
        ico = it.get("icon") or ico_cycle[k % 4]
        title = it.get("title") or f"Module 0{k + 1}"
        badge_txt = esc(str(it.get("badge") or it.get("kicker") or f"M0{k + 1}"))
        pic_h = cards_h * 0.44
        chips = _chips_of(it, 2)
        chip_els = "".join(
            f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:7px 12px;border-radius:6px;'
            f'background:{soft};border-left:4px solid {acc};font-size:18px;font-weight:600;color:{ink}">'
            f'<span data-x="text">{rich(_short(ch, 10))}</span></div>'
            for ch in chips[:2]
        )
        cols_html.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{cx:.0f}px;top:{y0:.0f}px;width:{cw:.0f}px;height:{cards_h:.0f}px;'
            f'background:rgba(255,255,255,0.74);border:2px solid {st.c["card_line"]};border-top:6px solid {acc};border-radius:14px;'
            f'box-shadow:0 10px 24px rgba(134,36,28,.12);padding:14px 16px;display:flex;flex-direction:column;gap:10px;overflow:hidden">'
            f'<div style="display:flex;align-items:center;gap:12px">'
            f'{_circle_icon(ico, 56, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 10px;border-radius:999px;background:{soft};color:{acc2};font-size:18px;font-weight:800">{badge_txt}</span>'
            f'<div data-x="text" style="font-size:22px;font-weight:800;color:{ink};margin-top:3px">{rich(title)}</div>'
            f'</div></div>'
            f'<div style="height:{pic_h:.0f}px;flex:none">{B.framed_img(im_spec, cw - 36, pic_h, st, ctx, default_frame="browser")}</div>'
            f'<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-start;gap:8px;min-height:0">{chip_els}</div></div>'
        )
    return bg_svg + head + dais_svg + dais_strip + "".join(cols_html) + bot_band + rib


def A_four_column_pillars(s: dict, st, ctx: dict, idx: int) -> str:
    """four-column-pillars: filled columns, labeled rings, full sentences, band clear of takeaway."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gx, band_h = 48, 20, 108
    W = SLIDE_W - 2 * m
    band_y = SLIDE_H - 88 - 12 - band_h
    H_pil = band_y - 12 - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]
    items = _extract_items(s)[:4]
    while len(items) < 4:
        items.append({"icon": "check-circle", "title": f"Stage 0{len(items) + 1}", "text": "Verified step with a named owner."})
    cw = (W - gx * 3) / 4
    ico_cycle = ("users", "network", "database-search", "robot")
    out = []
    for k, it in enumerate(items):
        x = m + k * (cw + gx)
        ico = it.get("icon") or ico_cycle[k % 4]
        title = it.get("title") or f"Stage 0{k + 1}"
        body = str(it.get("text") or "Governed step with a named owner and a checked output.")
        chips = _chips_of(it, 4)
        while len(chips) < 4:
            chips.append(f"Named owner signs gate {k + 1} before the next step")
        frac = (k + 1) / 4
        pct = int(round(frac * 100))
        circ = 2 * math.pi * 26
        ring = (
            f'<div data-card-part style="position:relative;width:72px;height:72px;flex:none">'
            f'<svg data-x="pic" width="72" height="72" viewBox="0 0 72 72" xmlns="http://www.w3.org/2000/svg">'
            f'<circle cx="36" cy="36" r="26" fill="{soft}" stroke="{st.c["card_line"]}" stroke-width="1"/>'
            f'<circle cx="36" cy="36" r="26" fill="none" stroke="#E7B9B7" stroke-width="8"/>'
            f'<circle cx="36" cy="36" r="26" fill="none" stroke="{acc}" stroke-width="8" stroke-linecap="round" '
            f'stroke-dasharray="{circ * frac:.1f} {circ:.1f}" transform="rotate(-90 36 36)"/></svg>'
            f'<div data-x="text" data-kpi-num style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;'
            f'font-family:var(--f-num);font-size:18px;font-weight:800;color:{acc};font-variant-numeric:tabular-nums">{pct}%</div></div>'
        )
        chip_els = "".join(
            f'<div data-x="box" data-card-part data-visual="chip" style="padding:9px 12px;border-radius:8px;'
            f'background:{"#FFFFFF" if ci % 2 else soft};border:1px solid {st.c["card_line"]};border-left:5px solid {acc if ci == 0 else acc2}">'
            f'<span data-x="text" style="font-size:18px;font-weight:600;color:{ink};line-height:1.35">{rich(f"{ci + 1}. {ch}")}</span></div>'
            for ci, ch in enumerate(chips[:4])
        )
        out.append(
            f'<div data-card data-surface data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{x:.0f}px;top:{y0:.0f}px;'
            f'width:{cw:.0f}px;height:{H_pil:.0f}px;background:#FFFFFF;border:2px solid {st.c["card_line"]};border-radius:12px;'
            f'display:flex;flex-direction:column;overflow:hidden">'
            f'<div data-card-part data-x="box" data-bg="{acc if k == 3 else acc2}" style="height:52px;background:{acc if k == 3 else acc2};'
            f'padding:0 14px;display:flex;align-items:center;justify-content:space-between;flex:none">'
            f'<span data-x="text" style="font-family:var(--f-num);font-size:20px;font-weight:800;color:#F8D77B">STEP 0{k + 1}</span>'
            f'<span data-x="text" style="padding:2px 10px;border-radius:999px;background:#FFFFFF;color:{acc2};font-size:18px;font-weight:800">'
            f'{esc((it.get("tags") or [f"Phase {k + 1}"])[0])}</span></div>'
            f'<div data-card-part style="padding:10px 12px;display:flex;align-items:center;gap:10px;border-bottom:1px dashed {st.c["card_line"]}">'
            f'{_circle_icon(ico, 56, acc, st)}'
            f'<div data-x="text" style="flex:1;font-size:20px;font-weight:800;color:{ink};line-height:1.25">{rich(title)}</div>{ring}</div>'
            f'<div data-card-part data-x="text" style="padding:10px 14px 4px;font-size:18px;color:{muted};line-height:1.4">{rich(body)}</div>'
            f'<div data-card-part style="padding:8px 12px;display:flex;flex-direction:column;gap:8px">{chip_els}</div>'
            f'<div data-card-part data-prim="mini_bars" data-tier="N" style="padding:0 12px">'
            f'{SH.embed("mini_bars", w=int(cw - 36), h=132, layer="L3", color=acc, hi=k)}</div>'
            f'<div data-card-part data-x="box" data-bg="{soft}" style="margin-top:auto;padding:10px 12px;background:{soft};'
            f'border-top:1px solid {st.c["card_line"]};display:flex;justify-content:space-between;align-items:center">'
            f'<span data-x="text" style="font-size:18px;font-weight:800;color:{acc2}">Gate {k + 1} locked</span>'
            f'<span data-x="text" data-kpi-num style="font-family:var(--f-num);font-size:18px;font-weight:800;color:{acc};'
            f'font-variant-numeric:tabular-nums">{pct}%</span></div></div>'
        )
        if k < 3:
            ax = x + cw + 2
            out.append(
                f'<div data-x="box" data-visual="badge" data-bg="{acc}" style="position:absolute;left:{ax:.0f}px;top:{y0 + 220:.0f}px;'
                f'width:16px;height:36px;border-radius:6px;background:{acc};display:flex;align-items:center;justify-content:center">'
                f'{icons.svg("arrow-right", 14, "#FFFFFF", 2.4, icon_set=st.icon_set)}</div>'
            )
    bot_band = _dense_summary_band(band_y, band_h, st, [
        ("handshake", "Embedded", "Engineers sit with the team"),
        ("database", "Read-only", "SQL over company tables"),
        ("shield-check", "Approval", "Person signs outbound actions"),
        ("key", "Handover", "Code, checks, runbooks owned"),
    ])
    return bg_svg + head + "".join(out) + bot_band + rib


def A_kpi_tile_band_rings(s: dict, st, ctx: dict, idx: int) -> str:
    """kpi-tile-band-rings: Left double-ring hero gauge + Centre glowing KPI ring stack + Right quote & proof chips."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gap = 36, 16
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]
    hero_red = st.c["bad"]

    kpi_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "kpis"), {})
    quote_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "quote"), None)
    kitems = [dict(x) for x in (kpi_blk.get("items") or []) if isinstance(x, dict)]
    if not kitems:
        kitems = [{"icon": "trophy", "label": "Verified metric", "value": "100", "unit": "%"}]
    pct_idx = next((i for i, x in enumerate(kitems) if str(x.get("unit") or "") == "%" or "%" in str(x.get("value") or "")), 0)
    hero = kitems[pct_idx]
    peers = [x for i, x in enumerate(kitems) if i != pct_idx] or kitems

    lw = W * 0.31
    cw = W * 0.37
    rw = W - lw - cw - 2 * gap
    band_h = 90
    band_y = SLIDE_H - 88 - 16 - band_h
    H_top = band_y - gap - y0

    # Left Zone: Double-Ring Gauge + 2 caption chips
    try:
        pct_num = max(0.1, min(1.0, float(str(hero.get("value", "85")).replace("%", "")) / 100.0))
    except ValueError:
        pct_num = 0.85
    c_outer = 2 * math.pi * 92
    c_inner = 2 * math.pi * 70
    ticks = "".join(
        f'<line x1="{112 + 100 * math.cos(a):.1f}" y1="{112 + 100 * math.sin(a):.1f}" '
        f'x2="{112 + 108 * math.cos(a):.1f}" y2="{112 + 108 * math.sin(a):.1f}" stroke="{acc}" stroke-width="2" opacity=".5"/>'
        for a in [k * math.pi / 12 for k in range(24)]
    )
    ring_svg = (
        f'<svg data-x="pic" width="224" height="224" viewBox="0 0 224 224" xmlns="http://www.w3.org/2000/svg">{ticks}'
        f'<circle cx="112" cy="112" r="92" fill="none" stroke="{soft}" stroke-width="16"/>'
        f'<circle cx="112" cy="112" r="92" fill="none" stroke="{hero_red}" stroke-width="16" stroke-linecap="round" '
        f'stroke-dasharray="{c_outer * pct_num:.1f} {c_outer:.1f}" transform="rotate(-90 112 112)"/>'
        f'<circle cx="112" cy="112" r="70" fill="none" stroke="#F5E6C8" stroke-width="9"/>'
        f'<circle cx="112" cy="112" r="70" fill="none" stroke="#D8A44A" stroke-width="9" stroke-linecap="round" '
        f'stroke-dasharray="{c_inner * min(1.0, pct_num + 0.08):.1f} {c_inner:.1f}" transform="rotate(-90 112 112)"/></svg>'
    )
    hval = f'{hero.get("value", "")}{hero.get("unit", "")}'
    left_html = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:{y0:.0f}px;width:{lw:.0f}px;height:{H_top:.0f}px;'
        f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-top:6px solid {hero_red};border-radius:12px;'
        f'padding:14px 18px;display:flex;flex-direction:column;align-items:center;justify-content:space-between;overflow:hidden">'
        f'<div data-x="box" data-bg="{soft}" style="width:100%;padding:8px 12px;border-radius:8px;background:{soft};display:flex;align-items:center;justify-content:space-between">'
        f'<span data-x="box" data-visual="badge" data-bg="{hero_red}" style="padding:4px 12px;border-radius:6px;background:{hero_red};color:#FFFFFF;font-size:18px;font-weight:800">HEADLINE KPI</span>'
        f'{_circle_icon(hero.get("icon", "coin"), 44, acc, st)}</div>'
        f'<div style="width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px">'
        f'<span data-x="box" data-bg="{soft}" style="padding:8px 10px;border-radius:8px;background:{soft};border:1px solid {st.c["card_line"]};font-size:18px;font-weight:700;color:{acc2}">VERIFIED</span>'
        f'<div style="position:relative;width:210px;height:210px;display:flex;align-items:center;justify-content:center;flex:none">'
        f'{ring_svg.replace("224", "210")}'
        f'<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center">'
        f'<div data-x="text" style="font-family:var(--f-num);font-size:54px;font-weight:800;color:{hero_red};line-height:1">{esc(hval)}</div>'
        f'<div data-x="text" style="font-size:18px;font-weight:700;color:{muted};margin-top:4px">{esc(hero.get("label", ""))}</div></div></div>'
        f'<span data-x="box" data-bg="{soft}" style="padding:8px 10px;border-radius:8px;background:{soft};border:1px solid {st.c["card_line"]};font-size:18px;font-weight:700;color:{acc2}">TRACED</span></div>'
        f'<div style="width:100%;display:grid;grid-template-columns:1fr 1fr;gap:8px">'
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:8px 10px;border-radius:6px;background:{soft};border-left:4px solid {hero_red}">'
        f'<div data-x="text" style="font-size:18px;font-weight:700;color:{ink}">{esc(_short(hero.get("foot") or hero.get("label") or "", 5))}</div></div>'
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:8px 10px;border-radius:6px;background:{soft};border-left:4px solid #D8A44A">'
        f'<div data-x="text" style="font-size:18px;font-weight:700;color:{ink}">Published netie.ai</div></div></div></div>'
    )

    # Centre Zone: Stacked KPI Ring Tiles
    cx = m + lw + gap
    np = len(peers)
    th = (H_top - gap * (np - 1)) / max(np, 1)
    mid_cards = []
    for k, p in enumerate(peers):
        py = y0 + k * (th + gap)
        pval = f'{p.get("value", "")}{p.get("unit", "")}'
        c_sm = 2 * math.pi * 24
        sm_ring = (
            f'<svg data-x="pic" width="60" height="60" viewBox="0 0 60 60" xmlns="http://www.w3.org/2000/svg">'
            f'<circle cx="30" cy="30" r="24" fill="none" stroke="{soft}" stroke-width="6"/>'
            f'<circle cx="30" cy="30" r="24" fill="none" stroke="{acc if k % 2 == 0 else "#D8A44A"}" stroke-width="6" '
            f'stroke-linecap="round" stroke-dasharray="{c_sm * (0.88 - k * 0.12):.1f} {c_sm:.1f}" transform="rotate(-90 30 30)"/></svg>'
        )
        mid_cards.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{cx:.0f}px;top:{py:.0f}px;width:{cw:.0f}px;height:{th:.0f}px;'
            f'background:rgba(255,255,255,0.68);border:2px solid {st.c["card_line"]};border-left:6px solid {hero_red};border-radius:12px;box-shadow:0 4px 14px rgba(168,59,51,.09);'
            f'padding:10px 18px;display:flex;align-items:center;gap:14px;overflow:hidden">'
            f'{_circle_icon(p.get("icon", "users"), 56, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;gap:8px">'
            f'<span data-x="box" data-visual="badge" data-bg="{acc2}" style="padding:2px 8px;border-radius:4px;background:{acc2};color:#FFFFFF;font-family:var(--f-num);font-size:18px;font-weight:800">KR0{k + 1}</span>'
            f'<span data-x="text" style="font-size:18px;font-weight:700;color:{muted}">{esc(p.get("label", ""))}</span></div>'
            f'<div data-x="text" style="font-family:var(--f-num);font-size:44px;font-weight:800;color:{hero_red};line-height:1.06;margin-top:2px">{esc(pval)}</div>'
            f'<div data-x="box" style="width:100%;height:6px;border-radius:3px;background:#EAD8D6;margin-top:4px"><div data-x="box" style="width:{int((0.88 - k * 0.12) * 100)}%;height:6px;border-radius:3px;background:{acc}"></div></div>'
            f'<div data-x="text" style="font-size:18px;color:{ink};margin-top:3px">{rich(p.get("foot") or "")}</div></div>'
            f'{sm_ring}</div>'
        )

    # Right Zone: Quote + Mini Bar Cluster + Verification Chips
    rx = cx + cw + gap
    q_txt = quote_blk.get("text", "") if quote_blk else (s.get("message") or "Stable, trusted runs by AI agents.")
    q_by = quote_blk.get("by", "") if quote_blk else (s.get("source") or "")
    bar_rows = "".join(
        f'<div style="display:flex;align-items:center;gap:8px">'
        f'<span data-x="text" style="width:92px;font-size:18px;font-weight:700;color:{muted}">{esc(p.get("label", "")[:12])}</span>'
        f'<div data-x="box" style="flex:1;height:14px;border-radius:7px;background:#EAD8D6">'
        f'<div data-x="box" style="width:{int((0.92 - bi * 0.22) * 100)}%;height:14px;border-radius:7px;background:{acc if bi == 0 else acc2}"></div></div>'
        f'<span data-x="text" style="width:48px;text-align:right;font-family:var(--f-num);font-size:18px;font-weight:800;color:{hero_red}">{esc(str(p.get("value", "")))}</span></div>'
        for bi, p in enumerate(peers[:3])
    )
    v_chips = [
        ("shield-check", "Trusted runs", "Outbound actions human-approved"),
        ("database-search", "Row-traced", "Published figures at netie.ai"),
    ]
    vc_html = "".join(
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:9px 12px;border-radius:8px;background:{soft};'
        f'border:1px solid {st.c["card_line"]};display:flex;align-items:center;gap:10px">'
        f'{_circle_icon(vi, 38, acc2, st)}'
        f'<div style="min-width:0;display:flex;flex-direction:column;gap:6px"><div data-x="text" style="font-size:18px;font-weight:800;color:{ink}">{esc(vt)}</div>'
        f'<div data-x="text" style="font-size:18px;color:{muted}">{esc(vd)}</div></div></div>'
        for vi, vt, vd in v_chips
    )
    right_html = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{rx:.0f}px;top:{y0:.0f}px;width:{rw:.0f}px;height:{H_top:.0f}px;'
        f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-radius:12px;overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="{acc}" style="height:46px;background:{acc};padding:0 16px;display:flex;align-items:center;gap:10px;color:#FFFFFF;flex:none">'
        f'{icons.svg("star", 22, "#F8D77B", 2.2, icon_set=st.icon_set)}'
        f'<span data-x="text" style="font-size:18px;font-weight:800;color:#FFFFFF">PROGRAMME EVIDENCE</span></div>'
        f'<div style="padding:12px 16px;flex:1;display:flex;flex-direction:column;justify-content:space-between;gap:8px;min-height:0">'
        f'<div data-x="box" data-bg="{soft}" style="padding:12px 14px;border-radius:10px;background:{soft};border-left:5px solid {acc}">'
        f'<div data-x="text" style="font-size:18px;font-weight:700;color:{ink};line-height:1.35">"{rich(q_txt)}"</div>'
        + (f'<div data-x="text" style="font-size:18px;font-weight:600;color:{muted};margin-top:4px">{esc(q_by)}</div>' if q_by else "")
        + f'</div>'
        f'<div data-x="box" data-bg="#FFFFFF" style="padding:10px 12px;border-radius:8px;background:#FFFFFF;border:1px solid {st.c["card_line"]};display:flex;flex-direction:column;gap:8px">{bar_rows}</div>'
        f'<div style="display:flex;flex-direction:column;gap:8px">{vc_html}</div></div></div>'
    )
    bot_band = _dense_summary_band(band_y, band_h, st, [
        ("users", "Mapped Roles", f'{kitems[0].get("value", "75")} roles handed to agents'),
        ("checklist", "Repeat Tasks", f'{kitems[1].get("value", "410") if len(kitems) > 1 else "410"} tasks automated'),
        ("coin", "Cost Reduction", f'{hval} lower cost on moved work'),
        ("robot", "AI Capacity", f'{kitems[-1].get("value", "200")} workforce equivalent'),
    ])
    return bg_svg + head + left_html + "".join(mid_cards) + right_html + bot_band + rib


def A_vs_comparison(s: dict, st, ctx: dict, idx: int) -> str:
    """vs-comparison: 2 mirrored panels (Status Quo vs Governed Netie Solution) + central 3D VS disc + 16+ visuals."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m = 36
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    items = _extract_items(s)[:3]
    while len(items) < 3:
        items.append({"icon": "alert", "title": "Operational bottleneck", "text": "Manual step."})
    band_h = 88
    band_y = SLIDE_H - 88 - 16 - band_h
    H_vs = band_y - 14 - y0
    col_w = (W - 124) / 2
    rx_right = m + col_w + 124

    # Left: Problem / Status Quo rows; Right: Countermeasure / Governed rows derived from each item's points/title
    fixes = [
        ("robot", "Checked agent workflows", "Automated recurring packs, minutes and follow-ups"),
        ("network", "Connected company ontology", "ERP, drives, spreadsheets and tickets in one map"),
        ("shield-check", "Row-traced SQL & human sign-off", "Every number links to rows; person approves actions"),
    ]
    left_rows, right_rows = [], []
    for k, it in enumerate(items):
        ico = it.get("icon") or "clock"
        t_left = it.get("title") or f"Bottleneck 0{k + 1}"
        d_left = _short(it.get("text") or (it.get("points") or [""])[0], 14)
        pts_l = list(it.get("points") or ["Manual overhead", "Unverified output"])
        chips_l = "".join(
            f'<span data-x="box" data-bg="#E4E4E7" style="padding:3px 10px;border-radius:4px;background:#E4E4E7;color:#3F3F46;font-size:18px;font-weight:700">{esc(_short(pc, 6))}</span>'
            for pc in pts_l[:2]
        )
        left_rows.append(
            f'<div data-x="box" data-visual="chip" data-bg="#F4F4F5" style="flex:1;padding:14px 18px;border-radius:10px;'
            f'background:rgba(244,244,245,0.72);border:1.5px solid #D4D4D8;border-left:5px solid #52525B;display:flex;align-items:center;gap:14px">'
            f'<span data-x="box" data-visual="badge" data-bg="#52525B" style="flex:none;width:40px;height:40px;border-radius:50%;'
            f'background:#52525B;color:#FFFFFF;font-family:var(--f-num);font-size:22px;font-weight:800;'
            f'display:inline-flex;align-items:center;justify-content:center">0{k + 1}</span>'
            f'{_circle_icon(ico, 58, "#71717A", st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:#27272A">{rich(t_left)}</div>'
            f'<div data-x="text" style="font-size:18px;color:#52525B;margin-top:4px;line-height:1.35">{rich(d_left)}</div>'
            f'<div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap">{chips_l}</div></div></div>'
        )
        f_ico, f_title, f_desc = fixes[k % len(fixes)]
        right_rows.append(
            f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="flex:1;padding:14px 18px;border-radius:10px;'
            f'background:rgba(255,255,255,0.72);border:1.5px solid {st.c["card_line"]};border-left:5px solid {acc};display:flex;align-items:center;gap:14px">'
            f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="flex:none;width:40px;height:40px;border-radius:50%;'
            f'background:{acc};color:#FFFFFF;font-family:var(--f-num);font-size:22px;font-weight:800;'
            f'display:inline-flex;align-items:center;justify-content:center">0{k + 1}</span>'
            f'{_circle_icon(f_ico, 58, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink}">{esc(f_title)}</div>'
            f'<div data-x="text" style="font-size:18px;color:{muted};margin-top:4px;line-height:1.35">{esc(f_desc)}</div>'
            f'<div style="display:flex;gap:8px;margin-top:6px">'
            f'<span data-x="box" data-bg="#FFFFFF" style="padding:3px 10px;border-radius:4px;background:#FFFFFF;color:{acc2};border:1px solid {acc};font-size:18px;font-weight:700">ROW-TRACED</span>'
            f'<span data-x="box" data-bg="{acc}" style="padding:3px 10px;border-radius:4px;background:{acc};color:#FFFFFF;font-size:18px;font-weight:700">HUMAN SIGN-OFF</span>'
            f'</div></div></div>'
        )

    left_panel = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:{y0:.0f}px;width:{col_w:.0f}px;height:{H_vs:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid #D4D4D8;border-radius:14px;overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="#52525B" style="height:56px;background:#52525B;padding:0 20px;display:flex;align-items:center;justify-content:space-between;color:#FFFFFF;flex:none">'
        f'<span data-x="text" style="font-size:20px;font-weight:800;color:#FFFFFF">BEFORE: MANUAL &amp; UNVERIFIED AI</span>'
        f'<span data-x="box" data-visual="badge" data-bg="#3F3F46" style="padding:3px 10px;border-radius:999px;background:#3F3F46;color:#E4E4E7;font-size:18px;font-weight:700">PAIN POINTS</span></div>'
        f'<div style="flex:1;padding:12px 16px;display:flex;flex-direction:column;gap:10px;min-height:0">{"".join(left_rows)}</div></div>'
    )
    right_panel = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{rx_right:.0f}px;top:{y0:.0f}px;width:{col_w:.0f}px;height:{H_vs:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid {acc};border-radius:14px;box-shadow:0 8px 22px rgba(168,59,51,.12);overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="{acc}" style="height:56px;background:linear-gradient(90deg, {acc} 0%, {acc2} 100%);padding:0 20px;display:flex;align-items:center;justify-content:space-between;color:#FFFFFF;flex:none">'
        f'<span data-x="text" style="font-size:20px;font-weight:800;color:#FFFFFF">WITH NETIE: GOVERNED AGENT OPS</span>'
        f'<span data-x="box" data-visual="badge" data-bg="#FFFFFF" style="padding:3px 10px;border-radius:999px;background:#FFFFFF;color:{acc2};font-size:18px;font-weight:800">VERIFIED</span></div>'
        f'<div style="flex:1;padding:12px 16px;display:flex;flex-direction:column;gap:10px;min-height:0">{"".join(right_rows)}</div></div>'
    )
    vs_cx, vs_cy = SLIDE_W / 2, y0 + H_vs / 2
    row_bridges = "".join(
        f'<div data-x="box" data-visual="badge" data-bg="{soft}" style="position:absolute;left:{vs_cx - 46:.0f}px;'
        f'top:{y0 + 78 + r_k * ((H_vs - 78) / 3) + 22:.0f}px;width:92px;height:36px;border-radius:999px;'
        f'background:{soft};border:1.5px solid {acc};display:flex;align-items:center;justify-content:center;gap:4px">'
        f'{icons.svg("arrow-right", 20, acc, 2.4, icon_set=st.icon_set)}'
        f'<span data-x="text" style="font-family:var(--f-num);font-size:18px;font-weight:800;color:{acc2}">FIX 0{r_k + 1}</span></div>'
        for r_k in (0, 2)
    )
    vs_disc = (
        row_bridges
        + f'<svg data-x="pic" width="128" height="128" viewBox="0 0 128 128" '
        f'style="position:absolute;left:{vs_cx - 64:.0f}px;top:{vs_cy - 64:.0f}px" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><radialGradient id="vsg" cx="0.35" cy="0.3" r="0.7">'
        f'<stop offset="0" stop-color="#D9534F"/><stop offset=".6" stop-color="{acc}"/><stop offset="1" stop-color="{acc2}"/></radialGradient></defs>'
        f'<circle cx="64" cy="64" r="60" fill="#FFFFFF" stroke="#F8D77B" stroke-width="5"/>'
        f'<circle cx="64" cy="64" r="50" fill="url(#vsg)" stroke="#FFFFFF" stroke-width="3"/></svg>'
        f'<div data-x="text" data-text-plate data-bg="{acc}" style="position:absolute;left:{vs_cx - 50:.0f}px;top:{vs_cy - 28:.0f}px;width:100px;height:56px;'
        f'background:{acc};border-radius:12px;display:flex;align-items:center;justify-content:center;font-family:var(--f-num);font-size:42px;font-weight:900;'
        f'font-style:italic;color:#FFFFFF;letter-spacing:-.03em">VS</div>'
    )
    bot_band = _dense_summary_band(band_y, band_h, st, [
        ("search", "Source Tracing", "Every figure links to exact rows"),
        ("user-check", "Human Gate", "Nothing sent without approval"),
        ("network", "Company Map", "ERP, drives & tickets connected"),
        ("clipboard", "Audit Trail", "Full log of every agent run"),
    ])
    return bg_svg + head + left_panel + right_panel + vs_disc + bot_band + rib


def A_central_hub_radial(s: dict, st, ctx: dict, idx: int) -> str:
    """central-hub-radial: Quartered central ring hub + 2 flanking card columns + bottom 4-tile band."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gap = 36, 16
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    items = _extract_items(s)[:4]
    while len(items) < 4:
        items.append({"icon": "layers", "title": f"Dimension 0{len(items) + 1}", "text": "Connected workflow."})
    bot_h = 112
    top_h = H - bot_h - gap
    fw = W * 0.32
    mw = W - 2 * fw - 2 * gap
    mx = m + fw + gap

    # Central radial hub SVG
    hub_svg = (
        f'<svg data-x="pic" width="{mw:.0f}" height="{top_h:.0f}" viewBox="0 0 {mw:.0f} {top_h:.0f}" '
        f'style="position:absolute;left:{mx:.0f}px;top:{y0:.0f}px" xmlns="http://www.w3.org/2000/svg">'
        f'<circle cx="{mw / 2:.0f}" cy="{top_h / 2:.0f}" r="{min(mw, top_h) * 0.44:.0f}" fill="#FFFFFF" stroke="{st.c["card_line"]}" stroke-width="2"/>'
        f'<circle cx="{mw / 2:.0f}" cy="{top_h / 2:.0f}" r="{min(mw, top_h) * 0.36:.0f}" fill="none" stroke="{acc}" stroke-width="26" stroke-dasharray="140 16"/>'
        f'<circle cx="{mw / 2:.0f}" cy="{top_h / 2:.0f}" r="{min(mw, top_h) * 0.21:.0f}" fill="{acc}" stroke="#F8D77B" stroke-width="4"/></svg>'
        f'<div data-x="text" data-bg="{acc}" style="position:absolute;left:{mx + mw / 2 - 90:.0f}px;top:{y0 + top_h / 2 - 36:.0f}px;width:180px;height:72px;'
        f'display:flex;align-items:center;justify-content:center;text-align:center;color:#FFFFFF;font-size:22px;font-weight:800;line-height:1.2">'
        f'{esc(ctx.get("meta", {}).get("brand") or "NETIE CORE")}</div>'
    )

    flanks = []
    for k, it in enumerate(items[:4]):
        left_side = k < 2
        fx = m if left_side else (mx + mw + gap)
        row = k % 2
        fh = (top_h - gap) / 2
        fy = y0 + row * (fh + gap)
        ico = it.get("icon") or "layers"
        flanks.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{fx:.0f}px;top:{fy:.0f}px;width:{fw:.0f}px;height:{fh:.0f}px;'
            f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-left:6px solid {acc};border-radius:12px;'
            f'padding:16px 18px;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden">'
            f'<div style="display:flex;align-items:center;gap:12px">'
            f'{_circle_icon(ico, 54, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 8px;border-radius:4px;background:{soft};color:{acc2};font-size:18px;font-weight:800">0{k + 1}</span>'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink};margin-top:4px">{rich(it.get("title", ""))}</div></div></div>'
            f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:10px 12px;border-radius:8px;background:{soft}">'
            f'<div data-x="text" style="font-size:18px;color:{ink};line-height:1.35">{rich(_short(it.get("text") or "", 14))}</div></div>'
            f'{SH.embed("sparkline", w=180, h=40, layer="L3", color=acc)}</div>'
        )

    # Bottom 4-tile band
    by = y0 + top_h + gap
    tw = (W - 3 * gap) / 4
    tiles = []
    for k, (ti, tl, tv) in enumerate([
        ("database", "Data layer", "Read-only SQL"),
        ("shield-check", "Governance", "Human sign-off"),
        ("users", "Delivery", "On-site engineers"),
        ("key", "Ownership", "Client-owned code"),
    ]):
        tx = m + k * (tw + gap)
        tiles.append(
            f'<div data-x="box" data-visual="chip" data-bg="#FFFFFF" style="position:absolute;left:{tx:.0f}px;top:{by:.0f}px;width:{tw:.0f}px;height:{bot_h:.0f}px;'
            f'background:#FFFFFF;border:1.5px solid {st.c["card_line"]};border-top:4px solid {acc2};border-radius:10px;'
            f'padding:12px 16px;display:flex;align-items:center;gap:14px">'
            f'{_circle_icon(ti, 48, acc2, st)}'
            f'<div><div data-x="text" style="font-size:18px;font-weight:700;color:{muted}">{esc(tl)}</div>'
            f'<div data-x="text" style="font-size:19px;font-weight:800;color:{ink};margin-top:3px">{esc(tv)}</div></div></div>'
        )
    return bg_svg + head + hub_svg + "".join(flanks) + "".join(tiles) + rib


def A_path_roadmap(s: dict, st, ctx: dict, idx: int) -> str:
    """path-roadmap-numbered-stations: Left 3D origin hub + curved S-ribbon path + numbered stations & action cards."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m, gap = 36, 16
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    lw = W * 0.25
    rw = W - lw - gap
    rx = m + lw + gap
    band_h = 88
    band_y = SLIDE_H - 88 - 16 - band_h
    H_top = max(320.0, band_y - 16 - y0)

    # Left Hub: 3D Isometric Cube + Contact/Scope chips
    cube_svg = (
        f'<svg data-x="pic" width="110" height="110" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">'
        f'<polygon points="60,10 108,36 60,62 12,36" fill="{acc}"/>'
        f'<polygon points="12,36 60,62 60,110 12,84" fill="{acc2}"/>'
        f'<polygon points="108,36 60,62 60,110 108,84" fill="#C95B52"/></svg>'
    )
    sub_parts = [p.strip() for p in str(s.get("subtitle") or "jianhong@netie.ai - https://netie.ai").split("-") if p.strip()]
    hub_chips = "".join(
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="width:100%;padding:8px 12px;border-radius:8px;'
        f'background:{soft};border-left:4px solid {acc};font-size:18px;font-weight:700;color:{ink}">'
        f'<span data-x="text">{esc(sp)}</span></div>'
        for sp in (sub_parts[:3] or ["https://netie.ai"])
    )
    left_hub = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:{y0:.0f}px;width:{lw:.0f}px;height:{H_top:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid {st.c["card_line"]};border-top:6px solid {acc};border-radius:12px;'
        f'padding:16px 18px;display:flex;flex-direction:column;align-items:center;justify-content:space-between">'
        f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="padding:4px 14px;border-radius:999px;background:{acc};color:#FFFFFF;font-size:18px;font-weight:800">START HERE</span>'
        f'{cube_svg}'
        f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink};text-align:center;line-height:1.22">Direct Engineer Engagement</div>'
        f'<div style="width:100%;display:flex;flex-direction:column;gap:6px">{hub_chips}</div></div>'
    )

    # Right: Curved Ribbon Path + Station Cards
    raw_items = _extract_items(s)
    stations = []
    for it in raw_items[:4]:
        stations.append(it)
    if len(stations) == 2:
        stations = [
            {"icon": "phone", "title": "Engineer briefing", "text": "Scope repeat workflows directly with an engineer.", "owner": "Step 01"},
            stations[0],
            {"icon": "shield-check", "title": "Checked production run", "text": "Deploy first governed agent with human approval.", "owner": "Step 03"},
            stations[1],
        ]
    ns = max(len(stations), 1)
    ribbon_svg = (
        f'<svg data-x="pic" width="{rw:.0f}" height="88" viewBox="0 0 {rw:.0f} 88" '
        f'style="position:absolute;left:{rx:.0f}px;top:{y0 + 8:.0f}px" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><linearGradient id="rbg" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{acc2}"/><stop offset=".5" stop-color="{acc}"/><stop offset="1" stop-color="#D8A44A"/></linearGradient></defs>'
        f'<path d="M 20,58 C {rw * 0.28:.0f},12 {rw * 0.68:.0f},78 {rw - 30:.0f},30" fill="none" stroke="url(#rbg)" stroke-width="16" stroke-linecap="round"/>'
        f'<polygon points="{rw - 36:.0f},12 {rw - 6:.0f},30 {rw - 32:.0f},50" fill="#D8A44A"/></svg>'
    )
    sw = (rw - gap * (ns - 1)) / ns
    cy = y0 + 104
    ch = H_top - 104
    st_cards = []
    for k, stn in enumerate(stations):
        sx = rx + k * (sw + gap)
        ico = stn.get("icon") or "rocket"
        own = stn.get("owner") or stn.get("date") or f"Station 0{k + 1}"
        dt = stn.get("date") or "Governed gate"
        st_cards.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{sx:.0f}px;top:{cy:.0f}px;width:{sw:.0f}px;height:{ch:.0f}px;'
            f'background:rgba(255,255,255,0.68);border:2px solid {st.c["card_line"]};border-top:6px solid {acc if k % 2 == 0 else "#D8A44A"};border-radius:12px;'
            f'padding:14px 16px;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden">'
            f'<div style="display:flex;align-items:center;justify-content:space-between">'
            f'{_circle_icon(ico, 56, acc if k % 2 == 0 else acc2, st)}'
            f'<span data-visual="chip" style="padding:3px 9px;border-radius:6px;background:{soft};border:1px solid {st.c["card_line"]};color:{acc2};font-size:18px;font-weight:800">{esc(own)}</span></div>'
            f'<div data-x="box" data-bg="#FFFFFF" style="padding:12px 14px;border-radius:10px;background:#FFFFFF;border:1px solid {st.c["card_line"]};border-left:4px solid {acc}">'
            f'<div data-x="text" style="font-size:19px;font-weight:800;color:{ink};line-height:1.22">{rich(stn.get("title", ""))}</div>'
            f'<div data-x="text" style="font-size:18px;color:{muted};margin-top:6px;line-height:1.35">{rich(_short(stn.get("text", ""), 14))}</div></div>'
            f'<div data-x="box" data-visual="chip" data-bg="{acc2}" style="padding:8px 12px;border-radius:8px;background:{acc2};font-family:var(--f-num);font-size:18px;font-weight:700;color:#FFFFFF;display:flex;justify-content:space-between;align-items:center">'
            f'<span data-x="text" style="color:#FFFFFF">{esc(dt)}</span>'
            f'{icons.svg("arrow-right", 18, "#F8D77B", 2.2, icon_set=st.icon_set)}</div>'
            f'{SH.embed("mini_bars", w=160, h=36, layer="L3", color=acc, hi=k)}</div>'
        )
    bot_band = _dense_summary_band(band_y, band_h, st, [
        ("map", "ASEAN On-Site", "Malaysia, Singapore & Indonesia"),
        ("receipt", "Commercials", "Fixed fee per phase, milestone POs"),
        ("server", "Deployment", "Cloud region or private AI servers"),
        ("key", "Ownership", "Code and runbooks owned"),
    ])
    return bg_svg + head + left_hub + ribbon_svg + "".join(st_cards) + bot_band + rib


def A_twin_tower(s: dict, st, ctx: dict, idx: int) -> str:
    """D7 twin-tower: podium finials, four floors, side callouts."""
    bg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    acc, ink = st.c["accent"], st.c["ink"]
    items = _extract_items(s)
    left, right = items[:4], items[4:8] or items[:4]
    while len(left) < 4:
        left.append({"title": f"Floor {len(left)+1}", "text": "Governed layer.", "icon": "layers"})
    while len(right) < 4:
        right.append({"title": f"Floor {len(right)+1}", "text": "Checked layer.", "icon": "shield-check"})
    letters = "ABCD"
    towers = []
    for side, col, floors in ((0, 352, left), (1, 968, right)):
        towers.append(_embed("ellipse_podium", col, 156, 600, 120, "L2", False, w=600, h=120, tiers=2, color=acc))
        for k, it in enumerate(floors[:4]):
            y = 292 + k * 134
            towers.append(
                f'<div data-card data-surface data-layer="L2" style="position:absolute;left:{col}px;top:{y}px;width:600px;height:124px;'
                f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-radius:14px;padding:12px 16px;display:flex;align-items:center;gap:16px">'
                f'<div data-x="text" data-role="body" style="width:96px;height:96px;border:3px solid {acc};border-radius:12px;display:flex;align-items:center;justify-content:center;'
                f'font-family:var(--f-num);font-size:56px;font-weight:900;color:{acc}">{letters[k]}</div>'
                f'{_icon_plate(it.get("icon") or "layers", 72, st)}'
                f'<div><div data-x="text" data-role="body" style="font-size:26px;font-weight:700;color:{ink}">{rich(it.get("title", ""))}</div>'
                f'<div data-x="text" data-role="body" style="font-size:22px;color:{st.c["muted"]}">{rich(_short(it.get("text") or "", 10))}</div></div></div>'
            )
        towers.append(_embed("ellipse_podium", col, 820, 600, 136, "L2", False, w=600, h=136, tiers=3, color=acc))
    notes = []
    for k, lab in enumerate(("Now", "Gate", "Own")):
        notes.append(_embed("callout", 44, 180 + k * 220, 280, 110, "L3", False, text=lab, color="#FFFFFF", stroke=acc, font_px=22, uid=f"tl{k}"))
        notes.append(_embed("callout", 1584, 180 + k * 220, 280, 110, "L3", False, text=lab, color="#FFFFFF", stroke=acc, font_px=22, uid=f"tr{k}"))
    return bg + head + "".join(towers) + "".join(notes) + rib


# ================================================================ SET B: PITCH-LIGHT

def B_sky_banner_cover(s: dict, st, ctx: dict, idx: int) -> str:
    """P1 sky-banner-cover."""
    _bg_img(s, st, ctx, slot="cover", archetype="sky-banner-cover", fallback_art="sky-clouds", idx=idx)
    l0 = _embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False, base="#3E78BA")
    l1 = (_embed("bleeding_circle", 1180, -100, 900, 700, "L1", True,
                 cx=0.55, cy=0.28, r=380, color="#FFF4D6", a_in=0.55, a_out=0.0, ring=3, ring_alpha=0.35)
          + _embed("skyline", 0, 640, 1920, 200, "L1", False, color="#1E3557")
          + _embed("wave_band", 0, 760, 1920, 320, "L1", True,
                   layers=3, amp=34, periods=1.5, color="#FFFFFF", alpha0=0.50, alpha_step=-0.14, dy=26))
    brand = ctx.get("meta", {}).get("brand") or "NETIE.AI"
    facts = [f for f in (s.get("facts") or []) if isinstance(f, dict)][:3]
    pills = []
    xs = (108, 684, 1260)
    for k, f in enumerate(facts):
        pills.append(
            f'<div data-x="box" data-surface data-card data-visual="chip" data-layer="L2" class="glass-light" '
            f'style="position:absolute;left:{xs[k]}px;top:840px;width:552px;height:96px;padding:16px 20px;'
            f'display:flex;align-items:center;gap:16px">'
            f'{_icon_plate(f.get("icon", "map"), 56, st)}'
            f'<div data-x="text" data-role="body" style="font-size:26px;font-weight:700;color:#1E3557">{esc(f.get("label") or f.get("text", ""))}</div></div>'
        )
    sub = _short(s.get("subtitle") or "", 22)
    return (
        f'<div class="cv on-dark" data-bg="#3E78BA" data-layer="L0">{l0}{l1}'
        f'<div data-scrim style="position:absolute;left:0;top:140px;width:1600px;height:460px;background:linear-gradient(90deg,rgba(11,20,36,.78) 0%,rgba(11,20,36,.35) 70%,rgba(11,20,36,0) 100%)"></div>'
        f'<div data-layer="L4" style="position:absolute;left:108px;top:72px;width:1704px;display:flex;justify-content:space-between">'
        f'<span data-x="text" style="font-size:22px;font-weight:700;letter-spacing:.12em;color:#FFFFFF">{esc(brand)}</span></div>'
        f'<h1 data-x="text" data-role="title" class="cv-title" style="position:absolute;left:108px;top:220px;width:1416px;'
        f'font-family:var(--f-display);font-size:96px;font-weight:800;line-height:1.08;color:#FFFFFF;text-wrap:balance">{rich(s.get("title", ""))}</h1>'
        + (f'<div data-x="text" data-role="body" style="position:absolute;left:108px;top:520px;width:1128px;font-size:30px;color:#FFFFFF;line-height:1.4">{rich(sub)}</div>' if sub else "")
        + "".join(pills) + "</div>"
    )


def B_sky_banner_content_panel(s: dict, st, ctx: dict, idx: int) -> str:
    """P2 sky-banner-content-panel."""
    banner = (f'<div data-layer="L0" style="position:absolute;left:0;top:0;width:1920px;height:340px;background:#1E3557"></div>'
              + _embed("gradient_mesh", 0, 300, 1920, 780, "L0", False, base="#EEF4FB")
              + _embed("wave_band", 0, 300, 1920, 140, "L1", False, layers=2, amp=22, periods=1.4, color="#EEF4FB", alpha0=0.7, flip=True)
              + _embed("bleeding_circle", 1480, 720, 520, 420, "L1", True, cx=0.82, cy=0.78, r=210, color="#6FA2D8", a_in=0.45, a_out=0.0))
    items = _extract_items(s)[:3]
    cols = (148, 697, 1246)
    cards = []
    for k, it in enumerate(items):
        im = it.get("image") if isinstance(it.get("image"), dict) else _slot_img(st, ctx, "sky-banner-content-panel", ("ui-dms", "topology", "ui-agents")[k % 3], k)
        cards.append(
            f'<div data-card data-surface data-layer="L2" class="glass-panel" style="position:absolute;left:{cols[k]}px;top:360px;width:525px;height:560px;padding:24px;display:flex;flex-direction:column;gap:12px">'
            f'<div data-photo style="height:200px;border-radius:24px;overflow:hidden;flex:none">{B.framed_img(im, 477, 200, st, ctx, default_frame=im.get("frame"))}</div>'
            f'<div style="margin-top:-48px;align-self:flex-start">{_icon_plate(it.get("icon") or "layers", 96, st, overhang=True)}</div>'
            f'<div data-x="text" data-role="body" style="font-size:40px;font-weight:700;color:#1E3557;line-height:1.2">{rich(it.get("title", ""))}</div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:#334E73;line-height:1.45">{rich(_short(it.get("text") or "", 18))}</div></div>'
        )
    kick = s.get("kicker") or ""
    return (
        f'<div class="cv" style="background:#EEF4FB">{banner}{_pitch_ink(False)}'
        f'<div class="on-dark" data-layer="L4" style="position:absolute;left:108px;top:72px;width:1704px">'
        + (f'<div data-x="text" style="font-size:22px;font-weight:700;letter-spacing:.12em;color:#FFFFFF">{esc(kick)}</div>' if kick else "")
        + f'<h1 data-x="text" data-role="title" style="font-family:var(--f-display);font-size:72px;font-weight:800;color:#FFFFFF;line-height:1.12;margin-top:8px;text-wrap:balance">{rich(s.get("title", ""))}</h1></div>'
        + "".join(cards) + _pitch_foot(s, idx) + "</div>"
    )
def B_full_bleed_photo_gold_numbers(s: dict, st, ctx: dict, idx: int) -> str:
    """P3 full-bleed-photo-gold-numbers."""
    img = _bg_img(s, st, ctx, slot="kpi", archetype="full-bleed-photo-gold-numbers", fallback_art="horizon", idx=idx)
    kpi_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "kpis"), {})
    quote_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "quote"), None)
    kitems = [dict(x) for x in (kpi_blk.get("items") or []) if isinstance(x, dict)][:4]
    xs = (108, 540, 972, 1404)
    tiles = []
    for k, it in enumerate(kitems):
        val = f'{it.get("value", "")}{it.get("unit", "")}'
        tiles.append(
            f'<div data-visual="chip" data-surface data-text-plate data-scrim data-layer="L4" '
            f'style="position:absolute;left:{xs[k]}px;top:520px;width:384px;padding:20px 18px;border-radius:24px;background:#0B1424">'
            f'{_icon_plate(it.get("icon") or "trophy", 72, st)}'
            f'<div data-x="text" data-role="{"hero-num" if k == 0 else "body"}" data-kpi-num style="font-family:\'DE Num Cond\',var(--f-num);font-size:{160 if k == 0 else 96}px;font-weight:600;line-height:0.95;'
            f'color:#D7B977;font-variant-numeric:tabular-nums">{esc(val)}</div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:rgba(255,255,255,0.78);margin-top:8px">{esc(it.get("label", ""))}</div></div>'
        )
    quote = ""
    if quote_blk:
        quote = (f'<div data-surface data-text-plate data-scrim style="position:absolute;left:108px;top:360px;width:960px;padding:20px 24px;border-radius:24px;background:#0B1424">'
                 f'<div data-x="text" data-role="body" style="font-size:30px;color:rgba(255,255,255,.88);line-height:1.4">"{rich(quote_blk.get("text", ""))}"</div>'
                 f'<div data-x="text" data-role="source" class="source" style="font-size:18px;color:#D7B977;margin-top:8px">{esc(quote_blk.get("by", ""))}</div></div>')
    return (
        f'<div class="cv on-dark" style="background:#0B1424">{B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, cls="cv-bg")}'
        f'<div data-scrim style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(5,8,14,.55) 0%,rgba(5,8,14,.28) 48%,rgba(5,8,14,.70) 100%)"></div>'
        f'{_pitch_ink(True, skyline_y=None)}'
        f'{_embed("ridge_layers", 980, 180, 940, 520, "L1", False, far="#375787", near="#0B1424")}'
        f'{_embed("skyline", 0, 768, 1920, 248, "L1", False, color="#0E1C34")}'
        f'{_embed("sunburst", 1420, 36, 380, 380, "L1", True, size=380, color="#D7B977", alpha=0.18)}'
        f'{_embed("dot_grid", 0, 0, 1920, 760, "L1", False, step=8, r=2.6, color="#D7B977", alpha=0.42)}'
        f'<div data-scrim data-text-plate data-surface style="position:absolute;left:88px;top:72px;width:1744px;padding:20px 28px;'
        f'background:#0B1424;border-radius:24px">'
        f'<h1 data-x="text" data-role="title" data-over-media="1" style="font-family:var(--f-display);font-size:64px;font-weight:800;line-height:1.12;color:#D7B977">{rich(s.get("title", ""))}</h1></div>'
        f'{quote}{"".join(tiles)}{_pitch_foot(s, idx, dark=True)}</div>'
    )


def B_photo_grid_numbered_tiles(s: dict, st, ctx: dict, idx: int) -> str:
    """P4 sliced-numbered-tiles."""
    items = _extract_items(s)[:4]
    while len(items) < 4:
        items.append({"icon": "check-circle", "title": f"Step {len(items)+1}", "text": "Governed execution."})
    strips = _embed("photo_slices", 0, 0, 1920, 1080, "L0", False, k=4, skew=0.10, gap=10,
                    fallbacks=("#4986C8", "#375787", "#6FA2D8", "#1E3557"))
    tiles = []
    for k, it in enumerate(items):
        x = 108 + k * 432
        role = "hero-num" if k == 0 else "body"
        tiles.append(
            f'<div data-layer="L4" style="position:absolute;left:{x}px;top:500px;width:408px">'
            f'<div data-text-plate data-surface data-scrim style="display:inline-block;padding:4px 18px;border-radius:16px;background:#0B1424">'
            f'<div data-x="text" data-role="{role}" style="font-family:var(--f-num);font-size:{120 if k==0 else 64}px;font-weight:900;color:#FFFFFF;line-height:1">{k+1}</div></div>'
            f'<div data-card data-surface data-scrim data-text-plate data-layer="L2" style="margin-top:8px;padding:14px 18px;height:220px;overflow:hidden;background:#0B1424;border:1.5px solid rgba(255,255,255,.22);border-radius:24px">'
            f'<div style="display:flex;align-items:center;gap:12px">{_icon_plate(it.get("icon") or "layers", 72, st)}'
            f'<div data-x="text" data-role="body" style="font-size:30px;font-weight:700;color:#FFFFFF">{rich(it.get("title", ""))}</div></div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:rgba(255,255,255,.78);margin-top:8px;line-height:1.35">{rich(it.get("text") or "")}</div></div></div>'
        )
    return (
        f'<div class="cv on-dark">{strips}{_pitch_ink(True)}{_embed("swoosh_arc", -40, 700, 640, 400, "L1", True, color="#4986C8", a_in=0.4)}'
        f'<div data-scrim style="position:absolute;left:0;top:0;width:1920px;height:280px;background:linear-gradient(180deg,rgba(8,18,36,.72),rgba(8,18,36,0))"></div>'
        f'<div data-scrim data-text-plate data-surface style="position:absolute;left:88px;top:56px;width:1744px;padding:16px 24px;background:#0B1424;border-radius:20px">'
        f'<h1 data-x="text" data-role="title" class="on-dark" style="font-family:var(--f-display);font-size:64px;font-weight:800;color:#FFFFFF;line-height:1.12">{rich(s.get("title", ""))}</h1></div>'
        + "".join(tiles) + _pitch_foot(s, idx, dark=True) + "</div>"
    )


def B_glass_card_agenda(s: dict, st, ctx: dict, idx: int) -> str:
    """P5 glass-card-agenda."""
    l0 = (_embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False, base="#0B1424")
          + _embed("skyline", 0, 480, 1920, 600, "L1", False, color="#0E1C34"))
    items = _extract_items(s)[:4]
    if len(items) == 2 and s.get("subtitle"):
        items.append({"icon": "mail", "title": "Direct founder contact", "text": str(s["subtitle"])})
    n = max(len(items), 1)
    cw = (1704 - 24 * (n - 1)) / n
    cards = []
    for k, it in enumerate(items):
        x = 108 + k * (cw + 24)
        cards.append(
            f'<div data-card data-surface data-layer="L2" class="glass-dark" style="position:absolute;left:{x:.0f}px;top:380px;width:{cw:.0f}px;height:540px;padding:0;overflow:hidden;display:flex;flex-direction:column">'
            f'<div data-card-part style="height:72px;background:linear-gradient(90deg,#375787,#4986C8);display:flex;align-items:center;gap:12px;padding:0 24px">{_icon_plate(it.get("icon") or "rocket", 56, st)}'
            f'<div data-x="text" data-role="body" style="font-size:30px;font-weight:700;color:#FFFFFF">{rich(it.get("title", ""))}</div></div>'
            f'<div data-card-part style="padding:24px;flex:1;display:flex;flex-direction:column;gap:16px">'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:#E2ECF9;line-height:1.45">{rich(_short(it.get("text") or "", 16))}</div>'
            f'<div data-prim="mini_bars" data-tier="N">{SH.mini_bars(w=420, h=90, vals=(0.4, 0.6, 0.5, 0.8, 1.0), color="#D7B977")}</div>'
            f'</div></div>'
        )
    return (
        f'<div class="cv on-dark" style="background:#0B1424">{l0}{_embed("ridge_layers", 0, 400, 1920, 680, "L0", False, near="#0E1C34", far="#375787")}{_pitch_ink(True)}'
        f'<div style="position:absolute;inset:0;background:repeating-linear-gradient(115deg,rgba(255,255,255,.22) 0 4px,transparent 4px 10px);pointer-events:none"></div>'
        f'{_embed("bleeding_circle", 1500, 700, 520, 420, "L1", True, cx=0.88, cy=0.82, r=240, color="#4986C8", a_in=0.4)}'
        f'<div data-scrim data-text-plate style="position:absolute;left:88px;top:56px;width:1744px;padding:16px 24px;background:#0B1424;border-radius:20px">'
        f'<h1 data-x="text" data-role="title" style="font-family:var(--f-display);font-size:64px;font-weight:800;color:#FFFFFF;line-height:1.12">{rich(s.get("title", ""))}</h1></div>'
        + "".join(cards) + _pitch_foot(s, idx, dark=True) + "</div>"
    )
def B_circular_photo_crops(s: dict, st, ctx: dict, idx: int) -> str:
    """P6 circular-photo-crops."""
    l1 = (_embed("blob", 40, 200, 420, 420, "L1", False, size=420, seed=7, color="#DCE8F6", a_in=0.5)
          + _embed("bleeding_circle", -80, 500, 560, 560, "L1", True, cx=0.35, cy=0.65, r=280, color="#6FA2D8", a_in=0.35, a_out=0.0))
    circles_cfg = [( -40, 360, 560, "skyline"), (426, 292, 404, "horizon"), (662, 542, 303, "forest-canopy")]
    circles = []
    for k, (cx, cy, d, art_k) in enumerate(circles_cfg):
        im = _slot_img(st, ctx, "circular-photo-crops", art_k, k)
        circles.append(
            f'<div data-x="box" data-photo data-layer="L2" data-bleed="1" style="position:absolute;left:{cx}px;top:{cy}px;width:{d}px;height:{d}px;border-radius:50%;'
            f'background:#FFFFFF;padding:10px;box-shadow:var(--e4);overflow:hidden">'
            f'<div style="width:{d-20}px;height:{d-20}px;border-radius:50%;overflow:hidden">{B.img_tag(im, d-20, d-20, st, ctx)}</div></div>'
        )
    items = _extract_items(s)[:3]
    cards = []
    ys = (340, 530, 720)
    for k, it in enumerate(items):
        cards.append(
            f'<div data-card data-surface data-layer="L2" class="glass-panel" style="position:absolute;left:1116px;top:{ys[k]}px;width:696px;height:160px;padding:16px 24px;display:flex;align-items:center;gap:16px">'
            f'{_icon_plate(it.get("icon") or "check-circle", 72, st)}'
            f'<div><div data-x="text" data-role="body" style="font-size:30px;font-weight:700;color:#1E3557;line-height:1.2;white-space:nowrap">{rich(it.get("title", ""))}</div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:#334E73;line-height:1.3;white-space:nowrap">{rich(_short(it.get("text") or "", 6))}</div></div></div>'
        )
    return (
        f'<div class="cv" style="background:#EEF4FB">{_pitch_ink(False)}{l1}{"".join(circles)}'
        f'<h1 data-x="text" data-role="title" style="position:absolute;left:108px;top:72px;width:1704px;'
        f'font-family:var(--f-display);font-size:72px;font-weight:800;color:#1E3557;line-height:1.12">{rich(s.get("title", ""))}</h1>'
        + "".join(cards) + _pitch_foot(s, idx) + "</div>"
    )


def B_sliced_photo_strips(s: dict, st, ctx: dict, idx: int) -> str:
    """P7 sliced-photo-strips: 3 caption strips, numerals 160 px."""
    items = _extract_items(s)[:3]
    while len(items) < 3:
        items.append({"icon": "layers", "title": f"Track {len(items)+1}", "text": "Governed run."})
    strips = _embed("photo_slices", 0, 0, 1920, 1080, "L0", False, k=3, skew=0.10, gap=12,
                    fallbacks=("#1E3557", "#4986C8", "#D7B977"))
    tiles = []
    for k, it in enumerate(items):
        x = 108 + k * 576
        tiles.append(
            f'<div data-layer="L4" style="position:absolute;left:{x}px;top:520px;width:528px">'
            f'<div data-x="text" data-role="{"hero-num" if k == 0 else "body"}" style="font-family:var(--f-num);'
            f'font-size:160px;font-weight:900;color:rgba(255,255,255,.94);line-height:0.9">{k+1}</div>'
            f'<div class="glass-dark" data-card data-surface data-layer="L2" style="margin-top:8px;padding:20px 24px">'
            f'<div style="display:flex;align-items:center;gap:12px">{_icon_plate(it.get("icon") or "layers", 72, st)}'
            f'<div data-x="text" data-role="body" style="font-size:40px;font-weight:700;color:#FFFFFF">{rich(it.get("title", ""))}</div></div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:rgba(255,255,255,.78);margin-top:8px">'
            f'{rich(_short(it.get("text") or "", 12))}</div></div></div>'
        )
    return (
        f'<div class="cv on-dark">{strips}{_pitch_ink(True)}'
        f'{_embed("swoosh_arc", -60, 680, 720, 420, "L1", True, color="#4986C8", a_in=0.38)}'
        f'<div data-scrim style="position:absolute;left:0;top:0;width:1920px;height:280px;'
        f'background:linear-gradient(180deg,rgba(8,18,36,.78),rgba(8,18,36,0))"></div>'
        f'<h1 data-x="text" data-role="title" data-over-media="1" style="position:absolute;left:108px;top:72px;width:1704px;'
        f'font-family:var(--f-display);font-size:72px;font-weight:800;color:#FFFFFF">{rich(s.get("title", ""))}</h1>'
        + "".join(tiles) + _pitch_foot(s, idx, dark=True) + "</div>"
    )


def B_wavy_photo_mask(s: dict, st, ctx: dict, idx: int) -> str:
    """P8 wavy-photo-mask."""
    items = _extract_items(s)[:3]
    tiles = []
    xs = (108, 684, 1260)
    for k, it in enumerate(items or [{"title": "Proof", "text": "Governed runs.", "icon": "trophy"}] * 3):
        if k > 2:
            break
        viz = (
            SH.embed("mini_bars", w=504, h=72, layer="L3", vals=(0.4, 0.6, 0.5, 0.8, 1.0), color="#4986C8", hi=k)
            if k != 1 else
            SH.embed("sparkline", w=504, h=72, layer="L3", vals=(3, 5, 4, 7, 6, 9, 12), color="#375787")
        )
        tiles.append(
            f'<div data-card data-surface data-layer="L2" data-elev="e3" style="position:absolute;left:{xs[k]}px;top:540px;width:552px;height:280px;'
            f'background:#FFFFFF;border-radius:24px;box-shadow:var(--e3);display:flex;flex-direction:column">'
            f'<div style="height:10px;background:linear-gradient(90deg,#375787,#D7B977)"></div>'
            f'<div style="padding:16px 24px 20px;display:flex;flex-direction:column;gap:10px;flex:1">'
            f'<div style="display:flex;align-items:center;gap:16px">{_icon_plate(it.get("icon") or "layers", 72, st)}'
            f'<div data-x="text" data-role="body" style="font-size:40px;font-weight:700;color:#1E3557;line-height:1.15">{rich(it.get("title", ""))}</div></div>'
            f'<div data-x="text" data-role="body" style="font-size:30px;color:#334E73">{rich(_short(it.get("text") or "", 10))}</div>'
            f'{viz}{SH.embed("progress_pill", w=504, h=18, layer="L3", value=0.55 + k * 0.12, color="#D7B977")}'
            f'</div></div>'
        )
    return (
        f'<div class="cv" style="background:#EEF4FB">'
        f'{_embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False, base="#EEF4FB")}'
        f'{_pitch_ink(False)}'
        f'{_embed("photo_wavy", 0, 0, 1920, 640, "L0", False, amp=36, periods=1.3, fallback="#375787")}'
        f'{_embed("photo_slices", 0, 0, 1920, 560, "L0", False, k=4, skew=0.12, gap=8, fallbacks=("#1E3557", "#4986C8", "#D7B977", "#0E1C34"))}'
        f'{_embed("ridge_layers", 0, 220, 1920, 400, "L1", False, far="#C9DCF2", near="#1E3557")}'
        f'{_embed("wave_band", 0, 480, 1920, 220, "L1", True, layers=3, amp=36, periods=1.3, color="#EEF4FB", alpha0=1.0, alpha_step=-0.22)}'
        f'{_embed("swoosh_arc", 900, -40, 1100, 520, "L1", True, color="#D7B977", a_in=0.45)}'
        f'<div data-scrim style="position:absolute;left:0;top:0;width:960px;height:520px;background:linear-gradient(90deg,rgba(5,8,14,.88),rgba(5,8,14,0))"></div>'
        f'<div data-scrim data-text-plate style="position:absolute;left:72px;top:180px;width:1680px;height:220px;'
        f'background:linear-gradient(90deg,rgba(5,8,14,.88),rgba(5,8,14,.55) 70%,rgba(5,8,14,0));border-radius:24px"></div>'
        f'<h1 class="on-dark" data-x="text" data-role="title" data-over-media="1" style="position:absolute;left:108px;top:200px;width:1560px;'
        f'font-family:var(--f-display);font-size:72px;font-weight:800;color:#FFFFFF">{rich(s.get("title", ""))}</h1>'
        + "".join(tiles[:3])
        + _embed("chevron_flow", 108, 880, 1704, 84, "L2", False, steps=("Map", "Build", "Prove", "Run"),
                 colors=("#375787", "#4986C8", "#6FA2D8", "#D7B977"), ink="#fff", font="Inter", font_px=26)
        + _pitch_foot(s, idx) + "</div>"
    )


def B_angled_photo_cards(s: dict, st, ctx: dict, idx: int) -> str:
    """P9 angled-photo-cards-callouts."""
    items = _extract_items(s)[:3]
    while len(items) < 3:
        items.append({"icon": "layers", "title": "Proof", "text": "Governed run."})
    arts = ("skyline", "horizon", "forest-canopy")
    cards, calls = [], []
    centres = ((480, 520), (960, 480), (1440, 520))
    rots = (-4, 0, 4)
    for k, it in enumerate(items):
        cx, cy = centres[k]
        im = it.get("image") if isinstance(it.get("image"), dict) else _slot_img(st, ctx, "angled-photo-cards-callouts", arts[k], k)
        cards.append(
            f'<div data-photo data-layer="L2" data-elev="e4" style="position:absolute;left:{cx-240}px;top:{cy-160}px;'
            f'width:480px;height:320px;border-radius:24px;background:#FFFFFF;padding:8px;box-shadow:var(--e4);'
            f'transform:rotate({rots[k]}deg)">{B.framed_img(im, 464, 304, st, ctx)}</div>'
        )
        calls.append(
            _embed("callout", cx - 80, cy + 180, 300, 120, "L3", False, text=_short(it.get("title") or "", 4),
                   ink="#1E3557", color="#FFFFFF", stroke="#4986C8", font_px=24)
        )
    return (
        f'<div class="cv" style="background:#EEF4FB">{_embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False, base="#EEF4FB")}'
        f'{_pitch_ink(False)}{_embed("wave_band", 0, 860, 1920, 240, "L1", True, layers=2, color="#FFFFFF", alpha0=0.7)}'
        f'<h1 data-x="text" data-role="title" style="position:absolute;left:108px;top:72px;width:1704px;'
        f'font-family:var(--f-display);font-size:72px;font-weight:800;color:#1E3557">{rich(s.get("title", ""))}</h1>'
        + "".join(cards) + "".join(calls)
        + _embed("curved_connector", 480, 780, 900, 140, "L1", False, color="#4986C8")
        + _embed("curly_brace", 1760, 360, 48, 280, "L2", False, color="#4986C8")
        + _pitch_foot(s, idx) + "</div>"
    )


def B_section_divider(s: dict, st, ctx: dict, idx: int) -> str:
    """P10 section divider."""
    return (
        f'<div class="cv" style="background:var(--hero-sky)">{_embed("gradient_mesh", 0, 0, 1920, 1080, "L0", False)}'
        f'{_embed("wave_band", 0, 760, 1920, 320, "L1", True, layers=2, color="#FFFFFF", alpha0=0.5)}'
        f'<div data-ghost data-ordinal data-x="text" style="position:absolute;right:-40px;top:200px;font-size:320px;font-weight:900;color:rgba(30,53,87,.10)">{idx+1:02d}</div>'
        f'<h1 data-x="text" data-role="title" style="position:absolute;left:108px;top:360px;width:1416px;'
        f'font-family:var(--f-display);font-size:72px;font-weight:800;color:#1E3557">{rich(s.get("title", ""))}</h1>'
        f'{_embed("chevron_flow", 108, 840, 1704, 96, "L2", False, steps=("Now", "Pilot", "Scale"), colors=("#375787","#4986C8","#D7B977"))}'
        f'{_pitch_foot(s, idx)}</div>'
    )


RENDERERS = {
    "strategy-house": A_strategy_house,
    "3d-podium-platform-stack": A_podium_stack,
    "four-column-pillars": A_four_column_pillars,
    "central-hub-radial": A_central_hub_radial,
    "kpi-tile-band-rings": A_kpi_tile_band_rings,
    "path-roadmap-numbered-stations": A_path_roadmap,
    "vs-comparison": A_vs_comparison,
    "twin-tower": A_twin_tower,
    "sky-banner-cover": B_sky_banner_cover,
    "sky-banner-content-panel": B_sky_banner_content_panel,
    "full-bleed-photo-gold-numbers": B_full_bleed_photo_gold_numbers,
    "photo-grid-numbered-tiles": B_photo_grid_numbered_tiles,
    "glass-card-agenda": B_glass_card_agenda,
    "circular-photo-crops": B_circular_photo_crops,
    "sliced-photo-strips": B_sliced_photo_strips,
    "wavy-photo-mask": B_wavy_photo_mask,
    "angled-photo-cards-callouts": B_angled_photo_cards,
    "section-divider": B_section_divider,
}

def render_slide(layout: str, s: dict, st, ctx: dict, idx: int) -> str:
    return RENDERERS[layout](s, st, ctx, idx)
