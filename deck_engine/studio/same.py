"""Same format: one project holds the papers, any finished file is the format, and a new file comes out in that format.

/same/ (the page) and /api/same/... A project is somebody's papers: reports, records, tables of any size, pictures. They are
read once into numbered facts and serve every file made afterwards. A sample is a finished .pptx, .xlsx or .docx; samples are
shared by all projects and remember how they were used and what the person said to do differently. Each run keeps a record:
files, words of the person, every prompt and answer, the checks. Everything stays in the store on this computer; text goes to
a model only when its provider is on the allow list (intake.reach, Ascend by default)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import time
import traceback
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import any_sample, crunch, deck_like, pace, provider, sheet_like
from .cases import ai, assets, formats
from .cases import papers as P

ID = re.compile(r"^[0-9a-f]{12}$")
MAX_PAPER, MAX_TABLE, MAX_SAMPLE = 100_000_000, 3_000_000_000, 200_000_000
KIND = {".pptx": "deck", ".xlsx": "sheet", ".docx": "doc"}
MIME = {"pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "png": "image/png", "mp4": "video/mp4"}
JOBS: dict[str, dict] = {}


class SameError(ValueError):
    pass


class New(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    about: str = Field("", max_length=600)


class Change(BaseModel):
    name: str | None = Field(None, max_length=80)
    about: str | None = Field(None, max_length=600)
    pictures: dict[str, dict] | None = None            # {id: {"about": "", "use": true}}


class Make(BaseModel):
    sample: str = Field(max_length=12)
    request: str = Field(min_length=2, max_length=4000)
    lang: str = Field("zh", pattern="^(zh|en)$")
    extra: int = Field(0, ge=0, le=8)
    pages: int | None = Field(None, ge=1, le=80)


class Rule(BaseModel):
    text: str = Field(min_length=2, max_length=400)


# ------------------------------------------------------------------ the store

def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, o) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(json.dumps(o, ensure_ascii=False, indent=1), "utf-8")
    t.replace(p)


def _dir(store: Path, what: str, i: str) -> Path:
    d = store / "same" / what / i
    if not ID.match(i) or not d.is_dir():
        raise FileNotFoundError(i)
    return d


def _new(store: Path, what: str) -> Path:
    d = store / "same" / what / secrets.token_hex(6)
    d.mkdir(parents=True)
    return d


def projects(store: Path) -> list[dict]:
    got = [{**_read(d / "project.json", {}), "id": d.name} for d in (store / "same" / "projects").glob("*") if (d / "project.json").is_file()]
    return sorted(({k: p.get(k) for k in ("id", "name", "at", "about")} for p in got if not p.get("loose")), key=lambda p: -(p["at"] or 0))      # loose: a talk outside a project


def samples(store: Path) -> list[dict]:
    got = []
    for d in (store / "same" / "samples").glob("*"):
        m = _read(d / "sample.json")
        if not m:
            continue
        m.pop("struct", None)
        got.append({**m, "id": d.name})
    return sorted(got, key=lambda s: -(s.get("used") or s.get("at") or 0))


def new_project(store: Path, name: str, about: str) -> dict:
    d = _new(store, "projects")
    _write(d / "project.json", {"name": name.strip(), "about": about.strip(), "at": time.time(), "files": [], "pictures": []})
    return view(store, d.name)


def view(store: Path, pid: str) -> dict:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json", {})
    facts = _read(d / "facts.json", {})
    runs = [{**_read(r / "run.json", {}), "id": r.name} for r in (d / "runs").glob("*") if (r / "run.json").is_file()]
    fresh = facts.get("key") == _key(p)
    return {**p, "id": pid, "facts": {"n": len(facts.get("items") or []), "fresh": fresh, "queries": len(facts.get("queries") or [])}, "runs": sorted(runs, key=lambda r: -r.get("at", 0))}


def _papers(p: dict, skip=()) -> list[dict]:
    skip = set(skip or ())
    return [f for f in p.get("files") or [] if f.get("role") != "sample" and f.get("id") not in skip]


def _key(p: dict, skip=()) -> str:
    return hashlib.sha1(json.dumps([p.get("about"), [f["sha"] for f in _papers(p, skip)]], ensure_ascii=False).encode()).hexdigest()


def add_file(store: Path, pid: str, name: str, path: Path) -> dict:
    """One upload: a paper, a picture, a table of any size, or a zip or mail with several of them. `path` is on this disk already.
    No model is asked here: the page waits for this (project_space.read_new reads later, in the job that needs it)."""
    d = _dir(store, "projects", pid)
    if Path(name).suffix.lower() in crunch.TABLES and (path.stat().st_size > MAX_PAPER or crunch.big(path := _named(path, name))):
        parts, bad = [(name, None)], []
    else:
        try:
            parts, bad = formats.expand(name, path.read_bytes()), []
        except formats.FormatError as e:
            raise SameError(str(e)) from None
    added = []
    for part, blob in parts:
        f = path if blob is None else _named(path.parent / secrets.token_hex(8), part)
        if blob is not None:
            f.write_bytes(blob)
        try:
            added.append(_one(d, part, f))
        except (P.PaperError, crunch.CrunchError, SameError) as e:
            bad.append(str(e))
        finally:
            f.unlink(missing_ok=True)
    if not added:
        raise SameError("；".join(bad) or f"{name}：里面没有能读的文件")
    try:
        from .learnkit import hook as LK
        blob = path.read_bytes() if path.is_file() else None
        LK.after_upload(store, name, blob, "reference")
    except Exception:
        pass
    try:
        from .project_space import index_same
        index_same(d)
    except Exception:
        pass
    return {"added": added, "skipped": bad}


def _named(path: Path, name: str) -> Path:
    """The same file with its real ending, which the readers go by."""
    q = path.with_name(path.name + Path(name).suffix.lower())
    if path.is_file():
        path.replace(q)
    return q


def _one(d: Path, name: str, path: Path) -> dict:
    ext, fid, h = Path(name).suffix.lower(), secrets.token_hex(6), hashlib.sha1()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    p = _read(d / "project.json", {})
    if any(x["sha"] == h.hexdigest() for x in p["files"]):
        raise SameError(f"{name}：这份资料已经在项目里了")
    m = {"id": fid, "name": name, "sha": h.hexdigest(), "size": path.stat().st_size, "kind": "paper", "note": ""}
    (d / "files").mkdir(exist_ok=True)
    if ext in crunch.TABLES and crunch.big(path):
        m["kind"] = "table"
    else:
        blob = path.read_bytes()
        got = P.read(name, blob)
        lines = [" | ".join(c for c in r["cells"] if c) for r in got["rows"]]
        m["kind"] = "picture" if got["picture"] else "paper"
        m["note"] = {"scan": "扫描件，没有读出字", "ocr": "字是从图片里认出来的，请核对"}.get(got["note"], "")
        seen = {x["dh"] for x in p["pictures"]}
        for a in assets.of(name, blob):
            if a["kind"] == "chart":                    # the numbers of a chart are as good as a table
                c = a["chart"]
                lines += [f"图表「{a['title']}」{s.get('name') or ''}：" + "，".join(f"{k} = {v}" for k, v in zip(c.get("categories") or [], s.get("values") or []) if v is not None) for s in c.get("series") or []]
            if a["kind"] not in ("photo", "figure") or a["dh"] in seen:
                continue
            seen.add(a["dh"])
            pic = secrets.token_hex(6)
            (d / "pictures").mkdir(exist_ok=True)
            (d / "pictures" / f"{pic}{a['ext']}").write_bytes(a["blob"])
            p["pictures"].append({"id": pic, "ext": a["ext"], "dh": a["dh"], "file": fid, "name": name, "w": a["w"], "h": a["h"], "use": sum(q["use"] for q in p["pictures"]) < 40,
                                  "about": " ".join(x for x in (a["title"] or a["head"], *(a["near"][:1])) if x)[:160] or Path(name).stem})
        text = "\n".join(lines)
        if not text.strip() and not any(x["file"] == fid for x in p["pictures"]):
            raise SameError(f"{name}：里面没有读到字，也没有图")
        (d / "files" / f"{fid}.txt").write_text(text, "utf-8")
        m["chars"] = len(text)
    shutil.copyfile(path, d / "files" / f"{fid}{ext if ext != '.txt' else '.orig'}")
    p["files"].append(m)
    _write(d / "project.json", p)
    return m


def _paper_thumbs(store: Path, pid: str, fid: str) -> list[bytes]:
    """JPEG of every page of an uploaded PowerPoint. Office or LibreOffice when they are there, else a drawn page."""
    d = _dir(store, "projects", pid)
    f = next((x for x in _read(d / "project.json", {}).get("files") or [] if x["id"] == fid), None) if ID.match(fid) else None
    src = next((x for x in (d / "files").glob(f"{fid}.*") if x.suffix.lower() == ".pptx"), None) if f else None
    if not src:
        raise SameError("没有这份 PowerPoint")
    cache = d / "files" / f"{fid}.pages"
    cache.mkdir(exist_ok=True)
    had = sorted(cache.glob("p*.jpg"))
    if had:
        return [p.read_bytes() for p in had]
    out: list[bytes] = []
    try:
        n = _previews(cache, "pptx", src.read_bytes())
        out = [(cache / f"p{i:02d}.jpg").read_bytes() for i in range(1, n + 1) if (cache / f"p{i:02d}.jpg").is_file()]
    except Exception:
        out = []
    if not out:
        try:
            from . import refs
            tmp = cache / "raw"
            tmp.mkdir(exist_ok=True)
            n = refs.render_pptx(src, tmp, 40)
            from PIL import Image
            for i in range(1, n + 1):
                png = tmp / f"{i:02d}.png"
                if not png.is_file():
                    continue
                buf = io.BytesIO()
                Image.open(png).convert("RGB").save(buf, "JPEG", quality=82)
                out.append(buf.getvalue())
        except Exception:
            out = []
    if not out:
        out = _drawn_pptx(src)
    for i, blob in enumerate(out, 1):
        (cache / f"p{i:02d}.jpg").write_bytes(blob)
    return out


def _drawn_pptx(src: Path) -> list[bytes]:
    """A page picture from the slide's own words, when no Office renderer is on this computer."""
    from PIL import Image, ImageDraw
    from pptx import Presentation
    prs = Presentation(str(src))
    pics = []
    for slide in prs.slides:
        im = Image.new("RGB", (960, 540), (255, 255, 255))
        draw = ImageDraw.Draw(im)
        y = 36
        for sh in slide.shapes:
            if not getattr(sh, "has_text_frame", False):
                continue
            for para in sh.text_frame.paragraphs:
                line = (para.text or "").strip()
                if not line:
                    continue
                draw.text((40, y), line[:60], fill=(24, 24, 24))
                y += 32
                if y > 500:
                    break
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        pics.append(buf.getvalue())
    return pics


