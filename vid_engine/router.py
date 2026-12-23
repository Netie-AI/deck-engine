"""Video Studio HTTP router: mounted at `/video/` and `/api/video/...` inside Deck Studio (and standalone).

Supports:
- Conversational intake + Natural-Language edits in chat (`POST /api/video/projects/{pid}/chat`)
- Director Planner + real stock footage + beat-snapped build (`POST /api/video/projects/{pid}/build`)
- Storybook shot thumbnails (`GET /api/video/versions/{vid}/thumb/{shot}.jpg`), single-shot reorder /
  swap footage / rewrite / regenerate (`POST /api/video/versions/{vid}/shot`), and local clip upload
  (`POST /api/video/versions/{vid}/upload-clip`)
- 6-track timeline live preview (`POST /api/video/versions/{vid}/preview`) & multi-aspect render (`16:9`, `4:5`, `9:16`)
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from deck_engine.studio import app as deck
from deck_engine.studio import build, model

from . import VERSION, api as core_api, compile as compile_mod, floor, footage, intake, kit, nl_edit, panel, planner, plain, qc, render as render_mod, spec as spec_mod, tools, voices, work

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
STAGES = {
    "build": [("write", "Director plan, footage & shot list"), ("render", "Render HyperFrames + VO + SFX + QC")],
    "render": [("render", "Render MP4 and run QC gate")],
    "panel": [("panel", "Creative & compliance panel review")],
}
MAX_CLIP = 80_000_000
_TAB = kit.StudioTabStore("videos", "film", STAGES, project_noun="film", version_noun="film version")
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
        "id": "bunga-pagi-roasters",
        "title": "Bunga Pagi Roasters - Jalan Bunga (Warm 40s, SEA Craft)",
        "director": True,
        "brief": "Create a 40s warm SEA small-business story for Bunga Pagi Roasters on Jalan Bunga showing how closing-time orders sort themselves so morning belongs to the coffee roast.",
        "slots": {
            "brief": "Create a 40s warm SEA small-business story for Bunga Pagi Roasters on Jalan Bunga showing how closing-time orders sort themselves so morning belongs to the coffee roast.",
            "audience": "Southeast Asian small-business owners on mobile social",
            "story": "S1",
            "style": "heartwarming",
            "tone": "warm",
            "length": "40s (4:5)",
            "aspect": "4:5",
            "director": True,
            "assets": "Real stock footage + character voices + Mixkit multi-cue piano + SFX",
            "claims": [
                "Thirty bags before seven.",
                "Sorted at closing time.",
                "Craft stays in human hands.",
                "Do more. Hire less.",
            ],
        },
    },
    {
        "id": "shophouse-bakehouse",
        "title": "Mei's Shophouse Bakehouse (Heartwarming 38s, 16:9)",
        "director": True,
        "brief": "Make a 38s heartwarming dramatised story about Mei's shophouse bakery preparing forty morning pastry trays with a team of two.",
        "slots": {
            "brief": "Make a 38s heartwarming dramatised story about Mei's shophouse bakery preparing forty morning pastry trays with a team of two.",
            "audience": "Small-business founders and retail owners",
            "story": "S2",
            "style": "heartwarming",
            "tone": "heartwarming",
            "length": "38s (16:9)",
            "aspect": "16:9",
            "director": True,
            "assets": "Real bakery stock footage + Mei & Narrator voices + Mixkit piano + SFX",
            "claims": [
                "Forty trays before sunrise.",
                "Zero midnight spreadsheets.",
                "Craft stays in human hands.",
                "Do more. Hire less.",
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
    director: bool | None = None


class TimelinePreviewReq(BaseModel):
    spec: dict
    save: bool = True


class ShotActionReq(BaseModel):
    action: str = Field(..., description="reorder | swap_footage | regenerate | rewrite")
    shot_index: int
    to_index: int | None = None
    query: str | None = None
    candidate_id: str | None = None
    vo_line: str | None = None
    caption: str | None = None
    headline: str | None = None
    sfx_cue: str | None = None


class ScriptReq(BaseModel):
    """A film from the person's own lines (plain.py)."""
    brief: str = Field("", max_length=8000)
    aspect: str | None = Field(None, pattern="^(16:9|9:16|4:5)$")
    look: str = Field("light", max_length=40)
    music: str = Field("calm-ambient", max_length=40)
    voice: str = Field("silent", max_length=60)
    write: bool = False
    paid: bool = False                      # the person ticked "use a key that costs money" for this film


