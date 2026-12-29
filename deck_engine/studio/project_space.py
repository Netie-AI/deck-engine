"""Studio wiring for project spaces: reuse papers.read, optional model, style of the last deck.

The engine package deck_engine.project does the store and the rules. This module may call a model.
"""
from __future__ import annotations

from pathlib import Path

from deck_engine.project import space as S
from deck_engine.project.harness import ask_json


def reader(name: str, blob: bytes):
    from .cases.papers import read
    return read(name, blob)


def asker():
    from .cases import ai
    ok, _ = ai.ready()
    if not ok:
        return None

    def ask(system: str, prompt: str, need: str) -> dict:
        from . import kb_fill
        return kb_fill.ask(system, prompt, 8000, need)
    return ask


def index_same(folder: Path) -> dict:
    return S.index_folder(folder, ask=asker(), reader=reader)


def cite_answer(folder: Path, query: str, lang: str = "zh") -> dict:
    return S.ask(folder, query, asker=asker(), project_id=folder.name, lang=lang)


def style_of(folder: Path) -> dict:
    rec = {}
    try:
        import json
        rec = json.loads((folder / "project.json").read_text("utf-8"))
    except (OSError, ValueError):
        rec = {}
    look = rec.get("look") or rec.get("style") or {}
    runs = folder / "runs"
    if not look and runs.is_dir():
        newest = sorted((p for p in runs.glob("*/run.json")), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in newest:
            try:
                import json
                run = json.loads(p.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            look = (run.get("style") or {})
            if look:
                break
    return look if isinstance(look, dict) else {}


def enrich_or_rules(ask, system, prompt, need, schema, fallback):
    return ask_json(ask, system, prompt, need, schema, fallback)
