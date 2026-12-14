"""Motion presets, caption styles, scene templates and export presets (16:9, 9:16, 4:5).

Every motion preset compiles into deterministic paused GSAP timelines (`window.__timelines`) inside a
HyperFrames sub-composition (`<template>`), using `tl.fromTo(...)` only so frame-seeking is exact.
"""
from __future__ import annotations

EXPORT_PRESETS: dict[str, dict] = {
    "16:9": {
        "id": "16:9",
        "label": {"en": "Landscape 16:9 (1920x1080)", "zh": "横屏 16:9 (1920x1080)"},
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "ratio": 16.0 / 9.0,
        "action_safe": [0.05, 0.05, 0.90, 0.90],
        "title_safe": [0.10, 0.10, 0.80, 0.80],
        "caption_bottom_pct": 0.11,
        "hf_resolution": "landscape",
        "use_for": "YouTube, website hero, pitch room, desktop",
    },
    "9:16": {
        "id": "9:16",
        "label": {"en": "Vertical 9:16 (1080x1920)", "zh": "竖屏 9:16 (1080x1920)"},
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "ratio": 9.0 / 16.0,
        "action_safe": [0.06, 0.10, 0.88, 0.76],
        "title_safe": [0.08, 0.12, 0.84, 0.70],
        "caption_bottom_pct": 0.18,
        "hf_resolution": "portrait",
        "use_for": "Reels, Shorts, TikTok, WeChat Channels",
    },
    "4:5": {
        "id": "4:5",
        "label": {"en": "Portrait Feed 4:5 (1080x1350)", "zh": "社交竖版 4:5 (1080x1350)"},
        "width": 1080,
        "height": 1350,
        "fps": 30,
        "ratio": 4.0 / 5.0,
        "action_safe": [0.06, 0.07, 0.88, 0.86],
        "title_safe": [0.09, 0.10, 0.82, 0.80],
        "caption_bottom_pct": 0.13,
        "hf_resolution": "portrait-4x5",
        "use_for": "Instagram feed, LinkedIn mobile feed, Xiaohongshu",
    },
}