class RerenderReq(BaseModel):
    paid: bool = False
    spec: dict | None = None
    aspect: str | None = Field(None, description="16:9, 9:16 or 4:5")
    pack: str | None = None
    quality: str = "draft"


def _compile_preview_in_vdir(spec: dict, vdir: Path) -> tuple[dict, str, dict]:
    norm = spec_mod.normalise(spec)
    words = work.preview_words(norm)
    base = vdir if (vdir / "clips").is_dir() else Path(deck.ASSETS)
    comp = compile_mod.compile_composition(norm, vdir, vo_words=words, base_dir=base)
    static_rep = qc.review(spec=norm, base_dir=base, extra={
        "duration_s": comp["duration_s"], "width": comp["width"], "height": comp["height"],
        "aspect": norm["meta"]["aspect"], "note": "live preview updated (click Render MP4 for full audio/frame QC)",
    })
    deck._write(vdir / "film.json", norm)
    deck._write(vdir / "edited.json", static_rep)       # the MP4 in this folder is older than its film.json now
    return norm, comp["preview_html"], static_rep


def _version_summary(pid: str, vid: str) -> dict:
    d = _pdir(pid) / "versions" / vid
    meta = deck._read(d / "meta.json", {}) or {}
    edited = deck._read(d / "edited.json")
    rep = edited or deck._read(d / "report.json", {}) or {}
    sp = deck._read(d / "film.json", {}) or {}
    plan = deck._read(d / "plan.json")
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
        "edited": bool(edited),
        "has_mp4": (d / "film.mp4").is_file(),
        "has_director_md": (d / "director.md").is_file(),
        "has_edit_md": (d / "edit.md").is_file(),
        "spec": sp,
        "plan": plan,
        "report": rep,
        "panel": deck._read(d / "panel.json"),
    }


def _do_build(stage, pid: str, override_slots: dict | None, aspect: str | None,
              style_pack: str | None, use_director: bool | None) -> dict:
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

    tools.ff()
    vid = deck._new_id()
    vdir = _pdir(pid) / "versions" / vid
    director_flag = bool(use_director) if use_director is not None else bool(merged.get("director"))
    allow_net = (os.environ.get("VID_ENGINE_MUSIC") or "") != "synth"
    with deck.RENDER:
        res = work.write(
            {**intake_state["normalised"], "director": director_flag},
            vdir,
            stage=stage,
            base_dir=Path(deck.ASSETS),
            allow_music_fetch=allow_net,
            director=director_flag,
            history_path=store() / "_tone_history.json",
        )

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


def _get_tool(stage, key: str) -> None:
    """The first film of a computer waits for ffmpeg (31 MB). When it cannot be had the shots and the preview are still made."""
    if not tools.ffmpeg():
        from media_engine import getff
        try:
            getff.fetch(lambda got, of: stage(key, "running", f"getting the film tool, {got >> 20} of {of >> 20} MB"))
        except getff.GetError:
            pass


def _do_script(stage, pid: str, req: ScriptReq) -> dict:
    _get_tool(stage, "write")
    vid = deck._new_id()
    vdir = _pdir(pid) / "versions" / vid
    online = (os.environ.get("VID_ENGINE_MUSIC") or "") != "synth"
    with deck.RENDER:
        res = work.write_own(req.brief, vdir, stage=stage, aspect=req.aspect, look=req.look, music=req.music, voice=req.voice,
                             write_with_model=req.write, paid=req.paid, online=online)
    deck._write(vdir / "meta.json", {"id": vid, "created": deck._now(), "by": res["by"], "note": res["note"], "usage": res["usage"], "rounds": 0})
    p = _project(pid)
    p.update(title=res["title"][:80], script=req.model_dump(exclude={"paid"}), versions=[vid] + (p.get("versions") or []))
    st = p.get("intake") or intake.ENGINE.new_state(lang=res["spec"]["meta"]["lang"])
    if res["note"]:
        st.setdefault("messages", []).append({"role": "assistant", "text": res["note"], "questions": []})
    p["intake"] = st
    _save(pid, p)
    return {"version": vid, "project": pid}


