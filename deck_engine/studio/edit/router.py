"""HTTP of the editors, the same for every kind (docs/EDITORS.md)."""
from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from . import KINDS, EditError, go, open_file, path, recent, state, step, view

log = logging.getLogger("deck-studio")
MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
MOST = 120 * 1024 * 1024


def build(store: Callable[[], Path], static: Path) -> APIRouter:
    r = APIRouter()
    more = []
    for name in ("sheet", "word", "slides", "image"):       # a kind is a module that registers itself; one that is missing is not offered
        try:
            m = importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as e:
            if e.name != f"{__package__}.{name}":
                raise
            continue
        if hasattr(m, "routes"):                            # what only this kind needs (page pictures, a model's answer)
            more.append(m.routes)

    def say(fn):
        try:
            return fn()
        except FileNotFoundError:
            raise HTTPException(404, {"error": "找不到这个文件 | This file is not here"}) from None
        except EditError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @r.get("/edit/", include_in_schema=False)
    def page():
        return HTMLResponse((static / "edit.html").read_text("utf-8"), headers={"Cache-Control": "no-store"})

    @r.get("/api/edit")
    def files():
        return {"files": recent(store()), "kinds": {k.name: list(k.exts) for k in KINDS.values()}}

    @r.post("/api/edit")
    async def upload(request: Request, filename: str = "file"):
        """The raw file with ?filename=, as everywhere in the studio: a form would need another package in the exe."""
        blob = bytearray()
        async for chunk in request.stream():
            blob += chunk
            if len(blob) > MOST:
                raise HTTPException(413, {"error": "文件超过 120 MB | The file is larger than 120 MB"})
        return say(lambda: state(open_file(store(), filename, bytes(blob))))

    @r.post("/api/edit/run")
    def from_run(x: dict = Body(...)):
        """A result of a chat: {pid, rid, cid}."""
        from ..work import desk

        def do():
            rd, run = desk._run(store(), str(x.get("pid")), str(x.get("rid")))
            f = rd / f"out.{run['ext']}"
            title = "".join(c for c in str(run.get("title") or run.get("sample") or "file") if c not in '\\/:*?"<>|')[:80]
            return state(open_file(store(), f"{title}.{run['ext']}", f.read_bytes(), {k: x.get(k) for k in ("pid", "cid", "rid")}))
        return say(do)

    @r.get("/api/edit/{eid}")
    def one(eid: str):
        return say(lambda: state(path(store(), eid)[1]))

    @r.get("/api/edit/{eid}/view")
    def look(eid: str, q: Request):
        return say(lambda: view(store(), eid, dict(q.query_params)))

    @r.post("/api/edit/{eid}/step")
    def change(eid: str, x: dict = Body(...)):
        return say(lambda: state(step(store(), eid, x.get("step") or {}, "model" if x.get("by") == "model" else "me", x.get("at"))))

    @r.post("/api/edit/{eid}/go/{n}")
    def back(eid: str, n: int):
        return say(lambda: state(go(store(), eid, n)))

    @r.get("/api/edit/{eid}/file")
    def download(eid: str):
        f, m = say(lambda: path(store(), eid))
        k = KINDS[m["kind"]]
        blob, name, mime = say(lambda: k.out(f, m)) if k.out else (f.read_bytes(), m["name"], MIME.get(m["ext"], "application/octet-stream"))
        return Response(blob, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store"})

    for add in more:
        add(r, store, say)
    return r
