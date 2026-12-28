"""HTTP for the learning harness. Mounted from work/router.py with one call."""
from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import catalog, ingest, knowledge, portable


class Term(BaseModel):
    term: str = Field(min_length=1, max_length=80)
    meaning: str = Field("", max_length=400)
    aliases: list[str] = Field(default_factory=list)
    web: bool = False
    confirmed: bool = False


class Memory(BaseModel):
    project_type: str = Field("", max_length=80)
    topic: str = Field("", max_length=120)
    question: str = Field(min_length=4, max_length=240)
    answer: str = Field(min_length=2, max_length=400)
    source: str = Field("", max_length=120)


class SkillSave(BaseModel):
    text: str = Field(min_length=20, max_length=40_000)


class Pick(BaseModel):
    topic: str = Field("", max_length=200)
    role: str = Field("", max_length=40)
    seed: int = 0
    pages: int = Field(1, ge=1, le=40)


def mount(r, store, run) -> None:
    @r.get("/api/work/learnkit")
    def home():
        s = store()
        cards = catalog.load(s)
        return {
            "cards": len(cards),
            "usable": sum(1 for c in cards if c.get("usable")),
            "glossary": len(knowledge.glossary(s)),
            "memory": len(knowledge.recall(s)),
        }

    @r.post("/api/work/learnkit/ingest")
    async def up(request: Request, filename: str = "upload.pptx", mode: str = "reference"):
        blob = bytearray()
        async for chunk in request.stream():
            blob += chunk
            if len(blob) > 80_000_000:
                raise HTTPException(422, {"error": "file too large"})
        try:
            return ingest.ingest(store(), filename, bytes(blob), mode=mode if mode in ("reference", "same") else "reference")
        except Exception as e:
            raise HTTPException(422, {"error": str(e)[:200]}) from None

    @r.get("/api/work/learnkit/export")
    def exp():
        data = portable.export_zip(store())
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="learnkit.zip"'})

    @r.post("/api/work/learnkit/import")
    async def imp(request: Request):
        blob = bytearray()
        async for chunk in request.stream():
            blob += chunk
            if len(blob) > portable.MAX_ZIP:
                raise HTTPException(422, {"error": "zip too large"})
        try:
            return portable.import_zip(store(), bytes(blob))
        except ValueError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @r.post("/api/work/learnkit/term")
    def term(x: Term):
        s = store()
        if x.web and not x.meaning:
            return knowledge.lookup(s, x.term, web=True)
        return knowledge.add_term(s, x.term, x.meaning, aliases=x.aliases, confirmed=x.confirmed)

    @r.post("/api/work/learnkit/memory")
    def mem(x: Memory):
        row = knowledge.remember(store(), x.project_type, x.topic, x.question, x.answer, x.source)
        if not row:
            raise HTTPException(422, {"error": "not kept"})
        return row

    @r.post("/api/work/learnkit/skill")
    def skill(x: SkillSave):
        return ingest.save_skill(store(), x.text)

    @r.post("/api/work/learnkit/pick")
    def do_pick(x: Pick):
        cards = catalog.load(store())
        wants = [{"topic": x.topic, "role": x.role}] * x.pages
        picked = catalog.pick_pages(cards, wants, x.seed)
        return {"seed": x.seed, "refs": [c["ref"] if c else None for c in picked],
                "roles": [c["role"] if c else None for c in picked]}
