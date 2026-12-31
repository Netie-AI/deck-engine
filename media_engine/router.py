"""Media Studio over HTTP: a FastAPI router the Deck Studio app mounts (deck_engine/studio/app.py).

    GET  /media/                    the page (static/index.html, media.css, media.js)
    /api/media/...                  items, posters, pictures, clips, voice lines, the live preview, the agent tools

Items live in the studio store under media/<id>/: item.json, pictures/, v1/, v2/ ... One pool of its own: a clip can wait
ten minutes at the plaza and must not hold up a deck. Jobs are read back through the studio's GET /api/jobs/{id}.
"""
from __future__ import annotations

import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse, Response
from PIL import Image
from pydantic import BaseModel, Field

from deck_engine.studio import app as deck
from deck_engine.studio import model, pace

from . import VERSION, film, getff, plan, plaza, poster, prompts, refer, tools, work

STATIC = Path(__file__).resolve().parent / "static"
POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="media")
STAGES = {
    "poster": [("plan", "Read the brief"), ("picture", "Find or make the picture"), ("type", "Set the words, judge, build the files")],
    "picture": [("picture", "Make the pictures and judge them")],
    "motion": [("film", "Film the poster")],
    "clip": [("film", "Make the clip"), ("type", "Set the words and judge")],
    "words": [("type", "Set the words and judge")],
    "voice": [("voice", "Read the lines")],
}
FILE = re.compile(r"^[A-Za-z0-9_-]{1,60}(?:-\d+)?\.(png|jpg|pdf|pptx|mp4|srt|wav|webp)$")
MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "pdf": "application/pdf", "mp4": "video/mp4", "srt": "text/plain; charset=utf-8", "wav": "audio/wav",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
router = APIRouter()


def store() -> Path:
    return deck.STORE       # read at call time: the tests point the store elsewhere


def _err(e: Exception, code: int = 422):
    raise HTTPException(code, {"error": str(e)}) from None


def _item(iid: str) -> dict:
    try:
        return work.load(store(), iid)
    except work.MediaError as e:
        _err(e, 404)


