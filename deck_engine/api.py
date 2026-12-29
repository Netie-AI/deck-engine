"""HTTP API. DMS (or any other caller) talks to the engine over HTTP only; nothing imports it.

    POST /render   {spec, theme?, seed?, format?, strict?, best_of?, bind_data?}  -> the file (pptx, docx, pdf, html, png, zip)
    POST /check    {spec, theme?, seed?, bind_data?}                              -> governance report (JSON)
    POST /best-of  {spec, k?, bind_data?}                                         -> spec with the best seed per slide + scores
    POST /compose  {evidence, bind_data?}                                         -> {spec, notes, data}: evidence laid out, no model
    GET  /skills?kind=deck|doc                                                    -> the director skill pack for the model that writes specs
    GET  /sources?space_id=                                                       -> data adapters and the DMS tables a spec can bind
    GET  /catalog                                                                 -> packs, layouts, blocks, charts, diagrams, art
    POST /preview  {spec, shots?, width?, theme?, seed?, bind_data?}              -> governance report + JPEG of the slides asked for
    POST /brand/extract {pptx (base64)}                                           -> brand (colours, fonts, logo candidates) read from a .pptx/.potx
    GET  /studio                                                                  -> Deck Studio, the editor UI (static, talks to this API only)
    GET  /studio/samples, /studio/samples/{name}                                  -> example specs the editor can open
    GET  /studio/suite.json                                                       -> the other Netie apps, for the menu at the top left (DECK_SUITE_FILE)
    GET  /health

Data binding (sources.py): a spec's `data` names datasets (inline rows, or a DMS warehouse table under a
Space); charts, tables, KPIs and {{name.field}} text bind to them. The engine fetches only when the
request says bind_data: true, so a model-written spec cannot carry its own numbers past the caller's
number guard. The DMS URL is DECK_ENGINE_DMS_URL, never a spec field.

Run with:  python -m deck_engine serve   (uvicorn factory deck_engine.api:create_app)
Server mode is locked down: images must be data: URIs or files in the asset folder (DECK_ENGINE_ASSETS),
and the headless browser cannot reach the network. The engine holds no keys and calls no LLM.
"""
from __future__ import annotations

import base64
import copy
import io
import json
import os
import re
import threading
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from . import art, blocks, charts, compose, diagrams, engine, icons, layouts, presets, schema, skills, sources, story, suite_list
from .budget import RenderTimeout, budget
from .style import list_packs
from .util import IMAGE_POLICY, plain

STUDIO = Path(__file__).resolve().parent / "studio"
SAMPLES = {p.stem: p for p in [Path(__file__).resolve().parent / "exemplars.json",
                               *sorted((Path(__file__).resolve().parent.parent / "examples").glob("*.json"))]}
ASSETS = os.environ.get("DECK_ENGINE_ASSETS") or str(Path(__file__).resolve().parent.parent / "assets")
SLOTS = threading.BoundedSemaphore(int(os.environ.get("DECK_ENGINE_WORKERS", "2")))
SUITE = suite_list.Health()   # which of the other Netie apps answer, asked at most once a minute
MIME = {"pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pdf": "application/pdf", "html": "text/html; charset=utf-8", "png": "image/png", "zip": "application/zip"}
FORMATS = {"deck": ("pptx", "pdf", "html", "png", "zip"), "doc": ("docx", "pdf", "html", "png", "zip")}


class RenderReq(BaseModel):
    spec: dict
    theme: str | None = Field(None, description="style pack name; overrides spec.style.pack")
    preset: str | None = Field(None, description="style preset name (consulting-light, dark-minimal-photo, mixed-slate, ...)")
    story: str | None = Field(None, description="story structure (pyramid, strategic-narrative, classic-pitch)")
    seed: int | str | None = Field(None, description="art-direction seed; a new seed gives a new composition")
    format: str = "pptx"
    strict: bool = Field(False, description="refuse (422) when governance finds a failure")
    best_of: int = Field(0, ge=0, le=6, description="decks: try K compositions per slide, keep the best")
    bind_data: bool = Field(False, description="resolve spec.data (inline rows, DMS tables) and bind it")


