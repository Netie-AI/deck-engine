"""Pitch-light recipes P1-P10 (docs/DESIGN-CRAFT.md sections 6.2, 7 and 10.3)."""
from __future__ import annotations

from . import icons, shapes as SH
from .util import SLIDE_H, SLIDE_W, esc, rich

M = 108
GUT = 24
INK = "#1E3557"
PAPER = "#EEF4FB"
GOLD = "#F8E8B8"
E2 = "2px 4px 4px rgba(15,39,71,.12), 4px 8px 18px -4px rgba(15,39,71,.14)"
E3 = "3px 6px 8px rgba(15,39,71,.10), 8px 16px 32px -8px rgba(15,39,71,.18)"
E4 = "4px 8px 12px rgba(15,39,71,.08), 14px 28px 56px -12px rgba(15,39,71,.22)"
GLASS = ("background:linear-gradient(135deg,rgba(255,255,255,.40),rgba(255,255,255,.22));"
         "backdrop-filter:blur(4px) saturate(140%);border:1.5px solid rgba(255,255,255,.55);"
         f"box-shadow:{E4}, inset 0 1px 0 rgba(255,255,255,.70);border-radius:24px")
GLASS_DK = ("background:linear-gradient(135deg,rgba(14,28,52,.50),rgba(14,28,52,.28));"
            "backdrop-filter:blur(4px) saturate(140%);border:1.5px solid rgba(255,255,255,.18);"
            f"box-shadow:{E4}, inset 0 1px 0 rgba(255,255,255,.22);border-radius:24px")


def col_x(i: int) -> int:
    return M + i * (120 + GUT)


def span(k: int) -> int:
    return 144 * k - GUT


def plate(name: str, size: int, st, x: float | None = None, y: float | None = None) -> str:
    glyph = max(22, round(size * 0.52))
    stroke = 2 if glyph <= 48 else 1.75
    pos = f"position:absolute;left:{x:.0f}px;top:{y:.0f}px;" if x is not None else "flex:none;"
    ico = icons.svg(name or "layers", glyph, "#FFFFFF", stroke, icon_set=getattr(st, "icon_set", "lucide"))
    return (
        f'<div data-plate data-layer="L3" data-icon-set="lucide" data-x="box" data-visual="chip" '
        f'style="{pos}width:{size}px;height:{size}px;border-radius:24px;'
        f'background:linear-gradient(145deg,#6FA2D8,#375787);box-shadow:{E2},'
        f'inset 0 2px 0 rgba(255,255,255,.35), inset 0 -3px 6px rgba(15,39,71,.25);'
        f'display:flex;align-items:center;justify-content:center">{ico}</div>'
    )


def tx(text, size, weight, color, role, width, extra="") -> str:
    fam = "var(--f-display)" if role == "title" else ("var(--f-num)" if role == "hero" else "var(--f-body)")
    lh = {120: 1.04, 72: 1.12, 40: 1.2, 30: 1.5, 24: 1.4, 22: 1.0, 18: 1.2}.get(size, 1.25)
    track = "letter-spacing:-.01em;" if role == "title" else ("letter-spacing:.12em;text-transform:uppercase;" if role == "eyebrow" else "")
    body = rich(text) if role in ("title", "body", "h3") else esc(text)
    return (
        f'<div data-x="text" data-layer="L4" data-role="{role}" style="font-family:{fam};font-size:{size}px;'
        f'font-weight:{weight};line-height:{lh};color:{color};width:{width:.0f}px;{track}{extra}">{body}</div>'
    )


def _note_private(st, ctx, slot: str, archetype: str):
    """Record a private pack image when one is configured. The ripple ground stays the visible field."""
    if not isinstance(ctx, dict):
        return None
    from . import private_assets as PA
    preset = getattr(st, "preset", None) or (getattr(st, "pack", None) or {}).get("name")
    return PA.pick_image(preset, slot=slot, archetype=archetype, used_log=ctx.setdefault("private_assets", []))


def items_of(s: dict) -> list[dict]:
    out = []
    for b in s.get("blocks") or []:
        if isinstance(b, dict) and b.get("type") in ("cards", "image_cards", "kpis"):
            out.extend(x for x in (b.get("items") or []) if isinstance(x, dict))
    if not out and isinstance(s.get("items"), list):
        out = [x for x in s["items"] if isinstance(x, dict)]
    return out


