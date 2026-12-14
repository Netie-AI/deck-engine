"""Read the intake lane's catalog (docs/LANES.md): STORE/intake/catalog.jsonl and the masked text
in STORE/intake/text/<id>.md. Read-only; gates never write the intake store."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from . import read_jsonl, store

USABLE = ("filed", "confirmed")   # status "ask": intake is not sure what the file is


def catalog_path() -> Path:
    return store() / "intake" / "catalog.jsonl"


def records(project: str | None = None) -> list[dict]:
    """Catalog records, a later line with the same id replacing the earlier one (LANES.md)."""
    by_id: dict[str, dict] = {}
    for r in read_jsonl(catalog_path()):
        rid = r.get("id")
        if not isinstance(rid, str) or not rid:
            continue
        by_id.pop(rid, None)        # re-insert so the order follows the latest line
        by_id[rid] = r
    out = list(by_id.values())
    if project is not None:
        out = [r for r in out if r.get("project") == project]
    return out


def projects() -> list[str]:
    return sorted({r["project"] for r in records() if isinstance(r.get("project"), str) and r["project"]})


def received(rec: dict) -> datetime | None:
    v = rec.get("received")
    if not isinstance(v, str):
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def received_date(rec: dict) -> date | None:
    d = received(rec)
    return d.date() if d else None


def for_artifact(recs: list[dict], artifact: str) -> tuple[list[dict], list[dict]]:
    """(usable records newest first, records intake still asks about)."""
    hits = [r for r in recs if r.get("artifact") == artifact]
    order = {id(r): i for i, r in enumerate(hits)}
    hits.sort(key=lambda r: (received(r) is not None, received(r) and received(r).timestamp() or 0, order[id(r)]),
              reverse=True)
    return [r for r in hits if r.get("status") in USABLE], [r for r in hits if r.get("status") not in USABLE]


def text_lines(rec: dict) -> list[str] | None:
    """The masked text, one string per line; None when it cannot be read (never guessed)."""
    rel = rec.get("text")
    if not isinstance(rel, str) or not rel:
        return None
    root = (store() / "intake" / "text").resolve()
    p = (store() / rel).resolve()
    if root not in p.parents:      # a record may only point inside the intake text folder
        return None
    try:
        return p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None


def cite(rec: dict, line: int | None = None, text: str | None = None) -> dict:
    c = {"catalog_id": rec.get("id"), "file": rec.get("file"), "line": line}
    if text is not None:
        c["text"] = text.strip()[:120]
    return c
