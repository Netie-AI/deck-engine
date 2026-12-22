"""Additive variation engine: 16 layouts, 8 themes, director, critic, provenance.

Gated by DECK_VARIATION_ENGINE (default off). Does not import studio/ or patch
layouts.py, charts.py, pptx_out.py, engine.py, schema.py, or api.py.
"""
from .flag import FLAG, enabled
from .catalogue import LAYOUT_IDS, LAYOUTS, skill_pack, showcase_plan, showcase_bundle
from .themes import THEME_IDS, THEMES, get_theme, verify_all
from .director import compose
from .diversity_critic import diversify, review as critic_review
from .provenance import check as provenance_check
from .pptx_render import render_pptx
from .html_render import render_html
from .router import router, create_app

__all__ = [
    "FLAG", "enabled",
    "LAYOUT_IDS", "LAYOUTS", "THEME_IDS", "THEMES",
    "get_theme", "verify_all", "skill_pack",
    "showcase_plan", "showcase_bundle",
    "compose", "diversify", "critic_review", "provenance_check",
    "render_pptx", "render_html",
    "router", "create_app",
]