def _do_rerender(stage, pid: str, vid: str, next_spec: dict | None, aspect: str | None,
                 pack: str | None, quality: str, paid: bool = False) -> dict:
    _get_tool(stage, "render")
    tools.ff()                              # no ffmpeg: say so before anything is copied
    _, old_dir = _find(vid)
    sp = json.loads(json.dumps(next_spec if isinstance(next_spec, dict) else deck._read(old_dir / "film.json")))
    new_vid = deck._new_id()
    vdir = _pdir(pid) / "versions" / new_vid
    vdir.mkdir(parents=True, exist_ok=True)
    # Carry forward clips, thumbs, plan.json and director.md from parent version
    for sub in ("clips", "thumbs"):
        if (old_dir / sub).is_dir():
            shutil.copytree(old_dir / sub, vdir / sub, dirs_exist_ok=True)
    for doc_name in ("plan.json", "director.md"):
        if (old_dir / doc_name).is_file():
            shutil.copy2(old_dir / doc_name, vdir / doc_name)

    base = vdir if (vdir / "clips").is_dir() else Path(deck.ASSETS)
    allow_net = (os.environ.get("VID_ENGINE_MUSIC") or "") != "synth"
    stage("render", "running", f"rendering {aspect or (sp.get('meta') or {}).get('aspect', '16:9')} MP4 + QC")
    with deck.RENDER, voices.allow_paid(paid), render_mod.telling(stage):
        res = render_mod.render(
            sp, vdir, aspect=aspect, pack=pack, strict=False,
            quality=quality if quality in ("draft", "looks", "delivery") else "draft",
            base_dir=base, allow_music_fetch=allow_net,
        )
    if ((sp.get("meta") or {}).get("own_words")):
        work.thumbs(res["spec"], vdir)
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
        st["slots"]["director"] = bool(samp.get("director", True))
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
def chat_intake_or_nl_edit(pid: str, req: ChatReq):
    """Handles conversational intake before build, AND natural-language `film.json` edits once a film exists."""
    p = _project(pid)
    st = p.get("intake") or intake.ENGINE.new_state(lang=req.lang or "en")
    if req.lang in ("zh", "en"):
        st["lang"] = req.lang

    # When a rendered version exists and user types an edit command in chat, patch `film.json` directly!
    versions = p.get("versions") or []
    msg = (req.message or "").strip()
    if versions and msg and not req.answers and not req.settle:
        vid = versions[0]
        vdir = _pdir(pid) / "versions" / vid
        cur_spec = deck._read(vdir / "film.json")
        if isinstance(cur_spec, dict) and cur_spec.get("scenes"):
            allow_net = (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() != "offline"
            patched, summary = nl_edit.apply_instruction(cur_spec, msg, work_dir=vdir, allow_network=allow_net)
            norm, prev_html, rep = _compile_preview_in_vdir(patched, vdir)
            st.setdefault("messages", []).append({"role": "user", "text": msg})
            st["messages"].append({"role": "assistant", "text": f"Patched film.json: {summary}", "questions": []})
            p["intake"] = st
            _save(pid, p)
            return {
                "intake": st,
                "storyboard": norm.get("storyboard") or p.get("storyboard"),
                "patched_version": vid,
                "spec": norm,
                "preview_html": prev_html,
                "report": rep,
                "edit_summary": summary,
            }

    st = intake.start_or_turn(st, message=req.message, answers=req.answers, settle=req.settle)
    p["intake"] = st
    if st.get("storyboard"):
        p["storyboard"] = st["storyboard"]
        p["title"] = st["storyboard"].get("brand_name") or p.get("title") or "New Video"
    elif msg and p.get("title") in ("", "New Video"):
        p["title"] = msg[:48]
    _save(pid, p)
    return {"intake": st, "storyboard": p.get("storyboard")}


@router.get("/api/video/info")
def film_info():
    """What this computer can do, for the page: each part that is missing, and what works without it."""
    return {"version": VERSION, "can": tools.missing(), "voices": voices.state()["voices"], "model": bool(model.available()),
            "looks": list(plain.LOOKS), "music": list(plain.MUSIC)}


@router.post("/api/video/script/check")
def script_check(req: ScriptReq):
    """The shots a brief gives, before anything is made."""
    try:
        got = plain.read(req.brief)
        sp = plain.build(got, aspect=req.aspect, look=req.look)
    except plain.PlainError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "shots": got["shots"], "aspect": sp["meta"]["aspect"], "seconds": round(sum(s["dur"] for s in sp["scenes"]))}


