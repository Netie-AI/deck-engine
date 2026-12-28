"""Local keep/edit/replace/undo on parent and child runs.

Weight is the keep-vs-change *rate* for a design, not a running sum, so a few
popular pages cannot lock the catalog. Edit (typed words, same layout) is a
weak keep. Replace, swap, redesign and undo count as changes.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .catalog import pack_dir

KEEP = {"keep"}
EDIT = {"edit"}
CHANGE = {"replace", "undo"}
CAP = 1.0


def path(store: Path | None) -> Path:
    return pack_dir(store) / "feedback.jsonl"


def record(store: Path | None, ref: str, action: str, *, parent: str = "", child: str = "") -> None:
    if not ref or action not in (KEEP | EDIT | CHANGE):
        return
    row = {"ref": str(ref)[:120], "action": action, "parent": str(parent or "")[:24],
           "child": str(child or "")[:24], "at": int(time.time())}
    f = path(store)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def weights(store: Path | None) -> dict[str, float]:
    """ref -> keep-minus-change rate in [-1, 1]. How often this design is changed."""
    f = path(store)
    if not f.is_file():
        return {}
    keep: dict[str, int] = {}
    edit: dict[str, int] = {}
    change: dict[str, int] = {}
    for line in f.read_text("utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        ref, act = row.get("ref") or "", row.get("action") or ""
        if not ref:
            continue
        if act in KEEP:
            keep[ref] = keep.get(ref, 0) + 1
        elif act in EDIT:
            edit[ref] = edit.get(ref, 0) + 1
        elif act in CHANGE:
            change[ref] = change.get(ref, 0) + 1
    out = {}
    for ref in set(keep) | set(edit) | set(change):
        k, e, c = keep.get(ref, 0), edit.get(ref, 0), change.get(ref, 0)
        n = k + e + c
        if not n:
            continue
        out[ref] = max(-CAP, min(CAP, (k + 0.3 * e - c) / n))
    return out


def note_pages(store: Path | None, pages: list | None, action: str, *, parent: str = "",
               child: str = "") -> None:
    for p in pages or []:
        if isinstance(p, dict) and p.get("ref"):
            record(store, p["ref"], action, parent=parent, child=child)