class BrandReq(BaseModel):
    pptx: str = Field(..., description="the template file, base64", max_length=82_000_000)


class PreviewReq(BaseModel):
    spec: dict
    shots: list[int] | None = Field(None, description="slide indexes to shoot; omit for every slide", max_length=80)
    width: int = Field(960, ge=240, le=3840, description="shot width in px; over 1920 the page is drawn at a finer scale, for video and print")
    theme: str | None = None
    preset: str | None = None
    story: str | None = None
    seed: int | str | None = None
    bind_data: bool = Field(False, description="resolve spec.data and bind it (law 8: never without this)")


class CheckReq(BaseModel):
    spec: dict
    theme: str | None = None
    preset: str | None = None
    story: str | None = None
    seed: int | str | None = None
    bind_data: bool = False


class ComposeReq(BaseModel):
    evidence: dict
    bind_data: bool = False


class BestReq(BaseModel):
    spec: dict
    k: int = Field(4, ge=2, le=6)
    bind_data: bool = False


NEEDS_BIND = ("data: this spec binds data (spec.data, or a block that names a dataset); "
              "send bind_data: true to let the engine fetch and bind it")


def _bind(spec, on, evidence=False):
    """Bind once per request. Without bind_data a data-bound spec is refused, not rendered empty."""
    wants = bool(spec.get("data")) if evidence else sources.wants(spec)
    if not wants:
        return spec, []
    if not on:
        raise HTTPException(422, {"error": "spec", "errors": [NEEDS_BIND]})
    try:
        return (sources.resolve_evidence if evidence else sources.resolve)(spec, base_dir=ASSETS)
    except sources.DataError as e:
        raise HTTPException(e.status, {"error": "data", "errors": e.errors})


def _sized(spec):
    """Server mode caps what one spec may hold, after binding (rows arrive with the data)."""
    errs = schema.sizes(spec)
    if errs:
        raise HTTPException(422, {"error": "spec", "errors": errs[:40]})
    return spec


def _prep(spec, theme=None, seed=None, preset=None, story_mode=None):
    spec = copy.deepcopy(spec)
    st = spec.setdefault("style", {})
    if theme:
        st["pack"] = theme
    if preset:
        st["preset"] = preset
    if story_mode:
        spec["story"] = story_mode
    if seed is not None:
        st["seed"] = seed
    return spec


def _slug(spec):
    t = plain((spec.get("meta") or {}).get("title", "")) or spec.get("kind", "deck")
    s = re.sub(r"[^\w\-]+", "-", t.replace("\n", " ")).strip("-")[:60]
    return s or "deck"


def _disposition(spec, fmt):
    """HTTP headers are latin-1. A Chinese title goes in filename* (RFC 6266), ASCII in filename."""
    name = _slug(spec)
    ascii_name = re.sub(r"[^A-Za-z0-9\-]+", "-", name).strip("-") or spec.get("kind", "deck")
    return f"attachment; filename=\"{ascii_name}.{fmt}\"; filename*=UTF-8''{quote(f'{name}.{fmt}')}"


def _budget_s() -> float:
    """DECK_ENGINE_RENDER_TIMEOUT: seconds one render may hold its slot (default 300, 0 = no budget)."""
    try:
        return float(os.environ.get("DECK_ENGINE_RENDER_TIMEOUT", "300"))
    except ValueError:
        return 300.0


def _run(fn, *a, **kw):
    with SLOTS:   # the budget starts when the request has its slot, not while it waits for one
        try:
            with budget(_budget_s()):
                return fn(*a, **kw)
        except RenderTimeout as e:
            raise HTTPException(503, {"error": "timeout", "errors": [str(e)]})
        except engine.SpecError as e:
            raise HTTPException(422, {"error": "spec", "errors": e.errors})
        except engine.QualityError as e:
            raise HTTPException(422, {"error": "governance", "report": e.report})
        except sources.DataError as e:
            raise HTTPException(e.status, {"error": "data", "errors": e.errors})
        except (ValueError, KeyError, FileNotFoundError) as e:
            raise HTTPException(422, {"error": "spec", "errors": [str(e)]})


