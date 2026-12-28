"""Optional private asset loader (`DECK_ENGINE_PRIVATE_ASSETS`).

Purchased third-party reference packs and photos stay outside the repository in a local directory
pointed to by `DECK_ENGINE_PRIVATE_ASSETS`:

    <DECK_ENGINE_PRIVATE_ASSETS>/
      packs/<preset>/manifest.json
      packs/<preset>/refs/...
      refs/...

When `DECK_ENGINE_PRIVATE_ASSETS` is unset, every preset renders with the engine's public CC0
procedural art and caller-supplied assets. When set, `pick_image()` resolves confined local image
files declared in `packs/<preset>/manifest.json` as data URIs and marks the render report with
`do_not_publish: true` whenever a `do_not_publish` asset was used.

`check_repo_clean()` enforces that no `do_not_publish` manifest file (by path, filename or SHA-256
digest) ever lands inside the repository tree.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import subprocess
from pathlib import Path
from typing import Any

from .util import IMAGE_EXT

ENV_VAR = "DECK_ENGINE_PRIVATE_ASSETS"


def root() -> Path | None:
    raw = os.environ.get(ENV_VAR, "").strip()
    if not raw:
        return None
    p = Path(raw).expanduser().resolve()
    return p if p.is_dir() else None


def _safe_child(base: Path, rel: str | Path) -> Path | None:
    cand = (base / rel).resolve()
    if cand == base or base not in cand.parents:
        return None
    return cand


def load_manifest(preset: str | None) -> tuple[dict[str, Any] | None, Path | None]:
    """Return `(manifest_dict, manifest_dir)` for `preset` if `DECK_ENGINE_PRIVATE_ASSETS` holds one."""
    r = root()
    if r is None:
        return None, None
    candidates: list[Path] = []
    if preset:
        p_clean = re_sub_safe(preset)
        if p_clean:
            candidates.append(r / "packs" / p_clean / "manifest.json")
    candidates.append(r / "manifest.json")
    for mf in candidates:
        resolved = _safe_child(r, mf.relative_to(r)) if mf.is_absolute() else _safe_child(r, mf)
        if resolved and resolved.is_file():
            try:
                data = json.loads(resolved.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data, resolved.parent
            except Exception:
                continue
    return None, None


def re_sub_safe(name: str) -> str:
    return "".join(ch for ch in str(name) if ch.isalnum() or ch in ("-", "_"))


def list_refs(preset: str | None = None) -> list[Path]:
    """List reference slide images under `<private_root>/packs/<preset>/refs` and `<private_root>/refs`."""
    r = root()
    if r is None:
        return []
    dirs: list[Path] = []
    if preset:
        ps = re_sub_safe(preset)
        if ps:
            d = _safe_child(r, Path("packs") / ps / "refs")
            if d and d.is_dir():
                dirs.append(d)
    top = _safe_child(r, "refs")
    if top and top.is_dir():
        dirs.append(top)
    out: list[Path] = []
    seen: set[Path] = set()
    for d in dirs:
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix.lower() in IMAGE_EXT and p not in seen:
                seen.add(p)
                out.append(p)
    return out


def _iter_manifest_entries(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    default_dnp = bool(manifest.get("do_not_publish", True))
    raw_items = manifest.get("assets") or manifest.get("images") or manifest.get("items") or []
    entries: list[dict[str, Any]] = []
    if isinstance(raw_items, dict):
        for k, v in raw_items.items():
            if isinstance(v, str):
                entries.append({"id": str(k), "slot": str(k), "src": v, "do_not_publish": default_dnp})
            elif isinstance(v, dict):
                entries.append({"id": str(k), "do_not_publish": default_dnp, **v})
    elif isinstance(raw_items, list):
        for idx, it in enumerate(raw_items):
            if isinstance(it, str):
                entries.append({"id": f"asset-{idx}", "src": it, "do_not_publish": default_dnp})
            elif isinstance(it, dict):
                entries.append({"id": str(it.get("id") or f"asset-{idx}"), "do_not_publish": default_dnp, **it})
    for idx, rf in enumerate(manifest.get("refs") or []):
        if isinstance(rf, str):
            entries.append({"id": f"ref-{idx}", "slot": "ref", "src": rf, "do_not_publish": default_dnp})
        elif isinstance(rf, dict):
            entries.append({"id": str(rf.get("id") or f"ref-{idx}"), "slot": "ref", "do_not_publish": default_dnp, **rf})
    return entries


def pick_image(preset: str | None, slot: str = "content", archetype: str | None = None,
               index: int = 0, used_log: list[dict] | None = None) -> dict[str, Any] | None:
    """Resolve an image from `DECK_ENGINE_PRIVATE_ASSETS` if configured; otherwise return `None`."""
    r = root()
    if r is None:
        return None
    manifest, mdir = load_manifest(preset)
    if manifest is None or mdir is None:
        return None
    entries = [e for e in _iter_manifest_entries(manifest) if e.get("slot") != "ref" and e.get("src")]
    if not entries:
        return None
    matched = [
        e for e in entries
        if (archetype and e.get("archetype") == archetype)
        or (slot and e.get("slot") == slot)
    ] or entries
    chosen = matched[index % len(matched)]
    src_rel = str(chosen["src"])
    cand = _safe_child(r, (mdir / src_rel).relative_to(r) if (mdir / src_rel).is_relative_to(r) else src_rel)
    if cand is None or not cand.is_file() or cand.suffix.lower() not in IMAGE_EXT:
        return None
    mime = mimetypes.guess_type(str(cand))[0] or "image/jpeg"
    uri = f"data:{mime};base64," + base64.b64encode(cand.read_bytes()).decode()
    dnp = bool(chosen.get("do_not_publish", manifest.get("do_not_publish", True)))
    if used_log is not None:
        rec = {"id": str(chosen.get("id") or cand.name), "preset": preset, "slot": slot, "do_not_publish": dnp}
        if rec not in used_log:
            used_log.append(rec)
    return {
        "src": uri,
        "kind": str(chosen.get("kind") or "photo"),
        "licence": "private-do-not-publish" if dnp else str(chosen.get("licence") or "own"),
        "do_not_publish": dnp,
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_active_manifests() -> list[tuple[Path, dict[str, Any]]]:
    r = root()
    if r is None:
        return []
    out: list[tuple[Path, dict[str, Any]]] = []
    for mf in sorted(r.rglob("manifest.json")):
        if _safe_child(r, mf.relative_to(r)):
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    out.append((mf.parent, data))
            except Exception:
                continue
    return out


def check_repo_clean(repo_root: Path, extra_manifests: list[tuple[Path, dict[str, Any]]] | None = None) -> list[str]:
    """Return a list of violations if any `do_not_publish` manifest asset or private pack file sits in `repo_root`."""
    repo_root = Path(repo_root).resolve()
    manifests = list(collect_active_manifests()) + list(extra_manifests or [])
    banned_names: set[str] = set()
    banned_hashes: dict[str, str] = {}
    for mdir, mf in manifests:
        for entry in _iter_manifest_entries(mf):
            if not entry.get("do_not_publish"):
                continue
            src = str(entry.get("src") or "").strip()
            if not src:
                continue
            name = Path(src).name
            if name:
                banned_names.add(name)
            cand = (mdir / src).resolve()
            if cand.is_file():
                banned_hashes[_sha256(cand)] = name or str(cand)
            if entry.get("sha256"):
                banned_hashes[str(entry["sha256"]).lower()] = name or str(entry.get("id") or "do_not_publish")

    # Gather files inside repo (git ls-files when in a git repo, plus direct scan of tracked/public folders)
    repo_files: set[Path] = set()
    git_dir = repo_root / ".git"
    if git_dir.exists():
        proc = subprocess.run(["git", "-C", str(repo_root), "ls-files"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            for ln in proc.stdout.splitlines():
                if ln.strip():
                    p = repo_root / ln.strip()
                    if p.is_file():
                        repo_files.add(p)
    for sub in ("assets", "deck_engine", "examples", "docs", "tests"):
        d = repo_root / sub
        if d.is_dir():
            for p in d.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts:
                    repo_files.add(p)

    violations: list[str] = []
    for f in sorted(repo_files):
        rel = f.relative_to(repo_root).as_posix()
        if "/refs/" in f"/{rel}" and not rel.endswith("README.md") and not rel.endswith(".py"):
            violations.append(f"{rel}: reference image inside repo refs/ folder")
        if rel.startswith("deck_engine/packs/") and rel.endswith("/manifest.json"):
            violations.append(f"{rel}: private pack manifest.json inside repo")
        if f.name in ("private_style.json", "private_style.md"):
            violations.append(f"{rel}: private style profile inside repo")
        elif f.suffix.lower() in {".json", ".md"}:
            try:
                if f.stat().st_size <= 256 * 1024:
                    blob = f.read_text(encoding="utf-8", errors="ignore")
                    if "deck-engine.private-style-profile/1" in blob:
                        violations.append(f"{rel}: private style profile schema inside repo")
            except OSError:
                pass
        if "do_not_publish" in f.name.lower():
            violations.append(f"{rel}: filename marked do_not_publish")
        if f.name in banned_names:
            violations.append(f"{rel}: matches do_not_publish manifest filename '{f.name}'")
        elif banned_hashes and f.suffix.lower() in IMAGE_EXT | {".pptx", ".pdf", ".zip"}:
            digest = _sha256(f)
            if digest in banned_hashes:
                violations.append(f"{rel}: SHA-256 matches do_not_publish asset '{banned_hashes[digest]}'")
    return violations
