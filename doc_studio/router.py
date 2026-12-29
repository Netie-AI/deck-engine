"""Doc Studio over HTTP: a FastAPI router the Deck Studio app mounts (deck_engine/studio/app.py).

    GET  /doc/                      the page (static/index.html, doc.css, doc.js)
    /api/doc/...                    projects, files, start (understand), build, versions, revise, panel

Projects live in the studio store under docs/<id>/: project.json, data/<name>.json (tables), notes/<id>/
(documents and pictures, read by deck_engine/studio/notes.py) and versions/<id>/ (spec.json, report.json,
meta.json, panel.json, doc.docx, doc.pdf, doc.html, pages/NN.png, contact.png). Jobs run on the Deck
Studio pool and are read back through its GET /api/jobs/{id}. One headless browser renders at a time.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import traceback
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from deck_engine import engine
from deck_engine.style import list_packs, load_pack
from deck_engine.studio import app as deck
from deck_engine.studio import build, jsonfix, model, notes, pace, privacy
from deck_engine.studio import data as D

from . import VERSION, compose, formats as F, like, panel, work

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
EXAMPLES = ROOT / "examples"
ID = re.compile(r"^[a-z0-9]{6,32}$")
STAGES = {
    "understand": [("data", "Read your files"), ("understand", "Understand the request and the files")],
    "build": [("data", "Read the files"), ("write", "Write the document"), ("check", "Check figures and personal data"),
              ("render", "Lay out the pages"), ("files", "Build Word and PDF")],
    "revise": [("write", "Make the change"), ("check", "Check figures and personal data"), ("render", "Lay out the pages"),
               ("files", "Build Word and PDF")],
    "render": [("render", "Lay out the pages"), ("files", "Build Word and PDF")],
    "like": [("data", "Read the sample and your files"), ("write", "Collect, write and prove"), ("files", "Build the Word file")],
    "panel": [("read", "Read the document and your files"), ("panel", "The panel reviews it")],
}


def store() -> Path:
    return deck.STORE / "docs"     # read at call time: the tests point the deck store elsewhere


def _pdir(pid: str) -> Path:
    if not ID.match(pid or ""):
        raise HTTPException(404, {"error": "not found"})
    d = store() / pid
    if not (d / "project.json").is_file():
        raise HTTPException(404, {"error": "no such document project"})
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
    raise HTTPException(404, {"error": "no such document"})


# ---------------------------------------------------------------- jobs (the Deck Studio pool and job table)

def _job(kind: str, pid: str, label: str) -> dict:
    j = {"id": deck._new_id(), "kind": kind, "engine": "doc", "project": pid, "label": label, "status": "running",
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
        except (model.ModelError, build.BuildError, D.DataInputError, engine.SpecError, notes.NoteError, like.LikeError) as e:
            deck._fail(j, stage, "; ".join(e.errors[:6]) if hasattr(e, "errors") else str(e))
        except Exception as e:  # keep the app up; the trace goes to the console, not the browser
            traceback.print_exc()
            deck._fail(j, stage, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")
    deck.POOL.submit(pace.heard(j, run))
    return {"job": j["id"]}


# ---------------------------------------------------------------- work

def _used(p: dict, metas: list[dict], sets: list[dict]) -> tuple[list[dict], list[dict]]:
    """The files and tables the understanding said to use (all of them when it did not say)."""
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
    ans = work.answers_text(und, answers)
    grids = "\n".join(compose.grid_text(ds) for ds in work.grid_sets(sets))
    pics = _pictures(root, metas) if st["format"] == "catalog" else []
    return {"prompt": req.get("prompt") or "", "format": st["format"], "lang": st["lang"], "pack": st["pack"],
            "title": st["title"], "answers": ans, "sets": sets, "private": private, "files": work.files_raw(root, metas),
            "pictures": pics,
            "tables": work.tables_text(sets, private), "files_text": notes.for_prompt(root, metas, cap_chars=60_000),
            "free": "\n".join([req.get("prompt") or "", ans, notes.all_text(root, metas), grids]),
            "roles": model.info(deck._settings())["roles"],
            "project": pid, "store": str(deck.STORE)}


def _pictures(root, metas: list[dict]) -> list[tuple[str, str]]:
    """Uploaded photos as data: URIs. Match by the original filename, not img/01.jpg."""
    import base64
    out = []
    for m in metas:
        orig = (m.get("name") or "").strip()
        imgs = notes.images(root, m)
        for i, p in enumerate(imgs):
            try:
                b = p.read_bytes()
            except OSError:
                continue
            mime = "image/jpeg"
            if b[:8] == b"\x89PNG":
                mime = "image/png"
            elif b[:4] == b"RIFF":
                mime = "image/webp"
            uri = "data:" + mime + ";base64," + base64.b64encode(b).decode()
            names = []
            if orig:
                names.append(orig)
                if len(imgs) > 1:
                    stem = Path(orig).stem
                    suf = Path(orig).suffix or ".jpg"
                    names.append(f"{stem}-{i + 1}{suf}")
            for n in names:
                out.append((n, uri))
    return out


def _pictures(root, metas: list[dict]) -> list[tuple[str, str]]:
    """Uploaded photos as data: URIs. Match by the original filename, not img/01.jpg."""
    import base64
    out = []
    for m in metas:
        orig = (m.get("name") or "").strip()
        imgs = notes.images(root, m)
        for i, p in enumerate(imgs):
            try:
                b = p.read_bytes()
            except OSError:
                continue
            mime = "image/jpeg"
            if b[:8] == b"\x89PNG":
                mime = "image/png"
            elif b[:4] == b"RIFF":
                mime = "image/webp"
            uri = "data:" + mime + ";base64," + base64.b64encode(b).decode()
            names = []
            if orig:
                names.append(orig)
                if len(imgs) > 1:
                    stem = Path(orig).stem
                    suf = Path(orig).suffix or ".jpg"
                    names.append(f"{stem}-{i + 1}{suf}")
            for n in names:
                out.append((n, uri))
    return out


def _do_understand(stage, pid: str):
    stage("data", "running")
    p = _project(pid)
    sets, metas = _sets(pid, p), _notes(pid, p)
    req = p.get("request") or {}
    if not (req.get("prompt") or "").strip() and not sets and not metas:
        raise build.BuildError("say what the document is for, or add files")
    stage("data", "done", f"{len(metas)} file(s), {len(sets)} table(s)")
    role = model.info(deck._settings())["roles"]["understand"]
    stage("understand", "running", f"{work.who(role)} is reading" if model.available()
          else "no model key: reading by rules")
    res, usage = work.understand(req, sets, _nroot(pid), metas, role, progress=deck._progress(stage, "understand"))
    for f in res.get("files") or []:
        if f.get("read"):
            notes.set_read(_nroot(pid), f["file"], f["read"])
        f.pop("read", None)
    res["by"] = usage.get("model")
    p = _project(pid)
    p["understanding"], p["answers"] = res, {}
    p["title"] = p.get("title") or res["doc"].get("title") or ""
    p["usage"] = (p.get("usage") or [])[-20:] + [usage]
    _save(pid, p)
    stage("understand", "done", f"{len(res['questions'])} question(s)")
    return {"understanding": res}


def _render(stage, pid: str, spec: dict, extra: dict) -> dict:
    vid = deck._new_id()
    out = store() / pid / "versions" / vid
    stage("render", "running")
    if spec.get("kind") == "catalog":
        from doc_studio.catalog import render as catalog_render
        with deck.RENDER:
            got = catalog_render(spec, out_dir=out, formats=("pdf", "png", "html"))
        files = got["files"]
        if "catalog.pdf" in files:
            (out / "doc.pdf").write_bytes(files["catalog.pdf"])
        if "catalog.html" in files:
            (out / "doc.html").write_bytes(files["catalog.html"])
        rep = got["report"]
    else:
        with deck.RENDER:
            res = engine.render(spec, formats=("html", "pdf", "docx", "png"), out_dir=out, base_dir=deck.ASSETS)
        rep = res["report"]
    stage("render", "done", f"{rep.get('pages')} page(s)")
    stage("files", "running")
    for u in extra.get("untraced") or []:
        rep["issues"].append({"rule": "untraced", "severity": "fail",
                              "msg": f"figure {u['figure']} traces to no table or file" + (f": '{u['text'][:80]}'" if u.get("text") else "")})
    for x in extra.get("leaks") or []:
        rep["issues"].append({"rule": "sensitive", "severity": "fail", "msg": f"a {x['kind']} is printed ({x['masked']})"})
    rep["fails"] = sum(1 for x in rep["issues"] if x["severity"] == "fail")
    rep["warns"] = sum(1 for x in rep["issues"] if x["severity"] == "warn")
    rep["ok"] = rep["fails"] == 0
    rep["score"] = max(0, 100 - 25 * rep["fails"] - 6 * rep["warns"])
    deck._write(out / "report.json", rep)
    deck._write(out / "spec.json", spec)
    p = _project(pid)
    meta = {"created": deck._now(), "kind": extra.get("kind"), "label": extra.get("label"), "parent": extra.get("parent"),
            "usage": extra.get("usage") or [], "rounds": extra.get("rounds", 0), "gaps": extra.get("gaps") or [],
            "untraced": extra.get("untraced") or [], "leaks": extra.get("leaks") or [],
            "format": extra.get("format"), "rev": len(p.get("versions") or []) + 1}
    deck._write(out / "meta.json", meta)
    p.setdefault("versions", []).append(vid)
    p["current"] = vid
    p["title"] = spec.get("title") or (spec.get("meta") or {}).get("title") or p.get("title") or ""
    _save(pid, p)
    stage("files", "done", f"score {rep['score']}, {rep['fails']} fail(s)")
    return {"version": vid}


def _do_build(stage, pid: str):
    stage("data", "running")
    p = _project(pid)
    o = _opts(pid, p)
    stage("data", "done", f"{F.label(o['format'], 'en')}, {'Chinese' if o['lang'] == 'zh' else 'English'}, {o['pack']}")
    res = work.write(o, stage=stage, progress=deck._progress(stage, "write"))
    return _render(stage, pid, res["spec"], {**res, "kind": "build", "label": f"Written by {work.who(o['roles']['write'])}" if model.available() else "Laid out from your files",
                                              "format": o["format"]})


def _do_revise(stage, pid: str, vid: str, instruction: str):
    _, d = _find(vid)
    spec = deck._read(d / "spec.json")
    p = _project(pid)
    o = _opts(pid, p)
    o["lang"] = spec.get("lang") or (spec.get("meta") or {}).get("lang") or o["lang"]
    o["pack"] = (spec.get("style") or {}).get("pack") or o["pack"]
    res = work.revise(o, spec, instruction, stage=stage, progress=deck._progress(stage, "write"))
    label = "Panel fixes applied" if instruction.startswith("Apply the review panel") else f"Revised: {instruction.strip()[:60]}"
    return _render(stage, pid, res["spec"], {**res, "kind": "revise", "label": label, "parent": vid, "format": o["format"]})


def _do_rerender(stage, pid: str, vid: str, pack: str):
    _, d = _find(vid)
    spec = deck._read(d / "spec.json")
    meta = deck._read(d / "meta.json", {})
    spec["style"] = {**(spec.get("style") or {}), "pack": pack}
    for b in spec.get("body") or []:
        if b.get("type") == "heading":
            b.pop("number", None)
    spec = compose.fit_pack(spec)
    return _render(stage, pid, spec, {"kind": "render", "label": f"Look: {pack}", "parent": vid, "format": meta.get("format"),
                                      "untraced": meta.get("untraced"), "leaks": meta.get("leaks"), "gaps": meta.get("gaps")})


def _do_panel(stage, pid: str, vid: str):
    _, d = _find(vid)
    spec, rep, meta = deck._read(d / "spec.json", {}), deck._read(d / "report.json", {}), deck._read(d / "meta.json", {})
    p = _project(pid)
    o = _opts(pid, p)
    stage("read", "running")
    stage("read", "done", f"{len(panel.sections(spec))} section(s), {len(o['files'])} file(s)")
    role = o["roles"]["review"]
    stage("panel", "running", f"{work.who(role)} as the panel" if model.available()
          else "no model key: reviewing by rules")
    fmt = meta.get("format") or o["format"]
    res, usage = panel.review(spec, rep, fmt, o["files_text"], role, brief=o["prompt"], progress=deck._progress(stage, "panel"))
    res["model"], res["created"] = usage.get("model"), deck._now()
    deck._write(d / "panel.json", res)
    stage("panel", "done", f"{res['score']}/100, {res['verdict']}")
    return {"panel": res}


def _catalog_outline(spec: dict) -> list[str]:
    from doc_studio.catalog.plan import plan as catalog_plan
    try:
        return [str(pg.get("type") or "") for pg in catalog_plan(spec)["pages"]]
    except Exception:
        return [str(p.get("name") or "") for p in (spec.get("products") or []) if isinstance(p, dict)]


def _summary(pid: str, vid: str, d: Path) -> dict:
    meta, rep, spec = deck._read(d / "meta.json", {}), deck._read(d / "report.json", {}), deck._read(d / "spec.json", {})
    pages = sorted((d / "pages").glob("*.png"))
    if spec.get("kind") == "catalog":
        title = spec.get("title") or ""
        lang = spec.get("lang")
        outline = _catalog_outline(spec)
    else:
        title = (spec.get("meta") or {}).get("title", "")
        lang = (spec.get("meta") or {}).get("lang")
        outline = [s["title"] for s in panel.sections(spec)]
    return {"id": vid, "project": pid, "created": meta.get("created"), "label": meta.get("label"), "rev": meta.get("rev"),
            "kind": meta.get("kind"), "parent": meta.get("parent"), "format": meta.get("format"),
            "score": rep.get("score"), "fails": rep.get("fails", 0), "warns": rep.get("warns", 0), "ok": rep.get("ok", False),
            "page_count": rep.get("pages"), "pages": len(pages), "issues": rep.get("issues") or [],
            "docx_check": rep.get("docx_check") or [], "title": title,
            "lang": lang, "pack": (spec.get("style") or {}).get("pack"),
            "outline": outline, "gaps": meta.get("gaps") or [],
            "untraced": meta.get("untraced") or [], "leaks": meta.get("leaks") or [], "usage": meta.get("usage") or [],
            "rounds": meta.get("rounds", 0), "panel": deck._read(d / "panel.json"),
            "files": sorted(k for k in ("doc.docx", "doc.pdf", "doc.html", "spec.json") if (d / k).is_file())}


# ---------------------------------------------------------------- previews of the formats

def preview(fmt: str) -> Path | None:
    """Page 1 of the format's example (fictional data), rendered once and cached by the example's hash."""
    if fmt == "catalog":
        from doc_studio.catalog import EXAMPLES as CAT_EX, render as catalog_render
        f = next((p for p in sorted(CAT_EX.glob("*.json")) if p.is_file()), None)
        if not f:
            return None
        spec = json.loads(f.read_text(encoding="utf-8"))
        h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]
        out = deck.STORE / "previews" / f"doc-{fmt}-{h}.png"
        if out.is_file():
            return out
        with deck.RENDER:
            if not out.is_file():
                tmp = out.parent / f"cat-{h}"
                got = catalog_render(spec, out_dir=tmp, formats=("png",))
                png = got["files"].get("pages/01.png")
                if not png:
                    return None
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(deck._small(png, w=420))
        return out
    f = next((EXAMPLES / f"{fmt}-{l}.json" for l in ("zh", "en") if (EXAMPLES / f"{fmt}-{l}.json").is_file()), None)
    if not f:
        return None
    spec = json.loads(f.read_text(encoding="utf-8"))
    h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]
    out = deck.STORE / "previews" / f"doc-{fmt}-{h}.png"
    if out.is_file():
        return out
    with deck.RENDER:
        if not out.is_file():
            res = engine.render(spec, formats=("png",), base_dir=deck.ASSETS)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(deck._small(res["files"]["pages/01.png"], w=420))
    return out


# ---------------------------------------------------------------- write it like this one (like.py)

def _samples() -> Path:
    return store() / "samples"


def _sample(sid: str) -> Path:
    d = _samples() / sid
    if not ID.match(sid) or not (d / "sample.docx").is_file():
        raise HTTPException(404, {"error": "no such sample"})
    return d


def _do_like(stage, pid: str, sid: str, prompt: str):
    stage("data", "running")
    d = _sample(sid)
    info_ = deck._read(d / "learned.json", {})
    p = _project(pid)
    metas, sets = _notes(pid, p), _sets(pid, p)
    files = work.files_raw(_nroot(pid), metas)
    tables = work.tables_text(sets, work.private_all(sets, metas))
    if tables:
        files.append(("tables", tables))
    stage("data", "done", f"{len(files)} file(s), format of {info_.get('name')}")
    if not model.available():
        raise like.LikeError("writing needs a model: open the model settings in the Deck tab, paste your Ascend key and press Find my models")
    role = model.info(deck._settings())["roles"]["write"]

    def ask(system, user, need):
        for n in range(3):
            text, _u = model.ask(system, user + ("\nYour last answer was not the JSON object asked for." if n else ""), model=role["model"], effort=role["effort"], max_tokens=32000)
            try:
                o = jsonfix.json_from(text)
            except Exception:
                o = None
            if isinstance(o, dict) and need in o:
                return o
        raise like.LikeError("the model did not give a usable answer three times: try again, or choose another model")
    stage("write", "running", f"{work.who(role)} is writing")
    r = like.write((d / "sample.docx").read_bytes(), files, prompt, ask, info_.get("kind") or "other", info_.get("lang") or "zh", log=lambda t: stage("write", "running", t))
    stage("write", "done", f"{len(r['report']['dropped'])} line(s) taken off, {len(r['report']['confirm'])} to confirm")
    stage("files", "running")
    p = _project(pid)
    made = p.setdefault("like", [])
    vid = deck._new_id()
    out = _pdir(pid) / "like"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{vid}.docx").write_bytes(r["docx"])
    made.append({"id": vid, "sample": info_.get("name"), "created": deck._now(), "report": r["report"]})
    p["title"] = p.get("title") or (prompt.strip().split("\n")[0][:60] or info_.get("name"))
    _save(pid, p)
    stage("files", "done", "Word")
    return {"like": vid}


# ---------------------------------------------------------------- HTTP

class Like(BaseModel):
    sample: str = Field(..., max_length=32)
    prompt: str = Field("", max_length=20000)


class Start(BaseModel):
    prompt: str = Field("", max_length=20000)
    format: str | None = None
    lang: str | None = None
    pack: str | None = None


class Build(BaseModel):
    answers: dict = Field(default_factory=dict)
    format: str | None = None
    lang: str | None = None
    pack: str | None = None


class Revise(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=4000)


class Rerender(BaseModel):
    pack: str


class PanelFix(BaseModel):
    picks: list[int] | None = None


def _doc_packs() -> list[dict]:
    out = []
    for p in list_packs("doc"):
        if p["kind"] not in ("doc", "both"):
            continue
        c = load_pack(p["name"])["colors"]
        out.append({**p, "colors": {k: c.get(k) for k in ("paper", "ink", "accent", "accent2") if c.get(k)}})
    return out


def _check_choice(fmt, lang, pack, packs):
    if fmt and not F.get(fmt):
        raise HTTPException(422, {"error": f"no format '{fmt}'"})
    if lang and lang not in F.LANGS:
        raise HTTPException(422, {"error": "language is zh or en"})
    if pack and pack not in packs:
        raise HTTPException(422, {"error": f"no document look '{pack}'"})


router = APIRouter()


@router.get("/doc", include_in_schema=False)
def doc_redirect():
    return RedirectResponse("/doc/")


@router.get("/doc/", include_in_schema=False)
def page():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for f in ("doc.css", "doc.js"):
        html = html.replace(f"/doc/static/{f}", f"/doc/static/{f}?v={int((STATIC / f).stat().st_mtime)}")
    html = html.replace("/static/studio.css", f"/static/studio.css?v={int((deck.STATIC / 'studio.css').stat().st_mtime)}")
    return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@router.get("/doc/static/{name}", include_in_schema=False)
def static(name: str):
    if not re.fullmatch(r"[a-z0-9\-]+\.(css|js|svg|png)", name) or not (STATIC / name).is_file():
        raise HTTPException(404, {"error": "not found"})
    return FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})


@router.get("/api/doc/info")
def info():
    return {"version": VERSION, "model": model.info(deck._settings()), "formats": F.public(), "packs": _doc_packs(),
            "langs": [{"key": "zh", "label": "中文"}, {"key": "en", "label": "English"}]}


@router.get("/api/doc/format-preview/{fmt}.png")
def fmt_preview(fmt: str):
    if not F.get(fmt):
        raise HTTPException(404, {"error": "no such format"})
    f = preview(fmt)
    if not f:
        raise HTTPException(404, {"error": "no preview"})
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/doc/projects")
def projects():
    out = []
    for f in store().glob("*/project.json"):
        p = deck._read(f, {})
        cur = p.get("current")
        row = {"id": f.parent.name, "title": p.get("title") or (p.get("request") or {}).get("prompt", "")[:80] or "Untitled",
               "updated": p.get("updated"), "versions": len(p.get("versions") or []), "current": cur,
               "format": ((p.get("understanding") or {}).get("doc") or {}).get("format") or (p.get("request") or {}).get("format")}
        if cur and (f.parent / "versions" / cur / "report.json").is_file():
            rep = deck._read(f.parent / "versions" / cur / "report.json", {})
            row.update(score=rep.get("score"), fails=rep.get("fails", 0), pages=rep.get("pages"))
        out.append(row)
    return sorted(out, key=lambda r: -(r["updated"] or 0))[:100]


@router.post("/api/doc/projects")
def new_project():
    pid = deck._new_id()
    deck._write(store() / pid / "project.json", {"id": pid, "created": deck._now(), "updated": deck._now(), "title": "",
                                                  "datasets": [], "notes": [], "versions": [], "current": None})
    return {"id": pid}


@router.get("/api/doc/projects/{pid}")
def get_project(pid: str):
    p = _project(pid)
    vers = []
    for vid in p.get("versions") or []:
        m = deck._read(_pdir(pid) / "versions" / vid / "meta.json", {})
        r = deck._read(_pdir(pid) / "versions" / vid / "report.json", {})
        vers.append({"id": vid, "label": m.get("label"), "rev": m.get("rev"), "created": m.get("created"),
                     "score": r.get("score"), "fails": r.get("fails", 0), "pages": r.get("pages")})
    return {**{k: p.get(k) for k in ("id", "title", "request", "understanding", "answers", "current", "created", "updated", "like")},
            "tables": [D.public(ds, preview=4) for ds in _sets(pid, p)], "files": [notes.public(m) for m in _notes(pid, p)],
            "versions": vers}


@router.delete("/api/doc/projects/{pid}")
def delete_project(pid: str):
    shutil.rmtree(_pdir(pid))
    return {"ok": True}


@router.post("/api/doc/projects/{pid}/files")
async def add_file(pid: str, request: Request, filename: str):
    """Any file: a table becomes a table the document may show; everything else is read as text and pictures."""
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
                raise HTTPException(422, {"error": f"at most {D.MAX_SETS} tables per document"})
            for ds in made:
                ds["private"] = privacy.scan(ds)
                deck._write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
            p["datasets"] = list(p.get("datasets") or []) + [ds["name"] for ds in made]
            _save(pid, p)
            return {"tables": [D.public(ds, preview=4) for ds in made], "files": []}
    if len(p.get("notes") or []) >= 40:
        raise HTTPException(422, {"error": "at most 40 files per document"})
    try:
        meta = await run_in_threadpool(notes.add, _nroot(pid), name, blob)
    except notes.NoteError as e:
        raise HTTPException(422, {"error": str(e)})
    p = _project(pid)
    p.setdefault("notes", []).append(meta["id"])
    _save(pid, p)
    return {"tables": [], "files": [notes.public(meta)]}


@router.delete("/api/doc/projects/{pid}/files/{fid}")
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


@router.get("/api/doc/samples")
def samples():
    got = [{**deck._read(d / "learned.json", {}), "id": d.name} for d in _samples().glob("*") if (d / "learned.json").is_file()]
    return sorted(got, key=lambda x: -(x.get("created") or 0))


@router.post("/api/doc/samples")
async def add_sample(request: Request, filename: str):
    """A finished Word document whose format new ones should have. It stays on this computer."""
    from starlette.concurrency import run_in_threadpool
    if int(request.headers.get("content-length") or 0) > notes.MAX_BYTES:
        raise HTTPException(422, {"error": f"{filename}: over {notes.MAX_BYTES // 1_000_000} MB"})
    blob = await request.body()
    try:
        got = await run_in_threadpool(like.learn, blob, filename[:200])
    except like.LikeError as e:
        raise HTTPException(422, {"error": str(e)}) from None
    d = _samples() / deck._new_id()
    d.mkdir(parents=True, exist_ok=True)
    (d / "sample.docx").write_bytes(blob)
    got["created"] = deck._now()
    deck._write(d / "learned.json", got)
    return {**got, "id": d.name}


@router.delete("/api/doc/samples/{sid}")
def drop_sample(sid: str):
    shutil.rmtree(_sample(sid))
    return {"ok": True}


@router.post("/api/doc/projects/{pid}/like")
def write_like(pid: str, x: Like):
    p = _project(pid)
    _sample(x.sample)
    p["request"] = {"prompt": x.prompt, "like": x.sample}
    _save(pid, p)
    return _launch(_job("like", pid, "Write it like the sample"), _do_like, pid, x.sample, x.prompt)


@router.get("/api/doc/projects/{pid}/like/{vid}.docx")
def like_file(pid: str, vid: str):
    f = _pdir(pid) / "like" / f"{vid}.docx"
    if not ID.match(vid) or not f.is_file():
        raise HTTPException(404, {"error": "no such file"})
    return FileResponse(f, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        filename=f"{re.sub(r'[^\w. -]|^[. ]+', '', _project(pid).get('title') or '')[:60] or 'document'}.docx")


@router.post("/api/doc/projects/{pid}/start")
def start(pid: str, x: Start):
    _check_choice(x.format, x.lang, x.pack, {q["name"] for q in _doc_packs()})
    p = _project(pid)
    p["request"] = x.model_dump()
    _save(pid, p)
    return _launch(_job("understand", pid, "Understand"), _do_understand, pid)


@router.post("/api/doc/projects/{pid}/build")
def build_doc(pid: str, x: Build):
    _check_choice(x.format, x.lang, x.pack, {q["name"] for q in _doc_packs()})
    p = _project(pid)
    p["answers"] = deck._clean_answers(x.answers)
    req = p.setdefault("request", {})
    for k in ("format", "lang", "pack"):
        if getattr(x, k) is not None:
            req[k] = getattr(x, k) or None
    _save(pid, p)
    return _launch(_job("build", pid, "Write the document"), _do_build, pid)


@router.get("/api/doc/versions/{vid}")
def version(vid: str):
    pid, d = _find(vid)
    return _summary(pid, vid, d)


@router.get("/api/doc/versions/{vid}/page/{n}.png")
def page_png(vid: str, n: int):
    _, d = _find(vid)
    f = d / "pages" / f"{n:02d}.png"
    if not f.is_file():
        raise HTTPException(404, {"error": "no such page"})
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/api/doc/versions/{vid}/file/{name}")
def version_file(vid: str, name: str):
    _, d = _find(vid)
    allowed = {"doc.docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
               "doc.pdf": "application/pdf", "doc.html": "text/html; charset=utf-8", "spec.json": "application/json",
               "report.json": "application/json"}
    if name not in allowed or not (d / name).is_file():
        raise HTTPException(404, {"error": "no such file"})
    rep = deck._read(d / "report.json", {})
    spec = deck._read(d / "spec.json", {})
    raw_title = spec.get("title") or (spec.get("meta") or {}).get("title", "document")
    title = re.sub(r"[^\w\-]+", "-", str(raw_title)).strip("-")[:60] or "document"
    stem, ext = name.rsplit(".", 1)
    fname = f"{title}{'-draft' if rep.get('fails') and stem == 'doc' else ''}.{ext}"
    from urllib.parse import quote
    ascii_name = re.sub(r"[^A-Za-z0-9\-.]+", "-", fname).strip("-") or name
    disp = "inline" if name == "doc.html" else "attachment"
    headers = {"Content-Disposition": f"{disp}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(fname)}"}
    if name == "doc.html":
        headers["Content-Security-Policy"] = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:"
    return FileResponse(d / name, media_type=allowed[name], headers=headers)


@router.post("/api/doc/versions/{vid}/render")
def rerender(vid: str, x: Rerender):
    pid, _ = _find(vid)
    if x.pack not in {q["name"] for q in _doc_packs()}:
        raise HTTPException(422, {"error": f"no document look '{x.pack}'"})
    return _launch(_job("render", pid, "Change the look"), _do_rerender, pid, vid, x.pack)


@router.post("/api/doc/versions/{vid}/revise")
def revise(vid: str, x: Revise):
    pid, _ = _find(vid)
    if not model.available():
        raise HTTPException(422, {"error": "changes in words " + work.NEEDS_A_MODEL})
    return _launch(_job("revise", pid, "Revise"), _do_revise, pid, vid, x.instruction)


@router.post("/api/doc/versions/{vid}/panel")
def run_panel(vid: str):
    pid, _ = _find(vid)
    return _launch(_job("panel", pid, "Panel review"), _do_panel, pid, vid)


@router.post("/api/doc/versions/{vid}/panel/fix")
def panel_fix(vid: str, x: PanelFix):
    pid, d = _find(vid)
    res = deck._read(d / "panel.json")
    if not res:
        raise HTTPException(404, {"error": "run the panel first"})
    if not model.available():
        raise HTTPException(422, {"error": "applying fixes " + work.NEEDS_A_MODEL})
    text = panel.fix_instruction(res, x.picks)
    if not text:
        raise HTTPException(422, {"error": "no fixes picked"})
    return _launch(_job("revise", pid, "Apply panel fixes"), _do_revise, pid, vid, text)
