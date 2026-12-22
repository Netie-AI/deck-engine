"""Mountable FastAPI router: /variation/skill|compose|check|render.

Default-off. When DECK_VARIATION_ENGINE is unset/0/false every route returns disabled.
Callers mount with app.include_router(router). This module does not patch deck_engine.api.
"""
from __future__ import annotations

import zipfile
from io import BytesIO

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .catalogue import skill_pack
from .director import compose as compose_plan, govern, normalize_bundle
from .flag import FLAG, disabled_payload, enabled
from .html_render import render_html
from .pptx_render import render_pptx
from .themes import THEME_IDS, get_theme, verify_all

router = APIRouter(prefix="/variation", tags=["variation"])

MIME = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "html": "text/html; charset=utf-8",
    "zip": "application/zip",
}


class ComposeReq(BaseModel):
    bundle: dict | None = None
    evidence: dict | None = None
    data: dict | None = None
    brief: str | None = None
    audience: str | None = None
    theme: str | None = None
    seed: int = 0
    use_model: bool = False


class CheckReq(BaseModel):
    plan: dict | None = None
    spec: dict | None = None
    bundle: dict | None = None
    evidence: dict | None = None
    repair: bool = False


class RenderReq(BaseModel):
    plan: dict | None = None
    spec: dict | None = None
    bundle: dict | None = None
    evidence: dict | None = None
    theme: str | None = None
    format: str = Field("pptx", description="pptx | html | zip")
    seed: int = 0
    use_model: bool = False


def _guard():
    if not enabled():
        raise HTTPException(status_code=403, detail=disabled_payload())


def _bundle_of(req: ComposeReq | RenderReq) -> dict:
    for attr in ("bundle", "evidence", "data", "plan", "spec"):
        val = getattr(req, attr, None)
        if isinstance(val, dict) and val:
            return val
    raise HTTPException(422, {"error": "spec", "errors": ["need bundle, evidence, data, plan, or spec"]})


def _plan_of(req: CheckReq | RenderReq) -> dict:
    for attr in ("plan", "spec"):
        val = getattr(req, attr, None)
        if isinstance(val, dict) and val.get("slides"):
            return val
    if getattr(req, "bundle", None):
        return compose_plan(req.bundle, use_model=False,
                            seed=getattr(req, "seed", 0), theme=getattr(req, "theme", None))
    raise HTTPException(422, {"error": "spec", "errors": ["need a plan with slides, or a bundle"]})


def _evidence_of(req: CheckReq | RenderReq, plan: dict):
    """What the caller sends beside the plan wins over what the plan says about itself (law 8)."""
    if req.evidence is not None:
        return req.evidence
    if req.bundle:
        return normalize_bundle(req.bundle).get("evidence") or {}
    return plan.get("evidence")


@router.get("/skill")
def skill():
    _guard()
    pack = skill_pack()
    pack["themes_ok"] = not verify_all()
    pack["theme_ids"] = list(THEME_IDS)
    return pack


@router.post("/compose")
def compose(req: ComposeReq):
    _guard()
    try:
        plan = compose_plan(_bundle_of(req), brief=req.brief, audience=req.audience,
                            theme=req.theme, seed=req.seed, use_model=req.use_model)
    except ValueError as e:
        raise HTTPException(422, {"error": "spec", "errors": [str(e)]}) from e
    return {"plan": plan, "provider": plan.get("provider"), "critic": plan.get("critic")}


@router.post("/check")
def check(req: CheckReq):
    _guard()
    try:
        plan = _plan_of(req)
        g = govern(plan, _evidence_of(req, plan), repair=req.repair)
    except ValueError as e:
        raise HTTPException(422, {"error": "spec", "errors": [str(e)]}) from e
    return {
        "ok": g["ok"],
        "critic": g["critic"],
        "fit": g["fit"],
        "provenance": g["provenance"],
        "plan": g["plan"] if req.repair else plan,
    }


@router.post("/render")
def render(req: RenderReq):
    _guard()
    fmt = (req.format or "pptx").lower()
    if fmt not in MIME:
        raise HTTPException(422, {"error": "spec", "errors": [f"format must be one of {list(MIME)}"]})
    try:
        plan = _plan_of(req)
        if req.theme:
            get_theme(req.theme)
            plan = dict(plan)
            plan["theme"] = req.theme
        g = govern(plan, _evidence_of(req, plan), repair=False)
        if not g["ok"]:
            raise HTTPException(422, {"error": "governance", "critic": g["critic"], "fit": g["fit"],
                                      "provenance": g["provenance"]})
        plan = g["plan"]
        pptx = render_pptx(plan) if fmt in ("pptx", "zip") else None
        html = render_html(plan) if fmt in ("html", "zip") else None
    except ValueError as e:
        raise HTTPException(422, {"error": "spec", "errors": [str(e)]}) from e
    if fmt == "pptx":
        return Response(pptx, media_type=MIME["pptx"],
                        headers={"Content-Disposition": 'attachment; filename="variation.pptx"',
                                 "X-Variation-Slides": str(len(plan.get("slides") or [])),
                                 "X-Variation-Theme": str(plan.get("theme") or "")})
    if fmt == "html":
        return Response(html.encode("utf-8"), media_type=MIME["html"],
                        headers={"X-Variation-Slides": str(len(plan.get("slides") or []))})
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("deck.pptx", pptx or b"")
        z.writestr("deck.html", html or "")
        z.writestr("plan.json", __import__("json").dumps(plan, ensure_ascii=False, default=str).encode("utf-8"))
    return Response(buf.getvalue(), media_type=MIME["zip"],
                    headers={"Content-Disposition": 'attachment; filename="variation.zip"'})


def create_app() -> FastAPI:
    """Bare app with only the variation router. Used by tests and by callers who mount later."""
    app = FastAPI(title="deck-engine variation", version="nl111")
    app.include_router(router)

    @app.exception_handler(HTTPException)
    async def unwrap(request, exc: HTTPException):
        if isinstance(exc.detail, dict):
            return JSONResponse(exc.detail, status_code=exc.status_code)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.get("/health")
    def health():
        return {"ok": True, "flag": FLAG, "enabled": enabled()}

    return app