def drop_file(store: Path, pid: str, fid: str) -> dict:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json", {})
    p["files"] = [f for f in p["files"] if f["id"] != fid]
    for x in [x for x in p["pictures"] if x["file"] == fid]:
        (d / "pictures" / f"{x['id']}{x['ext']}").unlink(missing_ok=True)
    p["pictures"] = [x for x in p["pictures"] if x["file"] != fid]
    if ID.match(fid):
        for f in (d / "files").glob(f"{fid}.*"):
            f.unlink()
        shutil.rmtree(d / "files" / f"{fid}.pages", ignore_errors=True)
    _write(d / "project.json", p)
    try:
        from .project_space import index_same
        index_same(d)
    except Exception:
        pass
    return view(store, pid)


def change(store: Path, pid: str, x: Change) -> dict:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json", {})
    for k in ("name", "about"):
        if getattr(x, k) is not None:
            p[k] = getattr(x, k).strip()
    for q in p["pictures"]:
        c = (x.pictures or {}).get(q["id"]) or {}
        if "about" in c:
            q["about"] = str(c["about"])[:200]
        if "use" in c:
            q["use"] = bool(c["use"])
    _write(d / "project.json", p)
    return view(store, pid)


def mark(store: Path, pid: str, ids: list[str], **more) -> None:
    """Where a paper came from: the address of a page and the day it was read."""
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json", {})
    for f in p["files"]:
        if f["id"] in ids:
            f.update(more)
    _write(d / "project.json", p)


