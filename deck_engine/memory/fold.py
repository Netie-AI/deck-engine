"""Index existing learning stores. The original files stay the source of truth; memory holds a pointer and a short line."""
from __future__ import annotations

import json
from pathlib import Path

from .store import Store
from .types import from_kind

# folded id prefixes
FORM, TASTE, LESSON, SAME, MEDIA, WORK = "formbank:", "taste:", "lesson:", "same:", "media:", "work:"


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _forms(store: Store, root: Path, keep: set[str]) -> int:
    n = 0
    bank = _read_json(root / "forms.json", [])
    if not isinstance(bank, list):
        return 0
    for f in bank:
        if not isinstance(f, dict) or not f.get("id"):
            continue
        fid = str(f["id"])[:40]
        kinds = ",".join(str(k) for k in (f.get("kinds") or [])[:6])
        label = str(f.get("en") or f.get("zh") or fid)[:80]
        text = f"form {fid}: {label}" + (f" ({kinds})" if kinds else "")
        folded = FORM + fid
        keep.add(folded)
        if store.write(text, typ="form", scope="user", importance=0.4, folded=folded,
                       provenance={"by": "folded", "where": "formbank", "source": "forms.json"}):
            n += 1
    return n


def _taste(store: Store, root: Path, keep: set[str]) -> int:
    n = 0
    t = _read_json(root / "taste.json", {})
    forms = t.get("forms") if isinstance(t, dict) else None
    if not isinstance(forms, dict):
        return 0
    for fid, pair in list(forms.items())[:80]:
        try:
            kept, moved = float(pair[0]), float(pair[1])
        except (TypeError, ValueError, IndexError):
            continue
        folded = TASTE + str(fid)[:40]
        keep.add(folded)
        if moved > kept:
            text, typ = f"form {fid} was often replaced", "delete"
        else:
            text, typ = f"form {fid} was kept ({kept:.1f} kept, {moved:.1f} changed)", "pick"
        if store.write(text, typ=typ, scope="user", importance=0.45, folded=folded,
                       provenance={"by": "folded", "where": "taste", "source": "taste.json"}):
            n += 1
    return n


def _lessons(store: Store, root: Path, keep: set[str]) -> int:
    p = root / "lessons.jsonl"
    if not p.is_file():
        return 0
    n, seen = 0, {}
    try:
        lines = p.read_text("utf-8").splitlines()[-400:]
    except OSError:
        return 0
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        rule = str(r.get("rule") or "")
        if rule:
            seen[rule] = seen.get(rule, 0) + 1
    for rule, c in sorted(seen.items(), key=lambda x: -x[1])[:12]:
        if c < 2:
            continue
        folded = LESSON + rule[:40]
        keep.add(folded)
        if store.write(f"check {rule} broke in {c} first answers", typ="lesson", scope="user",
                       importance=min(0.9, 0.4 + c / 20), folded=folded,
                       provenance={"by": "folded", "where": "lessons", "source": "lessons.jsonl"}):
            n += 1
    return n


def _same(store: Store, root: Path, keep: set[str]) -> int:
    n = 0
    kinds = root / "cases" / "kinds"
    if kinds.is_dir():
        for d in kinds.iterdir():
            p = d / "kind.json" if d.is_dir() else None
            if p is None or not p.is_file():
                p = d if d.suffix == ".json" else None
            if p is None or not Path(p).is_file():
                continue
            k = _read_json(Path(p), {})
            if not isinstance(k, dict):
                continue
            kid = str(k.get("id") or d.stem)[:40]
            klass = str(k.get("class") or "type")
            zh = str(k.get("zh") or k.get("en") or kid)[:60]
            folded = SAME + kid
            keep.add(folded)
            text = f"same-mode {klass} {kid}: {zh}"
            if store.write(text, typ="style" if klass == "style" else "fact", scope="user",
                           importance=0.5, folded=folded,
                           provenance={"by": "folded", "where": "same-mode", "source": str(Path(p).name)}):
                n += 1
    topics = root / "same" / "topics"
    if topics.is_dir():
        for p in topics.glob("*.json"):
            t = _read_json(p, {})
            slug = str(t.get("slug") or p.stem)[:40]
            folded = SAME + "topic:" + slug
            keep.add(folded)
            if store.write(f"same-mode topic {slug}", typ="style", scope="user", importance=0.4, folded=folded,
                           provenance={"by": "folded", "where": "same-mode", "source": p.name}):
                n += 1
    return n


def _media(store: Store, root: Path, keep: set[str]) -> int:
    mem = _read_json(root / "media" / "memory.json", {})
    if not isinstance(mem, dict):
        return 0
    n = 0
    for use, row in mem.items():
        if not isinstance(row, dict):
            continue
        bits = [f"{k}={row[k]}" for k in ("layout", "palette", "size", "style", "accent") if row.get(k)]
        if not bits:
            continue
        folded = MEDIA + str(use)[:40]
        keep.add(folded)
        if store.write(f"poster {use}: " + ", ".join(bits), typ="style", scope="user", importance=0.55, folded=folded,
                       provenance={"by": "folded", "where": "media", "source": "media/memory.json"}):
            n += 1
    return n


def _migrate_work(store: Store, root: Path) -> int:
    """Old two-shelf JSON becomes typed rows, once. The JSON files stay readable."""
    n = 0
    files = [(root / "work" / "memory.json", "user", "")]
    proj = root / "same" / "projects"
    if proj.is_dir():
        for d in proj.iterdir():
            if (d / "memory.json").is_file():
                files.append((d / "memory.json", "project", d.name))
    for path, scope, sid in files:
        items = _read_json(path, [])
        if not isinstance(items, list):
            continue
        for x in items:
            if not isinstance(x, dict) or x.get("old") or not x.get("text"):
                continue
            typ, sc = from_kind(str(x.get("kind") or ""), scope == "project")
            ident = str(x.get("id") or "")
            got = store.write(str(x["text"]), typ=typ, scope=sc, scope_id=sid if sc == "project" else "",
                              importance=0.8 if x.get("by") == "said" else 0.55,
                              provenance={"by": x.get("by") or "learned", "where": x.get("where") or "",
                                          "source": path.name, "migrated": True},
                              ident=ident if ident else "")
            if got:
                n += 1
    return n


def fold(store: Store, root: Path | None = None) -> dict:
    """Bring formbank, taste, lessons, same-mode, media likes and old work memory into the index."""
    root = Path(root or store.root)
    keep: set[str] = set()
    if not store.meta("migrated_work"):
        migrated = _migrate_work(store, root)
        store.meta("migrated_work", "1")
    else:
        migrated = 0
    added = {
        "migrated": migrated,
        "forms": _forms(store, root, keep),
        "taste": _taste(store, root, keep),
        "lessons": _lessons(store, root, keep),
        "same": _same(store, root, keep),
        "media": _media(store, root, keep),
    }
    added["dropped"] = store.drop_folded_missing(keep)
    return added
