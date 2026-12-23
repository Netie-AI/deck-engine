"""Workbook Studio: /doc/workbook/ and /api/workbook/... Mounted by the Deck Studio app, so it answers this computer only.

A project is files, one request, its questions and answers, and the last result, under <store>/workbooks/<id>/. Jobs run on
the studio pool and are read back through GET /api/jobs/{id}."""
from __future__ import annotations

import re
import shutil
import traceback
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from deck_engine.studio import app as deck
from deck_engine.studio import pace

from . import demo, plan, resolve, store as S

HERE = Path(__file__).resolve().parent
ID = re.compile(r"^[a-f0-9]{12}$")
MAX_BYTES, MAX_FILES = 200_000_000, 12
STAGES = {"look": [("read", "Read the files into a database"), ("ontology", "Work out what each column is"), ("understand", "Understand the request")],
          "build": [("plan", "Lay out the pages and prove the SQL"), ("files", "Write the workbook and the dashboard"), ("check", "Recalculate and compare")],
          "rerun": [("read", "Read the files into a database"), ("files", "Write the workbook and the dashboard"), ("check", "Recalculate and compare")]}
OUT = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "html": "text/html; charset=utf-8", "spec": "application/json"}
router = APIRouter()


class Look(BaseModel):
    prompt: str = Field("", max_length=6000)
    lang: str = Field("", pattern="^(zh|en|)$")


class Build(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)


def _root() -> Path:
    return deck.STORE / "workbooks"


def _dir(pid: str) -> Path:
    d = _root() / pid
    if not ID.match(pid or "") or not (d / "project.json").is_file():
        raise HTTPException(404, {"error": "no such workbook project"})
    return d


def _p(pid: str) -> dict:
    return deck._read(_dir(pid) / "project.json", {})


def _save(pid: str, **kw) -> dict:
    p = {**_p(pid), **kw, "updated": deck._now()}
    deck._write(_dir(pid) / "project.json", p)
    return p


def _files(pid: str) -> list[tuple[str, Path]]:
    return [(f["name"], _dir(pid) / "files" / f["id"]) for f in _p(pid).get("files") or []]


