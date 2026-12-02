"""App Studio over HTTP: a FastAPI router the Deck Studio app mounts (deck_engine/studio/app.py).

    GET  /app/                      the page (static/index.html, appstudio.css, appstudio.js)
    /api/app/...                    projects, files, start (understand), build, versions, revise, kind, panel

Projects live in the studio store under apps/<id>/: project.json (with the Cursor agent id, never the key),
data/<name>.json (tables), notes/<id>/ (files, read by deck_engine/studio/notes.py) and versions/<id>/
(site/ with the app's files, data.json, report.json, meta.json, panel.json, shot.png, app.zip). The preview
serves site/ with a strict Content-Security-Policy: scripts and styles from the studio only, no connections,
sandboxed. Jobs run on the Deck Studio pool and are read back through its GET /api/jobs/{id}.
"""
from __future__ import annotations

import io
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
from deck_engine.studio import build, model, notes, privacy
from deck_engine.studio import data as D

from . import VERSION, check, cursor, formats as F, panel, work

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
ID = re.compile(r"^[a-z0-9]{6,32}$")
check.LOCK = deck.RENDER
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
    deck.POOL.submit(run)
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
            "cursor_off": (und or {}).get("cursor_error") or ""}


def _do_understand(stage, pid: str):
    stage("data", "running")
    p = _project(pid)
    sets, metas = _sets(pid, p), _notes(pid, p)
    req = p.get("request") or {}
    if not (req.get("prompt") or "").strip() and not sets and not metas:
        raise build.BuildError("say what the app is for, or add files")
    stage("data", "done", f"{len(metas)} file(s), {len(sets)} table(s)")
    stage("understand", "running", "a Cursor agent is reading (a few minutes)" if cursor.available() else "no Cursor key: reading by rules")
    res, agent = work.understand(req, sets, _nroot(pid), metas, progress=_progress(stage, "understand"))
    p = _project(pid)
    p["understanding"], p["answers"], p["agent"] = res, {}, agent
    p["title"] = p.get("title") or res["app"].get("title") or ""
    _save(pid, p)
    stage("understand", "done", f"{len(res['questions'])} question(s)" + (" (Cursor did not answer: rules)" if res.get("cursor_error") else ""))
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


def _do_build(stage, pid: str):
    stage("data", "running")
    p = _project(pid)
    o = _opts(pid, p)
    stage("data", "done", f"{F.label(o['kind'], 'en')}, {'Chinese' if o['lang'] == 'zh' else 'English'}")
    vid = deck._new_id()
    out = store() / pid / "versions" / vid
    mat, state = _materialiser(out)
    res = work.write(o, pid, p.get("agent"), stage=stage, progress=_progress(stage, "write"), materialise=mat)
    label = "Built by Cursor" if res["by"] == "cursor" else "Template app from your files"
    return _save_version(stage, pid, vid, out, res, o, {"kind": "build", "label": label}, state)


def _do_revise(stage, pid: str, vid: str, instruction: str):
    _, d = _find(vid)
    p = _project(pid)
    o = _opts(pid, p)
    meta = deck._read(d / "meta.json", {})
    o["kind"], o["lang"] = meta.get("app_kind") or o["kind"], meta.get("lang") or o["lang"]
    nv = deck._new_id()
    out = store() / pid / "versions" / nv
    mat, state = _materialiser(out)
    res = work.revise(o, pid, p.get("agent"), _site(d), instruction, stage=stage, progress=_progress(stage, "write"), materialise=mat)
    label = "Panel fixes applied" if instruction.startswith("Apply the review panel") else f"Revised: {instruction.strip()[:60]}"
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
    p = _project(pid)
    stage("read", "running")
    stage("read", "done", f"{len(files)} file(s)")
    stage("panel", "running", "a fresh Cursor agent as the panel (a few minutes)" if cursor.available() else "no Cursor key: reviewing by rules")
    res, usage = panel.review(files, data, rep, meta.get("app_kind") or "dashboard", brief=(p.get("request") or {}).get("prompt") or "",
                              progress=_progress(stage, "panel"))
    res["model"], res["created"] = usage.get("model"), deck._now()
    deck._write(d / "panel.json", res)
    stage("panel", "done", f"{res['score']}/100, {res['verdict']}")
    return {"panel": res}


def _summary(pid: str, vid: str, d: Path) -> dict:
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
            "panel_files": panel.file_list({f["path"]: b"" for f in rep.get("files") or []})}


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
    if kind and kind not in F.KINDS:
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


@router.get("/api/app/info")
def info():
    return {"version": VERSION, "kinds": F.public(), "cursor": {**cursor.credential(), "base": cursor.BASE, "model": cursor.model_id()},
            "langs": [{"key": "zh", "label": "中文"}, {"key": "en", "label": "English"}]}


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
            made = D.parse(name, blob, set(p.get("datasets") or []))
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
    pid, _ = _find(vid)
    if x.kind not in F.KINDS:
        raise HTTPException(422, {"error": f"no app kind '{x.kind}'"})
    return _launch(_job("kind", pid, "Change the kind"), _do_kind, pid, vid, x.kind)


@router.post("/api/app/versions/{vid}/revise")
def revise(vid: str, x: Revise):
    pid, _ = _find(vid)
    if not cursor.available():
        raise HTTPException(422, {"error": "changes in words need a Cursor key (CURSOR_API_KEY)"})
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
    if not cursor.available():
        raise HTTPException(422, {"error": "applying fixes needs a Cursor key (CURSOR_API_KEY)"})
    text = panel.fix_instruction(res, _site(d), x.picks)
    if not text:
        raise HTTPException(422, {"error": "no fixes picked"})
    return _launch(_job("revise", pid, "Apply panel fixes"), _do_revise, pid, vid, text)
