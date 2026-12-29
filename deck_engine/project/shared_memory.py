"""Project spaces use memory only through deck_engine.memory.open(store).

This module keeps no store of its own. Papers stay in the ontology. When the shared
memory package is not on this tree yet, calls return empty and the papers still answer.
"""
from __future__ import annotations

from pathlib import Path


def store_root(folder: Path) -> Path:
    """User data dir for a CLI project folder or a studio same/projects/<id> folder."""
    folder = Path(folder)
    if folder.parent.name == "projects" and folder.parent.parent.name == "same":
        return folder.parent.parent.parent
    if folder.parent.name == "projects":
        return folder.parent.parent
    return folder


def shared(store: Path | None):
    """The shared memory for this store, or None when the package is not installed."""
    if store is None:
        return None
    try:
        from deck_engine.memory import open as open_memory
    except ImportError:
        return None
    try:
        return open_memory(store)
    except Exception:
        return None


def retrieve(store: Path | None, query: str, project_id: str = "") -> list[dict]:
    """Memory lines this question found. Empty when the shared package is not on the tree."""
    mem = shared(store)
    if mem is None:
        return []
    try:
        scopes = [("user", "")]
        if project_id:
            scopes.append(("project", project_id))
        rows = mem.retrieve(query, scopes=scopes, budget=800) or []
    except Exception:
        return []
    out = []
    for r in rows:
        text = str(r.get("text") or "").strip()
        if text:
            out.append({"id": r.get("id") or "", "text": text, "scope": r.get("scope") or "",
                        "type": r.get("type") or "", "kind": "memory"})
    return out


def prompt(store: Path | None, query: str, project_id: str = "") -> str:
    rows = retrieve(store, query, project_id)
    if rows:
        return "Remembered (follow it, never quote it as a source; for project):\n" + "\n".join(f"- {r['text']}" for r in rows)
    mem = shared(store)
    if mem is None:
        return ""
    try:
        return mem.prompt(query, project=project_id or "", agent="project") or ""
    except Exception:
        return ""


def remember(store: Path | None, text: str, project_id: str, typ: str = "preference") -> dict | None:
    mem = shared(store)
    if mem is None or not project_id:
        return None
    try:
        return mem.write(text, typ=typ, scope="project", scope_id=project_id,
                         provenance={"by": "said", "where": "project", "agent": "project"})
    except Exception:
        return None