MOTION_PRESETS: dict[str, dict] = {
    "hard_cuts_beat": {
        "id": "hard_cuts_beat",
        "label": {"en": "Apple Hard Cuts on Beat", "zh": "Apple 节拍硬切"},
        "about": "Zero-dissolve frame-accurate beat cuts synced to BPM with crisp micro punch-in per beat.",
        "ease": "power3.out",
        "intro_s": 0.08,
        "beat_locked": True,
    },
    "logo_swipe": {
        "id": "logo_swipe",
        "label": {"en": "Logo Swipe", "zh": "品牌光刃扫切"},
        "about": "Geometric accent razor wipe across the frame revealing the next scene or brand mark.",
        "ease": "power4.inOut",
        "intro_s": 0.36,
        "beat_locked": False,
    },
    "logo_morph": {
        "id": "logo_morph",
        "label": {"en": "Logo Morph", "zh": "图形形变揭示"},
        "about": "Pill-to-badge geometric morph transitioning product geometry smoothly into the brand emblem.",
        "ease": "expo.inOut",
        "intro_s": 0.52,
        "beat_locked": False,
    },
    "scale_slam": {
        "id": "scale_slam",
        "label": {"en": "Scale Slam", "zh": "重拍缩放砸入"},
        "about": "2.35x -> 1.0x impact slam in 0.18s with shockwave ring, then dead-still legible hold.",
        "ease": "power4.out",
        "intro_s": 0.18,
        "beat_locked": True,
    },
    "blur_reveal": {
        "id": "blur_reveal",
        "label": {"en": "Per-Word Blur Reveal", "zh": "逐词焦外浮现"},
        "about": "Calm Apple-style word-by-word optical de-blur (0.14s per word, 0.06s stagger, zero slide).",
        "ease": "power3.out",
        "intro_s": 0.32,
        "beat_locked": False,
    },
    "mask_wipe_type": {
        "id": "mask_wipe_type",
        "label": {"en": "Mask Wipe Through Type", "zh": "文字遮罩穿切"},
        "about": "Clip-path reveal wiping horizontally through display typography into a dead-still lockup.",
        "ease": "expo.out",
        "intro_s": 0.40,
        "beat_locked": False,
    },
    "kinetic_rise": {
        "id": "kinetic_rise",
        "label": {"en": "Kinetic Baseline Rise", "zh": "基线遮罩上浮"},
        "about": "Masked baseline line-up with subtle camera push.",
        "ease": "power3.out",
        "intro_s": 0.34,
        "beat_locked": False,
    },
    "ken_burns": {
        "id": "ken_burns",
        "label": {"en": "Restrained Cinema Push", "zh": "克制电影推进"},
        "about": "Slow 1.0 -> 1.06 optical push across the shot duration with soft fade-in.",
        "ease": "none",
        "intro_s": 0.28,
        "beat_locked": False,
    },
    "screen_explode": {
        "id": "screen_explode",
        "label": {"en": "Screen Explode", "zh": "屏幕三维炸开"},
        "about": "One UI screen clones into a 3D scatter of screens with directional motion blur.",
        "ease": "power4.out",
        "intro_s": 0.28,
        "beat_locked": False,
    },
    "implode": {
        "id": "implode",
        "label": {"en": "Implode to Pill", "zh": "径向收缩成胶囊"},
        "about": "Scattered screens rush to centre with radial zoom blur and collapse into a prompt pill.",
        "ease": "power4.in",
        "intro_s": 0.22,
        "beat_locked": False,
    },
    "light_flash": {
        "id": "light_flash",
        "label": {"en": "Light Flash", "zh": "闪白闪黑"},
        "about": "Dip through white, dark, or a warm light leak.",
        "ease": "power2.out",
        "intro_s": 0.12,
        "beat_locked": True,
    },
    "text_shatter": {
        "id": "text_shatter",
        "label": {"en": "Text Shatter", "zh": "文字碎裂聚点"},
        "about": "Type fragments pull to a glowing dot then a spark burst.",
        "ease": "power3.in",
        "intro_s": 0.38,
        "beat_locked": True,
    },
    "wordmark_slam": {
        "id": "wordmark_slam",
        "label": {"en": "Wordmark Scale Slam", "zh": "字标砸入撑满"},
        "about": "Wordmark scales past the frame edges (camera push-in).",
        "ease": "power4.in",
        "intro_s": 0.55,
        "beat_locked": True,
    },
    "camera_pullback": {
        "id": "camera_pullback",
        "label": {"en": "Camera Pull-Back", "zh": "镜头后拉到设备"},
        "about": "Giant type shrinks; a device with live UI settles on a dark stage.",
        "ease": "power3.out",
        "intro_s": 0.55,
        "beat_locked": False,
    },
    "circle_reveal": {
        "id": "circle_reveal",
        "label": {"en": "Circle Iris Reveal", "zh": "圆形划像揭示"},
        "about": "A small accent dot grows into an iris that fills the frame.",
        "ease": "power3.out",
        "intro_s": 0.40,
        "beat_locked": True,
    },
    "card_pill_morph": {
        "id": "card_pill_morph",
        "label": {"en": "Card to Pill Morph", "zh": "卡片形变成胶囊"},
        "about": "Rounded card shrinks and morphs into a glass pill.",
        "ease": "expo.inOut",
        "intro_s": 0.50,
        "beat_locked": False,
    },
    "orb_morph": {
        "id": "orb_morph",
        "label": {"en": "Orb Morph", "zh": "光球形变"},
        "about": "Gradient orb grows; optional orbiting bubbles.",
        "ease": "expo.out",
        "intro_s": 0.48,
        "beat_locked": False,
    },
    "panel_3d": {
        "id": "panel_3d",
        "label": {"en": "3D Tilted Panel", "zh": "三维倾斜面板"},
        "about": "UI panel swings in on a Y-tilt and settles.",
        "ease": "power3.out",
        "intro_s": 0.45,
        "beat_locked": False,
    },
    "carousel_3d": {
        "id": "carousel_3d",
        "label": {"en": "3D Carousel", "zh": "三维卡片旋转"},
        "about": "Isometric 3D card carousel.",
        "ease": "power2.out",
        "intro_s": 0.40,
        "beat_locked": False,
    },
    "stagger_list": {
        "id": "stagger_list",
        "label": {"en": "Staggered List Build", "zh": "错落入列"},
        "about": "Rows slide in one after another.",
        "ease": "power3.out",
        "intro_s": 0.28,
        "beat_locked": False,
    },
    "waveform_ring": {
        "id": "waveform_ring",
        "label": {"en": "Waveform to Ring", "zh": "波形汇入光环"},
        "about": "Glowing waveform lines stream into a ring or orb.",
        "ease": "power2.out",
        "intro_s": 0.40,
        "beat_locked": True,
    },
    "kinetic_type": {
        "id": "kinetic_type",
        "label": {"en": "Kinetic Type Captions", "zh": "动能字幕"},
        "about": "Word-by-word kinetic type that doubles as captions. No subtitle track.",
        "ease": "power3.out",
        "intro_s": 0.22,
        "beat_locked": False,
    },
    "button_spark": {
        "id": "button_spark",
        "label": {"en": "Button to Spark", "zh": "按钮收成火花"},
        "about": "Pill button collapses into a glowing spark.",
        "ease": "power4.in",
        "intro_s": 0.35,
        "beat_locked": True,
    },
    "speed_ramp": {
        "id": "speed_ramp",
        "label": {"en": "Speed Ramp Whip", "zh": "变速抽帧"},
        "about": "Freeze, directional whip-blur, settle. Hits land on SFX onsets.",
        "ease": "power3.inOut",
        "intro_s": 0.16,
        "beat_locked": True,
    },
    "hold_ui": {
        "id": "hold_ui",
        "label": {"en": "Product UI Hold", "zh": "产品界面停留"},
        "about": "Calm Netie UI hold with a gentle push-in.",
        "ease": "none",
        "intro_s": 0.20,
        "beat_locked": False,
    },
    "kinetic_list": {
        "id": "kinetic_list",
        "label": {"en": "Kinetic List", "zh": "动能列表"},
        "about": "Active-word list beside a UI mock.",
        "ease": "power3.out",
        "intro_s": 0.24,
        "beat_locked": False,
    },
    "payoff_counter": {
        "id": "payoff_counter",
        "label": {"en": "Payoff Counter", "zh": "收束计数"},
        "about": "Rising integer over a light plate. Never uses 'up to'.",
        "ease": "power2.out",
        "intro_s": 0.30,
        "beat_locked": False,
    },
}

