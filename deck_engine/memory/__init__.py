"""Structured shared memory for every agent and generation.

    from deck_engine.memory import open as open_memory
    m = open_memory(store)          # SQLite + JSON under the user data dir
    m.write("titles state the result", typ="preference", scope="user")
    text = m.prompt("quarterly review", project=pid, agent="deck")
    m.extract(said, ask=model_ask, project=pid)
    m.accept(agent="deck", project=pid, edited=True, note="title shortened")
    m.consolidate()
    m.map_markdown()

Local first: no external service. Lexical BM25 is the baseline; hashed vectors are optional
(DECK_MEMORY_VECTORS=0 turns them off). A model is never required: extract falls back to rules
when JSON is bad. The engine calls no model (law 3); pass `ask` from the studio when one is there.

Project spaces call this port. Do not reach into store.py from another package.
"""
from __future__ import annotations

from pathlib import Path

from .consolidate import consolidate as _consolidate
from .extract import extract as _extract
from .extract import heard as _heard
from .fold import fold as _fold
from .map import as_json, markdown, write_map
from .retrieve import prompt as _prompt
from .retrieve import retrieve as _retrieve
from .store import Store, default_root
from .types import SCOPES, TYPES, MemoryError

__all__ = ["Memory", "MemoryError", "SCOPES", "TYPES", "default_root", "open", "prompt_for"]

_OPEN: dict[str, "Memory"] = {}


class Memory:
    """The port. One instance per store root."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.store = Store(self.root)
        _fold(self.store, self.root)

    def close(self) -> None:
        self.store.close()

    def write(self, text: str, **k) -> dict | None:
        return self.store.write(text, **k)

    def edit(self, i: str, text: str) -> dict:
        return self.store.edit(i, text)

    def patch_prov(self, i: str, **prov) -> dict:
        return self.store.patch_prov(i, **prov)

    def forget(self, i: str) -> bool:
        gone = self.store.forget(i)
        if gone:
            write_map(self.store)
        return gone

    def get(self, i: str) -> dict | None:
        return self.store.get(i)

    def live(self, **k) -> list[dict]:
        return self.store.live(**k)

    def retrieve(self, query: str = "", **k) -> list[dict]:
        return _retrieve(self.store, query, **k)

    def prompt(self, query: str = "", **k) -> str:
        return _prompt(self.store, query, **k)

    def extract(self, text: str, **k) -> list[dict]:
        return _extract(self.store, text, **k)

    def heard(self, text: str, **k) -> list[dict]:
        return _heard(self.store, text, **k)

    def fold(self) -> dict:
        return _fold(self.store, self.root)

    def consolidate(self) -> dict:
        self.fold()
        return _consolidate(self.store)

    def map_markdown(self) -> str:
        write_map(self.store)
        return markdown(self.store)

    def map_json(self) -> dict:
        return as_json(self.store)

    def accept(self, *, agent: str = "", project: str = "", session: str = "",
               edited: bool = False, deleted: bool = False, note: str = "",
               used: list[str] | None = None) -> dict | None:
        """Write-back after the person accepts, edits or deletes output."""
        if used:
            self.store.touch(used)
        if deleted:
            text = note or f"{agent or 'output'} was thrown away"
            return self.write(text, typ="delete", scope="project" if project else "user",
                              scope_id=project, importance=0.7,
                              provenance={"by": "said", "where": agent, "agent": agent, "session": session})
        if edited:
            text = (note or "").strip()
            if not text or text.endswith("edited by hand") or text.endswith("was edited by hand"):
                return None
            return self.write(text, typ="edit", scope="project" if project else "user",
                              scope_id=project, importance=0.45,
                              provenance={"by": "said", "where": agent, "agent": agent, "session": session})
        if note:
            return self.write(note, typ="pick", scope="project" if project else "user",
                              scope_id=project, importance=0.6,
                              provenance={"by": "said", "where": agent, "agent": agent, "session": session})
        return None


def open(root: Path | str | None = None) -> Memory:
    path = Path(root) if root else default_root()
    key = str(path.resolve()) if path.exists() else str(path)
    got = _OPEN.get(key)
    if got is None:
        got = Memory(path)
        _OPEN[key] = got
    return got


def prompt_for(query: str = "", *, root: Path | str | None = None, project: str = "",
               session: str = "", agent: str = "", budget: int = 800, papers_ok: bool = False) -> str:
    """One call for a generator: the remembered lines that fit this request.
    Paper-learned lines are left out unless papers_ok (Ascend / intranet). Errors are raised."""
    return open(root).prompt(query, project=project, session=session, budget=budget, agent=agent,
                             papers_ok=papers_ok)
