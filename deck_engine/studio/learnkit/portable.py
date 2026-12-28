"""Export and import the private learning store as a folder or zip for another laptop.

Packs catalog/, knowledge/ (glossary, criteria, standards, guides, memory.jsonl) and style/.
No keys, no originals of company files. Paths with .. are refused.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import zipfile
from pathlib import Path

from .catalog import pack_dir, store_root
from .knowledge import root as knowledge_root

PARTS = ("catalog", "knowledge", "style")
MAX_ZIP = 20_000_000
MAX_FILE = 2_000_000
SKIP = re.compile(r"(?i)(^|/)\.|(^|/)__macosx/|api[_\- ]?key|secret|token|password|\.env")


def style_dir(store: Path | None = None) -> Path:
    return store_root(store) / "style"


def _parts(store: Path | None) -> dict[str, Path]:
    return {
        "catalog": pack_dir(store),
        "knowledge": knowledge_root(store),
        "style": style_dir(store),
    }


def _rel_files(root: Path) -> list[tuple[str, Path]]:
    if not root.is_dir():
        return []
    out = []
    for f in root.rglob("*"):
        if not f.is_file() or f.is_symlink():
            continue
        rel = f.relative_to(root).as_posix()
        if ".." in rel.split("/") or SKIP.search(rel):
            continue
        if f.stat().st_size > MAX_FILE:
            continue
        out.append((rel, f))
    return out


def export_dir(store: Path | None, dest: Path) -> Path:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name, src in _parts(store).items():
        for rel, f in _rel_files(src):
            t = dest / name / rel
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)
            copied += 1
    (dest / "manifest.json").write_text(json.dumps(
        {"schema": "deck-engine.learnkit/1", "parts": list(PARTS), "files": copied}, indent=1), "utf-8")
    return dest


def export_zip(store: Path | None, dest: Path | None = None) -> bytes:
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"schema": "deck-engine.learnkit/1", "parts": list(PARTS)}))
        for name, src in _parts(store).items():
            for rel, f in _rel_files(src):
                z.writestr(f"{name}/{rel}", f.read_bytes())
                n += 1
                if buf.tell() > MAX_ZIP:
                    raise ValueError("learning pack is over 20 MB")
    data = buf.getvalue()
    if dest:
        Path(dest).write_bytes(data)
    return data


def _safe_zip(blob: bytes) -> list[tuple[str, bytes]]:
    if len(blob) > MAX_ZIP:
        raise ValueError("zip over 20 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as e:
        raise ValueError("not a zip") from e
    out = []
    for i in z.infolist():
        if i.is_dir():
            continue
        name = i.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or SKIP.search(name):
            raise ValueError(f"refused path: {name[:80]}")
        if i.file_size > MAX_FILE:
            continue
        head = parts[0]
        if head == "manifest.json":
            continue
        if head not in PARTS:
            continue
        out.append((name, z.read(i)))
    return out


def import_zip(store: Path | None, blob: bytes) -> dict:
    files = _safe_zip(blob)
    dests = _parts(store)
    n = 0
    for name, data in files:
        head, rel = name.split("/", 1)
        target = dests[head] / rel
        if dests[head].resolve() not in target.resolve().parents and target.resolve() != dests[head].resolve():
            raise ValueError("refused path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        n += 1
    return {"ok": True, "files": n}


def import_dir(store: Path | None, src: Path) -> dict:
    src = Path(src)
    if (src / "manifest.json").is_file() or any((src / p).is_dir() for p in PARTS):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in PARTS:
                d = src / p
                if not d.is_dir():
                    continue
                for rel, f in _rel_files(d):
                    z.writestr(f"{p}/{rel}", f.read_bytes())
        return import_zip(store, buf.getvalue())
    raise ValueError("folder has no catalog/, knowledge/ or style/")
