"""Open a finished file and change it by hand: one shell for workbooks, documents, slides and pictures (docs/EDITORS.md).

The file is the truth. An editor never keeps a model of its own that is exported at the end: every step is applied to the file itself, so
what an editor does not understand (a chart, a macro sheet, a theme, a comment) is still there afterwards. Each step is a new version on
disk, so undo works after a restart, and the original is never written to.

    kinds: sheet .xlsx | word .docx | slides .pptx | image .png .jpg .webp
    <store>/edit/<eid>/meta.json, v0000.<ext> (the original), v0001.<ext> ...

A kind registers itself with `kind(name, exts, view, apply)`: view(path, q) says what the page draws, apply(path, step) returns the new
bytes and one line for the history. Steps are plain JSON, so a person's click and a model's answer go the same way."""
from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ID = re.compile(r"^[0-9a-f]{12}$")
KEEP = 300                                  # versions of one file that stay on disk
LOCKS: dict[str, threading.Lock] = {}


class EditError(ValueError):
    """A step that cannot be done, in words for the person (Chinese | English)."""


@dataclass
class Kind:
    name: str
    exts: tuple[str, ...]
    view: Callable[[Path, dict], dict]
    apply: Callable[[Path, dict], tuple[bytes, str]]
    keep: str = ""                          # ending of the versions after the original, for a kind whose versions are a list of what was done (json)
    out: Callable[[Path, dict], tuple[bytes, str, str]] | None = None      # (version, meta) -> bytes, name, type to download; None: the version itself


KINDS: dict[str, Kind] = {}


def kind(name: str, exts: tuple[str, ...], view, apply, keep: str = "", out=None) -> None:
    KINDS[name] = Kind(name, exts, view, apply, keep, out)


def kind_of(name: str) -> Kind:
    ext = Path(name).suffix.lower().lstrip(".")
    k = next((k for k in KINDS.values() if ext in k.exts), None)
    if not k:
        raise EditError(f"这种文件还不能在这里改：.{ext} | This kind of file cannot be changed here: .{ext}")
    return k


def _dir(store: Path, eid: str) -> Path:
    if not ID.match(eid or "") or not (d := store / "edit" / eid).is_dir():
        raise FileNotFoundError(eid)
    return d


def _meta(d: Path) -> dict:
    return json.loads((d / "meta.json").read_text("utf-8"))


def _save(d: Path, m: dict) -> None:
    (tmp := d / "meta.tmp").write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    tmp.replace(d / "meta.json")


def open_file(store: Path, name: str, blob: bytes, origin: dict | None = None) -> dict:
    """A file from the person or a result of a chat (origin: pid, cid, rid). A result opened twice is the same work, not a second copy."""
    k, ext = kind_of(name), Path(name).suffix.lower().lstrip(".")
    if origin:
        for f in (store / "edit").glob("*/meta.json"):
            if (m := json.loads(f.read_text("utf-8"))).get("origin") == origin:
                return m
    eid = secrets.token_hex(6)
    d = store / "edit" / eid
    d.mkdir(parents=True)
    (d / f"v0000.{ext}").write_bytes(blob)
    m = {"id": eid, "name": Path(name).name, "kind": k.name, "ext": ext, "origin": origin, "at": time.time(), "now": 0, "steps": []}
    try:
        k.view(d / f"v0000.{ext}", {})
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        if isinstance(e, EditError):
            raise
        raise EditError(f"打不开这个文件（{type(e).__name__}） | This file cannot be opened ({type(e).__name__})") from None
    _save(d, m)
    return m


def _file(m: dict, n: int) -> str:
    return f"v{n:04d}.{(KINDS[m['kind']].keep if n and m['kind'] in KINDS else '') or m['ext']}"


def path(store: Path, eid: str) -> tuple[Path, dict]:
    d = _dir(store, eid)
    m = _meta(d)
    return d / _file(m, m["now"]), m


def view(store: Path, eid: str, q: dict) -> dict:
    f, m = path(store, eid)
    return KINDS[m["kind"]].view(f, q)


def note(store: Path, eid: str, **k) -> None:
    with LOCKS.setdefault(eid, threading.Lock()):
        d = _dir(store, eid)
        _save(d, {**_meta(d), **k})


def state(m: dict) -> dict:
    """What the top bar shows."""
    return {**{k: m[k] for k in ("id", "name", "kind", "ext", "origin", "now")}, "back": m.get("back", 0), "undo": m["steps"][m["now"] - 1]["say"] if m["now"] else None,
            "redo": m["steps"][m["now"]]["say"] if m["now"] < len(m["steps"]) else None,
            "history": [{"n": i + 1, "say": s["say"], "at": s["at"], "by": s["by"]} for i, s in enumerate(m["steps"])][-60:]}


def step(store: Path, eid: str, s: dict, by: str = "me", at: int | None = None) -> dict:
    """One change. at: the version the page was showing; another window that is behind is told so instead of writing over newer work."""
    with LOCKS.setdefault(eid, threading.Lock()):
        f, m = path(store, eid)
        if at is not None and at != m["now"]:
            raise EditError("这个文件在另一个窗口改过了，刷新一下再改 | This file was changed in another window: reload, then change it")
        blob, say = KINDS[m["kind"]].apply(f, s)
        for old in m["steps"][m["now"]:]:                   # a change after undo: what was undone is gone
            (f.parent / old["file"]).unlink(missing_ok=True)
        n = m["now"] + 1
        name = _file(m, n)
        (f.parent / name).write_bytes(blob)
        m["steps"] = [*m["steps"][:m["now"]], {"say": say[:120], "at": time.time(), "by": by, "file": name}]
        m["now"], m["at"] = n, time.time()
        for old in m["steps"][:-KEEP]:
            (f.parent / old["file"]).unlink(missing_ok=True)
        _save(f.parent, m)
        return m


def go(store: Path, eid: str, n: int) -> dict:
    """Undo, redo, or any version of the history."""
    with LOCKS.setdefault(eid, threading.Lock()):
        f, m = path(store, eid)
        if not 0 <= n <= len(m["steps"]) or not (f.parent / _file(m, n)).is_file():
            raise EditError("没有这一步了 | That step is no longer there")
        m["now"] = n
        _save(f.parent, m)
        return m


def recent(store: Path) -> list[dict]:
    got = [json.loads(f.read_text("utf-8")) for f in (store / "edit").glob("*/meta.json")]
    return [{k: m[k] for k in ("id", "name", "kind", "at", "now")} for m in sorted(got, key=lambda m: -m["at"])[:60]]
