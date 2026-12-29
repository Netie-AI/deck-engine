"""Project spaces: one folder per project, papers in, an ontology with provenance, cited answers, a two-page map.

The engine holds no keys and calls no model (law 3). A caller may pass an asker; bad JSON falls back to rules.
Memory is only `deck_engine.memory.open(store)`. This package keeps no memory store of its own.
Upload indexes facts and finished-deck page titles into the project index.
"""
from .space import (
    add_file,
    ask,
    build,
    create,
    delete,
    demo,
    drop_file,
    index_folder,
    list_projects,
    make_map,
    rename,
    take_mention,
)

__all__ = [
    "add_file", "ask", "build", "create", "delete", "demo", "drop_file",
    "index_folder", "list_projects", "make_map", "rename", "take_mention",
]