def add_sample(store: Path, name: str, blob: bytes, want: str = "", log=lambda t: None) -> dict:
    """Any file. What is not .pptx, .xlsx or .docx is rebuilt as one first (any_sample); `note` says so."""
    given, note, struct, page_pngs = name, "", [], []
    try:
        page_pngs, struct = _shots(name, blob)
    except Exception:
        page_pngs, struct = [], []
    if Path(name).suffix.lower() not in KIND:
        try:
            name, blob, note = any_sample.native(name, blob, want, log)
        except any_sample.AnyError as e:
            raise SameError(str(e)) from None
        if not page_pngs:
            try:
                page_pngs, struct = _shots(name, blob)
            except Exception:
                pass
    kind = KIND[Path(name).suffix.lower()]
    if kind == "deck":
        got = deck_like.learn(blob, name)
        say = f"{got['pages']} 页，{got['counts']['texts']} 处文字，{got['counts']['tables']} 张表，{got['counts']['charts']} 张图表，{got['counts']['photos']} 张图片"
    elif kind == "sheet":
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(blob))
        except Exception:
            raise SameError("这个 Excel 打不开。如果有密码，请先去掉") from None
        s = [sheet_like.Sheet(ws) for ws in wb.worksheets if ws.sheet_state == "visible"]
        if not any(x.rows for x in s):
            raise SameError("这个 Excel 是空的")
        say = f"{len(s)} 个表：" + "、".join(f"{x.name}（{len(x.cols)} 列）" if x.ok else f"{x.name}（填写表）" if x.rows else f"{x.name}（空的，会去掉）" for x in s)
        got = {"name": Path(name).stem[:80]}
    else:
        from doc_studio import like
        got = like.learn(blob, name)
        say = f"{got['counts']['sections']} 节，{got['counts']['fields']} 个填写项，{got['counts']['tables']} 张表"
    d = _new(store, "samples")
    (d / f"sample{Path(name).suffix.lower()}").write_bytes(blob)
    if page_pngs:
        (d / "pages").mkdir(exist_ok=True)
        for i, png in enumerate(page_pngs, 1):
            (d / "pages" / f"p{i:02d}.png").write_bytes(png)
        (d / "page.png").write_bytes(page_pngs[0])
    m = {"name": got.get("name") or Path(name).stem, "file": given, "note": note, "kind": kind, "say": say, "at": time.time(), "rules": [], "requests": [], "doc": {k: got.get(k) for k in ("kind", "lang")} if kind == "doc" else None,
         "struct": struct, "has_struct": bool(struct or page_pngs), "pages_n": len(page_pngs) or (got.get("pages") if kind == "deck" else None)}
    _write(d / "sample.json", m)
    try:
        from .learnkit import hook as LK
        LK.after_upload(store, given or name, blob, "same")
    except Exception:
        pass
    out = {**m, "id": d.name}
    out.pop("struct", None)
    return out


# ------------------------------------------------------------------ work

def _asker(record: list, log):
    def ask(system: str, prompt: str, need: str, images=None) -> dict:
        ok, why = ai.ready()
        if not ok:
            raise SameError(f"需要模型来写：{why}")
        from . import kb_fill
        t = time.time()
        got = kb_fill.ask(system, prompt, 32000, need, images=images) if images else kb_fill.ask(system, prompt, 32000, need)
        record.append({"for": need, "seconds": round(time.time() - t, 1), "system": system, "prompt": prompt, "answer": got})
        return got
    return ask


def read_facts(store: Path, pid: str, log=lambda m: None, record: list | None = None, skip=()) -> list[dict]:
    """All papers of the project as numbered facts, once. Tables are asked with SQL first; the answers are read like a paper.
    skip: file ids left out of this reading. A skipped reading is not written back, so the project's facts stay whole."""
    d = _dir(store, "projects", pid)
    p, had = _read(d / "project.json", {}), _read(d / "facts.json", {})
    skip = set(skip or ())
    if skip:
        p = {**p, "files": [f for f in p.get("files") or [] if f.get("id") not in skip]}
        had = {}
    if had.get("key") == _key(p) and had.get("items"):
        return had["items"]
    if not _papers(p):
        raise SameError("先放资料：周报、纪要、方案、数据表、简历都可以")
    record = [] if record is None else record
    first = len(record)
    ask, about = _asker(record, log), p.get("about") or p["name"]
    tables = [(f["name"], next((d / "files").glob(f"{f['id']}.*"))) for f in _papers(p) if f["kind"] == "table"]
    from doc_studio.like import number
    now, was = [f["sha"] for f in _papers(p)], had.get("shas") or []
    if had.get("items") and was and had.get("about") == p.get("about") and now[:len(was)] == was and not any(f["kind"] == "table" for f in _papers(p)[len(was):]):
        lines, cut = number(_texts(d, p), "")                       # papers were only added: the new lines alone are read
        new = {k: v for k, v in lines.items() if int(k[1:]) > had.get("lines", 0)}
        more = deck_like.collect(new, about, ask, log) if had.get("lines") and new else []
        if had.get("lines"):
            items = had["items"] + [{**x, "id": f"H{len(had['items']) + i}"} for i, x in enumerate(more, 1)]
            _write(d / "read.json", _read(d / "read.json", []) + record[first:])
            _write(d / "facts.json", {**had, "key": _key(p), "items": items, "shas": now, "lines": len(lines), "cut": cut, "at": time.time()})
            return items
    got = {"text": "", "queries": [], "failed": []}
    small = [(f["name"], q) for f in _papers(p) if f["kind"] == "paper" for q in (d / "files").glob(f"{f['id']}.*") if crunch.data(q)]
    if tables or small:
        log("把数据表放进本机数据库")
        db = d / "data.db"
        try:
            got = crunch.findings(db, crunch.load(tables + small, db), about, ask, log)
        except crunch.CrunchError:              # a small table was read line by line as well: go on without the sums
            if tables:
                raise
        (d / "files" / "findings.txt").write_text(got["text"], "utf-8")
    files = _texts(d, p)
    lines, cut = number(files, "")
    if not lines:
        raise SameError("这些资料里没有读到文字")
    sums = {s for t in got["text"].splitlines() for s in number([("", t)])[0].values()}
    items = deck_like.collect({k: v for k, v in lines.items() if v not in sums} or lines, about, ask, log)
    back = {}
    for k, v in lines.items():
        back.setdefault(v, k)
    for t, q in zip(got.get("facts") or [], got["queries"]):            # the answers of the data go in whole, no model retells them
        src = [back[s] for ln in got["text"].splitlines() if ln.startswith(q["title"] + "：") for s in number([("", ln)])[0].values() if s in back]
        if src and len(t) < 1500:
            items.append({"id": f"H{len(items) + 1}", "type": "data", "text": t, "when": "", "src": src})
    if not items:
        raise SameError("资料里没有找到和这个项目有关的内容：请在「写的是谁、什么事」里说清楚")
    items += deck_like.derive(items, about, ask)
    if not skip:
        _write(d / "read.json", record[first:])          # the reading belongs to the record of every file made from these papers
        _write(d / "facts.json", {"key": _key(p), "items": items, "queries": got["queries"], "failed": got["failed"], "cut": cut, "at": time.time(), "about": p.get("about"), "shas": now, "lines": len(lines)})
    return items


def _texts(d: Path, p: dict) -> list[tuple[str, str]]:
    out = [(f["name"], (d / "files" / f"{f['id']}.txt").read_text("utf-8")) for f in _papers(p) if f["kind"] != "table" and (d / "files" / f"{f['id']}.txt").is_file()]
    if (d / "files" / "findings.txt").is_file():
        tabs = [f["name"] for f in _papers(p) if Path(f["name"]).suffix.lower() in crunch.TABLES]
        out.insert(0, (tabs[0] if tabs else "数据分析", (d / "files" / "findings.txt").read_text("utf-8")))
    return [x for x in out if x[1].strip()]


