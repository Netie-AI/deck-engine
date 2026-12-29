"""The memory map page (/memory/) and its HTTP API. Local store only."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from deck_engine.memory import MemoryError, open as open_memory
from deck_engine.memory.types import SCOPES, TYPES


class Write(BaseModel):
    text: str = Field(..., max_length=400)
    type: str = Field("preference", max_length=20)
    scope: str = Field("user", max_length=20)
    scope_id: str = Field("", max_length=80)
    subject: str = Field("", max_length=80)
    importance: float = Field(0.6, ge=0, le=1)


class Edit(BaseModel):
    text: str = Field(..., max_length=400)


def build(store, static) -> APIRouter:
    r = APIRouter()

    def mem():
        return open_memory(store())

    @r.get("/memory")
    @r.get("/memory/")
    def page():
        html = (static / "memory.html").read_text("utf-8")
        return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @r.get("/api/memory")
    def listing(scope: str = "", typ: str = "", scope_id: str = ""):
        m = mem()
        m.fold()
        rows = m.live(scope=scope or None, scope_id=scope_id if scope_id else None, typ=typ or None)
        return {"live": rows, "types": list(TYPES), "scopes": list(SCOPES)}

    @r.get("/api/memory/map")
    def map_json():
        return mem().map_json()

    @r.get("/api/memory/map.md")
    def map_md():
        return Response(mem().map_markdown(), media_type="text/markdown; charset=utf-8")

    @r.post("/api/memory")
    def remember(x: Write):
        try:
            got = mem().write(x.text, typ=x.type, scope=x.scope, scope_id=x.scope_id, subject=x.subject,
                              importance=x.importance, provenance={"by": "said", "where": "memory map"})
        except MemoryError as e:
            raise HTTPException(422, {"error": str(e)}) from None
        if not got:
            raise HTTPException(422, {"error": "this line cannot be kept: already known, too short, or it looks like a secret"})
        return got

    @r.patch("/api/memory/{i}")
    def rethink(i: str, x: Edit):
        try:
            return mem().edit(i, x.text)
        except MemoryError as e:
            code = 404 if "no such" in str(e) else 422
            raise HTTPException(code, {"error": str(e)}) from None

    @r.delete("/api/memory/{i}")
    def forget(i: str):
        try:
            return {"ok": mem().forget(i)}
        except MemoryError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @r.post("/api/memory/consolidate")
    def consolidate():
        return mem().consolidate()

    @r.get("/api/memory/retrieve")
    def retrieve(q: str = "", project: str = "", budget: int = 400):
        scopes = [("user", "")]
        if project:
            scopes.append(("project", project))
        return {"hits": mem().retrieve(q, scopes=scopes, budget=budget)}

    return r
