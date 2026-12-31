"""First steps (static/guide.js): how far the person has come. Kept in the store and not in the browser, because the exe opens on a
changing port and a browser forgets with it. Only level ids and dates are kept, never what was done in a level."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .. import same

LEVELS = Path(__file__).resolve().parents[1] / "static" / "guide.json"
LOCK = threading.Lock()


def ids() -> list[str]:
    return [x["id"] for x in json.loads(LEVELS.read_text("utf-8"))["levels"]]


def state(store: Path) -> dict:
    got, known = same._read(store / "guide.json", {}) or {}, ids()
    keep = lambda k: {i: str(d) for i, d in (got.get(k) or {}).items() if i in known}      # noqa: E731
    return {"done": keep("done"), "later": keep("later"), "off": got.get("off") or "", "at": got.get("at") or "", "of": len(known)}


def mark(store: Path, done: str = "", later: str = "", off: bool = False, at: str | None = None) -> dict:
    """One thing that happened: a level done, a level put off, "not now", or the place to go on from ("change:1", "" for none)."""
    known = ids()
    level, _, step = (at or "").partition(":")
    if any(i and i not in known for i in (done, later, level)) or step and not (step.isdigit() and len(step) < 3):
        raise ValueError("没有这一关")
    with LOCK:
        x, today = state(store), time.strftime("%Y-%m-%d")
        if done:
            x["done"].setdefault(done, today)
            x["later"].pop(done, None)
        if later and later not in x["done"]:
            x["later"][later] = today
        if off:
            x["off"] = today
        if at is not None:
            x["at"] = at
        store.mkdir(parents=True, exist_ok=True)
        same._write(store / "guide.json", {k: v for k, v in x.items() if k != "of"})
    return x
