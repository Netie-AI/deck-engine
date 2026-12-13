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
)

ALL_ARCHETYPES = SET_A + SET_B


def _short(txt: str, max_words: int = 12) -> str:
    s = plain(str(txt or "")).strip()
    if not s:
        return ""
    words = s.split()
    if len(words) <= max_words:
        return s
    return " ".join(words[:max_words]).rstrip(",;:") + "."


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
    grid_c = mix(paper, acc, 0.25)
    glow_c = mix(paper, acc, 0.16)
    lines = [
        f'<svg data-x="pic" class="bg-tex" width="{SLIDE_W}" height="{SLIDE_H}" viewBox="0 0 {SLIDE_W} {SLIDE_H}" '
        f'style="position:absolute;left:0;top:0" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><radialGradient id="dg1" cx="0.88" cy="0.14" r="0.65">'
        f'<stop offset="0" stop-color="{glow_c}"/><stop offset="1" stop-color="{paper}"/></radialGradient>'
        f'<radialGradient id="dg2" cx="0.10" cy="0.88" r="0.55">'
        f'<stop offset="0" stop-color="{glow_c}" stop-opacity=".85"/><stop offset="1" stop-color="{paper}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dgrid" width="20" height="20" patternUnits="userSpaceOnUse">'
        f'<path d="M 20 0 L 0 0 0 20" fill="none" stroke="{grid_c}" stroke-width="1.2"/>'
        f'<circle cx="10" cy="10" r="1.5" fill="{grid_c}"/></pattern></defs>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dg1)"/>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dg2)"/>',
        f'<rect width="{SLIDE_W}" height="{SLIDE_H}" fill="url(#dgrid)"/>',
        "</svg>",
    ]
    return "".join(lines)


def _dense_header(s: dict, st, idx: int) -> tuple[str, float]:
    """90px Set A dense header strip: red category badge, bold action title, subtitle, and numbered chapter pills."""
    m = 36
    acc, acc2, ink, muted, soft = st.c["accent"], st.c["accent2"], st.c["ink"], st.c["muted"], st.c["accent_soft"]
    kick = s.get("kicker") or f"0{idx + 1}"
    sub = s.get("subtitle") or s.get("message") or ""
    pill_txt = esc(kick[:24])
    badges = "".join(
        f'<span data-x="box" data-visual="badge" style="padding:4px 12px;border-radius:999px;font-family:var(--f-num);'
        f'font-size:14px;font-weight:700;background:{acc if k == idx % 4 else soft};'
        f'color:{"#FFFFFF" if k == idx % 4 else acc};border:1px solid {acc}"'
        f' data-bg="{acc if k == idx % 4 else soft}">0{k + 1}</span>'
        for k in range(4)
    )
    html = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:22px;width:{SLIDE_W - 2 * m}px;height:86px;'
        f'background:#FFFFFF;border:1px solid {st.c["card_line"]};border-left:8px solid {acc};border-radius:10px;'
        f'box-shadow:0 4px 12px rgba(134,36,28,.08);padding:10px 22px;display:flex;align-items:center;gap:18px">'
        f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="flex:none;padding:6px 14px;border-radius:6px;'
        f'background:{acc};color:#FFFFFF;font-family:var(--f-num);font-size:15px;font-weight:700;letter-spacing:.06em">{pill_txt}</span>'
        f'<div style="flex:1;min-width:0">'
        f'<div data-x="text" class="hd-title" style="font-size:32px;line-height:1.18;color:{ink};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{rich(s.get("title", ""))}</div>'
        + (f'<div data-x="text" style="font-size:15px;color:{muted};margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{rich(sub)}</div>' if sub else "")
        + f'</div><div style="flex:none;display:flex;gap:6px;align-items:center">{badges}</div></div>'
    )
    return html, 120.0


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
        f'<span data-x="text" style="flex:none;font-size:14px;color:rgba(255,255,255,.88);margin-left:auto;padding-left:18px">'
        f'{esc(src[:72])}  |  {idx + 1:02d}</span>'
    )
    return (
        f'<div data-x="box" data-bg="{acc}" style="position:absolute;left:{m}px;top:{SLIDE_H - 68}px;width:{SLIDE_W - 2 * m}px;height:46px;'
        f'background:linear-gradient(90deg, {acc2} 0%, {acc} 65%, {acc2} 100%);border-radius:8px;padding:0 20px;'
        f'display:flex;align-items:center;gap:14px;color:#FFFFFF">'
        f'<span data-x="box" data-visual="badge" data-bg="#FFFFFF" style="flex:none;padding:3px 10px;border-radius:4px;'
        f'background:#FFFFFF;color:{acc2};font-size:14px;font-weight:800">TAKEAWAY</span>'
        f'<div data-x="text" style="font-size:16px;font-weight:700;color:#FFFFFF;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;min-width:0">{rich(conc)}</div>'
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
            f'{_circle_icon(ico, min(48, h - 18), acc if k % 2 == 0 else acc2, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:6px">'
            f'<span data-x="text" style="font-size:14px;font-weight:700;color:{muted}">{esc(label)}</span>'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:1px 8px;border-radius:4px;background:{soft};color:{acc2};font-family:var(--f-num);font-size:14px;font-weight:800">0{k + 1}</span></div>'
            f'<div data-x="text" style="font-size:17px;font-weight:800;color:{ink};margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(val)}</div></div></div>'
        )
    return "".join(out)


def _circle_icon(name: str, px: float, bg: str, st, glyph: str = "#FFFFFF") -> str:
    iset = getattr(st, "icon_set", "lucide")
    pitch = getattr(st, "craft", None) == "pitch" or st.pack.get("name") == "pitch-light"
    if pitch:
        stroke = 2.0 if px <= 56 else 1.75
        fill = "linear-gradient(145deg,#6FA2D8 0%,#375787 55%,#1E3557 100%)"
        return (
            f'<span data-x="box" data-visual="badge" class="pitch-plate" style="flex:none;width:{px:.0f}px;height:{px:.0f}px;'
            f'border-radius:28%;background:{fill};display:inline-flex;align-items:center;justify-content:center;'
            f'box-shadow:var(--e2,2px 4px 4px rgba(15,39,71,.12));'
            f'">{icons.svg(name or "layers", px * 0.52, glyph, stroke, icon_set=iset)}</span>'
        )
    return (
        f'<span data-x="box" class="ico-tile ico-badge" style="flex:none;width:{px:.0f}px;height:{px:.0f}px;'
        f'border-radius:50%;background:{bg};display:inline-flex;align-items:center;justify-content:center;'
        f'box-shadow:0 3px 8px rgba(0,0,0,.16)">{icons.svg(name or "layers", px * 0.58, glyph, 2.1, icon_set=iset)}</span>'
    )


PL_M, PL_G = 108, 24


def _l1_pic(svg: str, bleed: bool = False) -> str:
    flag = ' data-bleed="1"' if bleed else ""
    return f'<div data-layer="L1" style="position:absolute;inset:0;pointer-events:none;z-index:0"{flag}>{svg}</div>'