def create_app() -> FastAPI:
    IMAGE_POLICY.update(confine=True, remote=False)
    sources.POLICY["server"] = True
    app = FastAPI(title="deck-engine", version="0.6.0",
                  description="Spec JSON in, governed PPTX/DOCX/PDF out. Native text, charts and tables.")

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/catalog")
    def catalog():
        return {"packs": list_packs(), "presets": presets.list_presets(),
                "layouts": {"content": layouts.CONTENT, "full": layouts.FULL, "presets": layouts.LAYOUT_PRESETS},
                "story_structures": story.list_stories(), "icon_sets": icons.ICON_SETS,
                "image_kinds": schema.IMAGE_KINDS,
                "blocks": blocks.TYPES, "doc_blocks": schema.DOC_BLOCKS, "charts": charts.KINDS,
                "diagrams": diagrams.KINDS, "art": art.KINDS, "formats": FORMATS, "data": sources.ADAPTERS,
                "inline": {"**text**": "bold", "==text==": "accent highlight", "\\n": "line break"}}

    @app.get("/skills")
    def get_skills(kind: str = "deck"):
        if kind not in ("deck", "doc"):
            raise HTTPException(422, {"error": "spec", "errors": ["kind must be 'deck' or 'doc'"]})
        body = skills.pack(kind)
        body["prompt"] = skills.prompt(kind)
        return body

    @app.get("/sources")
    def get_sources(space_id: str | None = None):
        if space_id is not None and not sources.SPACE.match(space_id):
            raise HTTPException(422, {"error": "spec", "errors": ["space_id: a DMS Space id"]})
        return sources.catalog(space_id)

    @app.post("/compose")
    def post_compose(req: ComposeReq):
        evidence, data = _bind(req.evidence, req.bind_data, evidence=True)
        try:
            spec, notes = compose.compose(evidence)
        except ValueError as e:
            raise HTTPException(422, {"error": "evidence", "errors": [str(e)]})
        errs = schema.validate(spec) + schema.sizes(spec)
        if errs:
            raise HTTPException(422, {"error": "spec", "errors": errs})
        return {"spec": spec, "notes": notes, "data": data}

    @app.post("/check")
    def check(req: CheckReq):
        spec, data = _bind(_prep(req.spec, req.theme, req.seed, req.preset, req.story), req.bind_data)
        r = _run(engine.render, _sized(spec), formats=("html",), base_dir=ASSETS, data=data)
        rep = r["report"]
        rep["repair"] = skills.repair_notes(rep, spec=spec)
        rep["skill_version"] = skills.pack(spec.get("kind", "deck"))["version"]
        return rep

    @app.post("/preview")
    def post_preview(req: PreviewReq):
        spec, _ = _bind(_prep(req.spec, req.theme, req.seed, req.preset, req.story), req.bind_data)
        r = _run(engine.preview, _sized(spec), shots=req.shots, width=req.width, base_dir=ASSETS)
        rep = r["report"]
        rep["repair"] = skills.repair_notes(rep, spec=spec)
        return {"report": rep, "width": r["width"],
                "images": {str(i): "data:image/jpeg;base64," + base64.b64encode(b).decode() for i, b in r["images"].items()}}

    @app.post("/brand/extract")
    def brand_extract(req: BrandReq):
        from . import brand as BRAND
        try:
            data = base64.b64decode(req.pptx.split(",", 1)[-1], validate=False)
            with SLOTS:
                return BRAND.extract(data)
        except ValueError as e:
            raise HTTPException(422, {"error": "template", "errors": [str(e)]})

    @app.get("/")
    def root():
        return RedirectResponse("/studio")

    @app.get("/studio")
    def studio():
        return FileResponse(STUDIO / "index.html", media_type="text/html; charset=utf-8")

    @app.get("/studio/netie-bar.js", include_in_schema=False)
    def netie_bar():
        return FileResponse(STUDIO / "netie-bar" / "netie-bar.js", media_type="text/javascript; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @app.get("/studio/inter.woff2", include_in_schema=False)
    def letters():
        return FileResponse(STUDIO.parent / "assets" / "fonts" / "Inter-var.woff2", media_type="font/woff2", headers={"Cache-Control": "public, max-age=604800"})

    @app.get("/studio/suite.json")
    def suite():
        """The other Netie apps of this install, for the menu behind the tile at the top left. DECK_SUITE_FILE names the one list (contract:
        docs/SUITE.md of Netie Crew); suite_list.py lets clean apps through and nothing else, and asks on private networks only who answers.
        There is no sign-in here, so everybody who can open the page sees every app of that file: give it a file of its own when that is too much."""
        named = os.environ.get("DECK_SUITE_FILE", "").strip()
        apps = suite_list.read(named).apps if named else ()
        up = SUITE.look([a for a in apps if a.id != "deck"], here=next((a for a in apps if a.id == "deck"), None))
        return {"here": "deck", "apps": suite_list.public(apps, up, here="deck")}

    @app.get("/studio/samples")
    def samples():
        out = []
        for name, p in SAMPLES.items():
            d = json.loads(p.read_text(encoding="utf-8"))
            kind = "evidence" if d.get("sections") and not d.get("slides") and not d.get("body") else d.get("kind", "deck")
            out.append({"name": name, "kind": kind, "title": plain((d.get("meta") or {}).get("title", name)),
                        "slides": len(d.get("slides") or []), "pack": (d.get("style") or {}).get("pack")})
        return out

    @app.get("/studio/samples/{name}")
    def sample(name: str):
        if name not in SAMPLES:  # a fixed list: the name never becomes a path
            raise HTTPException(404, {"error": "sample", "errors": [f"no sample '{name}'"]})
        return json.loads(SAMPLES[name].read_text(encoding="utf-8"))

    @app.post("/best-of")
    def best(req: BestReq):
        if req.spec.get("kind", "deck") != "deck":
            raise HTTPException(422, {"error": "spec", "errors": ["best-of is for decks"]})
        spec, _ = _bind(req.spec, req.bind_data)
        chosen, picks = _run(engine.best_of, _sized(spec), k=req.k, base_dir=ASSETS)
        return {"spec": chosen, "picks": picks}

    @app.post("/render")
    def render(req: RenderReq):
        spec = _prep(req.spec, req.theme, req.seed, req.preset, req.story)
        kind = spec.get("kind", "deck")
        fmt = req.format.lower()
        if kind not in FORMATS or fmt not in FORMATS[kind]:
            raise HTTPException(422, {"error": "spec", "errors": [f"format '{fmt}' not available for a {kind}; use {FORMATS.get(kind)}"]})
        spec, data = _bind(spec, req.bind_data)
        _sized(spec)
        picks = None
        if req.best_of and kind == "deck":
            spec, picks = _run(engine.best_of, spec, k=req.best_of, base_dir=ASSETS)
        formats = FORMATS[kind][:4] if fmt == "zip" else (fmt,)
        r = _run(engine.render, spec, formats=formats, base_dir=ASSETS, strict=req.strict, data=data)
        files, rep = r["files"], r["report"]
        if picks:
            rep["best_of"] = picks
        headers = {"X-Deck-Score": str(rep.get("score", "")), "X-Deck-Fails": str(rep.get("fails", 0)),
                   "X-Deck-Warns": str(rep.get("warns", 0)),
                   "X-Deck-Fallbacks": str(len(rep.get("pptx_fallbacks") or rep.get("docx_notes") or []))}
        if fmt == "zip":
            bio = io.BytesIO()
            with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
                for k, v in files.items():
                    z.writestr(k, v)
            body = bio.getvalue()
        else:
            key = {"png": "contact.png"}.get(fmt) or next(k for k in files if k.endswith("." + fmt) and "/" not in k)
            body = files[key]
        headers["Content-Disposition"] = _disposition(spec, fmt)
        return Response(content=body, media_type=MIME[fmt], headers=headers)

    @app.exception_handler(HTTPException)
    def http_error(_req, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content=exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)})

    return app