@router.post("/api/video/projects/{pid}/script")
def make_from_script(pid: str, req: ScriptReq):
    _pdir(pid)
    try:
        plain.build(plain.read(req.brief), aspect=req.aspect, look=req.look)
    except plain.PlainError as e:
        raise HTTPException(422, {"error": str(e)}) from None
    return _launch(_job("build", pid, plain.read(req.brief)["title"][:40]), _do_script, pid, req)


@router.post("/api/video/projects/{pid}/build")
def build_video(pid: str, req: BuildReq):
    _pdir(pid)
    return _launch(_job("build", pid, "Plan & render film"), _do_build, pid, req.slots, req.aspect, req.style, req.director)


@router.get("/api/video/versions/{vid}")
def get_version(vid: str):
    pid, _ = _find(vid)
    return _version_summary(pid, vid)


@router.post("/api/video/versions/{vid}/preview")
def preview_timeline_edit(vid: str, req: TimelinePreviewReq):
    _, vdir = _find(vid)
    errs = spec_mod.validate(req.spec)
    if errs:
        raise HTTPException(422, {"error": "spec", "errors": errs})
    norm, prev_html, static_rep = _compile_preview_in_vdir(req.spec, vdir)
    return {
        "spec": norm,
        "preview_html": prev_html,
        "duration_s": static_rep["duration_s"],
        "width": static_rep["width"],
        "height": static_rep["height"],
        "report": static_rep,
    }


@router.post("/api/video/versions/{vid}/shot")
def edit_single_shot(vid: str, req: ShotActionReq):
    """Storybook single-shot actions: reorder, swap footage, rewrite VO/caption/SFX, or regenerate one shot."""
    _, vdir = _find(vid)
    cur_spec = deck._read(vdir / "film.json")
    if not isinstance(cur_spec, dict):
        raise HTTPException(404, {"error": "no film.json in version"})
    allow_net = (os.environ.get("VID_ENGINE_FOOTAGE") or "").lower() != "offline"

    own = bool((cur_spec.get("meta") or {}).get("own_words"))
    keep = plain.tidy if own else planner.clean_line
    if req.action in ("swap_footage", "regenerate"):
        _need_ffmpeg()
    if req.action == "reorder" and req.to_index is not None:
        patched, summary = nl_edit.reorder_shot(cur_spec, req.shot_index, req.to_index)
    elif req.action == "swap_footage":
        patched, summary = nl_edit.swap_shot_footage(
            cur_spec, req.shot_index, vdir, query=req.query, candidate_id=req.candidate_id, allow_network=allow_net,
        )
    elif req.action == "regenerate":
        patched, summary = nl_edit.regenerate_single_shot(
            cur_spec, req.shot_index, vdir, new_vo_line=req.vo_line, new_query=req.query, allow_network=allow_net,
        )
    elif req.action == "rewrite":
        patched = spec_mod.normalise(cur_spec)
        if 0 <= req.shot_index < len(patched["scenes"]):
            sc = patched["scenes"][req.shot_index]
            if req.vo_line is not None:
                cl = keep(req.vo_line)
                sc["vo_line"] = cl
                if cl and cl not in patched["onscreen_copy"]:
                    patched["onscreen_copy"].append(cl)
                patched["vo"]["script"] = " ".join(s.get("vo_line", "") for s in patched["scenes"] if s.get("vo_line")).strip()
                if patched["vo"]["script"] and patched["vo"]["script"] not in patched["onscreen_copy"]:
                    patched["onscreen_copy"].append(patched["vo"]["script"])
            if req.caption is not None:
                cc = keep(req.caption)
                sc["caption"] = cc
                if cc and cc not in patched["onscreen_copy"]:
                    patched["onscreen_copy"].append(cc)
            if req.headline is not None:
                hl = keep(req.headline)
                if own and sc.get("vo_line") == sc.get("headline"):         # the same words on screen and read out stay the same
                    sc["vo_line"] = hl
                sc["headline"] = hl
                if hl and hl not in patched["onscreen_copy"]:
                    patched["onscreen_copy"].append(hl)
            if own:
                sc["no_caption"] = not sc.get("vo_line") or sc.get("vo_line") == sc.get("headline")
                patched["captions"]["enabled"] = any(not s.get("no_caption") for s in patched["scenes"])
                said = " ".join(s["vo_line"] for s in patched["scenes"] if s.get("vo_line"))
                patched["vo"]["script"] = said
                if said and said not in patched["onscreen_copy"]:
                    patched["onscreen_copy"].append(said)
            if req.sfx_cue is not None:
                sid = sc["id"]
                ev = next((x for x in patched.get("sfx") or [] if x.get("shot") == sid), None)
                if ev:
                    ev["cue"] = req.sfx_cue
            summary = f"Updated shot #{req.shot_index + 1} lines/cues."
        else:
            summary = "Invalid shot index."
    else:
        raise HTTPException(422, {"error": f"unknown shot action {req.action!r}"})

    norm, prev_html, static_rep = _compile_preview_in_vdir(patched, vdir)
    return {"spec": norm, "preview_html": prev_html, "report": static_rep, "summary": summary}