def _abs_shape(svg: str, left: float, top: float, w: float, h: float, bleed: bool = False) -> str:
    pic = svg.replace("<svg", '<svg data-x="pic"', 1)
    inner = f'<div style="position:absolute;left:{left}px;top:{top}px;width:{w}px;height:{h}px;overflow:visible;opacity:.42">{pic}</div>'
    return _l1_pic(inner, bleed=bleed)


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
    pts = [str(p) for p in (it.get("points") or it.get("items") or []) if p]
    if it.get("text"):
        clauses = [c.strip() for c in str(it["text"]).replace(";", ".").split(".") if c.strip()]
        for c in clauses:
            if len(pts) < fallback_count:
                pts.insert(0, _short(c, 9))
    if it.get("tags"):
        for tg in it["tags"]:
            if len(pts) < fallback_count:
                pts.append(str(tg))
    if it.get("owner") or it.get("date"):
        meta = " - ".join(x for x in (it.get("owner"), it.get("date")) if x)
        if meta:
            pts.append(meta)
    return pts[:4] or [_short(it.get("title") or it.get("label") or "Verified step", 6)]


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
        f'{rich(s.get("title", ""))}</div>'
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
            f'<span data-x="text" style="font-size:16px;font-weight:600;color:{ink};line-height:1.3">{rich(ch)}</span></div>'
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
            f'<span data-x="box" data-visual="badge" data-bg="{acc2}" style="padding:2px 9px;border-radius:4px;background:{acc2};color:#FFFFFF;font-family:var(--f-num);font-size:14px;font-weight:700">0{k + 1}</span>'
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 9px;border-radius:4px;background:{soft};color:{acc2};font-size:14px;font-weight:700">{tag_txt}</span>'
            f'</div>'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink};margin-top:6px;line-height:1.2">{rich(title)}</div>'
            f'</div></div>'
            f'<div data-fit style="flex:1;display:flex;flex-direction:column;justify-content:space-around;gap:8px;min-height:0">{chip_els}</div></div>'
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
            f'<span data-x="text" style="font-size:15px;font-weight:700;color:{ink};white-space:nowrap">{esc(rc)}</span></div>'
            for rc in r_chips
        )
        slab_html.append(
            f'<div data-x="box" data-bg="{soft}" style="position:absolute;left:{m}px;top:{sy:.0f}px;width:{W}px;height:{sh:.0f}px;'
            f'background:{soft};border:1.5px solid {st.c["card_line"]};border-radius:10px;padding:0 14px 0 0;display:flex;align-items:center;gap:14px">'
            f'<div data-x="box" data-bg="{acc2 if r_i else acc}" style="width:220px;height:100%;background:{acc2 if r_i else acc};'
            f'border-radius:8px 0 0 8px;display:flex;align-items:center;justify-content:center;gap:10px;color:#FFFFFF;flex:none">'
            f'{icons.svg(r_ico, 26, "#FFFFFF", 2.0, icon_set=st.icon_set)}'
            f'<span data-x="text" style="font-size:16px;font-weight:800;color:#FFFFFF">{esc(r_lab)}</span></div>'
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
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink, muted = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"], st.c["muted"]

    items = _extract_items(s)[:4]
    np = max(len(items), 1)
    band_h = 90
    dais_h = 136
    H_main = H - band_h - gap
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
        f'background:{acc2};color:#FFFFFF;font-size:15px;font-weight:700;border:1.5px solid #F8D77B">{esc(lb)}</span>'
        for lb in ("Read-Only SQL", "Ontology Graph", "Human Sign-Off", "Cell-Traced Output")
    )
    dais_strip = (
        f'<div style="position:absolute;left:{m + 100}px;top:{dy + dais_h * 0.54:.0f}px;width:{W - 200}px;height:40px;'
        f'display:flex;align-items:center;justify-content:space-around">{dais_badges}</div>'
    )
    bot_band = _dense_summary_band(y0 + H_main + gap, band_h, st, [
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
            f'background:{soft};border-left:4px solid {acc};font-size:15px;font-weight:600;color:{ink}">'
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
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 10px;border-radius:999px;background:{soft};color:{acc2};font-size:14px;font-weight:800">{badge_txt}</span>'
            f'<div data-x="text" style="font-size:22px;font-weight:800;color:{ink};margin-top:3px">{rich(title)}</div>'
            f'</div></div>'
            f'<div style="height:{pic_h:.0f}px;flex:none">{B.framed_img(im_spec, cw - 36, pic_h, st, ctx, default_frame="browser")}</div>'
            f'<div data-fit style="flex:1;display:flex;flex-direction:column;justify-content:space-around;gap:6px;min-height:0">{chip_els}</div></div>'
        )
    return bg_svg + head + dais_svg + dais_strip + "".join(cols_html) + bot_band + rib


def A_four_column_pillars(s: dict, st, ctx: dict, idx: int) -> str:
    """four-column-pillars: 4 chevron-headed pillars + circle icons + progress rings + 12 chips + inter-column arrows."""
    bg_svg = _dense_canvas_svg(st)
    head, y0 = _dense_header(s, st, idx)
    rib = _dense_ribbon(s, st, idx)
    m = 36
    W = SLIDE_W - 2 * m
    H = (SLIDE_H - 68 - 12) - y0
    acc, acc2, soft, ink = st.c["accent"], st.c["accent2"], st.c["accent_soft"], st.c["ink"]

    items = _extract_items(s)[:4]
    while len(items) < 4:
        items.append({"icon": "check-circle", "title": f"Stage 0{len(items) + 1}", "text": "Verified step."})
    band_h = 88
    H_pil = H - band_h - 14
    gx = 28
    cw = (W - gx * 3) / 4
    ico_cycle = ("users", "network", "database-search", "robot")
    out = []
    for k, it in enumerate(items):
        x = m + k * (cw + gx)
        ico = it.get("icon") or ico_cycle[k % 4]
        title = it.get("title") or f"Stage 0{k + 1}"
        chips = _chips_of(it, 3)
        while len(chips) < 3:
            chips.append(f"Gate 0{k + 1} verified")
        frac = (k + 1) / 4
        circ = 2 * math.pi * 24
        ring_svg = (
            f'<svg data-x="pic" width="60" height="60" viewBox="0 0 60 60" xmlns="http://www.w3.org/2000/svg">'
            f'<circle cx="30" cy="30" r="24" fill="none" stroke="{soft}" stroke-width="6"/>'
            f'<circle cx="30" cy="30" r="24" fill="none" stroke="{acc}" stroke-width="6" stroke-linecap="round" '
            f'stroke-dasharray="{circ * frac:.1f} {circ:.1f}" transform="rotate(-90 30 30)"/></svg>'
        )
        chip_els = "".join(
            f'<div data-x="box" data-visual="chip" data-bg="{soft if ci % 2 == 0 else "#FFFFFF"}" '
            f'style="padding:10px 14px;border-radius:8px;background:{soft if ci % 2 == 0 else "#FFFFFF"};'
            f'border:1px solid {st.c["card_line"]};border-left:5px solid {acc if ci == 0 else acc2};'
            f'display:flex;align-items:flex-start;gap:10px">'
            f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="flex:none;width:24px;height:24px;border-radius:50%;'
            f'background:{acc};color:#FFFFFF;font-family:var(--f-num);font-size:14px;font-weight:700;'
            f'display:inline-flex;align-items:center;justify-content:center">{ci + 1}</span>'
            f'<span data-x="text" style="font-size:15px;font-weight:600;color:{ink};line-height:1.3">{rich(ch)}</span></div>'
            for ci, ch in enumerate(chips[:3])
        )
        out.append(
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{x:.0f}px;top:{y0:.0f}px;width:{cw:.0f}px;height:{H_pil:.0f}px;'
            f'background:rgba(255,255,255,0.74);border:2px solid {st.c["card_line"]};border-radius:12px;overflow:hidden;'
            f'box-shadow:0 6px 16px rgba(134,36,28,.08);display:flex;flex-direction:column">'
            f'<div data-x="box" data-bg="{acc if k == 3 else acc2}" style="height:64px;background:{acc if k == 3 else acc2};'
            f'padding:0 18px;display:flex;align-items:center;justify-content:space-between;color:#FFFFFF;flex:none">'
            f'<span data-x="text" style="font-family:var(--f-num);font-size:22px;font-weight:800;color:#F8D77B">STEP 0{k + 1}</span>'
            f'<span data-x="box" data-visual="badge" data-bg="#FFFFFF" style="padding:3px 10px;border-radius:999px;background:#FFFFFF;color:{acc2};font-size:14px;font-weight:800">'
            f'{esc((it.get("tags") or [f"Phase {k + 1}"])[0])}</span></div>'
            f'<div style="padding:14px 16px 8px;display:flex;align-items:center;gap:12px;border-bottom:1px dashed {st.c["card_line"]}">'
            f'{_circle_icon(ico, 64, acc, st)}'
            f'<div data-x="text" style="flex:1;font-size:20px;font-weight:800;color:{ink};line-height:1.2">{rich(title)}</div>'
            f'{ring_svg}</div>'
            f'<div data-fit style="flex:1;padding:12px 14px;display:flex;flex-direction:column;justify-content:space-around;gap:8px;min-height:0">{chip_els}</div></div>'
        )
        if k < 3:
            ax = x + cw + 2
            ay = y0 + H_pil * 0.46
            out.append(
                f'<div data-x="box" data-visual="badge" data-bg="{acc}" style="position:absolute;left:{ax:.0f}px;top:{ay:.0f}px;'
                f'width:24px;height:48px;border-radius:6px;background:{acc};display:flex;align-items:center;justify-content:center">'
                f'{icons.svg("arrow-right", 18, "#FFFFFF", 2.4, icon_set=st.icon_set)}</div>'
            )
    bot_band = _dense_summary_band(y0 + H_pil + 14, band_h, st, [
        ("handshake", "Embedded Engineers", "Forward-deployed beside teams"),
        ("database", "Read-Only Data", "Verified SQL over company tables"),
        ("shield-check", "Approval Gate", "Person signs off outbound actions"),
        ("key", "Full Handover", "Code, checks & runbooks owned"),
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
    H_top = H - band_h - gap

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
        f'<span data-x="box" data-visual="badge" data-bg="{hero_red}" style="padding:4px 12px;border-radius:6px;background:{hero_red};color:#FFFFFF;font-size:14px;font-weight:800">HEADLINE KPI</span>'
        f'{_circle_icon(hero.get("icon", "coin"), 44, acc, st)}</div>'
        f'<div style="width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px">'
        f'<span data-x="box" data-bg="{soft}" style="padding:8px 10px;border-radius:8px;background:{soft};border:1px solid {st.c["card_line"]};font-size:14px;font-weight:700;color:{acc2}">VERIFIED</span>'
        f'<div style="position:relative;width:210px;height:210px;display:flex;align-items:center;justify-content:center;flex:none">'
        f'{ring_svg.replace("224", "210")}'
        f'<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center">'
        f'<div data-x="text" style="font-family:var(--f-num);font-size:54px;font-weight:800;color:{hero_red};line-height:1">{esc(hval)}</div>'
        f'<div data-x="text" style="font-size:14px;font-weight:700;color:{muted};margin-top:4px">{esc(hero.get("label", ""))}</div></div></div>'
        f'<span data-x="box" data-bg="{soft}" style="padding:8px 10px;border-radius:8px;background:{soft};border:1px solid {st.c["card_line"]};font-size:14px;font-weight:700;color:{acc2}">TRACED</span></div>'
        f'<div style="width:100%;display:grid;grid-template-columns:1fr 1fr;gap:8px">'
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:8px 10px;border-radius:6px;background:{soft};border-left:4px solid {hero_red}">'
        f'<div data-x="text" style="font-size:14px;font-weight:700;color:{ink}">{esc(_short(hero.get("foot") or hero.get("label") or "", 5))}</div></div>'
        f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:8px 10px;border-radius:6px;background:{soft};border-left:4px solid #D8A44A">'
        f'<div data-x="text" style="font-size:14px;font-weight:700;color:{ink}">Published netie.ai</div></div></div></div>'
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
            f'<span data-x="box" data-visual="badge" data-bg="{acc2}" style="padding:2px 8px;border-radius:4px;background:{acc2};color:#FFFFFF;font-family:var(--f-num);font-size:14px;font-weight:800">KR0{k + 1}</span>'
            f'<span data-x="text" style="font-size:15px;font-weight:700;color:{muted}">{esc(p.get("label", ""))}</span></div>'
            f'<div data-x="text" style="font-family:var(--f-num);font-size:44px;font-weight:800;color:{hero_red};line-height:1.06;margin-top:2px">{esc(pval)}</div>'
            f'<div data-x="box" style="width:100%;height:6px;border-radius:3px;background:#EAD8D6;margin-top:4px"><div data-x="box" style="width:{int((0.88 - k * 0.12) * 100)}%;height:6px;border-radius:3px;background:{acc}"></div></div>'
            f'<div data-x="text" style="font-size:14px;color:{ink};margin-top:3px">{rich(p.get("foot") or "")}</div></div>'
            f'{sm_ring}</div>'
        )

    # Right Zone: Quote + Mini Bar Cluster + Verification Chips
    rx = cx + cw + gap
    q_txt = quote_blk.get("text", "") if quote_blk else (s.get("message") or "Stable, trusted runs by AI agents.")
    q_by = quote_blk.get("by", "") if quote_blk else (s.get("source") or "")
    bar_rows = "".join(
        f'<div style="display:flex;align-items:center;gap:8px">'
        f'<span data-x="text" style="width:92px;font-size:14px;font-weight:700;color:{muted};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(p.get("label", "")[:12])}</span>'
        f'<div data-x="box" style="flex:1;height:14px;border-radius:7px;background:#EAD8D6">'
        f'<div data-x="box" style="width:{int((0.92 - bi * 0.22) * 100)}%;height:14px;border-radius:7px;background:{acc if bi == 0 else acc2}"></div></div>'
        f'<span data-x="text" style="width:48px;text-align:right;font-family:var(--f-num);font-size:15px;font-weight:800;color:{hero_red}">{esc(str(p.get("value", "")))}</span></div>'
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
        f'<div style="min-width:0"><div data-x="text" style="font-size:15px;font-weight:800;color:{ink}">{esc(vt)}</div>'
        f'<div data-x="text" style="font-size:14px;color:{muted}">{esc(vd)}</div></div></div>'
        for vi, vt, vd in v_chips
    )
    right_html = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{rx:.0f}px;top:{y0:.0f}px;width:{rw:.0f}px;height:{H_top:.0f}px;'
        f'background:#FFFFFF;border:2px solid {st.c["card_line"]};border-radius:12px;overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="{acc}" style="height:46px;background:{acc};padding:0 16px;display:flex;align-items:center;gap:10px;color:#FFFFFF;flex:none">'
        f'{icons.svg("star", 22, "#F8D77B", 2.2, icon_set=st.icon_set)}'
        f'<span data-x="text" style="font-size:16px;font-weight:800;color:#FFFFFF">PROGRAMME EVIDENCE</span></div>'
        f'<div style="padding:12px 16px;flex:1;display:flex;flex-direction:column;justify-content:space-between;gap:8px;min-height:0">'
        f'<div data-x="box" data-bg="{soft}" style="padding:12px 14px;border-radius:10px;background:{soft};border-left:5px solid {acc}">'
        f'<div data-x="text" style="font-size:16px;font-weight:700;color:{ink};line-height:1.35">"{rich(q_txt)}"</div>'
        + (f'<div data-x="text" style="font-size:14px;font-weight:600;color:{muted};margin-top:4px">{esc(q_by)}</div>' if q_by else "")
        + f'</div>'
        f'<div data-x="box" data-bg="#FFFFFF" style="padding:10px 12px;border-radius:8px;background:#FFFFFF;border:1px solid {st.c["card_line"]};display:flex;flex-direction:column;gap:8px">{bar_rows}</div>'
        f'<div style="display:flex;flex-direction:column;gap:8px">{vc_html}</div></div></div>'
    )
    bot_band = _dense_summary_band(y0 + H_top + gap, band_h, st, [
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
    H_vs = H - band_h - 14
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
            f'<span data-x="box" data-bg="#E4E4E7" style="padding:3px 10px;border-radius:4px;background:#E4E4E7;color:#3F3F46;font-size:14px;font-weight:700">{esc(_short(pc, 6))}</span>'
            for pc in pts_l[:2]
        )
        left_rows.append(
            f'<div data-x="box" data-visual="chip" data-bg="#F4F4F5" style="flex:1;padding:14px 18px;border-radius:10px;'
            f'background:rgba(244,244,245,0.72);border:1.5px solid #D4D4D8;border-left:5px solid #52525B;display:flex;align-items:center;gap:14px">'
            f'<span data-x="box" data-visual="badge" data-bg="#52525B" style="flex:none;width:40px;height:40px;border-radius:50%;'
            f'background:#52525B;color:#FFFFFF;font-family:var(--f-num);font-size:17px;font-weight:800;'
            f'display:inline-flex;align-items:center;justify-content:center">0{k + 1}</span>'
            f'{_circle_icon(ico, 58, "#71717A", st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:#27272A">{rich(t_left)}</div>'
            f'<div data-x="text" style="font-size:15px;color:#52525B;margin-top:4px;line-height:1.35">{rich(d_left)}</div>'
            f'<div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap">{chips_l}</div></div></div>'
        )
        f_ico, f_title, f_desc = fixes[k % len(fixes)]
        right_rows.append(
            f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="flex:1;padding:14px 18px;border-radius:10px;'
            f'background:rgba(255,255,255,0.72);border:1.5px solid {st.c["card_line"]};border-left:5px solid {acc};display:flex;align-items:center;gap:14px">'
            f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="flex:none;width:40px;height:40px;border-radius:50%;'
            f'background:{acc};color:#FFFFFF;font-family:var(--f-num);font-size:17px;font-weight:800;'
            f'display:inline-flex;align-items:center;justify-content:center">0{k + 1}</span>'
            f'{_circle_icon(f_ico, 58, acc, st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink}">{esc(f_title)}</div>'
            f'<div data-x="text" style="font-size:15px;color:{muted};margin-top:4px;line-height:1.35">{esc(f_desc)}</div>'
            f'<div style="display:flex;gap:8px;margin-top:6px">'
            f'<span data-x="box" data-bg="#FFFFFF" style="padding:3px 10px;border-radius:4px;background:#FFFFFF;color:{acc2};border:1px solid {acc};font-size:14px;font-weight:700">ROW-TRACED</span>'
            f'<span data-x="box" data-bg="{acc}" style="padding:3px 10px;border-radius:4px;background:{acc};color:#FFFFFF;font-size:14px;font-weight:700">HUMAN SIGN-OFF</span>'
            f'</div></div></div>'
        )

    left_panel = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:{y0:.0f}px;width:{col_w:.0f}px;height:{H_vs:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid #D4D4D8;border-radius:14px;overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="#52525B" style="height:56px;background:#52525B;padding:0 20px;display:flex;align-items:center;justify-content:space-between;color:#FFFFFF;flex:none">'
        f'<span data-x="text" style="font-size:20px;font-weight:800;color:#FFFFFF">BEFORE: MANUAL &amp; UNVERIFIED AI</span>'
        f'<span data-x="box" data-visual="badge" data-bg="#3F3F46" style="padding:3px 10px;border-radius:999px;background:#3F3F46;color:#E4E4E7;font-size:14px;font-weight:700">PAIN POINTS</span></div>'
        f'<div style="flex:1;padding:12px 16px;display:flex;flex-direction:column;gap:10px;min-height:0">{"".join(left_rows)}</div></div>'
    )
    right_panel = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{rx_right:.0f}px;top:{y0:.0f}px;width:{col_w:.0f}px;height:{H_vs:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid {acc};border-radius:14px;box-shadow:0 8px 22px rgba(168,59,51,.12);overflow:hidden;display:flex;flex-direction:column">'
        f'<div data-x="box" data-bg="{acc}" style="height:56px;background:linear-gradient(90deg, {acc} 0%, {acc2} 100%);padding:0 20px;display:flex;align-items:center;justify-content:space-between;color:#FFFFFF;flex:none">'
        f'<span data-x="text" style="font-size:20px;font-weight:800;color:#FFFFFF">WITH NETIE: GOVERNED AGENT OPS</span>'
        f'<span data-x="box" data-visual="badge" data-bg="#FFFFFF" style="padding:3px 10px;border-radius:999px;background:#FFFFFF;color:{acc2};font-size:14px;font-weight:800">VERIFIED</span></div>'
        f'<div style="flex:1;padding:12px 16px;display:flex;flex-direction:column;gap:10px;min-height:0">{"".join(right_rows)}</div></div>'
    )
    vs_cx, vs_cy = SLIDE_W / 2, y0 + H_vs / 2
    row_bridges = "".join(
        f'<div data-x="box" data-visual="badge" data-bg="{soft}" style="position:absolute;left:{vs_cx - 46:.0f}px;'
        f'top:{y0 + 78 + r_k * ((H_vs - 78) / 3) + 22:.0f}px;width:92px;height:36px;border-radius:999px;'
        f'background:{soft};border:1.5px solid {acc};display:flex;align-items:center;justify-content:center;gap:4px">'
        f'{icons.svg("arrow-right", 20, acc, 2.4, icon_set=st.icon_set)}'
        f'<span data-x="text" style="font-family:var(--f-num);font-size:14px;font-weight:800;color:{acc2}">FIX 0{r_k + 1}</span></div>'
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
        f'<div data-x="text" data-bg="{acc}" style="position:absolute;left:{vs_cx - 50:.0f}px;top:{vs_cy - 28:.0f}px;width:100px;height:56px;'
        f'display:flex;align-items:center;justify-content:center;font-family:var(--f-num);font-size:42px;font-weight:900;'
        f'font-style:italic;color:#FFFFFF;letter-spacing:-.03em">VS</div>'
    )
    bot_band = _dense_summary_band(y0 + H_vs + 14, band_h, st, [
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
            f'<span data-x="box" data-visual="badge" data-bg="{soft}" style="padding:2px 8px;border-radius:4px;background:{soft};color:{acc2};font-size:14px;font-weight:800">0{k + 1}</span>'
            f'<div data-x="text" style="font-size:20px;font-weight:800;color:{ink};margin-top:4px">{rich(it.get("title", ""))}</div></div></div>'
            f'<div data-x="box" data-visual="chip" data-bg="{soft}" style="padding:10px 12px;border-radius:8px;background:{soft}">'
            f'<div data-x="text" style="font-size:15px;color:{ink};line-height:1.35">{rich(_short(it.get("text") or "", 14))}</div></div></div>'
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
            f'<div><div data-x="text" style="font-size:15px;font-weight:700;color:{muted}">{esc(tl)}</div>'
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
    H_top = H - band_h - gap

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
        f'background:{soft};border-left:4px solid {acc};font-size:14px;font-weight:700;color:{ink}">'
        f'<span data-x="text">{esc(sp)}</span></div>'
        for sp in (sub_parts[:3] or ["https://netie.ai"])
    )
    left_hub = (
        f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{m}px;top:{y0:.0f}px;width:{lw:.0f}px;height:{H_top:.0f}px;'
        f'background:rgba(255,255,255,0.68);border:2px solid {st.c["card_line"]};border-top:6px solid {acc};border-radius:12px;'
        f'padding:16px 18px;display:flex;flex-direction:column;align-items:center;justify-content:space-between">'
        f'<span data-x="box" data-visual="badge" data-bg="{acc}" style="padding:4px 14px;border-radius:999px;background:{acc};color:#FFFFFF;font-size:14px;font-weight:800">START HERE</span>'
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
            f'<div data-x="box" data-visual="badge" data-bg="{acc}" style="position:absolute;left:{sx + sw / 2 - 52:.0f}px;top:{y0 + 20:.0f}px;'
            f'width:104px;height:38px;border-radius:999px;background:{acc};border:2px solid #FFFFFF;color:#FFFFFF;'
            f'display:flex;align-items:center;justify-content:center;font-family:var(--f-num);font-size:14px;font-weight:800">'
            f'PATH 0{k + 1}</div>'
            f'<div data-x="box" data-bg="#FFFFFF" style="position:absolute;left:{sx:.0f}px;top:{cy:.0f}px;width:{sw:.0f}px;height:{ch:.0f}px;'
            f'background:rgba(255,255,255,0.68);border:2px solid {st.c["card_line"]};border-top:6px solid {acc if k % 2 == 0 else "#D8A44A"};border-radius:12px;'
            f'padding:14px 16px;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden">'
            f'<div style="display:flex;align-items:center;justify-content:space-between">'
            f'{_circle_icon(ico, 56, acc if k % 2 == 0 else acc2, st)}'
            f'<span data-x="box" data-visual="chip" data-bg="{soft}" style="padding:3px 9px;border-radius:6px;background:{soft};border:1px solid {st.c["card_line"]};color:{acc2};font-size:14px;font-weight:800">{esc(own)}</span></div>'
            f'<div data-x="box" data-bg="#FFFFFF" style="padding:12px 14px;border-radius:10px;background:#FFFFFF;border:1px solid {st.c["card_line"]};border-left:4px solid {acc}">'
            f'<div data-x="text" style="font-size:19px;font-weight:800;color:{ink};line-height:1.22">{rich(stn.get("title", ""))}</div>'
            f'<div data-x="text" style="font-size:15px;color:{muted};margin-top:6px;line-height:1.35">{rich(_short(stn.get("text", ""), 14))}</div></div>'
            f'<div data-x="box" data-visual="chip" data-bg="{acc2}" style="padding:8px 12px;border-radius:8px;background:{acc2};font-family:var(--f-num);font-size:14px;font-weight:700;color:#FFFFFF;display:flex;justify-content:space-between;align-items:center">'
            f'<span data-x="text" style="color:#FFFFFF">{esc(dt)}</span>'
            f'{icons.svg("arrow-right", 18, "#F8D77B", 2.2, icon_set=st.icon_set)}</div></div>'
        )
    bot_band = _dense_summary_band(y0 + H_top + gap, band_h, st, [
        ("map", "ASEAN On-Site", "Malaysia, Singapore & Indonesia"),
        ("receipt", "Commercials", "Fixed fee per phase, milestone POs"),
        ("server", "Deployment", "Cloud region or private AI servers"),
        ("key", "Ownership", "Code & runbooks handed over"),
    ])
    return bg_svg + head + left_hub + ribbon_svg + "".join(st_cards) + bot_band + rib


def A_twin_tower(s: dict, st, ctx: dict, idx: int) -> str:
    return A_vs_comparison(s, st, ctx, idx)


# ================================================================ SET B: PITCH-LIGHT

def B_sky_banner_cover(s: dict, st, ctx: dict, idx: int) -> str:
    """P1 sky-banner-cover: hero sky mesh, bleeding sun, waves, skyline, glass pills (DESIGN-CRAFT 10.3)."""
    m = PL_M
    dsp, sub_px = st.t.get("display", 120), st.t.get("subtitle", 34)
    l0 = f'<div data-layer="L0" style="position:absolute;inset:0;background:var(--hero-sky)"></div>'
    deco = (
        _abs_shape(SH.gradient_mesh(SLIDE_W, SLIDE_H, base=st.c["paper"], uid=f"gm{idx}"), 0, 0, SLIDE_W, SLIDE_H, True)
        + _abs_shape(SH.bleeding_circle(520, 400, cx=.5, cy=.5, r=380, color="#FFF4D6", a_in=.75, uid=f"sun{idx}"), 1360, 20, 520, 400, True)
        + _abs_shape(SH.skyline(SLIDE_W, 160, color="#1E3557", window="#F8D77B", uid=f"sk{idx}"), 0, 640, SLIDE_W, 160, True)
        + _abs_shape(SH.wave_band(SLIDE_W, 240, layers=3, amp=32, periods=1.4, color="#FFFFFF", alpha0=.55, dy=22), 0, 760, SLIDE_W, 240, True)
    )
    brand = ctx.get("meta", {}).get("brand") or "NETIE.AI"
    label = ctx.get("meta", {}).get("label") or ""
    kicker, sub = s.get("kicker") or "", _short(s.get("subtitle") or "", 22)
    facts = (s.get("facts") or [])[:3]
    pill_w = 552
    pills = "".join(
        f'<div data-x="box" data-card data-visual="chip" class="glass-pill" style="position:absolute;left:{m + k * (pill_w + PL_G)}px;'
        f'top:840px;width:{pill_w}px;height:96px;padding:0 24px;display:flex;align-items:center;gap:16px;'
        f'background:linear-gradient(135deg,rgba(255,255,255,.42),rgba(255,255,255,.16));backdrop-filter:blur(24px) saturate(160%);'
        f'border:1.5px solid rgba(255,255,255,.55);border-radius:24px;box-shadow:var(--e4);">'
        f'{_circle_icon(f.get("icon", "map"), 56, "#375787", st)}'
        f'<div data-x="text" style="font-size:26px;font-weight:700;color:#1E3557">{esc(f.get("label", ""))}</div></div>'
        for k, f in enumerate(facts) if isinstance(f, dict)
    )
    meta_txt = "  |  ".join(str(x.get("value", "")) for x in (s.get("meta") or []) if isinstance(x, dict) and x.get("value"))
    return (
        f'<div class="cv pk-pitch-cover" data-bg="#EEF4FB">{l0}{deco}'
        f'<div style="position:absolute;left:{m}px;right:{m}px;top:56px;display:flex;justify-content:space-between;align-items:center;z-index:2">'
        f'<span data-x="text" style="font-size:{st.t["eyebrow"]}px;font-weight:800;letter-spacing:.12em;color:#1E3557">{esc(brand)}</span>'
        + (f'<span data-x="box" style="padding:6px 16px;border-radius:999px;background:rgba(255,255,255,.85);font-size:18px;font-weight:700;color:#375787">{esc(label)}</span>' if label else "")
        + f"</div>"
        f'<h1 data-x="text" data-role="title" class="cv-title" style="position:absolute;left:{m}px;top:260px;width:1128px;z-index:2;'
        f'font-family:var(--f-display);font-size:{dsp}px;font-weight:800;line-height:1.04;color:#1E3557">{rich(s.get("title", ""))}</h1>'
        + (f'<div data-x="text" data-role="body" style="position:absolute;left:{m}px;top:660px;width:984px;z-index:2;font-size:{sub_px}px;line-height:1.45;color:#334E73">{rich(sub)}</div>' if sub else "")
        + (f'<div data-x="text" style="position:absolute;left:{m}px;top:72px;font-size:{st.t["eyebrow"]}px;font-weight:700;letter-spacing:.12em;color:#8C6518">{esc(kicker)}</div>' if kicker else "")
        + pills
        + (f'<div data-x="text" data-role="footer" style="position:absolute;left:{m}px;right:{m}px;bottom:36px;text-align:center;font-size:18px;color:#2C4668">{esc(meta_txt)}</div>' if meta_txt else "")
        + "</div>"
    )


def B_sky_banner_content_panel(s: dict, st, ctx: dict, idx: int) -> str:
    """P2 sky-banner-content-panel: sky banner + tucked glass panel (DESIGN-CRAFT 10.3)."""
    m, gap = PL_M, PL_G
    W = SLIDE_W - 2 * m
    banner_h = 280
    l0 = f'<div data-layer="L0" style="position:absolute;left:0;top:0;width:{SLIDE_W}px;height:{banner_h}px;background:var(--hero-sky)"></div>'
    waves = _abs_shape(SH.wave_band(SLIDE_W, 100, layers=2, amp=26, color="#EEF4FB", alpha0=.6, flip=True), 0, banner_h - 80, SLIDE_W, 100)
    kick = s.get("kicker") or f"0{idx + 1}"
    head = (
        f'<div style="position:absolute;left:{m}px;top:72px;width:{W}px;z-index:2">'
        f'<span data-x="text" style="font-size:{st.t.get("eyebrow", 22)}px;font-weight:700;letter-spacing:.12em;color:#FFFFFF">{esc(kick)}</span>'
        f'<h1 data-x="text" data-role="title" class="cv-title" style="font-family:var(--f-display);font-size:{st.t.get("title", 72)}px;'
        f'font-weight:800;color:#FFFFFF;margin-top:8px;line-height:1.12">{rich(s.get("title", ""))}</h1></div>'
    )
    panel = (
        f'<div data-x="box" data-card style="position:absolute;left:{m}px;top:248px;width:{W}px;height:700px;z-index:1;'
        f'background:rgba(255,255,255,.86);backdrop-filter:blur(12px);border:1.5px solid rgba(255,255,255,.9);'
        f'border-radius:40px;box-shadow:var(--e3);"></div>'
    )

    items = _extract_items(s)[:3]
    np = max(len(items), 1)
    cw = (W - gap * (np - 1)) / np
    cy, ch = 292, 560
    art_cycle = ("ui-dms", "topology", "ui-agents", "facade")
    panels = []
    for k, it in enumerate(items):
        cx = m + k * (cw + gap)
        im_s = it.get("image") if isinstance(it.get("image"), dict) else _slot_img(st, ctx, "sky-banner-content-panel", art_cycle[k % 4], k)
        ico = it.get("icon") or "layers"
        pic_h = ch * 0.48
        tag = it.get("badge") or (it.get("tags") or [f"0{k + 1}"])[0]
        panels.append(
            f'<div data-x="box" data-bg="#F4F8FD" style="position:absolute;left:{cx:.0f}px;top:{cy}px;width:{cw:.0f}px;height:{ch}px;'
            f'background:rgba(255,255,255,0.88);border:1.5px solid #FFFFFF;border-radius:18px;'
            f'box-shadow:0 12px 32px rgba(30,53,87,.12);overflow:hidden;display:flex;flex-direction:column">'
            f'<div style="height:{pic_h:.0f}px;position:relative;flex:none">{B.framed_img(im_s, cw - 4, pic_h, st, ctx, default_frame=im_s.get("frame"))}'
            f'<span data-x="box" data-visual="badge" data-bg="#8C6518" style="position:absolute;right:14px;top:14px;padding:4px 12px;'
            f'border-radius:999px;background:#8C6518;color:#FFFFFF;font-size:14px;font-weight:800">{esc(str(tag))}</span></div>'
            f'<div data-fit style="flex:1;padding:22px 24px;display:flex;flex-direction:column;gap:14px;min-height:0">'
            f'<div style="display:flex;align-items:center;gap:14px">'
            f'{_circle_icon(ico, 62, "#375787", st)}'
            f'<div data-x="text" style="font-size:{st.t.get("h3", 40)}px;font-weight:700;color:#1E3557;line-height:1.2">{rich(it.get("title", ""))}</div></div>'
            f'<div data-x="text" data-role="body" style="font-size:{st.t.get("body", 30)}px;color:#334E73;line-height:1.5">{rich(_short(it.get("text") or "", 16))}</div></div></div>'
        )
    src = s.get("source") or ""
    foot = (
        f'<div data-x="text" data-role="footer" data-bg="#EEF5FC" style="position:absolute;left:{m}px;right:{m}px;bottom:26px;display:flex;justify-content:space-between;font-size:18px;font-weight:500;color:#2C4668">'
        f'<span>{esc(src)}</span><span>{idx + 1:02d}</span></div>'
    )
    return f'<div class="cv" style="background:{st.c["paper"]}">{l0}{waves}{panel}{head}{"".join(panels)}{foot}</div>'


def B_full_bleed_photo_gold_numbers(s: dict, st, ctx: dict, idx: int) -> str:
    """full-bleed-photo-gold-numbers: Full-bleed golden-hour horizon + left 38% carbon-striped scrim + huge gold numbers."""
    img = _bg_img(s, st, ctx, slot="kpi", archetype="full-bleed-photo-gold-numbers", fallback_art="horizon", idx=idx)
    rx = int(SLIDE_W * 0.36)
    photo = f'<div style="position:absolute;inset:0">{B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx)}</div>'
    fade = (
        f'<div data-x="box" style="position:absolute;inset:0;background:linear-gradient(90deg, '
        f'rgba(6,8,14,0.82) 0%, rgba(6,8,14,0.72) 36%, rgba(8,10,16,0.34) 58%, rgba(8,10,16,0.18) 100%)"></div>'
    )
    stripes = "".join(
        f'<line x1="{k * 16 - 200}" y1="0" x2="{k * 16 + 240}" y2="{SLIDE_H}" stroke="#3F4659" stroke-width="3.5" opacity=".78"/>'
        for k in range(56)
    )
    carbon_svg = f'<svg data-x="pic" width="{rx}" height="{SLIDE_H}" viewBox="0 0 {rx} {SLIDE_H}" style="position:absolute;left:0;top:0" xmlns="http://www.w3.org/2000/svg">{stripes}</svg>'

    kpi_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "kpis"), {})
    quote_blk = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "quote"), None)
    kitems = [dict(x) for x in (kpi_blk.get("items") or []) if isinstance(x, dict)][:4]

    m = PL_M
    left_col = (
        f'<div data-bg="#07080D" style="position:absolute;left:{m}px;top:86px;width:{rx - 40}px;height:{SLIDE_H - 172}px;'
        f'display:flex;flex-direction:column;justify-content:space-between">'
        f'<div><div data-x="text" style="font-family:var(--f-num);font-size:{st.t.get("eyebrow", 22)}px;font-weight:800;letter-spacing:.2em;color:#E3C679">{esc(s.get("kicker") or "REAL RESULTS")}</div>'
        f'<h1 data-x="text" data-role="title" class="cv-title cv-gold" style="font-family:var(--f-display);font-size:{st.t.get("title", 72)}px;font-weight:800;color:#FCFCFD;line-height:1.12;margin-top:18px">{rich(s.get("title", ""))}</h1>'
        f'<div data-x="box" style="width:96px;height:4px;background:#C78735;margin-top:26px"></div></div>'
        + (
            f'<div data-x="box" data-bg="#12151E" style="padding:22px 24px;border-radius:12px;background:rgba(18,21,30,0.88);border-left:4px solid #E3C679">'
            f'<div data-x="text" style="font-size:{st.t.get("body", 30)}px;font-style:italic;color:#F3EFE6;line-height:1.45">"{rich(quote_blk.get("text", ""))}"</div>'
            f'<div data-x="text" data-role="source" style="font-size:18px;color:#C9A783;margin-top:10px;font-weight:700">{esc(quote_blk.get("by", ""))}</div></div>'
            if quote_blk else ""
        )
        + f'<div data-x="text" data-role="source" style="font-size:18px;color:#A1A1AA">{esc(s.get("source") or "")}</div></div>'
    )

    gx, gy = rx + 64, 136
    gw, gh = SLIDE_W - gx - 68, SLIDE_H - 256
    tw, th = (gw - 28) / 2, (gh - 28) / 2
    tiles = []
    for k, it in enumerate(kitems):
        r_i, c_i = divmod(k, 2)
        tx, ty = gx + c_i * (tw + 28), gy + r_i * (th + 28)
        val_txt = f'{it.get("value", "")}{it.get("unit", "")}'
        tiles.append(
            f'<div data-x="box" data-visual="chip" data-bg="#12151E" style="position:absolute;left:{tx:.0f}px;top:{ty:.0f}px;width:{tw:.0f}px;height:{th:.0f}px;'
            f'background:rgba(12,15,22,0.52);border:1.5px solid rgba(227,198,121,0.58);border-radius:16px;'
            f'padding:26px 30px;display:flex;flex-direction:column;justify-content:space-between">'
            f'<div style="display:flex;align-items:center;justify-content:space-between">'
            f'{_circle_icon(it.get("icon", "trophy"), 58, "#9E6B24", st, glyph="#FFFDF7")}'
            f'<span data-x="box" data-visual="badge" data-bg="#241C10" style="padding:4px 12px;border-radius:999px;background:#241C10;color:#E3C679;font-family:var(--f-num);font-size:22px;font-weight:700">0{k + 1}</span></div>'
            f'<div><div data-x="text" data-kpi-num style="font-family:var(--f-num);font-size:{st.t.get("kpi", 160)}px;font-weight:800;color:#E3C679;line-height:1">{esc(val_txt)}</div>'
            f'<div data-x="text" style="font-size:{st.t.get("caption", 24)}px;font-weight:700;color:#FCFCFD;margin-top:10px">{esc(it.get("label", ""))}</div>'
            f'<div data-x="text" style="font-size:22px;color:#D6D3CC;margin-top:4px">{esc(_short(it.get("foot") or "", 8))}</div></div></div>'
        )
    return f'<div class="cv pk-pitch-kpi cv-gold" style="background:#05060A">{carbon_svg}{photo}{fade}{left_col}{"".join(tiles)}</div>'


