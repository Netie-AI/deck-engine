"""The harness for media jobs: brief -> plan -> picture -> type -> judge -> files, and clips and voice lines.

Runs on deck_engine/studio/harness.Run, so every step is saved as it finishes, a closed laptop picks the job up where it
stopped, and the journal keeps each attempt with its score. What is particular to media:

- The picture comes from a ladder, free things first: the person's own file, a picture already made for the same scene,
  the free key, a free-licence photo, the engine's own drawing. A key that costs money is used only when the person
  allowed it for this job, and never beyond the amount they saw (`limit`).
- An order placed is written down before anything waits for it. A second run waits for that order.
- Several pictures are asked for and the best one is kept by measurement: letters in the picture, sharpness, room for
  the words, and a vision model's opinion when there is one. If none is good the scene is reworded and asked again.
- What a person changes on a poster is remembered per occasion and used for the next one.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from deck_engine.studio import harness, lessons, model, photos, privacy

from . import check, film, plan, plaza, prompts, render

ID = re.compile(r"^[a-z0-9]{12}$")
KINDS = ("poster", "picture", "clip", "voice")
ROUTES = ("auto", "generate", "photo", "own", "upload")
LOCK = threading.RLock()
PASS = 60               # a picture below this is not put behind words


class MediaError(Exception):
    """Safe to show."""


def _quiet(*_a, **_k):
    pass


# ---------------------------------------------------------------- the store: <store>/media/<id>/

def root(store: Path) -> Path:
    return store / "media"


def folder(store: Path, iid: str) -> Path:
    d = root(store) / iid
    if not ID.match(iid or "") or not (d / "item.json").is_file():
        raise MediaError("no such item")
    return d


def load(store: Path, iid: str) -> dict:
    return json.loads((folder(store, iid) / "item.json").read_text("utf-8"))


def save(store: Path, it: dict) -> dict:
    with LOCK:
        it["updated"] = round(time.time(), 3)
        d = root(store) / it["id"]
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"item.{secrets.token_hex(3)}.tmp"
        tmp.write_text(json.dumps(it, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(d / "item.json")
    return it


def new(store: Path, kind: str, brief: str = "", **kw) -> dict:
    it = {"id": secrets.token_hex(6), "kind": kind, "created": round(time.time(), 3), "title": "", "brief": brief, "status": "new", "spec": None,
          "pictures": [], "picked": None, "orders": [], "versions": [], "spent": [], "log": [], "logo": None, "star": False, **kw}
    return save(store, it)


def items(store: Path) -> list[dict]:
    out = []
    for f in root(store).glob("*/item.json"):
        try:
            out.append(json.loads(f.read_text("utf-8")))
        except (OSError, ValueError):           # one broken item never hides the rest
            continue
    return sorted(out, key=lambda x: -x.get("updated", 0))


def say(store: Path, it: dict, msg: str, level: str = "info") -> None:
    with LOCK:
        it["log"] = (it.get("log") or [])[-199:] + [{"t": round(time.time(), 1), "level": level, "msg": msg}]
        save(store, it)


def remove(store: Path, iid: str) -> None:
    """To the trash folder, not gone: deleting a paid picture by a slip of the hand must be repairable."""
    d = folder(store, iid)
    t = store / "media-trash"
    t.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d), str(t / f"{iid}-{int(time.time())}"))


def restore(store: Path, iid: str) -> None:
    if not ID.match(iid or ""):
        raise MediaError("no such item")
    got = sorted((store / "media-trash").glob(f"{iid}-*"))
    if not got or (root(store) / iid).exists():
        raise MediaError("nothing to bring back")
    root(store).mkdir(parents=True, exist_ok=True)
    shutil.move(str(got[-1]), str(root(store) / iid))


# ---------------------------------------------------------------- what this person likes

def memory(store: Path) -> dict:
    try:
        return json.loads((root(store) / "memory.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def remember(store: Path, old: dict, new_: dict) -> None:
    """A layout, palette or size changed by hand is the starting point next time, for the same occasion."""
    with LOCK:
        mem = memory(store)
        row = mem.setdefault(new_["use"], {})
        hit = False
        for k in ("layout", "palette", "size", "style"):
            if old.get(k) != new_.get(k):
                row[k], hit = new_[k], True
        if (old.get("accent") or "") != (new_.get("accent") or ""):
            row["accent"], hit = new_.get("accent") or "", True
        if hit:
            root(store).mkdir(parents=True, exist_ok=True)
            (root(store) / "memory.json").write_text(json.dumps(mem, ensure_ascii=False, indent=1), "utf-8")


def forget(store: Path) -> None:
    (root(store) / "memory.json").unlink(missing_ok=True)


# ---------------------------------------------------------------- money

def allow(it: dict, kind: str, units: float, paid: bool, limit: float | None) -> bool:
    """May a key that costs money be used for this order? Raises when it may, but would cost more than was agreed."""
    if not paid:
        return False
    e = plaza.estimate(kind, units)
    if e["cost"] is None:
        if limit is not None:                   # an amount was agreed but nothing can be compared with it
            raise MediaError("the plaza's price list could not be read, so the cost is not known. Set MEDIA_PRICE_IMAGE and MEDIA_PRICE_VIDEO, or allow this job without a limit")
        return True
    done = sum(s.get("cost") or 0 for s in it.get("spent") or [] if not s.get("free") and s.get("job") == it.get("job"))
    if limit is not None and done + e["cost"] > limit + 1e-9:
        raise MediaError(f"this would cost {done + e['cost']:.2f}, more than the {limit:.2f} you agreed to")
    return True


def order(store: Path, it: dict, kind: str, body: dict, units: float, paid: bool, limit: float | None, every: float, on=None) -> plaza.Task:
    """Place an order, or pick up the one already placed for exactly this. The order is on disk before the wait begins."""
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    row = next((o for o in it["orders"] if o["body"] == key and o["state"] == "waiting"), None)
    if row:
        say(store, it, f"picking up order {row['id']} placed earlier")
        task = plaza.Task(row["id"], row["model"], row["key"], row.get("passed") or [])
    else:
        task = plaza.submit(body, paid=allow(it, kind, units, paid, limit))
        e = plaza.estimate(kind, units)
        row = {"id": task.id, "model": task.model, "key": task.key, "passed": task.passed, "body": key, "state": "waiting", "t": round(time.time(), 1)}
        it["orders"].append(row)
        it["spent"].append({"order": task.id, "kind": kind, "units": units, "cost": e["cost"], "free": task.key == plaza.FREE_KEY, "job": it.get("job")})
        for p in task.passed:
            say(store, it, "key passed over: " + p, "warn")
        say(store, it, f"order {task.id} placed with the {plaza.slot(task.key)} key" + ("" if e["cost"] is None or task.key == plaza.FREE_KEY else f", about {e['cost']:.2f}"))
    try:
        plaza.wait(task, every=every, limit=300 + 60 * units if kind == "video" else 420, on=on)
    except plaza.PlazaError as e:
        if e.kind == "failed":                  # the plaza does not charge for a task it could not finish
            row["state"] = "failed"
            it["spent"] = [s for s in it["spent"] if s.get("order") != task.id]
            save(store, it)
        raise
    row["state"] = "done"
    save(store, it)
    return task


# ---------------------------------------------------------------- pictures

def frame_px(spec: dict) -> tuple[int, int]:
    """The shape the layout needs the picture in, near 2 million pixels, sides that divide by 32."""
    z = plan.SIZES[spec["size"]]
    wide = z["w"] / z["h"] > 1.3
    w, h = {"cover": (1, 1), "split": (.42, 1) if wide else (1, .45), "frame": (.44, .85) if wide else (.9, .5)}.get(spec["layout"], (1, 1))
    a, b = z["w"] * w, z["h"] * h
    k = (2.0e6 / (a * b)) ** .5
    return tuple(max(512, min(2560, round(x * k / 32) * 32)) for x in (a, b))


def _keep(store: Path, it: dict, src: Path | bytes, how: dict, spec: dict, judge: bool = True) -> dict:
    """A picture into the item, judged. The file is written as it came; nothing is redrawn."""
    d = root(store) / it["id"] / "pictures"
    d.mkdir(parents=True, exist_ok=True)
    blob = src if isinstance(src, bytes) else src.read_bytes()
    from PIL import Image
    import io
    try:
        with Image.open(io.BytesIO(blob)) as im:
            ext = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}.get(im.format or "")
            size = im.size
            im.verify()
    except Exception:
        raise MediaError("that file is not a picture") from None
    if not ext:
        raise MediaError("send a PNG, JPG or WebP picture")
    if size[0] * size[1] > 60_000_000 or min(size) < 200:
        raise MediaError(f"the picture is {size[0]} x {size[1]}: use one between 200 px and 60 million pixels")
    pid = hashlib.sha256(blob).hexdigest()[:10]
    old = next((p for p in it["pictures"] if p["id"] == pid), None)
    if old:
        if judge:
            old["judged"] = check.art(d / old["file"], spec)
            save(store, it)
        return old
    f = d / f"{pid}.{ext}"
    f.write_bytes(blob)
    with Image.open(f) as im:
        t = im.convert("RGB")
        t.thumbnail((480, 480))
        t.save(d / f"{pid}-thumb.jpg", "JPEG", quality=80)
    row = {"id": pid, "file": f.name, "w": size[0], "h": size[1], **how, "judged": check.art(f, spec) if judge else None}
    it["pictures"].append(row)
    save(store, it)
    return row


def _opinion(it: dict, d: Path, row: dict, scene: str) -> None:
    """The vision model's look at a generated picture, folded into its score."""
    j = row["judged"]
    if not j or row.get("opinion") is not None or not model.available():
        return
    from PIL import Image
    import base64
    import io
    with Image.open(d / "pictures" / row["file"]) as im:
        t = im.convert("RGB")
        t.thumbnail((1024, 1024))
        b = io.BytesIO()
        t.save(b, "JPEG", quality=85)
    op = check.look("data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode(), scene)
    row["opinion"] = op or {}
    if not op:
        return
    if op["letters"] and not j["letters"]:
        j["issues"].append({"rule": "letters", "severity": "warn", "msg": "the vision model sees letter-like marks"})
    if not op["people_ok"]:
        j["issues"].append({"rule": "people", "severity": "warn", "msg": "the vision model finds a hand, face or body that is wrong"})
    j["score"] = max(0, round(.55 * j["score"] + 2.25 * (op["match"] + op["real"]) - (18 if op["letters"] and not j["letters"] else 0) - (25 if not op["people_ok"] else 0)))


def generate(store: Path, it: dict, spec: dict, n: int, paid: bool, limit: float | None, on=_quiet, seed: int | None = None, extra: str = "") -> list[dict]:
    """n pictures of the scene, judged. The words of the poster never go to the model."""
    poster_ = it["kind"] == "poster"            # a picture on its own needs no room for words
    quiet = ("top" if spec.get("align") == "top" else "bottom") if poster_ and spec["layout"] == "cover" else None
    scene, _done = prompts.tidy(spec["scene"])
    if privacy.scan_text(scene):
        raise MediaError("the scene holds a name, number or address of a person: describe the picture without it")
    w, h = frame_px(spec)
    body = {"model": plaza.model_id("image"), "prompt": prompts.picture(scene + extra, spec["style"], quiet), "size": f"{w}x{h}", "n": n}
    if seed is not None:
        body["seed"] = seed
    on(f"asking for {n} picture{'s' if n > 1 else ''}")
    t = order(store, it, "image", body, n, paid, limit, every=5, on=lambda s, sec: on(f"the plaza is drawing: {sec} s"))
    d = root(store) / it["id"]
    files = plaza.fetch(t, d / "incoming", t.id)
    rows = []
    for i, f in enumerate(files):
        on(f"judging picture {i + 1} of {len(files)}")
        row = _keep(store, it, f, {"from": "generated", "model": t.model, "licence": "ai", "prompt": body["prompt"], "order": t.id, "key": plaza.slot(t.key)},
                    spec if poster_ else {**spec, "layout": "split"})
        _opinion(it, d, row, scene)
        rows.append(row)
    shutil.rmtree(d / "incoming", ignore_errors=True)
    save(store, it)
    return rows


def photo(store: Path, it: dict, spec: dict, on=_quiet) -> list[dict]:
    """Free-licence photos for the plain search words. Only those words leave the computer."""
    on(f"looking for free photos: {spec['query']}")
    rows = []
    for p in photos.search(spec["query"], 4)[:4]:
        tmp = root(store) / it["id"] / f"{p['id']}.jpg"
        try:
            photos.save(p["full"], tmp)
            rows.append(_keep(store, it, tmp, {"scene": spec["scene"], "from": "photo", "licence": p["licence"], "credit": p.get("credit", ""), "page": p.get("page", "")}, spec))
        except (photos.PhotoError, MediaError):
            continue
        finally:
            tmp.unlink(missing_ok=True)
    return rows


def made_before(store: Path, spec: dict) -> dict | None:
    """A good picture already generated for the same scene and shape, in any item."""
    want = prompts.tidy(spec["scene"])[0]
    w, h = frame_px(spec)
    for other in items(store):
        for p in other.get("pictures") or []:
            j = p.get("judged") or {}
            if p.get("from") == "generated" and p.get("scene") == want and j.get("score", 0) >= PASS and abs(p["w"] / p["h"] - w / h) < .12:
                return {**p, "item": other["id"]}
    return None


def best(rows: list[dict]) -> dict | None:
    ok = [r for r in rows if not any(i["severity"] == "fail" for i in (r.get("judged") or {}).get("issues") or [])]
    return max(ok or rows, key=lambda r: (r.get("judged") or {}).get("score", 0), default=None)


def _good(r: dict | None) -> bool:
    j = (r or {}).get("judged") or {}
    return bool(r) and j.get("score", 0) >= PASS and not any(i["severity"] == "fail" for i in j.get("issues") or [])


def find_picture(store: Path, it: dict, spec: dict, route: str = "auto", paid: bool = False, limit: float | None = None, n: int = 2, on=_quiet) -> dict:
    """{"picked": id or None, "notes": [...]}. None means the engine's own drawing."""
    notes: list[str] = []

    def note(msg, level="info"):
        notes.append(msg)
        say(store, it, msg, level)

    def scene_tag(rows):
        for r in rows:
            r["scene"] = prompts.tidy(spec["scene"])[0]
        save(store, it)

    if not plan.LAYOUTS[spec["layout"]]["pic"]:
        return {"picked": None, "notes": ["this layout is type only: no picture needed"]}
    if route == "upload":
        r = next((p for p in reversed(it["pictures"]) if p["from"] == "upload"), None)
        if not r:
            raise MediaError("add your picture first")
        r["judged"] = check.art(root(store) / it["id"] / "pictures" / r["file"], spec)
        own = [i for i in r["judged"]["issues"] if i["rule"] == "letters"]
        if own:                                 # a sign in someone's own photo is their business
            note("your picture has letters in it; it is used as it is", "warn")
            r["judged"]["score"] = max(r["judged"]["score"], PASS)
            own[0]["severity"] = "warn"
        save(store, it)
        return {"picked": r["id"], "notes": notes}
    if route == "own":
        return {"picked": None, "notes": ["drawn by the engine"]}
    if route in ("auto", "generate"):
        have = made_before(store, spec) if route == "auto" else None
        if have:
            src = root(store) / have["item"] / "pictures" / have["file"]
            if src.is_file():
                r = _keep(store, it, src, {k: have.get(k) for k in ("from", "model", "licence", "prompt", "scene")}, spec)
                note("a picture made earlier for the same scene is used again: nothing spent")
                return {"picked": r["id"], "notes": notes}
        extras = ["", "，画面简洁，物体表面平整，没有招贴的空墙" if prompts.zh(spec["scene"]) else ", simple composition, plain surfaces, bare walls"]
        got: list[dict] = []
        try:
            for turn, extra in enumerate(extras):
                if route == "auto" and not paid and not plaza.keys(plaza.model_id("image"), paid=False):
                    note("no free key for the picture model: trying free photos")
                    break
                got += generate(store, it, spec, n, paid, limit, on, extra=extra)
                scene_tag(got)
                r = best(got)
                if _good(r):
                    note(f"kept the best of {len(got)} pictures ({r['judged']['score']} of 100)")
                    return {"picked": r["id"], "notes": notes}
                why = "; ".join(sorted({i["msg"] for g in got for i in g["judged"]["issues"]})[:3])
                lessons.record("media-picture", [i for g in got for i in g["judged"]["issues"]])
                note(f"none of the {len(got)} pictures was good enough ({why})" + (": asking again with a plainer scene" if turn == 0 else ""), "warn")
        except (plaza.PlazaError, MediaError) as e:
            note(str(e), "warn")
            if route == "generate" or getattr(e, "kind", "") in ("unsure", "slow"):      # an open order is not papered over with a photo
                raise MediaError(str(e)) from None
        if route == "generate":
            raise MediaError("no picture was good enough to carry the words. They are kept below: pick one yourself, or change the scene")
    try:
        r = best(photo(store, it, spec, on))
        if _good(r):
            note(f"free photo ({r['licence']}): {r.get('credit') or r.get('page')}")
            return {"picked": r["id"], "notes": notes}
        note("no free photo fits: the engine's own drawing is used", "warn")
    except photos.PhotoError as e:
        note(f"{e}: the engine's own drawing is used", "warn")
    if route == "photo":
        raise MediaError("no free photo was found for: " + spec["query"])
    return {"picked": None, "notes": notes}


def picture_path(store: Path, it: dict, pid: str | None) -> tuple[Path | None, dict]:
    r = next((p for p in it["pictures"] if p["id"] == pid), None) if pid else None
    if not r:
        return None, {}
    return root(store) / it["id"] / "pictures" / r["file"], r


def look_of(spec: dict, row: dict) -> dict:
    j = row.get("judged") or {}
    tone = j.get("tone", "dark")
    if spec.get("style") in ("flat", "paper", "clay") and not row:
        tone = "light"
    return {"tone": tone, "scrim": j.get("scrim", .35 if tone == "light" else .5), "focus": j.get("focus", "50% 50%"), "align": j.get("align"), "ai": row.get("from") == "generated"}


# ---------------------------------------------------------------- jobs

def _version(store: Path, it: dict, label: str, res: dict, kind: str) -> dict:
    v = {"v": len(it["versions"]) + 1, "created": round(time.time(), 3), "label": label, "kind": kind, **res}
    it["versions"].append(v)
    it["status"] = "done"
    return v


def make_poster(store: Path, iid: str, want: dict | None = None, route: str = "auto", paid: bool = False, limit: float | None = None, n: int = 2,
                spec: dict | None = None, label: str = "", stage=_quiet, use_model: bool = True, keep_picture: bool = False) -> dict:
    """A new version of the poster. `spec` given = the person edited it; else it is planned from the brief."""
    it = load(store, iid)
    it.update(status="working", job=secrets.token_hex(4))
    save(store, it)
    d = root(store) / iid
    run = harness.Run("media", {"item": iid, "version": len(it["versions"]) + 1, "spec": spec, "want": want, "route": route}, root=store, log=_quiet)
    said: dict = {}

    def planned():
        if spec:
            return plan.clean(spec)
        w = {**{k: v for k, v in (memory(store).get(plan.use_of(it["brief"])) or {}).items() if v}, **{k: v for k, v in (want or {}).items() if v}}
        if use_model and model.available():
            try:
                s, usage = plan.by_model(it["brief"], w, store=store, project=str(it.get("project") or iid))
                said.update(usage)
                return s
            except model.ModelError as e:
                say(store, it, f"{e}: the poster is read off your words by rules", "warn")
        return plan.by_rules(it["brief"], w)

    stage("plan", "running", "reading the brief" if not spec else "")
    s = run.step("plan", planned, retries=0)
    if said.get("fallback"):
        say(store, it, said["fallback"], "warn")
    it["title"] = s["text"]["title"]
    it["spec"] = s
    save(store, it)
    stage("plan", "done", s["text"]["title"])
    stage("picture", "running")
    if keep_picture:
        res = {"picked": it["picked"], "notes": []}
        p, row = picture_path(store, it, it["picked"])
        if p and plan.LAYOUTS[s["layout"]]["pic"]:
            row["judged"] = {**check.art(p, s, ocr_on=False), "letters": (row.get("judged") or {}).get("letters", [])}
    else:
        res = run.step("picture", lambda: find_picture(store, it, s, route, paid, limit, n, on=lambda m: stage("picture", "running", m)), retries=0)
    it["picked"] = res["picked"]
    save(store, it)
    stage("picture", "done", res["notes"][-1] if res["notes"] else "")
    art, row = picture_path(store, it, it["picked"] if plan.LAYOUTS[s["layout"]]["pic"] else None)
    look = look_of(s, row)
    if look.get("align") and s["layout"] == "cover" and not (spec and spec.get("align")):
        s["align"] = look["align"]
    stage("type", "running", "setting the words")
    v = len(it["versions"]) + 1
    logo = d / it["logo"] if it.get("logo") else None
    out = d / f"v{v}"
    made = render.make(s, out, art, logo, look, on=lambda m: stage("type", "running", m))
    rep = made["report"]
    bad = plan.untraced(made["spec"], it["brief"])          # typed into a field by the person: their word, but said
    rep["checks"].insert(0, {"rule": "facts", "severity": ("warn" if spec else "fail") if bad else "pass", "msg": "every figure, date and link on it is in your brief" if not bad else
                             ("typed in later, not in your first brief: " if spec else "not in your words: ") + ", ".join(bad[:4])})
    rep["fails"], rep["warns"] = sum(c["severity"] == "fail" for c in rep["checks"]), sum(c["severity"] == "warn" for c in rep["checks"])
    rep["ok"], rep["score"] = rep["fails"] == 0, max(0, 100 - 30 * rep["fails"] - 8 * rep["warns"])
    stage("type", "done", "; ".join(made["repairs"]) or f"score {rep['score']}")
    lessons.record("media", [c for c in rep["checks"] if c["severity"] == "fail"])
    run.note(step="type", score=rep["score"], repairs=made["repairs"], fails=rep["fails"])
    it["spec"] = made["spec"]
    ver = _version(store, it, label or ("Changed" if spec else "First version"), {"folder": out.name, "spec": made["spec"], "look": made["look"], "report": rep, "picked": it["picked"],
                                                                                 "files": made["files"]}, "poster")
    say(store, it, f"version {ver['v']}: score {rep['score']}, {rep['fails']} fail(s), {rep['warns']} warning(s), {rep['skipped']} not checked", "info" if rep["ok"] else "warn")
    save(store, it)
    return {"item": iid, "version": ver["v"], "ok": rep["ok"], "score": rep["score"]}


def make_motion(store: Path, iid: str, seconds: float = 6, stage=_quiet) -> dict:
    """The current poster as a clip. No model, nothing to pay."""
    it = load(store, iid)
    posters = [v for v in it["versions"] if v["kind"] == "poster"]
    if not posters:
        raise MediaError("make the poster first")
    src = posters[-1]
    s = src["spec"]
    art, _row = picture_path(store, it, src.get("picked") if plan.LAYOUTS[s["layout"]]["pic"] else None)
    d = root(store) / iid
    out = d / f"v{len(it['versions']) + 1}"
    stage("film", "running")
    rep = film.motion(s, art, d / it["logo"] if it.get("logo") else None, src["look"], out / "motion.mp4", max(3, min(15, seconds)), on=lambda m: stage("film", "running", m))
    _thumb(out / "motion.mp4", out)
    v = _version(store, it, f"Moving poster, {seconds:g} s", {"folder": out.name, "spec": s, "look": src["look"], "report": rep, "picked": src.get("picked"), "files": ["motion.mp4"]}, "clip")
    save(store, it)
    stage("film", "done", f"score {rep['score']}")
    return {"item": iid, "version": v["v"], "ok": rep["ok"], "score": rep["score"]}


def _thumb(clip: Path, out: Path) -> None:
    from PIL import Image
    import io
    try:
        im = Image.open(io.BytesIO(film.frame(clip, film.probe(clip)["seconds"] * .8))).convert("RGB")
        im.thumbnail((720, 720))
        im.save(out / "thumb.jpg", "JPEG", quality=82)
    except (film.FilmError, OSError):
        pass


def make_pictures(store: Path, iid: str, opts: dict, paid: bool = False, limit: float | None = None, stage=_quiet) -> dict:
    """Pictures on their own: no type, the person picks."""
    it = load(store, iid)
    it.update(status="working", job=secrets.token_hex(4))
    spec = plan.defaults("event", "zh" if prompts.zh(it["brief"]) else "en")
    spec.update(size=opts.get("size") if opts.get("size") in plan.SIZES else "square", layout="cover", scene=it["brief"], style=opts.get("style") or "photo", text={"title": "x"})
    it["title"] = it["brief"][:40]
    save(store, it)
    stage("picture", "running")
    if opts.get("route") == "photo":
        spec["query"] = it["brief"][:60]
        try:
            rows = photo(store, it, spec, on=lambda m: stage("picture", "running", m))
        except photos.PhotoError as e:
            raise MediaError(str(e)) from None
        if not rows:
            raise MediaError("no free photo was found: try two or three plain English words")
    else:
        # the person asked for a picture, not for room for words
        rows = generate(store, it, spec, max(1, min(4, int(opts.get("n") or 4))), paid, limit, on=lambda m: stage("picture", "running", m), seed=opts.get("seed"))
        for r in rows:
            r["scene"] = prompts.tidy(spec["scene"])[0]
    b = best(rows)
    it["picked"] = b["id"]
    it["status"] = "done"
    say(store, it, f"{len(rows)} picture(s); the best by measurement scores {b['judged']['score']}")
    stage("picture", "done", f"{len(rows)} pictures")
    return {"item": iid, "pictures": len(rows)}


def make_clip(store: Path, iid: str, opts: dict, paid: bool = False, limit: float | None = None, stage=_quiet) -> dict:
    """A generated clip with real type on it. opts: seconds, size, steps, camera, sound, words, first (a picture of the library), voice."""
    it = load(store, iid)
    it.update(status="working", job=secrets.token_hex(4))
    secs = max(1, min(15, int(opts.get("seconds") or 5)))
    size = opts.get("size") or "720p-16:9"
    if size not in plaza.VIDEO_SIZES:
        raise MediaError("the plaza makes these sizes only: " + ", ".join(plaza.VIDEO_SIZES))
    words = opts.get("words") or {}
    film.layers(words, secs)                    # a caption that cannot be read is refused before anything is paid
    scene, taken = prompts.tidy(it["brief"])
    if not scene:
        raise MediaError("say what happens in the clip")
    if privacy.scan_text(scene + " ".join(opts.get("steps") or [])):
        raise MediaError("the scene holds a name, number or address of a person: describe the clip without it")
    it["title"] = words.get("title") or scene[:40]
    it["clip"] = {**opts, "seconds": secs, "size": size}
    save(store, it)
    d = root(store) / iid
    out = d / f"v{len(it['versions']) + 1}"
    out.mkdir(parents=True, exist_ok=True)
    body = {"model": plaza.model_id("video"), "prompt": prompts.clip(scene, opts.get("steps") or [], secs, opts.get("camera") or "", opts.get("sound") or ""), "seconds": secs, "size": size}
    if opts.get("first"):
        # only a picture this studio generated or found under a free licence opens a clip: no uploads of people
        src, row = _library_picture(store, str(opts["first"]))
        if row.get("from") == "upload":
            raise MediaError("a clip starts from a generated picture or a free photo, not from an uploaded one")
        body["first_frame"] = render.data_uri(src)
    stage("film", "running", "placing the order")
    try:
        t = order(store, it, "video", body, secs, paid, limit, every=10, on=lambda st, s: stage("film", "running", f"the plaza is filming: {s} s"))
        clean = plaza.fetch(t, out, "clean", "mp4")[0]
    except plaza.PlazaError as e:
        raise MediaError(str(e)) from None
    stage("film", "done", f"{secs} s")
    stage("type", "running", "setting the words")
    checks = film.judge(clean, secs, size=size)
    if taken["words"]:
        say(store, it, "words you asked for in the picture are not sent to the model; set them as title or caption: " + ", ".join(taken["words"]), "warn")
    r = film.type_over(clean, words, out / "clip.mp4", opts.get("palette") if opts.get("palette") in plan.PALETTES else "red")
    checks += r["checks"]
    _thumb(out / "clip.mp4", out)
    rep = _tally(checks)
    files = ["clip.mp4", clean.name] + (["clip.srt"] if (out / "clip.srt").is_file() else [])
    v = _version(store, it, "Clip", {"folder": out.name, "report": rep, "files": files, "prompt": body["prompt"]}, "clip")
    save(store, it)
    stage("type", "done", f"score {rep['score']}")
    return {"item": iid, "version": v["v"], "ok": rep["ok"], "score": rep["score"]}


def reword_clip(store: Path, iid: str, words: dict, stage=_quiet) -> dict:
    """New title or captions on the clip that is already there: no new order."""
    it = load(store, iid)
    last = next((v for v in reversed(it["versions"]) if v["kind"] == "clip" and any(f.startswith("clean") for f in v["files"])), None)
    if not last:
        raise MediaError("make the clip first")
    d = root(store) / iid
    out = d / f"v{len(it['versions']) + 1}"
    out.mkdir(parents=True, exist_ok=True)
    clean = next(f for f in last["files"] if f.startswith("clean"))
    shutil.copyfile(d / last["folder"] / clean, out / clean)
    stage("type", "running", "setting the words")
    r = film.type_over(out / clean, words, out / "clip.mp4", (it.get("clip") or {}).get("palette") or "red")
    _thumb(out / "clip.mp4", out)
    rep = _tally([c for c in last["report"]["checks"] if c["rule"] in ("length", "sharpness", "picture", "motion", "letters", "frames")] + r["checks"])
    it.setdefault("clip", {})["words"] = words
    v = _version(store, it, "New words", {"folder": out.name, "report": rep, "files": ["clip.mp4", clean] + (["clip.srt"] if (out / "clip.srt").is_file() else [])}, "clip")
    save(store, it)
    stage("type", "done", f"score {rep['score']}")
    return {"item": iid, "version": v["v"], "ok": rep["ok"], "score": rep["score"]}


def _tally(checks: list[dict]) -> dict:
    f, w = sum(c["severity"] == "fail" for c in checks), sum(c["severity"] == "warn" for c in checks)
    return {"checks": checks, "fails": f, "warns": w, "skipped": sum(c["severity"] == "skipped" for c in checks), "ok": f == 0, "score": max(0, 100 - 30 * f - 8 * w)}


def _library_picture(store: Path, ref: str) -> tuple[Path, dict]:
    iid, _, pid = ref.partition("/")
    p, row = picture_path(store, load(store, iid), pid)
    if not p:
        raise MediaError("no such picture in the library")
    return p, row


def make_voice(store: Path, iid: str, opts: dict, paid: bool = False, stage=_quiet) -> dict:
    """Lines read out, one file each, with a time table that drops into an editor."""
    import wave
    it = load(store, iid)
    it.update(status="working", title=it["brief"][:40])
    save(store, it)
    voice = opts.get("voice") if opts.get("voice") in plaza.VOICES else plaza.VOICES[0]
    speed = max(.5, min(2.0, float(opts.get("speed") or 1)))
    lines = [x.strip() for x in re.split(r"\n\s*\n|\n", it["brief"]) if x.strip()][:30]
    if not lines:
        raise MediaError("write what should be read out")
    long = next((i + 1 for i, x in enumerate(lines) if len(x) > 1000), None)
    if long:
        raise MediaError(f"line {long} is over 1000 characters: break it up")
    out = root(store) / iid / f"v{len(it['versions']) + 1}"
    rows, t, failed = [], 0.0, []
    for i, x in enumerate(lines):
        stage("voice", "running", f"line {i + 1} of {len(lines)}")
        f = out / f"line-{i + 1:02d}.wav"
        try:
            plaza.speak(x, f, voice, speed, paid=paid)
        except plaza.PlazaError as e:
            if not rows:
                raise MediaError(str(e)) from None
            failed.append(f"line {i + 1}: {e}")
            continue
        try:
            with wave.open(str(f)) as w:
                sec = round(w.getnframes() / w.getframerate(), 2)
        except (wave.Error, EOFError):
            raise MediaError("what came back is not a readable sound file") from None
        rows.append({"file": f.name, "from": round(t, 2), "to": round(t + sec, 2), "text": x})
        t += sec + .3
    (out / "lines.srt").write_text(film.srt(rows), "utf-8")
    checks = [{"rule": "lines", "severity": "fail" if failed else "pass", "msg": "; ".join(failed) if failed else f"{len(rows)} of {len(lines)} lines read, {t:.1f} s in all"}]
    v = _version(store, it, voice, {"folder": out.name, "report": _tally(checks), "files": [r["file"] for r in rows] + ["lines.srt"], "lines": rows}, "voice")
    save(store, it)
    stage("voice", "done", f"{len(rows)} lines")
    return {"item": iid, "version": v["v"], "ok": not failed}
