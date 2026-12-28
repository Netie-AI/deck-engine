"""Tiny studio hook: discover DSH, import its skills, expose /api/dsh.

create_app calls attach(app, store) once. Does not open DSH credentials when
DECK_STUDIO_ENV=off (tests). Keys, when loaded, stay in os.environ for this
process and are never returned.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException

from . import dsh_discover, dsh_skills
from .dsh_plugin.install import PLUGIN_ID, status as dsh_status


def boot(store: Path) -> dict:
    """Discover providers (and optionally reuse keys) and import harness skills into the store."""
    env_off = (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"
    load_keys = not env_off and os.environ.get("DECK_STUDIO_DSH_KEYS") != "0"
    home = Path(os.environ["DSH_HOME"]) if (os.environ.get("DSH_HOME") or "").strip() else None
    snap = dsh_discover.snapshot(home=home, load_keys=load_keys)
    skills = {"imported": [], "skipped": [], "slugs": [], "n": 0}
    if not env_off:
        try:
            skills = dsh_skills.import_into(store, home=home)
        except OSError:
            pass
    return {"dsh": dsh_discover.public(snap), "skills": {k: skills[k] for k in ("n", "slugs", "skipped")}}


def attach(app, store: Path) -> None:
    state = {"boot": None}

    def _boot():
        if state["boot"] is None:
            state["boot"] = boot(store)
        return state["boot"]

    router = APIRouter()

    @router.get("/api/dsh")
    def dsh_info():
        return _boot()

    @router.post("/api/dsh/import-skills")
    def dsh_import():
        try:
            rec = dsh_skills.import_into(store)
        except OSError as e:
            raise HTTPException(422, {"error": str(e)}) from None
        state["boot"] = None
        return rec

    @router.get("/api/dsh/status")
    def dsh_status():
        home = Path(os.environ["DSH_HOME"]) if (os.environ.get("DSH_HOME") or "").strip() else None
        if (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off" and home is None:
            return {"installed": False, "skipped": True, "id": PLUGIN_ID}
        return dsh_status(home)

    app.include_router(router)
    if (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() != "off":
        _boot()
