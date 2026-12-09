"""Where intake keeps things (docs/LANES.md) and the append-only files.

STORE = DECK_STUDIO_STORE or ~/.deck-studio, read at call time so tests can point it elsewhere.

    STORE/intake/catalog.jsonl        one record per received file; a later line with the same id wins
    STORE/intake/text/<id>.md         masked text of the file
    STORE/intake/log.jsonl            one line per action (who, when, what, labels)
    STORE/intake/cache/<sha256>.json  converted, masked text and OCR result, so nothing is read twice
    STORE/intake/learned_rules.json   cues people taught it with `confirm`
    STORE/intake/org.json, tasks.json the org and the task list (or org.xlsx / tasks.xlsx)

The original file is never copied here: a record keeps its path only.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

_LOCK = threading.RLock()


def root() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def home() -> Path:
    d = root() / "intake"
    d.mkdir(parents=True, exist_ok=True)
    return d


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def text_rel(rid: str) -> str:
    return f"intake/text/{rid}.md"


def text_path(rid: str) -> Path:
    return root() / text_rel(rid)


def cache_path(sha: str) -> Path:
    return home() / "cache" / f"{sha}.json"


# ---------------------------------------------------------------- json lines

def _lines(path: Path) -> list[dict]:
    try:
        raw = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in raw:
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue          # a torn line (a crash mid-write) is skipped, not fatal
    return out


def _append(path: Path, obj: dict) -> None:
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(line)


def _rewrite(path: Path, objs: list[dict]) -> None:
    with _LOCK:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in objs), encoding="utf-8")
        os.replace(tmp, path)


def catalog_file() -> Path:
    return home() / "catalog.jsonl"


def log_file() -> Path:
    return home() / "log.jsonl"


def catalog() -> dict[str, dict]:
    """id -> the latest record (append semantics: a later line with the same id replaces)."""
    out: dict[str, dict] = {}
    for r in _lines(catalog_file()):
        if r.get("id"):
            out[r["id"]] = r
    return out


def put(record: dict) -> dict:
    _append(catalog_file(), record)
    return record


def log(action: str, who: str | None, *, rid: str | None = None, file: str | None = None,
        labels: dict | None = None, **extra) -> dict:
    line = {"when": now(), "who": who, "action": action, "id": rid, "file": file, "labels": labels or {}}
    line.update(extra)
    _append(log_file(), line)
    return line


def log_lines() -> list[dict]:
    return _lines(log_file())


def drop(ids: set[str], who: str | None) -> int:
    """Delete records for good: catalog lines, their text, their cache and the log lines about them.
    Returns how many records went."""
    with _LOCK:
        lines = _lines(catalog_file())
        gone = {r["id"] for r in lines if r.get("id") in ids}
        shas = {r.get("sha256") for r in lines if r.get("id") in gone and r.get("sha256")}
        if catalog_file().exists():
            _rewrite(catalog_file(), [r for r in lines if r.get("id") not in gone])
        if log_file().exists():
            _rewrite(log_file(), [x for x in log_lines() if x.get("id") not in gone])
        rules = read_json(home() / "learned_rules.json", None)    # cues learned from those files (headings, names)
        if isinstance(rules, dict) and isinstance(rules.get("rules"), list):
            keep = [r for r in rules["rules"] if not (isinstance(r, dict) and r.get("from") in gone)]
            if len(keep) != len(rules["rules"]):
                write_json(home() / "learned_rules.json", {**rules, "rules": keep})
        for rid in gone:
            text_path(rid).unlink(missing_ok=True)
        for sha in shas:
            cache_path(sha).unlink(missing_ok=True)
    return len(gone)


# ---------------------------------------------------------------- plain json files

def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, obj) -> None:
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
