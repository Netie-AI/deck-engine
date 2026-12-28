"""Learning harness: catalog pick, upload ingest, sources, knowledge, variety, dense fit, portability.

Connects studio modules that already exist (kb_label, learn, refs, skillbook, needs, look_up,
web_research, dense, variation, media_engine.plaza, house_style). Private store only; nothing
here is company content.
"""
from __future__ import annotations

from . import catalog, feedback, fit, ingest, knowledge, pack, portable, variety

__all__ = ["catalog", "feedback", "fit", "ingest", "knowledge", "pack", "portable", "variety"]
