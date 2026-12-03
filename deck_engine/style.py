"""Style packs -> a resolved Style (tokens + art direction) -> CSS variables.

A pack is the governed part: palette roles, fonts, type scale, margins.
Art direction is the generated part: the seed picks title treatment, card treatment,
cover composition and image art from the options the pack allows.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .util import Rng, mix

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
        raise KeyError(f"unknown style pack '{name}'. Known: {[x['name'] for x in list_packs()]}")
    return json.loads(p.read_text(encoding="utf-8"))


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
    brand: dict = field(default_factory=dict)   # style.brand as given (name, logo_place, ...)
    logo: dict | None = None                     # loaded logo {bytes, mime, w, h, data_uri}; set by html.build
    title_align: str = "left"                    # left | center (style.title_align, else the pack's)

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
        stack = self.fonts.get(role) or self.fonts["body"]
        generic = "serif" if role == "display" and any(
            f in ("Georgia", "Bodoni FLF", "Didot", "STZhongsong", "SimSun", "Times New Roman") for f in stack[:1]) else "sans-serif"
        return ", ".join(f"'{f}'" for f in stack) + f", {generic}"

    def office_font(self, role: str = "body") -> tuple[str, str]:
        f = self.fonts
        latin = f.get(f"office_{role}_latin") or f.get("office_latin", "Arial")
        ea = f.get(f"office_{role}_ea") or f.get("office_ea", "Microsoft YaHei")
        if role == "display":
            latin = f.get("office_display_latin") or latin
            ea = f.get("office_display_ea") or ea
        return latin, ea


def resolve(style_spec: dict | None) -> Style:
    s = dict(style_spec or {})
    pack = load_pack(s.get("pack", "consult"))
    seed = str(s.get("seed", 1))
    rng = Rng(seed)
    density = s.get("density") or pack.get("density", "standard")
    if density not in DENSITY:
        density = "standard"
    d = DENSITY[density]
    c = dict(pack["colors"])
    if s.get("accent"):
        c["accent"] = s["accent"]
        c["accent_soft"] = mix(s["accent"], c["paper"], 0.88)
        c["series"] = [s["accent"]] + [x for x in c["series"] if x.lower() != s["accent"].lower()]
    if s.get("palette") == "vivid":
        # Leaders who want a fuller, more colourful page get extra categorical colours,
        # still as roles (series), never as random per-element colours.
        c["series"] = c["series"][:2] + ["#2F9E44", "#F08C00", "#7048E8", "#0CA678"] + c["series"][2:]
    hero = dict(pack.get("hero", {}))
    fonts = pack["fonts"]
    brand = s.get("brand") if isinstance(s.get("brand"), dict) else {}
    if brand:
        from . import brand as BRAND
        BRAND.recolor(c, hero, brand)
        fonts = BRAND.apply_fonts(fonts, brand)
    t = {k: round(v * d["k"]) for k, v in pack["type"].items()}
    t["foot"] = max(t["foot"], 14)
    title_style = s.get("title_style") or rng.pick("title_style", pack.get("title_styles", ["plain"]))
    card = s.get("card") or rng.pick("card", pack.get("cards", ["filled"]))
    return Style(
        pack=pack, seed=seed, density=density, c=c, t=t,
        margin=int(pack.get("margin", 72)), gap=int(round(pack.get("gap", 24) * d["gap"])),
        radius=int(pack.get("radius", 4)), title_style=title_style, card=card,
        fonts=fonts, chrome=dict(pack.get("chrome", {})), hero=hero,
        photo_filter=s.get("photo_filter") or pack.get("photo_filter", "none"), rng=rng, brand=dict(brand),
        title_align=s.get("title_align") or pack.get("title_align") or "left",
    )


def css_vars(st: Style) -> str:
    c = st.c
    lines = [f"--{k.replace('_', '-')}:{v};" for k, v in c.items() if isinstance(v, str)]
    for k, v in st.t.items():
        lines.append(f"--t-{k}:{v}px;")
    lines += [
        f"--m:{st.margin}px;", f"--gap:{st.gap}px;", f"--radius:{st.radius}px;",
        f"--title-weight:{int(st.pack.get('title_weight', 700))};",
        f"--f-display:{st.font_css('display')};", f"--f-body:{st.font_css('body')};",
        f"--f-num:{st.font_css('num')};",
        f"--hero-bg:{st.hero.get('bg', c['paper'])};", f"--hero-ink:{st.hero.get('ink', c['ink'])};",
        f"--hero-accent:{st.hero.get('accent', c['accent'])};",
        f"--card-bg:{'rgba(255,255,255,0.055)' if st.card == 'glass' else c['card']};",
    ]
    return "".join(lines)
