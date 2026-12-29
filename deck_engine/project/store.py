"""One folder per project under the user data dir. JSON for the record, SQLite for the index."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
from pathlib import Path

ID = re.compile(r"^[0-9a-f]{12}$")
NAME = re.compile(r"^[^\\/\x00-\x1f]{1,80}$")


class SpaceError(ValueError):
    pass


def default_store() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def home(store: Path | None = None) -> Path:
    d = (store or default_store()) / "projects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, o) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(json.dumps(o, ensure_ascii=False, indent=1), "utf-8")
    t.replace(p)


def _dir(store: Path, pid: str) -> Path:
    if not ID.match(pid):
        raise FileNotFoundError(pid)
    d = home(store) / pid
    if not d.is_dir() or not (d / "project.json").is_file():
        raise FileNotFoundError(pid)
    return d


def create(store: Path, name: str, about: str = "") -> dict:
    name = (name or "").strip()
    if not NAME.match(name):
        raise SpaceError("a project needs a short name")
    pid = secrets.token_hex(6)
    d = home(store) / pid
    d.mkdir(parents=True)
    (d / "files").mkdir()
    rec = {"id": pid, "name": name, "about": (about or "").strip()[:600], "at": time.time(),
           "files": [], "style": {}, "asked": False}
    _write(d / "project.json", rec)
    _db(d).close()
    return rec


def list_projects(store: Path) -> list[dict]:
    out = []
    root = home(store)
    for d in root.glob("*"):
        rec = _read(d / "project.json")
        if rec and ID.match(d.name):
            out.append({k: rec.get(k) for k in ("id", "name", "about", "at")} | {"files": len(rec.get("files") or [])})
    return sorted(out, key=lambda p: -(p.get("at") or 0))


def load(store: Path, pid: str) -> tuple[Path, dict]:
    d = _dir(store, pid)
    rec = _read(d / "project.json", {})
    rec["id"] = pid
    return d, rec


def save(d: Path, rec: dict) -> None:
    rec = {k: v for k, v in rec.items() if k != "id"} | {"id": d.name}
    body = dict(rec)
    body.pop("id", None)
    _write(d / "project.json", {**_read(d / "project.json", {}), **body, "id": d.name})


def rename(store: Path, pid: str, name: str, about: str | None = None) -> dict:
    d, rec = load(store, pid)
    name = (name or "").strip()
    if not NAME.match(name):
        raise SpaceError("a project needs a short name")
    rec["name"] = name
    if about is not None:
        rec["about"] = about.strip()[:600]
    rec["at"] = time.time()
    save(d, rec)
    rec["id"] = pid
    return rec


def delete(store: Path, pid: str) -> None:
    d = _dir(store, pid)
    shutil.rmtree(d)


def sha_of(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def add_bytes(store: Path, pid: str, name: str, blob: bytes) -> dict:
    d, rec = load(store, pid)
    name = re.sub(r"[\\/\x00-\x1f]+", "_", name)[-160:]
    digest = hashlib.sha1(blob).hexdigest()
    if any(f.get("sha") == digest for f in rec.get("files") or []):
        raise SpaceError(f"{name}: this file is already in the project")
    fid = secrets.token_hex(6)
    ext = Path(name).suffix.lower() or ".bin"
    (d / "files" / f"{fid}{ext}").write_bytes(blob)
    item = {"id": fid, "name": name, "sha": digest, "size": len(blob), "ext": ext}
    rec.setdefault("files", []).append(item)
    rec["at"] = time.time()
    rec["asked"] = False
    save(d, rec)
    return item


def drop_file(store: Path, pid: str, fid: str) -> dict:
    d, rec = load(store, pid)
    rec["files"] = [f for f in rec.get("files") or [] if f["id"] != fid]
    if re.fullmatch(r"[0-9a-f]{12}", fid):
        for f in (d / "files").glob(f"{fid}.*"):
            f.unlink()
    rec["at"] = time.time()
    save(d, rec)
    return rec


def file_path(d: Path, item: dict) -> Path:
    ext = item.get("ext") or Path(item["name"]).suffix.lower()
    p = d / "files" / f"{item['id']}{ext}"
    if p.is_file():
        return p
    hits = list((d / "files").glob(f"{item['id']}.*"))
    if not hits:
        raise FileNotFoundError(item["id"])
    return hits[0]


def _db(d: Path) -> sqlite3.Connection:
    con = sqlite3.connect(d / "index.sqlite")
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS units (id TEXT PRIMARY KEY, file TEXT, name TEXT, loc TEXT, para INTEGER, quote TEXT);
        CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, kind TEXT, text TEXT, quote TEXT, file TEXT, name TEXT, loc TEXT, unit TEXT);
        CREATE TABLE IF NOT EXISTS links (a TEXT, b TEXT, kind TEXT, why TEXT);
    """)
    return con


def write_index(d: Path, onto: dict) -> None:
    con = _db(d)
    try:
        con.execute("DELETE FROM units")
        con.execute("DELETE FROM facts")
        con.execute("DELETE FROM links")
        con.executemany("INSERT INTO units VALUES (?,?,?,?,?,?)",
                        [(u["id"], u["file"], u["name"], u["loc"], u.get("para") or 0, u["quote"]) for u in onto.get("units") or []])
        con.executemany("INSERT INTO facts VALUES (?,?,?,?,?,?,?,?)",
                        [(f["id"], f.get("kind") or "info", f["text"], f.get("quote") or "", f.get("file") or "",
                          f.get("name") or "", f.get("loc") or "", f.get("unit") or "") for f in onto.get("facts") or []])
        con.executemany("INSERT INTO links VALUES (?,?,?,?)",
                        [(x["a"], x["b"], x.get("kind") or "same", x.get("why") or "") for x in onto.get("links") or []])
        con.commit()
    finally:
        con.close()
    _write(d / "ontology.json", onto)


def read_onto(d: Path) -> dict:
    return _read(d / "ontology.json", {}) or {}
