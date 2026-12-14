"""Gates lane: delivery review points (ATI, ATB, DTRB, DR1, DR2, PMO, ISDP, maintenance) on one
process ontology. Each gate runs the same flow: collect materials from the intake catalog, rule
pre-check (pass / fail / unknown, every check cites its source), reviewer agent in shadow mode,
human decides, recurring human comments become draft rule proposals. A boss summary says where
every project is stuck.

Contract with the other lanes: docs/LANES.md. Everything here is a DRAFT until Jian Hong confirms
the gate definitions (ontology.json, confirmed: false). Studio family: may import
deck_engine.studio.model; the engine imports none of this.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRAFT_NOTE = "DRAFT: gate definitions and checks are not confirmed by Jian Hong."


def store() -> Path:
    """STORE = DECK_STUDIO_STORE or ~/.deck-studio, read at call time (tests point it at a tmp dir)."""
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def gates_dir() -> Path:
    d = store() / "gates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_jsonl(path: Path) -> list[dict]:
    """Every JSON object line; broken lines are skipped, never fatal."""
    out = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            v = json.loads(ln)
        except ValueError:
            continue
        if isinstance(v, dict):
            out.append(v)
    return out


def append_jsonl(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