def B_photo_grid_numbered_tiles(s: dict, st, ctx: dict, idx: int) -> str:
    """photo-grid-numbered-tiles: 4 full-height vertical photo strips with giant 150px numerals & white icons."""
    items = _extract_items(s)[:4]
    while len(items) < 4:
        items.append({"icon": "check-circle", "title": f"Step 0{len(items) + 1}", "text": "Governed execution."})
    m = PL_M
    head_h = 168
    strip_y = 264
    strip_h = 672
    gap = 16
    W = SLIDE_W - 2 * m
    sw = (W - gap * 3) / 4
    arts = ("forest-canopy", "sky-clouds", "horizon", "mountains")
    strips = []
    for k, it in enumerate(items):
        sx = m + k * (sw + gap)
        im_s = _slot_img(st, ctx, "photo-grid-numbered-tiles", arts[k % 4], k)
        ico = it.get("icon") or "layers"
        strips.append(
            f'<div data-x="box" data-bg="#13251D" style="position:absolute;left:{sx:.0f}px;top:{strip_y}px;width:{sw:.0f}px;height:{strip_h}px;'
            f'border-radius:18px;overflow:hidden;box-shadow:0 12px 28px rgba(20,40,30,.18)">'
            f'{B.img_tag(im_s, sw, strip_h, st, ctx)}'
            f'<div data-x="box" style="position:absolute;inset:0;background:linear-gradient(180deg, rgba(12,24,18,0.22) 0%, rgba(12,24,18,0.58) 52%, rgba(10,20,16,0.92) 100%)"></div>'
            f'<div data-x="text" data-visual="badge" style="position:absolute;left:24px;top:18px;font-family:var(--f-num);font-size:138px;font-weight:900;'
            f'line-height:1;color:rgba(255,255,255,0.86)">0{k + 1}</div>'
            f'<div style="position:absolute;left:26px;right:26px;bottom:28px;display:flex;flex-direction:column;gap:14px">'
            f'{_circle_icon(ico, 64, "#3F6A3D" if k % 2 == 0 else "#375787", st)}'
            f'<div data-x="text" style="font-size:26px;font-weight:800;color:#FFFFFF;line-height:1.2">{rich(it.get("title", ""))}</div>'
            f'<div data-x="text" data-role="body" style="font-size:{st.t.get("caption", 24)}px;color:rgba(248,250,252,0.88);line-height:1.4">{rich(_short(it.get("text") or "", 11))}</div></div></div>'
        )
    head = (
        f'<div style="position:absolute;left:{m}px;top:38px;width:{W}px;height:{head_h - 20}px">'
        f'<span data-x="text" style="font-size:{st.t.get("eyebrow", 22)}px;font-weight:700;letter-spacing:.12em;color:#375787">{esc(s.get("kicker") or "PROCESS")}</span>'
        f'<h1 data-x="text" data-role="title" class="cv-title" style="font-family:var(--f-display);font-size:{st.t.get("title", 72)}px;font-weight:800;color:#1E3557;margin-top:8px;line-height:1.12">{rich(s.get("title", ""))}</h1></div>'
    )
    return f'<div class="cv" style="background:{st.c["paper"]}">{head}{"".join(strips)}</div>'


