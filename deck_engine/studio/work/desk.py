"""Projects, talks and files, and everything that is made from them.

A talk belongs to a project, or to none: then it has a small shelf of its own ("loose") that can move into a project later with
its files and results. A project is the one of studio/same.py: papers read once into facts, pictures, tables in a local
database, results. Added here: the talks, the memory, the look the project keeps. A result is never overwritten: a change makes
a new one that names its parent, so every step back is one click."""
from __future__ import annotations

import contextlib
import io
import json
import os
import random
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from .. import any_sample, deck_like, look_up, pagewise, same, skillbook
from ... import engine, visuals
from ..cases import ai
from . import brief as B
from . import lanes
from . import memory as M

Err = same.SameError
_read, _write, _dir = same._read, same._write, same._dir
PICK = """You decide how to change a finished file. You get its pages (or sheets) and what the person says.
"do": "pages" to rewrite some pages, "add" for a new page, "delete" for taking pages out, "look" when only the looks should be different, "all" when the whole file must be written again.
"pages": the page numbers it is about (for "add": the page it follows). Without a number find the page by its content; all pages when it holds for all.
JSON only: {"do": "pages", "pages": [2], "say": "one short line in the language of the person: what will be done"}"""
ANSWER = """You answer a question about somebody's project from the facts and what is remembered, for a busy person. Say only what is there; say plainly when it is not there and which paper would tell. 1 to 6 short sentences or a short list, in the language of the question. No figures that are not in the facts.
JSON only: {"answer": "", "src": ["H3"]}"""


def _ask(record: list):
    return same._asker(record, None)


def ready() -> bool:
    return ai.ready()[0]


# ------------------------------------------------------------------ projects and talks

def home(store: Path) -> dict:
    ok, why = ai.ready()
    talks, names = [], {}
    for d in (store / "same" / "projects").glob("*"):
        p = _read(d / "project.json")
        if not p:
            continue
        names[d.name] = p
        for f in (d / "chats").glob("*.json"):
            c = _read(f, {})
            talks.append({"id": f.stem, "pid": d.name, "title": c.get("title") or "新对话", "at": c.get("at", 0), "project": None if p.get("loose") else p["name"]})
    projects = same.projects(store)
    for p in projects:
        q = names[p["id"]]
        p.update(files=len(q.get("files") or []), chats=sum(t["pid"] == p["id"] for t in talks), runs=len(list((store / "same" / "projects" / p["id"] / "runs").glob("*"))), last=max([t["at"] for t in talks if t["pid"] == p["id"]] + [p.get("at") or 0]))
    return {"projects": sorted(projects, key=lambda p: -p["last"]), "chats": sorted(talks, key=lambda t: -t["at"])[:200], "samples": same.samples(store), "ai": {"ready": ok, "why": why}}


def new_project(store: Path, name: str, about: str = "", loose: bool = False) -> str:
    pid = same.new_project(store, name, about)["id"]
    if loose:
        d = _dir(store, "projects", pid)
        _write(d / "project.json", {**_read(d / "project.json"), "loose": True})
    return pid


def new_chat(store: Path, pid: str | None = None) -> dict:
    pid = pid or new_project(store, "新对话", loose=True)
    cid = secrets.token_hex(6)
    _write(_dir(store, "projects", pid) / "chats" / f"{cid}.json", {"title": "", "at": time.time(), "messages": []})
    return {"pid": pid, "cid": cid}


def _chat(store: Path, pid: str, cid: str) -> tuple[Path, dict]:
    f = _dir(store, "projects", pid) / "chats" / f"{cid}.json"
    c = _read(f) if same.ID.match(cid) else None
    if c is None:
        raise FileNotFoundError(cid)
    return f, c


def _say(store: Path, pid: str, cid: str, **m) -> dict:
    f, c = _chat(store, pid, cid)
    m = {"id": secrets.token_hex(4), "at": time.time(), **m}
    c["messages"].append(m)
    c["at"] = time.time()
    if not c["title"] and m.get("role") == "me":
        c["title"] = re.sub(r"\s+", " ", m.get("text") or "").strip()[:28]
    _write(f, c)
    return m


def _edit(store: Path, pid: str, cid: str, mid: str, **k) -> None:
    f, c = _chat(store, pid, cid)
    for m in c["messages"]:
        if m["id"] == mid:
            m.update(k)
    _write(f, c)


def view(store: Path, pid: str, cid: str | None = None) -> dict:
    v = same.view(store, pid)
    d = _dir(store, "projects", pid)
    v["loose"] = bool(v.get("loose"))
    v["chats"] = sorted(({"id": f.stem, "title": (c := _read(f, {})).get("title") or "新对话", "at": c.get("at", 0)} for f in (d / "chats").glob("*.json")), key=lambda c: -c["at"])
    v["memory"] = M.read(store, d)
    for r in v["runs"]:
        r.pop("rules", None)
    if cid:
        v["chat"] = {"id": cid, **_chat(store, pid, cid)[1]}
    return v


def change_project(store: Path, pid: str, **k) -> None:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    p.update({a: b for a, b in k.items() if b is not None})
    _write(d / "project.json", p)


def role(store: Path, pid: str, fid: str, what: str) -> None:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    for f in p["files"]:
        if f["id"] == fid:
            f["role"] = "sample" if what == "sample" else "paper"
    _write(d / "project.json", p)


def rename_chat(store: Path, pid: str, cid: str, title: str) -> None:
    f, c = _chat(store, pid, cid)
    c["title"] = title.strip()[:60]
    _write(f, c)


def drop_chat(store: Path, pid: str, cid: str) -> None:
    f, _ = _chat(store, pid, cid)
    f.unlink()
    d = _dir(store, "projects", pid)
    if _read(d / "project.json").get("loose") and not list((d / "chats").glob("*.json")):
        shutil.rmtree(d)


def move(store: Path, pid: str, into: str) -> str:
    """A loose talk goes into a project with its files, pictures and results. Returns the project's id."""
    a, b = _dir(store, "projects", pid), _dir(store, "projects", into)
    p, q = _read(a / "project.json"), _read(b / "project.json")
    if not p.get("loose") or pid == into:
        raise Err("这个对话已经在一个项目里了")
    have = {f["sha"] for f in q["files"]}
    come = [f for f in p["files"] if f["sha"] not in have]
    ids = {f["id"] for f in come}
    for sub in ("files", "pictures", "runs", "chats"):
        (b / sub).mkdir(exist_ok=True)
        for f in (a / sub).glob("*"):
            if sub == "files" and f.name.split(".")[0] not in ids:
                continue
            if not (b / sub / f.name).exists():
                shutil.move(str(f), b / sub / f.name)
    q["files"] += come
    q["pictures"] += [x for x in p["pictures"] if x["file"] in ids]
    _write(b / "project.json", q)
    for x in M.read(store, a):
        M.add(store, b, x["kind"], x["text"], x["by"], x["where"])
    shutil.rmtree(a)
    return into


# ------------------------------------------------------------------ a message

def _heads(d: Path, p: dict, ids: list[str] | None = None) -> list[dict]:
    out = []
    for f in p["files"]:
        if ids is None or f["id"] in ids:
            t = d / "files" / f"{f['id']}.txt"
            out.append({"id": f["id"], "name": f["name"], "head": t.read_text("utf-8")[:400] if t.is_file() else "", "looks": _looks(d, f)})
    return out


def send(store: Path, pid: str, cid: str, text: str, files: list[str], log=lambda t: None, render=None) -> dict:
    """What the person typed. Answers with the messages that follow."""
    from . import convert
    convert.fill(store, pid)
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    _, c = _chat(store, pid, cid)
    mine = _say(store, pid, cid, role="me", text=text, files=[{"id": f["id"], "name": f["name"]} for f in p["files"] if f["id"] in files])
    kept = M.heard(store, d, text, c["title"] or text[:30])
    run = next((m["run"] for m in reversed(c["messages"]) if m.get("run")), None)
    what = B.intent(text, _read(d / "runs" / run / "run.json", {}).get("kind", "") if run else "", bool(files))
    if kept and len(M.KEEP.sub("", text).strip(" 。；;，,.!")) < 6:
        return _say(store, pid, cid, role="desk", kind="text", text="记住了。", kept=kept, to=mine["id"])
    if what == "change":
        return change(store, pid, cid, run, text, log, kept, render, files)
    if what == "ask":
        return answer(store, pid, cid, text, log)
    if not files and (tool := B.media(text)):           # a picture or a voice line has its own page: say so, do not make slides of it
        return _say(store, pid, cid, role="desk", kind="text", text={"picture": "图片在「海报和视频」里做，点下面打开，你写的话已经带过去了。", "voice": "配音在「海报和视频」里做，点下面打开，你写的话已经带过去了。"}[tool], tool=tool, said=B.media_words(text))
    log("看你要做什么")
    record: list = []
    runs = sorted(({**_read(r / "run.json", {}), "id": r.name} for r in (d / "runs").glob("*") if (r / "run.json").is_file()), key=lambda r: -r.get("at", 0))
    b = B.understand(text, _heads(d, p, files or None), [x for x in same.projects(store)], store, M.told(store, d), runs, "" if p.get("loose") else pid, _ask(record) if ready() else None)
    b["here"], b["said"] = not p.get("loose"), text
    if b["kind"]:                       # the skill's own questions come after what the message left open
        sk = skillbook.questions(skillbook.get(store, b["kind"]), b.get("lang") or "zh")
        grams = lambda t: {t[i:i + 3] for i in range(len(t) - 2)}                  # noqa: E731
        for q in sk:                    # "讲多久？" after "这次培训大概讲多久？" is the same question
            if not any(grams(re.sub(r"\W", "", q["q"]).lower()) & grams(re.sub(r"\W", "", x["q"]).lower()) for x in b["questions"]):
                b["questions"].append(q)
        b["questions"] = b["questions"][:3]
    if b["make"] == "poster":           # the words are the poster: nothing has to be read, asked or put into a project first
        b.update(way="new", questions=[], kind="", kind_name="", wants_project=bool(b["here"]), said=lanes.poster_words(text), title=b["title"] if ready() and not b.get("no_model") else lanes.poster_title(text) or b["title"])
        b["title"] = b["title"] if b["said"] else B.MAKES["poster"]
    elif b["make"] == "film":
        b.update(way="new", questions=[], wants_project=bool(b["here"]))
    elif lanes.fits_book(p, b):
        lanes.ask_book(d, p, b, log)
    f, c = _chat(store, pid, cid)
    if b["title"]:
        c["title"] = b["title"]
        _write(f, c)
    if p.get("loose"):
        change_project(store, pid, name=b["title"] or p["name"])
    return _say(store, pid, cid, role="desk", kind="plan", brief=b, kept=kept, state="open")