def make(store: Path, pid: str, x: Make, log=lambda m: None, known: str = "", more: dict | None = None, *, skip=(), how: dict | None = None) -> dict:
    """known: lines of memory for the writer. more: kept in run.json with the run. skip: file ids left out of this make.
    how: what the knowledge shelf gives to this request (know/use.py), its facts beside those of the papers."""
    d, sd = _dir(store, "projects", pid), _dir(store, "samples", x.sample)
    s, t0, record = _read(sd / "sample.json", {}), time.time(), []
    p = _read(d / "project.json", {})
    if skip:
        p = {**p, "files": [f for f in p.get("files") or [] if f.get("id") not in set(skip)]}
    blob = next(sd.glob("sample.*[xX]")).read_bytes()
    from . import plan_pack as PP
    papers = PP.paper_files(d, p)
    if PP.fits(blob, papers, x.request, s.get("kind") or ""):
        return PP.into_same(store, pid, x, d, sd, s, p, blob, papers, t0, log, known, more)
    ask = _asker(record, log)
    from .know import use as KU
    try:
        facts = read_facts(store, pid, log, record, skip=skip)
    except SameError:
        if not how:
            raise
        facts = []                                  # the process alone is the content
    files = _texts(d, p)
    if how:
        facts = facts + how["facts"]
        files = files + [KU.text(how)] if s["kind"] == "doc" else files
    from . import same_form as SF
    from . import same_learn as L
    x = x.model_copy(update={"lang": SF.lang_of("\n".join(t for _, t in files), x.request)})
    want = x.request.strip() + (f"\nAbout: {p['about']}" if p.get("about") else "") + (f"\nKnown about the person and the project:\n{known}" if known else "") + (f"\n{KU.RULE[x.lang]}" if how else "") + ("\nWhat the person wants in every file of this format:\n" + "\n".join(f"- {r}" for r in s["rules"]) if s.get("rules") else "")
    mine = pics = []
    if s["kind"] != "sheet":
        mine = [q for q in p["pictures"] if q["use"] and not any(f["id"] == q["file"] and f.get("role") == "sample" for f in p["files"])][:40]
        pics = [(q["name"], (d / "pictures" / f"{q['id']}{q['ext']}").read_bytes(), q["about"]) for q in mine]
    if s.get("struct"):
        from . import same_see as V
        want += "\nLocal reading of the sample (places, palette, charts, tables, alignment). Rebuild native parts in these places:\n" + "\n---\n".join(V.prompt_of(q) for q in s["struct"][:80])
    rd = d / "runs" / secrets.token_hex(6)
    rd.mkdir(parents=True)
    if s["kind"] == "deck":
        if s.get("note") and Path(s["file"]).suffix.lower() in any_sample.LOOSE:
            want += "\nThe drawings of this sample (rings, funnels, flows) are fixed pictures with text boxes over them. When one is left on a page, use that page only when the new matter has as many parts as the drawing, and fill every text box on it."
        from . import private_style as PS
        house = PS.prompt_text(PS.load(), "deck", x.lang, sample_wins=True)
        if house:
            want += "\n" + house
        if x.pages is None:
            x = x.model_copy(update={"pages": len(deck_like.Sample(blob).pages)})
        r, out, ext, n, fid = _deck_with_fidelity(blob, files, pics, want, ask, x, log, facts, sd, rd)
        from . import private_style as PS
        PS.apply_report(r["report"])
        from . import require as RQ
        need = RQ.parse(x.request)
        produced = ["pptx"]
        if need.get("wants_xlsx"):
            (rd / "out.xlsx").write_bytes(RQ.facts_xlsx(facts, r.get("plan", {}).get("story") or "事实"))
            produced.append("xlsx")
            r["report"]["more"] = [{"name": "Excel", "en": "Excel",
                                    "url": f"/api/same/projects/{pid}/runs/{rd.name}/table?download=1"}]
        names = [str(f.get("text") or "") for f in facts if f.get("type") == "person"]
        faults = RQ.check(RQ.pptx_text(out), need, names, produced)
        if faults:
            r["report"]["ok"] = False
            r["report"]["require"] = faults
        small = PP._under_9pt(out)
        if small:
            r["report"]["ok"] = False
            r["report"]["empty"] = list(r["report"].get("empty") or []) + small
        r["report"]["formats"] = produced
    elif s["kind"] == "sheet":
        r = sheet_like.write(blob, files, want, ask, x.lang, log, facts)
        from . import private_style as PS
        PS.apply_report(r["report"])
        out, ext = r["xlsx"], "xlsx"
        (rd / f"out.{ext}").write_bytes(out)
        log("画预览图")
        n = _previews(rd, ext, out)
        fid = _fidelity_of(sd, rd, n, s)
        r["report"]["fidelity"] = fid
    else:
        from doc_studio import like
        from . import private_style as PS
        house = PS.prompt_text(PS.load(), "doc", x.lang, sample_wins=True)
        if house:
            want += "\n" + house
        r = like.write(blob, files, want, ask, (s.get("doc") or {}).get("kind") or "other", x.lang, log=log, photos=pics)
        from . import private_style as PS
        PS.apply_report(r["report"])
        out, ext = r["docx"], "docx"
        (rd / f"out.{ext}").write_bytes(out)
        log("画预览图")
        n = _previews(rd, ext, out)
        fid = _fidelity_of(sd, rd, n, s)
        r["report"]["fidelity"] = fid
    if fid.get("vision") in ("skipped", "failed"):
        r["report"]["visual_check"] = fid.get("vision")
    if s.get("note"):
        r["report"]["rebuilt"] = s["note"]
        if "底图里" in s["note"]:                       # an old drawing may still stand behind new figures: that is never "checked"
            r["report"]["ok"] = False
    run = {"at": time.time(), "sample": s["name"], "kind": s["kind"], "ext": ext, "request": x.request, "seconds": round(time.time() - t0), "calls": len(record), "previews": n, "report": r["report"], "how": "same", "sample_id": x.sample, "lang": x.lang, **(more or {})}
    from .cases import ai as _ai
    pages = [{"title": max(q.get("texts") or [{"text": ""}], key=lambda t: float(t.get("size") or 0)).get("text") if q.get("texts") else "",
              "role": "chart" if q.get("charts") else "table" if q.get("tables") else "cover" if i == 0 else "page",
              "charts": q.get("charts"), "tables": q.get("tables")} for i, q in enumerate(s.get("struct") or [])]
    ask_learn = None
    if _ai.ready()[0]:
        ask_learn = lambda p, pics=None: ask("You name the topic, a short type name, per-page ideas and documents to fetch. JSON only. No file names, no company names.", p, "learn")
    run["learned"] = L.remember(store, pid, run, s, pages, s.get("struct") or [], ask=ask_learn)
    _write(rd / "run.json", run)
    read = _read(d / "read.json", [])
    (rd / "record.md").write_text(_record(p, s, x, run, record if record[:len(read)] == read else read + record), "utf-8")
    s["requests"] = [x.request, *[q for q in s.get("requests") or [] if q != x.request]][:5]
    s["used"] = time.time()
    _write(sd / "sample.json", s)
    return {**run, "id": rd.name}