def _job(kind: str, pid: str, fn) -> dict:
    if any(j.get("engine") == "workbook" and j["project"] == pid and j["status"] == "running" for j in list(deck.JOBS.values())):
        raise HTTPException(409, {"error": "this workbook is still being made"})
    j = {"id": deck._new_id(), "kind": kind, "engine": "workbook", "project": pid, "label": _p(pid).get("title") or "", "status": "running", "created": deck._now(), "result": None, "error": None, "log": [],
         "stages": [{"key": k, "label": t, "state": "pending", "detail": "", "ms": None} for k, t in STAGES[kind]]}
    with deck.LOCK:
        deck.JOBS[j["id"]] = j
    stage = deck._stager(j)

    def log(line):
        with deck.LOCK:
            j["log"] = (j["log"] + [str(line)[:240]])[-40:]

    def run():
        try:
            j["result"] = fn(stage, log)
            j["status"] = "done"
        except (resolve.BookError, S.StoreError) as e:
            deck._fail(j, stage, "; ".join((getattr(e, "errors", None) or [str(e)])[:6]))
        except Exception as e:  # keep the app up; the trace goes to the console, not the browser
            traceback.print_exc()
            deck._fail(j, stage, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")
    deck.POOL.submit(pace.heard(j, run))
    return {"job": j["id"]}


def _public(r: dict) -> dict:
    """The result without paths of this computer."""
    return {k: r.get(k) for k in ("ok", "by", "why_rules", "left_out", "formulas", "proved", "charts", "sheets", "checks")} | {
        "title": Path(r["xlsx"]).stem, "recalculated": (r.get("recalc") or {}).get("recalculated"), "recalc_same": (r.get("recalc") or {}).get("same"), "recalc_note": (r.get("recalc") or {}).get("why") or "; ".join(((r.get("recalc") or {}).get("off") or [])[:3])}


@router.get("/doc/workbook")
def redirect():
    return RedirectResponse("/doc/workbook/")


@router.get("/doc/workbook/")
def page():
    return Response((HERE / "static" / "studio.html").read_text("utf-8"), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@router.get("/api/workbook/projects")
def projects():
    out = [deck._read(d / "project.json", {}) for d in _root().glob("*") if (d / "project.json").is_file()]
    return [{k: p.get(k) for k in ("id", "title", "updated")} | {"files": len(p.get("files") or []), "done": bool(p.get("result"))} for p in sorted(out, key=lambda p: -(p.get("updated") or 0))[:40]]


@router.post("/api/workbook/projects")
def new():
    pid = deck._new_id()
    deck._write(_root() / pid / "project.json", {"id": pid, "title": "", "files": [], "created": deck._now(), "updated": deck._now()})
    return {"id": pid}


@router.get("/api/workbook/examples")
def examples():
    return [{k: e[k] for k in ("id", "kind", "title", "shows", "prompt")} for e in demo.catalog()["examples"]]


@router.post("/api/workbook/examples/{eid}")
def open_example(eid: str):
    """A project with the files and the request of an example. One that comes with its spec can be built at once."""
    try:
        e = demo.example(eid)
    except KeyError:
        raise HTTPException(404, {"error": "no such example"}) from None
    pid = new()["id"]
    d = _dir(pid) / "files"
    files = []
    for p in demo.files_of(e, d):
        fid = deck._new_id() + p.suffix
        p.rename(d / fid)
        files.append({"id": fid, "name": p.name, "size": (d / fid).stat().st_size})
    _save(pid, files=files, prompt=e["prompt"], title=e["title"]["zh" if plan.zh(e["prompt"]) else "en"], example=eid, today=demo.catalog()["today"])
    if spec := demo.spec_of(e):
        deck._write(_dir(pid) / "out" / "spec.json", spec)
    return {"id": pid, "ready": bool(spec)}


@router.get("/api/workbook/projects/{pid}")
def get(pid: str):
    p = _p(pid)
    seen = p.get("seen") or {}
    return {k: p.get(k) for k in ("id", "title", "files", "prompt", "answers", "result", "updated", "example")} | {"ready": (_dir(pid) / "out" / "spec.json").is_file()} | {"seen": {k: seen.get(k) for k in ("questions", "tables", "model", "problems")} | {"understanding": seen.get("understanding"), "links": len((seen.get("ontology") or {}).get("links") or [])} if seen else None}


@router.delete("/api/workbook/projects/{pid}")
def drop(pid: str):
    shutil.rmtree(_dir(pid))
    return {"ok": True}


@router.post("/api/workbook/projects/{pid}/files")
async def add(pid: str, request: Request, filename: str):
    p = _p(pid)
    name = re.sub(r"[\x00-\x1f/\\]", "", filename)[:160]
    if Path(name).suffix.lower() not in S.EXT:
        raise HTTPException(422, {"error": f"{name}: only Excel, CSV and SQLite files hold tables"})
    if int(request.headers.get("content-length") or 0) > MAX_BYTES:
        raise HTTPException(422, {"error": f"{name}: over {MAX_BYTES // 1_000_000} MB"})
    files = [f for f in p.get("files") or [] if f["name"] != name]          # the same name again is the newer version
    if len(files) >= MAX_FILES:
        raise HTTPException(422, {"error": f"at most {MAX_FILES} files"})
    fid = deck._new_id() + Path(name).suffix.lower()
    d = _dir(pid) / "files"
    d.mkdir(exist_ok=True)
    size = 0
    with (d / fid).open("wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_BYTES:
                break
            f.write(chunk)
    if size > MAX_BYTES:
        (d / fid).unlink()
        raise HTTPException(422, {"error": f"{name}: over {MAX_BYTES // 1_000_000} MB"})
    for f in p.get("files") or []:
        if f["name"] == name:
            (d / f["id"]).unlink(missing_ok=True)
    return _save(pid, files=[*files, {"id": fid, "name": name, "size": size}])["files"]


@router.delete("/api/workbook/projects/{pid}/files/{fid}")
def drop_file(pid: str, fid: str):
    p = _p(pid)
    if fid not in {f["id"] for f in p.get("files") or []}:
        raise HTTPException(404, {"error": "no such file"})
    (_dir(pid) / "files" / fid).unlink(missing_ok=True)
    return _save(pid, files=[f for f in p["files"] if f["id"] != fid])["files"]


@router.post("/api/workbook/projects/{pid}/look")
def look(pid: str, x: Look):
    if not _files(pid):
        raise HTTPException(422, {"error": "add a file first"})
    _save(pid, prompt=x.prompt, title=re.split(r"[\n。.!?！？]", x.prompt.strip())[0][:60] or _files(pid)[0][0])

    def work(stage, log):
        def say(line):
            log(line)
            for k in ("read", "ontology", "understand"):
                if line.startswith(f"[{k}]"):
                    stage(k, "done")
                    nxt = {"read": "ontology", "ontology": "understand"}.get(k)
                    if nxt:
                        stage(nxt, "running")
        stage("read", "running")
        seen = plan.look(_files(pid), x.prompt, lang=x.lang, root=_dir(pid), today=_p(pid).get("today"), log=say)
        stage("understand", "done", "; ".join(seen["problems"]) or ("" if seen["model"] else "by rules, no model is set up"))
        ex = _p(pid).get("example")
        _save(pid, seen=seen, result=None, answers=(demo.example(ex).get("answers") or {}) if ex else {})
        return {"questions": len(seen["questions"])}
    return _job("look", pid, work)


@router.post("/api/workbook/projects/{pid}/build")
def build(pid: str, x: Build):
    seen = _p(pid).get("seen")
    if not seen:
        raise HTTPException(422, {"error": "read the files first"})
    known = {q["id"] for q in seen["questions"]}
    answers = {k: str(v)[:300] for k, v in x.answers.items() if k in known and str(v).strip()}
    _save(pid, answers=answers)

    def work(stage, log):
        stage("plan", "running")
        r = plan.build(seen, _dir(pid) / "out", answers, log=log)
        return _done(pid, stage, r)
    return _job("build", pid, work)


@router.post("/api/workbook/projects/{pid}/rerun")
def rerun(pid: str):
    """The same book on the files that are here now: next month's export under the same file name."""
    spec = deck._read(_dir(pid) / "out" / "spec.json")
    if not spec:
        raise HTTPException(422, {"error": "make the workbook once first"})

    def work(stage, log):
        stage("read", "running")
        r = plan.rerun(spec, _files(pid), _dir(pid) / "out", name=Path((_p(pid).get("result") or {}).get("xlsx") or "").stem)
        stage("read", "done")
        return _done(pid, stage, r)
    return _job("rerun", pid, work)


def _done(pid, stage, r) -> dict:
    for k in ("plan", "files"):
        stage(k, "done")
    stage("check", "done", r["recalc"].get("why") or "")
    pub = _public(r)
    _save(pid, result={**pub, "xlsx": r["xlsx"], "html": r["html"], "spec": r["spec"]})
    return pub


@router.get("/api/workbook/projects/{pid}/out/{kind}")
def out(pid: str, kind: str, download: int = 0):
    r = _p(pid).get("result") or {}
    f = Path(r.get(kind) or "")
    if kind not in OUT or not f.is_file() or f.resolve().parent != (_dir(pid) / "out").resolve():
        raise HTTPException(404, {"error": "no such file"})
    # the dashboard is a page of the user's data: it runs its own script, but cannot reach the studio
    head = {"Content-Security-Policy": "sandbox allow-scripts allow-popups; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:", "Cache-Control": "no-store"} if kind == "html" and not download else {}
    return FileResponse(f, media_type=OUT[kind], filename=f.name if download or kind != "html" else None, headers=head)
