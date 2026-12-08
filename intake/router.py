"""Intake over HTTP: a FastAPI APIRouter. The studio app mounts it (app.include_router(intake.router.router));
this module mounts nothing itself.

    POST   /api/intake/files      multipart/form-data (fields: file (one or more), uploader, project),
                                  or the raw file as the body with ?filename=
    GET    /api/intake/catalog    ?uploader= &status= &artifact= &project=
    POST   /api/intake/confirm    {"id", "artifact"?, "doc_type"?, "project"?, "task"?, "who"?, "numbers_ok"?}
    GET    /api/intake/report     ?kind=boss|team|mine|numbers &uploader= &lang=zh|en &day=YYYY-MM-DD
    DELETE /api/intake/mine       ?uploader=

The uploader comes from the request (field or query `uploader`, or the X-Intake-Uploader header), else
INTAKE_UPLOADER. Multipart is parsed with the standard library (no python-multipart needed). Uploads are
read in memory and never written to disk; the record's path is null.
"""
from __future__ import annotations

import os
from datetime import date
from email.parser import BytesParser
from email.policy import HTTP

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import pipeline, report, store, to_text

router = APIRouter(prefix="/api/intake", tags=["intake"])
MAX_BODY = pipeline.MAX_BYTES + 1024 * 1024


def _uploader(request: Request, given: str | None) -> str | None:
    return (given or request.headers.get("x-intake-uploader") or os.environ.get("INTAKE_UPLOADER") or None)


def parse_multipart(content_type: str, body: bytes) -> tuple[list[tuple[str, bytes]], dict[str, str]]:
    """([(filename, bytes)], {field: value}) from a multipart/form-data body."""
    msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + body)
    if not msg.is_multipart():
        raise ValueError("not a multipart body")
    files, fields = [], {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        fname = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if fname:
            files.append((os.path.basename(fname.replace("\\", "/"))[:200], data))
        elif name:
            fields[name] = data.decode("utf-8", "replace").strip()
    return files, fields


@router.post("/files")
async def add_files(request: Request, uploader: str | None = None, project: str | None = None,
                    filename: str | None = None):
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        raise HTTPException(413, {"error": f"over {pipeline.MAX_BYTES // 1_000_000} MB"})
    body = await request.body()
    ctype = request.headers.get("content-type") or ""
    if ctype.lower().startswith("multipart/"):
        try:
            files, fields = parse_multipart(ctype, body)
        except ValueError as e:
            raise HTTPException(422, {"error": str(e)}) from None
        uploader = uploader or fields.get("uploader")
        project = project or fields.get("project") or None
    elif filename:
        files = [(os.path.basename(filename)[:200], body)]
    else:
        raise HTTPException(422, {"error": "send multipart/form-data with a file field, or the raw file with ?filename="})
    if not files:
        raise HTTPException(422, {"error": "no file in the request"})
    who = _uploader(request, uploader)
    out = []
    for name, blob in files:
        try:
            rec = await run_in_threadpool(pipeline.add, None, name=name, blob=blob, uploader=who, project=project)
        except (pipeline.IntakeError, to_text.IntakeReadError) as e:
            out.append({"file": name, "error": str(e)})
            continue
        out.append(rec)
    return {"records": out}


@router.get("/catalog")
def catalog(uploader: str | None = None, status: str | None = None, artifact: str | None = None,
            project: str | None = None):
    recs = list(store.catalog().values())
    for k, v in (("uploader", uploader), ("status", status), ("artifact", artifact), ("project", project)):
        if v:
            recs = [r for r in recs if r.get(k) == v]
    return {"records": recs, "count": len(recs)}


class Confirm(BaseModel):
    id: str = Field(..., pattern=r"^[0-9a-f]{16}$")
    artifact: str | None = Field(None, max_length=60)
    doc_type: str | None = Field(None, max_length=60)
    project: str | None = Field(None, max_length=120)
    task: str | None = Field(None, max_length=60)
    who: str | None = Field(None, max_length=60)
    numbers_ok: bool = False


@router.post("/confirm")
def confirm(req: Confirm, request: Request):
    try:
        rec = pipeline.confirm(req.id, artifact=req.artifact, doc_type=req.doc_type, project=req.project,
                               task=req.task, who=_uploader(request, req.who), numbers_ok=req.numbers_ok)
    except KeyError:
        raise HTTPException(404, {"error": f"no record {req.id}"}) from None
    except pipeline.IntakeError as e:
        raise HTTPException(422, {"error": str(e)}) from None
    return rec


@router.get("/report")
def get_report(request: Request, kind: str = "boss", uploader: str | None = None, lang: str = "zh",
               day: str | None = None):
    lang = "en" if lang == "en" else "zh"
    try:
        d = date.fromisoformat(day) if day else None
    except ValueError:
        raise HTTPException(422, {"error": "day is YYYY-MM-DD"}) from None
    if kind == "boss":
        return {"kind": kind, "text": report.boss(d, lang), "numbers": report.numbers(d)}
    if kind == "numbers":
        return report.numbers(d)
    if kind == "team":
        return {"kind": kind, "text": report.team(d, lang)}
    if kind == "mine":
        who = _uploader(request, uploader)
        if not who:
            raise HTTPException(422, {"error": "say who you are: ?uploader=ID"})
        return {"kind": kind, **report.mine(who, lang), "text": report.mine_text(who, lang)}
    raise HTTPException(422, {"error": "kind is boss, team, mine or numbers"})


@router.delete("/mine")
def delete_mine(request: Request, uploader: str | None = None):
    who = _uploader(request, uploader)
    if not who:
        raise HTTPException(422, {"error": "say who you are: ?uploader=ID"})
    return {"uploader": who, "deleted": pipeline.forget(who)}