def _vision_fill(st: dict, png: bytes) -> dict:
    """When a vision model exists, fill empty titles from the picture. OCR/regions stay the local reading."""
    if any(str(t.get("text") or "").strip() for t in st.get("texts") or []):
        return st
    see = any_sample._see()
    if not see:
        return st
    try:
        from . import jsonfix
        raw = see(
            "Read this slide picture. JSON only: {\"title\":\"\"}. "
            "The title is the largest heading. Empty string if none.",
            [png],
        )
        got = jsonfix.json_from(raw if isinstance(raw, str) else json.dumps(raw))
        title = str((got or {}).get("title") or "").strip()
        if title:
            W = (st.get("size") or [960, 540])[0]
            st.setdefault("texts", []).insert(
                0, {"text": title[:120], "box": [24, 18, min(float(W) * 0.72, 700), 64], "size": 28})
    except Exception:
        pass
    return st


def _plain_struct(s: dict) -> dict:
    """Structure without picture bytes: safe to keep in sample.json."""
    if not s:
        return {}
    pics = [{k: v for k, v in p.items() if k != "png"} for p in s.get("pictures") or []]
    charts = [{k: v for k, v in c.items() if k != "bars"} for c in s.get("charts") or []]
    return {**{k: v for k, v in s.items() if k not in ("pictures", "charts")}, "pictures": pics, "charts": charts}


def _shots(name: str, blob: bytes) -> tuple[list[bytes], list[dict]]:
    """Page pictures and local readings of a sample: picture, PDF, or PPTX when a renderer is there."""
    from . import same_see as V
    ext = Path(name).suffix.lower()
    if ext in any_sample.PICTURE:
        png, size = any_sample._png(blob)
        st = V.page(png, size)
        return [png], [_plain_struct(_vision_fill(st, png))]
    if ext == ".pdf":
        from .. import pdfread
        pngs, structs = [], []
        doc = pdfread.open_pdf(blob)
        with doc:
            for i in range(min(len(doc), any_sample.MAX_PAGES)):
                pngs.append(pdfread.render_png(doc[i], width=1280))
                structs.append(_plain_struct(_vision_fill(V.of_pdf_page(doc[i]), pngs[-1])))
        return pngs, structs
    if ext in {".pptx", ".pptm"}:
        import tempfile
        from . import refs
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "s.pptx"
            src.write_bytes(blob)
            out = Path(tmp) / "pages"
            out.mkdir()
            n = refs.render_pptx(src, out, any_sample.MAX_PAGES)
            pngs = [(out / f"{i:02d}.png").read_bytes() for i in range(1, n + 1) if (out / f"{i:02d}.png").is_file()]
        structs = [_plain_struct(V.page(p)) for p in pngs]
        return pngs, structs
    return [], []


def _sample_pngs(sd: Path) -> list[bytes]:
    pages = sd / "pages"
    if pages.is_dir():
        got = [p.read_bytes() for p in sorted(pages.glob("p*.png"))]
        if got:
            return got
    if (sd / "page.png").is_file():
        return [(sd / "page.png").read_bytes()]
    return []


def _render_pngs(rd: Path, n: int) -> list[bytes]:
    out = []
    for i in range(1, n + 1):
        f = rd / f"p{i:02d}.jpg"
        if f.is_file():
            out.append(f.read_bytes())
    return out


def _deck_with_fidelity(blob, files, pics, want, ask, x, log, facts, sd, rd) -> tuple:
    """Write, preview, score every page, repair, keep the better round."""
    from . import same_fidelity as F
    sample_pngs = _sample_pngs(sd)
    see = any_sample._see()
    budget = int(os.environ.get("DECK_SAME_VISION_BUDGET", "12"))
    rounds = 3 if see is not None else 2
    last = {}

    def write_and_render(notes):
        extra = want
        shots, only = None, None
        if notes:
            extra += "\nRepair only the failing slots of the last rebuild. Look at the page picture. Differences still visible:\n- " + "\n- ".join(notes[:12])
            raw = list(last.get("pngs") or [])
            shots = [F.failing_area(p, sample_pngs[i] if i < len(sample_pngs) else None) for i, p in enumerate(raw)]
            only = F.faulty_pages(notes) or None
        r = deck_like.write(blob, files, pics, extra, ask, x.lang, x.extra, log, facts, pages=x.pages,
                            prior=last.get("payload"), only_pages=only, shots=shots)
        n = _previews(rd, "pptx", r["pptx"])
        pngs = _render_pngs(rd, n)
        last.clear()
        last.update(payload=r, pngs=pngs)
        return {"pngs": pngs, "payload": r, "out": r["pptx"], "n": n}

    if not sample_pngs:
        got = write_and_render([])
        r, out, n = got["payload"], got["out"], got["n"]
        fid = F.skipped("no sample page picture to compare")
        r["report"]["fidelity"] = fid
        (rd / "out.pptx").write_bytes(out)
        _write(rd / "pages.json", {"same": x.sample, "pages": r["pages"], "frame": r["frame"], "drawn": r["drawn"], "lang": x.lang})
        return r, out, "pptx", n, fid
    loop = F.repair_loop(sample_pngs, write_and_render, see, rounds=rounds, budget=budget)
    if not loop.get("ok"):
        raise SameError(loop.get("fidelity", {}).get("why") or "胶片没有做出来")
    r, out, n, fid = loop["payload"], loop["out"], loop["n"], loop["fidelity"]
    native = F.style_faults(F.look_of(blob), F.look_of(out))
    if native:
        fid = {**fid, "ok": False, "layout": list(fid.get("layout") or []) + [{"n": 0, "fails": native}]}
    r["report"]["fidelity"] = fid
    r["report"]["fidelity_rounds"] = loop.get("history")
    r["report"]["fidelity_round"] = loop.get("round")
    if fid.get("layout"):
        r["report"]["ok"] = False
        r["report"]["layout"] = fid["layout"]
    log("画预览图")
    n = _write_best(rd, out, n)
    _write(rd / "pages.json", {"same": x.sample, "pages": r["pages"], "frame": r["frame"], "drawn": r["drawn"], "lang": x.lang})
    return r, out, "pptx", n, fid


