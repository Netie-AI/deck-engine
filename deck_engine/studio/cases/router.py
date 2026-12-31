"""HTTP for the project desk: /cases/ (the page) and /api/cases/... Single user, this computer only, like the rest of the studio."""
from __future__ import annotations

import secrets
import time
import traceback
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import pace, provider
from . import ai, desk, share
from . import papers as P

JOBS: dict[str, dict] = {}


class NewProject(BaseModel):
    name: str = Field("", max_length=120)
    kind: str = Field(max_length=60)


class Change(BaseModel):
    name: str | None = Field(None, max_length=120)
    answers: dict[str, str] | None = None
    names: dict[str, str] | None = None
    roles: dict[str, str] | None = None
    places: dict[str, str] | None = None
    told: dict[str, str] | None = None                      # answers to what the model asked after reading the papers
    ban: list[str] | None = Field(None, max_length=30)      # words that must not stand on the deck


class Label(BaseModel):
    label: str = Field(max_length=80)
    field: str = Field(max_length=40)


class Answer(BaseModel):
    need: str = Field(max_length=200)
    text: str = Field(min_length=10, max_length=200000)
    tool: str = Field("weknow", pattern="^(weknow|gts|support|customer|site|hr|person)$")


class Make(BaseModel):
    style: str = Field("new", pattern="^(own|new|kb)$")
    ai: bool = False
    look: int | None = Field(None, ge=0, le=20)


class About(BaseModel):
    zh: str = Field(min_length=1, max_length=60)
    team: str = Field("", max_length=60)
    often: str = Field("", max_length=60)
    note: str = Field("", max_length=600)
    example: str = Field("", max_length=200)


class KindChange(BaseModel):
    uses: dict[str, str] | None = None
    zh: str | None = Field(None, max_length=60)
    team: str | None = Field(None, max_length=60)
    often: str | None = Field(None, max_length=60)
    note: str | None = Field(None, max_length=600)


class Give(BaseModel):
    kinds: list[str] | None = None
    originals: bool = False
    who: str = Field("", max_length=60)


