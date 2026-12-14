"""Persistent lessons: what the checks caught in past first answers, fed into the next prompt.

Every studio run (deck or app) records the rules its FIRST answer broke, before any repair, in
<store>/lessons.jsonl: one line per rule per run, rule name and one example message, never the user's
words or numbers beyond what the check message itself says. The next prompt of the same kind starts
with the rules that broke most often, so the model avoids them instead of repairing them.

Nothing here calls a model. The file is the user's own (the studio store), never the repo.
Settings: DECK_STUDIO_STORE (default ~/.deck-studio), DECK_STUDIO_LESSONS=0 turns it off.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from pathlib import Path

KEEP = 2000          # lines kept; older ones are dropped when the file grows past twice this
SHOW = 8             # rules shown in a prompt
MIN_SEEN = 2         # a rule must have broken in at least this many runs before it is shown


def _on() -> bool:
    return os.environ.get("DECK_STUDIO_LESSONS", "1") != "0"


def path(store: Path | None = None) -> Path:
    root = Path(store) if store else Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
    return root / "lessons.jsonl"


def _short(msg: str, n: int = 160) -> str:
    msg = re.sub(r"\s+", " ", str(msg)).strip()
    return msg if len(msg) <= n else msg[: n - 3] + "..."


def record(kind: str, issues: list[dict], store: Path | None = None) -> int:
    """Record the fail rules of a first answer (one line per rule). Returns how many were written."""
    if not _on():
        return 0
    seen: dict[str, str] = {}
    for x in issues or []:
        if isinstance(x, dict) and x.get("severity") == "fail" and x.get("rule"):
            seen.setdefault(str(x["rule"]), _short(x.get("msg", "")))
    if not seen:
        return 0
    p = path(store)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            for rule, msg in seen.items():
                f.write(json.dumps({"t": int(time.time()), "kind": kind, "rule": rule, "msg": msg}, ensure_ascii=False) + "\n")
        lines = p.read_text("utf-8").splitlines()
        if len(lines) > 2 * KEEP:
            p.write_text("\n".join(lines[-KEEP:]) + "\n", "utf-8")
    except OSError:
        return 0
    return len(seen)


def top(kind: str, n: int = SHOW, store: Path | None = None) -> list[tuple[str, int, str]]:
    """(rule, runs, latest example) for the rules that broke most often in first answers of this kind."""
    p = path(store)
    if not _on() or not p.exists():
        return []
    count: Counter = Counter()
    example: dict[str, str] = {}
    for line in p.read_text("utf-8").splitlines()[-KEEP:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("kind") == kind and r.get("rule"):
            count[r["rule"]] += 1
            example[r["rule"]] = r.get("msg", "")
    return [(rule, c, example[rule]) for rule, c in count.most_common() if c >= MIN_SEEN][:n]


def preamble(kind: str, store: Path | None = None) -> str:
    """Text to put in front of the next prompt, or "" when there is nothing learned yet."""
    rows = top(kind, store=store)
    if not rows:
        return ""
    out = ["## Lessons from past runs (these failed the checks in earlier first answers; get them right the first time)"]
    out += [f"- {rule} (failed in {c} runs). Example: {msg}" for rule, c, msg in rows]
    return "\n".join(out) + "\n\n"
