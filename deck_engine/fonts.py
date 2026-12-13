"""Vendored SIL OFL webfonts (woff2) and @font-face rules for craft presets.

Fonts live under deck_engine/assets/fonts/. Playwright loads HTML with base_url pointing at assets/.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

ASSETS_DIR = Path(__file__).parent / "assets"
FONT_DIR = ASSETS_DIR / "fonts"

# Private family names so Chrome cannot silently fall through to system faces.
DE_SANS = "DE Sans"
DE_SANS_CJK = "DE Sans CJK"
DE_SERIF_CJK = "DE Serif CJK"
DE_NUM = "DE Num"
DE_NUM_COND = "DE Num Condensed"

DECLARED_FACES = (DE_SANS, DE_SANS_CJK, DE_SERIF_CJK, DE_NUM, DE_NUM_COND)

FONT_CHECK_SPECS = (
    ('400 16px "' + DE_SANS + '"'),
    ('500 30px "' + DE_SANS + '"'),
    ('800 72px "' + DE_SERIF_CJK + '"'),
    ('700 64px "' + DE_NUM + '"'),
    ('600 160px "' + DE_NUM_COND + '"'),
)


def assets_base_url() -> str:
    return ASSETS_DIR.as_uri() + "/"


@lru_cache(maxsize=8)
def _woff2_data_uri(filename: str) -> str:
    raw = base64.b64encode((FONT_DIR / filename).read_bytes()).decode("ascii")
    return f"url(data:font/woff2;base64,{raw}) format('woff2')"


def face_css() -> str:
    """@font-face block inlined as data URIs (headless set_content cannot load file:// fonts)."""
    u = _woff2_data_uri
    return "\n".join([
    f'@font-face{{font-family:"{DE_SANS}";src:{u("Inter-var.woff2")};'
    f'font-weight:100 900;font-style:normal;font-display:block}}',
    f'@font-face{{font-family:"{DE_SANS_CJK}";src:{u("NotoSansSC-en.woff2")};'
    f'font-weight:100 900;font-style:normal;font-display:block}}',
    f'@font-face{{font-family:"{DE_SERIF_CJK}";src:{u("NotoSerifSC-en.woff2")};'
    f'font-weight:200 900;font-style:normal;font-display:block}}',
    f'@font-face{{font-family:"{DE_NUM}";src:{u("Barlow-700.woff2")};'
    f'font-weight:700;font-style:normal;font-display:block}}',
    f'@font-face{{font-family:"{DE_NUM}";src:{u("Barlow-700.woff2")};'
    f'font-weight:800;font-style:normal;font-display:block}}',
    f'@font-face{{font-family:"{DE_NUM_COND}";src:{u("BarlowCondensed-600.woff2")};'
    f'font-weight:600;font-style:normal;font-display:block}}',
  ])


def pitch_light_stacks() -> dict:
    sans = f'"{DE_SANS}", "{DE_SANS_CJK}", sans-serif'
    serif = f'"{DE_SERIF_CJK}", serif'
    num = f'"{DE_NUM}", "{DE_SANS}", sans-serif'
    num_hero = f'"{DE_NUM_COND}", "{DE_NUM}", "{DE_SANS}", sans-serif'
    return {
        "display": [DE_SERIF_CJK],
        "body": [DE_SANS, DE_SANS_CJK],
        "num": [DE_NUM, DE_SANS],
        "num_hero": [DE_NUM_COND, DE_NUM],
        "office_latin": "Inter",
        "office_ea": "Noto Sans SC",
        "office_display_latin": "Noto Serif SC",
        "_css_display": serif,
        "_css_body": sans,
        "_css_num": num,
        "_css_num_hero": num_hero,
    }