TRANSITION_PRESETS: dict[str, dict] = {
    "cut": {"id": "cut", "label": {"en": "Hard Cut", "zh": "硬切"}, "dur_s": 0.0},
    "logo_swipe": {"id": "logo_swipe", "label": {"en": "Logo Swipe", "zh": "光刃扫切"}, "dur_s": 0.36},
    "logo_morph": {"id": "logo_morph", "label": {"en": "Logo Morph", "zh": "品牌形变"}, "dur_s": 0.50},
    "flash_cut": {"id": "flash_cut", "label": {"en": "Beat Flash Cut", "zh": "节拍闪白切"}, "dur_s": 0.14},
    "wipe": {"id": "wipe", "label": {"en": "Clean Wipe", "zh": "平滑擦除"}, "dur_s": 0.30},
    "dip_white": {"id": "dip_white", "label": {"en": "Dip Through White", "zh": "闪白过渡"}, "dur_s": 0.18},
    "dip_dark": {"id": "dip_dark", "label": {"en": "Dip to Dark", "zh": "闪黑过渡"}, "dur_s": 0.22},
    "light_flash": {"id": "light_flash", "label": {"en": "Light Flash", "zh": "光闪切"}, "dur_s": 0.14},
    "iris": {"id": "iris", "label": {"en": "Circle Iris", "zh": "圆形划像"}, "dur_s": 0.40},
    "explode": {"id": "explode", "label": {"en": "Explode", "zh": "炸开过渡"}, "dur_s": 0.32},
    "implode": {"id": "implode", "label": {"en": "Implode", "zh": "收缩过渡"}, "dur_s": 0.28},
    "particle_burst": {"id": "particle_burst", "label": {"en": "Particle Burst", "zh": "粒子爆发"}, "dur_s": 0.30},
    "arc_wipe": {"id": "arc_wipe", "label": {"en": "Arc Wipe", "zh": "弧形划开"}, "dur_s": 0.36},
}

