"""Deck Studio: a local web app on top of the engine. Ask, answer a few questions, get a governed deck.

    python -m deck_engine studio [--port 8795]       then open http://127.0.0.1:8795

Projects live in DECK_STUDIO_STORE (default ~/.deck-studio): project.json, data/<name>.json, refs/<id>/
(reference slides), notes/<id>/ (documents and pictures), photos/ (cover photos) and one folder per deck
version (spec.json, bound.json, report.json, panel.json, slides/NN.png, deck.pptx, deck.pdf). The store
also holds library/ (the house style learned from references and change requests) and settings.json. The flow: start (request, data, references) -> understand (one model call, or rules)
-> the user answers its questions in one go -> build (write, bind, check, repair, render).
The model key is read from the environment by model.py and never reaches this module's responses.
Binds 127.0.0.1 only: it is a single-user desktop tool, not a server.
"""
from __future__ import annotations

import base64
import copy
import json
import os
import re
import secrets
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import engine, schema, sources, story
from ..style import list_packs, load_pack
from ..util import IMAGE_POLICY
from . import autoconnect, build, connections, content, evidence, extract, formats, insight, kb, learn, library, model, needs, notes, ontology, pace, panel, photos, privacy, provider, refs, restyle, templates, understand
from . import data as D
from . import editor

VERSION = "0.7.0"
PROJECT_SETS = 96    # tables per project, raw sheets and tidy copies included ("select all my files")
PROJECT_FILES = 100  # documents and pictures per project
ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
ASSETS = os.environ.get("DECK_ENGINE_ASSETS") or str(ROOT.parent.parent / "assets")
EXAMPLES = ROOT.parent.parent / "examples"
STORE = Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
ID = re.compile(r"^[a-z0-9]{6,32}$")
POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("DECK_STUDIO_WORKERS", "4")))
RENDER = threading.Semaphore(1)   # one headless browser at a time keeps a laptop responsive
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()

