"""After Effects-grade motion harness: primitives, onset sync, recipe assembler, AE backend stub."""
from __future__ import annotations

from . import backend, dissect, onsets, primitives, recipes as recipes_mod

VERSION = "0.2.0"


def catalog() -> dict:
    return {
        "primitives": primitives.catalog(),
        "backends": backend.available_backends(),
        "recipes": recipes_mod.list_recipes(),
        "onset_window_s": onsets.ONSET_WINDOW_S,
    }
