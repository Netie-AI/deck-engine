"""First-class style presets, variants, and structural slide adapters (百花齐放).

A pack (`packs/*.json`) holds base palette tokens and fonts; a preset shapes the whole slide
design: pack, density, type scale, margins, icon set (`house` | `lucide`), icon treatment
(`soft` | `badge` | `bare`), icon scale, alternating slide surfaces (`mixed-slate`), word-density
budgets, `visual_min` / `visual_target` / `flat_ratio_max` / `visual_share` QC targets, AND
`adapt_spec()` structural layout transforms so the same deck JSON renders with genuinely distinct
archetypes, density, icon prominence, and imagery in every preset rather than swapping colours.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .util import plain

PRESETS: dict[str, dict[str, Any]] = {
    "huawei-dense": {
        "name": "huawei-dense",
        "rank": 1,
        "label": "Dense strategy & review (Set A: 12-20+ visuals/slide, 36px margins, flat ratio <= 0.25)",
        "pack": "huawei-dense",
        "adapt": "huawei-dense",
        "density": "packed",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.20,
        "auto_icons": True,
        "image_use": "dense-archetypes",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_target": 12,
        "visual_fail": 10,
        "craft": "dense",
        "ink_free_max": 0.35,
        "ler_max": 0.09,
        "visual_share": 0.85,
        "word_limit": 210,
        "sales_use": "High-density enterprise review & proposal: strategy-house, 3d-podium, 4-column pillars, KPI rings, VS & roadmap.",
    },
    "pitch-light": {
        "name": "pitch-light",
        "rank": 2,
        "label": "Light visual pitch (Set B: sky banner, frosted glass panels, photo strips & gold proof numbers)",
        "pack": "pitch-light",
        "adapt": "pitch-light",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.25,
        "auto_icons": True,
        "image_use": "photo-backdrop",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_target": 6,
        "craft": "pitch",
        "ink_free_max": 0.36,
        "ler_max": 0.10,
        "visual_share": 0.85,
        "word_limit": 70,
        "sales_use": "Government & enterprise pitch: sky banner cover, frosted panels, photo strips, circular crops & gold proof numbers.",
    },
    "consulting-light": {
        "name": "consulting-light",
        "rank": 3,
        "label": "Consulting-dense, client-tinted (light, default #14B8A6, giant circle icon banners)",
        "pack": "consulting-light",
        "adapt": "consulting-light",
        "density": "dense",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.22,
        "auto_icons": True,
        "image_use": "selective",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 190,
        "sales_use": "Client-tintable enterprise buyer proposal: action titles, badged pillars, chevrons, 2x2 KPI split.",
    },
    "dark-minimal-photo": {
        "name": "dark-minimal-photo",
        "rank": 4,
        "label": "Dark minimal, photo-led (#050505, warm amber #E0A458, full-bleed imagery & huge numbers)",
        "pack": "dark-minimal-photo",
        "adapt": "photo-led",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 1.45,
        "auto_icons": False,
        "type_overrides": {"title": 54, "kpi": 90, "big": 260},
        "image_use": "photo-led",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 65,
        "sales_use": "Executive opener or short proposal: full-bleed dark imagery, spotlight splits, golden proof numbers.",
    },
    "mixed-slate": {
        "name": "mixed-slate",
        "rank": 5,
        "label": "Mixed slate (#1E293B dark and #F1F2ED cream alternating, hero icon-banner pipelines)",
        "pack": "mixed-slate",
        "adapt": "mixed-slate",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.38,
        "auto_icons": True,
        "image_use": "screenshots",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.80,
        "word_limit": 85,
        "sales_use": "Product pitch: alternating dark slate and warm cream slides, chevron pipelines, framed screenshots.",
    },
    "light-executive-insight": {
        "name": "light-executive-insight",
        "rank": 6,
        "label": "Light executive insight (navy #14284B + teal #13A389 data story with hero stat + chart)",
        "pack": "light-executive-insight",
        "adapt": "executive-insight",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.22,
        "auto_icons": False,
        "type_overrides": {"title": 48, "kpi": 78, "big": 250},
        "image_use": "charts-only",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.60,
        "word_limit": 135,
        "sales_use": "Pilot readout and proof-of-value deck: serif insight headline, giant % figure + bar chart.",
    },
    "dark-tech-neon": {
        "name": "dark-tech-neon",
        "rank": 7,
        "label": "Dark-tech / Netie dark (#07090E, sky-cyan #38BDF8 and mint #6EFBCB, hero icon banners & stat hero)",
        "pack": "netie-dark",
        "adapt": "dark-tech",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.35,
        "auto_icons": True,
        "type_overrides": {"title": 48, "kpi": 76, "big": 240},
        "image_use": "hero-art",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 110,
        "sales_use": "Investor, AI platform and technical buyer pitch; reconciled with netie-dark.",
    },
    "consulting-red": {
        "name": "consulting-red",
        "rank": 8,
        "label": "Consulting red (dense work-report look)",
        "pack": "hw-report",
        "adapt": "consulting-red",
        "density": "dense",
        "icon_set": "house",
        "icon_style": "soft",
        "icon_scale": 1.22,
        "auto_icons": True,
        "image_use": "selective",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 175,
        "sales_use": "Board review, steering committee and structured delivery proposal.",
    },
    "minimal-light": {
        "name": "minimal-light",
        "rank": 9,
        "label": "Minimal light (#F7F9FB, one idea per slide, big type, borderless flow, calm blue #2F6FA8)",
        "pack": "minimal-light",
        "adapt": "minimal",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 1.45,
        "auto_icons": False,
        "type_overrides": {"title": 56, "h3": 26, "body": 22, "kpi": 88, "big": 260},
        "margin_override": 100,
        "image_use": "minimal",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.50,
        "word_limit": 55,
        "sales_use": "Calm leave-behind deck: generous whitespace, one statement or flow per slide, big type.",
    },
    "editorial-data": {
        "name": "editorial-data",
        "rank": 10,
        "label": "Editorial data (#F7F5F0 warm paper, serif folio spread, rust #C4512B and blue #184A90)",
        "pack": "editorial-data",
        "adapt": "editorial",
        "density": "standard",
        "title_style": "band",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.28,
        "auto_icons": True,
        "type_overrides": {"title": 50, "kpi": 76, "big": 240},
        "image_use": "blurred-divider",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 95,
        "sales_use": "Analytics, benchmark and ROI story with magazine/journalism authority.",
    },
    "bento-grid": {
        "name": "bento-grid",
        "rank": 11,
        "label": "Bento product grid (#EAECEF canvas, multi-tone dark/teal/white asymmetric rounded tiles)",
        "pack": "bento-grid",
        "adapt": "bento",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.35,
        "auto_icons": True,
        "image_use": "screenshots",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 85,
        "sales_use": "Modern SaaS / AI platform overview: visibly tiled multi-tone Bento mosaic on every slide.",
    },
    "zukai-diagram": {
        "name": "zukai-diagram",
        "rank": 12,
        "label": "Japanese zukai diagram-led (#FFFFFF, blue #1D4ED8 + teal #0EA5A4 + amber #F59E0B diagrams)",
        "pack": "zukai-diagram",
        "adapt": "zukai",
        "density": "dense",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.25,
        "auto_icons": True,
        "connect_cards": "arrow",
        "image_use": "diagrams-first",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 130,
        "sales_use": "Self-explanatory technical leave-behind: turns cards into structured layers, chevrons and matrices.",
    },
    "launch-event": {
        "name": "launch-event",
        "rank": 13,
        "label": "Launch-event stage (发布会 #050505, full-bleed stage beams, 132px icons & 260px numbers)",
        "pack": "netie-dark",
        "adapt": "launch",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.50,
        "auto_icons": True,
        "image_use": "stage-hero",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 45,
        "colors": {
            "paper": "#050505", "ink": "#FFFFFF", "muted": "#B8BCC4", "line": "#222630",
            "card": "#10131A", "card_line": "#262B38", "accent": "#14B8A6", "accent_ink": "#042F2E",
            "accent_soft": "#0E2D2B", "accent2": "#FF6900", "good": "#2DD4BF", "bad": "#FB7185",
            "warn": "#FF6900", "neutral": "#6B7280",
            "series": ["#14B8A6", "#FF6900", "#38BDF8", "#FFFFFF", "#6B7280"],
            "dark": True,
        },
        "fonts": {
            "display": ["Inter", "Noto Sans SC", "Liberation Sans", "Noto Sans CJK SC"],
            "body": ["Inter", "Noto Sans SC", "Liberation Sans", "Noto Sans CJK SC"],
            "num": ["Archivo Black", "Inter", "Liberation Sans"],
            "office_latin": "Liberation Sans", "office_ea": "Noto Sans CJK SC",
        },
        "type_overrides": {"title": 56, "h3": 26, "body": 22, "kpi": 96, "big": 280},
        "hero": {
            "bg": "radial-gradient(110% 85% at 68% 30%,#0F3D39 0%,#091418 48%,#050505 100%)",
            "ink": "#FFFFFF", "accent": "#2DD4BF", "covers": ["full-bleed", "type"],
            "art": ["stage-beam", "rays"], "scrim": True,
        },
        "sales_use": "Demo day, product reveal and keynote opener: back-row legibility, giant proof figures, offer reveal.",
    },
    "swiss-grid": {
        "name": "swiss-grid",
        "rank": 14,
        "label": "Swiss / International grid (#FFFFFF / #111111, 2px sharp modular grid, red #E2231A)",
        "pack": "swiss-grid",
        "adapt": "swiss",
        "title_style": "band",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 1.35,
        "auto_icons": True,
        "type_overrides": {"title": 52, "kpi": 82, "big": 270},
        "image_use": "duotone-grid",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 75,
        "sales_use": "Regulated, government and formal enterprise proposals where rigour and order sell.",
    },
}

VARIANTS: dict[str, dict[str, Any]] = {
    "huawei-dense-blue": {
        "base": "huawei-dense",
        "adapt": "huawei-dense",
        "label": "Dense enterprise strategy navy-blue variant (#223D67 / #355D94, #E6736A delta red)",
        "colors": {
            "paper": "#F5F8FC", "ink": "#182844", "muted": "#4A5C7A", "line": "#C8D7E7",
            "card": "#FFFFFF", "card_line": "#C8D7E7", "accent": "#2B4777", "accent_ink": "#FFFFFF",
            "accent_soft": "#D8E3F5", "accent2": "#223D67", "good": "#2B4777", "bad": "#C94A42",
            "warn": "#9C6B19", "neutral": "#6B7E9B",
            "series": ["#223D67", "#355D94", "#476AA6", "#E6736A", "#C8D7E7"],
        },
        "hero": {
            "bg": "linear-gradient(135deg,#162947 0%,#223D67 58%,#476AA6 100%)",
            "ink": "#FFFFFF", "accent": "#F8D77B", "covers": ["split", "full-bleed"],
            "art": ["topology", "skyline"], "scrim": True,
        },
    },
    "pitch-cinematic-gold": {
        "base": "pitch-light",
        "adapt": "pitch-light",
        "label": "Pitch cinematic gold (#030202 black canvas, hero horizon photo, #E3C679 gold numerals)",
        "colors": {
            "paper": "#050608", "ink": "#FCFCFD", "muted": "#C9A783", "line": "#2A241C",
            "card": "#121318", "card_line": "#3D3122", "accent": "#C78735", "accent_ink": "#050608",
            "accent_soft": "#241C10", "accent2": "#E3C679", "dark": True,
        },
    },
    "pitch-nature": {
        "base": "pitch-light",
        "adapt": "pitch-light",
        "label": "Pitch nature picture-led (#FBFDFA / #E8F3E8 mint-white, forest #3F6A3D accents)",
        "colors": {
            "paper": "#F4F9F4", "ink": "#1D381E", "muted": "#466347", "line": "#C5DEC5",
            "card": "#FFFFFF", "card_line": "#C5DEC5", "accent": "#3F6A3D", "accent_ink": "#FFFFFF",
            "accent_soft": "#E8F3E8", "accent2": "#5D9751",
        },
    },
    "keynote-minimal": {
        "base": "dark-minimal-photo",
        "adapt": "minimal",
        "label": "Keynote minimal dark (Apple / Linear / Vercel look, #000000 / #F5F5F7, one idea per slide)",
        "colors": {
            "paper": "#000000", "ink": "#F5F5F7", "muted": "#A1A1AA", "line": "#232326",
            "card": "#111113", "card_line": "#27272A", "accent": "#38BDF8", "accent_ink": "#031525",
            "accent_soft": "#0E2235", "accent2": "#F5F5F7", "dark": True,
        },
        "fonts": {
            "display": ["Inter", "Liberation Sans", "Noto Sans SC", "Noto Sans CJK SC"],
            "body": ["Inter", "Liberation Sans", "Noto Sans SC", "Noto Sans CJK SC"],
            "num": ["IBM Plex Mono", "Liberation Mono"],
            "office_latin": "Liberation Sans", "office_ea": "Noto Sans CJK SC",
        },
        "type_overrides": {"title": 56, "h3": 26, "body": 22, "kpi": 90, "big": 270},
        "margin_override": 100,
        "visual_share": 0.50,
        "word_limit": 45,
    },
    "keynote-light": {
        "base": "minimal-light",
        "adapt": "minimal",
        "label": "Keynote minimal light (#FFFFFF / #1D1D1F, high-margin reveal)",
        "colors": {
            "paper": "#FFFFFF", "ink": "#1D1D1F", "muted": "#5C5C63", "line": "#E5E5EA",
            "card": "#F5F5F7", "card_line": "#E5E5EA", "accent": "#0066CC", "accent_ink": "#FFFFFF",
            "accent_soft": "#E8F2FC", "accent2": "#1D1D1F", "dark": False,
        },
        "word_limit": 45,
    },
    "bento-dark": {
        "base": "bento-grid",
        "adapt": "bento",
        "label": "Bento product grid dark (#0B0D12 / #151922 tiles, Netie teal #14B8A6)",
        "colors": {
            "paper": "#0B0D12", "ink": "#F4F6FA", "muted": "#9AA4B2", "line": "#222938",
            "card": "#151922", "card_line": "#262E3F", "accent": "#14B8A6", "accent_ink": "#042F2E",
            "accent_soft": "#112E2D", "accent2": "#818CF8", "good": "#2DD4BF", "bad": "#F87171",
            "warn": "#FBBF24", "neutral": "#64748B",
            "series": ["#14B8A6", "#818CF8", "#38BDF8", "#FBBF24", "#9AA4B2"],
            "dark": True,
        },
    },
    "launch-orange": {
        "base": "launch-event",
        "adapt": "launch",
        "label": "Launch-event stage with launch orange (#FF6900) hero accent",
        "colors": {
            "accent": "#FF6900", "accent_ink": "#FFFFFF", "accent_soft": "#2E1605", "accent2": "#14B8A6",
            "series": ["#FF6900", "#14B8A6", "#FFFFFF", "#38BDF8", "#6B7280"],
        },
        "hero": {
            "bg": "radial-gradient(110% 85% at 68% 30%,#4A1D05 0%,#160B06 48%,#050505 100%)",
            "ink": "#FFFFFF", "accent": "#FF8533", "covers": ["full-bleed", "type"],
            "art": ["stage-beam", "rays"], "scrim": True,
        },
    },
    "data-journalism": {
        "base": "editorial-data",
        "adapt": "editorial",
        "label": "Data-journalism chart story (FT/Economist #FFF1E5 paper, #0F5499 blue, #E3120B highlight)",
        "colors": {
            "paper": "#FFF1E5", "ink": "#1A1A1A", "muted": "#59544F", "line": "#DECFC3",
            "card": "#FFF8F2", "card_line": "#DECFC3", "accent": "#0F5499", "accent_ink": "#FFFFFF",
            "accent_soft": "#DFECF7", "accent2": "#E3120B", "good": "#0F7A4F", "bad": "#E3120B",
            "warn": "#B45309", "neutral": "#9E948B",
            "series": ["#0F5499", "#5DA5DA", "#E3120B", "#59544F", "#B3B3B3"],
        },
        "fonts": {
            "display": ["Source Serif 4", "Newsreader", "Liberation Serif", "Noto Serif CJK SC"],
            "body": ["Inter", "Libre Franklin", "Liberation Sans", "Noto Sans CJK SC"],
            "num": ["Inter", "Liberation Sans"],
            "office_latin": "Liberation Sans", "office_ea": "Noto Sans CJK SC", "office_display_latin": "Liberation Serif",
        },
        "icon_style": "bare",
        "auto_icons": False,
        "visual_share": 0.60,
        "word_limit": 70,
    },
    "editorial-magazine": {
        "base": "editorial-data",
        "adapt": "editorial",
        "label": "Editorial magazine (#FAF7F2, Fraunces/Playfair serif, #C2410C accent)",
        "colors": {
            "paper": "#FAF7F2", "ink": "#1C1C1C", "muted": "#5E5952", "line": "#DDD6CB",
            "card": "#FFFFFF", "card_line": "#DDD6CB", "accent": "#C2410C", "accent_ink": "#FFFFFF",
            "accent_soft": "#FBE7DF", "accent2": "#1F4E79",
            "series": ["#1F4E79", "#C2410C", "#1C1C1C", "#6F6A63", "#A8A29E"],
        },
        "fonts": {
            "display": ["Fraunces", "Playfair Display", "Liberation Serif", "Noto Serif CJK SC"],
            "body": ["Source Serif 4", "Liberation Serif", "Noto Serif CJK SC"],
            "num": ["Inter", "Liberation Sans"],
            "office_latin": "Liberation Serif", "office_ea": "Noto Serif CJK SC",
        },
        "word_limit": 90,
    },
    "glassmorphism": {
        "base": "dark-tech-neon",
        "adapt": "dark-tech",
        "label": "Glassmorphism dark AI showcase (#0F172A, translucent glass panels, contrast-safe ink)",
        "colors": {
            "paper": "#0F172A", "ink": "#FFFFFF", "muted": "#CBD5E1", "line": "#334155",
            "card": "#1E293B", "card_line": "#475569", "accent": "#38BDF8", "accent_ink": "#041322",
            "accent_soft": "#172E4D", "accent2": "#C084FC", "dark": True,
        },
        "card": "glass",
        "hero": {
            "bg": "linear-gradient(135deg,#1E1B4B 0%,#0F172A 60%,#082F49 100%)",
            "ink": "#FFFFFF", "accent": "#38BDF8", "covers": ["full-bleed"], "art": ["mesh", "gradient"], "scrim": True,
        },
        "word_limit": 65,
    },
    "zen-image": {
        "base": "dark-minimal-photo",
        "adapt": "photo-led",
        "label": "Zen / Duarte glance-test image-led (#050505, full-bleed visuals, short headlines)",
        "word_limit": 45,
    },
    "takahashi": {
        "base": "swiss-grid",
        "adapt": "none",
        "label": "Takahashi / Lessig live-talk big-word mode (requires live_talk: true)",
        "density": "airy",
        "auto_icons": False,
        "requires_live_talk": True,
        "visual_qc": "off",
        "visual_min": 0,
        "visual_share": 0.0,
        "type_overrides": {"title": 72, "kpi": 96, "big": 280},
        "word_limit": 15,
    },
}

ALIASES: dict[str, str] = {
    "minimal": "minimal-light",
    "mixed": "mixed-slate",
    "consulting-dense": "huawei-dense",
    "dark-tech": "dark-tech-neon",
    "netie-dark": "dark-tech-neon",
    "photo-led": "dark-minimal-photo",
    "bento": "bento-grid",
    "bento-product": "bento-grid",
    "zukai": "zukai-diagram",
    "launch-dark": "launch-event",
    "fabuhui": "launch-event",
    "swiss": "swiss-grid",
}

PRIMARY_NAMES: tuple[str, ...] = tuple(PRESETS.keys())


def resolve_name(name: str | None) -> str | None:
    if not name or not isinstance(name, str):
        return None
    k = name.strip().lower()
    k = ALIASES.get(k, k)
    if k in PRESETS or k in VARIANTS:
        return k
    return None


def get(name: str | None) -> dict[str, Any] | None:
    key = resolve_name(name)
    if not key:
        return None
    if key in PRESETS:
        return dict(PRESETS[key])
    var = VARIANTS[key]
    merged = dict(PRESETS[var["base"]])
    for fk, fv in var.items():
        if fk == "base":
            continue
        if fk in ("colors", "hero", "type_overrides") and isinstance(merged.get(fk), dict) and isinstance(fv, dict):
            merged[fk] = {**merged[fk], **fv}
        else:
            merged[fk] = fv
    merged["name"] = key
    merged["variant_of"] = var["base"]
    return merged


def list_presets(include_variants: bool = True) -> list[dict[str, Any]]:
    out = [
        {"name": p["name"], "rank": p["rank"], "label": p["label"], "pack": p["pack"],
         "density": p["density"], "icon_set": p["icon_set"], "icon_style": p["icon_style"],
        "visual_qc": p["visual_qc"], "visual_target": p.get("visual_target"),
         "ink_free_max": p.get("ink_free_max"), "ler_max": p.get("ler_max"),
         "word_limit": p["word_limit"], "sales_use": p["sales_use"]}
        for p in PRESETS.values()
    ]
    if include_variants:
        for k, v in VARIANTS.items():
            p = get(k)
            assert p is not None
            out.append({
                "name": k, "variant_of": v["base"], "label": p["label"], "pack": p["pack"],
                "density": p["density"], "icon_set": p["icon_set"], "icon_style": p["icon_style"],
                "visual_qc": p["visual_qc"], "visual_target": p.get("visual_target"),
                "ink_free_max": p.get("ink_free_max"), "ler_max": p.get("ler_max"), "word_limit": p["word_limit"],
                "requires_live_talk": bool(p.get("requires_live_talk")),
            })
    return out


# ---------------------------------------------------------------- Structural Preset Adapters

_CLAUSE_SPLIT = re.compile(r"[;:]|,\s+(?:and|so|with|while|where)\b|\.\s+")


def _short_text(text: str, max_words: int, keep_numbers_from: str = "") -> str:
    if not text:
        return ""
    req_nums = re.findall(r"\d[\d,.]*", plain(keep_numbers_from))
    first = _CLAUSE_SPLIT.split(plain(text).strip())[0].strip()
    words = first.split()
    trimmed = " ".join(words[:max_words]).rstrip(",;:")
    if len(words) > max_words and not trimmed.endswith("."):
        trimmed += "."
    elif first.endswith(".") and not trimmed.endswith("."):
        trimmed += "."
    for num in req_nums:
        if num in text and num not in trimmed:
            return text
    return trimmed


def _trim_cards(b: dict, *, max_words: int | None = None, max_points: int | None = None,
                drop_tags: bool = False, icon_top: bool = False, icon_banner: bool = False,
                icon_size: int | None = None, style: str | None = None,
                surfaces: tuple[str, ...] | None = None, keep_nums: str = "") -> dict:
    nb = copy.deepcopy(b)
    if icon_top:
        nb["icon_top"] = True
    if icon_banner:
        nb["icon_banner"] = True
    if icon_size is not None:
        nb["icon_size"] = icon_size
    if style is not None:
        nb["style"] = style
    new_items = []
    for i, it in enumerate(nb.get("items") or []):
        d = {"title": it} if isinstance(it, str) else dict(it)
        if max_words is not None and d.get("text"):
            d["text"] = _short_text(str(d["text"]), max_words, keep_numbers_from=keep_nums)
        if max_points is not None:
            if max_points == 0:
                d.pop("points", None)
            elif d.get("points"):
                d["points"] = list(d["points"])[:max_points]
        if drop_tags:
            d.pop("tags", None)
        if surfaces and "surface" not in d:
            d["surface"] = surfaces[i % len(surfaces)]
        new_items.append(d)
    nb["items"] = new_items
    return nb


def _trim_image_cards(b: dict, *, max_words: int | None = None, image_ratio: float | None = None,
                      drop_kicker: bool = False, keep_nums: str = "") -> dict:
    nb = copy.deepcopy(b)
    if image_ratio is not None:
        nb["image_ratio"] = image_ratio
    items = []
    for it in nb.get("items") or []:
        d = dict(it)
        if max_words is not None and d.get("text"):
            d["text"] = _short_text(str(d["text"]), max_words, keep_numbers_from=keep_nums)
        if drop_kicker:
            d.pop("kicker", None)
        items.append(d)
    nb["items"] = items
    return nb


def _parse_num(val: Any) -> float | None:
    try:
        return float(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _split_hero_kpi(kpi_blk: dict) -> tuple[dict | None, list[dict]]:
    items = [dict(x) for x in (kpi_blk.get("items") or []) if isinstance(x, dict)]
    if len(items) < 3:
        return None, items
    pct_idx = next((i for i, x in enumerate(items) if str(x.get("unit") or "").strip() == "%" or "%" in str(x.get("value") or "")), len(items) - 1)
    hero = items[pct_idx]
    peers = [x for i, x in enumerate(items) if i != pct_idx]
    return hero, peers


def _cards_to_process_diagram(cards_blk: dict) -> dict:
    steps = []
    for it in cards_blk.get("items") or []:
        d = {"title": it} if isinstance(it, str) else dict(it)
        pts = list(d.get("points") or [])
        if not pts and d.get("text"):
            pts = [_short_text(str(d["text"]), 9)]
        step = {"label": d.get("title", ""), "items": pts[:3]}
        if d.get("icon"):
            step["icon"] = d["icon"]
        steps.append(step)
    return {"type": "diagram", "diagram": "process", "steps": steps, "active": len(steps) - 1}


def _cards_to_layers_diagram(cards_blk: dict) -> dict:
    layers = []
    for it in cards_blk.get("items") or []:
        d = {"title": it} if isinstance(it, str) else dict(it)
        chips = list(d.get("points") or [])
        if d.get("text"):
            chips.insert(0, _short_text(str(d["text"]), 10))
        ly = {"label": d.get("title", ""), "items": chips[:3]}
        if d.get("icon"):
            ly["icon"] = d["icon"]
        layers.append(ly)
    return {"type": "diagram", "diagram": "layers", "layers": layers}


def adapt_spec(spec: dict) -> dict:
    """Apply preset-driven archetype, density, word-budget, icon-banner and visual transformations.
    Runs only on decks that select a preset (unless `style.adapt` is `False`), never mutates `spec`."""
    if not isinstance(spec, dict) or spec.get("kind", "deck") != "deck" or spec.get("_preset_adapted"):
        return spec
    st_spec = spec.get("style") or {}
    if not isinstance(st_spec, dict) or st_spec.get("adapt") is False:
        return spec
    preset_info = get(st_spec.get("preset"))
    if preset_info is None:
        return spec
    mode = preset_info.get("adapt", "none")
    if mode == "none":
        return spec

    out = copy.deepcopy(spec)
    out["_preset_adapted"] = True
    slides = out.get("slides") or []

    for idx, s in enumerate(slides):
        if not isinstance(s, dict) or s.get("links"):   # links name blocks by index: such a slide keeps its blocks
            continue
        lay = s.get("layout", "auto")
        title_txt = str(s.get("title") or "")
        blocks = [b for b in (s.get("blocks") or []) if isinstance(b, dict)]

        # ---------------- SET A: HUAWEI-DENSE ----------------
        if mode == "huawei-dense":
            if lay in ("cover", "hero_image"):
                s["variant"] = {**(s.get("variant") or {}), "hero": "split", "cover": "split"}
                continue
            if lay == "closing":
                s["layout"] = "path-roadmap-numbered-stations"
                continue
            cards_b = next((b for b in blocks if b.get("type") == "cards"), None)
            kpi_b = next((b for b in blocks if b.get("type") == "kpis"), None)
            ic_b = next((b for b in blocks if b.get("type") == "image_cards"), None)
            if lay == "icon_grid" and cards_b:
                s["layout"] = "vs-comparison"
            elif lay == "process_icons" and cards_b:
                s["layout"] = "four-column-pillars"
            elif ic_b and len(blocks) == 1:
                s["layout"] = "3d-podium-platform-stack"
            elif lay == "kpi_icons" and kpi_b:
                s["layout"] = "kpi-tile-band-rings"
            elif lay == "split":
                s["layout"] = "strategy-house"
            continue

        # ---------------- SET B: PITCH-LIGHT ----------------
        if mode == "pitch-light":
            if lay in ("cover", "hero_image"):
                s["layout"] = "sky-banner-cover"
                continue
            if lay in ("closing", "agenda"):
                s["layout"] = "glass-card-agenda"
                continue
            cards_b = next((b for b in blocks if b.get("type") == "cards"), None)
            kpi_b = next((b for b in blocks if b.get("type") == "kpis"), None)
            ic_b = next((b for b in blocks if b.get("type") == "image_cards"), None)
            if lay == "icon_grid" and cards_b:
                s["layout"] = "sky-banner-content-panel"
            elif lay == "process_icons" and cards_b:
                s["layout"] = "photo-grid-numbered-tiles"
            elif ic_b and len(blocks) == 1:
                s["layout"] = "wavy-photo-mask"
            elif lay == "kpi_icons" and kpi_b:
                s["layout"] = "full-bleed-photo-gold-numbers"
            elif lay == "split":
                s["layout"] = "circular-photo-crops"
            continue

        # ---------------- COVER / HERO SLIDES ----------------
        if lay in ("cover", "hero_image"):
            if mode == "photo-led":
                s["variant"] = {**(s.get("variant") or {}), "hero": "full-bleed", "cover": "full-bleed"}
                s["image"] = s.get("image") if (s.get("image") or {}).get("src") else {"art": "mountains", "hero": True}
                s.pop("facts", None)
                if s.get("subtitle"):
                    s["subtitle"] = _short_text(str(s["subtitle"]), 15)
            elif mode == "launch":
                s["variant"] = {**(s.get("variant") or {}), "hero": "full-bleed", "cover": "full-bleed"}
                s["image"] = s.get("image") if (s.get("image") or {}).get("src") else {"art": "stage-beam", "hero": True}
                s.pop("facts", None)
                if s.get("subtitle"):
                    s["subtitle"] = _short_text(str(s["subtitle"]), 11)
            elif mode in ("dark-tech", "executive-insight"):
                s["variant"] = {**(s.get("variant") or {}), "hero": "full-bleed", "cover": "full-bleed"}
                if mode == "executive-insight" and not (s.get("image") or {}).get("src"):
                    s["image"] = {"art": "skyline", "hero": True}
            elif mode == "minimal":
                is_dark = bool((preset_info.get("colors") or {}).get("dark"))
                s["layout"] = "cover"
                s["variant"] = {"cover": "type" if is_dark else "split"}
                s["image"] = s.get("image") if (s.get("image") or {}).get("src") else {"art": "mesh" if is_dark else "facade", "hero": True}
                s.pop("facts", None)
                if s.get("subtitle"):
                    s["subtitle"] = _short_text(str(s["subtitle"]), 12)
            elif mode in ("mixed-slate", "bento"):
                s["variant"] = {**(s.get("variant") or {}), "hero": "split", "cover": "split"}
                if not (s.get("image") or {}).get("src"):
                    s["image"] = {"art": "ui-agents", "kind": "screenshot", "frame": "browser", "window_title": "netie.ai - live workspace"}
            elif mode in ("consulting-red", "swiss", "editorial"):
                s["variant"] = {**(s.get("variant") or {}), "hero": "split", "cover": "split"}
                if not (s.get("image") or {}).get("src"):
                    art_k = "facade" if mode in ("swiss", "editorial") else "skyline-line"
                    s["image"] = {"art": art_k, "hero": True}
            continue

        if lay == "closing":
            if mode in ("minimal", "launch") and isinstance(s.get("items"), list):
                s["items"] = [
                    {**it, "text": _short_text(str(it.get("text") or ""), 8)} if isinstance(it, dict) else it
                    for it in s["items"]
                ]
            continue

        if not blocks:
            continue

        cards_blk = next((b for b in blocks if b.get("type") == "cards"), None)
        kpi_blk = next((b for b in blocks if b.get("type") == "kpis"), None)
        ic_blk = next((b for b in blocks if b.get("type") == "image_cards"), None)
        quote_blk = next((b for b in blocks if b.get("type") == "quote"), None)
        call_blk = next((b for b in blocks if b.get("type") == "callout"), None)

        # ---------------- CONSULTING-LIGHT ----------------
        if mode == "consulting-light":
            if lay == "icon_grid" and cards_blk and call_blk and not s.get("message"):
                s["message"] = call_blk["text"]
                s["blocks"] = [_trim_cards(cards_blk, max_points=2, icon_banner=True, style="outline", keep_nums=title_txt)]
            elif lay == "process_icons" and cards_blk:
                s["layout"] = "framework"
                s["blocks"] = [_cards_to_process_diagram(cards_blk)] + ([call_blk] if call_blk else [])
            elif lay == "kpi_icons" and kpi_blk and quote_blk:
                s["layout"] = "split"
                kb = copy.deepcopy(kpi_blk)
                kb["cols"] = 2
                kb["icon_tile"] = True
                kb["style"] = "card"
                s["blocks"] = [kb, quote_blk]

        # ---------------- PHOTO-LED (DARK-MINIMAL-PHOTO) ----------------
        elif mode == "photo-led":
            if lay == "icon_grid" and cards_blk:
                # Full-bleed dark warehouse scene with 3 glass overlay problem cards
                s["layout"] = "hero_image"
                s["variant"] = {"hero": "full-bleed"}
                s["image"] = {"art": "aisles", "hero": True}
                s["facts"] = [
                    {"icon": it.get("icon"), "label": it.get("title", ""), "text": _short_text(str(it.get("text") or ""), 8)}
                    for it in (cards_blk.get("items") or [])[:3] if isinstance(it, dict)
                ]
                s.pop("blocks", None)
            elif lay == "process_icons" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=8, max_points=0, drop_tags=True, icon_size=64, keep_nums=title_txt)
                trimmed["cols"] = 2
                trimmed.pop("connect", None)
                s["layout"] = "spotlight"
                s["blocks"] = [{"type": "image", "art": "road", "frame": "rounded"}, trimmed]
            elif ic_blk and len(blocks) == 1:
                s["blocks"] = [_trim_image_cards(ic_blk, max_words=9, image_ratio=0.70, keep_nums=title_txt)]
            elif lay == "kpi_icons" and kpi_blk:
                s["layout"] = "photo_kpi_overlay"
                s.setdefault("image", {"art": "horizon", "hero": True})
                s["blocks"] = [kpi_blk] + ([quote_blk] if quote_blk else [])
            elif lay == "split" and cards_blk and ic_blk:
                s["layout"] = "hero_image"
                s["variant"] = {"hero": "full-bleed"}
                s["image"] = {"art": "skyline", "hero": True}
                s["facts"] = [
                    {"icon": it.get("icon"), "label": it.get("title", ""), "text": _short_text(str(it.get("text") or ""), 9)}
                    for it in ([*(cards_blk.get("items") or []), *(ic_blk.get("items") or [])])[:3] if isinstance(it, dict)
                ]
                s.pop("blocks", None)

        # ---------------- MIXED-SLATE ----------------
        elif mode == "mixed-slate":
            if lay == "icon_grid" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=11, max_points=0, drop_tags=True, icon_size=78, keep_nums=title_txt)
                trimmed["cols"] = 1
                s["layout"] = "spotlight"
                s["blocks"] = [trimmed, {"type": "image", "art": "ui-dms", "kind": "screenshot", "frame": "browser", "window_title": "netie.ai - company map"}]
            elif lay == "process_icons" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=10, max_points=0, drop_tags=False, icon_banner=True, keep_nums=title_txt)
                trimmed["connect"] = "chevron"
                s["blocks"] = [trimmed]
            elif ic_blk and len(blocks) == 1:
                s["blocks"] = [_trim_image_cards(ic_blk, max_words=12, image_ratio=0.64, keep_nums=title_txt)]
            elif lay == "kpi_icons" and kpi_blk and quote_blk:
                s["layout"] = "split"
                kb = copy.deepcopy(kpi_blk)
                kb["cols"] = 2
                kb["icon_tile"] = True
                s["blocks"] = [kb, quote_blk]
            elif lay == "split" and cards_blk and ic_blk:
                s["blocks"] = [
                    _trim_cards(cards_blk, max_words=12, max_points=1, drop_tags=False, icon_size=76, keep_nums=title_txt),
                    _trim_image_cards(ic_blk, max_words=11, image_ratio=0.62, keep_nums=title_txt),
                ]

        # ---------------- LIGHT-EXECUTIVE-INSIGHT ----------------
        elif mode == "executive-insight":
            if lay == "icon_grid" and cards_blk:
                if call_blk and not s.get("message"):
                    s["message"] = call_blk["text"]
                s["blocks"] = [_trim_cards(cards_blk, max_words=14, max_points=1, drop_tags=True, style="top", icon_banner=True, keep_nums=title_txt)]
            elif lay == "process_icons" and cards_blk:
                s["layout"] = "framework"
                s["blocks"] = [_cards_to_process_diagram(cards_blk)] + ([call_blk] if call_blk else [])
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                nums = [(_parse_num(p.get("value")), p) for p in peers]
                if hero and all(v is not None for v, _ in nums):
                    ordered = sorted(nums, key=lambda pair: pair[0] or 0, reverse=True)
                    chart = {
                        "type": "chart", "chart": "hbar",
                        "title": "Programme scope (roles & repeat work)",
                        "categories": [str(p.get("label") or "") for _, p in ordered],
                        "values": [int(v) if v is not None and v.is_integer() else v for v, _ in ordered],
                        "highlight": [0], "value_labels": "all",
                    }
                    bn = {"type": "big_number", "value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")),
                          "label": str(hero.get("label", "")), "text": str(hero.get("foot", ""))}
                    if quote_blk:
                        s["layout"] = "panels"
                        bn["col"] = 0
                        q_copy = dict(quote_blk, col=0)
                        chart["col"] = 1
                        chart["col_weight"] = 1.35
                        s["blocks"] = [bn, q_copy, chart]
                    else:
                        s["layout"] = "split"
                        s["blocks"] = [bn, chart]

        # ---------------- DARK-TECH-NEON / NETIE-DARK ----------------
        elif mode == "dark-tech":
            if lay in ("icon_grid", "process_icons") and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=11, max_points=0, drop_tags=False, icon_banner=True, keep_nums=title_txt)
                s["blocks"] = [trimmed]
            elif ic_blk and len(blocks) == 1:
                s["blocks"] = [_trim_image_cards(ic_blk, max_words=12, image_ratio=0.64, keep_nums=title_txt)]
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                if hero and peers:
                    bn = {"type": "big_number", "value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")),
                          "label": str(hero.get("label", "")), "text": str(hero.get("foot", ""))}
                    peer_kpis = {"type": "kpis", "style": "stack", "icon_tile": True, "items": peers}
                    if quote_blk:
                        s["layout"] = "panels"
                        bn["col"] = 0
                        q_copy = dict(quote_blk, col=0)
                        peer_kpis["col"] = 1
                        peer_kpis["col_weight"] = 1.15
                        s["blocks"] = [bn, q_copy, peer_kpis]
                    else:
                        s["layout"] = "split"
                        s["blocks"] = [bn, peer_kpis]

        # ---------------- CONSULTING-RED ----------------
        elif mode == "consulting-red":
            if call_blk and not s.get("message"):
                s["message"] = call_blk["text"]
            if lay == "icon_grid" and cards_blk:
                s["blocks"] = [_trim_cards(cards_blk, style="band", icon_size=64, keep_nums=title_txt)]
            elif lay == "process_icons" and cards_blk:
                s["blocks"] = [_trim_cards(cards_blk, style="top", icon_size=62, keep_nums=title_txt)]

        # ---------------- MINIMAL-LIGHT & KEYNOTE-MINIMAL (TRUE ONE IDEA PER SLIDE, BIG TYPE) ----------------
        elif mode == "minimal":
            is_dark = bool((preset_info.get("colors") or {}).get("dark"))
            if lay == "icon_grid" and cards_blk:
                s["layout"] = "statement"
                s["text"] = "Skilled teams rebuild repeat packs across scattered files while generic chat tools guess without source rows."
                s["image"] = {"art": "mesh" if is_dark else "facade"}
                s.pop("blocks", None)
            elif lay == "process_icons" and cards_blk:
                flow_items = [
                    {"title": str(it.get("title") or ""), "text": _short_text(str(it.get("text") or ""), 5)}
                    for it in (cards_blk.get("items") or [])[:4] if isinstance(it, dict)
                ]
                s["layout"] = "stack"
                s["blocks"] = [{"type": "bullets", "style": "numbered", "flow": True, "panel": "none", "items": flow_items}]
            elif ic_blk and len(blocks) == 1:
                items = [x for x in (ic_blk.get("items") or []) if isinstance(x, dict)]
                hero_im = dict(items[0].get("image") or {"art": "ui-dms", "frame": "browser"}) if items else {"art": "ui-dms"}
                hero_im["type"] = "image"
                blist = {
                    "type": "bullets", "panel": "none",
                    "items": [{"icon": x.get("icon"), "title": x.get("title", ""), "text": _short_text(str(x.get("text") or ""), 8)} for x in items],
                }
                s["layout"] = "spotlight"
                s["blocks"] = [hero_im, blist]
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                if hero:
                    s["layout"] = "statement"
                    s["big"] = {"value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")), "label": str(hero.get("label", ""))}
                    if quote_blk:
                        s["text"] = f'"{quote_blk.get("text", "")}" -- {quote_blk.get("by", "")}'.strip(" -")
                    s["facts"] = [
                        {"icon": p.get("icon"), "value": p.get("value"), "unit": p.get("unit", ""), "label": p.get("label", "")}
                        for p in peers[:3]
                    ]
                    s.pop("blocks", None)
            elif lay == "split" and cards_blk and ic_blk:
                s["layout"] = "statement"
                s["text"] = "Founded in Malaysia; engineers embed beside your teams and hand over every workflow, SQL check and runbook."
                s["image"] = {"art": "skyline"}
                s.pop("blocks", None)

        # ---------------- EDITORIAL-DATA & DATA-JOURNALISM ----------------
        elif mode == "editorial":
            if lay in ("icon_grid", "process_icons") and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=13, max_points=1, drop_tags=True, style="top", icon_top=True, icon_size=76, keep_nums=title_txt)
                trimmed.pop("connect", None)
                s["blocks"] = [trimmed] + ([call_blk] if call_blk and lay == "icon_grid" else [])
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                nums = [(_parse_num(p.get("value")), p) for p in peers]
                if hero and all(v is not None for v, _ in nums):
                    ordered = sorted(nums, key=lambda pair: pair[0] or 0, reverse=True)
                    chart = {
                        "type": "chart", "chart": "hbar", "panel": "none",
                        "title": "Tasks and roles automated in one programme",
                        "categories": [str(p.get("label") or "") for _, p in ordered],
                        "values": [int(v) if v is not None and v.is_integer() else v for v, _ in ordered],
                        "highlight": [0], "value_labels": "all",
                    }
                    bn = {"type": "big_number", "value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")),
                          "label": str(hero.get("label", ""))}
                    s["layout"] = "panels"
                    chart["col"] = 0
                    chart["col_weight"] = 1.3
                    bn["col"] = 1
                    s["blocks"] = [chart, bn] + ([dict(quote_blk, col=1)] if quote_blk else [])

        # ---------------- BENTO-GRID & BENTO-DARK (MULTI-TONE ASYMMETRIC TILES) ----------------
        elif mode == "bento":
            is_dark_bento = bool((preset_info.get("colors") or {}).get("dark"))
            surfs_3 = ("accent", "card", "soft") if is_dark_bento else ("card", "soft", "dark")
            surfs_4 = ("accent", "card", "soft", "dark") if not is_dark_bento else ("accent", "card", "card", "soft")
            if lay == "icon_grid" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=11, max_points=1, drop_tags=False, style="outline",
                                      icon_banner=True, surfaces=surfs_3, keep_nums=title_txt)
                s["layout"] = "stack"
                s["blocks"] = [trimmed]
            elif lay == "process_icons" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=10, max_points=0, drop_tags=False, style="outline",
                                      icon_top=True, icon_size=84, surfaces=surfs_4, keep_nums=title_txt)
                trimmed.pop("connect", None)
                s["layout"] = "stack"
                s["blocks"] = [trimmed]
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                if hero and len(peers) >= 3:
                    hero_card = {
                        "type": "cards", "style": "outline",
                        "items": [{
                            "icon": hero.get("icon", "coin"), "title": str(hero.get("label", "")),
                            "value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")),
                            "text": str(hero.get("foot", "")), "surface": "dark" if not is_dark_bento else "accent",
                            "icon_banner": True,
                        }],
                    }
                    top_kpis = {"type": "kpis", "style": "card", "icon_tile": True, "items": peers[:2]}
                    bot_kpi = {"type": "kpis", "style": "card", "icon_tile": True, "items": peers[2:3]}
                    s["layout"] = "bento"
                    s["blocks"] = [hero_card, top_kpis, bot_kpi] + ([quote_blk] if quote_blk else [])
            elif lay == "split" and cards_blk and ic_blk:
                combined = []
                for x in (cards_blk.get("items") or [])[:2]:
                    if isinstance(x, dict):
                        combined.append({**x, "points": (x.get("points") or [])[:1]})
                for x in (ic_blk.get("items") or [])[:2]:
                    if isinstance(x, dict):
                        combined.append({"icon": x.get("icon"), "title": x.get("title", ""), "text": _short_text(str(x.get("text") or ""), 11), "tag": x.get("badge")})
                bento_4 = _trim_cards({"type": "cards", "items": combined}, max_words=11, max_points=0, style="outline",
                                      icon_top=True, icon_size=80, surfaces=surfs_4, keep_nums=title_txt)
                s["layout"] = "stack"
                s["blocks"] = [bento_4]

        # ---------------- ZUKAI-DIAGRAM ----------------
        elif mode == "zukai":
            if lay == "icon_grid" and cards_blk:
                s["layout"] = "framework"
                s["blocks"] = [_cards_to_layers_diagram(cards_blk)] + ([call_blk] if call_blk else [])
            elif lay == "process_icons" and cards_blk:
                s["layout"] = "framework"
                s["blocks"] = [_cards_to_process_diagram(cards_blk)] + ([call_blk] if call_blk else [])
            elif lay == "kpi_icons" and kpi_blk and quote_blk:
                s["layout"] = "split"
                kb = copy.deepcopy(kpi_blk)
                kb["cols"] = 2
                kb["icon_tile"] = True
                s["blocks"] = [kb, quote_blk]
            elif lay == "split" and cards_blk and ic_blk:
                row1 = [{"icon": x.get("icon"), "title": x.get("title", ""), "text": _short_text(str(x.get("text", "")), 14)}
                        for x in (cards_blk.get("items") or []) if isinstance(x, dict)]
                row2 = [{"icon": x.get("icon"), "title": x.get("title", ""), "text": _short_text(str(x.get("text", "")), 14), "tag": x.get("badge")}
                        for x in (ic_blk.get("items") or []) if isinstance(x, dict)]
                s["layout"] = "stack"
                s["blocks"] = [{
                    "type": "cards", "style": "outline", "connect": "arrow",
                    "rows": [
                        {"label": "Delivery", "icon": "users", "tone": "accent", "items": row1},
                        {"label": "Validation", "icon": "trophy", "tone": "accent2", "items": row2},
                    ],
                }]

        # ---------------- LAUNCH-EVENT & LAUNCH-ORANGE ----------------
        elif mode == "launch":
            if lay == "icon_grid" and cards_blk:
                s["layout"] = "hero_image"
                s["variant"] = {"hero": "full-bleed"}
                s["image"] = {"art": "stage-beam", "hero": True}
                s["facts"] = [
                    {"icon": it.get("icon"), "label": it.get("title", ""), "text": _short_text(str(it.get("text") or ""), 6)}
                    for it in (cards_blk.get("items") or [])[:3] if isinstance(it, dict)
                ]
                s.pop("blocks", None)
            elif lay == "process_icons" and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=5, max_points=0, drop_tags=True, icon_banner=True, keep_nums=title_txt)
                s["blocks"] = [trimmed]
            elif ic_blk and len(blocks) == 1:
                s["blocks"] = [_trim_image_cards(ic_blk, max_words=6, image_ratio=0.72, drop_kicker=True, keep_nums=title_txt)]
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                if hero:
                    s["layout"] = "statement"
                    s["big"] = {"value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")), "label": str(hero.get("label", ""))}
                    if quote_blk:
                        s["text"] = f'"{quote_blk.get("text", "")}" -- {quote_blk.get("by", "")}'.strip(" -")
                    s["facts"] = [
                        {"icon": p.get("icon"), "value": p.get("value"), "unit": p.get("unit", ""), "label": p.get("label", "")}
                        for p in peers[:3]
                    ]
                    s.pop("blocks", None)
            elif lay == "split" and cards_blk and ic_blk:
                s["blocks"] = [
                    _trim_cards(cards_blk, max_words=6, max_points=0, drop_tags=True, icon_banner=True, keep_nums=title_txt),
                    _trim_image_cards(ic_blk, max_words=6, image_ratio=0.68, drop_kicker=True, keep_nums=title_txt),
                ]

        # ---------------- SWISS-GRID ----------------
        elif mode == "swiss":
            if lay in ("icon_grid", "process_icons") and cards_blk:
                trimmed = _trim_cards(cards_blk, max_words=11, max_points=1, drop_tags=True, style="top", icon_top=True, icon_size=82, keep_nums=title_txt)
                trimmed["numbered"] = True
                trimmed.pop("connect", None)
                s["blocks"] = [trimmed]
            elif ic_blk and len(blocks) == 1:
                s["blocks"] = [_trim_image_cards(ic_blk, max_words=11, image_ratio=0.62, keep_nums=title_txt)]
            elif lay == "kpi_icons" and kpi_blk:
                hero, peers = _split_hero_kpi(kpi_blk)
                if hero and peers:
                    bn = {"type": "big_number", "value": str(hero.get("value", "")), "unit": str(hero.get("unit", "")),
                          "label": str(hero.get("label", ""))}
                    peer_kpis = {"type": "kpis", "style": "rule", "cols": 1, "items": peers}
                    if quote_blk:
                        s["layout"] = "panels"
                        bn["col"] = 0
                        q_copy = dict(quote_blk, col=0)
                        peer_kpis["col"] = 1
                        peer_kpis["col_weight"] = 1.35
                        s["blocks"] = [bn, q_copy, peer_kpis]
                    else:
                        s["layout"] = "split"
                        s["blocks"] = [bn, peer_kpis]

    return out
