"""App Studio over HTTP: a FastAPI router the Deck Studio app mounts (deck_engine/studio/app.py).

    GET  /app/                      the page (static/index.html, appstudio.css, appstudio.js)
    /api/app/...                    projects, files, start (understand), build, versions, revise, kind, panel
    /api/app/versions/<id>/run/     a full-stack version running: the fixed UI, and its API on the version's app.db

Projects live in the studio store under apps/<id>/: project.json (with the Cursor agent id, never the key),
data/<name>.json (tables), notes/<id>/ (files, read by deck_engine/studio/notes.py) and versions/<id>/.
A full-stack version (meta engine "stack", every build since 0.2) holds app/ (app.json, app.db, server.py,
static/: the folder the user downloads and runs), _check/ (a screenshot per screen), report.json, meta.json,
panel.json and shot.png; its preview runs the same App class as the standalone server, in process, with a
Content-Security-Policy that allows connections to this studio only. Earlier static versions hold site/ and
data.json and keep their sandboxed, no-connection preview. Jobs run on the Deck Studio pool and are read back
through its GET /api/jobs/{id}.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import traceback
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from deck_engine import engine
from deck_engine.studio import app as deck
from deck_engine.studio import build, model, notes, pace, privacy
from deck_engine.studio import data as D

from . import VERSION, check, cursor, formats as F, fullstack, panel, stack, work, ready
from .runtime.server import App

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
ID = re.compile(r"^[a-z0-9]{6,32}$")
check.LOCK = deck.RENDER
stack.LOCK = deck.RENDER
STAGES = {
    "understand": [("data", "Read your files"), ("understand", "Understand the request and the files")],
    "build": [("data", "Read the files"), ("write", "Build the app"), ("check", "Check, run and repair"), ("files", "Save the app")],
    "revise": [("write", "Make the change"), ("check", "Check, run and repair"), ("files", "Save the app")],
    "kind": [("write", "Change the kind"), ("check", "Check, run and repair"), ("files", "Save the app")],
    "panel": [("read", "Read the app and your files"), ("panel", "The panel reviews it")],
}
CSP = ("default-src 'none'; script-src 'self' {o}; style-src 'self' {o} 'unsafe-inline'; img-src 'self' {o} data: blob:; "
       "font-src 'self' {o} data:; media-src 'self' {o} data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; "
       "frame-ancestors 'self'; sandbox allow-scripts")
RUN_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
           "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")
APPS: dict[str, tuple[float, App]] = {}


def store() -> Path:
    return deck.STORE / "apps"     # read at call time: the tests point the deck store elsewhere


def _pdir(pid: str) -> Path:
    if not ID.match(pid or ""):
        raise HTTPException(404, {"error": "not found"})
    d = store() / pid
    if not (d / "project.json").is_file():
        raise HTTPException(404, {"error": "no such app project"})
    return d


def _project(pid: str) -> dict:
    return deck._read(_pdir(pid) / "project.json")


def _save(pid: str, p: dict) -> None:
    p["updated"] = deck._now()
    deck._write(store() / pid / "project.json", p)


def _sets(pid: str, p: dict | None = None) -> list[dict]:
    p = p or _project(pid)
    return [ds for ds in (deck._read(_pdir(pid) / "data" / f"{n}.json") for n in p.get("datasets") or []) if ds]


def _nroot(pid: str) -> Path:
    return _pdir(pid) / "notes"


def _notes(pid: str, p: dict | None = None) -> list[dict]:
    p = p or _project(pid)
    return [m for m in (notes.load(_nroot(pid), nid) for nid in p.get("notes") or []) if m]


def _find(vid: str) -> tuple[str, Path]:
    if not ID.match(vid or ""):
        raise HTTPException(404, {"error": "not found"})
    for d in store().glob(f"*/versions/{vid}"):
        if (d / "meta.json").is_file():
            return d.parent.parent.name, d
    raise HTTPException(404, {"error": "no such app version"})


def _site(d: Path) -> dict[str, bytes]:
    site = d / "site"
    return {f.relative_to(site).as_posix(): f.read_bytes() for f in sorted(site.rglob("*")) if f.is_file()} if site.is_dir() else {}


# ---------------------------------------------------------------- jobs (the Deck Studio pool and job table)

def _job(kind: str, pid: str, label: str) -> dict:
    j = {"id": deck._new_id(), "kind": kind, "engine": "app", "project": pid, "label": label, "status": "running",
         "created": deck._now(), "result": None, "error": None,
         "stages": [{"key": k, "label": t, "state": "pending", "detail": "", "ms": None} for k, t in STAGES[kind]]}
    with deck.LOCK:
        deck.JOBS[j["id"]] = j
        for x in sorted(deck.JOBS.values(), key=lambda x: x["created"])[:-200]:
            deck.JOBS.pop(x["id"], None)
    return j


def _launch(j: dict, fn, *a) -> dict:
    stage = deck._stager(j)

    def run():
        try:
            j["result"] = fn(stage, *a)
            j["status"] = "done"
        except (cursor.CursorError, model.ModelError, build.BuildError, D.DataInputError, engine.SpecError, notes.NoteError) as e:
            deck._fail(j, stage, "; ".join(e.errors[:6]) if hasattr(e, "errors") else str(e))
        except Exception as e:  # keep the app up; the trace goes to the console, not the browser
            traceback.print_exc()
            deck._fail(j, stage, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")
    deck.POOL.submit(pace.heard(j, run))
    return {"job": j["id"]}


def _progress(stage, key):
    def cb(status, secs):
        stage(key, "running", f"Cursor agent {status.lower().replace('_', ' ')}, {secs}s")
    return cb


# ---------------------------------------------------------------- work

def _used(p: dict, metas: list[dict], sets: list[dict]) -> tuple[list[dict], list[dict]]:
    und = p.get("understanding") or {}
    skip_f = {f["file"] for f in und.get("files") or [] if f.get("use") is False}
    skip_d = {d["dataset"] for d in und.get("data") or [] if d.get("use") is False}
    return [m for m in metas if m["id"] not in skip_f], [ds for ds in sets if ds["name"] not in skip_d]


def _opts(pid: str, p: dict) -> dict:
    req = p.get("request") or {}
    und, answers = p.get("understanding"), p.get("answers") or {}
    st = work.settle(und, answers, req)
    metas, sets = _used(p, _notes(pid, p), _sets(pid, p))
    root = _nroot(pid)
    private = work.private_all(sets, metas)
    files = work.files_raw(root, metas)
    ans = work.answers_text(und, answers)
    return {"prompt": req.get("prompt") or "", "kind": st["kind"], "lang": st["lang"], "purpose": st["purpose"],
            "title": work.title_of(st["kind"], st["lang"], req.get("prompt") or "", files, st["title"], sets),
            "answers": ans, "sets": sets, "private": private, "files": files, "metas": metas, "root": root, "req": req,
            "free": "\n".join([req.get("prompt") or "", ans, notes.all_text(root, metas)]),
            "cursor_off": (und or {}).get("cursor_error") or "",
            "project": p.get("memory_project") or pid, "store": str(deck.STORE)}


def _do_understand(stage, pid: str):
    stage("data", "running")
    p = _project(pid)
    sets, metas = _sets(pid, p), _notes(pid, p)
    req = p.get("request") or {}
    if not (req.get("prompt") or "").strip() and not sets and not metas:
        raise build.BuildError("say what the app is for, or add files")
    stage("data", "done", f"{len(metas)} file(s), {len(sets)} table(s)")
    w = fullstack.writer()
    stage("understand", "running", {"cursor": "a Cursor agent is reading (a few minutes)",
                                    "model": f"the {w['label']} is reading"}.get(w["by"], "no model key: reading by rules"))
    res, agent = work.understand(req, sets, _nroot(pid), metas, progress=_progress(stage, "understand"))
    p = _project(pid)
    p["understanding"], p["answers"], p["agent"] = res, {}, agent
    p["title"] = p.get("title") or res["app"].get("title") or ""
    _save(pid, p)
    stage("understand", "done", f"{len(res['questions'])} question(s)" + (f" from the {res['writer']}" if res.get("writer") else "")
          + (" (Cursor did not answer: rules)" if res.get("cursor_error") else "")
          + (f" ({w['label']} did not answer: rules)" if res.get("model_error") else ""))
    return {"understanding": res}


def _materialiser(out: Path):
    state = {"last": None}

    def write_site(files: dict[str, bytes]):
        site = out / "site"
        shutil.rmtree(site, ignore_errors=True)
        for path, blob in files.items():
            f = site / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(blob)
        state["last"] = files
        return site, out / "shot.png"
    return write_site, state


def _save_version(stage, pid: str, vid: str, out: Path, res: dict, o: dict, extra: dict, state: dict) -> dict:
    stage("files", "running")
    if state.get("last") is not res["files"]:
        site, shot = _materialiser(out)[0](res["files"])
        check.run(site, shot)                       # the screenshot of the files kept; their checks are already in res
    rep = check.report(res.get("issues") or [], res["files"])
    deck._write(out / "report.json", rep)
    deck._write(out / "data.json", res["data"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, blob in sorted(res["files"].items()):
            z.writestr(f"app/{path}", blob)
    (out / "app.zip").write_bytes(buf.getvalue())
    p = _project(pid)
    meta = {"created": deck._now(), "kind": extra.get("kind"), "label": extra.get("label"), "parent": extra.get("parent"),
            "by": res.get("by"), "app_kind": o["kind"], "lang": o["lang"], "title": res["data"].get("title"),
            "gaps": res.get("gaps") or [], "notes": res.get("notes") or "", "rounds": res.get("rounds", 0),
            "usage": res.get("usage") or [], "rev": len(p.get("versions") or []) + 1}
    deck._write(out / "meta.json", meta)
    p.setdefault("versions", []).append(vid)
    p["current"] = vid
    p["title"] = res["data"].get("title") or p.get("title") or ""
    if res.get("agent"):
        p["agent"] = res["agent"]
    _save(pid, p)
    stage("files", "done", check.summary_line(rep))
    return {"version": vid}


def _stack(d: Path) -> bool:
    return (d / "app" / "app.json").is_file()


def _save_stack(stage, pid: str, vid: str, out: Path, res: dict, o: dict, extra: dict) -> dict:
    """A full-stack version: app/ and _check/ are already in out (fullstack.write); report, meta, project."""
    stage("files", "running")
    rep = {**res["report"], "files": _app_files(out / "app")}
    rep["bytes"] = sum(f["bytes"] for f in rep["files"])
    deck._write(out / "report.json", rep)
    p = _project(pid)
    meta = {"created": deck._now(), "engine": "stack", "kind": extra.get("kind"), "label": extra.get("label"),
            "parent": extra.get("parent"), "by": res.get("by"), "app_kind": res["spec"]["app"].get("kind") or o["kind"],
            "lang": res["spec"]["app"].get("lang") or o["lang"], "title": res["spec"]["app"].get("title") or o.get("title") or "",
            "gaps": res.get("gaps") or [], "notes": res.get("notes") or "", "rounds": res.get("rounds", 0),
            "usage": res.get("usage") or [], "writer": res.get("writer"), "rev": len(p.get("versions") or []) + 1}
    deck._write(out / "meta.json", meta)
    p.setdefault("versions", []).append(vid)
    p["current"] = vid
    p["title"] = meta["title"] or p.get("title") or ""
    if res.get("agent"):
        p["agent"] = res["agent"]
    _save(pid, p)
    stage("files", "done", f"{rep['score']}/100, {rep['fails']} fail(s), {rep['warns']} warning(s)")
    return {"version": vid}


def _app_files(folder: Path) -> list[dict]:
    return [{"path": f.relative_to(folder).as_posix(), "bytes": f.stat().st_size}
            for f in sorted(folder.rglob("*")) if f.is_file() and "__pycache__" not in f.parts]


def _do_build(stage, pid: str, kind: str | None = None, parent: str | None = None):
    stage("data", "running")
    p = _project(pid)
    o = _opts(pid, p)
    if kind:
        o["kind"] = kind
        o["title"] = work.title_of(kind, o["lang"], o["prompt"], o["files"], "", o["sets"])
    stage("data", "done", f"{F.label(o['kind'], 'en')}, {'Chinese' if o['lang'] == 'zh' else 'English'}, "
                          f"{len(o['sets'])} table(s), {len(o['files'])} document(s)")
    vid = deck._new_id()
    out = store() / pid / "versions" / vid
    res = fullstack.write(o, p.get("agent"), out, stage=stage, progress=_progress(stage, "write"))
    label = f"Kind: {F.label(o['kind'], 'en')}" if kind else {"cursor": "Built by Cursor", "model": f"Built by the {res.get('writer')}"}.get(
        res["by"], "Built by rules from your files")
    return _save_stack(stage, pid, vid, out, res, o, {"kind": "kind" if kind else "build", "label": label, "parent": parent})


def _do_revise(stage, pid: str, vid: str, instruction: str):
    _, d = _find(vid)
    p = _project(pid)
    o = _opts(pid, p)
    meta = deck._read(d / "meta.json", {})
    o["kind"], o["lang"] = F.norm(meta.get("app_kind")) or o["kind"], meta.get("lang") or o["lang"]
    nv = deck._new_id()
    out = store() / pid / "versions" / nv
    label = "Panel fixes applied" if instruction.startswith("Apply the review panel") else f"Revised: {instruction.strip()[:60]}"
    if _stack(d):
        current = deck._read(d / "app" / "app.json", {})
        res = fullstack.revise(o, p.get("agent"), current, instruction, out, stage=stage, progress=_progress(stage, "write"))
        return _save_stack(stage, pid, nv, out, res, o, {"kind": "revise", "label": label, "parent": vid})
    mat, state = _materialiser(out)
    res = work.revise(o, pid, p.get("agent"), _site(d), instruction, stage=stage, progress=_progress(stage, "write"), materialise=mat)
    return _save_version(stage, pid, nv, out, res, o, {"kind": "revise", "label": label, "parent": vid}, state)


def _do_kind(stage, pid: str, vid: str, kind: str):
    _, d = _find(vid)
    p = _project(pid)
    o = _opts(pid, p)
    meta = deck._read(d / "meta.json", {})
    o["lang"] = meta.get("lang") or o["lang"]
    stage("write", "running")
    st = work.settle(p.get("understanding"), p.get("answers") or {}, p.get("request") or {})
    o["title"] = work.title_of(kind, o["lang"], o["prompt"], o["files"], st["title"], o["sets"])   # a derived title follows the kind
    files = work.rekind(o, pid, _site(d), kind)
    o["kind"] = kind
    stage("write", "done", F.label(kind, "en"))
    nv = deck._new_id()
    out = store() / pid / "versions" / nv
    mat, state = _materialiser(out)
    res = work.check_only({"files": files, "data": work.data_of(o, pid), "by": meta.get("by"), "agent": p.get("agent"),
                           "gaps": meta.get("gaps") or [], "rounds": 0}, o, stage, mat)
    return _save_version(stage, pid, nv, out, res, o, {"kind": "kind", "label": f"Kind: {F.label(kind, 'en')}", "parent": vid}, state)


def _do_panel(stage, pid: str, vid: str):
    _, d = _find(vid)
    rep, meta, data = deck._read(d / "report.json", {}), deck._read(d / "meta.json", {}), deck._read(d / "data.json", {})
    files = _site(d)
    if _stack(d):
        files = {"app.json": (d / "app" / "app.json").read_bytes()}
        spec = json.loads(files["app.json"])
        data = {"title": spec["app"].get("title"), "lang": spec["app"].get("lang"), "summary": spec["app"].get("purpose"),
                "tables": [{"label": t.get("label") or n, "rows": [None] * next((x["rows"] for x in (rep.get("data") or {}).get("tables", []) if x["table"] == n), 0),
                            "columns": [{"type": "number" if c.get("type") in ("integer", "number", "money", "percent") else "text", "label": c.get("label") or k}
                                        for k, c in (t.get("columns") or {}).items()]} for n, t in (spec.get("tables") or {}).items()],
                "docs": [], "qa": []}
    p = _project(pid)
    stage("read", "running")
    stage("read", "done", f"{len(files)} file(s)")
    w = fullstack.writer()
    stage("panel", "running", {"cursor": "a fresh Cursor agent as the panel (a few minutes)",
                               "model": f"the {w['label']} as the panel"}.get(w["by"], "no model key: reviewing by rules"))
    res, usage = panel.review(files, data, rep, meta.get("app_kind") or "dashboard", brief=(p.get("request") or {}).get("prompt") or "",
                              progress=_progress(stage, "panel"))
    res["model"], res["created"] = usage.get("model"), deck._now()
    deck._write(d / "panel.json", res)
    stage("panel", "done", f"{res['score']}/100, {res['verdict']}")
    return {"panel": res}


def _summary(pid: str, vid: str, d: Path) -> dict:
    if _stack(d):
        return _summary_stack(pid, vid, d)
    meta, rep, data = deck._read(d / "meta.json", {}), deck._read(d / "report.json", {}), deck._read(d / "data.json", {})
    return {"id": vid, "project": pid, "created": meta.get("created"), "label": meta.get("label"), "rev": meta.get("rev"),
            "kind": meta.get("kind"), "parent": meta.get("parent"), "app_kind": meta.get("app_kind"), "by": meta.get("by"),
            "lang": meta.get("lang"), "title": meta.get("title") or data.get("title", ""),
            "score": rep.get("score"), "fails": rep.get("fails", 0), "warns": rep.get("warns", 0), "ok": rep.get("ok", False),
            "issues": rep.get("issues") or [], "files": rep.get("files") or [], "bytes": rep.get("bytes", 0),
            "gaps": meta.get("gaps") or [], "notes": meta.get("notes") or "", "rounds": meta.get("rounds", 0),
            "data": {"tables": [{"label": t["label"], "rows": len(t["rows"]), "columns": len(t["columns"])} for t in data.get("tables") or []],
                     "sections": sum(len(x["sections"]) for x in data.get("docs") or []), "cards": len(data.get("qa") or [])},
            "shot": (d / "shot.png").is_file(), "panel": deck._read(d / "panel.json"),
            "panel_files": panel.file_list({f["path"]: b"" for f in rep.get("files") or []}),
            "engine": "static", "preview": f"/api/app/versions/{vid}/site/index.html"}


def _summary_stack(pid: str, vid: str, d: Path) -> dict:
    meta, rep = deck._read(d / "meta.json", {}), deck._read(d / "report.json", {})
    spec = deck._read(d / "app" / "app.json", {})
    tables = spec.get("tables") or {}
    loaded = {x["table"]: x for x in (rep.get("data") or {}).get("tables", [])}
    return {"id": vid, "project": pid, "created": meta.get("created"), "label": meta.get("label"), "rev": meta.get("rev"),
            "kind": meta.get("kind"), "parent": meta.get("parent"), "app_kind": meta.get("app_kind"), "by": meta.get("by"),
            "lang": meta.get("lang"), "title": meta.get("title") or (spec.get("app") or {}).get("title", ""),
            "score": rep.get("score"), "fails": rep.get("fails", 0), "warns": rep.get("warns", 0), "ok": rep.get("ok", False),
            "issues": rep.get("issues") or [], "files": rep.get("files") or [], "bytes": rep.get("bytes", 0),
            "gaps": meta.get("gaps") or [], "notes": meta.get("notes") or "", "rounds": meta.get("rounds", 0),
            "data": {"tables": [{"label": t.get("label") or n, "rows": (loaded.get(n) or {}).get("rows", 0),
                                 "of": (loaded.get(n) or {}).get("of"), "columns": len(t.get("columns") or {}),
                                 "edit": bool(t.get("edit"))} for n, t in tables.items()],
                     "sections": 0, "cards": 0, "assumptions": (rep.get("data") or {}).get("assumptions") or []},
            "screens": [{"id": s.get("id"), "title": s.get("title")} for s in spec.get("screens") or []],
            "shots": sorted(f.name for f in (d / "_check").glob("*.png")) if (d / "_check").is_dir() else [],
            "shot": (d / "shot.png").is_file(), "panel": deck._read(d / "panel.json"),
            "panel_files": ["app.json"], "engine": "stack", "preview": f"/api/app/versions/{vid}/run/", "writer": meta.get("writer")}


# ---------------------------------------------------------------- HTTP

class Start(BaseModel):
    prompt: str = Field("", max_length=20000)
    kind: str | None = None
    lang: str | None = None


class Build(BaseModel):
    answers: dict = Field(default_factory=dict)
    kind: str | None = None
    lang: str | None = None


class Revise(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=4000)


class Kind(BaseModel):
    kind: str


class PanelFix(BaseModel):
    picks: list[int] | None = None


def _check_choice(kind, lang):
    if kind and F.norm(kind) not in F.KINDS:
        raise HTTPException(422, {"error": f"no app kind '{kind}'"})
    if lang and lang not in ("zh", "en"):
        raise HTTPException(422, {"error": "language is zh or en"})


router = APIRouter()


@router.get("/app", include_in_schema=False)
def app_redirect():
    return RedirectResponse("/app/")


@router.get("/app/", include_in_schema=False)
def page():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for f in ("appstudio.css", "appstudio.js"):
        html = html.replace(f"/app/static/{f}", f"/app/static/{f}?v={int((STATIC / f).stat().st_mtime)}")
    html = html.replace("/static/studio.css", f"/static/studio.css?v={int((deck.STATIC / 'studio.css').stat().st_mtime)}")
    return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@router.get("/app/static/{name}", include_in_schema=False)
def static(name: str):
    if not re.fullmatch(r"[a-z0-9\-]+\.(css|js|svg|png)", name) or not (STATIC / name).is_file():
        raise HTTPException(404, {"error": "not found"})
    return FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})


@router.get("/app/static/ready/{name}", include_in_schema=False)
def ready_picture(name: str):
    if not re.fullmatch(r"[a-z0-9]+-(en|zh)\.jpg", name) or not (STATIC / "ready" / name).is_file():
        raise HTTPException(404, {"error": "not found"})
    return FileResponse(STATIC / "ready" / name, headers={"Cache-Control": "no-cache"})


@router.get("/api/app/info")
def info():
    w = fullstack.writer()
    return {"version": VERSION, "kinds": F.public(), "cursor": {**cursor.credential(), "base": cursor.BASE, "model": cursor.model_id()},
            "writer": {"by": w["by"], "label": w["label"]},
            "model": {k: v for k, v in model.info().items() if k in ("available", "provider", "provider_label", "llm_model", "credential")},
            "langs": [{"key": "zh", "label": "中文"}, {"key": "en", "label": "English"}]}


def make_ready(app_id: str, lang: str = "en", rows: bool = True, stage=None) -> tuple[str, str]:
    """A ready-made app as a project of its own: (project id, version id). No model. With rows, its CSV tables are the project's
    data, so a change in words or a rebuild later works on them."""
    stage = stage or (lambda *a, **k: None)
    if app_id not in ready.APPS:
        raise HTTPException(404, {"error": f"no ready app '{app_id}'"})
    stage("data", "running")
    spec, files = ready.build(app_id, lang, rows)
    sets = ready.sets(files)
    pid = new_project()["id"]
    p = _project(pid)
    for ds in sets:
        deck._write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
        p["datasets"].append(ds["name"])
    name = spec["app"]["title"]
    p.update(title=name, request={"prompt": f"{name}. {spec['app']['purpose']}", "kind": None, "lang": spec["app"]["lang"], "ready": app_id})
    _save(pid, p)
    stage("data", "done", f"{len(spec['tables'])} table(s)" + ("" if rows else ", empty"))
    stage("check", "running", "loading every row, running every query and screen")
    vid = deck._new_id()
    out = store() / pid / "versions" / vid
    o = {"sets": sets, "files": [], "private": [], "free": f"amounts in {spec['app'].get('currency') or ''}", "kind": spec["app"]["kind"], "lang": spec["app"]["lang"], "title": name}
    best = fullstack.make(spec, o, out / "try-0", [], [])
    fullstack._keep(best, out)
    stage("check", "done", fullstack._line(best["report"]))
    _save_stack(stage, pid, vid, out, {**best, "by": "ready", "writer": "ready-made", "gaps": [], "notes": "", "rounds": 0, "usage": []}, o,
                {"kind": "build", "label": "Ready-made app", "parent": None})
    return pid, vid


class Ready(BaseModel):
    lang: str = "en"
    rows: bool = True


@router.get("/api/app/ready")
def ready_apps():
    return {"apps": ready.catalog()}


@router.post("/api/app/ready/{app_id}")
def open_ready(app_id: str, x: Ready):
    _check_choice(None, x.lang)
    pid, vid = make_ready(app_id, x.lang, x.rows)
    return {"id": pid, "version": vid, "score": deck._read(_find(vid)[1] / "report.json", {}).get("score")}


@router.get("/api/app/ready/{app_id}/tables.zip")
def ready_tables(app_id: str, lang: str = "en"):
    """The example rows as CSV files: the columns to fill when somebody brings their own."""
    if app_id not in ready.APPS:
        raise HTTPException(404, {"error": f"no ready app '{app_id}'"})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in ready.build(app_id, lang)[1].items():
            z.writestr(name, b"\xef\xbb\xbf" + blob)          # Excel reads Chinese right only with the mark in front
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{app_id}-tables.zip"'})


@router.get("/api/app/projects")
def projects():
    out = []
    for f in store().glob("*/project.json"):
        p = deck._read(f, {})
        cur = p.get("current")
        row = {"id": f.parent.name, "title": p.get("title") or (p.get("request") or {}).get("prompt", "")[:80] or "Untitled",
               "updated": p.get("updated"), "versions": len(p.get("versions") or []), "current": cur,
               "kind": ((p.get("understanding") or {}).get("app") or {}).get("kind") or (p.get("request") or {}).get("kind")}
        if cur and (f.parent / "versions" / cur / "report.json").is_file():
            rep = deck._read(f.parent / "versions" / cur / "report.json", {})
            row.update(score=rep.get("score"), fails=rep.get("fails", 0))
        out.append(row)
    return sorted(out, key=lambda r: -(r["updated"] or 0))[:100]


@router.post("/api/app/projects")
def new_project():
    pid = deck._new_id()
    deck._write(store() / pid / "project.json", {"id": pid, "created": deck._now(), "updated": deck._now(), "title": "",
                                                  "datasets": [], "notes": [], "versions": [], "current": None, "agent": None})
    return {"id": pid}


@router.get("/api/app/projects/{pid}")
def get_project(pid: str):
    p = _project(pid)
    vers = []
    for vid in p.get("versions") or []:
        m = deck._read(_pdir(pid) / "versions" / vid / "meta.json", {})
        r = deck._read(_pdir(pid) / "versions" / vid / "report.json", {})
        vers.append({"id": vid, "label": m.get("label"), "rev": m.get("rev"), "created": m.get("created"),
                     "score": r.get("score"), "fails": r.get("fails", 0), "by": m.get("by")})
    return {**{k: p.get(k) for k in ("id", "title", "request", "understanding", "answers", "current", "created", "updated")},
            "has_agent": bool(p.get("agent")),
            "tables": [D.public(ds, preview=4) for ds in _sets(pid, p)], "files": [notes.public(m) for m in _notes(pid, p)],
            "versions": vers}


@router.delete("/api/app/projects/{pid}")
def delete_project(pid: str):
    shutil.rmtree(_pdir(pid))
    return {"ok": True}


@router.post("/api/app/projects/{pid}/files")
async def add_file(pid: str, request: Request, filename: str):
    """Any file: a table becomes a table the app shows; everything else is read as text and pictures."""
    from starlette.concurrency import run_in_threadpool
    p = _project(pid)
    if int(request.headers.get("content-length") or 0) > notes.MAX_BYTES:
        raise HTTPException(422, {"error": f"{filename}: over {notes.MAX_BYTES // 1_000_000} MB"})
    blob = await request.body()
    name = filename[:200]
    ext = Path(name).suffix.lower()
    if ext in deck.DATA_EXT or (ext == ".txt" and deck._looks_tabular(blob)):
        try:
            from deck_engine.studio import shape as _shape    # hard Excel made tidy by rules first
            made = _shape.read(name, blob, set(p.get("datasets") or []))
        except D.DataInputError as e:
            if ext != ".txt":
                raise HTTPException(422, {"error": str(e)})
        else:
            if len(p.get("datasets") or []) + len(made) > D.MAX_SETS:
                raise HTTPException(422, {"error": f"at most {D.MAX_SETS} tables per app"})
            for ds in made:
                ds["private"] = privacy.scan(ds)
                deck._write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
            p["datasets"] = list(p.get("datasets") or []) + [ds["name"] for ds in made]
            _save(pid, p)
            return {"tables": [D.public(ds, preview=4) for ds in made], "files": []}
    if len(p.get("notes") or []) >= 40:
        raise HTTPException(422, {"error": "at most 40 files per app"})
    try:
        meta = await run_in_threadpool(notes.add, _nroot(pid), name, blob)
    except notes.NoteError as e:
        raise HTTPException(422, {"error": str(e)})
    p = _project(pid)
    p.setdefault("notes", []).append(meta["id"])
    _save(pid, p)
    return {"tables": [], "files": [notes.public(meta)]}


@router.delete("/api/app/projects/{pid}/files/{fid}")
def drop_file(pid: str, fid: str):
    p = _project(pid)
    if fid in (p.get("notes") or []):
        p["notes"].remove(fid)
        shutil.rmtree(_nroot(pid) / fid, ignore_errors=True)
    elif fid in (p.get("datasets") or []):
        p["datasets"].remove(fid)
        (_pdir(pid) / "data" / f"{fid}.json").unlink(missing_ok=True)
    else:
        raise HTTPException(404, {"error": "no such file"})
    _save(pid, p)
    return {"ok": True}


@router.post("/api/app/projects/{pid}/start")
def start(pid: str, x: Start):
    _check_choice(x.kind, x.lang)
    p = _project(pid)
    p["request"] = x.model_dump()
    _save(pid, p)
    return _launch(_job("understand", pid, "Understand"), _do_understand, pid)


@router.post("/api/app/projects/{pid}/build")
def build_app(pid: str, x: Build):
    _check_choice(x.kind, x.lang)
    p = _project(pid)
    p["answers"] = deck._clean_answers(x.answers)
    req = p.setdefault("request", {})
    for k in ("kind", "lang"):
        if getattr(x, k) is not None:
            req[k] = getattr(x, k) or None
    _save(pid, p)
    return _launch(_job("build", pid, "Build the app"), _do_build, pid)


@router.get("/api/app/versions/{vid}")
def version(vid: str):
    pid, d = _find(vid)
    return _summary(pid, vid, d)


@router.get("/api/app/versions/{vid}/shot.png")
def shot(vid: str):
    _, d = _find(vid)
    if not (d / "shot.png").is_file():
        raise HTTPException(404, {"error": "no screenshot"})
    return FileResponse(d / "shot.png", media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/api/app/versions/{vid}/site/{path:path}")
def site_file(vid: str, path: str, request: Request):
    """The app's own files for the preview iframe: sandboxed, no connections, scripts from here only."""
    _, d = _find(vid)
    p = check.safe_path(path or "index.html")
    f = (d / "site" / p) if p else None
    if not f or not f.is_file() or (d / "site").resolve() not in f.resolve().parents:
        raise HTTPException(404, {"error": "no such file"})
    origin = f"{request.url.scheme}://{request.url.netloc}"
    return FileResponse(f, media_type=check.EXT[f.suffix.lower()],
                        headers={"Content-Security-Policy": CSP.format(o=origin), "X-Content-Type-Options": "nosniff",
                                 "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"})


