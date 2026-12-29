"""Style packs and presets -> a resolved Style (tokens + art direction) -> CSS variables.

A pack (`packs/*.json`) holds governed palette tokens and font stacks. A preset (`presets.py`)
layers type scale, density, icon set (`house` | `lucide`), icon treatment (`soft` | `badge` | `bare`),
alternating slide surfaces (`mixed-slate`), card connectors, word-density limits, and visual QC
thresholds on top of a pack so the same deck JSON can render in any style family (百花齐放).
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import presets as PR
from .util import Rng, contrast, mix, on_color

PACK_DIR = Path(__file__).parent / "packs"

DENSITY = {
    # type scale, gap scale, minimum share of the content area that must carry content
    "airy": {"k": 1.06, "gap": 1.25, "coverage": 0.22},
    "standard": {"k": 1.0, "gap": 1.0, "coverage": 0.38},
    "dense": {"k": 0.95, "gap": 0.8, "coverage": 0.50},
    # leadership-review pages: same type size as dense (never small), tighter gaps, fuller page
    "packed": {"k": 0.95, "gap": 0.6, "coverage": 0.60},
}


def list_packs(kind: str | None = None) -> list[dict]:
    out = []
    for p in sorted(PACK_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if kind is None or d.get("kind") in (kind, "both"):
            out.append({"name": d["name"], "label": d.get("label", ""), "kind": d.get("kind", "deck")})
    return out


def load_pack(name: str) -> dict:
    p = PACK_DIR / f"{name}.json"
    if not p.exists():
        preset = PR.get(name)
        if preset:
            p = PACK_DIR / f"{preset['pack']}.json"
            if p.exists():
                base = json.loads(p.read_text(encoding="utf-8"))
                if preset.get("colors"):
                    base["colors"] = {**base["colors"], **preset["colors"]}
                if preset.get("fonts"):
                    base["fonts"] = {**base["fonts"], **preset["fonts"]}
                if preset.get("hero"):
                    base["hero"] = {**base.get("hero", {}), **preset["hero"]}
                return base
        raise KeyError(f"unknown style pack '{name}'. Known: {[x['name'] for x in list_packs()]}")
    return json.loads(p.read_text(encoding="utf-8"))


def _readable(col: str, bg: str, ink: str, need: float = 4.5) -> str:
    if not (isinstance(col, str) and col.startswith("#") and isinstance(bg, str) and bg.startswith("#")):
        return col
    if contrast(col, bg) >= need:
        return col
    target = "#FFFFFF" if contrast("#FFFFFF", bg) > contrast("#000000", bg) else "#000000"
    if isinstance(ink, str) and ink.startswith("#") and contrast(ink, bg) >= need:
        target = ink
    for k in range(1, 21):
        cand = mix(col, target, k * 0.05)
        if contrast(cand, bg) >= need:
            return cand
    return target


@dataclass
class Style:
    pack: dict
    seed: str
    density: str
    c: dict                      # colours
    t: dict                      # type scale in px (density applied)
    margin: int
    gap: int
    radius: int
    title_style: str
    card: str
    fonts: dict
    chrome: dict
    hero: dict
    photo_filter: str
    rng: Rng = field(repr=False, default=None)
    brand: dict = field(default_factory=dict)    # style.brand as given (name, logo_place, ...)
    logo: dict | None = None                     # loaded logo {bytes, mime, w, h, data_uri}; set by html.build
    preset: str | None = None
    icon_set: str = "house"                      # "house" | "lucide"
    icon_style: str = "soft"                     # "soft" | "badge" | "bare"
    icon_scale: float = 1.0
    auto_icons: bool = False
    connect_cards: str | None = None
    image_use: str = "standard"
    visual_qc: str = "warn"                      # "warn" | "strict" | "off"
    visual_min: int = 1
    visual_target: int | None = None
    visual_fail: int | None = None
    ink_free_max: float | None = None
    ler_max: float | None = None
    craft: str | None = None
    visual_share: float = 0.80
    word_limit: int | None = None
    live_talk: bool = False
    alternate: dict | None = None                # alternating slide palette (mixed-slate)
    msg_style: str = "bar"                       # key message: bar | rail | line | plain
    callout_style: str = ""                      # callouts without a tone of their own: "" | note | soft | outline
    bg_tone: str = "white"                       # paper: white | warm | cool
    interlude: bool = False                      # statement pages on the pack's dark hero ground
    chart_style: str = ""                        # charts without their own look: "" | grid | focus | labels
    variety: bool = False                        # a deck made new (style.variety): the page shapes older specs did not have
    stage: dict | None = None                    # depth behind dense pages (stage.py): {"kind": "mast", ...}
    title_align: str = "left"                    # left | center (style.title_align, else the pack's)
    private_flags: dict = field(default_factory=dict)
    private_warn: str = ""
    pitch_tpl: str | None = None                 # named pitch template id; None for every other deck

    @property
    def dark(self) -> bool:
        return bool(self.c.get("dark"))

    @property
    def coverage_target(self) -> float:
        return DENSITY[self.density]["coverage"]

    def series(self, i: int) -> str:
        s = self.c["series"]
        return s[i % len(s)]

    def font_css(self, role: str) -> str:
        stack = self.fonts.get(role) or self.fonts.get("body") or ["Arial"]
        generic = "serif" if role == "display" and any(
            f in ("Georgia", "Bodoni FLF", "Didot", "STZhongsong", "SimSun", "Times New Roman",
                  "Liberation Serif", "Noto Serif", "Noto Serif SC", "Noto Serif CJK SC",
                  "DE Serif CJK", "Instrument Serif", "IBM Plex Serif", "Source Serif 4",
                  "Newsreader", "Fraunces", "Playfair Display")
            for f in stack[:1]) else "sans-serif"
        return ", ".join(f"'{f}'" for f in stack) + f", {generic}"

    def office_font(self, role: str = "body") -> tuple[str, str]:
        f = self.fonts
        latin = f.get(f"office_{role}_latin") or f.get("office_latin", "Arial")
        ea = f.get(f"office_{role}_ea") or f.get("office_ea", "Microsoft YaHei")
        if role == "display":
            latin = f.get("office_display_latin") or latin
            ea = f.get("office_display_ea") or ea
        return latin, ea


def _apply_accent(c: dict, acc: str) -> None:
    c["accent"] = acc
    c["accent_ink"] = on_color(acc, light="#FFFFFF", dark="#081018")
    c["accent_soft"] = mix(acc, c["paper"], 0.86 if not c.get("dark") else 0.82)
    c["series"] = [acc] + [x for x in c["series"] if x.lower() != acc.lower()]


SERIF_FACES = ("Georgia", "Bodoni FLF", "Didot", "STZhongsong", "SimSun", "Times New Roman", "Liberation Serif",
               "Noto Serif", "Noto Serif SC", "Noto Serif CJK SC", "DE Serif CJK", "Instrument Serif", "IBM Plex Serif",
               "Source Serif 4", "Newsreader", "Fraunces", "Playfair Display", "Songti SC", "STSong", "FangSong", "KaiTi")
CJK_SANS = ["Noto Sans SC", "Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC", "HarmonyOS Sans SC"]


def sans_cjk(st: "Style") -> None:
    """A Chinese deck sets its Chinese in a sans face in titles and body, in every pack whose body is sans (a pack
    whose body text is serif is a serif look on purpose and keeps it). Serif display faces give way to the body
    stack, and the CJK sans faces come before any fallback, so Chrome never picks a serif CJK face."""
    body = list(st.fonts.get("body") or [])
    if body and body[0] in SERIF_FACES:
        return
    def fix(stack):
        latin = [f for f in stack if f not in SERIF_FACES and f not in CJK_SANS]
        if stack and stack[0] in CJK_SANS:      # the pack leads with a Chinese face on purpose: its digits and Latin come from it too
            return [stack[0], *latin, *[f for f in CJK_SANS if f != stack[0]]]
        return latin[:2] + CJK_SANS + latin[2:]
    fonts = dict(st.fonts)
    for role in ("body", "num"):
        if fonts.get(role):
            fonts[role] = fix(fonts[role])
    disp = fonts.get("display")
    if not disp or disp[0] in SERIF_FACES or any(f in SERIF_FACES for f in disp):
        fonts["display"] = list(fonts["body"])
        fonts.pop("office_display_latin", None)
        fonts.pop("office_display_ea", None)
    else:
        fonts["display"] = fix(disp)
    if fonts.get("office_ea") in SERIF_FACES or not fonts.get("office_ea"):
        fonts["office_ea"] = "Microsoft YaHei"
    st.fonts = fonts


# Seeded page-shape choices: key -> (the pack field that lists what the pack allows, the value when it lists nothing).
VARIETY = {"msg_style": ("msg_styles", "bar"), "callout_style": ("callout_styles", ""), "bg_tone": ("bg_tones", "white"),
           "interlude": ("interludes", False), "chart_style": ("chart_styles", ""), "margin_scale": ("margin_scales", 1.0)}
TONES = {"warm": "#FAF5EA", "cool": "#F0F4FA"}


def resolve(style_spec: dict | None, live_talk: bool = False) -> Style:
    s = dict(style_spec or {})
    preset_raw = s.get("preset")
    pack_raw = s.get("pack")
    preset = PR.get(preset_raw)
    if preset is None and pack_raw and not (PACK_DIR / f"{pack_raw}.json").exists():
        preset = PR.get(pack_raw)
    # When a caller names one of the new preset-backed packs directly (e.g. pack="consulting-light")
    # without setting preset, inherit its visual_qc and icon defaults, while leaving legacy packs
    # (consult, hw-report, huawei-red, etc.) untouched unless preset is explicitly set.
    implicit_preset = None
    if preset is None and pack_raw and pack_raw in PR.PRESETS and pack_raw not in ("consulting-red",):
        implicit_preset = PR.get(pack_raw)
    active_p = preset or implicit_preset

    pack_name = (
        (s["pack"] if pack_raw and (PACK_DIR / f"{pack_raw}.json").exists() else None)
        or (active_p["pack"] if active_p else None)
        or pack_raw
        or "consult"
    )
    pack = load_pack(pack_name)
    seed = str(s.get("seed", 1))
    rng = Rng(seed)
    if pack.get("classic") is not None and not s.get("variety"):
        # The pack's lists grew on 18 Dec 2026. A spec written before that names a seed and expects the page it always got:
        # only a style that says variety: true (every deck the studio makes new) picks from the wider lists.
        pack = {**{k: v for k, v in pack.items() if k not in {x[0] for x in VARIETY.values()}}, **pack["classic"]}
    priv_flags, priv_warn = {}, ""
    try:
        from .studio.private_style import apply_pack, report_flags
        from .studio.private_style import load as load_private
        from .studio.private_style import warning as private_warning
        ps = load_private()
        priv_warn = private_warning() or ""
        if ps:
            priv_flags = report_flags(ps)
            if not pack_raw:
                pack = apply_pack(copy.deepcopy(pack), ps)
    except Exception:
        pass
    density = s.get("density") or (preset.get("density") if preset else None) or pack.get("density", "standard")
    if density not in DENSITY:
        density = "standard"
    d = DENSITY[density]
    c = dict(pack.get("colors") or {})
    if active_p and active_p.get("colors"):
        c.update(active_p["colors"])
    for k, v in (
        ("paper", "#FFFFFF"), ("ink", "#111111"), ("muted", "#666666"),
        ("neutral", "#888888"), ("accent", "#111111"), ("accent2", "#666666"),
        ("good", "#1F7A4D"), ("bad", "#C8102E"), ("warn", "#D98E04"),
        ("card", "#FFFFFF"), ("line", "#DDDDDD"), ("accent_soft", "#EEEEEE"),
        ("card_line", "#E4E6EA"),
    ):
        c.setdefault(k, v)
    if not c.get("series"):
        c["series"] = [c["accent"]]
    # Page shape choices (see VARIETY): a pack lists what it allows, the seed picks, the spec's style wins.
    # A pack that lists nothing keeps the old page, so only the packs that opted in change.
    def choose(key: str, allowed: list | None = None):
        if s.get(key) not in (None, ""):
            return s[key]
        opts = allowed if allowed is not None else pack.get(VARIETY[key][0])
        return rng.pick(key, opts) if opts else VARIETY[key][1]
    msg_style = choose("msg_style")
    callout_style = choose("callout_style")
    bg_tone = choose("bg_tone")
    interlude = choose("interlude")
    chart_style = choose("chart_style")
    margin_scale = float(choose("margin_scale"))
    if bg_tone in TONES and not c.get("dark") and contrast(c["paper"], "#FFFFFF") < 1.15:
        old = c["paper"]
        c["paper"] = TONES[bg_tone]
        for k in ("muted", "neutral", "accent", "accent2", "good", "bad", "warn"):      # text colours keep 4.5:1 on the tinted paper
            if c.get(k) and contrast(c[k], old) >= 4.0:                                  # (a pale neutral is a bar colour, not text)
                c[k] = _readable(c[k], c["paper"], c["ink"], need=4.9)
    alternate = copy.deepcopy(pack.get("alternate")) if isinstance(pack.get("alternate"), dict) else None
    if s.get("accent"):
        _apply_accent(c, s["accent"])
        if alternate:
            _apply_accent(alternate, s["accent"])
    if s.get("palette") == "vivid":
        c["series"] = c["series"][:2] + ["#2F9E44", "#F08C00", "#7048E8", "#0CA678"] + c["series"][2:]
    hero = dict(pack.get("hero", {}))
    if active_p and active_p.get("hero"):
        hero.update(active_p["hero"])
    fonts = dict(pack.get("fonts") or {})
    if active_p and active_p.get("fonts"):
        fonts.update(active_p["fonts"])
    if not fonts.get("body"):
        fonts["body"] = ["Arial", "Microsoft YaHei"]
    if not fonts.get("display"):
        fonts["display"] = list(fonts["body"])
    brand = s.get("brand") if isinstance(s.get("brand"), dict) else {}
    if brand:
        from . import brand as BRAND
        BRAND.recolor(c, hero, brand)
        if alternate:
            BRAND.recolor(alternate, {}, brand)
        fonts = BRAND.apply_fonts(fonts, brand)
    base_type = dict(pack.get("type") or {})
    for k, v in (("title", 22), ("subtitle", 16), ("h3", 16), ("body", 14), ("small", 12), ("foot", 14), ("kpi", 22), ("big", 40)):
        base_type.setdefault(k, v)
    if active_p and active_p.get("type_overrides"):
        base_type.update(active_p["type_overrides"])
    t = {k: round(v * d["k"]) for k, v in base_type.items()}
    t["foot"] = max(t.get("foot", 14), 14)
    title_style = s.get("title_style") or (active_p.get("title_style") if active_p and active_p.get("title_style") else None) or rng.pick("title_style", pack.get("title_styles", ["plain"]))
    card = s.get("card") or (active_p.get("card") if active_p and active_p.get("card") else None) or rng.pick("card", pack.get("cards", ["filled"]))
    margin_px = int(s.get("margin") or (active_p.get("margin_override") if active_p and active_p.get("margin_override") else None) or round(pack.get("margin", 72) * margin_scale))
    icon_set = s.get("icon_set") or (active_p.get("icon_set") if active_p else None) or pack.get("icon_set", "house")
    if icon_set not in ("house", "lucide"):
        icon_set = "house"
    icon_style = s.get("icon_style") or (active_p.get("icon_style") if active_p else None) or pack.get("icon_style", "soft")
    if icon_style not in ("soft", "badge", "bare"):
        icon_style = "soft"
    icon_scale = float(s.get("icon_scale") or (active_p.get("icon_scale") if active_p else None) or pack.get("icon_scale", 1.0))
    if "auto_icons" in s and isinstance(s["auto_icons"], bool):
        auto_icons = s["auto_icons"]
    elif preset is not None and "auto_icons" in preset:
        auto_icons = bool(preset["auto_icons"])
    else:
        auto_icons = False
    is_live = bool(live_talk or s.get("live_talk"))
    visual_qc = s.get("visual_qc") or (active_p.get("visual_qc") if active_p else "warn")
    if is_live:
        visual_qc = "off"
    visual_min = 0 if is_live else int(s.get("visual_min", active_p.get("visual_min", 1) if active_p else 1))
    visual_target = None if is_live else s.get("visual_target", active_p.get("visual_target") if active_p else None)
    visual_fail = None if is_live else s.get("visual_fail", active_p.get("visual_fail") if active_p else None)
    ink_free_max = None if is_live else s.get("ink_free_max", active_p.get("ink_free_max") if active_p else None)
    ler_max = None if is_live else s.get("ler_max", active_p.get("ler_max") if active_p else None)
    raw_craft = None if is_live else (s.get("craft") if "craft" in s else (pack.get("craft") or (active_p.get("craft") if active_p else None)))
    craft = str(raw_craft) if raw_craft else None
    visual_share = 0.0 if is_live else float(s.get("visual_share", active_p.get("visual_share", 0.80) if active_p else 0.80))
    word_limit = s.get("word_limit") if "word_limit" in s else (active_p.get("word_limit") if preset else None)
    return Style(
        pack=pack, seed=seed, density=density, c=c, t=t,
        margin=margin_px, gap=int(round(pack.get("gap", 24) * d["gap"])),
        radius=int(pack.get("radius", 4)), title_style=title_style, card=card,
        fonts=fonts, chrome=dict(pack.get("chrome", {})), hero=hero,
        photo_filter=s.get("photo_filter") or pack.get("photo_filter", "none"), rng=rng, brand=dict(brand),
        preset=active_p["name"] if active_p else None,
        icon_set=icon_set, icon_style=icon_style, icon_scale=icon_scale,
        auto_icons=auto_icons,
        connect_cards=s.get("connect_cards") or (active_p.get("connect_cards") if active_p else None),
        image_use=active_p.get("image_use", "standard") if active_p else "standard",
        visual_qc=visual_qc, visual_min=visual_min,
        visual_target=int(visual_target) if visual_target is not None else None,
        visual_fail=int(visual_fail) if visual_fail is not None else None,
        ink_free_max=float(ink_free_max) if ink_free_max is not None else None,
        ler_max=float(ler_max) if ler_max is not None else None,
        craft=craft,
        visual_share=visual_share,
        word_limit=word_limit, live_talk=is_live, alternate=alternate,
        msg_style=msg_style, callout_style=callout_style, bg_tone=bg_tone, interlude=bool(interlude), chart_style=chart_style,
        variety=bool(s.get("variety")),
        stage={"kind": s["stage"]} if isinstance(s.get("stage"), str) else s.get("stage"),
        title_align=s.get("title_align") or pack.get("title_align") or "left",
        private_flags=priv_flags, private_warn=priv_warn,
    )


def slide_style(st: Style, slide_idx: int, layout: str = "auto") -> Style:
    """Per-slide style: supports alternating dark/cream slides in `mixed-slate` while keeping cover/closing dark."""
    if not st.alternate or layout in ("cover", "closing", "photo_kpi_overlay"):
        return st
    if slide_idx % 2 == 1:
        alt = copy.copy(st)
        alt.c = dict(st.alternate)
        return alt
    return st


def color_css_vars(st: Style) -> str:
    c = st.c
    acc_txt = _readable(c["accent"], c["paper"], c["ink"], 4.5)
    acc_soft_txt = _readable(c["accent"], c["accent_soft"], c["ink"], 4.5)
    lines = [f"--{k.replace('_', '-')}:{v};" for k, v in c.items() if isinstance(v, str)]
    lines += [
        f"--accent-text:{acc_txt};",
        f"--accent-on-soft:{acc_soft_txt};",
        f"--card-bg:{'rgba(255,255,255,0.08)' if st.card == 'glass' and st.dark else c['card']};",
    ]
    return "".join(lines)


def css_vars(st: Style) -> str:
    c = st.c
    lines = [color_css_vars(st)]
    for k, v in st.t.items():
        lines.append(f"--t-{k}:{v}px;")
    lines += [
        f"--m:{st.margin}px;", f"--gap:{st.gap}px;", f"--radius:{st.radius}px;",
        f"--title-weight:{int(st.pack.get('title_weight', 700))};",
        f"--f-display:{st.font_css('display')};", f"--f-body:{st.font_css('body')};",
        f"--f-num:{st.font_css('num')};",
        f"--hero-bg:{st.hero.get('bg', c['paper'])};", f"--hero-ink:{st.hero.get('ink', c['ink'])};",
        f"--hero-accent:{st.hero.get('accent', c['accent'])};",
    ]
    tokens = st.pack.get("tokens") or {}
    for k, v in tokens.items():
        lines.append(f"--{k}:{v};")
    grid = st.pack.get("grid") or {}
    if grid:
        lines.append(f"--g-mx:{int(grid.get('mx', st.margin))}px;--g-my:{int(grid.get('my', 72))}px;")
        lines.append(f"--g-gutter:{int(grid.get('gutter', st.gap))}px;--g-col:{int(grid.get('col', 120))}px;")
    return "".join(lines)