def _facts(store: Path, pid: str, log, record: list) -> tuple[list[dict], dict[str, str]]:
    from doc_studio.like import number
    from .. import see_facts
    from . import convert
    convert.fill(store, pid)
    facts = same.read_facts(store, pid, log, record)
    facts = see_facts.add(store, pid, facts, log)
    d = _dir(store, "projects", pid)
    return facts, number(same._texts(d, _read(d / "project.json")), "")[0]


def answer(store: Path, pid: str, cid: str, text: str, log=lambda t: None) -> dict:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    record: list = []
    if not ready():
        return _say(store, pid, cid, role="desk", kind="text", text="要先连上模型才能回答问题。请在「连接」里填自己的 key。")
    facts = _facts(store, pid, log, record)[0] if same._papers(p) else []
    log("找答案")
    got = _ask(record)(ANSWER, f"Question: {text}\n\nRemembered:\n{M.told(store, d) or 'nothing'}\n\nFacts:\n" + ("\n".join(f"{f['id']} {f['when']} {f['text']}" for f in facts) or "none"), "answer")
    src = [f["text"] for f in facts if f["id"] in (got.get("src") or [])][:4]
    return _say(store, pid, cid, role="desk", kind="text", text=str(got["answer"]), src=src)


# ------------------------------------------------------------------ making

PHOTO_ASK = re.compile(r"\bphotos?\b|\bimages?\b|\bpictures?\b|照片|图片|配图", re.I)


def _pictures(d: Path, p: dict, query: str = "", ask=None, web: bool = False) -> list[tuple[str, bytes, str]]:
    out = {f["id"] for f in p["files"] if f.get("role") == "sample"}
    have = [(q["name"], (d / "pictures" / f"{q['id']}{q['ext']}").read_bytes(), q["about"]) for q in p["pictures"] if q["use"] and q["file"] not in out][:40]
    if have:
        return have
    from .. import photos
    flag = os.environ.get("DECK_STUDIO_PHOTOS")
    if flag == "0":
        return []
    wants = bool(web) or flag == "1" or bool(PHOTO_ASK.search(query or p.get("about") or ""))
    if not photos.allowed(wants):
        return []
    try:
        hits = photos.search(query or p.get("about") or "", n=8)
        choice = photos.pick(query or p.get("about") or "", hits, ask)
        if not choice:
            return []
        return [photos.take(choice)]
    except Exception:
        return []


def _guide(store: Path, kind: str, lang: str = "zh") -> str:
    try:
        if not kind:
            return ""
        sk = skillbook.get(store, kind)
        return skillbook.guide(sk, lang)[:6000]
    except Exception:
        return ""


def go(store: Path, pid: str, cid: str, mid: str, change: dict, log=lambda t: None, render=None) -> dict:
    """The plan card was accepted: brief + what the person changed on it + the answers."""
    d = _dir(store, "projects", pid)
    _, c = _chat(store, pid, cid)
    m = next((m for m in c["messages"] if m["id"] == mid and m.get("kind") == "plan"), None)
    if not m:
        raise Err("这张卡片已经不在了，请重新说一遍")
    b = {**m["brief"], **{k: v for k, v in change.items() if k in ("make", "kind", "way", "sample", "like_run", "lang", "pages", "request", "title", "answers", "sample_lib", "script", "aspect", "said", "web", "dense")}}
    _edit(store, pid, cid, mid, state="done", brief=b)
    p = _read(d / "project.json")
    if b["way"] == "same" and b.get("sample"):
        role(store, pid, b["sample"], "sample")
    if not p.get("about") and (b.get("about") or b.get("request")):
        change_project(store, pid, about=(b.get("about") or b["request"])[:600])
    p = _read(d / "project.json")
    said = _typed(c, b)
    net = None
    if b["make"] not in ("poster", "film") and not (b["make"] == "app" and b.get("ready")) and (b.get("web") or look_up.links(said)):
        net = look_up.gather(store, pid, said, bool(b.get("web")) and (look_up.wants(said) or not look_up.links(said)), b["lang"], _ask([]) if ready() else None, log)
        p = _read(d / "project.json")
    if not same._papers(p) and b["make"] not in ("poster", "film") and not (b["make"] == "app" and b.get("ready")):
        if len(_matter(said)) < 12 or b["way"] != "same":
            raise Err(("上网没有查到内容：" + "；".join(net["failed"])[:300] + "。" if net and net["failed"] else "还没有资料。") + "把周报、纪要、方案、表格或照片拖进来，再点开始")
        _own_words(store, pid, said)                        # a form or a letter is often filled from one sentence
        p = _read(d / "project.json")
    b["answers"] = [a for a in b.get("answers") or [] if isinstance(a, dict)]
    told = "\n".join(f"- {a['q']} {a['a']}" for a in b["answers"] if a.get("a"))
    rid = _make(store, pid, b, told, log, render)
    r = _read(d / "runs" / rid / "run.json")
    if net:
        r["report"]["web"] = net
        _write(d / "runs" / rid / "run.json", r)
    out = _say(store, pid, cid, role="desk", kind="run", run=rid, text=_done(r))
    _learned(store, pid, cid, out["id"], [x.get("text") or "" for x in c["messages"] if x["role"] == "me"] + ([f"Answers to questions:\n{told}"] if told else []))
    return out


def _typed(c: dict, b: dict) -> str:
    """What the person typed for this file, word for word: the message, and the answers on the card. The rewritten request is not it."""
    return "\n".join([str(b.get("said") or ""), *(str(a["a"]) for a in b.get("answers") or [] if isinstance(a, dict) and a.get("a"))]).strip()


def _matter(said: str) -> str:
    """The words without "in the format of this": is there anything to write about?"""
    return re.sub(r"\s+", "", B.THIS.sub("", B.SAME.sub("", re.sub(r"请|麻烦|帮我|给我|[做写弄](?:一?[份个张])?|please|make|write|create|me|an?\b|one", "", said, flags=re.I))))


def _own_words(store: Path, pid: str, said: str) -> None:
    f = store / "same" / (secrets.token_hex(8) + ".tmp")
    f.write_text(f"今天是 {time.strftime('%Y-%m-%d')}。\n{said}", "utf-8")
    try:
        same.add_file(store, pid, "你写的话.txt", f)
    finally:
        f.unlink(missing_ok=True)


def _looks(d: Path, f: dict) -> str:
    if Path(f["name"]).suffix.lower() not in any_sample.LOOSE:
        return ""
    q = next((x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()), None)
    return any_sample.looks(f["name"], q) if q else ""


def _learned(store, pid, cid, mid, said) -> None:
    d = _dir(store, "projects", pid)
    try:
        got = M.learn(store, d, said, _ask([]), _chat(store, pid, cid)[1]["title"]) if ready() else []
    except Exception:                   # memory is an extra: the file is done either way
        got = []
    if got:
        _edit(store, pid, cid, mid, kept=got)


def _words(b: dict) -> str:
    """The words of a poster: what stands in the box on the card."""
    t = str(b["said"] if "said" in b else b["request"]).strip()
    if not t:
        raise Err("先写上要放在海报上的字：标题、时间、地点")
    return t