@router.get("/api/app/versions/{vid}/app.zip")
def app_zip(vid: str):
    _, d = _find(vid)
    if _stack(d):
        rep, meta = deck._read(d / "report.json", {}), deck._read(d / "meta.json", {})
        title = re.sub(r"[^A-Za-z0-9\-]+", "-", meta.get("title") or "app").strip("-")[:60] or "app"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in _app_files(d / "app"):
                z.write(d / "app" / f["path"], f"{title}/{f['path']}")
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename=\"{title}{'-draft' if rep.get('fails') else ''}.zip\""})
    if not (d / "app.zip").is_file():
        raise HTTPException(404, {"error": "no zip"})
    rep, meta = deck._read(d / "report.json", {}), deck._read(d / "meta.json", {})
    title = re.sub(r"[^A-Za-z0-9\-]+", "-", meta.get("title") or "app").strip("-")[:60] or "app"
    return FileResponse(d / "app.zip", media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename=\"{title}{'-draft' if rep.get('fails') else ''}.zip\""})


@router.get("/api/app/versions/{vid}/report.json")
def report_json(vid: str):
    _, d = _find(vid)
    return deck._read(d / "report.json", {})


@router.post("/api/app/versions/{vid}/kind")
def change_kind(vid: str, x: Kind):
    pid, d = _find(vid)
    kind = F.norm(x.kind)
    if kind not in F.KINDS:
        raise HTTPException(422, {"error": f"no app kind '{x.kind}'"})
    if _stack(d):
        return _launch(_job("build", pid, "Change the kind"), _do_build, pid, kind, vid)
    return _launch(_job("kind", pid, "Change the kind"), _do_kind, pid, vid, x.kind)