def _fidelity_of(sd: Path, rd: Path, n: int, s: dict) -> dict:
    """Local similarity of every stored sample page to the rebuild. Vision model is optional and bounded."""
    from . import same_fidelity as F
    sample_pngs = _sample_pngs(sd)
    renders = _render_pngs(rd, n)
    if not sample_pngs or not renders:
        return F.skipped("no sample page picture to compare")
    return F.compare_pages(sample_pngs, renders, any_sample._see(), int(os.environ.get("DECK_SAME_VISION_BUDGET", "12")))


def vary_sample(store: Path, sid: str, n: int = 3, seed: int = 1, log=lambda t: None, render=None, content: dict | None = None) -> dict:
    """Several distinct looks from one sample. Exact-same stays the faithful option. Designed by the model, engine-rendered."""
    from . import same_see as V
    from . import same_vary as Y
    d = _dir(store, "samples", sid)
    s = _read(d / "sample.json", {})
    struct = (s.get("struct") or [None])[0]
    if not struct and (d / "page.png").is_file():
        struct = V.page((d / "page.png").read_bytes())
    if not struct:
        raise SameError("这份样例还没有本地读出的结构。请先用图片或 PDF 上传")
    ok, why = ai.ready()
    if not ok:
        raise SameError(f"需要模型来设计几种样子：{why}")
    rec = []
    asker = _asker(rec, log)
    ask = lambda prompt, pics=None: asker("You design distinct canvas slides from a local reading of a sample.", prompt, "vary")
    if render is None:
        from .. import engine
        render = lambda spec: engine.render(spec, formats=("png", "pptx"))
    content = content if content is not None else {"request": (s.get("requests") or [""])[0],
                                                   "note": "Keep the new job's words and figures. Do not copy the sample's old sentences."}
    from . import same_design as D
    try:
        rows = Y.make(struct, n, ask, render, content)
    except D.DesignError as e:
        raise SameError(f"模型没做成几种样子：{e}") from None
    if not rows:
        raise SameError("几种样子都没有通过观感检查")
    out = d / "vary"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    items = []
    for r in rows:
        i = r["i"]
        row = {"i": i, "ok": True, "quality": r.get("quality")}
        if r.get("png"):
            (out / f"{i:02d}.png").write_bytes(r["png"])
            row["png"] = True
        if r.get("pptx"):
            (out / f"{i:02d}.pptx").write_bytes(r["pptx"])
            row["pptx"] = True
        _write(out / f"{i:02d}.json", r.get("spec") or {})
        items.append(row)
    rec = {"n": n, "items": items, "faithful": "exact-same stays the sample itself", "picked": None}
    _write(out / "vary.json", rec)
    return {**rec, "id": sid}


def pick_vary(store: Path, sid: str, i: int) -> dict:
    """Keep one passing variation as the chosen download, and make it the sample the next deck follows."""
    d = _dir(store, "samples", sid)
    v = d / "vary"
    rec = _read(v / "vary.json", {})
    row = next((x for x in rec.get("items") or [] if x.get("i") == i and x.get("ok")), None)
    pptx = v / f"{i:02d}.pptx"
    if not row or not pptx.is_file():
        raise SameError("没有这个样子，或它没有通过观感检查")
    rec["picked"] = i
    rec["applied"] = True
    _write(v / "vary.json", rec)
    src = d / "sample.pptx"
    orig = d / "sample.orig.pptx"
    if src.is_file() and not orig.is_file():
        shutil.copyfile(src, orig)
    blob = pptx.read_bytes()
    src.write_bytes(blob)
    m = _read(d / "sample.json", {})
    m["kind"] = "deck"
    m["picked_vary"] = i
    m["say"] = (m.get("say") or "") + f"。已改用样子 {i}"
    try:
        page_pngs, struct = _shots("sample.pptx", blob)
    except Exception:
        page_pngs, struct = [], []
    if page_pngs:
        pages = d / "pages"
        if pages.is_dir():
            shutil.rmtree(pages)
        pages.mkdir()
        for n, png in enumerate(page_pngs, 1):
            (pages / f"p{n:02d}.png").write_bytes(png)
        (d / "page.png").write_bytes(page_pngs[0])
        m["struct"] = struct
        m["pages_n"] = len(page_pngs)
        m["has_struct"] = True
    _write(d / "sample.json", m)
    return rec