def B_circular_photo_crops(s: dict, st, ctx: dict, idx: int) -> str:
    """circular-photo-crops: 3 overlapping white-ringed circular photo crops on left + frosted callouts on right."""
    bg = B.img_tag(_bg_img(s, st, ctx, slot="content", archetype="circular-photo-crops", fallback_art="sky-clouds", idx=idx),
                   SLIDE_W, SLIDE_H, st, ctx, cls="cv-bg")
    wash = '<div data-x="box" style="position:absolute;inset:0;background:rgba(244,249,255,0.84)"></div>'
    m = 64
    head = (
        f'<div data-bg="#EFF5FC" style="position:absolute;left:{m}px;top:46px;width:{SLIDE_W - 2 * m}px;height:120px">'
        f'<span data-x="box" data-visual="badge" data-bg="#375787" style="display:inline-block;padding:4px 14px;border-radius:999px;background:#375787;color:#FFFFFF;font-size:14px;font-weight:800">{esc(s.get("kicker") or "TEAM & PROOF")}</span>'
        f'<div data-x="text" style="font-family:var(--f-display);font-size:44px;font-weight:800;color:#1E3557;margin-top:10px;line-height:1.15">{rich(s.get("title", ""))}</div></div>'
    )
    circles_cfg = [
        (88, 220, 350, "skyline"),
        (360, 410, 320, "horizon"),
        (130, 560, 290, "forest-canopy"),
    ]
    circles = []
    for k, (cx, cy, d, art_k) in enumerate(circles_cfg):
        im_s = _slot_img(st, ctx, "circular-photo-crops", art_k, k)
        circles.append(
            f'<div data-x="box" style="position:absolute;left:{cx}px;top:{cy}px;width:{d}px;height:{d}px;border-radius:50%;'
            f'background:#FFFFFF;padding:8px;box-shadow:0 14px 32px rgba(30,53,87,.18);overflow:hidden">'
            f'<div style="width:{d - 16}px;height:{d - 16}px;border-radius:50%;overflow:hidden">'
            f'{B.img_tag(im_s, d - 16, d - 16, st, ctx)}</div></div>'
        )
    items = _extract_items(s)[:4]
    rx = 770
    rw = SLIDE_W - rx - m
    ry, rh_tot = 210, SLIDE_H - 280
    ch = (rh_tot - 18 * max(len(items) - 1, 1)) / max(len(items), 1)
    cards = []
    for k, it in enumerate(items):
        cy = ry + k * (ch + 18)
        ico = it.get("icon") or "check-circle"
        cards.append(
            f'<div data-x="box" data-visual="chip" data-bg="#F7FAFE" style="position:absolute;left:{rx}px;top:{cy:.0f}px;width:{rw}px;height:{ch:.0f}px;'
            f'background:rgba(255,255,255,0.92);border:1.5px solid #C7D7E9;border-left:6px solid #375787;border-radius:14px;'
            f'padding:16px 24px;display:flex;align-items:center;gap:18px;box-shadow:0 8px 20px rgba(30,53,87,.08)">'
            f'{_circle_icon(ico, 58, "#375787", st)}'
            f'<div style="flex:1;min-width:0">'
            f'<div data-x="text" style="font-size:22px;font-weight:800;color:#1E3557">{rich(it.get("title", ""))}</div>'
            f'<div data-x="text" style="font-size:17px;color:#334E73;margin-top:4px;line-height:1.4">{rich(_short(it.get("text") or "", 15))}</div></div>'
            f'<span data-x="box" data-visual="badge" data-bg="#DCE8F6" style="padding:4px 12px;border-radius:999px;background:#DCE8F6;color:#1E3557;font-family:var(--f-num);font-size:14px;font-weight:800">0{k + 1}</span></div>'
        )
    foot = f'<div data-x="text" data-bg="#EEF5FC" style="position:absolute;left:{m}px;bottom:26px;font-size:14px;color:#334E73">{esc(s.get("source") or "")}</div>'
    return f'<div class="cv">{bg}{wash}{head}{"".join(circles)}{"".join(cards)}{foot}</div>'