@router.get("/api/app/versions/{vid}/check/{name}")
def check_shot(vid: str, name: str):
    _, d = _find(vid)
    if not re.fullmatch(r"[a-z0-9_\-]+\.png", name) or not (d / "_check" / name).is_file():
        raise HTTPException(404, {"error": "no such screenshot"})
    return FileResponse(d / "_check" / name, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


def _app(folder: Path) -> App:
    """One App per version folder, rebuilt when its app.json changes."""
    key, mt = str(folder), (folder / "app.json").stat().st_mtime
    hit = APPS.get(key)
    if not hit or hit[0] != mt:
        hit = APPS[key] = (mt, App(folder))
        while len(APPS) > 40:
            APPS.pop(next(iter(APPS)))
    return hit[1]


@router.get("/api/app/versions/{vid}/run", include_in_schema=False)
def run_root(vid: str):
    return RedirectResponse(f"/api/app/versions/{vid}/run/")


@router.api_route("/api/app/versions/{vid}/run/{path:path}", methods=["GET", "HEAD", "POST", "PATCH", "PUT", "DELETE"], include_in_schema=False)
async def run_app(vid: str, path: str, request: Request):
    """A full-stack version running: the fixed UI from app/static, its API on app/app.db (the same App class as
    the standalone server). Writes need this studio's own Origin."""
    from starlette.concurrency import run_in_threadpool
    _, d = _find(vid)
    folder = d / "app"
    if not _stack(d):
        raise HTTPException(404, {"error": "not a full-stack version"})
    if path.startswith("api/"):
        own = f"{request.url.scheme}://{request.url.netloc}"
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") not in (None, own):
            return Response(b'{"error": "cross-site request refused"}', 403, media_type="application/json")
        if int(request.headers.get("content-length") or 0) > 1_000_000:
            return Response(b'{"error": "too large"}', 413, media_type="application/json")
        body = await request.body()
        from urllib.parse import unquote
        st, ct, blob = await run_in_threadpool(_app(folder).handle, request.method, "/" + path, request.url.query, body or None,
                                               unquote(request.headers.get("x-user") or ""))
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if ct.startswith("text/csv"):
            headers["Content-Disposition"] = "attachment"
        return Response(blob, st, media_type=ct.split(";")[0], headers=headers)
    static = (folder / "static").resolve()
    f = (static / (path or "index.html")).resolve()
    if static not in f.parents or not f.is_file():
        raise HTTPException(404, {"error": "no such file"})
    return FileResponse(f, media_type=check.EXT.get(f.suffix.lower(), "application/octet-stream"),
                        headers={"Content-Security-Policy": RUN_CSP, "X-Content-Type-Options": "nosniff",
                                 "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"})


@router.post("/api/app/versions/{vid}/revise")
def revise(vid: str, x: Revise):
    pid, _ = _find(vid)
    if fullstack.writer()["by"] == "rules":
        raise HTTPException(422, {"error": fullstack.NEEDS_A_MODEL})
    return _launch(_job("revise", pid, "Revise"), _do_revise, pid, vid, x.instruction)


@router.post("/api/app/versions/{vid}/panel")
def run_panel(vid: str):
    pid, _ = _find(vid)
    return _launch(_job("panel", pid, "Panel review"), _do_panel, pid, vid)


@router.post("/api/app/versions/{vid}/panel/fix")
def panel_fix(vid: str, x: PanelFix):
    pid, d = _find(vid)
    res = deck._read(d / "panel.json")
    if not res:
        raise HTTPException(404, {"error": "run the panel first"})
    if fullstack.writer()["by"] == "rules":
        raise HTTPException(422, {"error": fullstack.NEEDS_A_MODEL.replace("changes in words", "applying fixes")})
    text = panel.fix_instruction(res, _site(d), x.picks)
    if text and _stack(d):
        text = text.replace("Keep the data.js contract and every rule", "Keep every rule of the pack")
    if not text:
        raise HTTPException(422, {"error": "no fixes picked"})
    return _launch(_job("revise", pid, "Apply panel fixes"), _do_revise, pid, vid, text)