def backdrop(uid: str, mode: str) -> str:
    """L0 ripple ground plus L1 curves that cross the board. L1 alpha stays at 0.22."""
    from . import pitch_ground
    tone = "night" if mode == "night" else "day"
    src = pitch_ground.uri(tone)
    ground = (
        f'<div data-layer="L0" data-photo="1" data-scrim="1" data-x="box" '
        f'style="position:absolute;inset:0;overflow:hidden">'
        f'<img alt="" src="{src}" width="1920" height="1080" '
        f'style="width:1920px;height:1080px;display:block"></div>'
    )
    faint = "opacity:.22"
    parts = [
        ground,
        SH.embed("bleeding_circle", x=1500, y=-220, w=640, h=640, layer="L1", bleed=True,
                 uid=uid + "c", color="#6FA2D8", a_in=0.55, r=280, style=faint),
        SH.embed("wave_band", x=-120, y=980, w=2160, h=180, layer="L1", bleed=True,
                 color="#375787" if mode != "night" else "#D7B977", alpha0=0.45, layers=3, amp=26,
                 style=faint),
    ]
    return "".join(parts)


def footer(s: dict, idx: int, color: str) -> str:
    src = s.get("source") or ""
    return (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:984px;width:{span(12)}px;'
        f'display:flex;justify-content:space-between">'
        f'<div data-x="text" data-role="source" class="source" style="font-size:18px;font-weight:500;'
        f'color:{color};line-height:1.2;max-width:1600px">{esc(src)}</div></div>'
    )


def wrap(inner: str, dark: bool = False) -> str:
    tone = " on-dark" if dark else ""
    return f'<div class="cv{tone}" data-bg="{PAPER}" style="position:absolute;inset:0">{inner}</div>'


def p1_cover(s, st, ctx, idx) -> str:
    _note_private(st, ctx, "cover", "sky-banner-cover")
    facts = [f for f in (s.get("facts") or []) if isinstance(f, dict)][:3]
    pills = []
    for k, f in enumerate(facts):
        x = col_x(k * 4)
        pills.append(
            f'<div data-layer="L2" data-surface data-glass="light" class="glass-light" '
            f'style="position:absolute;left:{x}px;top:840px;width:{span(4)}px;height:96px;{GLASS};'
            f'display:flex;align-items:center;gap:16px;padding:0 20px">'
            f'{plate(f.get("icon") or "map", 56, st)}'
            f'{tx(f.get("label") or "", 24, 600, INK, "caption", span(4) - 120)}</div>'
        )
    title = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:240px;width:{span(8)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, INK, "eyebrow", span(8))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(8), "margin-top:16px;")}'
        f'{tx(s.get("subtitle") or "", 30, 500, "#334E73", "body", span(8) - 40, "margin-top:28px;")}'
        f'</div>'
    )
    return wrap(backdrop("p1", "sky") + title + "".join(pills))


def p2_panel(s, st, ctx, idx) -> str:
    _note_private(st, ctx, "content", "sky-banner-content-panel")
    rows = items_of(s)[:3]
    cards = []
    for k, it in enumerate(rows):
        x = col_x(k * 4)
        cards.append(
            f'<div data-layer="L2" data-surface data-card data-glass="panel" '
            f'style="position:absolute;left:{x}px;top:280px;width:{span(4)}px;height:640px;{GLASS};padding:28px">'
            f'{plate(it.get("icon") or "layers", 96, st)}'
            f'{tx(it.get("title") or "", 40, 700, INK, "h3", span(4) - 56, "margin-top:24px;")}'
            f'{tx(it.get("text") or "", 30, 500, "#334E73", "body", span(4) - 56, "margin-top:16px;")}'
            f'{SH.embed("mini_bars", x=28, y=500, w=span(4) - 56, h=90, color="#4986C8")}'
            f'</div>'
        )
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:72px;width:{span(12)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, INK, "eyebrow", span(10))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(12), "margin-top:12px;")}</div>'
    )
    return wrap(backdrop("p2", "sky") + head + "".join(cards) + footer(s, idx, INK))


