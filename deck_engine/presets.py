"""First-class style presets and variants (百花齐放).

A pack (`packs/*.json`) holds base palette tokens and fonts; a preset shapes the whole slide
treatment: pack, density, type scale, card look, icon set (`house` | `lucide`), icon treatment
(`soft` | `badge` | `bare`), alternating slide surfaces (`mixed-slate`), diagram/card connectors,
word-density budget, and `visual_min` / `visual_share` governance strictness. Overlapping styles
from public research are expressed as lightweight variants over the core packs rather than duplicating
JSON files. Adding a new preset or variant is one dictionary entry below.
"""
from __future__ import annotations

from typing import Any

# The 12 primary B2B sales and presentation presets (8 from founder deck study + 4 from online style study).
PRESETS: dict[str, dict[str, Any]] = {
    "consulting-light": {
        "name": "consulting-light",
        "rank": 1,
        "label": "Consulting-dense, client-tinted (light, default #14B8A6)",
        "pack": "consulting-light",
        "density": "dense",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.0,
        "auto_icons": True,
        "image_use": "selective",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 190,
        "sales_use": "Default enterprise buyer proposal: action titles, circle-badged KPIs, timelines, clear ask.",
    },
    "dark-minimal-photo": {
        "name": "dark-minimal-photo",
        "rank": 2,
        "label": "Dark minimal, photo-led (#050505, warm amber #E0A458)",
        "pack": "dark-minimal-photo",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 0.95,
        "auto_icons": False,
        "image_use": "photo-led",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 65,
        "sales_use": "Executive opener or short proposal: big claim, split hero visual, bold proof numbers.",
    },
    "mixed-slate": {
        "name": "mixed-slate",
        "rank": 3,
        "label": "Mixed slate (#1E293B dark and #F1F2ED cream alternating)",
        "pack": "mixed-slate",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.2,
        "auto_icons": True,
        "image_use": "screenshots",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.80,
        "word_limit": 85,
        "sales_use": "Product pitch: alternating dark slate and warm cream slides, pipelines, framed screenshots.",
    },
    "light-executive-insight": {
        "name": "light-executive-insight",
        "rank": 4,
        "label": "Light executive insight (navy #14284B + teal #13A389 data story)",
        "pack": "light-executive-insight",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.0,
        "auto_icons": False,
        "image_use": "charts-only",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.60,
        "word_limit": 135,
        "sales_use": "Pilot readout and proof-of-value deck: serif insight headline, hero figure, clean chart.",
    },
    "dark-tech-neon": {
        "name": "dark-tech-neon",
        "rank": 5,
        "label": "Dark-tech / Netie dark (#07090E, sky-cyan #38BDF8 and mint #6EFBCB)",
        "pack": "netie-dark",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.05,
        "auto_icons": True,
        "image_use": "hero-art",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 120,
        "sales_use": "Investor, AI platform and technical buyer pitch; reconciled with netie-dark.",
    },
    "consulting-red": {
        "name": "consulting-red",
        "rank": 6,
        "label": "Consulting red (dense work-report look)",
        "pack": "hw-report",
        "density": "dense",
        "icon_set": "house",
        "icon_style": "soft",
        "icon_scale": 1.0,
        "auto_icons": True,
        "image_use": "selective",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 165,
        "sales_use": "Board review, steering committee and structured delivery proposal.",
    },
    "minimal-light": {
        "name": "minimal-light",
        "rank": 7,
        "label": "Minimal light (#F7F9FB airy top-rule cards, calm blue #2F6FA8)",
        "pack": "minimal-light",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 0.95,
        "auto_icons": False,
        "image_use": "minimal",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.50,
        "word_limit": 90,
        "sales_use": "Calm leave-behind deck: generous whitespace, one idea per slide, at least 1 visual per slide.",
    },
    "editorial-data": {
        "name": "editorial-data",
        "rank": 8,
        "label": "Editorial data (#F7F5F0 warm paper, serif display, rust #C4512B and blue #184A90)",
        "pack": "editorial-data",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.0,
        "auto_icons": True,
        "image_use": "blurred-divider",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.80,
        "word_limit": 95,
        "sales_use": "Analytics, benchmark and ROI story with editorial authority.",
    },
    "bento-grid": {
        "name": "bento-grid",
        "rank": 9,
        "label": "Bento product grid (#F5F5F7, mixed-size rounded tiles, icons, UI + proof numbers)",
        "pack": "bento-grid",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.1,
        "auto_icons": True,
        "image_use": "screenshots",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 80,
        "sales_use": "Modern SaaS / AI platform overview: mixed-size tiles with icons, screenshots and figures.",
    },
    "zukai-diagram": {
        "name": "zukai-diagram",
        "rank": 10,
        "label": "Japanese zukai diagram-led (#FFFFFF, blue #1D4ED8 + teal #0EA5A4 + amber #F59E0B)",
        "pack": "zukai-diagram",
        "density": "dense",
        "icon_set": "lucide",
        "icon_style": "badge",
        "icon_scale": 1.05,
        "auto_icons": True,
        "connect_cards": "arrow",
        "image_use": "diagrams-first",
        "visual_qc": "strict",
        "visual_min": 1,
        "visual_share": 0.85,
        "word_limit": 120,
        "sales_use": "Self-explanatory technical leave-behind: processes, comparisons and architecture as diagrams.",
    },
    "launch-event": {
        "name": "launch-event",
        "rank": 11,
        "label": "Launch-event stage (发布会 #050505, huge numerals, Netie teal #14B8A6, offer reveal)",
        "pack": "netie-dark",
        "density": "airy",
        "icon_set": "lucide",
        "icon_style": "soft",
        "icon_scale": 1.15,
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
        "type_overrides": {"title": 50, "kpi": 80, "big": 260},
        "hero": {
            "bg": "radial-gradient(110% 85% at 68% 30%,#0F3D39 0%,#091418 48%,#050505 100%)",
            "ink": "#FFFFFF", "accent": "#2DD4BF", "covers": ["full-bleed", "type"],
            "art": ["rays", "topology"], "scrim": True,
        },
        "sales_use": "Demo day, product reveal and keynote opener: back-row legibility, giant proof figures, offer reveal.",
    },
    "swiss-grid": {
        "name": "swiss-grid",
        "rank": 12,
        "label": "Swiss / International grid (#FFFFFF / #111111, sharp modular grid, red #E2231A)",
        "pack": "swiss-grid",
        "density": "standard",
        "icon_set": "lucide",
        "icon_style": "bare",
        "icon_scale": 1.0,
        "auto_icons": True,
        "image_use": "duotone-grid",
        "visual_qc": "warn",
        "visual_min": 1,
        "visual_share": 0.70,
        "word_limit": 75,
        "sales_use": "Regulated, government and formal enterprise proposals where rigour and order sell.",
    },
}