def _drawable(blob: bytes) -> bytes:
    """For the picture only: LibreOffice mixes up a character that stands in upright and in vertical text of one font, so
    vertical text is drawn with a sister font."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as i, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as o:
        for n in i.infolist():
            d = i.read(n)
            if n.filename.startswith("ppt/slides/slide"):
                t = d.decode("utf-8")
                t = re.sub(r"<p:txBody>(?:(?!</p:txBody>).)*?</p:txBody>", lambda m: m[0] if not re.search(r'<a:bodyPr[^>]*vert="(eaVert|wordArtVertRtl)"', m[0]) else re.sub(r"<a:(ea|latin) [^>]*/>", "", m[0]).replace("</a:rPr>", '<a:latin typeface="Noto Sans CJK HK"/><a:ea typeface="Noto Sans CJK HK"/></a:rPr>'), t, flags=re.S)
                d = t.encode("utf-8")
            o.writestr(n, d)
    return out.getvalue()


def _write_best(rd: Path, out: bytes, n: int) -> int:
    """The better repair round is the file and the previews the person gets, not the last round."""
    for f in rd.glob("p*.jpg"):
        f.unlink()
    (rd / "out.pptx").write_bytes(out)
    return _previews(rd, "pptx", out) or n


def _previews(rd: Path, ext: str, blob: bytes, most: int = 40) -> int:
    """Pictures of the pages, when this computer has Office or LibreOffice. The file is complete without them."""
    try:
        pdf = formats.convert(f"x.{ext}", _drawable(blob) if ext == "pptx" and os.name != "nt" else blob, ".pdf")
        from .. import pdfread
        with pdfread.open_pdf(pdf) as doc:
            n = min(most, len(doc))
            for i in range(n):
                w, h = doc[i].get_size()
                im = doc[i].render(scale=min(1500 / w, 1900 / h)).to_pil().convert("RGB")
                im.save(rd / f"p{i + 1:02d}.jpg", "JPEG", quality=82)
        return n
    except Exception:
        return 0


def _record(p: dict, s: dict, x: Make, run: dict, calls: list) -> str:
    """The whole run on paper: what went in, what was asked, what came back, what was checked."""
    rep = run["report"]
    out = [f"# 过程记录：{p['name']}", "", f"- 样例：{s['file']}（{s['say']}）{s.get('note') or ''}", f"- 要求：{x.request}", f"- 写的是：{p.get('about') or p['name']}",
           f"- 资料：{'；'.join(f['name'] for f in p['files'])}", f"- 图片：{'；'.join(q['about'] for q in p['pictures'] if q['use']) or '没有'}",
           f"- 用时 {run['seconds']} 秒，问了模型 {run['calls']} 次（下面还包括读资料时的提问，那几次只做一遍）", "", "## 检查结果", "", "```json", json.dumps(rep, ensure_ascii=False, indent=1), "```", ""]
    for i, c in enumerate(calls, 1):
        out += [f"## 第 {i} 次提问（{c['seconds']} 秒）", "", "### 系统提示词", "", "````text", c["system"], "````", "", "### 内容", "", "````text", c["prompt"], "````", "", "### 模型的回答", "", "````json", json.dumps(c["answer"], ensure_ascii=False, indent=1), "````", ""]
    return "\n".join(out)


# ------------------------------------------------------------------ http

def build(store, pool, render, static: Path) -> APIRouter:
    r = APIRouter()
    errors = (SameError, deck_like.DeckLikeError, sheet_like.SheetLikeError, crunch.CrunchError, ValueError)

    def run(fn, *a):
        try:
            return fn(store(), *a)
        except FileNotFoundError:
            raise HTTPException(404, {"error": "not found"}) from None
        except errors as e:
            raise HTTPException(422, {"error": str(e)}) from None

    def job(fn, *a) -> dict:
        jid = secrets.token_hex(6)
        JOBS[jid] = {"id": jid, "state": "running", "say": "", "does": fn.__name__, "at": time.time()}
        for old in sorted(JOBS, key=lambda j: JOBS[j]["at"])[:-40]:
            JOBS.pop(old, None)

        def work():
            j = JOBS[jid]
            try:
                j["result"] = fn(store(), *a, lambda m: j.update(say=str(m)))
                j["state"] = "done"
            except errors as e:
                j.update(state="failed", error=provider.words(e))
            except Exception as e:
                traceback.print_exc()
                j.update(state="failed", error=f"{type(e).__name__}: {str(e)[:200]}")
        pool.submit(pace.heard(JOBS[jid], work))
        return {"job": jid}

    async def to_disk(request: Request, limit: int) -> Path:
        """The upload goes to disk as it comes: a table of a gigabyte never sits in memory."""
        t = store() / "same" / "incoming"
        t.mkdir(parents=True, exist_ok=True)
        f, n = t / secrets.token_hex(8), 0
        try:
            with f.open("wb") as o:
                async for b in request.stream():
                    n += len(b)
                    if n > limit:
                        raise HTTPException(422, {"error": f"超过 {limit // 1_000_000} MB"})
                    o.write(b)
        except BaseException:
            f.unlink(missing_ok=True)
            raise
        return f

    @r.get("/api/same")
    def home():
        from . import same_learn as L
        ok, why = ai.ready()
        return {"projects": projects(store()), "samples": samples(store()), "ai": {"ready": ok, "why": why},
                "kinds": L.kinds(store()), "topics": L.topics(store())}

    @r.get("/api/same/jobs/{jid}")
    def job_state(jid: str):
        if jid not in JOBS:
            raise HTTPException(404, {"error": "no such job"})
        return pace.add(JOBS[jid])

    @r.post("/api/same/projects")
    def new(x: New):
        return run(new_project, x.name, x.about)

    @r.get("/api/same/projects/{pid}")
    def see(pid: str):
        return run(view, pid)

    @r.patch("/api/same/projects/{pid}")
    def patch(pid: str, x: Change):
        return run(change, pid, x)

    @r.delete("/api/same/projects/{pid}")
    def gone(pid: str):
        shutil.rmtree(run(lambda s: _dir(s, "projects", pid)))
        return {"ok": True}

    @r.post("/api/same/projects/{pid}/files")
    async def upload(pid: str, filename: str, request: Request):
        from starlette.concurrency import run_in_threadpool
        name = re.sub(r"[\\/\x00-\x1f]+", "_", filename)[-160:]
        run(lambda s: _dir(s, "projects", pid))
        f = await to_disk(request, MAX_TABLE if Path(name).suffix.lower() in crunch.TABLES else MAX_PAPER)
        try:
            return await run_in_threadpool(run, add_file, pid, name, f)
        finally:
            f.unlink(missing_ok=True)

    @r.delete("/api/same/projects/{pid}/files/{fid}")
    def unload(pid: str, fid: str):
        return run(drop_file, pid, fid)

    @r.get("/api/same/projects/{pid}/files/{fid}")
    def paper(pid: str, fid: str):
        d = run(lambda s: _dir(s, "projects", pid))
        f = next((x for x in _read(d / "project.json", {}).get("files") or [] if x["id"] == fid), None) if ID.match(fid) else None
        src = next((x for x in (d / "files").glob(f"{fid}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()), None) if f else None
        src = src or ((d / "files" / f"{fid}.txt") if f and (d / "files" / f"{fid}.txt").is_file() else None)
        if not src:
            raise HTTPException(404, {"error": "no such file"})
        return FileResponse(src, filename=f["name"])

    @r.get("/api/same/projects/{pid}/files/{fid}/pages")
    def paper_pages(pid: str, fid: str):
        pics = run(lambda s: _paper_thumbs(s, pid, fid))
        return {"pages": [f"/api/same/projects/{pid}/files/{fid}/pages/{i}.jpg" for i in range(1, len(pics) + 1)]}

    @r.get("/api/same/projects/{pid}/files/{fid}/pages/{n}.jpg")
    def paper_page(pid: str, fid: str, n: int):
        pics = run(lambda s: _paper_thumbs(s, pid, fid))
        if not 1 <= n <= len(pics):
            raise HTTPException(404, {"error": "no such page"})
        return Response(pics[n - 1], media_type="image/jpeg")

    @r.get("/api/same/projects/{pid}/pictures/{pic}")
    def picture(pid: str, pic: str):
        d = run(lambda s: _dir(s, "projects", pid))
        f = next((d / "pictures").glob(f"{pic}.*"), None) if ID.match(pic) else None
        if not f:
            raise HTTPException(404, {"error": "no such picture"})
        return FileResponse(f)

    @r.post("/api/same/projects/{pid}/read")
    def read(pid: str):
        run(lambda s: _dir(s, "projects", pid))
        return job(lambda s, log: {"n": len(read_facts(s, pid, log))})

    @r.get("/api/same/projects/{pid}/facts")
    def facts(pid: str):
        return _read(run(lambda s: _dir(s, "projects", pid)) / "facts.json", {"items": [], "queries": []})

    @r.post("/api/same/projects/{pid}/make")
    def make_(pid: str, x: Make):
        run(lambda s: (_dir(s, "projects", pid), _dir(s, "samples", x.sample)))
        return job(lambda s, log: make(s, pid, x, log))

    @r.get("/api/same/projects/{pid}/runs/{rid}/{what}")
    def out(pid: str, rid: str, what: str):
        d = run(lambda s: _dir(s, "projects", pid)) / "runs" / rid
        meta = _read(d / "run.json") if ID.match(rid) else None
        if not meta or not re.fullmatch(r"p\d\d\.jpg|s\d-\d\.jpg|record\.md|file|table", what):
            raise HTTPException(404, {"error": "not found"})
        if what.endswith(".jpg"):
            if not (d / what).is_file():
                raise HTTPException(404, {"error": "not found"})
            return FileResponse(d / what)
        if what == "file" and not (d / f"out.{meta['ext']}").is_file() and (d / "spec.json").is_file():
            from .work import desk                      # a small change shows its pages first; the file is written on demand
            desk.pptx(d, render)
        p = _read(d.parent.parent / "project.json", {})
        stem = re.sub(r"[^\w. -]+", " ", meta["sample"] if meta.get("how") in ("new", "hand") else f"{p.get('name')} {meta['sample']}").strip()[:80]
        if what == "table":                                 # the workbook that belongs to a report: the mail table and the lists
            if not (d / "out.xlsx").is_file():
                raise HTTPException(404, {"error": "not found"})
            return FileResponse(d / "out.xlsx", media_type=MIME["xlsx"], headers={"Content-Disposition": f"attachment; filename=\"file.xlsx\"; filename*=UTF-8''{quote(stem + '.xlsx')}"})
        name = f"{stem}.{meta['ext']}" if what == "file" else f"{stem} 过程记录.md"
        return FileResponse(d / (f"out.{meta['ext']}" if what == "file" else what), media_type=MIME[meta["ext"]] if what == "file" else "text/markdown; charset=utf-8",
                            headers={"Content-Disposition": f"attachment; filename=\"file.{meta['ext'] if what == 'file' else 'md'}\"; filename*=UTF-8''{quote(name)}"})

    @r.post("/api/same/samples")
    async def sample(filename: str, request: Request):
        from starlette.concurrency import run_in_threadpool
        f = await to_disk(request, MAX_SAMPLE)
        try:
            return await run_in_threadpool(run, add_sample, filename[-160:], f.read_bytes())
        finally:
            f.unlink(missing_ok=True)

    @r.delete("/api/same/samples/{sid}")
    def unsample(sid: str):
        shutil.rmtree(run(lambda s: _dir(s, "samples", sid)))
        return {"ok": True}

    @r.get("/api/same/samples/{sid}")
    def sample_file(sid: str):
        d = run(lambda s: _dir(s, "samples", sid))
        m = _read(d / "sample.json", {})
        src = next(d.glob("sample.*[xX]"), None)
        if not src:
            raise HTTPException(404, {"error": "no such sample"})
        return FileResponse(src, filename=m.get("name") or src.name)

    @r.post("/api/same/samples/{sid}/rules")
    def rule(sid: str, x: Rule):
        """What the person said after looking at a result: it holds for every file made from this sample from now on."""
        d = run(lambda s: _dir(s, "samples", sid))
        m = _read(d / "sample.json", {})
        m["rules"] = [*[q for q in m.get("rules") or [] if q != x.text.strip()], x.text.strip()][-20:]
        _write(d / "sample.json", m)
        return {**m, "id": sid}

    @r.delete("/api/same/samples/{sid}/rules/{n}")
    def unrule(sid: str, n: int):
        d = run(lambda s: _dir(s, "samples", sid))
        m = _read(d / "sample.json", {})
        if 0 <= n < len(m.get("rules") or []):
            m["rules"].pop(n)
            _write(d / "sample.json", m)
        return {**m, "id": sid}

    class Vary(BaseModel):
        n: int = Field(3, ge=1, le=8)
        seed: int = Field(1, ge=0, le=9999)
        request: str = Field("", max_length=4000)
        note: str = Field("", max_length=2000)
        content: dict | None = None

    @r.post("/api/same/samples/{sid}/vary")
    def vary(sid: str, x: Vary):
        run(lambda s: _dir(s, "samples", sid))
        content = x.content if x.content is not None else None
        if content is None and (x.request or x.note):
            content = {"request": x.request, "note": x.note}
        return run(lambda s: vary_sample(s, sid, x.n, x.seed, content=content))

    @r.get("/api/same/samples/{sid}/vary/{name}")
    def vary_pic(sid: str, name: str):
        d = run(lambda s: _dir(s, "samples", sid)) / "vary"
        f = d / name if re.fullmatch(r"\d{2}\.(png|pptx)", name) else None
        if not f or not f.is_file():
            raise HTTPException(404, {"error": "not found"})
        if name.endswith(".pptx"):
            return FileResponse(f, media_type=MIME["pptx"],
                                headers={"Content-Disposition": f'attachment; filename="look-{name}"'})
        return FileResponse(f)

    class Pick(BaseModel):
        i: int = Field(..., ge=1, le=8)

    @r.post("/api/same/samples/{sid}/vary/pick")
    def vary_pick(sid: str, x: Pick):
        return run(pick_vary, sid, x.i)

    @r.get("/api/same/kinds")
    def kinds(which: str = ""):
        from . import same_learn as L
        return {"kinds": L.kinds(store(), which)}

    @r.get("/api/same/kinds/{kid}/needs")
    def kind_needs(kid: str):
        from . import same_learn as L
        try:
            return run(L.needs_of, kid)
        except Exception as e:
            raise HTTPException(404, {"error": str(e)}) from None

    @r.get("/api/same/kinds/{kid}/pack.zip")
    def kind_export(kid: str):
        from . import same_learn as L
        t = store() / "same" / "incoming"
        t.mkdir(parents=True, exist_ok=True)
        f = t / f"{kid}-pack.zip"
        try:
            run(L.export_kind, kid, f)
        except Exception as e:
            raise HTTPException(422, {"error": str(e)}) from None
        return FileResponse(f, media_type="application/zip",
                            headers={"Content-Disposition": f"attachment; filename=\"{kid}-pack.zip\""})

    @r.post("/api/same/kinds/install")
    async def kind_install(request: Request):
        from . import same_learn as L
        f = await to_disk(request, 20_000_000)
        try:
            return run(lambda s, p: L.install_kind(s, Path(p).read_bytes()), str(f))
        finally:
            f.unlink(missing_ok=True)

    @r.get("/api/same/topics")
    def topics():
        from . import same_learn as L
        return {"topics": L.topics(store())}
    return r