STAGES = {
    "learn": [("read", "Read the original"), ("render", "Rebuild it with deck-engine"), ("compare", "Compare slide by slide")],
    "understand": [("data", "Read your files"), ("understand", "Understand the request and the data")],
    "build": [("data", "Read the data"), ("write", "Write the slides"), ("check", "Bind data, check figures and layout"),
              ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "outline": [("data", "Read the data"), ("outline", "Plan the storyline")],
    "design": [("data", "Read the data"), ("write", "Write the slides"), ("check", "Bind data, check figures and layout"),
               ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "render": [("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "many": [("render", "Lay out N decks"), ("files", "Build PowerPoint and PDF")],
    "alts": [("render", "Lay this slide out on every layout"), ("files", "Score each one")],
    "restyle": [("check", "Keep the words and figures, change the arrangement"), ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "edit": [("check", "Bind data, check figures and layout"), ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "revise": [("write", "Make the change"), ("check", "Bind data, check figures and layout"),
               ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
    "panel": [("read", "Read the deck and your files"), ("panel", "The panel reviews it")],
    "patch": [("check", "Bind data, check figures and layout"), ("render", "Lay out and render"), ("files", "Build PowerPoint and PDF")],
}
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".json"}


def _new_id() -> str:
    return secrets.token_hex(6)


def _now() -> float:
    return round(time.time(), 3)


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


# ---------------------------------------------------------------- projects

def _pdir(pid: str) -> Path:
    if not ID.match(pid or ""):
        raise HTTPException(404, {"error": "not found"})
    d = STORE / "projects" / pid
    if not (d / "project.json").is_file():
        raise HTTPException(404, {"error": "no such project"})
    return d


def _project(pid: str) -> dict:
    return _read(_pdir(pid) / "project.json")


def _save_project(pid: str, p: dict) -> None:
    p["updated"] = _now()
    _write(STORE / "projects" / pid / "project.json", p)


def _sets(pid: str) -> list[dict]:
    p = _project(pid)
    d = _pdir(pid) / "data"
    out = []
    for name in p.get("datasets") or []:
        ds = _read(d / f"{name}.json")
        if ds:
            out.append(ds)
    return out


def _provider_notes(usage: list[dict]) -> list[str]:
    """What a reader must know about who wrote it: recorded answers replayed, and whether they were ever checked."""
    fx = sorted({f for u in usage for f in u.get("fixtures") or []})
    if not fx:
        return []
    return [f"PROVIDER mock: {len(fx)} recorded answer(s) replayed" +
            (", SIMULATED (not checked against a real model)" if any(f.endswith("[SIMULATED]") for f in fx) else "")]


def _ddir(pid: str, did: str) -> Path:
    if not ID.match(did or ""):
        raise HTTPException(404, {"error": "not found"})
    d = _pdir(pid) / "decks" / did
    if not (d / "meta.json").is_file():
        raise HTTPException(404, {"error": "no such deck"})
    return d


def _find_deck(did: str) -> tuple[str, Path]:
    if not ID.match(did or ""):
        raise HTTPException(404, {"error": "not found"})
    for d in (STORE / "projects").glob(f"*/decks/{did}"):
        if (d / "meta.json").is_file():
            return d.parent.parent.name, d
    raise HTTPException(404, {"error": "no such deck"})


def _settings() -> dict:
    return _read(STORE / "settings.json", {}) or {}


def _opts(p: dict) -> dict:
    """Everything the deck call needs: the request, the understanding, the answers, the format, the look."""
    o = dict(p.get("brief") or {})
    req = p.get("request") or {}
    if req:
        und, answers = p.get("understanding"), p.get("answers") or {}
        st = understand.settle(und, answers, req)
        f = formats.get(st["format"]) or formats.get("review")
        o.update(brief=req.get("prompt") or o.get("brief", ""), format=st["format"], notes=st["notes"],
                 answers=understand.answers_text(und, answers), title=st["title"],
                 pack=req.get("pack") or f["pack"], density=req.get("density") or f["density"])
        for k in ("slides", "audience", "lang"):
            if st.get(k) and not o.get(k):
                o[k] = st[k]
        if req.get("lang") in ("zh", "en"):   # chosen on the start page: wins over what the prompt reads as
            o["lang"] = req["lang"]
        ref = (und or {}).get("reference")
        if ref and p.get("refs"):
            o["reference"] = ref
            acc = next((c for c in ref.get("palette") or [] if _usable_accent(c)), None)
            if req.get("mirror") and acc and not req.get("pack"):
                o["accent"] = acc
    else:
        o.update({k: v for k, v in (p.get("style") or {}).items() if v not in (None, "")})
    o["roles"] = model.info(_settings())["roles"]
    pid = p.get("id")
    o["project"] = pid or ""
    o["store"] = str(STORE)
    metas = _notes(pid, p) if pid else []
    if metas:
        root = _nroot(pid)
        o["files_raw"] = notes.all_text(root, metas)
        o["files_private"] = notes.private_of(metas)
        # passages with ids the deck cites; all of them when they fit, else a catalogue and search tools
        led = evidence.Ledger.from_notes(root, metas, o["files_private"])
        o["files_text"], o["files_complete"] = led.for_prompt(evidence.PROMPT_CHARS)
        o["files_brief"] = [_brief_of(m["name"], privacy.mask_text(notes.text_of(root, m), o["files_private"]))
                            for m in metas if notes.text_of(root, m).strip()][:8]
        o["notes_read"] = [{"name": m["name"], "kind": m["kind"],
                            "text": privacy.mask_text(notes.text_of(root, m), o["files_private"]),
                            "images": [str(x) for x in notes.images(root, m)]} for m in metas]
    if pid:   # what the files hold, read with no model: the model starts from it, the no-model writer uses it
        try:
            o["reading"] = ontology.summary(ontology.dossier(_sets(pid), o.get("notes_read") or []))
            o["files_text"] = o["reading"] + "\n\n" + (o.get("files_text") or "")
        except Exception:
            traceback.print_exc()
    parts = []
    if _settings().get("learn", True):
        parts.append(library.text(STORE, o.get("pack")))
    from . import private_style as PS
    kind = "doc" if o.get("kind") == "doc" else "deck"
    parts.append(PS.prompt_text(PS.load(), kind, o.get("lang") or "en"))
    text = "\n\n".join(p for p in parts if p)
    if text:
        o["learned"] = text
    return o


def _usable_accent(c: str) -> bool:
    """A reference colour that reads as an accent on a light page: not near white, black or grey."""
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", c or ""):
        return False
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hi, lo = max(r, g, b), min(r, g, b)
    return 0.15 < hi and lo < 0.85 and (hi - lo) > 0.25


def _deck_summary(pid: str, did: str) -> dict:
    d = _ddir(pid, did)
    meta = _read(d / "meta.json", {})
    rep = _read(d / "report.json", {})
    bound = _read(d / "bound.json", {})
    slides = []
    for s in rep.get("slides") or []:
        sl = (bound.get("slides") or [{}])[s["i"]] if s["i"] < len(bound.get("slides") or []) else {}
        slides.append({"i": s["i"], "score": s.get("score"), "layout": sl.get("layout"),
                       "title": sl.get("title", ""), "notes": sl.get("notes", ""), "issues": s.get("issues") or []})
    return {"id": did, "project": pid, "created": meta.get("created"), "kind": meta.get("kind"), "label": meta.get("label"),
            "parent": meta.get("parent"), "score": rep.get("score"), "fails": rep.get("fails", 0), "warns": rep.get("warns", 0),
            "ok": rep.get("ok", False), "slides": slides, "deck_issues": (rep.get("deck_issues") or []) + (rep.get("content_issues") or []),
            "score_layout": rep.get("score_layout"), "score_content": rep.get("score_content"),
            "style": bound.get("style") or {}, "title": (bound.get("meta") or {}).get("title", ""),
            "data": rep.get("data") or [], "untraced": rep.get("untraced") or [], "leaks": rep.get("leaks") or [],
            "evidence": rep.get("evidence"), "fallbacks": rep.get("pptx_fallbacks") or [], "usage": meta.get("usage") or [], "rounds": meta.get("rounds", 0),
            "notes": (meta.get("notes") or []) + _provider_notes(meta.get("usage") or []), "model": meta.get("model"), "provider": meta.get("provider") or "none", "rev": meta.get("rev", 0),
            "files": sorted(k for k in ("deck.pptx", "deck.pdf", "contact.png", "spec.json") if (d / k).is_file())}


# ---------------------------------------------------------------- jobs

def _job(kind: str, pid: str, label: str) -> dict:
    j = {"id": _new_id(), "kind": kind, "project": pid, "label": label, "status": "running", "created": _now(),
         "stages": [{"key": k, "label": t, "state": "pending", "detail": "", "ms": None} for k, t in STAGES[kind]],
         "result": None, "error": None}
    with LOCK:
        JOBS[j["id"]] = j
        old = sorted(JOBS.values(), key=lambda x: x["created"])[:-200]
        for x in old:
            JOBS.pop(x["id"], None)
    return j


def _stager(j: dict):
    starts: dict[str, float] = {}

    def stage(key, state, detail=""):
        with LOCK:
            for s in j["stages"]:
                if s["key"] == key:
                    if state == "running" and key not in starts:
                        starts[key] = time.time()
                    if state in ("done", "error", "skipped") and key in starts:
                        s["ms"] = round((time.time() - starts[key]) * 1000)
                    s["state"] = state
                    if detail or state != "running":
                        s["detail"] = detail
    return stage


def _progress(stage, key):
    last = [0.0]

    def cb(chars):
        if time.time() - last[0] > 0.4:
            last[0] = time.time()
            stage(key, "running", f"writing: {chars:,} characters")
    return cb


def _launch(j: dict, fn, *a):
    stage = _stager(j)

    def run():
        try:
            j["result"] = fn(stage, *a)
            j["status"] = "done"
        except (model.ModelError, build.BuildError, D.DataInputError, sources.DataError, engine.SpecError, learn.LearnError) as e:
            msg = "; ".join(e.errors[:6]) if hasattr(e, "errors") else str(e)
            _fail(j, stage, msg)
        except Exception as e:  # keep the app up; the trace goes to the console, not the browser
            traceback.print_exc()
            _fail(j, stage, f"unexpected error: {type(e).__name__}: {str(e)[:300]}")
    POOL.submit(pace.heard(j, run))
    return {"job": j["id"]}


def _fail(j, stage, msg):
    with LOCK:
        for s in j["stages"]:
            if s["state"] == "running":
                s["state"], s["detail"] = "error", msg
                break
        else:
            pend = next((s for s in j["stages"] if s["state"] == "pending"), None)
            if pend:
                pend["state"], pend["detail"] = "error", msg
        j["status"], j["error"] = "error", msg


# ---------------------------------------------------------------- work

def _render_version(stage, pid: str, spec: dict, bound: dict, extra: dict, best_of: int = 0) -> dict:
    """bound spec -> a new deck version folder with PNGs, PPTX, PDF and the report."""
    did = _new_id()
    out = STORE / "projects" / pid / "decks" / did
    choice = _project(pid).get("photo")
    bound = photos.apply(bound, choice, _photo_path(pid, choice), _pack_photo((bound.get("style") or {}).get("pack")))
    stage("render", "running", f"trying {best_of} compositions per slide" if best_of > 1 else "")
    with RENDER:
        chosen = bound
        if best_of > 1:
            chosen, _ = engine.best_of(bound, k=best_of, base_dir=ASSETS)
        stage("render", "done")
        stage("files", "running")
        res = engine.render(chosen, formats=("png", "pptx", "pdf"), out_dir=out, base_dir=ASSETS)
    rep = res["report"]
    if extra.get("prov"):
        rep["data"] = extra["prov"]
    build.add_untraced(rep, extra.get("untraced") or [])
    build.add_leaks(rep, extra.get("leaks") or [])
    content.apply(rep, extra.get("content"))   # what the slides say counts in the score, not only how they sit
    build.add_evidence(rep, extra.get("evidence"))   # quotes and file figures checked against cited passages
    rep["story"] = story.check(chosen)
    _write(out / "report.json", rep)
    _write(out / "spec.json", spec)
    _write(out / "bound.json", chosen)
    p = _project(pid)
    meta = {"created": _now(), "kind": extra.get("kind"), "label": extra.get("label"), "parent": extra.get("parent"),
            "usage": extra.get("usage") or [], "rounds": extra.get("rounds", 0), "notes": extra.get("notes") or [],
            "untraced": extra.get("untraced") or [], "prov": extra.get("prov") or [], "leaks": extra.get("leaks") or [],
            "content": extra.get("content"), "evidence": extra.get("evidence"),
            "model": (extra.get("usage") or [{}])[-1].get("model") if extra.get("usage") else None,
            "provider": next((u.get("provider") for u in reversed(extra.get("usage") or []) if u.get("provider")), "none"),
            "rev": len(p.get("decks") or []) + 1}
    _write(out / "meta.json", meta)
    p.setdefault("decks", []).append(did)
    p["current"] = did
    if not p.get("title"):
        p["title"] = (chosen.get("meta") or {}).get("title", "")
    _save_project(pid, p)
    stage("files", "done", f"score {rep.get('score')}, {rep.get('fails', 0)} fail(s)")
    return {"deck": did}


def _do_outline(stage, pid: str):
    stage("data", "running")
    p, sets = _project(pid), _sets(pid)
    o = _opts(p)
    if not (o.get("brief") or "").strip() and not sets:
        raise build.BuildError("write a brief or add data first")
    stage("data", "done", f"{len(sets)} dataset(s), {sum(len(s['rows']) for s in sets):,} rows")
    stage("outline", "running", "the model is planning" if model.available() else "no model key: one claim per table, read off the data")
    if not model.available() and p.get("template"):   # no key: planning again restores the template's storyline
        plan, usage = templates.instantiate(p["template"])["outline"], {"model": None}
    else:
        plan, usage = build.outline(o, sets, progress=_progress(stage, "outline"))
    p = _project(pid)
    p["outline"] = plan
    p["title"] = plan.get("title") or p.get("title", "")
    _save_project(pid, p)
    stage("outline", "done", f"{len(plan['slides'])} slides")
    return {"outline": plan, "usage": usage}


def _do_design(stage, pid: str, best_of: int, use_model: bool = True, anyway: bool = False, answers: dict | None = None):
    stage("data", "running")
    p, sets = _project(pid), _sets(pid)
    o = _opts(p)
    o.update(generate_anyway=anyway, needs_answers=_clean_needs(answers))
    if p.get("template"):
        o["needs"] = "off"   # a starter template brings its own data and storyline: nothing to ask
    stage("data", "done", f"{len(sets)} dataset(s)")
    res = build.design(o, sets, p.get("outline"), stage=stage, progress=_progress(stage, "write"),
                       recipe=p.get("recipe"), use_model=use_model)
    if res.get("blocked"):   # the questions go back to the caller; no deck is made from a thin brief
        return {"deck": None, "needs": res["needs"]}
    label = "Generated" if model.available() and use_model else ("From the template" if p.get("recipe") and build.has_refs(p.get("outline")) else "Laid out, no model")
    return _render_version(stage, pid, res["spec"], res["bound"], {**res, "kind": "design", "label": label}, best_of)


def _do_edit(stage, pid: str, did: str, slide: int, edits: list[dict]):
    """Text changed in place on one slide: no model, the same binding, figure guard and governance."""
    d = _ddir(pid, did)
    spec, old, meta = _read(d / "spec.json"), _read(d / "bound.json", {}), _read(d / "meta.json", {})
    stage("check", "running")
    new, changed = build.edit_slide(spec, old, slide, edits)
    if not changed:
        raise build.BuildError("nothing changed: edit a field, then save")
    p = _project(pid)
    o = _opts(p)
    o.update({k: v for k, v in (old.get("style") or {}).items() if k in ("pack", "density", "seed")})
    res = build.problems(new, o, _sets(pid))
    if res["stage"] != "checked":
        raise build.BuildError("; ".join(res["errors"][:5]))
    bound = res["bound"]
    for i, s in enumerate(bound.get("slides") or []):   # keep the composition each slide had
        prev = (old.get("slides") or [])[i] if i < len(old.get("slides") or []) else {}
        if prev.get("seed") is not None:
            s["seed"] = prev["seed"]
    stage("check", "done", build._summ(res))
    return _render_version(stage, pid, new, bound, {**build._pick(res), "kind": "edit", "parent": did,
                                                     "label": f"Edited slide {slide + 1}", "notes": meta.get("notes"),
                                                     "usage": [], "rounds": 0})


def _tpl_files(ref: str) -> tuple[Path, dict]:
    """A template ref -> (blank picture on disk, slot spec). hub/<id>/<n> is fetched once into the store."""
    if ref.startswith("local/"):
        return kb.local_files(STORE, ref)
    parts = ref.split("/")
    if len(parts) != 3 or parts[0] != "hub" or not re.fullmatch(r"[a-f0-9]{6,40}", parts[1]) or not parts[2].isdigit():
        raise build.BuildError("bad template ref")
    cache = STORE / "kb-cache" / parts[1]
    pic = cache / f"p{int(parts[2]):03d}.blank.jpg"
    spec_f = pic.with_name(f"p{int(parts[2]):03d}.json")
    if not (pic.is_file() and spec_f.is_file()):
        got, spec = kb.template(parts[1], int(parts[2]), cache)
        got.replace(pic)
        _write(spec_f, spec)
    return pic, _read(spec_f)


def _do_alts(stage, pid: str, did: str, n: int):
    """The slide on every content layout in one render; each one scored by the same governance."""
    d = _ddir(pid, did)
    bound = _read(d / "bound.json")
    slide = (bound.get("slides") or [])[n]
    alts = restyle.alternatives(slide)
    if not alts:
        raise build.BuildError("this slide has no blocks: try a KB template instead")
    stage("render", "running", f"{len(alts)} layouts")
    tmp = {k: v for k, v in bound.items() if k != "slides"}
    tmp["slides"] = [{k: v for k, v in a.items() if k != "_alt"} for a in alts]
    out = d / "alts" / str(n)
    with RENDER:
        res = engine.render(tmp, formats=("png",), out_dir=out, base_dir=ASSETS)
    stage("render", "done")
    stage("files", "running")
    rows = []
    for i, a in enumerate(alts):
        sr = next((x for x in res["report"].get("slides") or [] if x.get("i") == i), {})
        iss = sr.get("issues") or []
        rows.append({"layout": a["_alt"], "png": f"{i + 1:02d}.png", "score": sr.get("score"),
                     "fails": sum(1 for x in iss if x.get("severity") == "fail"),
                     "warns": sum(1 for x in iss if x.get("severity") == "warn"),
                     "current": a["_alt"] == (slide.get("layout") or "auto")})
    rows.sort(key=lambda r: (r["fails"], -(r["score"] or 0)))
    _write(out / "alts.json", rows)
    stage("files", "done", f"best: {rows[0]['layout']} ({rows[0]['score']})")
    return {"alts": rows}


def _do_restyle(stage, pid: str, did: str, n: int, change: dict):
    """One slide re-arranged: another layout, a KB template, or boxes the user dragged. Words and figures stay."""
    d = _ddir(pid, did)
    spec, bound, meta = _read(d / "spec.json"), _read(d / "bound.json"), _read(d / "meta.json", {})
    stage("check", "running")
    old = bound["slides"][n]
    note = ""
    try:
        if change.get("layout"):
            new, label = restyle.layout(old, change["layout"]), f"Slide {n + 1} on layout {change['layout']}"
        elif change.get("template"):
            pic, tpl = _tpl_files(change["template"])
            new = restyle.to_canvas(old, tpl, pic, keep_chart=change.get("keep_chart", True))
            left = new.pop("_unplaced", {})
            if left:
                note = "not placed (template has fewer slots): " + "; ".join(f"{k} {len(v)}" for k, v in left.items())
            label = f"Slide {n + 1} on template {tpl.get('archetype') or change['template'].split('/')[-2]}"
        elif change.get("boxes") is not None:
            new, label = restyle.move(old, change["boxes"]), f"Slide {n + 1} arranged by hand"
        else:
            raise build.BuildError("say layout, template or boxes")
    except ValueError as e:
        raise build.BuildError(str(e))
    bound["slides"][n] = new
    raw = dict(spec["slides"][n])   # same key order, so the edit fields stay where they were
    for k in ("layout", "boxes", "image", "template"):
        if k in new:
            raw[k] = new[k]
        else:
            raw.pop(k, None)
    if new.get("layout") == "canvas":
        raw.pop("blocks", None)   # the canvas holds the words and charts itself
    spec["slides"][n] = raw
    errs = schema.validate(bound)
    if errs:
        raise engine.SpecError(errs)
    stage("check", "done", note)
    notes = list(meta.get("notes") or []) + ([note] if note else [])
    return _render_version(stage, pid, spec, bound, {"kind": "restyle", "label": label, "parent": did,
                                                     "untraced": meta.get("untraced"), "prov": meta.get("prov"),
                                                     "leaks": meta.get("leaks"), "content": meta.get("content"),
                                                     "evidence": meta.get("evidence"), "notes": notes})


def _bind_for(pid: str):
    """spec -> the spec as the renderer sees it (data bound), for the editor's quick check."""
    sets = _sets(pid)

    def bind(spec):
        return build.bind(spec, sets)[0]
    return bind


def _patched(pid: str, did: str, ops: list[dict]) -> dict:
    """The version's spec with the ops applied, checked as the renderer will see it. Raises PatchError."""
    spec = _read(_ddir(pid, did) / "spec.json")
    new = editor.apply(spec, ops)
    errs = editor.check(new, _bind_for(pid))
    if errs:
        raise editor.PatchError(errs)
    return new


def _do_patch(stage, pid: str, did: str, ops: list[dict], label: str):
    """One editor change (hand or AI): the patch on spec.json, the same binding, figure guard and
    governance as every build, then a new version. Seeds follow slides that moved."""
    d = _ddir(pid, did)
    spec, old, meta = _read(d / "spec.json"), _read(d / "bound.json", {}), _read(d / "meta.json", {})
    stage("check", "running")
    try:
        new = editor.apply(editor.tag_slides(spec), ops)
    except editor.PatchError as e:
        raise build.BuildError("; ".join(e.errors[:5]))
    origin = editor.untag(new)
    p = _project(pid)
    o = _opts(p)
    o.update({k: v for k, v in (old.get("style") or {}).items() if k in ("pack", "density", "seed")})
    o.update({k: v for k, v in (new.get("style") or {}).items() if k in ("pack", "density")})
    res = build.problems(new, o, _sets(pid))
    if res["stage"] != "checked":
        raise build.BuildError("; ".join(res["errors"][:5]))
    bound = res["bound"]
    prev = old.get("slides") or []
    for s, k in zip(bound.get("slides") or [], origin):   # keep the composition each slide had
        if k is not None and k < len(prev) and prev[k].get("seed") is not None and s.get("seed") is None:
            s["seed"] = prev[k]["seed"]
    stage("check", "done", build._summ(res))
    return _render_version(stage, pid, new, bound, {**build._pick(res), "kind": "patch", "parent": did,
                                                     "label": label or "Edited", "notes": meta.get("notes"),
                                                     "usage": [], "rounds": 0})


def _rroot(pid: str) -> Path:
    return _pdir(pid) / "refs"


def _refs(pid: str, p: dict | None = None) -> list[dict]:
    p = p or _project(pid)
    out = [m for m in (refs.load(_rroot(pid), rid) for rid in p.get("refs") or []) if m]
    for m in out:   # rebuilt and compared already (learn.run wrote its report)
        m["learned"] = (_rroot(pid) / m["id"] / "learn" / "report.json").is_file()
    return out


def _nroot(pid: str) -> Path:
    return _pdir(pid) / "notes"


def _notes(pid: str, p: dict | None = None) -> list[dict]:
    p = p or _project(pid)
    return [m for m in (notes.load(_nroot(pid), nid) for nid in p.get("notes") or []) if m]


def _brief_of(name: str, text: str) -> dict:
    """A file as a no-model section: its heading line as the title when it has one, the rest as body."""
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    first = lines[0].lstrip("# ").strip() if lines else ""
    if len(lines) > 1 and 3 <= len(first) <= 80 and not first.endswith((".", "。", ";", "；")):
        return {"title": first, "body": "\n".join(lines[1:])[:600]}
    return {"title": name, "body": text.strip()[:600]}


def _looks_tabular(blob: bytes) -> bool:
    """A .txt is a table when most of its lines split into the same number (2+) of columns by tab,
    comma or semicolon; prose with a stray comma is notes."""
    lines = [ln for ln in blob[:200_000].decode("utf-8-sig", "replace").splitlines() if ln.strip()][:200]
    if len(lines) < 3:
        return False
    for sep in ("\t", ",", ";"):
        counts = [ln.count(sep) for ln in lines]
        head = counts[0]
        if head >= 1 and sum(c == head for c in counts) >= 0.8 * len(counts):
            return True
    return False


def _pack_photo(pack: str | None) -> bool:
    try:
        return bool((load_pack(pack or "huawei-red").get("hero") or {}).get("photo"))
    except Exception:
        return False


def _photo_path(pid: str, choice: dict | None) -> Path | None:
    if not choice or choice.get("mode") != "chosen" or not re.fullmatch(r"[a-z]{2}-[0-9a-z]{1,24}", choice.get("id") or ""):
        return None
    return _pdir(pid) / "photos" / f"{choice['id']}-full.jpg"


def _find_photos(pid: str, query: str) -> list[dict]:
    """Search, keep the options on the project, cache each thumbnail locally."""
    items = photos.search(query, 6)
    d = _pdir(pid) / "photos"
    for it in items:
        f = d / f"{it['id']}-thumb.jpg"
        if not f.is_file():
            try:
                photos.save(it["thumb"], f, max_w=480)
            except photos.PhotoError:
                continue
        it["thumb_url"] = f"/api/projects/{pid}/photos/{it['id']}-thumb.jpg"
    items = [it for it in items if it.get("thumb_url")]
    p = _project(pid)
    known = {it["id"]: it for it in (p.get("photo_options") or [])}
    known.update({it["id"]: it for it in items})
    p["photo_options"] = list(known.values())[-30:]
    _save_project(pid, p)
    return items


def _sets_of(pid: str, names: list[str]) -> list[dict]:
    d = _pdir(pid) / "data"
    return [ds for ds in (_read(d / f"{n}.json") for n in names) if ds]


def _do_understand(stage, pid: str):
    stage("data", "running")
    p, sets = _project(pid), _sets(pid)
    metas = _refs(pid, p)
    req = p.get("request") or {}
    if not (req.get("prompt") or "").strip() and not sets:
        raise build.BuildError("say what the deck is for, or add data")
    stage("data", "done", f"{len(sets)} table(s)" + (f", {len(metas)} reference deck(s)" if metas else ""))
    role = model.info(_settings())["roles"]["understand"]
    stage("understand", "running", f"Claude is reading ({role['model']}, {role['effort']})" if model.available()
          else "no model key: reading by rules")
    nmetas = _notes(pid, p)
    result, usage = understand.run(req, sets, _rroot(pid), metas, role, progress=_progress(stage, "understand"),
                                   note_root=_nroot(pid), note_metas=nmetas)
    for f in result.get("files") or []:
        if f.get("read"):
            notes.set_read(_nroot(pid), f["file"], f["read"])
        f.pop("read", None)   # the transcript stays with the file, masked when it goes to a model
    if metas and result.get("reference"):
        library.add_reference(STORE, result["reference"], metas)
    made, drop, fixes = understand.apply(result, sets)
    p = _project(pid)
    names = [n for n in p.get("datasets") or [] if n not in drop]
    for n in drop:
        (_pdir(pid) / "data" / f"{n}.json").unlink(missing_ok=True)
    for ds in made:
        _write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
        names.append(ds["name"])
    p["datasets"] = names
    about = {d["dataset"]: d["about"] for d in result.get("data") or [] if d.get("about")}
    current = _sets_of(pid, names)
    for ds in current:
        if about.get(ds["name"]) and not ds.get("about"):
            ds["about"] = about[ds["name"]]
            _write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
    for ds in understand.mark_raw(current):
        _write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
    result["notes"] = fixes
    result["made"] = [ds["name"] for ds in made]
    result["by"] = usage.get("model")
    p["understanding"], p["answers"] = result, {}
    fmt = req.get("format") or result["deck"].get("format")
    pack = req.get("pack") or (formats.get(fmt) or {}).get("pack")
    if not p.get("photo"):
        # The pack photo (a parachutist, CC0) reads as a first jump: a probation defence. On every other deck it was
        # the same picture whatever the topic, so they start with the pack's own drawn cover art, which varies by
        # seed; the photo panel still offers the pack photo and a search.
        p["photo"] = {"mode": "pack" if _pack_photo(pack) and fmt == "defense" else "none"}
    p["title"] = p.get("title") or result["deck"].get("title") or ""
    p["usage"] = (p.get("usage") or [])[-20:] + [usage]
    _save_project(pid, p)
    q = result.get("photo") or ""
    if q and os.environ.get("DECK_STUDIO_PHOTOS", "1") != "0":
        try:
            result["photos"] = _find_photos(pid, q)
            if not result["photos"]:
                result["photo_note"] = f'No free photo came back for "{q}". Search other words.'
        except photos.PhotoError as e:
            result["photos"], result["photo_note"] = [], str(e)
        p = _project(pid)
        p["understanding"] = result
        _save_project(pid, p)
    stage("understand", "done", f"{len(result['questions'])} question(s)" + (f", {len(made)} table(s) mapped" if made else ""))
    return {"understanding": result}


def _clean_needs(answers: dict | None) -> dict:
    return {str(k)[:40]: str(v)[:4000] for k, v in (answers or {}).items() if str(v).strip()}


def _do_build(stage, pid: str, best_of: int, anyway: bool = False, answers: dict | None = None):
    stage("data", "running")
    p, sets = _project(pid), _sets(pid)
    o = _opts(p)
    o.update(generate_anyway=anyway, needs_answers=_clean_needs(answers))
    stage("data", "done", f"{len([s for s in sets if s.get('role') != 'raw'])} table(s), format {o.get('format')}")
    res = build.design(o, sets, p.get("outline"), stage=stage, progress=_progress(stage, "write"))
    if res.get("blocked"):
        return {"deck": None, "needs": res["needs"]}
    p = _project(pid)
    p["style"] = {**(p.get("style") or {}), "pack": o.get("pack"), "density": o.get("density")}
    _save_project(pid, p)
    return _render_version(stage, pid, res["spec"], res["bound"], {**res, "kind": "build", "label": "Generated"}, best_of)


def _many_n(v) -> int:
    from .many import ManyError, clamp_n
    try:
        return clamp_n(3 if v is None else v)
    except ManyError as e:
        raise HTTPException(422, {"error": str(e)}) from None


def _many_mode(v) -> str:
    mode = str(v or "reseed").strip().lower()
    if mode not in ("reseed", "styles"):
        raise HTTPException(422, {"error": "mode is reseed or styles"})
    return mode


def _do_many(stage, pid: str, did: str, n: int, mode: str):
    """N decks from this one: same style with a new seed, or one pack per deck. No model."""
    from .many import deal
    d = _ddir(pid, did)
    spec, bound, meta = _read(d / "spec.json"), _read(d / "bound.json"), _read(d / "meta.json", {})
    base = bound or spec
    seed = (base.get("style") or {}).get("seed", 1)
    specs = deal(base, n, mode, seed)
    ids = []
    extra = {"kind": "many", "parent": did, "untraced": meta.get("untraced"), "prov": meta.get("prov"),
             "leaks": meta.get("leaks"), "content": meta.get("content"),
             "evidence": meta.get("evidence"), "notes": meta.get("notes")}
    for i, sp in enumerate(specs):
        stage("render", "running", f"{i + 1} of {len(specs)}")
        pack = (sp.get("style") or {}).get("pack") or ""
        sd = (sp.get("style") or {}).get("seed")
        got = _render_version(stage, pid, sp, sp, {**extra, "label": f"Many {mode} {i + 1}/{len(specs)} ({pack}, seed {sd})"}, 0)
        ids.append(got["deck"])
    return {"deck": ids[-1], "decks": ids, "n": len(ids), "mode": mode}


def _do_rerender(stage, pid: str, did: str, change: dict):
    d = _ddir(pid, did)
    spec, bound, meta = _read(d / "spec.json"), _read(d / "bound.json"), _read(d / "meta.json", {})
    for s in bound.get("slides") or []:
        s.pop("seed", None)
    st = bound.setdefault("style", {})
    spec.setdefault("style", {})
    label = []
    if change.get("seed") is not None:
        st["seed"] = spec["style"]["seed"] = change["seed"]
        label.append(f"Shuffled (seed {change['seed']})")
    if change.get("pack"):
        st["pack"] = spec["style"]["pack"] = change["pack"]
        label.append(f"Style {change['pack']}")
    if change.get("density"):
        st["density"] = spec["style"]["density"] = change["density"]
        label.append(f"Density {change['density']}")
    font = change.get("font_ea")
    if font in ("Microsoft YaHei", "Noto Sans SC", "SimSun", "Arial", "Calibri"):
        for target in (st, spec["style"]):
            brand = target.get("brand") if isinstance(target.get("brand"), dict) else {}
            brand = {**brand, "font_ea": font, "font": brand.get("font") or "Arial"}
            target["brand"] = brand
        label.append(f"Font {font}")
    errs = schema.validate(bound)
    if errs:
        raise engine.SpecError(errs)
    return _render_version(stage, pid, spec, bound, {"kind": "render", "label": ", ".join(label) or "Re-rendered",
                                                     "parent": did, "untraced": meta.get("untraced"), "prov": meta.get("prov"),
                                                     "leaks": meta.get("leaks"), "content": meta.get("content"),
                                                     "evidence": meta.get("evidence"), "notes": meta.get("notes")},
                           int(change.get("best_of") or 0))


def _do_revise(stage, pid: str, did: str, instruction: str, slide: int | None, best_of: int):
    d = _ddir(pid, did)
    spec = _read(d / "spec.json")
    p = _project(pid)
    o = _opts(p)
    o.update({k: v for k, v in (_read(d / "bound.json", {}).get("style") or {}).items() if k in ("pack", "density", "seed")})
    if instruction.strip():
        res = build.revise(o, _sets(pid), spec, instruction, slide, stage=stage, progress=_progress(stage, "write"))
        label = f"Revised: {instruction.strip()[:60]}"
        if not instruction.startswith("Apply the review panel"):
            library.add_change(STORE, instruction, o.get("format"), o.get("pack"))
        else:
            label = "Panel fixes applied"
    else:  # "fix the problems": the repair loop from the current spec
        stage("write", "done", "no change requested: repairing")
        stage("check", "running")
        res = _repair_only(o, _sets(pid), spec, stage)
        label = "Repaired"
    return _render_version(stage, pid, res["spec"], res["bound"],
                           {**res, "kind": "revise", "label": label, "parent": did}, best_of)


def _do_panel(stage, pid: str, did: str):
    d = _ddir(pid, did)
    bound, rep = _read(d / "bound.json", {}), _read(d / "report.json", {})
    p = _project(pid)
    o = _opts(p)
    stage("read", "running")
    files = o.get("files_text") or ""
    stage("read", "done", f"{len(bound.get('slides') or [])} slides" + (f", {len(_notes(pid, p))} file(s)" if files else ""))
    role = model.info(_settings())["roles"]["review"]
    stage("panel", "running", f"Claude as the panel ({role['model']}, {role['effort']})" if model.available()
          else "no model key: reviewing by rules")
    res, usage = panel.review(bound, rep, o.get("format"), files, d / "slides", role, brief=o.get("brief", ""),
                              progress=_progress(stage, "panel"))
    res["model"] = usage.get("model")
    res["created"] = _now()
    _write(d / "panel.json", res)
    stage("panel", "done", f"{res['score']}/100, {res['verdict']}")
    return {"panel": res}


def _repair_only(o, sets, spec, stage):
    res = build.problems(spec, o, sets)
    if not build.needs_repair(res):
        stage("check", "done", "nothing to repair")
        return {"spec": spec, **build._pick(res), "usage": [], "rounds": 0, "notes": []}
    if not model.available():
        raise build.BuildError("repairing needs a provider (OPENVAULT_KEY, DEEPSEEK_API_KEY or DASHSCOPE_API_KEY, or DECK_STUDIO_CURSOR=1 with CURSOR_API_KEY)")
    lines = build.repair_lines(res)
    return build.revise(o, sets, spec, "Fix these problems the checker found:\n" + "\n".join(f"- {x}" for x in lines[:60]),
                        None, stage=lambda *a, **k: stage(*a, **k) if a[0] != "write" else None)


# ---------------------------------------------------------------- format previews

def format_preview(fmt: str, pack: str, n: int) -> Path | None:
    """The example slides of a format in a pack, rendered once and cached. The file name carries a hash
    of the example spec, so a changed example is never served stale."""
    import hashlib
    spec = formats.preview_spec(fmt, pack)
    h = hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]
    out = STORE / "previews" / f"{fmt}-{pack}-{h}-{n}.png"
    if out.is_file():
        return out
    with RENDER:
        if out.is_file():
            return out
        res = engine.render(spec, formats=("png",), base_dir=ASSETS)
        for k in range(len(spec["slides"])):
            f = STORE / "previews" / f"{fmt}-{pack}-{h}-{k}.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(_small(res["files"][f"slides/{k + 1:02d}.png"]))
    return out if out.is_file() else None


def _small(png: bytes, w=640) -> bytes:
    import io

    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    return b.getvalue()


def template_preview(tid: str) -> Path | None:
    """The template's answer slide, rendered once from its sample data (no model) and kept."""
    f = templates.TDIR / tid / "template.json"
    if not f.is_file():
        return None
    out = STORE / "previews" / f"tpl-{tid}-{int(f.stat().st_mtime)}.png"
    if out.is_file():
        return out
    t = templates.instantiate(tid)
    opts = {**t["brief"], **t["style"]}
    spec, _ = build.recipe_spec(t["recipe"], t["outline"], opts, t["datasets"])
    bound, _, _ = build.bind(spec, t["datasets"])
    one = {**bound, "slides": [bound["slides"][1 if len(bound["slides"]) > 1 else 0]]}
    with RENDER:
        if out.is_file():
            return out
        res = engine.render(one, formats=("png",), base_dir=ASSETS)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(_small(res["files"]["slides/01.png"]))
    return out


def _prewarm():
    for k in formats.ORDER:
        try:
            format_preview(k, formats.FORMATS[k]["pack"], 0)
        except Exception:
            traceback.print_exc()
    for tid in templates.ids():
        try:
            template_preview(tid)
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------- HTTP

class Brief(BaseModel):
    brief: str = Field("", max_length=20000)
    audience: str = Field("", max_length=300)
    lang: str | None = None
    source: str = Field("", max_length=300)
    slides: int | None = Field(None, ge=3, le=40)


class Style(BaseModel):
    pack: str | None = None
    density: str | None = None
    seed: int | str | None = None


class Upload(BaseModel):
    filename: str = Field(..., max_length=200)
    b64: str


class Paste(BaseModel):
    text: str = Field(..., max_length=4_000_000)
    name: str = Field("", max_length=80)


class ClawAsk(BaseModel):
    text: str = Field("", max_length=2000)


class ClawNote(BaseModel):
    note: str = Field("", max_length=2000)


class Outline(BaseModel):
    title: str = ""
    answer: str = ""
    slides: list[dict]


class Design(BaseModel):
    best_of: int = Field(3, ge=0, le=6)
    mode: str = Field("auto", pattern="^(auto|layout)$")   # layout: no model call even with a key
    generate_anyway: bool = False                          # skip the needs questions: gaps become marked placeholders
    needs_answers: dict = Field(default_factory=dict)      # {section id: the user's reply to a needs question}


class FromTemplate(BaseModel):
    generate: bool = True
    best_of: int = Field(0, ge=0, le=6)


class SkillName(BaseModel):
    name: str = Field(..., min_length=2, max_length=48)


class Edit(BaseModel):
    slide: int = Field(..., ge=0, le=80)
    edits: list[dict] = Field(..., min_length=1, max_length=60)


class Start(BaseModel):
    prompt: str = Field("", max_length=20000)
    format: str | None = None
    pack: str | None = None
    density: str | None = None
    mirror: bool = False
    lang: str | None = Field(None, pattern="^(zh|en)$")   # the deck's language; None reads it from the prompt and files


class Build(BaseModel):
    answers: dict = Field(default_factory=dict)
    format: str | None = None
    pack: str | None = None     # "" means the format's own look
    best_of: int = Field(2, ge=0, le=6)
    generate_anyway: bool = False
    needs_answers: dict = Field(default_factory=dict)


class NeedsReq(BaseModel):
    """Ask what a document needs before generating it. A project id reads its brief, files and tables."""
    brief: str = Field("", max_length=20000)
    files: list[dict] = Field(default_factory=list, max_length=60)    # {name, text?, kind?}
    tables: list[dict] = Field(default_factory=list, max_length=40)   # {name, columns: [...], rows?: n}
    project: str | None = None
    usecase: str | None = Field(None, max_length=40)
    answers: dict = Field(default_factory=dict)
    lang: str | None = Field(None, pattern="^(zh|en)$")


class Role(BaseModel):
    model: str | None = Field(None, max_length=60)
    effort: str | None = Field(None, max_length=10)


class Settings(BaseModel):
    understand: Role | None = None
    write: Role | None = None
    review: Role | None = None
    learn: bool | None = None
    many_n: int | None = Field(None, ge=1, le=8)
    many_mode: str | None = Field(None, max_length=12)


class ManyIn(BaseModel):
    n: int | None = Field(None, ge=1, le=8)
    mode: str | None = Field(None, max_length=12)


class ProviderModel(BaseModel):
    id: str = Field(..., max_length=120)
    max_tokens: int = Field(32768, ge=256, le=1_000_000)
    type: str = Field("chat", max_length=20)


class KBLink(BaseModel):
    url: str | None = Field(None, max_length=300)
    token: str | None = Field(None, max_length=400)


class CurlIn(BaseModel):
    text: str = Field(..., max_length=60_000)
    save_key: bool = True


class ProviderIn(BaseModel):
    kind: str = Field(..., max_length=20)
    base: str = Field("", max_length=300)
    proxy: bool = False
    models: list[ProviderModel] = Field(default_factory=list, max_length=40)
    model: str = Field("", max_length=120)
    vision: str = Field("", max_length=120)
    fallback: list[str] = Field(default_factory=list, max_length=10)


class ProvidersIn(BaseModel):
    active: str | None = Field(None, max_length=20)
    providers: list[ProviderIn] = Field(default_factory=list, max_length=8)


class KeyIn(BaseModel):
    key: str = Field("", max_length=4000)
    slot: str = Field("", pattern="^(max|def|free|)$")


class ConnectIn(BaseModel):
    base: str = Field("", max_length=300)
    keys: dict[str, str] = Field(default_factory=dict, max_length=4)       # box (free, def, max) -> key; only the ones typed now
    paste: str = Field("", max_length=12000)                               # one or several plaza keys without a label
    proxy: bool | None = None


class PickIn(BaseModel):
    model: str = Field("", max_length=120)          # empty: the studio chooses again


class ExternalIn(BaseModel):
    base: str = Field(..., max_length=300)
    key: str = Field("", max_length=4000)
    use: bool = False


class TestIn(BaseModel):
    provider: ProviderIn
    model: str | None = Field(None, max_length=120)


class PhotoChoice(BaseModel):
    mode: str = Field(..., pattern=r"^(pack|none|chosen)$")
    id: str | None = Field(None, max_length=40)


class PanelFix(BaseModel):
    picks: list[int] | None = None
    best_of: int = Field(0, ge=0, le=6)


class Restyle(BaseModel):
    slide: int = Field(..., ge=0, le=80)
    layout: str | None = Field(None, max_length=30)
    template: str | None = Field(None, max_length=200)
    boxes: list[dict] | None = Field(None, max_length=120)
    keep_chart: bool = True


class Patch(BaseModel):
    ops: list[dict] = Field(..., min_length=1, max_length=editor.MAX_OPS)
    label: str = Field("", max_length=120)


class Chat(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=4000)
    slide: int | None = Field(None, ge=0, le=80)


class Rerender(BaseModel):
    seed: int | str | None = None
    pack: str | None = None
    density: str | None = None
    font_ea: str | None = Field(None, max_length=40)
    best_of: int = Field(0, ge=0, le=6)


class Revise(BaseModel):
    instruction: str = Field("", max_length=4000)
    slide: int | None = Field(None, ge=0, le=80)
    best_of: int = Field(0, ge=0, le=6)


def create_app() -> FastAPI:
    IMAGE_POLICY.update(confine=True, remote=False)
    sources.POLICY["server"] = True
    (STORE / "projects").mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="Deck Studio", version=VERSION, docs_url=None, redoc_url=None)

    # Binding 127.0.0.1 keeps the LAN out, not a web page in the user's own browser: refuse a Host that is not
    # this computer (DNS rebinding) and a write whose Origin is another site (a cross-site form POST).
    # "testserver" is the test client's host; a single-label name cannot be registered on the internet.
    local = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}

    def _host(v: str) -> str:
        v = v.split("://", 1)[-1].split("/", 1)[0].lower()
        return v if v.startswith("[") and v.endswith("]") else v.rsplit(":", 1)[0] if v.count(":") == 1 or "]:" in v else v

    @app.middleware("http")
    async def same_computer(request: Request, call_next):
        origin = request.headers.get("origin")
        if _host(request.headers.get("host") or "") not in local or (
                request.method not in ("GET", "HEAD", "OPTIONS") and origin is not None and _host(origin) not in local):
            return JSONResponse(status_code=403, content={"error": "the studio answers its own page on this computer only"})
        return await call_next(request)

    packs = {p["name"]: {**p, "colors": {k: v for k, v in load_pack(p["name"])["colors"].items()
                                        if k in ("paper", "ink", "accent", "accent2")}} for p in list_packs("deck")}

    if os.environ.get("DECK_STUDIO_PREWARM", "1") != "0":
        threading.Thread(target=_prewarm, daemon=True).start()

    # The Doc and App tabs: their own packages next to deck_engine (doc_studio/, app_studio/), same store and job pool.
    import sys
    if str(ROOT.parent.parent) not in sys.path:
        sys.path.insert(0, str(ROOT.parent.parent))
    from app_studio.router import router as app_router
    from doc_studio.router import router as doc_router
    from doc_studio.workbook.router import router as workbook_router
    app.include_router(doc_router)
    app.include_router(workbook_router)
    app.include_router(app_router)
    # Media tab (docs/MEDIA-ENGINE.md): posters, pictures, clips and voice lines; page at /media/
    from media_engine.router import router as media_router
    app.include_router(media_router)
    # The Film part of Media (docs/VID-ENGINE.md): a script to storyboard to MP4; page at /video/, reached from /media/
    from vid_engine.router import router as film_router
    app.include_router(film_router)
    # Intake lane (docs/INTAKE.md): drop any file, it files itself under /api/intake/...
    from intake.router import router as intake_router
    app.include_router(intake_router)

    # Project decks (docs/PROJECT-DECKS.md): papers in, the team's own deck out; page at /cases/
    from .cases.router import build as cases_router
    app.include_router(cases_router(lambda: STORE, POOL, RENDER, STATIC))

    # Same format (docs/SAME-FORMAT.md): any papers in, a new file in the format of any finished one; page at /same/
    from .same import build as same_router
    app.include_router(same_router(lambda: STORE, POOL, RENDER, STATIC))

    # One place for skills and one for connections (docs/SKILLS-CONNECTORS.md), and the page that brings everything together
    from . import connectors, skillbook
    from .cases import ai

    def skill_ask(system: str, prompt: str, need: str) -> dict:
        ok, why = ai.ready()
        if not ok:
            raise ValueError(why)
        from . import kb_fill
        return kb_fill.ask(system, prompt, 8000, need)
    app.include_router(skillbook.build(lambda: STORE, skill_ask))
    app.include_router(connectors.build(lambda: STORE))
    try:
        from . import dsh_bridge
        dsh_bridge.attach(app, STORE)
    except Exception:
        pass
    from .annotate import build as annotate_router
    app.include_router(annotate_router(RENDER, STATIC))
    from .work.router import build as work_router
    app.include_router(work_router(lambda: STORE, POOL, RENDER))
    from .edit.router import build as edit_router           # change a finished file by hand (docs/EDITORS.md)
    app.include_router(edit_router(lambda: STORE, STATIC))
    from .memory_page import build as memory_router
    app.include_router(memory_router(lambda: STORE, STATIC))
    from .know import router as knowledge              # how things are done, for every project (docs/KNOWLEDGE.md)
    app.include_router(knowledge.build(lambda: STORE, STATIC))

    # Films need ffmpeg: the exe fetches it once, after it has opened (media_engine/getff.py)
    if os.environ.get("DECK_STUDIO_GET_FFMPEG") == "1":
        from media_engine import getff
        threading.Timer(8, lambda: getff.job(sys.modules[__name__])).start()

    # How far every job is and how long it still takes (pace.py): one watcher over the job tables of all lanes
    from . import same
    from .cases import router as case_jobs
    from .work import router as talks
    from . import compare, spend, usage_api
    spend.STORE = lambda: STORE
    app.include_router(usage_api.build(lambda: STORE, RENDER))
    pace.begin(STORE, {"chat": talks.JOBS, "same": same.JOBS, "cases": case_jobs.JOBS, "usage": compare.JOBS, "knowledge": knowledge.JOBS, "deck": JOBS})

    from fastapi.responses import RedirectResponse

    @app.get("/claw", include_in_schema=False)
    @app.get("/claw/", include_in_schema=False)
    @app.get("/same", include_in_schema=False)
    @app.get("/same/", include_in_schema=False)
    def moved():
        return RedirectResponse("/")

    from . import claw                  # the assistant app on this computer, when there is one: its API stays, its page is gone

    @app.get("/api/claw")
    def claw_status():
        return claw.snapshot()

    @app.post("/api/claw/ask")
    def claw_ask(ask: ClawAsk):
        try:
            return claw.ask(ask.text)
        except claw.ClawError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @app.post("/api/claw/start")
    def claw_start():
        try:
            return claw.start()
        except claw.ClawError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @app.put("/api/claw/keep")
    def claw_keep(note: ClawNote):
        try:
            return claw.save_note(note.note)
        except claw.ClawError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @app.get("/api/info")
    def info():
        cur = _settings()
        return {"version": VERSION, "model": model.info(cur), "packs": list(packs.values()), "store": str(STORE),
                "densities": list(formats.DENSITIES), "formats": formats.public(),
                "many_n": int(cur.get("many_n") or 3), "many_mode": cur.get("many_mode") or "reseed"}

    def _settings_out(cur: dict) -> dict:
        return {**model.info(cur), "learn": cur.get("learn", True), "library": library.summary(STORE),
                "many_n": int(cur.get("many_n") or 3), "many_mode": cur.get("many_mode") or "reseed"}

    @app.get("/api/settings")
    def get_settings():
        return _settings_out(_settings())

    @app.put("/api/settings")
    def put_settings(x: Settings):
        cur = _settings()
        for r in ("understand", "write", "review"):
            v = getattr(x, r)
            if v is not None:
                cur[r] = model.clean_role(r, v.model_dump())
        if x.learn is not None:
            cur["learn"] = bool(x.learn)
        if x.many_n is not None:
            cur["many_n"] = _many_n(x.many_n)
        if x.many_mode is not None:
            cur["many_mode"] = _many_mode(x.many_mode)
        _write(STORE / "settings.json", cur)
        return _settings_out(cur)

    # Providers and models from the Settings page (connections.py): no env file to edit by hand.
    # DECK_STUDIO_PROVIDER=none or mock was written by the person who started this: a saved setup does not replace it.
    if provider.which() not in provider.OFFLINE:
        connections.apply(connections.load(STORE))
    if os.environ.get("DECK_STUDIO_PREWARM") != "0" and os.environ.get("DECK_STUDIO_ENV") != "off":
        autoconnect.refresh(STORE)

    def _conn(fn):
        try:
            return fn()
        except connections.ConfigError as e:
            raise HTTPException(422, {"error": str(e), **({"zh": e.zh} if e.zh else {})}) from None

    @app.get("/api/providers")
    def get_providers():
        return connections.public(STORE)

    @app.put("/api/providers")
    def put_providers(x: ProvidersIn):
        _conn(lambda: connections.save(STORE, x.active, [p.model_dump() for p in x.providers]))
        return connections.public(STORE)

    @app.put("/api/providers/{kind}/key")
    def put_provider_key(kind: str, x: KeyIn):
        _conn(lambda: connections.set_key(model.ENV_FILE, kind, x.key, x.slot))
        connections.apply(connections.load(STORE))
        return connections.public(STORE)

    @app.post("/api/providers/external")
    def add_external_provider(x: ExternalIn):
        """Paste a base URL and key. Models are fetched. Ascend stays the default unless use is true."""
        return _conn(lambda: connections.add_external(STORE, model.ENV_FILE, x.base, x.key, x.use))

    @app.post("/api/providers/{kind}/connect")
    def connect_provider(kind: str, x: ConnectIn):
        """Base URL and key in, everything else found: models, what each is for, which key opens it, who does what.
        A plaza key is tried before it is saved: `new` says what became of each one that came in."""
        def go():
            if kind not in connections.KINDS:
                raise connections.ConfigError("unknown provider")
            (base, proxy), new = autoconnect.where(STORE, kind, x.base or None, x.proxy), []
            if kind == "ascend":
                new = autoconnect.add_keys(model.ENV_FILE, base, proxy, x.paste, x.keys)
                bad = [n for n in new if n["code"] in autoconnect.WHY]
                if bad and len(bad) == len(new):
                    return {"ok": False, "kind": kind, "base": base, "keys": [], "new": new, "why": bad[0], "error": bad[0]["en"]}
            for key in x.keys.values() if kind != "ascend" else ():
                if key.strip():
                    connections.set_key(model.ENV_FILE, kind, key)
            got = autoconnect.discover(STORE, kind, base, proxy)
            if got["ok"]:
                spend.refresh()                             # so the usage page knows the prices before the first question
            return {**got, "new": new}
        r = _conn(go)
        return {**r, "state": connections.public(STORE)}

    @app.get("/api/providers/progress")
    def connect_progress():
        """What a running search has found so far: names and counts."""
        return dict(autoconnect.NOW)

    @app.post("/api/providers/{kind}/pick")
    def pick_model(kind: str, x: PickIn):
        """The person's own choice of the model that writes. It has to answer once; it stays until they change it."""
        if kind not in connections.KINDS:
            raise HTTPException(422, "unknown provider")
        r = _conn(lambda: autoconnect.pick(STORE, kind, x.model))
        return {**r, "state": connections.public(STORE)}

    @app.post("/api/providers/test")
    def test_provider(x: TestIn):
        return _conn(lambda: connections.test(x.provider.model_dump(), x.model))

    @app.post("/api/providers/curl")
    def provider_curl(x: CurlIn):
        res = _conn(lambda: connections.add_from_curls(STORE, model.ENV_FILE, x.text, x.save_key))
        return {**res, "state": connections.public(STORE)}

    @app.post("/api/providers/models")
    def provider_models(x: ProviderIn):
        return {"models": _conn(lambda: connections.list_models(x.model_dump()))}

    @app.delete("/api/library")
    def forget_library():
        library.forget(STORE)
        return _settings_out(_settings())

    @app.post("/api/needs")
    def needs_check(x: NeedsReq):
        """What this kind of document needs, what the user has given, and one question per gap (no deck is made)."""
        if x.usecase and not needs.get(x.usecase):
            raise HTTPException(422, {"error": f"no use case '{x.usecase}'", "known": [u["id"] for u in needs.usecases()]})
        if x.project:
            p = _project(x.project)
            sets, o = _sets(x.project), _opts(p)
            files = [{"name": m["name"], "text": m["text"], "kind": m["kind"]} for m in o.get("notes_read") or []]
            brief = x.brief or o.get("brief", "")
        else:
            sets = [{"name": t.get("name", ""), "columns": t.get("columns") or [], "n": int(t.get("rows") or 1)} for t in x.tables]
            files, brief = x.files, x.brief
        cl = needs.classify(brief, files, use_model=model.available())
        uid = x.usecase or (cl["id"] if cl["sure"] else None)
        res = needs.check(uid, brief, files, sets, answers=_clean_needs(x.answers), lang=x.lang,
                          writer=model.available())
        return {"classified": cl, "needs": res, "placeholders": needs.placeholders(res)}

    @app.get("/api/needs/usecases")
    def needs_usecases():
        return [{"id": u["id"], "label": u["label"], "medium": u["medium"], "sections": [x["id"] for x in u["sections"]]}
                for u in needs.usecases()]

    @app.get("/api/formats")
    def get_formats():
        return formats.public()

    @app.get("/api/format-preview/{fmt}/{pack}/{n}.png")
    def fmt_preview(fmt: str, pack: str, n: int):
        if not formats.get(fmt) or pack not in packs or n not in range(3):
            raise HTTPException(404, {"error": "no such preview"})
        f = format_preview(fmt, pack, n)
        if not f:
            raise HTTPException(404, {"error": "no preview"})
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/projects")
    def projects():
        out = []
        for f in (STORE / "projects").glob("*/project.json"):
            p = _read(f, {})
            pid = f.parent.name
            cur = p.get("current")
            row = {"id": pid, "title": p.get("title") or _first(p) or "Untitled", "updated": p.get("updated"),
                   "format": ((p.get("understanding") or {}).get("deck") or {}).get("format") or (p.get("request") or {}).get("format"),
                   "decks": len(p.get("decks") or []), "datasets": len(p.get("datasets") or []), "current": cur}
            if cur and (f.parent / "decks" / cur / "report.json").is_file():
                rep = _read(f.parent / "decks" / cur / "report.json", {})
                row.update(score=rep.get("score"), fails=rep.get("fails", 0), slides=len(rep.get("slides") or []))
            out.append(row)
        return sorted(out, key=lambda r: -(r["updated"] or 0))[:100]

    @app.post("/api/projects")
    def new_project():
        pid = _new_id()
        _write(STORE / "projects" / pid / "project.json",
               {"id": pid, "created": _now(), "updated": _now(), "title": "", "brief": {}, "style": {"pack": "huawei-red", "density": "dense"},
                "datasets": [], "outline": None, "decks": [], "current": None})
        return {"id": pid}

    @app.get("/api/projects/{pid}")
    def get_project(pid: str):
        p = _project(pid)
        decks = []
        for did in p.get("decks") or []:
            m = _read(_pdir(pid) / "decks" / did / "meta.json", {})
            r = _read(_pdir(pid) / "decks" / did / "report.json", {})
            decks.append({"id": did, "label": m.get("label"), "created": m.get("created"), "score": r.get("score"),
                          "fails": r.get("fails", 0), "rev": m.get("rev"), "slides": len(r.get("slides") or [])})
        return {**{k: p.get(k) for k in ("id", "title", "brief", "style", "outline", "current", "created", "updated",
                                         "request", "understanding", "answers", "photo", "template")},
                "datasets": [_public(ds, p) for ds in _sets(pid)], "decks": decks, "refs": _refs(pid, p),
                "files": [notes.public(m) for m in _notes(pid, p)], "has_recipe": bool(p.get("recipe")),
                "pack_photo": _pack_photo((p.get("request") or {}).get("pack") or (p.get("style") or {}).get("pack"))}

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        import shutil
        d = _pdir(pid)
        shutil.rmtree(d)
        return {"ok": True}

    @app.put("/api/projects/{pid}/brief")
    def put_brief(pid: str, b: Brief):
        p = _project(pid)
        p["brief"] = b.model_dump()
        _save_project(pid, p)
        return {"ok": True}

    @app.put("/api/projects/{pid}/style")
    def put_style(pid: str, s: Style):
        if s.pack and s.pack not in packs:
            raise HTTPException(422, {"error": f"no pack '{s.pack}'"})
        if s.density and s.density not in formats.DENSITIES:
            raise HTTPException(422, {"error": "density is airy, standard, dense or packed"})
        p = _project(pid)
        p["style"] = {**(p.get("style") or {}), **{k: v for k, v in s.model_dump().items() if v not in (None, "")}}
        _save_project(pid, p)
        return {"style": p["style"]}

    def _add_sets(pid: str, made: list[dict]):
        p = _project(pid)
        names = list(p.get("datasets") or [])
        if len(names) + len(made) > PROJECT_SETS:   # a spec binds only the tables it uses (the engine takes 20)
            raise HTTPException(422, {"error": f"at most {PROJECT_SETS} tables per project"})
        for ds in made:
            _write(_pdir(pid) / "data" / f"{ds['name']}.json", ds)
            names.append(ds["name"])
        p["datasets"] = names
        _save_project(pid, p)
        return {"added": [D.public(ds) for ds in made]}

    @app.post("/api/projects/{pid}/data")
    def upload(pid: str, u: Upload):
        p = _project(pid)
        try:
            blob = base64.b64decode(u.b64, validate=True)
        except ValueError:
            raise HTTPException(422, {"error": "upload: not base64"})
        try:
            made = D.parse(u.filename, blob, set(p.get("datasets") or []))
        except D.DataInputError as e:
            raise HTTPException(422, {"error": str(e)})
        return _add_sets(pid, _read_forms(made, set(p.get("datasets") or [])))

    @app.post("/api/projects/{pid}/paste")
    def paste(pid: str, x: Paste):
        p = _project(pid)
        try:
            made = D.paste(x.text, x.name.strip(), set(p.get("datasets") or []))
        except D.DataInputError as e:
            raise HTTPException(422, {"error": str(e)})
        return _add_sets(pid, _read_forms(made, set(p.get("datasets") or [])))

    @app.delete("/api/projects/{pid}/data/{name}")
    def drop_set(pid: str, name: str):
        p = _project(pid)
        if name not in (p.get("datasets") or []):
            raise HTTPException(404, {"error": "no such dataset"})
        p["datasets"].remove(name)
        (_pdir(pid) / "data" / f"{name}.json").unlink(missing_ok=True)
        _save_project(pid, p)
        return {"ok": True}

    @app.get("/api/projects/{pid}/data/{name}")
    def get_set(pid: str, name: str, limit: int = 200):
        ds = next((x for x in _sets(pid) if x["name"] == name), None)
        if not ds:
            raise HTTPException(404, {"error": "no such dataset"})
        return D.public(ds, preview=max(1, min(limit, 2000)))

    @app.post("/api/projects/{pid}/outline")
    def make_outline(pid: str):
        _project(pid)
        return _launch(_job("outline", pid, "Plan the storyline"), _do_outline, pid)

    @app.put("/api/projects/{pid}/outline")
    def put_outline(pid: str, o: Outline):
        p = _project(pid)
        keep = ("kicker", "layout", "title", "message", "evidence", "model_layout")   # model_layout: what pages.deal may re-deal
        rows = []
        for s in o.slides[:40]:
            if not str(s.get("title") or "").strip():
                continue
            row = {k: str(s.get(k) or "")[:600] for k in keep}
            ref = build._int(s.get("ref"))
            if ref is not None and 0 <= ref < 80:
                row["ref"] = ref   # still tied to the template slide it came from
            rows.append(row)
        p["outline"] = {"title": o.title, "answer": o.answer, "slides": rows}
        _save_project(pid, p)
        return {"outline": p["outline"]}

    @app.post("/api/projects/{pid}/design")
    def design(pid: str, x: Design):
        _project(pid)
        return _launch(_job("design", pid, "Generate the deck"), _do_design, pid, x.best_of, x.mode != "layout",
                       x.generate_anyway, x.needs_answers)

    @app.get("/api/templates")
    def template_list():
        return templates.catalog()

    @app.post("/api/templates/{tid}")
    def from_template(tid: str, x: FromTemplate):
        """A new project from a starter template: its fictional data, brief, storyline and style. With generate, the deck
        is built at once with no model (one click to a full deck)."""
        try:
            t = templates.instantiate(tid)
        except templates.TemplateError as e:
            raise HTTPException(404, {"error": str(e)})
        pid = _new_id()
        d = STORE / "projects" / pid
        for ds in t["datasets"]:
            _write(d / "data" / f"{ds['name']}.json", ds)
        _write(d / "project.json", {"id": pid, "created": _now(), "updated": _now(), "title": t["title"], "brief": t["brief"],
                                    "style": t["style"], "datasets": [ds["name"] for ds in t["datasets"]], "outline": t["outline"],
                                    "recipe": t["recipe"], "template": tid, "decks": [], "current": None})
        out = {"id": pid}
        if x.generate:
            out.update(_launch(_job("design", pid, "Build the template deck"), _do_design, pid, x.best_of, False))
        return out

    @app.get("/api/decks/{did}/text/{n}")
    def slide_text(did: str, n: int):
        """The editable words on slide n (0-based), as the slide shows them."""
        _, d = _find_deck(did)
        spec, bound = _read(d / "spec.json", {}), _read(d / "bound.json", {})
        slides = spec.get("slides") or []
        if not 0 <= n < len(slides):
            raise HTTPException(404, {"error": "no such slide"})
        b = (bound.get("slides") or [None] * len(slides))[n] if len(bound.get("slides") or []) == len(slides) else None
        return {"slide": n, "fields": build.text_fields(slides[n], b)}

    @app.post("/api/decks/{did}/edit")
    def edit(did: str, x: Edit):
        pid, d = _find_deck(did)
        if not 0 <= x.slide < len(_read(d / "spec.json", {}).get("slides") or []):
            raise HTTPException(404, {"error": "no such slide"})
        return _launch(_job("edit", pid, f"Edit slide {x.slide + 1}"), _do_edit, pid, did, x.slide, x.edits)

    @app.post("/api/projects/{pid}/start")
    def start(pid: str, x: Start):
        """Save the request and read it once: the understanding job returns a summary and questions."""
        if x.format and not formats.get(x.format):
            raise HTTPException(422, {"error": f"no format '{x.format}'"})
        if x.pack and x.pack not in packs:
            raise HTTPException(422, {"error": f"no pack '{x.pack}'"})
        if x.density and x.density not in formats.DENSITIES:
            raise HTTPException(422, {"error": "density is airy, standard, dense or packed"})
        p = _project(pid)
        p["request"] = {**x.model_dump(), "mirror": x.mirror or bool(p.get("refs"))}
        p["brief"] = {**(p.get("brief") or {}), "brief": x.prompt}
        _save_project(pid, p)
        return _launch(_job("understand", pid, "Understand"), _do_understand, pid)

    @app.post("/api/projects/{pid}/build")
    def build_deck(pid: str, x: Build):
        if x.format and not formats.get(x.format):
            raise HTTPException(422, {"error": f"no format '{x.format}'"})
        if x.pack and x.pack not in packs:
            raise HTTPException(422, {"error": f"no pack '{x.pack}'"})
        p = _project(pid)
        p["answers"] = _clean_answers(x.answers)
        req = p.setdefault("request", {})
        if x.format:
            req["format"] = x.format
        if x.pack is not None:
            req["pack"] = x.pack or None
        _save_project(pid, p)
        return _launch(_job("build", pid, "Build the deck"), _do_build, pid, x.best_of, x.generate_anyway, x.needs_answers)

    @app.post("/api/projects/{pid}/files")
    async def add_file(pid: str, request: Request, filename: str):
        """Any file: a table becomes data, everything else (documents, pictures) is read as notes."""
        from starlette.concurrency import run_in_threadpool
        p = _project(pid)
        if int(request.headers.get("content-length") or 0) > notes.MAX_BYTES:
            raise HTTPException(422, {"error": f"{filename}: over {notes.MAX_BYTES // 1_000_000} MB"})
        blob = await request.body()
        name = filename[:200]
        ext = Path(name).suffix.lower()
        if ext in DATA_EXT or (ext == ".txt" and _looks_tabular(blob)):
            try:
                made = D.parse(name, blob, set(p.get("datasets") or []))
                return {**_add_sets(pid, _read_forms(made, set(p.get("datasets") or []))), "files": []}
            except D.DataInputError as e:
                if ext != ".txt":
                    raise HTTPException(422, {"error": str(e)})
        if len(p.get("notes") or []) >= PROJECT_FILES:
            raise HTTPException(422, {"error": f"at most {PROJECT_FILES} files per project"})
        try:
            meta = await run_in_threadpool(notes.add, _nroot(pid), name, blob)
        except notes.NoteError as e:
            raise HTTPException(422, {"error": str(e)})
        p = _project(pid)
        p.setdefault("notes", []).append(meta["id"])
        _save_project(pid, p)
        return {"added": [], "files": [notes.public(meta)]}

    @app.delete("/api/projects/{pid}/files/{nid}")
    def drop_file(pid: str, nid: str):
        import shutil
        p = _project(pid)
        if nid not in (p.get("notes") or []):
            raise HTTPException(404, {"error": "no such file"})
        p["notes"].remove(nid)
        shutil.rmtree(_nroot(pid) / nid, ignore_errors=True)
        _save_project(pid, p)
        return {"ok": True}

    @app.get("/api/projects/{pid}/photos/search")
    def photo_search(pid: str, q: str = ""):
        _project(pid)
        try:
            return {"items": _find_photos(pid, q[:80])}
        except photos.PhotoError as e:
            raise HTTPException(503, {"error": str(e)})

    @app.put("/api/projects/{pid}/photo")
    def put_photo(pid: str, x: PhotoChoice):
        p = _project(pid)
        choice = {"mode": x.mode}
        if x.mode == "chosen":
            it = next((o for o in p.get("photo_options") or [] if o["id"] == x.id), None)
            if not it:
                raise HTTPException(404, {"error": "no such photo; search again"})
            f = _pdir(pid) / "photos" / f"{it['id']}-full.jpg"
            try:
                info = photos.save(it["full"], f)
            except photos.PhotoError as e:
                raise HTTPException(503, {"error": str(e)})
            choice.update({k: it[k] for k in ("id", "title", "credit", "licence", "provider", "page")}, tone=info["tone"],
                          thumb_url=it.get("thumb_url"))
        p["photo"] = choice
        _save_project(pid, p)
        return {"photo": choice}

    @app.get("/api/projects/{pid}/photos/{name}.jpg")
    def photo_file(pid: str, name: str):
        if not re.fullmatch(r"[a-z]{2}-[0-9a-z]{1,24}-(thumb|full)", name):
            raise HTTPException(404, {"error": "not found"})
        f = _pdir(pid) / "photos" / f"{name}.jpg"
        if not f.is_file():
            raise HTTPException(404, {"error": "no such photo"})
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/pack-photo/{pack}.jpg")
    def pack_photo_file(pack: str):
        try:
            ph = (load_pack(pack).get("hero") or {}).get("photo")
        except Exception:
            ph = None
        f = (Path(ASSETS) / ph["src"]).resolve() if ph else None
        if not f or not f.is_file() or Path(ASSETS).resolve() not in f.parents:
            raise HTTPException(404, {"error": "no pack photo"})
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/decks/{did}/panel")
    def run_panel(did: str):
        pid, _ = _find_deck(did)
        return _launch(_job("panel", pid, "Panel review"), _do_panel, pid, did)

    @app.post("/api/decks/{did}/panel/fix")
    def panel_fix(did: str, x: PanelFix):
        pid, d = _find_deck(did)
        res = _read(d / "panel.json")
        if not res:
            raise HTTPException(404, {"error": "run the panel first"})
        text = panel.fix_instruction(res, x.picks)
        if not text:
            raise HTTPException(422, {"error": "no fixes picked"})
        return _launch(_job("revise", pid, "Apply panel fixes"), _do_revise, pid, did, text, None, x.best_of)

    @app.post("/api/projects/{pid}/refs")
    async def add_ref(pid: str, request: Request, filename: str):
        from starlette.concurrency import run_in_threadpool
        _project(pid)
        if int(request.headers.get("content-length") or 0) > refs.MAX_BYTES:
            raise HTTPException(422, {"error": f"{filename}: over {refs.MAX_BYTES // 1_000_000} MB"})
        blob = await request.body()
        try:
            meta = await run_in_threadpool(refs.add, _rroot(pid), filename[:200], blob)
        except refs.RefError as e:
            raise HTTPException(422, {"error": str(e)})
        p = _project(pid)
        p.setdefault("refs", []).append(meta["id"])
        _save_project(pid, p)
        return meta

    # Huawei-KB (team hub on the NAS): read-only search, and a KB deck as a look to copy.
    @app.get("/api/kb/status")
    def kb_status():
        return kb.status()

    @app.put("/api/kb/link")
    def kb_link(x: KBLink):   # from Settings: no env file to edit; the token is never returned
        _conn(lambda: connections.set_kb(model.ENV_FILE, x.url, x.token))
        return {**kb.status(), "url": (os.environ.get("DECK_STUDIO_KB_URL") or "")}

    @app.get("/api/kb/search")
    def kb_search(q: str = "", type: str = ""):
        try:
            return {"items": kb.search_decks(q, type)}
        except kb.KBError as e:
            raise HTTPException(502, {"error": str(e)})

    @app.post("/api/projects/{pid}/refs/kb")
    def add_kb_ref(pid: str, item: str):
        _project(pid)
        try:
            meta = kb.to_ref(_rroot(pid), item)
        except kb.KBError as e:
            raise HTTPException(502, {"error": str(e)})
        p = _project(pid)
        p.setdefault("refs", []).append(meta["id"])
        _save_project(pid, p)
        return meta

    @app.delete("/api/projects/{pid}/refs/{rid}")
    def drop_ref(pid: str, rid: str):
        import shutil
        p = _project(pid)
        if rid not in (p.get("refs") or []):
            raise HTTPException(404, {"error": "no such reference"})
        p["refs"].remove(rid)
        shutil.rmtree(_rroot(pid) / rid, ignore_errors=True)
        _save_project(pid, p)
        return {"ok": True}

    @app.get("/api/projects/{pid}/refs/{rid}/{n}.png")
    def ref_page(pid: str, rid: str, n: int):
        f = refs.page_path(_rroot(pid), rid, n)
        if not f:
            raise HTTPException(404, {"error": "no such page"})
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    # ------------------------------------------------ learn from a reference deck, share what was learned

    def _ref_dir(pid: str, rid: str) -> Path:
        p = _project(pid)
        if rid not in (p.get("refs") or []) or not refs.load(_rroot(pid), rid):
            raise HTTPException(404, {"error": "no such reference"})
        return _rroot(pid) / rid

    @app.post("/api/projects/{pid}/refs/{rid}/learn")
    def learn_ref(pid: str, rid: str):
        d = _ref_dir(pid, rid)
        src = next(d.glob("source.*"), None)
        if not src or src.suffix.lower() != ".pptx":
            raise HTTPException(422, {"error": "rebuilding reads a PowerPoint file (.pptx); export the reference as .pptx"})

        def work(stage):
            with RENDER:
                rep = learn.run(src, d / "learn", base_dir=ASSETS, stage=stage, name=(refs.load(_rroot(pid), rid) or {}).get("name"))
            if (d / "learn" / "deck.json").is_file():   # every rebuilt sample teaches the house style (structure only)
                learn.export_skill(d / "learn", d / "learn" / "skill", f"ref-{rid}")
                library.add_skill(STORE, learn.house_style(d / "learn" / "skill"), f"ref-{rid}", "reference")
            return {"ref": rid, "overall": rep["overall"], "slides": rep["slides"]}
        return _launch(_job("learn", pid, "Rebuild and compare"), lambda stage: work(stage))

    @app.get("/api/projects/{pid}/refs/{rid}/learn")
    def learn_report(pid: str, rid: str):
        f = _ref_dir(pid, rid) / "learn" / "report.json"
        if not f.is_file():
            raise HTTPException(404, {"error": "not rebuilt yet"})
        rep = _read(f, {})
        for r in rep.get("rows") or []:
            r.pop("measured", None)
        return rep

    @app.get("/api/projects/{pid}/refs/{rid}/learn/report.html")
    def learn_html(pid: str, rid: str):
        f = _ref_dir(pid, rid) / "learn" / "report.html"
        if not f.is_file():
            raise HTTPException(404, {"error": "not rebuilt yet"})
        return FileResponse(f, media_type="text/html; charset=utf-8")

    @app.get("/api/projects/{pid}/refs/{rid}/learn/{side}/{n}.png")
    def learn_png(pid: str, rid: str, side: str, n: int):
        d = _ref_dir(pid, rid) / "learn"
        f = d / "original" / f"{n:02d}.png" if side == "original" else d / "rebuilt" / "slides" / f"{n:02d}.png" if side == "rebuilt" else None
        if not f or not f.is_file():
            raise HTTPException(404, {"error": "no such picture"})
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    SKILLS = STORE / "skills"
    SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")

    @app.post("/api/projects/{pid}/refs/{rid}/learn/skill")
    def save_skill(pid: str, rid: str, x: SkillName):
        d = _ref_dir(pid, rid) / "learn"
        if not (d / "deck.json").is_file():
            raise HTTPException(404, {"error": "rebuild the reference first"})
        name = re.sub(r"[^a-z0-9-]+", "-", x.name.lower()).strip("-")[:48]
        if not SKILL_NAME.match(name):
            raise HTTPException(422, {"error": "a skill name is letters, digits and dashes"})
        out = learn.export_skill(d, SKILLS / name, name)
        problems = learn.check_skill(out)
        if problems:
            import shutil
            shutil.rmtree(out, ignore_errors=True)
            raise HTTPException(422, {"error": "not safe to share: " + "; ".join(problems)})
        library.add_skill(STORE, learn.house_style(out), name, "saved")
        return {"name": name, "files": sorted(p.name for p in out.iterdir())}

    @app.get("/api/skills")
    def skill_list():
        out = []
        for f in sorted(SKILLS.glob("*/style.json")):
            st = _read(f, {})
            pat = _read(f.parent / "patterns.json", {})
            out.append({"name": f.parent.name, "slides": len(pat.get("slides") or []), "pack": st.get("pack"), "accent": st.get("accent"),
                        "lang": st.get("lang"), "types": sorted({s.get("archetype") for s in pat.get("slides") or []} - {None})})
        return out

    @app.get("/api/skills/{name}.zip")
    def skill_zip(name: str):
        import io as _io
        import zipfile
        d = SKILLS / name
        if not SKILL_NAME.match(name) or not d.is_dir():
            raise HTTPException(404, {"error": "no such skill"})
        b = _io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(learn.SKILL_FILES):
                if (d / f).is_file():
                    z.write(d / f, f"{name}/{f}")
        return Response(b.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})

    @app.post("/api/skills")
    async def skill_upload(request: Request, filename: str):
        """A skill someone shared (the zip "Download skill" makes): checked, then it joins this computer's house style."""
        import io as _io
        import shutil
        import zipfile
        blob = await request.body()
        if len(blob) > 5_000_000:
            raise HTTPException(422, {"error": "a skill zip is under 5 MB"})
        try:
            z = zipfile.ZipFile(_io.BytesIO(blob))
        except zipfile.BadZipFile:
            raise HTTPException(422, {"error": f"{filename}: not a zip"})
        files = {}
        for info in z.infolist()[:20]:
            base = Path(info.filename).name
            if base in learn.SKILL_FILES and info.file_size <= 2_000_000:
                files[base] = z.read(info)
        name = re.sub(r"[^a-z0-9-]+", "-", Path(filename).stem.lower()).strip("-")[:48] or "shared-skill"
        if not SKILL_NAME.match(name):
            name = "shared-skill"
        tmp = SKILLS / f".in-{secrets.token_hex(4)}"
        tmp.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            (tmp / k).write_bytes(v)
        problems = learn.check_skill(tmp)
        if problems:
            shutil.rmtree(tmp, ignore_errors=True)
            raise HTTPException(422, {"error": "refused: " + "; ".join(problems)})
        dest = SKILLS / name
        shutil.rmtree(dest, ignore_errors=True)
        tmp.replace(dest)
        library.add_skill(STORE, learn.house_style(dest), name, "shared")
        return {"name": name}

    # ------------------------------------------------ the template hub (studio/hub.py, docs/HUB.md)

    from . import hub

    def _hub_status() -> dict:
        s = hub.status(STORE)
        return {**s, "line": hub.describe_state(s) if s.get("last_pull") or s.get("error") else
                ("hub: never pulled" if s.get("url") else "hub: not set (DECK_STUDIO_HUB_URL)"),
                "token": bool(hub.token(st=STORE)), "contrib": hub.contrib_list(STORE)}

    if os.environ.get("DECK_STUDIO_HUB_URL"):   # at most one pull a day; a failure lands in the status, never stops the studio
        threading.Thread(target=hub.pull_if_due, kwargs={"st": STORE}, daemon=True).start()

    from . import kb_pack
    # shared KB: a pack zip on disk, then the server, then once a day (DeckStudio.exe turns it on; or set the URL)
    if os.environ.get("DECK_STUDIO_KB_PACK") == "1" or os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        threading.Thread(target=kb_pack.loop, kwargs={"st": STORE, "log": lambda *_: None}, daemon=True).start()

    @app.get("/api/kb/pack")
    def kb_pack_status():
        last = STORE / "kb-pack-state" / "last.json"
        return {**kb_pack.status(STORE), "url": os.environ.get("DECK_STUDIO_KB_PACK_URL"),
                "last_check": json.loads(last.read_text("utf-8")) if last.exists() else None}

    @app.post("/api/kb/pack/update")
    def kb_pack_update():
        try:
            return kb_pack.auto(STORE, log=lambda *_: None)
        except Exception as e:         # noqa: BLE001
            raise HTTPException(502, {"error": f"{type(e).__name__}: {e}"})

    @app.get("/api/hub/status")
    def hub_status():
        return _hub_status()

    @app.post("/api/hub/pull")
    def hub_pull():
        url = os.environ.get("DECK_STUDIO_HUB_URL")
        if not url:
            raise HTTPException(422, {"error": "no hub: set DECK_STUDIO_HUB_URL and restart the studio"})
        hub.pull_if_due(url, STORE, every=0)
        return _hub_status()

    @app.post("/api/hub/contribute")
    async def hub_contribute(request: Request, filename: str):
        """A deck from this computer: every slide labelled, the structure exported and checked. Nothing leaves yet."""
        from starlette.concurrency import run_in_threadpool
        if Path(filename).suffix.lower() != ".pptx":
            raise HTTPException(422, {"error": f"{filename}: a template is a .pptx"})
        if int(request.headers.get("content-length") or 0) > refs.MAX_BYTES:
            raise HTTPException(422, {"error": f"{filename}: over {refs.MAX_BYTES // 1_000_000} MB"})
        blob = await request.body()
        tmp = STORE / "contrib" / f".in-{secrets.token_hex(4)}"
        tmp.mkdir(parents=True, exist_ok=True)
        src = tmp / "deck.pptx"
        src.write_bytes(blob)
        try:
            def work():
                with RENDER:
                    return hub.contribute(src, STORE)
            rep = await run_in_threadpool(work)
        except Exception as e:  # noqa: BLE001  (a broken file is the user's to fix; the reason is shown)
            raise HTTPException(422, {"error": f"{filename}: {str(e)[:200]}"})
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        rep["source"] = Path(filename).name[:120]
        hub._write(STORE / "contrib" / rep["id"] / "report.json", rep)
        return {k: rep[k] for k in ("id", "ok", "problems", "note", "pictures", "source")} | {
            "slides": [{"n": r["n"], "archetype": r["archetype"], **r["labels"]} for r in rep["slides"]]}

    @app.post("/api/hub/contrib/{cid}/upload")
    def hub_upload(cid: str):
        url = os.environ.get("DECK_STUDIO_HUB_URL")
        if not re.fullmatch(r"[0-9a-f]{16}", cid):
            raise HTTPException(404, {"error": "no such contribution"})
        if not url:
            raise HTTPException(422, {"error": "no hub: set DECK_STUDIO_HUB_URL and restart the studio"})
        try:
            return hub.upload(cid, url, hub.token(st=STORE), STORE)
        except Exception as e:  # noqa: BLE001  (hub down, token refused, check failed: the reason is shown)
            raise HTTPException(422, {"error": str(e)[:300]})

    @app.get("/api/activity")
    def activity(seen: int = 0):
        """What is running or just finished, on every page: the small panel each of them shows (static/shell.js)."""
        if seen:
            pace.SEEN[0] = time.time()
        said = [{"id": j["id"], "engine": "chat", "kind": "chat", "label": talks.title(STORE, j), "project": j["project"], "chat": j["chat"], "status": {"failed": "error"}.get(j["state"], j["state"]), "created": j["at"],
                 "error": j.get("error"), "done": 0, "of": 0, "now": j["say"]} for j in list(talks.JOBS.values()) if j["chat"]]
        said += [{"id": j["id"], "engine": "cases", "kind": j["does"], "label": "", "project": j["project"], "status": {"failed": "error"}.get(j["state"], j["state"]), "created": j["at"],
                  "error": j.get("error"), "done": 0, "of": 0, "now": j["say"]} for j in list(case_jobs.JOBS.values())]
        said += [{"id": j["id"], "engine": "usage", "kind": "usage", "label": "", "project": j["id"], "status": {"failed": "error"}.get(j["state"], j["state"]), "created": j["at"],
                  "error": j.get("error"), "done": 0, "of": 0, "now": j["say"]} for j in list(compare.JOBS.values())]
        said += [{"id": j["id"], "engine": "knowledge", "kind": "knowledge", "label": j["label"], "project": "", "status": {"failed": "error"}.get(j["state"], j["state"]), "created": j["at"],
                  "error": j.get("error"), "done": 0, "of": 0, "now": j["say"]} for j in list(knowledge.JOBS.values())]
        with LOCK:
            rows = sorted(JOBS.values(), key=lambda x: -x["created"])
            rows = [{"id": j["id"], "engine": j.get("engine") or "deck", "kind": j.get("kind"), "label": j.get("label"), "project": j.get("project"), "status": j["status"],
                     "created": j["created"], "error": j.get("error"), "done": sum(s["state"] in ("done", "skipped") for s in j.get("stages") or []), "of": len(j.get("stages") or []),
                     "now": next((s["label"] + (": " + s["detail"] if s.get("detail") else "") for s in j.get("stages") or [] if s["state"] == "running"), "")}
                    for j in rows]
        out = [j for j in sorted([*said, *rows], key=lambda j: -j["created"]) if j["status"] == "running" or _now() - j["created"] < 3600][:12]
        return [{**j, "pace": pace.WATCH.of(j["id"])} if j["status"] == "running" and pace.WATCH else j for j in out]

    @app.get("/api/jobs/{jid}")
    def job(jid: str):
        j = JOBS.get(jid)
        if not j:
            raise HTTPException(404, {"error": "no such job"})
        with LOCK:
            j = copy.deepcopy(j)
        return pace.add(j)

    @app.get("/api/decks/{did}")
    def deck(did: str):
        pid, d = _find_deck(did)
        return {**_deck_summary(pid, did), "panel": _read(d / "panel.json")}

    @app.post("/api/decks/{did}/render")
    def rerender(did: str, x: Rerender):
        pid, _ = _find_deck(did)
        if x.pack and x.pack not in packs:
            raise HTTPException(422, {"error": f"no pack '{x.pack}'"})
        if x.density and x.density not in formats.DENSITIES:
            raise HTTPException(422, {"error": "density is airy, standard, dense or packed"})
        return _launch(_job("render", pid, "Re-render"), _do_rerender, pid, did, x.model_dump())

    @app.post("/api/decks/{did}/many")
    def many_decks(did: str, x: ManyIn):
        """N decks from this one. Settings many_n / many_mode fill in when the body omits them."""
        pid, _ = _find_deck(did)
        cur = _settings()
        n = _many_n(x.n if x.n is not None else cur.get("many_n"))
        mode = _many_mode(x.mode if x.mode is not None else cur.get("many_mode"))
        return _launch(_job("many", pid, f"{n} decks ({mode})"), _do_many, pid, did, n, mode)

    @app.post("/api/decks/{did}/alts/{n}")
    def alts_start(did: str, n: int):
        pid, d = _find_deck(did)
        if not 0 <= n < len(_read(d / "bound.json", {}).get("slides") or []):
            raise HTTPException(404, {"error": "no such slide"})
        return _launch(_job("alts", pid, f"Layouts for slide {n + 1}"), _do_alts, pid, did, n)

    @app.get("/api/decks/{did}/alts/{n}")
    def alts_list(did: str, n: int):
        _, d = _find_deck(did)
        return _read(d / "alts" / str(n) / "alts.json", [])

    @app.get("/api/decks/{did}/alts/{n}/{name}")
    def alts_png(did: str, n: int, name: str):
        _, d = _find_deck(did)
        f = d / "alts" / str(n) / "slides" / name
        if not re.fullmatch(r"\d{2}\.png", name) or not f.is_file():
            raise HTTPException(404, {"error": "no such preview"})
        return FileResponse(f, media_type="image/png")

    @app.post("/api/decks/{did}/restyle")
    def restyle_slide(did: str, x: Restyle):
        pid, d = _find_deck(did)
        if not 0 <= x.slide < len(_read(d / "bound.json", {}).get("slides") or []):
            raise HTTPException(404, {"error": "no such slide"})
        if x.layout and x.layout not in restyle.CONTENT_LAYOUTS:
            raise HTTPException(422, {"error": f"layout is one of {list(restyle.CONTENT_LAYOUTS)}"})
        return _launch(_job("restyle", pid, f"Re-arrange slide {x.slide + 1}"), _do_restyle, pid, did, x.slide, x.model_dump())

    @app.get("/api/decks/{did}/spec")
    def deck_spec(did: str):
        """The editor's working copy: the version's spec (what patches change) and where every title,
        key message and block sits on each slide (1920x1080 px)."""
        _, d = _find_deck(did)
        spec, bound = _read(d / "spec.json", {}), _read(d / "bound.json", {})
        try:
            geo = editor.geometry(bound, base_dir=ASSETS)
        except Exception:   # geometry is a help for selection; the spec still edits without it
            traceback.print_exc()
            geo = []
        bound_text = [{"title": s.get("title"), "message": s.get("message"),
                       "boxes": [b.get("text") if isinstance(b, dict) else None for b in s.get("boxes") or []]}
                      for s in bound.get("slides") or []]   # what {{name.field}} reads as, for the live slide
        return {"id": did, "spec": spec, "geometry": geo, "bound": bound_text}

    @app.post("/api/decks/{did}/check")
    def deck_check(did: str, x: Patch):
        """Would these ops make a valid deck? No render, no new version (the Code panel checks as you type)."""
        pid, _ = _find_deck(did)
        try:
            _patched(pid, did, x.ops)
        except editor.PatchError as e:
            return {"ok": False, "errors": e.errors[:20]}
        return {"ok": True, "errors": []}

    @app.post("/api/decks/{did}/patch")
    def deck_patch(did: str, x: Patch):
        """Every editor change, by hand or by AI: a JSON patch on the spec -> a checked, rendered new version."""
        pid, _ = _find_deck(did)
        try:
            _patched(pid, did, x.ops)
        except editor.PatchError as e:
            raise HTTPException(422, {"error": "spec", "errors": e.errors[:20]})
        return {**_launch(_job("patch", pid, x.label or "Save edits"), _do_patch, pid, did, x.ops, x.label), "slides": editor.touched_slides(x.ops)}

    @app.post("/api/decks/{did}/chat")
    def deck_chat(did: str, x: Chat):
        """Words in, a JSON patch out. Nothing is applied here: the editor applies the ops like a hand edit
        (so undo takes them back) and saves them through /patch. One repair round when they do not check."""
        pid, d = _find_deck(did)
        if not model.available():
            raise HTTPException(409, {"error": "Changes in words need a model key (ASCEND_API_KEY or OPENVAULT_KEY)."})
        spec = _read(d / "spec.json", {})
        role = model.info(_settings())["roles"]["write"]
        prompt = editor.user_prompt(spec, x.instruction, x.slide)
        usage, errs, ops, say = [], [], [], ""
        for _ in range(2):
            try:
                text, u = model.ask(editor.system_prompt(), prompt + (f"\n\nYour last ops failed the check: {'; '.join(errs[:8])}. Return corrected ops." if errs else ""),
                                    model=role["model"], effort=role["effort"], max_tokens=8000)
            except model.ModelError as e:
                raise HTTPException(502, {"error": str(e)})
            usage.append(u)
            try:
                ops, say = editor.parse_reply(text)
                ops = editor.restore_pictures(ops, spec)
                if ops:
                    _patched(pid, did, ops)
                errs = []
                break
            except editor.PatchError as e:
                errs = e.errors
        if errs:
            return {"ops": [], "say": "", "errors": errs[:10], "usage": usage}
        library.add_change(STORE, x.instruction, _opts(_project(pid)).get("format"), (_read(d / "bound.json", {}).get("style") or {}).get("pack"))
        return {"ops": ops, "say": say, "errors": [], "usage": usage}

    @app.get("/api/decks/{did}/boxes/{n}")
    def slide_boxes(did: str, n: int):
        """A canvas slide's boxes as the editor drags them (text, role, place, size, colour)."""
        _, d = _find_deck(did)
        sl = (_read(d / "bound.json", {}).get("slides") or [])
        if not 0 <= n < len(sl):
            raise HTTPException(404, {"error": "no such slide"})
        s = sl[n]
        return {"layout": s.get("layout"), "template": s.get("template"),
                "boxes": [{"i": i, **{k: v for k, v in b.items() if k in ("x", "y", "w", "h", "text", "role", "size", "color", "bold", "align", "wrap")},
                           "kind": "chart" if (b.get("chart") or b.get("block")) else "image" if b.get("image") else "text"}
                          for i, b in enumerate(s.get("boxes") or [])]}

    @app.get("/api/decks/{did}/canvas-bg/{n}")
    def canvas_bg(did: str, n: int):
        """The template art under a canvas slide, so the editor shows live boxes over the empty page."""
        _, d = _find_deck(did)
        sl = (_read(d / "bound.json", {}).get("slides") or [])
        src = ((sl[n].get("image") or {}).get("src") or "") if 0 <= n < len(sl) else ""
        m = re.match(r"data:(image/(?:jpeg|png|webp));base64,(.+)$", src, re.S)
        if not m:
            raise HTTPException(404, {"error": "no template picture"})
        return Response(base64.b64decode(m.group(2)), media_type=m.group(1), headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/kb/templates")
    def kb_templates(did: str, n: int, style: str | None = None):
        _, d = _find_deck(did)
        sl = (_read(d / "bound.json", {}).get("slides") or [])
        if not 0 <= n < len(sl):
            raise HTTPException(404, {"error": "no such slide"})
        c = restyle.content(sl[n])
        intent = " ".join([c["title"]] + [b.get("type", "") + " " + str(b.get("kind", "")) for b in c["charts"]])
        pack = ((_read(d / "bound.json", {}).get("style") or {}).get("pack")) or _read(d / "meta.json", {}).get("pack")
        items = kb.candidates(STORE, c, intent, style=style, prefer=kb.prefer_style(pack))
        return {"items": items, "need": kb.need_of(c), "charts": len(c["charts"]), "hub": bool(os.environ.get("DECK_STUDIO_KB_URL")),
                "local": str(kb.local_root(STORE)), "local_count": len(kb.local_catalog(STORE))}

    @app.get("/api/kb/search")
    def kb_search(q: str = "", kind: str | None = None, style: str | None = None, limit: int = 30):
        return {"items": kb.search(STORE, q, kind, style, min(max(1, limit), 200)),
                "hub": bool(os.environ.get("DECK_STUDIO_KB_URL"))}

    @app.post("/api/kb/sync")
    def kb_sync():
        if not os.environ.get("DECK_STUDIO_KB_URL"):
            raise HTTPException(400, {"error": "Set DECK_STUDIO_KB_URL (and DECK_STUDIO_KB_TOKEN) first."})
        try:
            return kb.sync(STORE, log=lambda *_: None)
        except Exception as e:
            raise HTTPException(502, {"error": f"KB sync failed: {type(e).__name__}: {str(e)[:200]}"})

    @app.get("/api/kb/pic")
    def kb_pic(ref: str, k: str = "blank"):
        if k not in ("blank", "slots", "guide"):
            raise HTTPException(404, {"error": "no such picture"})
        try:
            pic, _ = _tpl_files(ref)
        except Exception as e:
            raise HTTPException(404, {"error": str(e)[:200]})
        f = pic.with_name(pic.name.replace(".blank.", f".{k}.")) if k != "blank" else pic
        if not f.is_file():
            f = pic
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/kb/spec")
    def kb_spec(ref: str):
        try:
            _, spec = _tpl_files(ref)
        except Exception as e:
            raise HTTPException(404, {"error": str(e)[:200]})
        return spec

    @app.post("/api/decks/{did}/revise")
    def revise(did: str, x: Revise):
        pid, _ = _find_deck(did)
        return _launch(_job("revise", pid, "Revise"), _do_revise, pid, did, x.instruction, x.slide, x.best_of)

    @app.get("/api/decks/{did}/slide/{n}.png")
    def slide_png(did: str, n: int):
        _, d = _find_deck(did)
        f = d / "slides" / f"{n:02d}.png"
        if not f.is_file():
            raise HTTPException(404, {"error": "no such slide"})
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.get("/api/decks/{did}/file/{name}")
    def deck_file(did: str, name: str):
        pid, d = _find_deck(did)
        allowed = {"deck.pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                   "deck.pdf": "application/pdf", "contact.png": "image/png", "spec.json": "application/json",
                   "report.json": "application/json"}
        if name not in allowed or not (d / name).is_file():
            raise HTTPException(404, {"error": "no such file"})
        rep = _read(d / "report.json", {})
        title = re.sub(r"[^\w\-]+", "-", (_read(d / "bound.json", {}).get("meta") or {}).get("title", "deck")).strip("-")[:60] or "deck"
        stem, ext = name.rsplit(".", 1)
        fname = f"{title}{'-draft' if rep.get('fails') and stem == 'deck' else ''}.{ext}"
        from urllib.parse import quote
        ascii_name = re.sub(r"[^A-Za-z0-9\-.]+", "-", fname).strip("-") or name
        return FileResponse(d / name, media_type=allowed[name],
                            headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(fname)}"})

    @app.get("/api/template-preview/{tid}.png")
    def tpl_preview(tid: str):
        if tid not in templates.ids():
            raise HTTPException(404, {"error": "no such template"})
        f = template_preview(tid)
        if not f:
            raise HTTPException(404, {"error": "no preview"})
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})

    @app.exception_handler(HTTPException)
    def http_error(_req, exc: HTTPException):
        body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=body)

    def fresh(page: str) -> str:
        return re.sub(r"/static/([\w.-]+\.(?:js|css))", lambda m: f"{m[0]}?v={int((STATIC / m[1]).stat().st_mtime)}" if (STATIC / m[1]).is_file() else m[0], page)

    @app.get("/")
    def front():
        return Response(fresh((STATIC / "work.html").read_text("utf-8")), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @app.get("/static/inter.woff2", include_in_schema=False)
    def letters():
        return FileResponse(ROOT.parent / "assets" / "fonts" / "Inter-var.woff2", media_type="font/woff2",
                            headers={"Cache-Control": "public, max-age=604800"})

    @app.get("/deck")
    @app.get("/deck/")
    def index():
        # the static links carry the files' modification time, so an update is never served stale
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        for f in ("studio.css", "studio.js", "workbench.js", "editor.js", "editor.css"):
            page = page.replace(f"/static/{f}", f"/static/{f}?v={int((STATIC / f).stat().st_mtime)}")
        return Response(page, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _public(ds: dict, p: dict) -> dict:
    """A dataset as the browser sees it, with how the studio reads it with no model (chart kind and headline)."""
    lang = (p.get("brief") or {}).get("lang") or build.lang_of((p.get("brief") or {}).get("brief", ""))
    try:
        ins = insight.read(ds, lang)
    except Exception:   # a reading is a hint; the table still shows
        traceback.print_exc()
        ins = {"kind": None, "title": ""}
    return {**D.public(ds), "reads_as": ins.get("kind"), "headline": ins.get("title") or ""}


def _first(p: dict) -> str:
    return build._first_line((p.get("request") or {}).get("prompt") or (p.get("brief") or {}).get("brief"))[:80]


def _read_forms(made: list[dict], taken: set[str]) -> list[dict]:
    """New uploads: personal values found, form-like sheets read into tidy tables (rules, no model)."""
    for ds in made:
        ds["private"] = privacy.scan(ds)
    taken = taken | {ds["name"] for ds in made}
    tidy = ontology.tidy_all(made, taken)   # header rows found inside the sheet, total rows dropped
    kept_raw = {ds["name"] for ds in made if ds.get("role") == "raw"}
    taken |= {ds["name"] for ds in tidy}
    forms = [ds for ds in made if ds.get("grid") and ds.get("role") != "raw"]
    extra = extract.auto(forms, taken) if forms else []
    for ds in extra:
        understand.carry_private(ds, made)
    out = made + tidy + extra
    understand.mark_raw(out)
    for ds in made:
        if ds["name"] in kept_raw:
            ds["role"] = "raw"
    return out


def _clean_answers(a: dict) -> dict:
    out = {}
    for k, v in list((a or {}).items())[:12]:
        if not re.fullmatch(r"q\d{1,2}|_note", str(k)):
            continue
        if isinstance(v, list):
            out[k] = [str(x)[:300] for x in v[:6]]
        elif v not in (None, ""):
            out[k] = str(v)[:2000]
    return out


def serve(host: str = "127.0.0.1", port: int = 8795, open_browser: bool = False) -> None:
    import uvicorn
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Deck Studio binds to this computer only (127.0.0.1)")
    if open_browser:
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(f"http://{host}:{port}/")).start()
    app = create_app()                      # first: it reads the saved connection, so the line below tells the truth
    print(f"Deck Studio on http://{host}:{port}/  ({model.start_line()})", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")
