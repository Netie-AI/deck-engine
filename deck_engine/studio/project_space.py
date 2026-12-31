"""Studio wiring for project spaces: reuse papers.read, optional model, style of the last deck.

The engine package deck_engine.project does the store and the rules. This module may call a model.
"""
from __future__ import annotations

import re
from pathlib import Path

from deck_engine.project import space as S
from deck_engine.project.harness import ask_json

from . import spend


def reader(name: str, blob: bytes):
    from .cases.papers import read
    return read(name, blob)


def asker():
    from .cases import ai
    ok, _ = ai.ready()
    if not ok:
        return None

    def ask(system: str, prompt: str, need: str) -> dict:
        from . import kb_fill
        return kb_fill.ask(system, prompt, 8000, need)
    return ask


def index_same(folder: Path, ask=None) -> dict:
    """The index after an upload: by rules, at once. No model is asked while the page waits, and none for the papers of an example."""
    onto = S.index_folder(folder, ask=ask, reader=reader)
    _keep_samples(folder)
    return onto


def read_new(folder: Path) -> None:
    """A model reads the papers it has not read yet, all of them in one question. Called by the work that needs it (an answer with places,
    the action map), inside its job; never by an upload."""
    onto, rec = S.load_onto(folder), S.store._read(Path(folder) / "project.json", {}) or {}
    now = {f["id"] for f in rec.get("files") or []}
    if onto.get("facts") and now == {f["id"] for f in onto.get("files") or []} and now <= set(onto.get("by_model") or []):
        return
    with spend.inside(f"papers-{Path(folder).name}", "chat papers", Path(folder).name):
        index_same(folder, asker())


def _keep_samples(folder: Path) -> None:
    """A finished pptx/docx in the project is a sample other chats and projects can follow."""
    folder = Path(folder)
    store = folder.parent.parent.parent if folder.parent.name == "projects" and folder.parent.parent.name == "same" else None
    if store is None:
        return
    rec = {}
    try:
        import json
        rec = json.loads((folder / "project.json").read_text("utf-8"))
    except (OSError, ValueError):
        return
    from . import same
    known = {(s.get("sha"), s.get("file") or s.get("name")) for s in same.samples(store)}
    for f in rec.get("files") or []:
        name = str(f.get("name") or "")
        if Path(name).suffix.lower() not in (".pptx", ".docx"):
            continue
        hits = [p for p in (folder / "files").glob(f"{f['id']}.*") if p.suffix.lower() == Path(name).suffix.lower()]
        if not hits:
            continue
        if any(sha == f.get("sha") for sha, _ in known):
            continue
        try:
            same.add_sample(store, name, hits[0].read_bytes(), "deck" if name.lower().endswith(".pptx") else "doc")
        except Exception:
            continue


def previous_sample(store: Path, text: str, make: str = "") -> dict | None:
    """The newest finished deck or doc that matches this request, across projects and samples."""
    from . import same
    want = (make or "").lower()
    keys = [w.lower() for w in re.findall(r"[A-Za-z]{4,}|[\u3400-\u9fff]{2,}", text or "")]
    keys = [k for k in keys if k not in {"like", "previous", "report", "deck", "make", "胶片", "报告", "一份", "上次"}]
    ranked = []
    for s in same.samples(store):
        kind = s.get("kind") or ""
        if want and kind and kind != want:
            continue
        hay = f"{s.get('name') or ''} {s.get('file') or ''} {s.get('say') or ''}".lower()
        score = sum(1 for k in keys if k in hay) + (2 if any(w in hay for w in ("probation", "转正", "答辩")) and any(w in (text or "").lower() for w in ("probation", "转正", "答辩")) else 0)
        ranked.append((score, s.get("at") or 0, s))
    if not ranked:
        # finished files still sitting in a project, not yet copied to samples
        for p in same.projects(store):
            d = store / "same" / "projects" / p["id"]
            rec = {}
            try:
                import json
                rec = json.loads((d / "project.json").read_text("utf-8"))
            except (OSError, ValueError):
                continue
            for f in rec.get("files") or []:
                name = str(f.get("name") or "")
                ext = Path(name).suffix.lower()
                kind = "deck" if ext == ".pptx" else "doc" if ext == ".docx" else ""
                if not kind or (want and kind != want):
                    continue
                hay = f"{name} {p.get('name') or ''} {p.get('about') or ''}".lower()
                score = sum(1 for k in keys if k in hay)
                ranked.append((score, f.get("at") or p.get("at") or 0, {"id": "", "name": name, "kind": kind, "file": name, "project": p["id"], "fid": f["id"], "sha": f.get("sha")}))
    if not ranked:
        return None
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    best = ranked[0]
    if best[0] <= 0 and not any(w in (text or "").lower() for w in ("previous", "上次", "之前", "like")):
        return None
    return best[2]


def cite_answer(folder: Path, query: str, lang: str = "zh") -> dict:
    return S.ask(folder, query, asker=asker(), project_id=folder.name, lang=lang)


def style_of(folder: Path) -> dict:
    rec = {}
    try:
        import json
        rec = json.loads((folder / "project.json").read_text("utf-8"))
    except (OSError, ValueError):
        rec = {}
    look = rec.get("look") or rec.get("style") or {}
    runs = folder / "runs"
    if not look and runs.is_dir():
        newest = sorted((p for p in runs.glob("*/run.json")), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in newest:
            try:
                import json
                run = json.loads(p.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            look = (run.get("style") or {})
            if look:
                break
    return look if isinstance(look, dict) else {}


def enrich_or_rules(ask, system, prompt, need, schema, fallback):
    return ask_json(ask, system, prompt, need, schema, fallback)