@router.post("/api/video/versions/{vid}/upload-clip")
async def upload_shot_clip(vid: str, shot_index: int, request: Request, filename: str = "upload.mp4"):
    _, vdir = _find(vid)
    cur_spec = deck._read(vdir / "film.json")
    if not isinstance(cur_spec, dict) or not (0 <= shot_index < len(cur_spec.get("scenes") or [])):
        raise HTTPException(422, {"error": "invalid version or shot_index"})
    ext = Path(filename).suffix.lower()
    if ext not in {".mp4", ".mov", ".webm"}:
        raise HTTPException(422, {"error": "clip must be .mp4, .mov or .webm"})
    _need_ffmpeg()
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > MAX_CLIP:
            raise HTTPException(413, {"error": "the clip is over 80 MB: cut it shorter first"})
    if not tools.real_video(bytes(raw[:16])):
        raise HTTPException(422, {"error": "this file is not a video, whatever its name says"})
    tmp_in = vdir / f"_raw_{shot_index}{ext}"
    tmp_in.write_bytes(raw)
    try:
        return _put_clip(vdir, cur_spec, shot_index, tmp_in, f"Uploaded clip ({Path(filename).name[:80]})", "client-provided")
    finally:
        tmp_in.unlink(missing_ok=True)


def _need_ffmpeg() -> None:
    if not tools.ffmpeg():
        from media_engine import getff
        if getff.job(deck):                         # it is on its way: about a minute, shown at the bottom left
            raise HTTPException(409, {"error": "The film tool (ffmpeg, 31 MB) is being fetched. Try again in a minute"})
        raise HTTPException(422, {"error": tools.NO_FFMPEG})


@router.get("/api/video/media-clips")
def media_clips():
    """Clips made in the Media tab, to put behind a shot."""
    from media_engine import work as media
    out = []
    for it in media.items(deck.STORE):
        for v in reversed(it.get("versions") or []):
            f = next((x for x in v.get("files") or [] if str(x).startswith("clean") and str(x).endswith(".mp4")), None)
            if v.get("kind") == "clip" and f:
                out.append({"id": it["id"], "v": v["v"], "title": it.get("title") or it["id"]})
                break
    return {"clips": out[:40]}


class MediaClip(BaseModel):
    shot_index: int = Field(ge=0, le=60)
    item: str = Field(pattern="^[a-z0-9]{12}$")
    v: int = Field(ge=1)


@router.post("/api/video/versions/{vid}/use-clip")
def use_media_clip(vid: str, req: MediaClip):
    from media_engine import work as media
    _, vdir = _find(vid)
    cur_spec = deck._read(vdir / "film.json")
    if not isinstance(cur_spec, dict) or req.shot_index >= len(cur_spec.get("scenes") or []):
        raise HTTPException(422, {"error": "no such shot"})
    _need_ffmpeg()
    try:
        it = media.load(deck.STORE, req.item)
    except media.MediaError as e:
        raise HTTPException(404, {"error": str(e)}) from None
    ver = next((x for x in it.get("versions") or [] if x.get("v") == req.v and x.get("kind") == "clip"), None)
    name = next((x for x in (ver or {}).get("files") or [] if str(x).startswith("clean")), None)
    src = tools.inside(media.folder(deck.STORE, req.item), f"{ver['folder']}/{name}") if ver and name else None
    if not src:
        raise HTTPException(404, {"error": "that clip is not there any more"})
    return _put_clip(vdir, cur_spec, req.shot_index, src, f"Clip made in the Media tab: {it.get('title') or req.item}"[:120], "own")


