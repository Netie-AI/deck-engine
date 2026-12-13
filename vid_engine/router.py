"""Video Studio HTTP router: mounted at `/video/` and `/api/video/...` inside Deck Studio (and standalone).

Shares the Studio store (`~/.deck-studio/videos/`), job table and pool via `deck_engine.studio.harness`.
Supports conversational intake (`chat`), storyboard & draft build (`build`), sub-second timeline scrubbing
& theme/layer edits (`preview`), multi-aspect MP4 rendering (`render` for 16:9, 9:16, 4:5), and QC panel.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from deck_engine.studio import app as deck
from deck_engine.studio import build, harness, model

from . import VERSION, api as core_api, audio, compile as compile_mod, floor, intake, panel, presets, qc, render as render_mod, spec as spec_mod, work

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
STAGES = {
    "build": [("write", "Build storyboard and film spec"), ("render", "Render HyperFrames + FFmpeg + QC")],
    "render": [("render", "Render MP4 and run QC gate")],
    "panel": [("panel", "Creative & compliance panel review")],
}
_TAB = harness.StudioTabStore("videos", "video", STAGES, project_noun="video project", version_noun="video version")
_KNOWN_ERRORS = (model.ModelError, build.BuildError, spec_mod.SpecError, render_mod.QualityError, ValueError)

store = _TAB.root
_pdir = _TAB.pdir
_project = _TAB.project
_save = _TAB.save
_find = _TAB.find_version
_job = _TAB.job


def _launch(j: dict, fn, *a) -> dict:
    return _TAB.launch(j, fn, *a, known_errors=_KNOWN_ERRORS)


SAMPLES = [
    {
        "id": "northgate-refill",
        "title": "Northgate Pharmacy - 3-Minute Refill (S1 Twist, 24s)",
        "brief": "Create a 24s promo film for Northgate Pharmacy showing how morning repeat prescriptions are ready in 3 minutes.",
        "slots": {
            "brief": "Create a 24s promo film for Northgate Pharmacy showing how morning repeat prescriptions are ready in 3 minutes.",
            "audience": "Busy families and seniors ordering repeat prescriptions on mobile",
            "story": "S1",
            "style": "apple-reveal",
            "length": "24s (16:9)",
            "aspect": "16:9",
            "assets": "Phone chat (captions only) + live product stage + Kokoro Emma VO + Mixkit piano",
            "claims": [
                "Ready in 3 minutes",
                "Every refill checked by a pharmacist",
                "Real status on one screen",
                "Still waiting in the morning queue?",
            ],
        },
    },
    {
        "id": "harbor-dispatch",
        "title": "Harbor Freight Desk - Same-Day Dispatch (S6 Payoff, 9:16)",
        "brief": "Make a vertical social reel for Harbor Freight Desk showing live dispatch confirmation.",
        "slots": {
            "brief": "Make a vertical social reel for Harbor Freight Desk showing live dispatch confirmation.",
            "audience": "Operations leads on mobile social",
            "story": "S6",
            "style": "hero-rescue",
            "length": "20s (9:16)",
            "aspect": "9:16",
            "assets": "Laptop product stage + phone chat + Kokoro Adam VO + Mixkit clean pulse",
            "claims": [
                "Dispatched the same day",
                "Checked twice before loading",
                "Live dock status on mobile",
                "No lost pallets at gate two",
            ],
        },
    },
]


class ChatReq(BaseModel):
    message: str = ""
    answers: dict | None = None
    settle: bool = False
    lang: str | None = None


class BuildReq(BaseModel):
    slots: dict | None = None
    aspect: str | None = None
    style: str | None = None


class TimelinePreviewReq(BaseModel):
    spec: dict
    save: bool = True


class RerenderReq(BaseModel):
    spec: dict | None = None
    aspect: str | None = Field(None, description="16:9, 9:16 or 4:5")
    pack: str | None = None
    quality: str = "draft"


def _version_summary(pid: str, vid: str) -> dict:
    d = _pdir(pid) / "versions" / vid
    meta = deck._read(d / "meta.json", {}) or {}
    rep = deck._read(d / "report.json", {}) or {}
    sp = deck._read(d / "film.json", {}) or {}
    return {
        "id": vid,
        "project": pid,
        "created": meta.get("created"),
        "by": meta.get("by", "rules"),
        "aspect": (sp.get("meta") or {}).get("aspect", "16:9"),
        "duration_s": rep.get("duration_s") or sum(float(s.get("dur", 0)) for s in (sp.get("scenes") or [])),
        "ok": rep.get("ok", False),
        "score": rep.get("score", 0),
        "fails": rep.get("fails", 0),
        "warns": rep.get("warns", 0),
        "has_mp4": (d / "film.mp4").is_file(),
        "spec": sp,
        "report": rep,
        "panel": deck._read(d / "panel.json"),
    }


def _do_build(stage, pid: str, override_slots: dict | None, aspect: str | None, style_pack: str | None) -> dict:
    p = _project(pid)
    intake_state = p.get("intake") or intake.start_or_turn(settle=True)
    merged = {**(intake_state.get("slots") or {}), **(override_slots or {})}
    if aspect:
        merged["aspect"] = aspect
    if style_pack:
        merged["style"] = style_pack
    if not intake_state.get("ready"):
        intake_state = intake.start_or_turn(intake_state, answers=merged, settle=True)
    else:
        intake_state["slots"].update(merged)
        intake_state["normalised"] = intake.normalise_slots({**intake_state["slots"], "lang": intake_state.get("lang", "en")})
        intake_state["storyboard"] = floor.build_storyboard(intake_state["normalised"])

    vid = deck._new_id()
    vdir = _pdir(pid) / "versions" / vid
    with deck.RENDER:
        res = work.write(intake_state["normalised"], vdir, stage=stage, base_dir=Path(deck.ASSETS))

    deck._write(vdir / "meta.json", {
        "id": vid, "created": deck._now(), "by": res["by"], "rounds": res["rounds"],
    })
    p = _project(pid)
    p["intake"] = intake_state
    p["storyboard"] = res["storyboard"]
    p["title"] = (res["spec"].get("meta") or {}).get("title") or p.get("title") or "Untitled Film"
    p["versions"] = [vid] + [v for v in (p.get("versions") or []) if v != vid]
    _save(pid, p)
    return {"version": vid, "project": pid}


def _do_rerender(stage, pid: str, vid: str, next_spec: dict | None, aspect: str | None,
                 pack: str | None, quality: str) -> dict:
    _, old_dir = _find(vid)
    sp = copy_spec = json.loads(json.dumps(next_spec if isinstance(next_spec, dict) else deck._read(old_dir / "film.json")))
    new_vid = deck._new_id()
    vdir = _pdir(pid) / "versions" / new_vid
    stage("render", "running", f"rendering {aspect or (copy_spec.get('meta') or {}).get('aspect', '16:9')} MP4 + QC")
    with deck.RENDER:
        res = render_mod.render(
            sp, vdir, aspect=aspect, pack=pack, strict=False,
            quality=quality if quality in ("draft", "looks", "delivery") else "draft",
            base_dir=Path(deck.ASSETS),
        )
    deck._write(vdir / "meta.json", {"id": new_vid, "created": deck._now(), "by": "timeline-edit", "rounds": 0})
    p = _project(pid)
    p["versions"] = [new_vid] + [v for v in (p.get("versions") or []) if v != new_vid]
    _save(pid, p)
    stage("render", "done", f"score {res['report']['score']}, {res['report']['fails']} fail(s)")
    return {"version": new_vid, "project": pid}


def _do_panel(stage, pid: str, vid: str) -> dict:
    p = _project(pid)
    _, vdir = _find(vid)
    sp = deck._read(vdir / "film.json", {})
    rep = deck._read(vdir / "report.json", {})
    stage("panel", "running", "reviewing story, motion, audio and compliance")
    brief = ((p.get("intake") or {}).get("slots") or {}).get("brief") or ""
    res, _u = panel.review(sp, rep, brief=brief)
    deck._write(vdir / "panel.json", res)
    stage("panel", "done", f"{res['score']}/100 ({res['verdict']})")
    return res


router = APIRouter()


@router.get("/video")
def video_redirect():
    return RedirectResponse("/video/", status_code=307)


@router.get("/video/")
def video_page():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for f in ("vidstudio.css", "vidstudio.js"):
        fp = STATIC / f
        if fp.is_file():
            page = page.replace(f"/video/static/{f}", f"/video/static/{f}?v={int(fp.stat().st_mtime)}")
    return Response(page, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@router.get("/video/static/{name}")
def video_static(name: str):
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", name) or not (STATIC / name).is_file():
        raise HTTPException(404, {"error": "not found"})
    mime = "text/css; charset=utf-8" if name.endswith(".css") else "application/javascript; charset=utf-8"
    return Response((STATIC / name).read_bytes(), media_type=mime)


@router.get("/api/video/catalog")
def video_catalog():
    return {**core_api.catalog_payload(), "version": VERSION, "samples": SAMPLES}


@router.get("/api/video/projects")
def list_projects():
    root = store()
    if not root.is_dir():
        return {"projects": []}
    rows = []
    for f in root.glob("*/project.json"):
        p = deck._read(f)
        if p:
            rows.append({
                "id": p["id"],
                "title": p.get("title") or "Untitled Film",
                "updated": p.get("updated", 0),
                "versions": len(p.get("versions") or []),
            })
    rows.sort(key=lambda x: x["updated"], reverse=True)
    return {"projects": rows[:60]}


@router.post("/api/video/projects")
def create_project(sample: str | None = None):
    pid = deck._new_id()
    samp = next((s for s in SAMPLES if s["id"] == sample), None) if sample else None
    if samp:
        st = intake.start_or_turn(
            intake.ENGINE.new_state(initial=dict(samp["slots"])),
            message=samp["brief"],
            settle=True,
        )
        title = samp["title"]
    else:
        st = intake.ENGINE.new_state()
        title = "New Video"
    p = {
        "id": pid,
        "title": title,
        "created": deck._now(),
        "updated": deck._now(),
        "intake": st,
        "storyboard": st.get("storyboard"),
        "versions": [],
    }
    _save(pid, p)
    return p


@router.get("/api/video/projects/{pid}")
def get_project(pid: str):
    p = _project(pid)
    vids = [_version_summary(pid, v) for v in (p.get("versions") or [])[:12] if (_pdir(pid) / "versions" / v / "meta.json").is_file()]
    return {**p, "version_list": vids}


@router.delete("/api/video/projects/{pid}")
def delete_project(pid: str):
    d = _pdir(pid)
    shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}


@router.post("/api/video/projects/{pid}/chat")
def chat_intake(pid: str, req: ChatReq):
    p = _project(pid)
    st = p.get("intake") or intake.ENGINE.new_state(lang=req.lang or "en")
    if req.lang in ("zh", "en"):
        st["lang"] = req.lang
    st = intake.start_or_turn(st, message=req.message, answers=req.answers, settle=req.settle)
    p["intake"] = st
    if st.get("storyboard"):
        p["storyboard"] = st["storyboard"]
        p["title"] = st["storyboard"].get("brand_name") or p.get("title") or "New Video"
    elif req.message and p.get("title") in ("", "New Video"):
        p["title"] = req.message.strip()[:48]
    _save(pid, p)
    return {"intake": st, "storyboard": p.get("storyboard")}


@router.post("/api/video/projects/{pid}/build")
def build_video(pid: str, req: BuildReq):
    _pdir(pid)
    return _launch(_job("build", pid, "Build & render draft"), _do_build, pid, req.slots, req.aspect, req.style)


@router.get("/api/video/versions/{vid}")
def get_version(vid: str):
    pid, _ = _find(vid)
    return _version_summary(pid, vid)


@router.post("/api/video/versions/{vid}/preview")
def preview_timeline_edit(vid: str, req: TimelinePreviewReq):
    pid, vdir = _find(vid)
    errs = spec_mod.validate(req.spec)
    if errs:
        raise HTTPException(422, {"error": "spec", "errors": errs})
    norm = spec_mod.normalise(req.spec)
    with tempfile.TemporaryDirectory(prefix="vid-ui-prev-") as tmp_s:
        tmp = Path(tmp_s)
        vo_script = str((norm.get("vo") or {}).get("script") or "")
        total_d = max(1.0, sum(float(s.get("dur", 0)) for s in norm["scenes"]))
        words = (audio.estimate_span_words(vo_script, float((norm.get("vo") or {}).get("delay") or 0.25), max(0.6, total_d - 0.5))
                 if (norm.get("vo") or {}).get("enabled") and vo_script else [])
        comp = compile_mod.compile_composition(norm, tmp, vo_words=words, base_dir=Path(deck.ASSETS))
        static_rep = qc.review(spec=norm, base_dir=Path(deck.ASSETS), extra={
            "duration_s": comp["duration_s"], "width": comp["width"], "height": comp["height"],
            "aspect": norm["meta"]["aspect"], "note": "live timeline preview (render MP4 for full frame/audio QC)",
        })
        if req.save:
            deck._write(vdir / "film.json", norm)
            (vdir / "preview.html").write_text(comp["preview_html"], encoding="utf-8")
        return {
            "spec": norm,
            "preview_html": comp["preview_html"],
            "duration_s": comp["duration_s"],
            "width": comp["width"],
            "height": comp["height"],
            "report": static_rep,
        }


@router.post("/api/video/versions/{vid}/render")
def rerender_version(vid: str, req: RerenderReq):
    pid, _ = _find(vid)
    return _launch(_job("render", pid, f"Render {req.aspect or 'MP4'}"),
                   _do_rerender, pid, vid, req.spec, req.aspect, req.pack, req.quality)


@router.post("/api/video/versions/{vid}/panel")
def panel_version(vid: str):
    pid, _ = _find(vid)
    return _launch(_job("panel", pid, "Panel review"), _do_panel, pid, vid)


@router.get("/api/video/versions/{vid}/file/{name}")
def version_file(vid: str, name: str):
    _, vdir = _find(vid)
    allowed = {
        "film.mp4": "video/mp4",
        "poster.jpg": "image/jpeg",
        "contact.jpg": "image/jpeg",
        "preview.html": "text/html; charset=utf-8",
        "film.json": "application/json",
        "report.json": "application/json",
    }
    if name not in allowed or not (vdir / name).is_file():
        raise HTTPException(404, {"error": "no such file"})
    if name == "preview.html":
        return Response((vdir / name).read_bytes(), media_type=allowed[name], headers={"Cache-Control": "no-cache"})
    sp = deck._read(vdir / "film.json", {}) or {}
    slug = (sp.get("meta") or {}).get("slug") or "film"
    aspect = ((sp.get("meta") or {}).get("aspect") or "16-9").replace(":", "x")
    dl_name = f"{slug}-{aspect}.{name.rsplit('.', 1)[1]}" if name == "film.mp4" else name
    headers = {}
    if name in ("film.mp4", "film.json", "report.json"):
        headers["Content-Disposition"] = f"inline; filename=\"{dl_name}\"; filename*=UTF-8''{quote(dl_name)}"
    return FileResponse(vdir / name, media_type=allowed[name], headers=headers)