def _done(r: dict) -> str:
    R = r["report"]
    n = {"pptx": f"{R.get('pages') or r['previews']} 页", "docx": f"{r['previews']} 页", "xlsx": f"{len(R.get('sheets') or []) or 1} 张表"}.get(r["ext"], "")
    if r.get("kind") == "film":
        return f"短片做好了：{R['shots']} 个镜头，{R['seconds']} 秒，用了 {r['seconds']} 秒。" + ("画面上只有你写的字。" if R.get("ok") else "有几处要你看一下。") + "想改就说：第 2 句改成「…」、加一句：…、竖版、深色、换成钢琴。"
    if r["ext"] in ("png", "mp4"):
        return f"海报做好了，用了 {r['seconds']} 秒。" + ("每个字都和你写的核对过。" if R.get("ok") else "有几处要你看一下。") + ("没找到合适的照片，先用自带的图。放一张照片进来就会换上。" if R.get("drawn") else "") + ("想改就说：标题改成「…」、换成蓝色、手机尺寸、做成会动的。" if r["ext"] == "png" else "")
    if R.get("proved"):
        n += f"，{R['formulas']} 个活公式，{R['proved']} 个数和 SQL 对过"
    if isinstance(R.get("like"), int):
        n += f"，版式和样例 {R['like']}% 一致"
    if (R.get("kb") or {}).get("pages"):
        n += f"，其中 {R['kb']['pages']} 页用了资料库版式"
    if (R.get("judge") or {}).get("redesign"):
        n += f"，{len(R['judge']['redesign'])} 页看图后重排"
    elif (R.get("judge") or {}).get("ran"):
        n += "，看过画面"
    if int(R.get("designs") or 1) > 1:
        n += f"，另有 {int(R['designs']) - 1} 种排版，打开成果选"
    return f"做好了{'：' + n if n else ''}，用了 {r['seconds']} 秒。" + ("" if R.get("ok") else "有几处要你看一下。")


def _make(store: Path, pid: str, b: dict, told: str, log, render) -> str:
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    known = M.told(store, d)
    want = b["request"] + (f"\nAnswers of the person:\n{told}" if told else "")
    meta = {"title": b["title"], "make": b["make"], "skill": b.get("kind") or "", "brief": {k: b.get(k) for k in ("make", "kind", "way", "sample", "like_run", "lang", "pages", "request", "title", "about", "said")}, "told": told}
    if b["make"] == "app":
        return _app(store, pid, b, want, meta, log)
    if b["make"] == "poster":
        t0, rd = time.time(), _new_run(store, pid)
        try:
            r = lanes.poster(store, rd, _words(b), b["lang"], log, pic=lanes.photo(d, p, [f["id"] for f in same._papers(p) if f["kind"] == "picture"]))
        except Exception:
            shutil.rmtree(rd, ignore_errors=True)
            raise
        return _keep(store, pid, r["ext"], r["report"], {**meta, "title": r["title"] or meta["title"]}, b["request"], [], t0, r["previews"], rd)
    if b["make"] == "film":
        t0, rd = time.time(), _new_run(store, pid)
        rows = b.get("script") if isinstance(b.get("script"), list) else str(b.get("script") or "").splitlines()
        rows = [x.strip() for x in rows if str(x).strip()]
        if not rows:
            raise Err("先写短片的字：一行是一个镜头，第一行是标题")
        papers = "\n".join(t for _, t in same._texts(d, p))[:4000]
        try:
            r = lanes.film(rd, "\n".join(rows), log, papers=papers, aspect=b.get("aspect") if b.get("aspect") in ("16:9", "9:16", "4:5") else None, write=ready() and (len(rows) < 3 or bool(papers)))
        except Exception:
            shutil.rmtree(rd, ignore_errors=True)
            raise
        return _keep(store, pid, "mp4", r["report"], {**meta, "title": r["title"] or meta["title"], "kind": "film"}, b["request"], [], t0, r["previews"], rd)
    if lanes.fits_book(p, b):
        t0 = time.time()
        r = lanes.make_book(store, d, p, b, want, log, asked="What the person wants changed" not in told)
        return _file(store, pid, "xlsx", r["xlsx"], r["report"], meta, b["request"], [], t0, log)
    if b["way"] == "same" and (b.get("sample") or b.get("sample_lib")):
        if b.get("sample"):
            f = next(f for f in p["files"] if f["id"] == b["sample"])
            blob = next(x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()).read_bytes()
            sid = next((s["id"] for s in same.samples(store) if s.get("sha") == f["sha"] and s["kind"] == b["make"] or s.get("sha") == f["sha"] and Path(f["name"]).suffix.lower() in same.KIND), None)
            if not sid:
                sid = same.add_sample(store, f["name"], blob, b["make"] if Path(f["name"]).suffix.lower() not in same.KIND else "", log)["id"]
                sf = store / "same" / "samples" / sid / "sample.json"
                _write(sf, {**_read(sf), "sha": f["sha"]})
        else:
            sid = b["sample_lib"]
        guide = _guide(store, b.get("kind"))
        run = same.make(store, pid, same.Make(sample=sid, request=(want + (f"\nHow this kind of file is made here:\n{guide[:2500]}" if guide else ""))[:4000], lang=b["lang"], extra=2), log, known, meta)
        return run["id"]
    record, t0 = [], time.time()
    if b["make"] in ("doc", "sheet") and (form := _form_of(b)):
        return _form(store, pid, form, b, want, known, meta, record, t0, log, render)
    if b["make"] == "deck" and b.get("way") != "same" and (b.get("dense") or os.environ.get("DECK_STUDIO_DENSE") == "1"):
        from .. import dense_mode
        p = _read(d / "project.json")
        seed = random.randrange(1000)
        r = dense_mode.write(same._texts(d, p), want, _ask(record), b["lang"], b.get("pages"), seed, log)
        how = {"seed": seed, "style": {"pack": r["spec"]["style"]["pack"]}, "lang": b["lang"], "source": r["spec"]["meta"]["source"]}
        return _deck(store, pid, r, how, meta, b["request"], record, t0, log, render)
    facts, lines = _facts(store, pid, log, record)
    p = _read(d / "project.json")
    if b["make"] == "deck":
        last = d / "runs" / (b.get("like_run") or "-") / "pages.json"
        like = _read(last) if b["way"] == "same" else None
        seed = like["seed"] if like else random.randrange(1000)
        sk_look, sk_steps = {}, ["design", "judge"]
        try:
            if b.get("kind"):
                sk = skillbook.get(store, b["kind"])
                sk_look, sk_steps = skillbook.look(sk), skillbook.steps(sk)
        except Exception:
            pass
        look = {**sk_look, **((like or {}).get("style") or p.get("look") or {})}
        asked = pagewise.pack_of(want, b["lang"])
        if asked:
            look["pack"] = asked
        look.setdefault("pack", pagewise.LOOKS[0])
        look.setdefault("visual_qc", "warn")
        try:
            from ... import presets as PR
            for pre in PR.PRESETS.values():
                if pre.get("pack") == look.get("pack") and pre.get("craft"):
                    look.setdefault("craft", pre["craft"])
                    break
        except Exception:
            pass
        look.setdefault("craft", "pitch")
        extra = ""
        try:
            from .. import lessons, library
            extra = (lessons.preamble("deck", store) + "\n" + library.text(store, look.get("pack"))).strip()
        except Exception:
            extra = ""
        guide = "\n".join(x for x in (_guide(store, b.get("kind") or "", b.get("lang") or "zh"), extra) if x)
        budget = pagewise.time_budget()
        t_design = time.time()
        until = t_design + budget
        until_place = until - pagewise.house_reserve(budget)
        from .. import provider
        was_deadline = provider.deadline
        provider.deadline = until_place
        r = None
        extra = []
        try:
            try:
                r = pagewise.write(same._texts(d, p), _pictures(d, p, want, _ask(record) if ready() else None, bool(b.get("web"))), want, _ask(record), b["lang"], facts, known, guide, b.get("pages"), look, seed, log, like, design="design" in sk_steps and not like and os.environ.get("DECK_STUDIO_DESIGN", "1") != "0", until=until_place)
            except Exception as e:          # noqa: BLE001  (a budget error must still leave a deck)
                log(f"design: {type(e).__name__}: {str(e)[:120]}")
                if not (r and r.get("spec") and r.get("pages")):
                    r = pagewise.write(same._texts(d, p), [], want, lambda *a, **k: {}, b["lang"], facts, known, guide, b.get("pages"), look, seed, log, like, design=False, until=until_place)
            r["_judge"] = "judge" in sk_steps and not like
            r["_ask"] = _ask(record)
            r["_until"] = until
            if not look:
                change_project(store, pid, look={"pack": r["spec"]["style"]["pack"]})
            provider.deadline = until
            r = _kb_first(store, r, b["lang"], {f["id"]: f["text"] for f in facts}, seed, pagewise._source(same._texts(d, p), b["lang"], facts), record, log, render, until) if not like else r
            alts = r.pop("alts", None) or []
            for a in alts:
                a["_judge"] = r.get("_judge")
                a["_ask"] = r.get("_ask")
                a["_until"] = until
            how = {"seed": seed, "style": {"pack": r["spec"]["style"]["pack"]}, "lang": b["lang"], "source": pagewise._source(same._texts(d, p), b["lang"], facts)}
            rid = _deck(store, pid, r, how, meta, b["request"], record, t0, log, render)
            for i, alt in enumerate(alts, 2):
                if until is not None and time.time() >= until:
                    break
                try:
                    extra.append(_deck(store, pid, alt, {**how, "seed": seed + (i - 1) * 17},
                                       {**meta, "parent": rid, "what": f"版式 {i}"}, b["request"], record, t0, log, render))
                except Exception as e:          # noqa: BLE001  (the first layout still stands)
                    log(f"另一种排版没用上：{type(e).__name__}: {str(e)[:80]}")
        finally:
            provider.deadline = was_deadline
        rd = _dir(store, "projects", pid) / "runs" / rid
        run = _read(rd / "run.json")
        run.setdefault("report", {})["designs"] = 1 + len(extra)
        if extra:
            run["alts"] = extra
        _write(rd / "run.json", run)
        return rid
    if b["make"] == "sheet":
        from . import workbook
        r = workbook.write(facts, lines, want, known, _ask(record), b["lang"], log)
        return _file(store, pid, "xlsx", r["xlsx"], r["report"], meta, b["request"], record, t0, log)
    return _doc(store, pid, b, want, known, meta, record, t0, log, render)