# Overlapping public styles implemented as lightweight variants over the 12 presets (no duplicate pack files).
VARIANTS: dict[str, dict[str, Any]] = {
    "keynote-minimal": {
        "base": "dark-minimal-photo",
        "label": "Keynote minimal dark (Apple / Linear / Vercel look, #000000 / #F5F5F7)",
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
        "word_limit": 30,
    },
    "keynote-light": {
        "base": "minimal-light",
        "label": "Keynote minimal light (#FFFFFF / #1D1D1F, high-margin reveal)",
        "colors": {
            "paper": "#FFFFFF", "ink": "#1D1D1F", "muted": "#5C5C63", "line": "#E5E5EA",
            "card": "#F5F5F7", "card_line": "#E5E5EA", "accent": "#0066CC", "accent_ink": "#FFFFFF",
            "accent_soft": "#E8F2FC", "accent2": "#1D1D1F", "dark": False,
        },
        "word_limit": 30,
    },
    "bento-dark": {
        "base": "bento-grid",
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
        "label": "Launch-event stage with launch orange (#FF6900) hero accent",
        "colors": {
            "accent": "#FF6900", "accent_ink": "#FFFFFF", "accent_soft": "#2E1605", "accent2": "#14B8A6",
            "series": ["#FF6900", "#14B8A6", "#FFFFFF", "#38BDF8", "#6B7280"],
        },
        "hero": {
            "bg": "radial-gradient(110% 85% at 68% 30%,#4A1D05 0%,#160B06 48%,#050505 100%)",
            "ink": "#FFFFFF", "accent": "#FF8533", "covers": ["full-bleed", "type"],
            "art": ["rays", "topology"], "scrim": True,
        },
    },
    "data-journalism": {
        "base": "editorial-data",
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
        "word_limit": 55,
    },
    "zen-image": {
        "base": "dark-minimal-photo",
        "label": "Zen / Duarte glance-test image-led (#050505, full-bleed visuals, short headlines)",
        "word_limit": 25,
    },
    "takahashi": {
        "base": "swiss-grid",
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

# Short ergonomic aliases from the founder's brief and public style names.
ALIASES: dict[str, str] = {
    "minimal": "minimal-light",
    "mixed": "mixed-slate",
    "consulting-dense": "consulting-red",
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
         "visual_qc": p["visual_qc"], "word_limit": p["word_limit"], "sales_use": p["sales_use"]}
        for p in PRESETS.values()
    ]
    if include_variants:
        for k, v in VARIANTS.items():
            p = get(k)
            assert p is not None
            out.append({
                "name": k, "variant_of": v["base"], "label": p["label"], "pack": p["pack"],
                "density": p["density"], "icon_set": p["icon_set"], "icon_style": p["icon_style"],
                "visual_qc": p["visual_qc"], "word_limit": p["word_limit"],
                "requires_live_talk": bool(p.get("requires_live_talk")),
            })
    return out
