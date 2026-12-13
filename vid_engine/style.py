"""Video style packs, brand overlay and editable theme resolution (colours, fonts, motion, contrast)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import presets

PACKS_DIR = Path(__file__).resolve().parent / "packs"
HEX_RX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def list_packs() -> list[dict]:
    out = []
    for p in sorted(PACKS_DIR.glob("*.json")):
        out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def pack_names() -> list[str]:
    return [p.stem for p in sorted(PACKS_DIR.glob("*.json"))]


def load_pack(name: str | None) -> dict:
    target = PACKS_DIR / f"{name or 'apple-reveal'}.json"
    if not target.is_file():
        raise ValueError(f"style.pack: unknown video pack '{name}' (available: {', '.join(pack_names())})")
    return json.loads(target.read_text(encoding="utf-8"))


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(c1: str, c2: str) -> float:
    if not (HEX_RX.match(c1 or "") and HEX_RX.match(c2 or "")):
        return 1.0
    a, b = sorted((luminance(c1), luminance(c2)))
    return (b + 0.05) / (a + 0.05)


def resolve(spec_style: dict | None) -> dict:
    """Merge pack defaults with `style.brand` and user-editable `style.theme`."""
    st = spec_style or {}
    pack = load_pack(st.get("pack") or "apple-reveal")
    colors = dict(pack["colors"])
    fonts = dict(pack["fonts"])
    motion = dict(pack["motion"])

    brand = st.get("brand") or {}
    if HEX_RX.match(str(brand.get("accent") or "")):
        colors["accent"] = brand["accent"]
    if HEX_RX.match(str(brand.get("accent2") or "")):
        colors["accent2"] = brand["accent2"]
    if brand.get("font") in presets.SAFE_FONTS:
        fonts["title"] = brand["font"]
        fonts["body"] = brand["font"]

    theme = st.get("theme") or {}
    for ck in ("bg", "surface", "ink", "muted", "accent", "accent2", "line"):
        if HEX_RX.match(str(theme.get(ck) or "")):
            colors[ck] = theme[ck]
    for fk, tk in (("title", "font_title"), ("body", "font_body"), ("caption", "font_caption")):
        val = theme.get(tk) or theme.get(fk)
        if val in presets.SAFE_FONTS:
            fonts[fk] = val
    for mk in ("default_motion", "default_transition", "caption_style"):
        if theme.get(mk):
            motion[mk] = theme[mk]
    if theme.get("bpm") is not None:
        try:
            motion["bpm"] = max(60, min(200, int(theme["bpm"])))
        except (TypeError, ValueError):
            pass

    return {
        "pack": pack["name"],
        "label": pack["label"],
        "colors": colors,
        "fonts": fonts,
        "motion": motion,
        "music": pack.get("music", "warm-piano"),
        "brand": {
            "name": str(brand.get("name") or "").strip(),
            "logo": str(brand.get("logo") or "").strip(),
            "logo_text": str(brand.get("logo_text") or "").strip()[:6],
            "accent": colors["accent"],
            "accent2": colors["accent2"],
        },
    }
