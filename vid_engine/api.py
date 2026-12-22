"""Standalone HTTP API for `vid_engine` (Law 3: holds no keys and calls no LLM).

    GET  /health
    GET  /catalog            packs, 剧情 structures, motion presets, transitions, captions, export presets, voices, music
    POST /compose            {intake} -> {storyboard, spec} (rules floor, no model)
    POST /check              {spec} -> governance report + repair lines
    POST /preview            {spec} -> {preview_html, report, duration_s, width, height}
    POST /render             {spec, aspect?, pack?, strict?} -> MP4 file (or 422 governance report when strict)
"""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import VERSION, audio, compile as compile_mod, floor, nl_edit, planner, presets, qc, render as render_mod, sfx as sfx_mod, spec as spec_mod, structures, style as style_mod
from .motion import catalog as motion_catalog

SLOTS = threading.BoundedSemaphore(int(os.environ.get("VID_ENGINE_WORKERS", "2")))
ASSETS = Path(os.environ.get("VID_ENGINE_ASSETS") or (Path(__file__).resolve().parents[1] / "assets"))


def catalog_payload() -> dict:
    return {
        "packs": style_mod.list_packs(),
        "tones": [
            {"id": k, "label": v["label"], "pack": v["pack"], "default_structure": v["default_structure"]}
            for k, v in planner.TONES.items()
        ],
        "arcs": list(structures.ARCS.values()),
        "structures": [structures.STRUCTURES[k] for k in structures.ORDER],
        "motion_presets": list(presets.MOTION_PRESETS.values()),
        "transitions": list(presets.TRANSITION_PRESETS.values()),
        "caption_styles": list(presets.CAPTION_STYLES.values()),
        "scene_templates": list(presets.SCENE_TEMPLATES.values()),
        "export_presets": list(presets.EXPORT_PRESETS.values()),
        "fonts": list(presets.SAFE_FONTS),
        "voices": list(audio.KOKORO_VOICES.values()),
        "tts_providers": audio.available_tts_providers(),
        "music_tracks": list(audio.MIXKIT_TRACKS.values()),
        "sfx_cues": list(sfx_mod.SFX_LIBRARY.values()),
        "slogan": planner.SLOGAN,
        "motion_primitives": motion_catalog()["primitives"],
        "motion_backends": motion_catalog()["backends"],
        "recipes": motion_catalog()["recipes"],
    }


class ComposeReq(BaseModel):
    intake: dict


class SpecReq(BaseModel):
    spec: dict


class RenderReq(BaseModel):
    spec: dict
    aspect: str | None = Field(None, description="16:9, 9:16 or 4:5")
    pack: str | None = None
    strict: bool = False


def create_app() -> FastAPI:
    app = FastAPI(title="vid-engine", version=VERSION,
                  description="Film spec JSON in, governed MP4 out (HyperFrames + FFmpeg + Kokoro + Mixkit).")

    @app.get("/health")
    def health():
        return {"ok": True, "version": VERSION}

    @app.get("/catalog")
    def catalog():
        return catalog_payload()

    @app.post("/compose")
    def compose(req: ComposeReq):
        sb = floor.build_storyboard(req.intake)
        sp = floor.build_spec({**req.intake, "storyboard": sb})
        return {"storyboard": sb, "spec": sp}

    @app.post("/check")
    def check(req: SpecReq):
        return qc.review(spec=req.spec, base_dir=ASSETS)

    @app.post("/preview")
    def preview(req: SpecReq):
        errs = spec_mod.validate(req.spec)
        if errs:
            raise HTTPException(422, {"error": "spec", "errors": errs})
        norm = spec_mod.normalise(req.spec)
        with tempfile.TemporaryDirectory(prefix="vid-prev-") as tmp_s:
            tmp = Path(tmp_s)
            vo = {"words": audio.estimate_span_words(
                str((norm.get("vo") or {}).get("script") or ""),
                float((norm.get("vo") or {}).get("delay") or 0.25),
                max(0.8, sum(float(s.get("dur", 0)) for s in norm["scenes"]) - 0.5),
            )} if (norm.get("vo") or {}).get("enabled") else {"words": []}
            comp = compile_mod.compile_composition(norm, tmp, vo_words=vo["words"], base_dir=ASSETS)
            rep = qc.review(spec=norm, base_dir=ASSETS)
            return {
                "preview_html": comp["preview_html"],
                "duration_s": comp["duration_s"],
                "width": comp["width"],
                "height": comp["height"],
                "fps": comp["fps"],
                "vo_words": vo["words"],
                "report": rep,
            }

    @app.post("/render")
    def render_ep(req: RenderReq):
        with SLOTS:
            tmp = Path(tempfile.mkdtemp(prefix="vid-http-"))
            try:
                res = render_mod.render(
                    req.spec, tmp, aspect=req.aspect, pack=req.pack,
                    strict=req.strict, base_dir=ASSETS,
                )
            except spec_mod.SpecError as e:
                raise HTTPException(422, {"error": "spec", "errors": e.errors}) from None
            except render_mod.QualityError as e:
                raise HTTPException(422, {"error": "governance", "report": e.report}) from None
            rep = res["report"]
            data = res["video"].read_bytes()
            slug = (res["spec"].get("meta") or {}).get("slug") or "film"
            headers = {
                "X-Video-Score": str(rep["score"]),
                "X-Video-Fails": str(rep["fails"]),
                "X-Video-Warns": str(rep["warns"]),
                "Content-Disposition": f"attachment; filename=\"{slug}.mp4\"; filename*=UTF-8''{quote(slug + '.mp4')}",
            }
            return Response(content=data, media_type="video/mp4", headers=headers)

    @app.exception_handler(HTTPException)
    def http_err(_req, exc: HTTPException):
        body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=body)

    return app