def _kb_first(store: Path, r: dict, lang: str, known: dict, seed: int, source: str, record: list, log, render, until: float | None = None) -> dict:
    """New decks stand on KB / house designs. Model canvas stays as an alternative if dress misses."""
    from . import hand
    try:
        if not hand.kb_first(store):
            return r
        if until is not None and time.time() >= until:
            log("资料库版式到时间了，先保存已有稿" if lang == "zh" else "house design hit the time budget; saving the placed deck")
            return r
        pages = json.loads(json.dumps(r["pages"], default=str))
        todo = list(range(len(pages)))
        if not todo:
            return r
        log("套用资料库版式")
        first = r["first"] + 1
        done, kb, kept, refused = hand.dress(pages, todo, first, r["plan"].get("title") or "", lang, r["spec"]["style"], known, store, _ask(record), render, log, until)
        note = {"pages": kb, "of": len(pages), "kept": kept, "done": done, "refused": refused}
        r.setdefault("report", {})["kb"] = note
        if not done:
            return r
        out = pagewise.finish(pages, r["plan"], lang, {k: r["spec"]["style"][k] for k in ("pack",)}, seed, source, log, None, 0, False, 0, until)
        was, now = r["report"], out["report"]
        orig = r["pages"]
        first = out.get("first") or r.get("first") or 0
        fail_pages = set()
        for s in (now.get("slides") or []):
            if any((x.get("severity") == "fail") for x in (s.get("issues") or [])):
                fail_pages.add(int(s.get("i") or 0) - first)
        if fail_pages:
            mixed = []
            for i, p in enumerate(out.get("pages") or orig):
                mixed.append(orig[i] if i in fail_pages and i < len(orig) else p)
            out["pages"] = mixed
            try:
                out["spec"] = pagewise.build_spec(mixed, r["plan"], lang, {k: r["spec"]["style"][k] for k in ("pack",)}, seed, source)
            except Exception:
                pass
        if now.get("timed_out"):
            out["report"] = {**was, **now, "asks": was.get("asks") or now.get("asks") or [], "kb": note}
            return {**r, **out}
        if was.get("timed_out"):
            out["report"] = {**was, **now, "asks": was.get("asks") or now.get("asks") or [], "kb": note, "timed_out": False}
            return {**r, **out}
        out["report"] = {**was, **now, "asks": was.get("asks") or now.get("asks") or [], "kb": note}
        return {**r, **out}
    except Exception as e:                      # the deck is written already: a design that fails costs the look, never the deck
        log(f"资料库版式没用上：{type(e).__name__}: {str(e)[:120]}")
        return r


def _keep(store: Path, pid: str, ext: str, report: dict, meta: dict, request: str, record: list, t0: float, previews: int, rd: Path) -> str:
    d = _dir(store, "projects", pid)
    run = {"at": time.time(), "sample": meta.get("title") or "新文件", "kind": {"pptx": "deck", "docx": "doc", "xlsx": "sheet", "app": "app", "png": "poster", "mp4": "poster"}[ext], "ext": ext, "request": request, "seconds": round(time.time() - t0), "calls": len(record), "previews": previews, "report": report, "how": "new", **meta}
    _write(rd / "run.json", run)
    (rd / "record.md").write_text(same._record(_read(d / "project.json"), {"file": "没有样例，按内容选页面", "say": meta.get("skill") or "通用"}, same.Make(sample="", request=request[:4000] or "--"), run, record), "utf-8")
    return rd.name


def _new_run(store: Path, pid: str) -> Path:
    rd = _dir(store, "projects", pid) / "runs" / secrets.token_hex(6)
    rd.mkdir(parents=True)
    return rd


FILES = threading.Lock()


def pptx(rd: Path, render=None) -> Path:
    """The PowerPoint file of a result. Made after the pages are on the screen, or now when somebody already asks for it."""
    f = rd / "out.pptx"
    with FILES:
        if not f.is_file():
            with render or contextlib.nullcontext():
                blob = engine.render(_read(rd / "spec.json"), formats=("pptx",))["files"]["deck.pptx"]
            t = rd / "out.tmp"
            t.write_bytes(blob)
            t.replace(f)
    return f


def _judge_deck(r: dict, shots: dict, how: dict, log, ask=None, until: float | None = None) -> dict:
    """Vision score after the first draw; a weak page is redesigned by the model and re-judged."""
    if until is not None and time.time() >= until:
        return r
    from .. import judge
    pages, first = r.get("pages") or [], r.get("first") or 0
    content = {i: shots[i + first] for i in range(len(pages)) if i + first in shots}
    tongue = pagewise.LANGS.get(how.get("lang") or "zh", "English")
    j = judge.review(pages, content, log, ask=ask, tongue=tongue, source=how.get("source") or "",
                     seed=how.get("seed") or 0, style=how.get("style"))
    r.setdefault("report", {})["judge"] = {k: j[k] for k in ("ran", "redesign", "skip") if k in j}
    r["report"]["judge"]["pages"] = [{"i": x["i"], "score": x.get("score"), "why": x.get("why"), "skip": x.get("skip")}
                                     for x in j.get("pages") or []]
    if not j.get("redesign"):
        return r

    def mend(pg, wrong):
        extra = [str(pg.get("_judge_why") or "")] + [str(x) for x in (pg.get("_review_issues") or [])]
        hint = "Fix these faults from the page review: " + "; ".join(
            list(wrong)[:8] + [x for x in extra if x][:4])
        if ask and (pg.get("own") or {}).get("layout") == "canvas":
            return pagewise.compose(pg, ask, tongue, hint, seed=how.get("seed") or 0,
                                    source=how.get("source") or "", style=how.get("style") or {})
        return pg

    try:
        out = pagewise.finish(pages, r["plan"], how.get("lang") or "zh", how.get("style"), how.get("seed") or 0,
                              how.get("source") or "", log, mend if ask else None, 2 if ask else 0, vary=False,
                              until=until)
        r = {**r, **out, "report": {**(r.get("report") or {}), **(out.get("report") or {}), "judge": r["report"]["judge"]}}
        more = pagewise.safe_preview(r["spec"], [i + r["first"] for i in j["redesign"]], 1600, until=until).get("images") or {}
        shots.update(more)
        reverted = False
        for i in j["redesign"]:
            blob = shots.get(i + r["first"])
            if not blob:
                continue
            nxt = judge.score(blob)
            if nxt.get("skip"):
                continue
            old = (r["pages"][i] or {}).get("_judge_old")
            had = isinstance(r["pages"][i], dict) and "_judge_was" in r["pages"][i]
            if nxt.get("score") is not None and old is not None and nxt["score"] < old and had:
                was = r["pages"][i].get("_judge_was")
                if was is None:
                    r["pages"][i].pop("own", None)
                else:
                    r["pages"][i]["own"] = was
                reverted = True
        if reverted:
            out = pagewise.finish(r["pages"], r["plan"], how.get("lang") or "zh", how.get("style"), how.get("seed") or 0,
                                  how.get("source") or "", log, mend if ask else None, 2 if ask else 0, vary=False,
                                  until=until)
            r = {**r, **out, "report": {**(r.get("report") or {}), **(out.get("report") or {}), "judge": r["report"]["judge"]}}
            more = pagewise.safe_preview(r["spec"], [i + r["first"] for i in j["redesign"]], 1600, until=until).get("images") or {}
            shots.update(more)
    except Exception as e:          # noqa: BLE001  (the first draw stands)
        log(f"看图重排没用上：{type(e).__name__}: {str(e)[:120]}")
    for p in r.get("pages") or []:
        if isinstance(p, dict):
            p.pop("_judge_was", None)
            p.pop("_judge_old", None)
            p.pop("_judge_why", None)
    return r