def p3_gold(s, st, ctx, idx) -> str:
    _note_private(st, ctx, "kpi", "full-bleed-photo-gold-numbers")
    kpis = items_of(s)[:4]
    quote = next((b for b in (s.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "quote"), None)
    tiles = []
    for k, it in enumerate(kpis):
        x = col_x(k * 3)
        val = f'{it.get("value", "")}{it.get("unit") or ""}'
        tiles.append(
            f'<div data-layer="L4" style="position:absolute;left:{x}px;top:620px;width:{span(3)}px">'
            f'{plate(it.get("icon") or "trophy", 56, st)}'
            f'<div data-x="text" data-layer="L4" data-role="hero" data-kpi-num="1" '
            f'style="font-family:\'Barlow Condensed\',var(--f-num);font-weight:600;font-size:120px;'
            f'line-height:.95;color:#F8E8B8;font-variant-numeric:tabular-nums;margin-top:12px">{esc(val)}</div>'
            f'{tx(it.get("label") or "", 24, 500, "rgba(255,255,255,.86)", "caption", span(3))}'
            f'</div>'
        )
    quote_html = ""
    if quote:
        quote_html = (
            f'<div data-layer="L2" data-surface data-glass="dark" style="position:absolute;left:{M}px;top:430px;'
            f'width:{span(8)}px;{GLASS_DK};padding:20px 24px">'
            f'{tx(quote.get("text") or "", 24, 500, "#F4F7FB", "caption", span(8) - 48)}'
            f'{tx(quote.get("by") or "", 22, 700, GOLD, "caption", span(8) - 48, "margin-top:8px;")}</div>'
        )
    head = (
        f'<div data-layer="L4" data-over-media="1" style="position:absolute;left:{M}px;top:120px;width:{span(8)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, GOLD, "eyebrow", span(8))}'
        f'{tx(s.get("title") or "", 72, 800, "#F8E8B8", "title", span(8), "margin-top:16px;")}</div>'
    )
    scrim = ('<div data-scrim="1" data-x="box" style="position:absolute;left:0;top:0;width:1100px;height:1080px;'
             'background:linear-gradient(90deg,rgba(5,8,14,.92),rgba(5,8,14,.55) 70%,rgba(5,8,14,0))"></div>')
    sun = SH.embed("sunburst", x=40, y=520, w=420, h=420, layer="L1", uid="p3sun",
                   color="#D7B977", alpha=0.2, style="opacity:.2")
    return wrap(backdrop("p3", "night") + scrim + sun + head + quote_html + "".join(tiles) + footer(s, idx, "#E6EEF8"), dark=True)


def _columns(s, st, n, y, h, dark=False):
    rows = items_of(s)[:n]
    ink, body = ("#F4F7FB", "#E6EEF8") if dark else (INK, "#334E73")
    glass = GLASS_DK if dark else GLASS
    cards = []
    step = 12 // n
    for k, it in enumerate(rows):
        x = col_x(k * step)
        w = span(step) - 8
        cards.append(
            f'<div data-layer="L2" data-surface data-card style="position:absolute;left:{x}px;top:{y}px;'
            f'width:{w}px;height:{h}px;{glass};padding:24px">'
            f'{plate(it.get("icon") or "layers", 72, st)}'
            f'{tx(it.get("title") or "", 40, 700, ink, "h3", w - 48, "margin-top:20px;")}'
            f'{tx(it.get("text") or "", 24, 500, body, "caption", w - 48, "margin-top:12px;")}'
            f'</div>'
        )
    return "".join(cards)


def p4_slices(s, st, ctx, idx) -> str:
    from . import pitch_ground
    shot = pitch_ground.uri("day")
    slices_ = SH.embed("photo_slices", x=-30, y=250, w=1920, h=700, layer="L0", bleed=True,
                       uid="p4s", k=4, skew=0.08, gap=16, hrefs=(shot, shot, shot, shot))
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:72px;width:{span(12)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, INK, "eyebrow", span(10))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(12), "margin-top:8px;")}</div>'
    )
    return wrap(backdrop("p4", "paper") + slices_ + head + _columns(s, st, 4, 300, 620) + footer(s, idx, INK))


def p5_agenda(s, st, ctx, idx) -> str:
    _note_private(st, ctx, "closing", "glass-card-agenda")
    rows = items_of(s)[:4]
    if len(rows) == 2 and s.get("subtitle"):
        rows = rows + [{"icon": "mail", "title": "Direct founder contact", "text": str(s.get("subtitle") or "")}]
    n = max(len(rows), 1)
    # reuse column helper by temporarily stuffing items
    fake = {"blocks": [{"type": "cards", "items": rows}], "kicker": s.get("kicker"), "title": s.get("title"), "source": s.get("source")}
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:80px;width:{span(10)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, GOLD, "eyebrow", span(8))}'
        f'{tx(s.get("title") or "", 72, 800, "#F8E8B8", "title", span(10), "margin-top:12px;")}</div>'
    )
    return wrap(backdrop("p5", "night") + head + _columns(fake, st, n, 420, 500, dark=True) + footer(s, idx, "#E6EEF8"), dark=True)