def _put_clip(vdir: Path, cur_spec: dict, shot_index: int, src: Path, credit: str, licence: str) -> dict:
    sc = cur_spec["scenes"][shot_index]
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(sc.get("id") or ""))[:40] or f"SH{shot_index + 1:02d}"
    reg = footage.register_local_clip(src, vdir, sid, credit=credit)
    aid = f"clip_{sid.lower()}"
    assets = [a for a in (cur_spec.get("assets") or []) if a.get("id") != aid]
    assets.append({
        "id": aid, "kind": "video", "src": reg["rel_path"], "licence": licence,
        "provider": "local", "credit": reg["credit"], "thumb": reg["thumb_rel"], "score": 100.0,
    })
    cur_spec["assets"] = assets
    sc["asset"] = aid
    norm, prev_html, static_rep = _compile_preview_in_vdir(cur_spec, vdir)
    return {"spec": norm, "preview_html": prev_html, "report": static_rep, "summary": f"{credit} is behind shot {sid}."}


@router.get("/api/video/versions/{vid}/thumb/{name}")
def shot_thumbnail(vid: str, name: str):
    _, vdir = _find(vid)
    safe = re.sub(r"[^A-Za-z0-9_.\-]", "", name)
    fp = vdir / "thumbs" / safe
    if fp.is_file():
        return FileResponse(fp, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})
    if (vdir / "poster.jpg").is_file():
        return FileResponse(vdir / "poster.jpg", media_type="image/jpeg")
    raise HTTPException(404, {"error": "no thumbnail"})


@router.post("/api/video/versions/{vid}/render")
def rerender_version(vid: str, req: RerenderReq):
    pid, _ = _find(vid)
    return _launch(_job("render", pid, f"Render {req.aspect or 'MP4'}"),
                   _do_rerender, pid, vid, req.spec, req.aspect, req.pack, req.quality, req.paid)


@router.post("/api/video/versions/{vid}/panel")
def panel_version(vid: str):
    pid, _ = _find(vid)
    return _launch(_job("panel", pid, "Panel review"), _do_panel, pid, vid)


@router.get("/api/video/versions/{vid}/file/{name}")
def version_file(vid: str, name: str, request: Request):
    _, vdir = _find(vid)
    allowed = {
        "film.mp4": "video/mp4",
        "poster.jpg": "image/jpeg",
        "contact.jpg": "image/jpeg",
        "preview.html": "text/html; charset=utf-8",
        "film.json": "application/json",
        "plan.json": "application/json",
        "director.md": "text/markdown; charset=utf-8",
        "edit.md": "text/markdown; charset=utf-8",
        "report.json": "application/json",
    }
    if name not in allowed or not (vdir / name).is_file():
        raise HTTPException(404, {"error": "no such file"})
    if name == "preview.html":
        # words of a brief, laid out by a model or a person: it runs in its own box, with no access to the studio and no network
        here = f"{request.url.scheme}://{request.url.netloc}"       # a sandboxed page has no 'self'
        return Response((vdir / name).read_bytes(), media_type=allowed[name], headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", "Content-Security-Policy":
                        f"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src {here} data:; media-src {here}; font-src data:; frame-ancestors 'self'"})
    sp = deck._read(vdir / "film.json", {}) or {}
    slug = (sp.get("meta") or {}).get("slug") or "film"
    aspect = ((sp.get("meta") or {}).get("aspect") or "16-9").replace(":", "x")
    dl_name = f"{slug}-{aspect}.{name.rsplit('.', 1)[1]}" if name == "film.mp4" else name
    headers = {}
    if name in ("film.mp4", "film.json", "plan.json", "director.md", "edit.md", "report.json"):
        headers["Content-Disposition"] = f"inline; filename=\"{dl_name}\"; filename*=UTF-8''{quote(dl_name)}"
    return FileResponse(vdir / name, media_type=allowed[name], headers=headers)


@router.get("/api/video/versions/{vid}/file/composition/assets/{name}")
def preview_asset(vid: str, name: str):
    """The clips and pictures the live preview shows."""
    _, vdir = _find(vid)
    kinds = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    f = tools.inside(vdir / "composition" / "assets", name) if re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", name) else None
    if not f or f.suffix.lower() not in kinds:
        raise HTTPException(404, {"error": "no such file"})
    return FileResponse(f, media_type=kinds[f.suffix.lower()], headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})