def _deck(store: Path, pid: str, r: dict, how: dict, meta: dict, request: str, record: list, t0: float, log, render, only: list[int] | None = None) -> str:
    """Draws the pages and keeps everything needed to change them later without reading the papers again.
    only: the pages (from 1) that differ from the parent; the pictures of the others are taken over and the file follows."""
    log("画出来")
    n, was = len(r["spec"]["slides"]), _dir(store, "projects", pid) / "runs" / (meta.get("parent") or "-")
    keep = [i for i in range(1, n + 1) if only and i not in only and (was / f"p{i:02d}.jpg").is_file()]
    until = r.pop("_until", None)
    try:
        with render or contextlib.nullcontext():
            shots = pagewise.safe_preview(r["spec"], [i - 1 for i in range(1, n + 1) if i not in keep], 1600, until=until)["images"]
    except Exception as e:          # noqa: BLE001  (one bad block must not lose the deck)
        log(f"preview: {type(e).__name__}: {str(e)[:120]}")
        try:
            r["spec"] = pagewise.normalise_spec(r["spec"])
        except Exception:
            pass
        shots = {i: b"\xff\xd8\xff\xd9" for i in range(n) if (i + 1) not in keep}
    try:
        from .. import lessons, pagewise as PW
        issues = list((r.get("report") or {}).get("deck_issues") or [])
        for s in (r.get("report") or {}).get("slides") or []:
            issues.extend(s.get("issues") or [])
        lessons.record("deck", [{**x, "severity": "fail"} if isinstance(x, dict) and x.get("rule") in PW.CRAFT_RULES else x
                                for x in issues], store)
    except Exception:
        pass
    if r.pop("_judge", False) and not only:
        r = _judge_deck(r, shots, how, log, ask=r.pop("_ask", None), until=until)
    r.pop("_ask", None)
    rd = _new_run(store, pid)
    for i, blob in shots.items():
        (rd / f"p{i + 1:02d}.jpg").write_bytes(blob)
    for i in keep:
        shutil.copyfile(was / f"p{i:02d}.jpg", rd / f"p{i:02d}.jpg")
    for p in r.get("pages") or []:
        if isinstance(p, dict):
            p.pop("_judge_was", None)
            p.pop("_judge_old", None)
            p.pop("_judge_why", None)
    _write(rd / "pages.json", {"pages": r["pages"], "plan": r["plan"], "boxes": r["boxes"], "first": r["first"], **how})
    _write(rd / "spec.json", r["spec"])
    rid = _keep(store, pid, "pptx", r["report"], {**meta, "first": r.get("first") or 0}, request, record, t0, n, rd)
    if only:
        threading.Thread(target=pptx, args=(rd, render), daemon=True).start()
    else:
        log("写 PowerPoint 文件")
        pptx(rd, render)
    return rid


def _file(store, pid, ext, blob, report, meta, request, record, t0, log) -> str:
    rd = _new_run(store, pid)
    (rd / f"out.{ext}").write_bytes(blob)
    log("画预览图")
    return _keep(store, pid, ext, report, meta, request, record, t0, same._previews(rd, ext, blob), rd)


CHANGED = "What the person wants changed against the last version, the newest last:"


def _form_of(b: dict) -> str:
    from doc_studio import forms
    return forms.kind_of(b.get("said") or b["request"], b.get("kind") or "")


def _form(store, pid, form, b, want, known, meta, record, t0, log, render) -> str:
    """周报, 会议纪要, 学习总结: a fixed form (doc_studio/forms.py). Word and the workbook with the mail table come from one record.
    The head (name, team, supervisor) is remembered on this computer; the plan of the last weekly report of the project is checked off in the next."""
    from doc_studio import forms
    if not ready():
        raise Err("需要模型来写：" + ai.ready()[1])
    d, zh = _dir(store, "projects", pid), b["lang"] == "zh"
    p = _read(d / "project.json")
    files = [(n, f"[{'资料' if zh else 'file'}: {n}]\n{t}") for n, t in same._texts(d, p)]
    olds = sorted((x for f in (d / "runs").glob("*/form.json") if (x := _read(f)) and x.get("form") == form and x.get("lang") == b["lang"]), key=lambda x: -x["at"])
    last, wish, before = None, "", ""
    if olds:
        if CHANGED in want:
            last, wish = olds[0]["record"], want.split(CHANGED)[-1].strip()
        same_papers = olds[0]["key"] == same._key(p)
        before = olds[0]["before"] if last or same_papers else "\n".join(" | ".join(str(x[k]) for k in ("t", "who", "when", "out") if x.get(k)) for x in olds[0]["record"].get("plan") or [])
    if before and form == "weekly":
        files.append(("plan", ("[上周周报里写的计划，本周逐条核对]" if zh else "[last week's plan as it stood in the last report: check it item by item]") + "\n" + before))
    if known:
        files.append(("known", ("[已知的人和称呼，只用来写对名字和表头，不是本次的内容]" if zh else "[known people and names: only for spelling and the head, not content]") + "\n" + known))
    hf = store / "work" / "report-head.json"
    keep = forms.FORMS[form].get("keep") or ()
    heads = [[x["k"], x["v"]] for x in (olds[0]["record"]["info"] if olds else [])] + ((_read(hf, {}) or {}).get(b["lang"]) or [])        # this project's last report first
    r = forms.write(form, files, want.split(CHANGED)[0], _ask(record), b["lang"], log, [x for x in heads if x[0] in keep], last, wish)
    mine = [[x["k"], x["v"]] for x in r["record"]["info"] if x["k"] in keep and not M.SECRET.search(x["v"])]
    if mine:
        with FILES:                                         # another report may have ended meanwhile: read again, then write
            now = _read(hf, {}) or {}
            _write(hf, {**now, b["lang"]: mine + [x for x in now.get(b["lang"]) or [] if x[0] not in {y[0] for y in mine}]})
    meta = {**meta, "title": forms.title(form, r["record"], b["lang"]), "skill": meta.get("skill") or {"weekly": "weekly-report", "minutes": "minutes"}.get(form, "")}
    rep = {**r["report"], "asks": [x["ask"] for x in r["report"]["asks"]]}
    if b["make"] == "sheet":
        rid = _file(store, pid, "xlsx", r["xlsx"], rep, meta, b["request"], record, t0, log)
    else:
        rid = _doc_out(store, pid, r["spec"], rep, meta, b["request"], record, t0, log, render)
    rd = d / "runs" / rid
    (rd / "out.xlsx").write_bytes(r["xlsx"])
    _write(rd / "form.json", {"form": form, "lang": b["lang"], "at": time.time(), "key": same._key(p), "before": before, "record": r["record"]})
    if b["make"] != "sheet":
        run = _read(rd / "run.json")
        run["report"]["more"] = [{"name": "Excel（邮件表和清单）", "en": "Excel (mail table, lists)", "url": f"/api/same/projects/{pid}/runs/{rid}/table?download=1"}]
        _write(rd / "run.json", run)
    return rid


def fmt_wants_sums(want: str) -> bool:
    return bool(re.search("比|报价|价|预算|成本|费用|推荐|方案|compare|quote|price|budget|cost|option|recommend", want, re.I))


def _doc(store, pid, b, want, known, meta, record, t0, log, render) -> str:
    """A Word document through the doc studio: its formats, figure check and repair rounds."""
    from doc_studio import formats as F
    from doc_studio import work
    from .. import app as studio, model
    if not ready():
        raise Err("需要模型来写：" + ai.ready()[1])
    d = _dir(store, "projects", pid)
    files = same._texts(d, _read(d / "project.json"))
    sums = [f["text"] for f in same.read_facts(store, pid, log, record) if f["type"] == "sum"] if fmt_wants_sums(want) else []
    if sums:
        files = [*files, ("系统算出的数" if b["lang"] == "zh" else "Worked out by the system", "\n".join(sums))]
    text = "\n\n".join(f"## {n}\n{t}" for n, t in files)
    fmt = {"weekly-report": "weekly", "minutes": "minutes", "probation": "probation"}.get(b.get("kind") or "") or (g if (g := F.guess(b["request"])) != "learning" or re.search("学习|培训总结|心得|learning|course", b["request"], re.I) else "report")
    o = {"prompt": want + (f"\nRemembered:\n{known}" if known else ""), "format": fmt, "lang": b["lang"], "pack": F.get(fmt).get("pack") or "report-blue", "title": b["title"], "answers": "", "sets": [], "private": [], "files": files, "tables": "", "files_text": text[:60_000], "free": want + "\n" + text, "roles": model.info(studio._settings())["roles"]}
    res = work.write(o, stage=lambda k, s="", t="", *a: log(str(t) or "写文档"))
    for x in res["spec"]["body"]:                  # "1. " typed into a bullet shows two marks
        if x.get("type") == "bullets":
            x["items"] = [": ".join(str(i[k]) for k in ("title", "text") if i.get(k)) if isinstance(i, dict) else i for i in x.get("items") or []]
            x["items"] = [re.sub(r"^\s*(?:\d{1,2}[.、）)]|[一二三四五六七八九十]、)\s*", "", i) if isinstance(i, str) else i for i in x.get("items") or []]
    if not re.search(r"\d", str((res["spec"].get("meta") or {}).get("date") or "1")):       # "date to be set" is no date
        res["spec"]["meta"].pop("date")
    if res["spec"]["style"].get("pack") != "gov-official":      # one look for decks, documents and workbooks
        res["spec"]["style"]["pack"] = "memo-red"
    rep = {"ok": not res["untraced"] and not res["leaks"], "dropped": [{"text": u.get("text", ""), "why": f"{u['figure']} 在资料里找不到"} for u in res["untraced"]][:20], "asks": res["gaps"]}
    record += [{"for": "doc", "seconds": 0, "system": "doc_studio", "prompt": want, "answer": res["spec"]}]
    return _doc_out(store, pid, res["spec"], rep, meta, b["request"], record, t0, log, render)