def B_glass_card_agenda(s: dict, st, ctx: dict, idx: int) -> str:
    """glass-card-agenda: Full-bleed sky photo + giant translucent display header + frosted glass cards across lower half."""
    img = _bg_img(s, st, ctx, slot="closing", archetype="glass-card-agenda", fallback_art="sky-clouds", idx=idx)
    bg = B.img_tag(img, SLIDE_W, SLIDE_H, st, ctx, cls="cv-bg")
    scrim = '<div data-x="box" style="position:absolute;inset:0;background:linear-gradient(180deg, rgba(24,52,92,0.82) 0%, rgba(36,74,124,0.64) 52%, rgba(20,44,80,0.86) 100%)"></div>'
    m, gap = 72, 26
    W = SLIDE_W - 2 * m
    items = _extract_items(s)[:4]
    if len(items) == 2 and s.get("subtitle"):
        items.append({"icon": "mail", "title": "Direct founder contact", "text": str(s["subtitle"])})
    np = max(len(items), 1)
    cw = (W - gap * (np - 1)) / np
    cy, ch = 500, 460
    cards = []
    for k, it in enumerate(items):
        cx = m + k * (cw + gap)
        ico = it.get("icon") or "rocket"
        own = it.get("owner") or it.get("date") or f"0{k + 1}"
        cards.append(
            f'<div data-x="box" data-visual="chip" data-bg="#173156" style="position:absolute;left:{cx:.0f}px;top:{cy}px;width:{cw:.0f}px;height:{ch}px;'
            f'background:rgba(20,45,82,0.78);border:1.5px solid rgba(255,255,255,0.38);border-radius:20px;'
            f'padding:28px 30px;display:flex;flex-direction:column;justify-content:space-between">'
            f'<div style="display:flex;align-items:center;justify-content:space-between">'
            f'{_circle_icon(ico, 70, "#4986C8", st)}'
            f'<span data-x="box" data-visual="badge" data-bg="#0F2340" style="padding:5px 14px;border-radius:999px;background:#0F2340;color:#E3C679;font-family:var(--f-num);font-size:15px;font-weight:800">{esc(str(own))}</span></div>'
            f'<div><div data-x="text" style="font-size:{st.t.get("h3", 40)}px;font-weight:700;color:#FFFFFF;line-height:1.22">{rich(it.get("title", ""))}</div>'
            f'<div data-x="text" data-role="body" style="font-size:{st.t.get("body", 30)}px;color:#E2ECF9;margin-top:12px;line-height:1.45">{rich(_short(it.get("text") or "", 16))}</div></div></div>'
        )
    ghost = s.get("kicker") or "NEXT STEPS"
    top = (
        f'<div data-bg="#1B3A66" style="position:absolute;left:{m}px;right:{m}px;top:74px">'
        f'<div data-x="text" style="font-family:var(--f-num);font-size:96px;font-weight:900;letter-spacing:.08em;color:rgba(255,255,255,0.20);line-height:1">{esc(ghost)}</div>'
        f'<h1 data-x="text" data-role="title" class="cv-title" style="font-family:var(--f-display);font-size:{st.t.get("title", 72)}px;font-weight:800;color:#FFFFFF;line-height:1.12;margin-top:12px;max-width:1460px">{rich(s.get("title", ""))}</h1>'
        + (f'<div data-x="text" style="font-size:22px;color:#E3C679;margin-top:16px;font-weight:700">{esc(s.get("subtitle") or "")}</div>' if s.get("subtitle") else "")
        + '</div>'
    )
    return f'<div class="cv cv-dark" data-tone="dark">{bg}{scrim}{top}{"".join(cards)}</div>'


def B_sliced_photo_strips(s: dict, st, ctx: dict, idx: int) -> str:
    return B_photo_grid_numbered_tiles(s, st, ctx, idx)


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
}


def render_slide(layout: str, s: dict, st, ctx: dict, idx: int) -> str:
    return RENDERERS[layout](s, st, ctx, idx)