def build(store, pool, render, static: Path) -> APIRouter:
    r = APIRouter()

    def run(fn, *a, **k):
        try:
            return fn(store(), *a, **k)
        except (desk.DeskError, P.PaperError, ValueError) as e:
            raise HTTPException(422, {"error": str(e)}) from None
        except FileNotFoundError:
            raise HTTPException(404, {"error": "not found"}) from None

    def job(fn, *a, lock=False, **k) -> dict:
        jid = secrets.token_hex(6)
        JOBS[jid] = {"id": jid, "state": "running", "say": "", "does": fn.__name__, "project": str(a[0]) if a else "", "at": time.time()}
        for old in sorted(JOBS, key=lambda j: JOBS[j]["at"])[:-40]:
            JOBS.pop(old, None)

        def work():
            j = JOBS[jid]
            try:
                def go():
                    return fn(store(), *a, log=lambda m: j.update(say=str(m)), **k)
                if lock:
                    with render:
                        j["result"] = go()
                else:
                    j["result"] = go()
                j["state"] = "done"
            except (desk.DeskError, P.PaperError, ValueError) as e:
                j.update(state="failed", error=provider.words(e))
            except Exception as e:
                traceback.print_exc()
                j.update(state="failed", error=f"{type(e).__name__}: {str(e)[:200]}")
        pool.submit(pace.heard(JOBS[jid], work))
        return {"job": jid}

    async def body(request: Request) -> bytes:
        if int(request.headers.get("content-length") or 0) > desk.MAX_FILE:
            raise HTTPException(422, {"error": f"over {desk.MAX_FILE // 1_000_000} MB"})
        return await request.body()

    @r.get("/cases")
    @r.get("/cases/")
    def page():
        return Response((static / "cases.html").read_text("utf-8"), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @r.get("/api/cases")
    def home():
        ok, why = ai.ready()
        return {"projects": run(desk.projects), "kinds": run(desk.kinds), "ai": {"ready": ok, "why": why}, "store": str(store() / "cases")}

    @r.get("/api/cases/jobs/{jid}")
    def job_state(jid: str):
        if jid not in JOBS:
            raise HTTPException(404, {"error": "no such job"})
        return pace.add(JOBS[jid])

    # ---- projects
    @r.post("/api/cases/projects")
    def new(x: NewProject):
        return run(desk.new_project, x.name, x.kind)

    @r.get("/api/cases/projects/{pid}")
    def see(pid: str):
        return run(desk.view, pid)

    @r.patch("/api/cases/projects/{pid}")
    def change(pid: str, x: Change):
        run(desk.change, pid, **{a: b for a, b in x.model_dump().items() if b is not None})
        return run(desk.view, pid)

    @r.delete("/api/cases/projects/{pid}")
    def drop(pid: str):
        run(desk.delete_project, pid)
        return {"ok": True}

    @r.post("/api/cases/projects/{pid}/files")
    async def add(pid: str, request: Request, filename: str):
        from starlette.concurrency import run_in_threadpool
        blob = await body(request)
        return await run_in_threadpool(run, desk.add_file, pid, filename, blob)

    @r.delete("/api/cases/projects/{pid}/files/{name}")
    def drop_file(pid: str, name: str):
        run(desk.drop_file, pid, name)
        return {"ok": True}

    @r.get("/api/cases/projects/{pid}/pictures/{aid}.jpg")
    def picture(pid: str, aid: str):
        return Response(run(desk.thumb, pid, aid, render), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})

    @r.post("/api/cases/projects/{pid}/label")
    def label(pid: str, x: Label):
        run(desk.name_label, pid, x.label, x.field)
        return run(desk.view, pid)

    @r.post("/api/cases/projects/{pid}/ask-model")
    def ask_model(pid: str):
        return job(lambda st, p, log: desk.ask_model(st, p), pid)

    @r.get("/api/cases/projects/{pid}/help.md")
    def help_md(pid: str):
        return Response(run(desk.help_pack, pid).encode("utf-8"), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''help.md"})

    @r.post("/api/cases/projects/{pid}/answers")
    def answer(pid: str, x: Answer):
        return run(desk.answer, pid, x.need, x.text, x.tool)

    @r.post("/api/cases/projects/{pid}/make")
    def make(pid: str, x: Make):
        run(desk._pdir, pid)
        return job(desk.make, pid, x.style, x.ai, x.look, lock=True)

    @r.get("/api/cases/projects/{pid}/decks/{n}/file")
    def deck_file(pid: str, n: str):
        d = run(desk._pdir, pid) / "out" / Path(n).name
        f = next(iter(sorted(d.glob("*.pptx"))), None)
        if not f:
            raise HTTPException(404, {"error": "no such deck"})
        return FileResponse(f, filename=f.name, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")

    @r.get("/api/cases/projects/{pid}/decks/{n}/slide/{i}.png")
    def deck_slide(pid: str, n: str, i: int):
        d = run(desk._pdir, pid) / "out" / Path(n).name / "slides"
        fs = sorted(d.glob("*.png"))
        if not 1 <= i <= len(fs):
            raise HTTPException(404, {"error": "no picture"})
        return FileResponse(fs[i - 1], media_type="image/png")

    # ---- teach
    @r.post("/api/cases/lessons")
    def new_lesson():
        return run(desk.new_lesson)

    @r.get("/api/cases/lessons/{tid}")
    def lesson(tid: str):
        return run(desk.lesson, tid)

    @r.post("/api/cases/lessons/{tid}/files")
    async def lesson_file(tid: str, request: Request, filename: str):
        from starlette.concurrency import run_in_threadpool
        blob = await body(request)
        return await run_in_threadpool(run, desk.lesson_file, tid, filename, blob)

    @r.put("/api/cases/lessons/{tid}/role")
    def lesson_role(tid: str, x: Label):
        run(desk.set_role, tid, x.label, x.field)
        return run(desk.lesson, tid)

    @r.post("/api/cases/lessons/{tid}/learn")
    def learn(tid: str, x: About):
        run(desk._tdir, tid)
        return job(desk.learn, tid, x.model_dump())

    @r.get("/api/cases/kinds/{kid}")
    def kind(kid: str):
        return run(desk.kind_view, kid)

    @r.patch("/api/cases/kinds/{kid}")
    def kind_change(kid: str, x: KindChange):
        run(desk.set_kind, kid, **x.model_dump())
        return run(desk.kind_view, kid)

    @r.delete("/api/cases/kinds/{kid}")
    def kind_drop(kid: str):
        run(desk.delete_kind, kid)
        return {"ok": True}

    # ---- give back, and take a pack
    @r.post("/api/cases/give")
    def give(x: Give):
        name = f"cases-give-{time.strftime('%Y%m%d-%H%M')}.zip"
        return run(lambda st: share.give(st, st / "cases" / "give" / name, x.kinds, x.originals, x.who))

    @r.get("/api/cases/give/{name}")
    def give_file(name: str):
        f = store() / "cases" / "give" / Path(name).name
        if not f.is_file():
            raise HTTPException(404, {"error": "not found"})
        return FileResponse(f, filename=f.name, media_type="application/zip")

    @r.post("/api/cases/install")
    async def install(request: Request):
        blob = await body(request)
        return run(share.install, blob)

    return r