def p6_circles(s, st, ctx, idx) -> str:
    _note_private(st, ctx, "content", "circular-photo-crops")
    from . import pitch_ground
    shot = pitch_ground.uri("day")
    circles = [
        SH.embed("photo_circle", x=-50, y=300, w=520, h=520, layer="L2", bleed=True, uid="p6c0", href=shot, ring=10, size=520),
        SH.embed("photo_circle", x=400, y=280, w=400, h=400, layer="L2", uid="p6c1", href=shot, ring=10, size=400),
        SH.embed("photo_circle", x=680, y=500, w=300, h=300, layer="L2", uid="p6c2", href=shot, ring=10, size=300),
    ]
    blob = SH.embed("blob", x=80, y=360, w=640, h=640, layer="L1", uid="p6b", color="#A9C8E8",
                    a_in=0.45, seed=3, style="opacity:.22")
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:64px;width:{span(12)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, INK, "eyebrow", span(8))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(12), "margin-top:8px;")}</div>'
    )
    rail = []
    for k, it in enumerate(items_of(s)[:3]):
        y = 400 + k * 174
        rail.append(
            f'<div data-layer="L2" data-surface data-card style="position:absolute;left:{col_x(7)}px;top:{y}px;'
            f'width:{span(5)}px;height:150px;{GLASS};padding:16px 20px;display:flex;gap:16px;align-items:center">'
            f'{plate(it.get("icon") or "check-circle", 72, st)}'
            f'<div>{tx(it.get("title") or "", 30, 700, INK, "h3", span(5) - 140)}'
            f'{tx(it.get("text") or "", 22, 500, "#334E73", "caption", span(5) - 140, "margin-top:6px;")}</div></div>'
        )
    return wrap(backdrop("p6", "paper") + blob + "".join(circles) + head + "".join(rail) + footer(s, idx, INK))


def p7_strips(s, st, ctx, idx) -> str:
    bands = SH.embed("photo_slices", x=-20, y=280, w=1900, h=620, layer="L0", bleed=True, uid="p7s", k=3, skew=0.06, gap=12)
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:72px;width:{span(12)}px">'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(12))}</div>'
    )
    return wrap(backdrop("p7", "paper") + bands + head + _columns(s, st, 3, 320, 520) + footer(s, idx, INK))


def p8_wavy(s, st, ctx, idx) -> str:
    wave = SH.embed("photo_wavy", x=0, y=0, w=1920, h=520, layer="L0", uid="p8w", amp=36, periods=1.3, fallback="#6FA2D8")
    flow = SH.embed("chevron_flow", x=M, y=900, w=span(12), h=72,
                    steps=tuple((it.get("title") or "Step")[:12] for it in items_of(s)[:4]) or ("Map", "Build", "Run"),
                    font_px=22, color="#375787")
    return wrap(backdrop("p8", "sky") + wave + _columns(s, st, 3, 460, 400) + flow + footer(s, idx, INK))


def p9_angled(s, st, ctx, idx) -> str:
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:64px;width:{span(12)}px">'
        f'{tx(s.get("kicker") or "", 22, 700, INK, "eyebrow", span(8))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(12), "margin-top:8px;")}</div>'
    )
    cards = []
    for k, it in enumerate(items_of(s)[:3]):
        rot = (-2, 0, 2)[k]
        x = (108, 756, 1404)[k]
        cards.append(
            f'<div data-layer="L2" data-surface data-card style="position:absolute;left:{x}px;top:360px;width:420px;height:400px;'
            f'{GLASS};padding:28px;transform:rotate({rot}deg)">'
            f'{plate(it.get("icon") or "layers", 72, st)}'
            f'{tx(it.get("title") or "", 40, 700, INK, "h3", 360, "margin-top:24px;")}'
            f'{tx(it.get("text") or "", 24, 500, "#334E73", "caption", 360, "margin-top:36px;")}</div>'
        )
    link = SH.embed("curved_connector", x=480, y=760, w=900, h=140, layer="L1", uid="p9c",
                    color="#4986C8", style="opacity:.2")
    return wrap(backdrop("p9", "paper") + head + "".join(cards) + link + footer(s, idx, INK))


def p10_section(s, st, ctx, idx) -> str:
    flow = SH.embed("chevron_flow", x=M, y=820, w=span(12), h=84,
                    steps=("Problem", "Product", "Proof", "Ask"), font_px=22, color="#375787")
    head = (
        f'<div data-layer="L4" style="position:absolute;left:{M}px;top:280px;width:{span(8)}px">'
        f'{tx(s.get("kicker") or "Section", 22, 700, INK, "eyebrow", span(6))}'
        f'{tx(s.get("title") or "", 72, 800, INK, "title", span(8), "margin-top:16px;")}</div>'
    )
    return wrap(backdrop("p10", "sky") + head + flow)


PITCH_CSS = (
    ".pk-pitch-light em.hl{font-style:normal;font-weight:900;color:#9C6B19}"
    ".pk-pitch-light .on-dark em.hl{color:#F8E8B8}"
)

RENDERERS = {
    "sky-banner-cover": p1_cover,
    "sky-banner-content-panel": p2_panel,
    "full-bleed-photo-gold-numbers": p3_gold,
    "photo-grid-numbered-tiles": p4_slices,
    "glass-card-agenda": p5_agenda,
    "circular-photo-crops": p6_circles,
    "sliced-photo-strips": p7_strips,
    "wavy-photo-mask": p8_wavy,
    "angled-photo-cards": p9_angled,
    "section-divider": p10_section,
}
