"""Import DeepSeek Harness skills into Deck Studio's skillbook at runtime.

Copied skills live in the user's store (STORE/skillbook/dsh-<slug>/), never in
the repo. Text only. Existing studio skills are not overwritten (a taken slug
gets a suffix, same as skillbook import).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import skillbook

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
SKIP_ROOTS = {"node_modules", ".git", "dsh-runtimes", "sessions", "attachments", "storages"}


def dsh_home(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home)
    raw = (os.environ.get("DSH_HOME") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".dsh"


def skill_roots(home: Path | None = None, extra: list[Path] | None = None) -> list[Path]:
    """User and extra skill directories. Bundled app skills are not copied (they are DSH's)."""
    root = dsh_home(home)
    out = [root / "skills"]
    env_off = (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"
    if not env_off:
        out.append(Path.home() / ".agents" / "skills")
    for p in extra or []:
        out.append(Path(p))
    return [p for p in out if p.is_dir()]


def find_skills(home: Path | None = None, extra: list[Path] | None = None) -> list[Path]:
    """SKILL.md files under the harness skill roots (one folder per skill)."""
    found: list[Path] = []
    for root in skill_roots(home, extra):
        try:
            for p in sorted(root.rglob("SKILL.md")):
                if any(part in SKIP_ROOTS or part.startswith(".") for part in p.relative_to(root).parts):
                    continue
                found.append(p)
        except OSError:
            continue
    return found


def _front_ok(text: str) -> bool:
    try:
        skillbook._validate(text)
        return True
    except skillbook.SkillError:
        return False


def _adapt(text: str, slug: str) -> str:
    """Make a DSH SKILL.md acceptable to skillbook, or empty if it cannot be saved."""
    text = (text or "").lstrip("\ufeff").replace("\r\n", "\n")
    if _front_ok(text):
        return text
    meta, body = skillbook._split(text)
    name = (meta.get("name") or slug)[:60]
    desc = (meta.get("description") or name)[:1024]
    body = body.strip() or name
    rebuilt = (
        f"---\nname: {name}\ndescription: {desc}\ntriggers: {meta.get('triggers') or slug}\n"
        f"output: any\n---\n\n{body}\n"
    )
    return rebuilt if _front_ok(rebuilt) else ""


def import_into(store: Path, home: Path | None = None, extra: list[Path] | None = None) -> dict:
    """Copy harness skills into STORE/skillbook. Returns {imported, skipped, slugs} (no file bodies)."""
    imported, skipped, slugs = [], [], []
    taken = set(skillbook._slugs(store))
    for path in find_skills(home, extra):
        slug_src = path.parent.name.lower()
        slug_src = re.sub(r"[^a-z0-9]+", "-", slug_src).strip("-")[:40] or "skill"
        if not SLUG.match(slug_src):
            skipped.append(slug_src)
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped.append(slug_src)
            continue
        text = _adapt(raw, slug_src)
        if not text:
            skipped.append(slug_src)
            continue
        slug = f"dsh-{slug_src}"[:60]
        if slug in taken or (skillbook._home(store) / slug).exists():
            skipped.append(slug)
            continue
        try:
            skillbook.save(store, slug, text)
        except skillbook.SkillError:
            skipped.append(slug)
            continue
        imported.append(slug)
        taken.add(slug)
        slugs.append(slug)
    return {"imported": imported, "skipped": skipped, "slugs": slugs, "n": len(imported)}