CAPTION_STYLES: dict[str, dict] = {
    "clean": {
        "id": "clean",
        "label": {"en": "Clean Lower-Third", "zh": "纯净字幕"},
        "about": "Calm cinema/Apple lower-third phrases with subtle backdrop pill inside 80% title-safe zone.",
    },
    "pop": {
        "id": "pop",
        "label": {"en": "Social Word Pop", "zh": "律动弹词"},
        "about": "Energetic phrase pop with active keyword highlighted in brand accent.",
    },
    "karaoke": {
        "id": "karaoke",
        "label": {"en": "Timed Karaoke Highlight", "zh": "逐词高亮"},
        "about": "Progressive word-by-word accent fill synced to VO or beat timing.",
    },
    "boxed": {
        "id": "boxed",
        "label": {"en": "Editorial Pill Box", "zh": "社媒胶囊框"},
        "about": "High-contrast pill box designed for muted mobile social feeds (9:16 and 4:5).",
    },
    "none": {
        "id": "none",
        "label": {"en": "Off", "zh": "关闭全局字幕"},
        "about": "No global VO caption track (captions-only scenes still render their own approved captions).",
    },
    "kinetic": {
        "id": "kinetic",
        "label": {"en": "Kinetic Type as Captions", "zh": "动能即字幕"},
        "about": "On-screen kinetic type IS the caption track. No lower-third. Never stacked with a title.",
    },
}

SCENE_TEMPLATES: dict[str, dict] = {
    "footage_shot": {
        "id": "footage_shot",
        "label": {"en": "Live-Action Footage Shot", "zh": "实拍镜头画面"},
        "about": "Full-bleed real camera footage with subtle cinema grade and natural negative-space typography.",
        "captions_only_default": False,
    },
    "device_screen_insert": {
        "id": "device_screen_insert",
        "label": {"en": "Device-Screen Insert (Tracked / Keyed Netie UI)", "zh": "实机屏幕合成（Netie 界面）"},
        "about": "Phone or laptop green-screen or tracked screen composited with live Netie UI (sorted orders, stock alert, dockets ready) and post-composited Netie mark.",
        "captions_only_default": False,
    },
    "stage_plate": {
        "id": "stage_plate",
        "label": {"en": "Story Beat Stage", "zh": "剧情分镜画面"},
        "about": "Atmospheric visual plate or footage clip with negative-space headline and beat sub-cuts.",
        "captions_only_default": False,
    },
    "chat_conversation": {
        "id": "chat_conversation",
        "label": {"en": "Chat Conversation (Phone/Laptop)", "zh": "手机/电脑对话幕（纯字幕）"},
        "about": "Messages appearing sequentially on an unbranded phone or laptop screen with captions only.",
        "captions_only_default": True,
    },
    "product_stage": {
        "id": "product_stage",
        "label": {"en": "Product Device Stage", "zh": "产品实机舞台"},
        "about": "Real product capture or UI card framed in a clean laptop or phone bezel with callout badges.",
        "captions_only_default": False,
    },
    "kinetic_card": {
        "id": "kinetic_card",
        "label": {"en": "Kinetic Claim Card", "zh": "动态主张字卡"},
        "about": "Bold typographic beat card for key claims, metrics, or Apple-style hard-cut word slams.",
        "captions_only_default": False,
    },
    "split_compare": {
        "id": "split_compare",
        "label": {"en": "Before / After Twist Split", "zh": "反转前后对照"},
        "about": "Two-panel contrast or replay reveal showing first reading vs true meaning.",
        "captions_only_default": False,
    },
    "end_card": {
        "id": "end_card",
        "label": {"en": "Brand Payoff End Card", "zh": "品牌收尾落版"},
        "about": "Logo morph or swipe lockup with verbatim closing line and optional spec-work label.",
        "captions_only_default": False,
    },
}

TITLE_PLACES = ("center", "neg-space", "lower-left", "upper-left", "top-center")

SAFE_FONTS = (
    "Inter",
    "Montserrat",
    "Outfit",
    "Playfair Display",
    "IBM Plex Mono",
    "Space Mono",
    "Roboto",
    "Poppins",
    "Noto Sans CJK SC",
    "Liberation Sans",
    "Liberation Serif",
)


def export_preset(aspect: str | None) -> dict:
    return dict(EXPORT_PRESETS.get(aspect or "16:9", EXPORT_PRESETS["16:9"]))


def beat_grid(duration_s: float, bpm: float = 120.0, every_n_beats: int = 2) -> list[float]:
    """Return deterministic beat timestamps in `[0, duration_s)` for hard cuts and accents."""
    step = (60.0 / max(40.0, min(220.0, float(bpm or 120.0)))) * max(1, every_n_beats)
    out = []
    t = 0.0
    while t < duration_s - 0.05:
        out.append(round(t, 3))
        t += step
    return out or [0.0]