def _doc_out(store, pid, spec, rep, meta, request, record, t0, log, render) -> str:
    """The Word file of a document spec, with its pages as pictures."""
    from PIL import Image
    log("排版")
    with render or contextlib.nullcontext():
        out = engine.render(spec, formats=("docx", "png"))
    rd = _new_run(store, pid)
    (rd / "out.docx").write_bytes(next(v for k, v in out["files"].items() if k.endswith(".docx")))
    shots = sorted(k for k in out["files"] if re.search(r"page.*\.png$", k))
    for i, k in enumerate(shots[:40], 1):
        Image.open(io.BytesIO(out["files"][k])).convert("RGB").save(rd / f"p{i:02d}.jpg", "JPEG", quality=84)
    _write(rd / "spec.json", spec)
    return _keep(store, pid, "docx", rep, meta, request, record, t0, len(shots[:40]), rd)


def _app(store, pid, b, want, meta, log) -> str:
    """A small data app through the app studio; it runs inside this studio."""
    from app_studio import router as AR
    from .. import notes, privacy, shape, app as studio
    d = _dir(store, "projects", pid)
    p, t0 = _read(d / "project.json"), time.time()
    if b.get("ready") and not same._papers(p):
        empty = any(re.match(r"空的|empty", str(a.get("a") or ""), re.I) for a in b.get("answers") or [])
        aid, _ = AR.make_ready(b["ready"], b["lang"], not empty, lambda k, s="", t="", *a: log("搭应用"))
        return _app_done(store, pid, aid, meta, b, want, t0)
    aid = AR.new_project()["id"]
    q = AR._project(aid)
    for f in same._papers(p):
        path = next(x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix != ".txt" or f["name"].lower().endswith(".txt"))
        blob = path.read_bytes()
        try:
            made = shape.read(f["name"], blob, set(q["datasets"])) if Path(f["name"]).suffix.lower() in studio.DATA_EXT else []
            for ds in made:
                ds["private"] = privacy.scan(ds)
                studio._write(AR._pdir(aid) / "data" / f"{ds['name']}.json", ds)
                q["datasets"].append(ds["name"])
            if not made:
                q["notes"].append(notes.add(AR._nroot(aid), f["name"], blob)["id"])
        except Exception as e:
            log(f"{f['name']}：{str(e)[:80]}")
    q["request"] = {"prompt": want, "lang": b["lang"], "kind": None}
    AR._save(aid, q)
    AR._do_build(lambda k, s="", t="", *a: log(str(t) or "搭应用"), aid)
    return _app_done(store, pid, aid, meta, b, want, t0)


def _app_done(store, pid, aid, meta, b, want, t0) -> str:
    from app_studio import router as AR
    from .. import app as studio
    vid = AR._project(aid)["current"]
    vd = AR.store() / aid / "versions" / vid
    r = studio._read(vd / "report.json", {})
    rd = _new_run(store, pid)
    shots = sorted((vd / "_check").glob("screen-*.png")) or sorted((vd / "_check").glob("*.png"))[:1]
    from PIL import Image
    for i, f in enumerate(shots[:8], 1):
        im = Image.open(f).convert("RGB")
        im.crop((0, 0, im.width, min(im.height, int(im.width * .75)))).save(rd / f"p{i:02d}.jpg", "JPEG", quality=86)
    return _keep(store, pid, "app", {"ok": not r.get("fails"), "score": r.get("score"), "app": f"/api/app/versions/{vid}/run/", "zip": f"/api/app/versions/{vid}/app.zip", "edit": f"/app/#/p/{aid}"}, meta, b["request"], [], t0, len(shots[:8]), rd)


# ------------------------------------------------------------------ changing

def _run(store: Path, pid: str, rid: str) -> tuple[Path, dict]:
    rd = _dir(store, "projects", pid) / "runs" / rid
    r = _read(rd / "run.json") if same.ID.match(rid) else None
    if not r:
        raise FileNotFoundError(rid)
    return rd, r


def parts(store: Path, pid: str, rid: str) -> dict:
    """The visuals of a deck with their places and the forms each can take."""
    rd, r = _run(store, pid, rid)
    g = _read(rd / "pages.json")
    if not g:
        return {"pages": [], "count": 0}
    if g.get("same"):
        by = {uid: q for n, p in enumerate(g["pages"]) for q, uid in deck_like.blocks_of(p, n)}
        got = {}
        for x in g["drawn"]:
            b = by.get(x["uid"])
            if b:
                wide = x["at"][2] * 16 / max(.01, x["at"][3] * 9)
                got.setdefault(x["slide"], []).append({"block": x["uid"], "at": x["at"], "form": visuals.form(b), "label": visuals.label(visuals.form(b), g["lang"]), "options": visuals.options(_bare(b), wide, g["lang"])})
        return {"pages": [{"page": n, "title": "", "parts": got[n]} for n in sorted(got)], "same": True, "count": len(g["pages"]) if r.get("previews") == len(g["pages"]) else 0}
    out = []
    for i, (p, box) in enumerate(zip(g["pages"], g["boxes"])):
        got = []
        for j, b in enumerate(p["blocks"]):
            at = box.get(str(j))
            if not at:
                continue
            wide = at[2] * 16 / max(.01, at[3] * 9)
            got.append({"block": j, "at": at, "form": visuals.form(b), "label": visuals.label(visuals.form(b), g["lang"]), "options": visuals.options({k: v for k, v in b.items() if k != "facts"}, wide, g["lang"])})
        out.append({"page": i + 1 + g["first"], "title": p["title"], "parts": got})
    return {"pages": out, "first": g["first"], "count": len(g["pages"]), "pack": g["style"].get("pack")}


def _bare(b: dict) -> dict:
    return {k: v for k, v in b.items() if k not in ("facts", "uid", "head")}


def preview(store: Path, pid: str, rid: str, page: int, block: str, form: str, render=None) -> bytes:
    """A small picture of one block in another form, drawn in the look of the deck."""
    rd, _ = _run(store, pid, rid)
    g = _read(rd / "pages.json")
    b = _bare(next(q for n, p in enumerate(g["pages"]) for q, u in deck_like.blocks_of(p, n) if u == block) if g.get("same") else g["pages"][page - 1 - g["first"]]["blocks"][int(block)])
    f = rd / "swap" / f"{page}-{re.sub(r'[^a-z0-9-]', '', block)}-{re.sub(r'[^a-z0-9]', '', form)}.jpg"
    if not f.is_file():
        n = visuals.swap(b, form)
        spec = {"kind": "deck", "auto_icons": True, "meta": {"lang": g["lang"]}, "style": {**(g.get("style") or {"pack": pagewise.LOOKS[0]}), "density": "dense", "variety": True, "bg_tone": "white", "seed": g.get("seed", 0)}, "slides": [{"layout": "canvas", "boxes": [{"id": "a", "x": .02, "y": .03, "w": .96, "h": .94, "block": n}]}]}
        f.parent.mkdir(exist_ok=True)
        if render:
            with render:
                f.write_bytes(engine.preview(spec, [0], 560)["images"][0])
        else:
            f.write_bytes(engine.preview(spec, [0], 560)["images"][0])
    return f.read_bytes()


def _own(pages: list[dict], head: dict) -> dict:
    """A deck whose pages keep the layout they were given (a finished example), with whatever was changed in them."""
    slides = [head["cover"]] + [{**(p.get("own") or {"layout": "auto"}), **{k: p[k] for k in ("title", "subtitle", "message") if p.get(k)}, **({"blocks": [{k: v for k, v in b.items() if k != "facts"} for b in p["blocks"]]} if p["blocks"] else {})} for p in pages]
    spec = {"kind": "deck", "meta": head["meta"], "style": head["style"], "slides": slides}
    rep = engine.preview(spec, shots=[])["report"]
    bad = {i: x for i, x in pagewise._bad(rep).items() if pagewise._worth(x)[0]}
    at = [{str(b.get("j")): [round(v / d, 4) for v, d in zip(b["box"], (1920, 1080, 1920, 1080))] for b in (rep.get("boxes") or {}).get(i, []) if b.get("j") is not None} for i in range(1, len(slides))]
    return {"spec": spec, "pages": pages, "boxes": at, "first": 1, "plan": {"title": head["meta"].get("title"), "subtitle": head["cover"].get("subtitle"), "meta": head["cover"].get("meta") or []},
            "report": {"ok": not bad, "pages": len(slides), "score": rep.get("score"), "fails": rep.get("fails"), "open": [f"第 {i + 1} 页：{pagewise.SAID.get(x[0].get('rule'), x[0].get('msg'))}" for i, x in bad.items()], "forms": [[visuals.form(b) for b in p["blocks"]] for p in pages], "varied": []}}


