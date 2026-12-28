"""Learning harness: catalog pick, upload ingest, sources, knowledge, variety, dense fit, portability.

Connects studio modules that already exist (kb_label, learn, refs, skillbook, needs, look_up,
web_research, dense, variation, media_engine.plaza, house_style). Private store only; nothing
here is company content.

Submodules load on first use. create_app must not import variation (its package init pulls
renderers) just to mount /api/work/learnkit.
"""
from __future__ import annotations

from importlib import import_module

__all__ = ["catalog", "feedback", "fit", "hook", "ingest", "knowledge", "pack", "portable", "variety"]


def __getattr__(name: str):
    if name in __all__:
        return import_module(f".{name}", __name__)
    raise AttributeError(name)