def launch(kind: str, iid: str, label: str, fn, *a, render: bool = True, **kw) -> dict:
    j = {"id": deck._new_id(), "kind": kind, "engine": "media", "project": iid, "label": label, "status": "running", "created": deck._now(), "result": None, "error": None,
         "stages": [{"key": k, "label": t, "state": "pending", "detail": "", "ms": None} for k, t in STAGES[kind]]}
    with deck.LOCK:
        deck.JOBS[j["id"]] = j
        for x in sorted(deck.JOBS.values(), key=lambda x: x["created"])[:-200]:
            deck.JOBS.pop(x["id"], None)
    stage = deck._stager(j)

    def run():
        s = store()
        try:
            j["result"] = fn(s, iid, *a, stage=stage, **kw)
            j["status"] = "done"
        except (work.MediaError, plan.PlanError, plaza.PlazaError, film.FilmError, model.ModelError) as e:
            _failed(s, str(e))
        except Exception as e:                  # the trace goes to the console, not to the browser
            traceback.print_exc()
            _failed(s, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")

    def _failed(s, msg):
        deck._fail(j, stage, msg)
        try:
            it = work.load(s, iid)
            it["status"], it["error"] = "error", msg
            work.say(s, it, msg, "error")
        except work.MediaError:
            pass
    POOL.submit(pace.heard(j, run))
    return {"job": j["id"], "item": iid}


def _busy(it: dict) -> None:
    if any(j["status"] == "running" and j.get("engine") == "media" and j["project"] == it["id"] for j in list(deck.JOBS.values())):
        raise HTTPException(409, {"error": "this one is still being worked on"})


# ---------------------------------------------------------------- page

@router.get("/media")
def media_redirect():
    return RedirectResponse("/media/")


@router.get("/media/")
def media_page():
    return Response((STATIC / "index.html").read_text(encoding="utf-8"), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@router.get("/media/static/{name}")
def media_static(name: str):
    if name == "fit.js":
        return Response(poster.fit_script(), media_type="text/javascript; charset=utf-8", headers={"Cache-Control": "no-cache"})
    if name == "guide.pdf" and (STATIC / name).is_file():
        return FileResponse(STATIC / name, media_type="application/pdf", headers={"Cache-Control": "no-cache"})
    if name not in ("media.css", "media.js"):
        raise HTTPException(404, {"error": "not found"})
    return FileResponse(STATIC / name, media_type="text/css" if name.endswith("css") else "text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/api/media/info")
def info():
    from intake import ocr
    eng, note = ocr.engine() if "engine" in ocr._ENGINE else (True, "not loaded yet")
    return {"version": VERSION, "model": model.info(deck._settings()), "plaza": plaza.ready(), "prices": plaza.prices(),
            "sizes": plan.SIZES, "layouts": plan.LAYOUTS, "palettes": plan.PALETTES, "uses": {k: {"layouts": v[1], "palette": v[2]} for k, v in plan.USES.items()},
            "styles": list(prompts.STYLES), "video_sizes": plaza.VIDEO_SIZES, "voices": plaza.VOICES, "ffmpeg": bool(film.ffmpeg()), "ffmpeg_state": getff.STATE,
            "reader": {"on": bool(eng), "note": note}, "memory": work.memory(store()), "store": str(work.root(store()))}


@router.post("/api/media/ffmpeg")
def get_ffmpeg():
    """Fetch ffmpeg now (it also comes by itself after DeckStudio.exe opens)."""
    j = getff.job(deck)
    return {"job": j["id"] if j else None, "ffmpeg": bool(film.ffmpeg())}


# ---------------------------------------------------------------- live, nothing saved

class Brief(BaseModel):
    brief: str = Field("", max_length=6000)
    want: dict | None = None


class Html(BaseModel):
    spec: dict
    item: str | None = None
    picture: str | None = None


class Scene(BaseModel):
    scene: str = Field("", max_length=2000)
    kind: str = Field("image", pattern="^(image|video)$")
    seconds: float = Field(5, ge=1, le=15)
    use: str | None = None


class Cost(BaseModel):
    kind: str = Field(..., pattern="^(image|video|voice)$")
    units: float = Field(1, ge=0, le=60)


@router.post("/api/media/read")
def read_brief(x: Brief):
    try:
        mem = work.memory(store()).get(plan.use_of(x.brief)) or {}
        want = {**{k: v for k, v in mem.items() if v}, **{k: v for k, v in (x.want or {}).items() if v}}
        s = plan.by_rules(x.brief, want)
        return {"spec": s, "remembered": {k: v for k, v in mem.items() if v and k not in (x.want or {})}, "lint": prompts.lint(s["scene"])}
    except plan.PlanError as e:
        _err(e)


@router.post("/api/media/plan")
def plan_brief(x: Brief):
    """The model words the poster; the person sees it in the fields before anything is made."""
    try:
        s, usage = plan.by_model(x.brief, {k: v for k, v in (x.want or {}).items() if v}, store=store())
        return {"spec": s, "by": usage.get("model"), "note": usage.get("fallback") or ""}
    except (plan.PlanError, model.ModelError) as e:
        _err(e)


@router.post("/api/media/html")
def live_html(x: Html):
    try:
        spec, look, src, logo = plan.clean(x.spec), {}, None, None
        if x.item:
            it = _item(x.item)
            pid = x.picture or it.get("picked")
            p, row = work.picture_path(store(), it, pid)
            if p:
                look, src = work.look_of(spec, row), f"/api/media/items/{x.item}/pictures/{p.name}"
            if it.get("logo"):
                logo = f"/api/media/items/{x.item}/logo"
        return Response(poster.html(spec, src, logo, look), media_type="text/html; charset=utf-8")
    except plan.PlanError as e:
        _err(e)


@router.post("/api/media/reference")
async def reference(request: Request):
    """The look of a finished poster (size, layout, colours). Its words and picture are not kept and not returned."""
    blob = await request.body()
    if len(blob) > 40 * 1024 * 1024:
        raise HTTPException(413, {"error": "the file is over 40 MB"})
    try:
        return await run_in_threadpool(refer.look, blob)
    except plan.PlanError as e:
        _err(e)
    except (OSError, ValueError, Image.DecompressionBombError):
        _err(ValueError("this file is not a picture: send PNG, JPG or WebP"))


@router.post("/api/media/lint")
def lint(x: Scene):
    return prompts.lint(x.scene, x.kind, x.seconds)


SCENE = {"image": "Write one concrete photograph for this wish, 40 to 90 words, in the language of the wish: who or what, where, which side the light comes from, framing and lens, one material. "
                  "People act naturally and do not look at the camera. No words, signs, logos or screens with content in it, no named person or brand, no quality words. Reply with the description only.",
         "video": "Write one clip of SECONDS seconds for this wish, 40 to 100 words, in the language of the wish: who or what and where, then what happens in order in STEPS step(s), one camera move, and what is heard. "
                  "No shot numbers, no words or logos in the picture, no named person or brand, no quality words. Reply with the description only."}


@router.post("/api/media/scene")
def write_scene(x: Scene):
    if not model.available():
        return {"scene": prompts.lint(x.scene, x.kind, x.seconds)["suggestion"] or x.scene, "by": "rules"}
    sys = SCENE[x.kind].replace("SECONDS", f"{x.seconds:g}").replace("STEPS", str(prompts.beats(x.seconds)))
    try:
        text, usage = model.ask(sys, x.scene, max_tokens=2000)
    except model.ModelError as e:
        _err(e, 502)
    s = re.sub(r"\s+", " ", text).strip().strip('"')[:900]
    return {"scene": prompts.tidy(s)[0], "by": usage.get("model")}


@router.post("/api/media/estimate")
def estimate(x: Cost):
    return plaza.estimate(x.kind, x.units)


# ---------------------------------------------------------------- items

@router.get("/api/media/items")
def list_items():
    out = []
    for it in work.items(store()):
        v = it["versions"][-1] if it["versions"] else None
        pic = next((p for p in it["pictures"] if p["id"] == it.get("picked")), None) or (it["pictures"][-1] if it["pictures"] else None)
        if not v and not pic and it["status"] in ("new",):
            continue
        thumb = (f"/api/media/items/{it['id']}/files/{v['folder']}/thumb.jpg" if v and v["kind"] != "voice" and (work.root(store()) / it["id"] / v["folder"] / "thumb.jpg").is_file()
                 else f"/api/media/items/{it['id']}/pictures/{pic['id']}-thumb.jpg" if pic else None)
        rep = (v or {}).get("report") or {}
        out.append({"id": it["id"], "kind": it["kind"], "last": v["kind"] if v else "picture", "title": it["title"] or it["brief"][:40], "updated": it["updated"], "status": it["status"], "star": it.get("star", False),
                    "thumb": thumb, "score": rep.get("score"), "fails": rep.get("fails", 0), "versions": len(it["versions"]), "pictures": len(it["pictures"])})
    return out[:500]


class NewItem(BaseModel):
    kind: str = Field("poster", pattern="^(poster|picture|clip|voice)$")


@router.post("/api/media/items")
def new_item(x: NewItem):
    return work.new(store(), x.kind)


@router.get("/api/media/items/{iid}")
def get_item(iid: str):
    it = _item(iid)
    run = next((j["id"] for j in list(deck.JOBS.values()) if j["status"] == "running" and j.get("engine") == "media" and j["project"] == iid), None)
    return {**it, "job": run, "folder": str(work.root(store()) / iid)}


@router.delete("/api/media/items/{iid}")
def delete_item(iid: str):
    _busy(_item(iid))
    work.remove(store(), iid)
    return {"ok": True}


@router.post("/api/media/items/{iid}/restore")
def restore_item(iid: str):
    try:
        work.restore(store(), iid)
    except work.MediaError as e:
        _err(e, 404)
    return {"ok": True}


class Star(BaseModel):
    star: bool


@router.put("/api/media/items/{iid}/star")
def star(iid: str, x: Star):
    it = _item(iid)
    _busy(it)
    it["star"] = x.star
    work.save(store(), it)
    return {"ok": True}


@router.post("/api/media/items/{iid}/upload")
async def upload(iid: str, request: Request, what: str = "picture"):
    it = _item(iid)
    _busy(it)
    blob = await request.body()
    if len(blob) > 40 * 1024 * 1024:
        raise HTTPException(413, {"error": "the file is over 40 MB"})
    try:
        if what == "logo":
            if not blob.startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF")):
                raise work.MediaError("send the logo as PNG, JPG or WebP")
            ext = "png" if blob.startswith(b"\x89PNG") else "webp" if blob.startswith(b"RIFF") else "jpg"
            for old in (work.root(store()) / iid).glob("logo.*"):
                old.unlink()
            (work.root(store()) / iid / f"logo.{ext}").write_bytes(blob)
            it["logo"] = f"logo.{ext}"
            work.save(store(), it)
            return {"logo": it["logo"]}
        spec = it.get("spec") or {**plan.defaults("event", "zh"), "text": {"title": "x"}}
        row = work._keep(store(), it, blob, {"from": "upload", "licence": "own"}, spec)
        it["picked"] = row["id"]
        work.save(store(), it)
        return row
    except work.MediaError as e:
        _err(e)


@router.get("/api/media/items/{iid}/logo")
def logo(iid: str):
    it = _item(iid)
    f = work.root(store()) / iid / str(it.get("logo") or "-")
    if not it.get("logo") or not f.is_file():
        raise HTTPException(404, {"error": "no logo"})
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


@router.get("/api/media/items/{iid}/pictures/{name}")
def picture_file(iid: str, name: str):
    return _file(iid, "pictures", name)


@router.get("/api/media/items/{iid}/files/{folder}/{name}")
def version_file(iid: str, folder: str, name: str, download: int = 0):
    if not re.fullmatch(r"v\d{1,4}", folder):
        raise HTTPException(404, {"error": "not found"})
    return _file(iid, folder, name, bool(download))


def _file(iid: str, folder: str, name: str, download: bool = False):
    it = _item(iid)
    f = work.root(store()) / iid / folder / name
    if not FILE.match(name) or not f.is_file():
        raise HTTPException(404, {"error": "no such file"})
    kw = {}
    if download:
        title = re.sub(r"[^\w\u4e00-\u9fff -]", "", it["title"])[:40].strip() or "media"
        kw = {"filename": f"{title} {folder}{f.suffix}"}
    return FileResponse(f, media_type=MIME[f.suffix[1:]], headers={"Cache-Control": "private, max-age=3600"}, **kw)


# ---------------------------------------------------------------- work

class Poster(BaseModel):
    brief: str = Field("", max_length=6000)
    want: dict | None = None
    spec: dict | None = None
    item: str | None = None
    route: str = Field("auto", pattern="^(auto|generate|photo|own|upload)$")
    paid: bool = False
    limit: float | None = Field(None, ge=0, le=1000)
    n: int = Field(2, ge=1, le=4)
    model: bool = True


def start_poster(x: Poster) -> dict:
    s = store()
    try:
        if x.spec:
            plan.clean(x.spec)
        elif not x.brief.strip():
            raise plan.PlanError("write what the poster is for, and the words that must be on it")
    except plan.PlanError as e:
        _err(e)
    if x.item:
        it = _item(x.item)
        _busy(it)
        it["brief"] = x.brief or it["brief"]
        work.save(s, it)
    else:
        it = work.new(s, "poster", x.brief)
    if x.spec and x.brief:
        base = plan.by_rules(x.brief, None)
        work.remember(s, base, plan.clean(x.spec))
    return launch("poster", it["id"], "Poster", work.make_poster, x.want, x.route, x.paid, x.limit, x.n, x.spec, use_model=x.model)


@router.post("/api/media/posters")
def new_poster(x: Poster):
    return start_poster(x)


class Change(BaseModel):
    spec: dict | None = None
    say: str = Field("", max_length=1000)
    picture: str | None = None
    route: str | None = Field(None, pattern="^(auto|generate|photo|own|upload)$")
    paid: bool = False
    limit: float | None = Field(None, ge=0, le=1000)
    n: int = Field(2, ge=1, le=4)


def start_change(iid: str, x: Change) -> dict:
    s = store()
    it = _item(iid)
    _busy(it)
    if not it.get("spec"):
        raise HTTPException(422, {"error": "make the poster first"})
    old, label = it["spec"], "Changed"
    try:
        spec = plan.clean(x.spec or old)
        if x.say.strip():
            spec, did = plan.change(spec, x.say)
            if not did:
                raise plan.PlanError('not understood. Say it like: "title: ...", "make it blue", "phone size", "remove subtitle", or change the field yourself')
            label = x.say.strip()[:60]
    except plan.PlanError as e:
        _err(e)
    if x.picture:
        if not any(p["id"] == x.picture for p in it["pictures"]):
            raise HTTPException(404, {"error": "no such picture"})
        it["picked"], label = x.picture, "Other picture"
        work.save(s, it)
    work.remember(s, old, spec)
    needs = plan.LAYOUTS[spec["layout"]]["pic"] and not it["picked"] and not any(v.get("picked") is None and plan.LAYOUTS[v["spec"]["layout"]]["pic"] for v in it["versions"] if v["kind"] == "poster")
    keep = not x.route and (spec["scene"] == old["scene"] or bool(x.picture)) and not needs
    return launch("poster", iid, "Poster", work.make_poster, None, x.route or "auto", x.paid, x.limit, x.n, spec, label, keep_picture=keep)


@router.post("/api/media/items/{iid}/change")
def change(iid: str, x: Change):
    return start_change(iid, x)


class Motion(BaseModel):
    seconds: float = Field(6, ge=3, le=15)


@router.post("/api/media/items/{iid}/motion")
def motion(iid: str, x: Motion):
    _busy(_item(iid))
    return launch("motion", iid, "Moving poster", work.make_motion, x.seconds)


class Job(BaseModel):
    brief: str = Field(..., min_length=1, max_length=6000)
    opts: dict = Field(default_factory=dict)
    paid: bool = False
    limit: float | None = Field(None, ge=0, le=1000)


@router.post("/api/media/pictures")
def pictures(x: Job):
    it = work.new(store(), "picture", x.brief.strip())
    return launch("picture", it["id"], "Pictures", work.make_pictures, x.opts, x.paid, x.limit)


@router.post("/api/media/clips")
def clips(x: Job):
    it = work.new(store(), "clip", x.brief.strip())
    return launch("clip", it["id"], "Clip", work.make_clip, x.opts, x.paid, x.limit)


@router.post("/api/media/items/{iid}/words")
def words(iid: str, x: dict):
    _busy(_item(iid))
    return launch("words", iid, "New words", work.reword_clip, x)


@router.post("/api/media/voices")
def voices(x: Job):
    it = work.new(store(), "voice", x.brief.strip())
    return launch("voice", it["id"], "Voice", work.make_voice, x.opts, x.paid)


@router.post("/api/media/memory/forget")
def forget():
    work.forget(store())
    return {"ok": True}


class ToDeck(BaseModel):
    project: str
    picture: str | None = None


@router.post("/api/media/items/{iid}/to-deck")
def to_deck(iid: str, x: ToDeck):
    """The picture (without words) becomes the cover photo of a deck. The deck sets its own type on it."""
    import base64
    import io
    from PIL import Image, ImageStat
    it = _item(iid)
    src, row = work.picture_path(store(), it, x.picture or it.get("picked"))
    if not src:
        raise HTTPException(422, {"error": "this one has no picture to hand over"})
    p = deck._project(x.project)
    pid = "ai-" + row["id"]
    f = deck._pdir(x.project) / "photos" / f"{pid}-full.jpg"
    f.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(io.BytesIO(src.read_bytes())).convert("RGB")
    if im.width > 2400:
        im = im.resize((2400, round(im.height * 2400 / im.width)))
    im.save(f, "JPEG", quality=86)
    left = ImageStat.Stat(im.crop((0, 0, im.width // 2, im.height)).convert("L")).mean[0] / 255
    credit = row.get("credit") or ("Picture made with AI" if row["from"] == "generated" else "")
    p["photo"] = {"mode": "chosen", "id": pid, "title": it["title"][:80], "licence": row.get("licence") or "own", "credit": credit, "tone": "light" if left > .58 else "dark", "w": im.width, "h": im.height}
    deck._save_project(x.project, p)
    return {"ok": True, "project": x.project}


# ---------------------------------------------------------------- the same work as tools for an agent (Claw)

@router.get("/api/media/tools")
def tool_list():
    return {"tools": tools.LIST, "how": "POST /api/media/tools/{name} with the arguments as JSON. The answer waits up to `wait` seconds (default 100) and then gives a job to ask about."}


@router.post("/api/media/tools/{name}")
def tool_run(name: str, args: dict):
    if name not in tools.NAMES:
        raise HTTPException(404, {"error": "no such tool; see GET /api/media/tools"})
    bad = tools.wrong(name, args)
    if bad:
        raise HTTPException(422, {"error": "; ".join(bad)})
    wait = min(170, max(0, float(args.get("wait", 100))))
    paid, limit = bool(args.get("spend_up_to")), args.get("spend_up_to")
    if name == "media_status":
        return _answer(args["item"])
    if name == "media_poster":
        w = {k: args[k] for k in ("size", "layout", "palette", "lang") if args.get(k)}
        r = start_poster(Poster(brief=args["brief"], want=w, route=args.get("picture", "auto"), paid=paid, limit=limit))
    elif name == "media_change":
        r = start_change(args["item"], Change(say=args["say"], paid=paid, limit=limit))
    elif name == "media_moving_poster":
        r = motion(args["item"], Motion(seconds=args.get("seconds", 6)))
    elif name == "media_picture":
        r = pictures(Job(brief=args["scene"], opts={k: args[k] for k in ("n", "size", "style") if args.get(k)}, paid=paid, limit=limit))
    elif name == "media_clip":
        r = clips(Job(brief=args["scene"], opts={**{k: args[k] for k in ("seconds", "size", "steps", "camera", "sound", "first") if args.get(k)},
                                                 "words": {"title": args.get("title", ""), "captions": [{"text": c} for c in args.get("captions") or []]}}, paid=paid, limit=limit))
    else:
        r = voices(Job(brief=args["text"], opts={k: args[k] for k in ("voice", "speed") if args.get(k)}, paid=paid))
    end = time.monotonic() + wait
    while time.monotonic() < end and deck.JOBS[r["job"]]["status"] == "running":
        time.sleep(.3)
    return _answer(r["item"], r["job"])


def _answer(iid: str, job: str | None = None) -> dict:
    """What an agent may say: the state, the checks that did not pass, and where the files are."""
    it = _item(iid)
    j = deck.JOBS.get(job or "") or next((x for x in sorted(deck.JOBS.values(), key=lambda x: -x["created"]) if x.get("engine") == "media" and x["project"] == iid), None)
    d = work.root(store()) / iid
    out = {"item": iid, "kind": it["kind"], "title": it["title"], "page": f"http://127.0.0.1:{_port()}/media/#/i/{iid}", "status": j["status"] if j else it["status"]}
    if j and j["status"] == "running":
        return {**out, "say": "still working: call media_status with this item", "now": next((s["label"] + (": " + s["detail"] if s["detail"] else "") for s in j["stages"] if s["state"] == "running"), "")}
    if j and j["status"] == "error":
        return {**out, "ok": False, "error": j["error"]}
    if it["versions"]:
        v = it["versions"][-1]
        rep = v["report"]
        out.update(ok=rep["ok"], version=v["v"], score=rep["score"], files=[str(d / v["folder"] / f) for f in v["files"]],
                   not_passed=[{k: c[k] for k in ("rule", "severity", "msg")} for c in rep["checks"] if c["severity"] != "pass"], words=[w for _f, w in plan.words(v["spec"])] if v.get("spec") else [])
    elif it["pictures"]:
        out.update(ok=True, files=[str(d / "pictures" / p["file"]) for p in it["pictures"]], best=it.get("picked"),
                   not_passed=[{"picture": p["id"], **i} for p in it["pictures"] for i in (p.get("judged") or {}).get("issues") or []][:8])
    out["log"] = [x["msg"] for x in it["log"][-6:]]
    return out


def _port() -> int:
    import os
    return int(os.environ.get("DECK_STUDIO_PORT") or 8795)