def finished(store: Path, pid: str, cid: str, spec: dict, base: Path, say: str, log=lambda t: None, render=None) -> dict:
    """The finished file of an example, opened as a result in its chat: every page can be looked at, changed and downloaded. No model."""
    import base64
    import mimetypes
    t0, spec = time.time(), json.loads(json.dumps(spec))
    for s in spec.get("slides") or [{"blocks": spec.get("body")}]:
        for b in s.get("blocks") or []:
            if b.get("type") == "image" and not str(b.get("src", "data:")).startswith("data:"):
                f = (base / b["src"]).resolve()
                if base.resolve() not in f.parents:
                    raise Err(f"图片不在示例里：{b['src']}")
                b["src"] = f"data:{mimetypes.guess_type(f.name)[0] or 'image/jpeg'};base64," + base64.b64encode(f.read_bytes()).decode()
    lang, title = spec["meta"].get("lang") or "zh", " ".join(str(spec["meta"].get("title") or "").split())
    _say(store, pid, cid, role="me", text=say)
    meta = {"title": title, "make": spec["kind"], "skill": "", "brief": {"make": spec["kind"], "way": "new", "lang": lang, "request": say, "title": title}}
    told = "这是这个示例做好的样子。可以点图形换画法、下载，或者把资料换成你的，再说一遍同样的话。" if lang == "zh" else "This is the finished file of the example. Click a visual to change it, download it, or drop your own papers and type the same line."
    if spec["kind"] == "doc":
        rid = _doc_out(store, pid, spec, {"ok": True, "dropped": []}, meta, say, [], t0, log, render)
        return _tell(store, pid, cid, rid, told.replace("点图形换画法、", "").replace("Click a visual to change it, download", "Download"))
    head = {"cover": spec["slides"][0], "meta": spec["meta"], "style": spec["style"]}
    pages = [{"title": s.get("title", ""), "subtitle": s.get("subtitle", ""), "message": s.get("message", ""), "blocks": s.get("blocks") or [], "takeaway": "", "notes": "", "chapter": s.get("kicker", ""), "k": 0, "facts": [],
              "own": {k: v for k, v in s.items() if k not in ("title", "subtitle", "message", "blocks")}} for s in spec["slides"][1:]]
    out = _own(pages, head)
    rid = _deck(store, pid, out, {"seed": 0, "style": {"pack": spec["style"]["pack"]}, "lang": lang, "source": "", "own": head}, meta, say, [], t0, log, render)
    return _tell(store, pid, cid, rid, told)


def _again(store: Path, pid: str, rid: str, pages: list[dict], g: dict, r: dict, what: str, record: list, t0: float, log, render, seed: int | None = None, style: dict | None = None, vary: bool = False, tries: int = 5, only: list[int] | None = None) -> str:
    """A new result from changed pages; nothing is asked again."""
    seed = g["seed"] if seed is None else seed
    own = g.get("own") and not vary
    out = _own(pages, g["own"]) if own else pagewise.finish(pages, g["plan"], g["lang"], style or g["style"], seed, g["source"], log, None, 0, vary, tries)
    out["plan"] = g["plan"]
    out["report"] = {**{k: v for k, v in r["report"].items() if k in ("facts", "lines", "asks", "dropped", "pictures_unused")}, **out["report"]}
    meta = {"title": r.get("title"), "make": "deck", "skill": r.get("skill", ""), "brief": r.get("brief"), "parent": rid, "what": what}
    return _deck(store, pid, out, {"seed": seed, "style": {"pack": out["spec"]["style"]["pack"]}, "lang": g["lang"], "source": g["source"], **({"own": g["own"]} if own else {})}, meta, r["request"], record, t0, log, render, only)


def _tell(store: Path, pid: str, cid: str | None, rid: str, text: str, **k) -> dict:
    return _say(store, pid, cid, role="desk", kind="run", run=rid, text=text, **k) if cid else {"run": rid, "text": text}


def rebuild_same(store: Path, pid: str, rid: str, r: dict, g: dict, what: str, t0: float, log, render) -> str:
    """A file in the format of a sample, built again from its changed pages. No model."""
    d = _dir(store, "projects", pid)
    log("重新画这一页")
    have = {q["id"]: q for q in _read(d / "project.json")["pictures"]}
    pics = deck_like.pictures([(q["name"], (d / "pictures" / f"{q['id']}{q['ext']}").read_bytes(), q["about"]) for i in g["pictures"] if (q := have.get(i))])
    s = deck_like.Sample(next(_dir(store, "samples", g["same"]).glob("sample.*[xX]")).read_bytes())
    with render or contextlib.nullcontext():
        blob = deck_like.build(s, json.loads(json.dumps(g["pages"])), pics, g["lang"], g["frame"])
    nd = _new_run(store, pid)
    (nd / "out.pptx").write_bytes(blob)
    _write(nd / "pages.json", {**g, "drawn": s.drawn})
    shutil.copyfile(_dir(store, "projects", pid) / "runs" / rid / "record.md", nd / "record.md")
    _write(nd / "run.json", {**{k: v for k, v in r.items() if k != "id"}, "at": time.time(), "parent": rid, "what": what, "calls": 0, "previews": same._previews(nd, "pptx", blob), "seconds": round(time.time() - t0)})
    return nd.name


def _swap_same(store, pid, cid, rid, r, g, page, uid, form, log, render) -> dict:
    """The same in a deck made in the format of a sample: the file is built again from the approved answers, no model."""
    t0 = time.time()
    b = next(q for n, p in enumerate(g["pages"]) for q, u in deck_like.blocks_of(p, n) if u == uid)
    was, head = visuals.form(b), {k: b[k] for k in ("uid", "head") if k in b}
    new = visuals.swap(_bare(b), form)
    b.clear()
    b.update(new, **head)
    what = f"第 {page} 页：{visuals.label(was, g['lang'])} 换成{visuals.label(form, g['lang'])}"
    return _tell(store, pid, cid, rebuild_same(store, pid, rid, r, g, what, t0, log, render), what + "。数字没有变。")


def swap(store: Path, pid: str, cid: str | None, rid: str, page: int, block: str, form: str, log=lambda t: None, render=None) -> dict:
    rd, r = _run(store, pid, rid)
    g, t0 = _read(rd / "pages.json"), time.time()
    if g.get("same"):
        return _swap_same(store, pid, cid, rid, r, g, page, block, form, log, render)
    block = int(block)
    pages = g["pages"]
    p = pages[page - 1 - g["first"]]
    old = p["blocks"][block]
    new = visuals.swap({k: v for k, v in old.items() if k != "facts"}, form)
    p["blocks"][block] = {**new, "facts": old.get("facts")}
    what = f"第 {page} 页：{visuals.label(visuals.form(old), g['lang'])} 换成{visuals.label(form, g['lang'])}"
    return _tell(store, pid, cid, _again(store, pid, rid, pages, g, r, what, [], t0, log, render, tries=0, only=[page]), what + "。数字没有变。")


def look(store: Path, pid: str, cid: str | None, rid: str, log=lambda t: None, render=None) -> dict:
    """The same content with other visuals, arrangement and look. No model."""
    rd, r = _run(store, pid, rid)
    g, t0 = _read(rd / "pages.json"), time.time()
    if not g or g.get("same"):
        raise Err("照着样例做的文件，样子跟着样例走。可以点图形换画法，或者换一份样例")
    seed = g["seed"] + 1
    pages = g["pages"]
    for i, p in enumerate(pages):
        if p.get("ref"):                                    # a knowledge-base design keeps its canvas
            continue
        if g.get("own"):                                    # a finished example gives up its layouts
            p.pop("own", None)
        if (p.get("own") or {}).get("layout") == "canvas":
            p.pop("own", None)
        elif p.get("own"):
            continue
        p["k"] += 1
        main = next((b for b in p["blocks"] if visuals.form(b) not in visuals.QUIET), None)
        if main:                                            # every second page also gets a sister form of its main visual
            may = [f for f, auto in visuals.forms(visuals.matter({k: v for k, v in main.items() if k != "facts"}), 2.0) if auto and f != visuals.form(main) and f != "table"]
            if may and (seed + i) % 2:
                facts = main.get("facts")
                new = visuals.swap({k: v for k, v in main.items() if k != "facts"}, may[(seed + i) % len(may)])
                main.clear()
                main.update(new, facts=facts)
    packs = pagewise.pack_cycle() or list(pagewise.LOOKS)
    cur = (g.get("style") or {}).get("pack") or ""
    pack = packs[(packs.index(cur) + 1) % len(packs)] if cur in packs else packs[0]
    try:
        from .. import library
        library.add_change(store, f"another look: {pack}", "deck", pack)
    except Exception:
        pass
    return _tell(store, pid, cid, _again(store, pid, rid, pages, g, r, "换了一个样子", [], t0, log, render, seed, {"pack": pack}, True), "换了一个样子：内容和数字没有变，图形、排版和配色换了。")


def pick(store: Path, pid: str, rid: str) -> dict:
    """The person opened this design: later decks follow it."""
    from .. import library
    rd, r = _run(store, pid, rid)
    g = _read(rd / "pages.json") or {}
    pack = (g.get("style") or {}).get("pack") or ((r.get("how") or {}).get("style") or {}).get("pack")
    library.add_change(store, f"kept this layout ({r.get('what') or 'design'})", "deck", pack)
    return {"ok": True}


def change(store: Path, pid: str, cid: str, rid: str, text: str, log=lambda t: None, kept=(), render=None, files=()) -> dict:
    """What the person says about a finished file."""
    rd, r = _run(store, pid, rid)
    g, t0, record = _read(rd / "pages.json"), time.time(), []
    g = None if g and g.get("same") else g
    if g and re.search(r"(?:资料库|知识库|KB)\s*(?:里)?的?\s*(?:版式|模板|页|设计)|(?:kb|knowledge base) (?:page|design|layout|template)", text, re.I):
        from . import hand
        return hand.redesign(store, pid, cid, rid, [n for n in B.page_of(text)] or None, log, render)
    if g and re.search(r"换(?:个|一个|一)?(?:样子|风格|版式|一版|排版)|不一样的(?:样子|版)|another look|different (?:look|layout)", text, re.I) and not B.page_of(text):
        return look(store, pid, cid, rid, log, render)
    if r["kind"] == "poster":
        nd = _new_run(store, pid)
        try:
            d = _dir(store, "projects", pid)
            x = lanes.change_poster(store, nd, r, text, log, lanes.photo(d, _read(d / "project.json"), files or None) if files or re.search(r"(?:用|换).{0,6}(?:图|照片)|(?:use|with) (?:this|my) (?:photo|picture)", text, re.I) else None)
        except Exception:
            shutil.rmtree(nd, ignore_errors=True)
            raise
        _keep(store, pid, x["ext"], x["report"], {"title": x["title"], "make": "poster", "skill": "", "brief": r.get("brief"), "parent": rid, "what": text[:80]}, r["request"], [], t0, x["previews"], nd)
        return _tell(store, pid, cid, nd.name, _done(_read(nd / "run.json")), kept=list(kept))
    if r["kind"] == "film":
        nd = _new_run(store, pid)
        try:
            x = lanes.change_film(nd, r, text, log)
        except Exception:
            shutil.rmtree(nd, ignore_errors=True)
            raise
        _keep(store, pid, "mp4", x["report"], {"title": x["title"], "make": "film", "kind": "film", "skill": "", "brief": r.get("brief"), "parent": rid, "what": text[:80]}, r["request"], [], t0, x["previews"], nd)
        return _tell(store, pid, cid, nd.name, _done(_read(nd / "run.json")), kept=list(kept))
    nums = B.page_of(text)
    if g:
        first, last = g["first"] + 1, g["first"] + len(g["pages"])
        form = next((f for f, x in [*visuals.FORMS.items()] if x[1] in text or re.search(rf"\b{re.escape(x[2])}\b", text, re.I)), None)
        if len(nums) == 1 and form and first <= nums[0] <= last:             # "第 4 页换成条形图": no model needed when the content can carry it
            bs = g["pages"][nums[0] - first]["blocks"]
            for j, b in sorted(((j, b) for j, b in enumerate(bs) if visuals.form(b) not in ("tiles", "rings") or len(bs) == 1), key=lambda x: visuals.form(x[1]) in visuals.QUIET):
                if form in [f for f, _ in visuals.forms(visuals.matter({k: v for k, v in b.items() if k != "facts"}), 2.0)] and visuals.form(b) != form:
                    return swap(store, pid, cid, rid, nums[0], j, form, log, render)
        if nums and re.search(r"删|去掉这|不要(?:第|这)|remove|delete", text, re.I) and not re.search(r"里|中|的", text):
            left = [p for i, p in enumerate(g["pages"]) if i + first not in nums]
            if len(left) == len(g["pages"]) or not left:
                raise Err(f"能删的是第 {first} 到 {last} 页")
            return _tell(store, pid, cid, _again(store, pid, rid, left, g, r, f"删掉第 {'、'.join(map(str, nums))} 页", [], t0, log, render), f"删掉了第 {'、'.join(map(str, nums))} 页。")
    if not ready():
        raise Err("改内容要用模型。没有模型时可以点图形换样式，或说「删掉第 5 页」「换个样子」")
    ask = _ask(record)
    if not g:                                               # a document, a workbook, a deck in the format of a sample: written again with the wish
        b = r.get("brief") or {}
        b = {"make": r["kind"], "kind": r.get("skill", ""), "way": "same" if r.get("how") == "same" else "new", "sample": "", "sample_lib": r.get("sample_id") or "", "lang": r.get("lang") or b.get("lang") or "zh", "request": (b.get("request") or r["request"]), "title": r.get("title") or r["sample"], "pages": b.get("pages"), "said": b.get("said") or ""}
        wish = [*(r.get("wishes") or []), text]
        rid2 = _make(store, pid, b, (r.get("told") or "") + f"\n{CHANGED}\n" + "\n".join(f"- {w}" for w in wish), log, render)
        f = _dir(store, "projects", pid) / "runs" / rid2 / "run.json"
        _write(f, {**_read(f), "parent": rid, "wishes": wish, "what": text[:80], "request": b["request"], "brief": r.get("brief"), "told": r.get("told", "")})
        return _tell(store, pid, cid, rid2, "按你说的重新做了一版。", kept=list(kept))
    facts, lines = _facts(store, pid, log, record)
    pages, d = g["pages"], _dir(store, "projects", pid)
    todo = [n for n in nums if first <= n <= last]
    do, say = "pages", ""
    if not todo or re.search(r"加一?页|增加|add a? ?(?:page|slide)", text, re.I):
        got = ask(PICK, "Pages:\n" + "\n".join(f"{i}. {p['title']} [{', '.join(visuals.label(visuals.form(b), 'en') for b in p['blocks'])}]" for i, p in enumerate(pages, first)) + f"\n\nThe person says: {text}", "do")
        do, say = got.get("do") or "pages", str(got.get("say") or "")[:120]
        todo = [n for n in got.get("pages") or [] if isinstance(n, int) and first <= n <= last] or ([last] if do == "add" else list(range(first, last + 1)))
    if do == "look":
        return look(store, pid, cid, rid, log, render)
    if do == "delete":
        return _tell(store, pid, cid, _again(store, pid, rid, [p for i, p in enumerate(pages) if i + first not in todo] or pages, g, r, text[:60], record, t0, log, render), say or "删掉了。")
    pics = _pictures(d, _read(d / "project.json"))
    log(f"改第 {'、'.join(map(str, todo[:8]))} 页")
    off: list = []
    split = len(todo) == 1 and re.search(r"[拆分]成|拆开|拆为|分两页|split", text, re.I)
    if split:                       # its blocks are shared out, then each half is written into a full page
        n = todo[0]
        old = pages[n - first]
        bs, one = old["blocks"], len(old["blocks"]) == 1
        load = [pagewise.size(b) for b in bs]
        cut = min(range(1, len(bs)), key=lambda i: abs(sum(load[:i]) - sum(load[i:]))) if not one else 0
        halves = [bs, bs] if one else [bs[:cut], bs[cut:]]
        names = ["; ".join(str(b.get("title") or visuals.form(b)) for b in h) for h in halves]

        def half(i):
            rule = (f"This page was too full and becomes two. This is part {i + 1} of 2. " + (f"Keep only the {('first', 'second')[i]} half of its content." if one else f"Keep its blocks. The other page shows: {names[1 - i]}. Do not repeat that.")
                    + " Write a title of its own for what is here, room for larger parts, and add at most one block that supports it.")
            return pagewise.rewrite({**{k: v for k, v in old.items() if k not in ("own", "std", "ref")}, "blocks": halves[i], "k": old["k"] + i}, rule, ask, g["lang"], facts, lines, pics)
        two = deck_like.together(half, [0, 1])
        pages[n - first:n - first + 1] = [p for p, _ in two]
        off += [x for _, o in two for x in o]
        todo, say = [n, n + 1], say or (f"第 {n} 页拆成了两页。" if g["lang"] == "zh" else f"Page {n} is two pages now.")
    elif do == "add":
        base = {"title": "", "subtitle": "", "message": "", "blocks": [{"type": "text", "text": "new page"}], "takeaway": "", "notes": "", "chapter": pages[todo[0] - first].get("chapter", ""), "k": pages[todo[0] - first]["k"] + 1, "facts": []}
        new, off = pagewise.rewrite(base, f"Write a new page that follows \"{pages[todo[0] - first]['title']}\". {text}", ask, g["lang"], facts, lines, pics)
        pages.insert(todo[0] - first + 1, new)
        todo = [todo[0] + 1]
    else:
        def one(n):
            return n, pagewise.rewrite(pages[n - first], text, ask, g["lang"], facts, lines, pics)
        for n, (new, o) in deck_like.together(one, todo):
            new.pop("std", None)                            # it holds the words from before
            if new.get("own") and [b["type"] for b in new["blocks"]] != [b["type"] for b in pages[n - first]["blocks"]]:
                for k in ("own", "std", "ref"):             # other blocks do not stand on the design it had
                    new.pop(k, None)
            pages[n - first] = new
            off += o
    r["report"]["dropped"] = off[:20]
    nr = _again(store, pid, rid, pages, g, r, text[:80], record, t0, log, render)
    out = _tell(store, pid, cid, nr, (say.rstrip("。.") + "。" if say else f"改好了第 {'、'.join(map(str, todo))} 页。"), pages=todo, kept=list(kept))
    if cid:
        _learned(store, pid, cid, out["id"], [text])
    return out
