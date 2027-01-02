"""Projects, talks and files, and everything that is made from them.

A talk belongs to a project, or to none: then it has a small shelf of its own ("loose") that can move into a project later with
its files and results. A project is the one of studio/same.py: papers read once into facts, pictures, tables in a local
database, results. Added here: the talks, the memory, the look the project keeps. A result is never overwritten: a change makes
a new one that names its parent, so every step back is one click. A result names the memories, papers and samples it used."""
from __future__ import annotations

import contextlib
import copy
import hashlib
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

from .. import any_sample, deck_like, edit, look_up, pagewise, same, skillbook, spend
from .. import agent as AG
from .. import recipe as RC
from .. import suite as SU
from .. import taste as TA
from ... import engine, visuals
from ..cases import ai
from ..know import use as KU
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



def fill_plan_stubs(pages: list[dict], facts: list[dict]) -> tuple[list[dict], bool]:
    """Replace plan_only placeholders that were never written. A stub must not ship."""
    by_id = {str(f.get("id")): str(f.get("text") or "").strip() for f in facts if isinstance(f, dict)}
    changed = False
    out = []
    for pg in pages:
        if not isinstance(pg, dict) or not pg.get("plan_stub") or pg.get("own") or str(pg.get("ref") or "").startswith("kb+/"):
            out.append(pg)
            continue
        texts = [by_id[str(i)] for i in (pg.get("facts") or []) if by_id.get(str(i))]
        if not texts:
            texts = [str(pg.get("title") or "").strip()]
        items = []
        for text in texts[:6]:
            # Do not label a stub card with a cut-off copy of its own sentence.
            items.append({"text": text})
        out.append({
            **pg,
            "message": texts[0],
            "takeaway": "",
            "blocks": [{"type": "cards", "items": items, "facts": list(pg.get("facts") or [])}],
            "plan_stub": False,
        })
        changed = True
    return out, changed


class BudgetExceeded(RuntimeError):
    """Raised when a deck generation hits its call or wall-time budget."""


class DeckBudget:
    """Per-deck call and wall-time cap so a deck always returns best-so-far instead of hanging."""

    def __init__(self, record: list, t0: float, max_calls: int | None = None, max_seconds: float | None = None):
        self.record = record
        self.t0 = t0
        self.max_calls = int(os.environ.get("DECK_STUDIO_MAX_CALLS", "20")) if max_calls is None else max_calls
        self.max_seconds = float(os.environ.get("DECK_STUDIO_MAX_SECONDS", "180")) if max_seconds is None else max_seconds

    def remaining_calls(self) -> int:
        return max(0, self.max_calls - len(self.record))

    def remaining_seconds(self) -> float:
        return max(0.0, self.max_seconds - (time.time() - self.t0))

    def exhausted(self) -> bool:
        return len(self.record) >= self.max_calls or (time.time() - self.t0) >= self.max_seconds

    def check(self, need: str = "") -> None:
        # Keep some calls for form fills. Page writing and repairs otherwise spend all 20,
        # and a seed whose first forms overflow then leaves every page without a template form.
        cap = self.max_calls if need == "layout" else max(1, self.max_calls - 6)
        if len(self.record) >= cap:
            raise BudgetExceeded(f"deck call budget reached ({len(self.record)}/{cap}) before {need or 'call'}")
        elapsed = time.time() - self.t0
        if elapsed >= self.max_seconds:
            raise BudgetExceeded(f"deck time budget reached ({elapsed:.1f}s/{self.max_seconds:.0f}s) before {need or 'call'}")


def _ask(record: list, budget: DeckBudget | None = None):
    """JSON asker. One model call, no tool loop.
    Search/judge needs a short answer; the deck writer still gets a long one."""
    def ask(system: str, prompt: str, need: str, images=None) -> dict:
        if budget is not None:
            # KB adapt keeps need "slide" so the prompt schema stays valid, but it may use the calls reserved for layouts.
            budget.check("layout" if system.startswith("You adapt finished slides exactly") else need)
        ok, why = ai.ready()
        if not ok:
            raise Err(f"需要模型来写：{why}")
        from .. import kb_fill
        t = time.time()
        n = 800 if need in ("queries", "keep", "urls", "ok") else 32000
        got = kb_fill.ask(system, prompt, n, need, images=images) if images else kb_fill.ask(system, prompt, n, need)
        record.append({"for": need, "seconds": round(time.time() - t, 1), "system": system, "prompt": prompt, "answer": got})
        return got
    return ask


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
    from .. import same_learn as L
    return {"projects": sorted(projects, key=lambda p: -p["last"]), "chats": sorted(talks, key=lambda t: -t["at"])[:200], "samples": same.samples(store), "ai": {"ready": ok, "why": why},
            "kinds": L.kinds(store), "topics": L.topics(store), "recipes": [RC.card(x) for x in RC.every(store)], "edits": [e for k in edit.KINDS.values() for e in k.exts]}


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


def take_back(store: Path, pid: str, cid: str, mid: str) -> dict:
    """Takes a message that offers to try again out of the talk, with the words of the person it answered (they are said again).
    -> how to do it again."""
    f, c = _chat(store, pid, cid)
    i = next((i for i, m in enumerate(c["messages"]) if m["id"] == mid and m.get("again")), None)
    if i is None:
        raise FileNotFoundError(mid)
    a = c["messages"].pop(i)["again"]
    if a["do"] == "say" and (k := next((k for k in range(i - 1, -1, -1) if c["messages"][k]["role"] == "me"), None)) is not None and c["messages"][k].get("text") == a["text"]:
        c["messages"].pop(k)
    _write(f, c)
    return a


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
            row = {"id": f["id"], "name": f["name"], "head": t.read_text("utf-8")[:B.HEAD] if t.is_file() else "", "looks": _looks(d, f)}
            n = _slide_n(d, f)
            if n:
                row["pages"] = n
            out.append(row)
    return out


def send(store: Path, pid: str, cid: str, text: str, files: list[str], log=lambda t: None, render=None, kind: str = "") -> dict:
    """What the person typed. Answers with the messages that follow."""
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    _, c = _chat(store, pid, cid)
    mine = _say(store, pid, cid, role="me", text=text, files=[{"id": f["id"], "name": f["name"]} for f in p["files"] if f["id"] in files])
    pending = next((m.get("ask_keep") for m in reversed(c["messages"]) if m.get("ask_keep") and not m["ask_keep"].get("answered")), None)
    how = M.pending_always(text)
    if pending and how:
        got = M.keep(store, d, pending["id"], how)
        if got:
            mid = next(m["id"] for m in reversed(c["messages"]) if m.get("ask_keep") and not (m.get("ask_keep") or {}).get("answered"))
            _edit(store, pid, cid, mid, ask_keep={**pending, "answered": True, "keep": how})
            line = "以后都按这个做。" if how == "always" else "只这一次。"
            return _say(store, pid, cid, role="desk", kind="text", text=line, kept=[got], to=mine["id"])
    kept = M.heard(store, d, text, c["title"] or text[:30])
    run = next((m["run"] for m in reversed(c["messages"]) if m.get("run")), None)
    from deck_engine.project import space as PS
    from deck_engine.project.space import take_mention
    mentioned, cleaned = take_mention(text, same.projects(store))
    if mentioned:
        text = cleaned or text
    what = B.intent(text, _read(d / "runs" / run / "run.json", {}).get("kind", "") if run else "", bool(files))
    if what == "make" and not files and KU.question(store, p, text):
        what = "ask"
    if kept and len(M.KEEP.sub("", text).strip(" 。；;，,.!")) < 6:
        return _say(store, pid, cid, role="desk", kind="text", text="记住了。", kept=kept, to=mine["id"])
    if what == "change" or run and _open_ask(c, run):     # the answer to a question of the last change belongs to that change
        return change(store, pid, cid, run, text, log, kept, render, files)
    if mentioned and mentioned != pid and what == "ask":
        return answer(store, mentioned, cid, text, log, reply_pid=pid)
    if what == "ask":
        return answer(store, pid, cid, text, log)
    if files and PS.is_dump(text) and not B.CHANGE.search(text):
        rec = {**p, "id": pid}
        added = [f for f in p["files"] if f["id"] in files]
        b = PS.dump_brief(rec, added, B.lang_of(" ".join(f["name"] for f in added) or "中"))
        b["here"], b["said"] = not p.get("loose"), text
        return _say(store, pid, cid, role="desk", kind="plan", brief=b, kept=kept, state="open")
    if not files and (tool := B.media(text)):           # a picture or a voice line has its own page: say so, do not make slides of it
        return _say(store, pid, cid, role="desk", kind="text", text={"picture": "图片在「海报和视频」里做，点下面打开，你写的话已经带过去了。", "voice": "配音在「海报和视频」里做，点下面打开，你写的话已经带过去了。"}[tool], tool=tool, said=B.media_words(text))
    log("看你要做什么")
    record: list = []
    runs = sorted(({**_read(r / "run.json", {}), "id": r.name} for r in (d / "runs").glob("*") if (r / "run.json").is_file()), key=lambda r: -r.get("at", 0))
    b = B.understand(text, _heads(d, p, files or None), [x for x in same.projects(store)], store, M.told(store, d, query=text), runs, "" if p.get("loose") else pid, _ask(record) if ready() else None)
    b["pages"] = B.page_count(b.get("pages"))
    b["here"], b["said"] = not p.get("loose"), text
    if re.search(r"胶片|幻灯|\bpptx?\b|\bslides?\b|\bdeck\b|presentation|keynote", text, re.I):
        b["make"], b["sure"] = "deck", True
    if (B.LAST.search(text) or B.SAME.search(text)) and not b.get("sample") and not b.get("sample_lib"):
        from ..project_space import previous_sample
        hit = previous_sample(store, text, b.get("make") or "")
        if hit:
            b["way"] = "same"
            if hit.get("id"):
                b["sample_lib"] = hit["id"]
            elif hit.get("project") and hit.get("fid"):
                src = store / "same" / "projects" / hit["project"]
                blob_path = next((x for x in (src / "files").glob(f"{hit['fid']}.*") if x.suffix.lower() == Path(hit["name"]).suffix.lower()), None)
                if blob_path:
                    try:
                        sid = same.add_sample(store, hit["name"], blob_path.read_bytes(), hit.get("kind") or b.get("make") or "")["id"]
                        b["sample_lib"] = sid
                    except Exception:
                        pass
            if b.get("make") == "doc" and re.search(r"胶片|幻灯|\bpptx?\b|\bslides?\b|\bdeck\b", text, re.I):
                b["make"] = "deck"
    decks = [f for f in p["files"] if f["id"] in files and str(f.get("name") or "").lower().endswith(".pptx")]
    if decks and not any("照着" in (q.get("q") or "") or "like" in (q.get("q") or "").lower() for q in b.get("questions") or []):
        name = decks[0]["name"]
        b.setdefault("questions", []).append({"q": f"刚放进了演示「{name}」。照着它做，还是改进它？", "options": [f"照着 {name} 做胶片", f"改进 {name}", "只当作资料"]})
        b["questions"] = b["questions"][:3]
        b["offer_deck"] = decks[0]["id"]
    if b.get("looks") or B.LOOKS.search(text):
        b["make"], b["sure"], b["looks"] = "deck", True, True
    from .. import same_learn as SL
    picked_id = (kind or "").strip()
    if picked_id:
        try:
            ap = SL.apply_pick(store, picked_id)
        except Exception:
            ap = None
        if ap:
            if ap.get("class") == "style":
                b["look"] = ap.get("look") or b.get("look") or {}
            else:
                b["kind"] = ap["id"]
                b["kind_name"] = ap.get("zh") or b.get("kind_name") or ""
    else:
        picked = SL.match_text(store, text)
        if picked:
            ap = SL.apply_pick(store, picked["id"])
            if ap.get("class") == "style":
                b["look"] = ap.get("look") or b.get("look") or {}
            else:
                b["kind"] = ap["id"]
                b["kind_name"] = ap.get("zh") or picked.get("zh") or b.get("kind_name") or ""
    if b.get("way") == "same" and B.page_count(b.get("pages")) in (2, 3):
        b["kind"], b["kind_name"] = "", ""
        b["questions"] = [q for q in b.get("questions") or [] if "评委" not in str(q.get("q") or "")]
    if b.get("way") == "same" and ready():                     # what only the person knows and what changes the pages, asked before a word is written
        from .. import plan_pack
        own = plan_pack.questions(plan_pack.paper_files(d, {"files": [f for f in p["files"] if f["id"] not in {b.get("sample"), b.get("offer_deck")}]}), text, None, b.get("lang") or "zh")
        b["questions"] = [*own, *b["questions"]][:3]
    if b["kind"]:                       # the skill's own questions come after what the message left open
        sk = skillbook.questions(skillbook.get(store, b["kind"]), b.get("lang") or "zh")
        grams = lambda t: {t[i:i + 3] for i in range(len(t) - 2)}                  # noqa: E731
        for q in sk:                    # "讲多久？" after "这次培训大概讲多久？" is the same question
            if not any(grams(re.sub(r"\W", "", q["q"]).lower()) & grams(re.sub(r"\W", "", x["q"]).lower()) for x in b["questions"]):
                b["questions"].append(q)
        b["questions"] = b["questions"][:3]
    from ..learnkit import hook as LK
    LK.after_brief(store, b, d)
    _poster_only = (
        b.get("make") == "deck"
        and bool(re.search(r"海报|喜报|战报|贺卡|易拉宝|邀请函|宣传单|\b(?:poster|flyer)\b", str(b.get("said") or b.get("request") or ""), re.I))
        and not re.search(r"胶片|幻灯|\bpptx?\b|\bslides?\b|\bdeck\b|presentation|keynote|\d+\s*页", str(b.get("said") or b.get("request") or ""), re.I)
    )
    if b["make"] == "poster" or _poster_only:           # the words are the poster: nothing has to be read, asked or put into a project first
        b.update(way="new", questions=[], kind="", kind_name="", wants_project=bool(b["here"]), said=lanes.poster_words(text), title=b["title"] if ready() and not b.get("no_model") else lanes.poster_title(text) or b["title"])
        b["title"] = b["title"] if b["said"] else B.MAKES["poster"]
    elif b["make"] == "film":
        b.update(way="new", questions=[], wants_project=bool(b["here"]))
    elif lanes.fits_book(p, b):
        lanes.ask_book(d, p, b, log)
    if b["make"] in ("deck", "doc", "sheet"):
        b["how"] = KU.names(store, p, f"{text}\n{b.get('request') or ''}", b.get("lang") or "zh")
    f, c = _chat(store, pid, cid)
    if b["title"]:
        c["title"] = b["title"]
        _write(f, c)
    if p.get("loose"):
        change_project(store, pid, name=b["title"] or p["name"])
    return _say(store, pid, cid, role="desk", kind="plan", brief=b, kept=kept, state="open")


def _leave(b: dict | None) -> tuple[set[str], set[str]]:
    xs = [x for x in (b or {}).get("without") or [] if isinstance(x, dict)]
    return {x["id"] for x in xs if x.get("kind") in ("file", "sample") and x.get("id")}, {x["id"] for x in xs if x.get("kind") == "memory" and x.get("id")}


def _how_out(b: dict | None) -> set[str]:
    """Places of the knowledge shelf the person left out of this file."""
    return {x["id"] for x in (b or {}).get("without") or [] if isinstance(x, dict) and x.get("kind") == "how" and x.get("id")}


def _held(store: Path, pid: str, b: dict | None = None) -> dict:
    p = _read(_dir(store, "projects", pid) / "project.json")
    skip, _ = _leave(b)
    return {**p, "files": [f for f in p.get("files") or [] if f.get("id") not in skip]} if skip else p


def used_of(store: Path, pid: str, b: dict | None = None) -> list[dict]:
    """Memories, papers and samples that went into this result, each with a place to open it."""
    d, p = _dir(store, "projects", pid), _held(store, pid, b)
    skip_f, skip_m = _leave(b)
    out = [{"kind": "memory", "id": x["id"], "name": x["text"], "for": x["for"], "open": f"#/p/{pid}/memory" if x["for"] == "project" else "#/memory"} for x in M.shown(store, d, skip=skip_m)]
    for f in p.get("files") or []:
        kind = "sample" if f.get("role") == "sample" else "file"
        if f["id"] in skip_f:
            continue
        out.append({"kind": kind, "id": f["id"], "name": f["name"], "open": f"/api/same/projects/{pid}/files/{f['id']}"})
    if (b or {}).get("sample_lib") and b["sample_lib"] not in skip_f:
        s = next((x for x in same.samples(store) if x["id"] == b["sample_lib"]), None)
        if s:
            out.append({"kind": "sample", "id": s["id"], "name": s.get("name") or s["id"], "open": f"/api/same/samples/{s['id']}"})
    return out


def _stamp(store: Path, pid: str, rid: str, b: dict | None = None, parent: str = "") -> None:
    rd = _dir(store, "projects", pid) / "runs" / rid
    r = _read(rd / "run.json")
    if spend.job_id():                      # what this result used is read off the ledger by its job
        r["job"] = spend.job_id()
    if parent:
        was = _read(_dir(store, "projects", pid) / "runs" / parent / "run.json", {})
        r["used"], r["without"] = was.get("used") or used_of(store, pid, b), was.get("without") or (b or {}).get("without") or []
    else:
        r["used"], r["without"] = used_of(store, pid, b), (b or {}).get("without") or []
    if K := KU.settle(rd, rd.parent / parent if parent else None):          # what the file really takes from the knowledge shelf
        r["used"], r["knowledge"] = [x for x in r["used"] if x["kind"] != "how"] + K["used"], KU.told(K)
    _write(rd / "run.json", r)


def _facts(store: Path, pid: str, log, record: list, skip=()) -> tuple[list[dict], dict[str, str]]:
    from doc_studio.like import number
    facts = same.read_facts(store, pid, log, record, skip=skip)
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    if skip:
        p = {**p, "files": [f for f in p.get("files") or [] if f.get("id") not in set(skip)]}
    return facts, number(same._texts(d, p), "")[0]


def answer(store: Path, pid: str, cid: str, text: str, log=lambda t: None, without=None, reply_pid: str | None = None) -> dict:
    d = _dir(store, "projects", pid)
    b = {"without": without or []}
    p = _held(store, pid, b)
    skip_f, skip_m = _leave(b)
    record: list = []
    log("找答案")
    try:                                # how something is done is a question to the knowledge shelf; what happened is one to the papers
        K = KU.talk(store, p, text, same._texts(d, p), _ask(record) if ready() else None, _how_out(b))
    except Exception as e:
        log(f"知识没有查成：{type(e).__name__}")
        K = None
    if K:
        return _say(store, reply_pid or pid, cid, role="desk", kind="text", text=K["answer"], src=[f"{c['file']} {c['loc']}：{c['quote']}" for c in K["cites"]][:12], used=K.get("used") or [], flow=K.get("flow"), hints=K.get("hints") or [], without=without or [], ask=text)
    try:
        from ..project_space import cite_answer, read_new
        read_new(d)
        lang = B.lang_of(text)
        cited = cite_answer(d, text, lang)
        cited_used = list(cited.get("used") or [])
        src = [u.get("text") or "" for u in cited_used if u.get("text")][:8] or [f"{c.get('file')} {c.get('loc')}: {c.get('quote')}" for c in cited.get("cites") or []][:6]
        if cited.get("answer") and src:
            return _say(store, reply_pid or pid, cid, role="desk", kind="text", text=str(cited["answer"]), src=src, cites=cited.get("cites") or [], used=cited_used + used_of(store, pid, b), without=without or [], ask=text)
    except Exception:
        pass
    if not ready():
        return _say(store, reply_pid or pid, cid, role="desk", kind="text", text="这些资料里还没有能引用的句子。先把纪要、周报或表格放进项目。")
    facts = _facts(store, pid, log, record, skip=skip_f)[0] if same._papers(p) else []
    got = _ask(record)(ANSWER, f"Question: {text}\n\nRemembered:\n{M.told(store, d, query=text, skip=skip_m) or 'nothing'}\n\nFacts:\n" + ("\n".join(f"{f['id']} {f['when']} {f['text']}" for f in facts) or "none"), "answer")
    src = [f["text"] for f in facts if f["id"] in (got.get("src") or [])][:4]
    return _say(store, reply_pid or pid, cid, role="desk", kind="text", text=str(got["answer"]), src=src, used=used_of(store, pid, b), without=without or [], ask=text)


# ------------------------------------------------------------------ making

def _pictures(d: Path, p: dict) -> list[tuple[str, bytes, str]]:
    out = {f["id"] for f in p["files"] if f.get("role") == "sample"}
    return [(q["name"], (d / "pictures" / f"{q['id']}{q['ext']}").read_bytes(),
             " ".join(x for x in (q.get("about"), q.get("seen_about")) if x))
            for q in p["pictures"] if q["use"] and q["file"] not in out][:40]


def _may_see() -> bool:
    """Restricted pictures go only to Ascend. A patched or wrapped see does not open this gate."""
    try:
        from intake.reach import check
        ok, _ = check()
        return ok
    except Exception:
        return False


def describe_pictures(store: Path, pid: str, log=lambda t: None) -> None:
    """Ask what each picture shows. The about line is what the writer uses to place it."""
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json")
    pics = p.get("pictures") or []
    if not pics:
        return
    if not _may_see():
        log("图片没有送给外网模型看：只在昇腾上看受限图片")
        return
    from .. import model
    import base64
    changed = False
    for q in pics:
        if not q.get("use"):
            continue
        if q.get("seen") and q.get("seen_about"):
            continue
        path = d / "pictures" / f"{q['id']}{q['ext']}"
        if not path.is_file():
            continue
        blob = path.read_bytes()
        mime = "image/png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
        uri = f"data:{mime};base64," + base64.b64encode(blob).decode()
        near = q.get("about") or ""
        if re.search(r"[\u3400-\u9fff]", near + str(q.get("name") or "")):
            prompt = f"这张图里是什么？用一句短话写出主体。不要用文件名当答案。旁边的字：{near}"
        else:
            prompt = f"What does this picture show? Name the subject in one short line. File name is not the answer. Nearby: {near}"
        try:
            text, _ = model.see(prompt, [uri], max_tokens=400)
            about = ""
            try:
                about = str(json.loads(text).get("about") or "")
            except Exception:
                about = str(text or "").strip()
            about = re.sub(r"\s+", " ", about)[:160]
            if about and about not in (q.get("name"), Path(q.get("name") or "").stem):
                q["seen_about"] = about
                q["seen"] = True
                changed = True
        except Exception as e:
            q["see_error"] = f"{type(e).__name__}: {e}"[:120]
            changed = True
    if changed:
        _write(d / "project.json", p)


def picture_notes(d: Path, p: dict, r: dict) -> tuple[list[str], list[str]]:
    """Every picture is on a page or named with a reason. Silent drop is not allowed."""
    unused, notes = [], []
    spec = r.get("spec") or {}
    blob = json.dumps(spec, ensure_ascii=False)
    for q in p.get("pictures") or []:
        name = q.get("name") or q.get("id")
        path = d / "pictures" / f"{q['id']}{q['ext']}"
        placed = False
        if path.is_file():
            import base64
            raw = path.read_bytes()
            mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
            placed = (f"data:{mime};base64," + base64.b64encode(raw).decode()) in blob
        if placed:
            continue
        unused.append(name)
        if q.get("see_error"):
            notes.append(f"{name}: 没有看懂这张图（{q['see_error']}），所以没有放上页")
        elif not q.get("use"):
            notes.append(f"{name}: 这张图没有选用")
        elif not _may_see() and not q.get("seen"):
            notes.append(f"{name}: 受限图片只在昇腾上看，这台没有看图，所以没有放上页")
        else:
            notes.append(f"{name}: 看过了（{q.get('seen_about') or q.get('about') or '没有说明'}），这一页没有合适的位置")
    return unused, notes


def _guide(store: Path, kind: str, make: str = "deck", request: str = "", lang: str = "zh") -> str:
    try:
        body = skillbook.guide(skillbook.get(store, kind), lang)[:6000] if kind else ""
    except Exception:
        body = ""
    from ..deck_like import _strip_page_inventory
    body = _strip_page_inventory(body)
    from .. import private_style as PS
    docs = {"weekly-report", "weekly", "minutes", "probation", "learning", "report", "memo"}
    form = "doc" if make == "doc" or (kind or "") in docs else "deck"
    extra = PS.prompt_text(PS.load(), form, "en")
    from ..learnkit import hook as LK
    return "\n\n".join(x for x in (extra, body, LK.guide(store, kind, make, request)) if x)[:9000]


def go(store: Path, pid: str, cid: str, mid: str, change: dict, log=lambda t: None, render=None) -> dict:
    """The plan card was accepted: brief + what the person changed on it + the answers."""
    d = _dir(store, "projects", pid)
    _, c = _chat(store, pid, cid)
    m = next((m for m in c["messages"] if m["id"] == mid and m.get("kind") == "plan"), None)
    if not m:
        raise Err("这张卡片已经不在了，请重新说一遍")
    b = {**m["brief"], **{k: v for k, v in change.items() if k in ("make", "kind", "way", "sample", "like_run", "lang", "pages", "request", "title", "answers", "sample_lib", "script", "aspect", "said", "web", "find", "learn", "looks", "recipe", "dense", "seed", "user")}}
    b["pages"] = B.page_count(b.get("pages"))
    if b.get("looks") or B.LOOKS.search(str(b.get("said") or b.get("request") or "")):
        b["make"], b["sure"], b["looks"] = "deck", True, True
    from ..learnkit import hook as LK
    LK.after_answers(store, b)
    _edit(store, pid, cid, mid, state="done", brief=b)
    p = _read(d / "project.json")
    if not b.get("user"):
        b["user"] = str(change.get("user") or p.get("user") or os.environ.get("DECK_STUDIO_USER") or "")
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
        said_ok = len(_matter(said)) >= 12
        vague_deck = b.get("make") == "deck" and bool(str(said or b.get("request") or "").strip())
        if not ((b["way"] == "same" and (said_ok or b.get("sample") or b.get("sample_lib"))) or b.get("looks") or vague_deck or KU.pick(store, p, f"{said}\n{b.get('request') or ''}", b["lang"])):      # the process itself can be the content
            raise Err(("上网没有查到内容：" + "；".join(net["failed"])[:300] + "。" if net and net["failed"] else "还没有资料。") + "把周报、纪要、方案、表格或照片拖进来，再点开始")
        words = said if said_ok or b.get("looks") else (said or b.get("request") or "")
        if vague_deck and not said_ok:
            assume = b.get("assumed") or ("按工作汇报来做，给主管看，不编数字。" if (b.get("lang") or "zh") == "zh" else "A work report for a manager, no invented figures.")
            words = f"{words}\n{assume}"
            b["assumed"] = assume
        _own_words(store, pid, words)                        # a form or a letter, or one sentence for four looks
        p = _read(d / "project.json")
    b["answers"] = [a for a in b.get("answers") or [] if isinstance(a, dict)]
    told = "\n".join(f"- {a['q']} {a['a']}" for a in b["answers"] if a.get("a"))
    for a in b["answers"]:
        said_a = str(a.get("a") or "")
        low = said_a.lower()
        if said_a.startswith("照着 ") or said_a.startswith("改进 ") or low.startswith("make slides like ") or low.startswith("improve "):
            b["way"] = "same"
            name = said_a.replace("照着 ", "").replace("改进 ", "").replace(" 做胶片", "")
            name = re.sub(r"^(make slides like|improve)\s+", "", name, flags=re.I).strip()
            hit = next((f for f in p["files"] if f["name"] == name or name in f["name"]), None)
            if hit:
                b["sample"] = hit["id"]
                b["map"] = False
        if said_a in ("只当作资料", "先不做成文件") or low in ("keep as papers only", "do not make a file yet"):
            b["keep"] = True
        if said_a in ("项目里已有的胶片",) or low == "a deck already in the project":
            hit = next((f for f in p["files"] if str(f.get("name") or "").lower().endswith(".pptx")), None)
            if hit:
                b["way"], b["sample"], b["map"] = "same", hit["id"], False
        if "两页" in said_a or "行动图" in said_a or "two-page" in low or "action map" in low:
            b["map"] = True
        if a.get("a") and not p.get("about") and ("做什么" in str(a.get("q") or "") or "for?" in str(a.get("q") or "").lower()):
            change_project(store, pid, about=said_a[:600])
    if b.get("keep"):
        return _say(store, pid, cid, role="desk", kind="text", text="资料已放进项目。要做成文件时再说一句。")
    if b["way"] == "same" and b.get("sample"):
        b["map"] = False
        role(store, pid, b["sample"], "sample")
    rid = _make(store, pid, b, told, log, render)
    _stamp(store, pid, rid, b)
    r = _read(d / "runs" / rid / "run.json")
    if net:
        r["report"]["web"] = net
        _write(d / "runs" / rid / "run.json", r)
    out = _say(store, pid, cid, role="desk", kind="run", run=rid, text=_done(r))
    if b.get("learn") is not False:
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


def _slide_n(d: Path, f: dict) -> int | None:
    """How many slides a pptx sample has. brief.pages is this count, never the slide list."""
    if Path(f["name"]).suffix.lower() not in (".pptx", ".pptm"):
        return None
    q = next((x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()), None)
    if not q:
        return None
    try:
        import zipfile
        with zipfile.ZipFile(q) as z:
            n = sum(1 for name in z.namelist() if name.startswith("ppt/slides/slide") and name.endswith(".xml"))
        return n or None
    except Exception:
        return None


def _looks(d: Path, f: dict) -> str:
    if Path(f["name"]).suffix.lower() not in any_sample.LOOSE:
        return ""
    q = next((x for x in (d / "files").glob(f"{f['id']}.*") if x.suffix.lower() == Path(f["name"]).suffix.lower()), None)
    return any_sample.looks(f["name"], q) if q else ""


def _learned(store, pid, cid, mid, said) -> None:
    d = _dir(store, "projects", pid)
    try:
        papers = bool(same._papers(_read(d / "project.json")))
        ask = _ask([]) if ready() and (not papers or M.papers_ok()) else None
        got = M.learn(store, d, said, ask, _chat(store, pid, cid)[1]["title"], papers=papers) if ask or said else []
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


def _faults(R: dict) -> list[str]:
    groups: dict[str, list[str]] = {}

    def add(kind: str, text: str) -> None:
        t = str(text).strip()
        if t:
            groups.setdefault(kind, []).append(t)

    fails = R.get("fails") or []
    if isinstance(fails, int):
        fails = [f"{fails} checks failed"] if fails else []
    for x in fails:
        t = str(x)
        if "leftover" in t or "template" in t or "残留" in t:
            add("模板残留", t)
        elif "invented" in t or "证据" in t:
            add("证据", t)
        elif "step" in t or "quarter" in t or "required" in t or "Excel" in t:
            add("请求", t)
        elif "page" in t or "slide" in t or "overflow" in t or "9pt" in t:
            add("页面", t)
        else:
            add("检查", t)
    for key, label in (("empty", "空位"), ("require", "请求"), ("open", "未填"), ("lost", "丢失"), ("left", "残留")):
        for x in R.get(key) or []:
            add(label, str(x))
    for row in R.get("layout") or []:
        if isinstance(row, dict):
            for f in row.get("fails") or []:
                add("页面", f"page {row.get('n')}: {f}")
        else:
            add("页面", str(row))
    fid = R.get("fidelity") if isinstance(R.get("fidelity"), dict) else {}
    if fid.get("score") is not None:
        add("版式", f"版式 {fid['score']}")
    return [f"{k}：{'、'.join(dict.fromkeys(v))}" for k, v in groups.items()]


def _missing(r: dict) -> str:
    from .. import require as RQ
    produced = list((r.get("report") or {}).get("formats") or [r.get("ext")])
    if r.get("ext") == "pptx" and (r.get("report") or {}).get("more"):
        produced.append("xlsx")
    miss = RQ.missing_formats(str(r.get("request") or ""), produced)
    if not miss:
        return ""
    names = {"xlsx": "Excel", "pptx": "胶片"}
    return "没有做出：" + "、".join(names.get(m, m) for m in miss) + "。"


def _done(r: dict) -> str:
    R = r["report"]
    n = {"pptx": f"{R.get('pages') or r['previews']} 页", "docx": f"{r['previews']} 页", "xlsx": f"{len(R.get('sheets') or []) or 1} 张表"}.get(r["ext"], "")
    miss = _missing(r)
    if r.get("kind") == "film":
        if not R.get("ok"):
            return "短片没有做成：" + ("；".join(_faults(R)) or "检查未通过") + "。" + miss
        return f"短片做好了：{R['shots']} 个镜头，{R['seconds']} 秒，用了 {r['seconds']} 秒。" + "画面上只有你写的字。" + miss + "想改就说：第 2 句改成「…」、加一句：…、竖版、深色、换成钢琴。"
    if r["ext"] in ("png", "mp4"):
        if not R.get("ok"):
            return "海报没有做成：" + ("；".join(_faults(R)) or "检查未通过") + "。" + miss
        return f"海报做好了，用了 {r['seconds']} 秒。" + "每个字都和你写的核对过。" + ("没找到合适的照片，先用自带的图。放一张照片进来就会换上。" if R.get("drawn") else "") + miss + ("想改就说：标题改成「…」、换成蓝色、手机尺寸、做成会动的。" if r["ext"] == "png" else "")
    if R.get("proved"):
        n += f"，{R['formulas']} 个活公式，{R['proved']} 个数和 SQL 对过"
    if isinstance(R.get("like"), int):
        n += f"，版式和样例 {R['like']}% 一致"
    if (R.get("kb") or {}).get("pages"):
        n += f"，其中 {R['kb']['pages']} 页用了资料库版式"
    if R.get("kind") == "plan-pack":
        off = [x if isinstance(x, str) else x.get("name", "") for x in R.get("off_pages") or []]
        tail = (f"没上胶片的 {len(off)} 件：{'、'.join(off[:8])}，都在 Excel 里。" if off else "计划里的每件事，胶片和 Excel 都有。") if R.get("things") else ""
        tail += f"有 {len(R['cut'])} 行页面放不下，拿掉了，下面列着。" if R.get("cut") else ""
        if not R.get("ok"):
            return f"文件做出来了，还有 {len(R.get('fails') or [])} 处没通过检查，请先看这里：" + "；".join(map(str, (R.get("fails") or [])[:5])) + "。" + tail + miss
        if (R.get("model") or {}).get("model") == "none":
            return f"没有连模型，这是按规则排的草稿：{R.get('pages') or 2} 页胶片和 1 份 Excel。连上模型再做一次，字和版面才是写出来的。" + tail + miss
        return f"做好了：{R.get('pages') or 2} 页胶片和 1 份 Excel，用了 {r['seconds']} 秒。" + tail + miss
    if not R.get("ok"):
        return "没有做成：" + ("；".join(_faults(R)) or "检查未通过") + "。" + miss
    extra = ""
    if "xlsx" in ((R.get("formats") or []) + (["xlsx"] if R.get("more") else [])):
        extra = "另有 Excel。"
    return f"做好了{'：' + n if n else ''}，用了 {r['seconds']} 秒。" + extra + miss


def _seed(b: dict, pid: str = "") -> int:
    """The design seed. A named seed wins. Else the same user, project and request keep one seed; another person or project gets another."""
    if isinstance(b.get("seed"), int):
        return b["seed"] % 1000
    key = f"{b.get('user') or ''}|{b.get('project') or pid}|{b.get('said') or b.get('request') or ''}"
    if key.strip("|"):
        return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 1000
    return random.randrange(1000)


def _make(store: Path, pid: str, b: dict, told: str, log, render) -> str:
    """What the knowledge shelf has for this request goes in with the papers; what the file took from it is kept beside the file."""
    d, p, K = _dir(store, "projects", pid), _held(store, pid, b), None
    if b["make"] in ("deck", "doc", "sheet") and not b.get("map"):
        try:
            K = KU.pick(store, p, "\n".join(dict.fromkeys(str(b.get(k) or "") for k in ("said", "request", "title"))), b["lang"], same._texts(d, p), _ask([]) if ready() else None, _how_out(b), log)
        except Exception as e:                  # the shelf is a help: a file is made without it, and that is said
            log(f"知识没有用上：{type(e).__name__}")
    rid = _made(store, pid, b, told, log, render, K)
    if K:
        KU.save(d / "runs" / rid, K)
        _stamp(store, pid, rid, b)
    return rid


def _made(store: Path, pid: str, b: dict, told: str, log, render, how: dict | None = None) -> str:
    d = _dir(store, "projects", pid)
    p = _held(store, pid, b)
    skip_f, skip_m = _leave(b)
    known = M.told(store, d, query=str(b.get("said") or b.get("request") or ""), skip=skip_m)
    raw = str(b.get("said") or b["request"])
    want = (raw if b.get("looks") or B.LOOKS.search(raw) else b["request"]) + (f"\nAnswers of the person:\n{told}" if told else "")
    ruled = want + (f"\n{KU.RULE[b['lang']]}" if how else "")
    meta = {"title": b["title"], "make": b["make"], "skill": b.get("kind") or "", "brief": {k: b.get(k) for k in ("make", "kind", "way", "sample", "like_run", "lang", "pages", "request", "title", "about", "said", "looks")}, "told": told}
    if b.get("map"):
        from deck_engine.project.space import make_map
        from ..project_space import read_new, style_of
        t0, rd = time.time(), _new_run(store, pid)
        read_new(d)
        look = style_of(d)
        got = make_map(d, rd, b.get("title") or p.get("name") or "", b.get("lang") or "zh", look=look, render=True)
        spec = got["spec"]
        _write(rd / "spec.json", spec)
        pptx_path = rd / "deck.pptx"
        if pptx_path.is_file():
            pptx_path.replace(rd / "out.pptx")
        xlsx = rd / "map.xlsx"
        if xlsx.is_file():
            shutil.copyfile(xlsx, rd / "out.xlsx")
        shots = sorted(rd.glob("*.png")) or sorted((rd / "slides").glob("*.png") if (rd / "slides").is_dir() else [])
        n = 0
        for i, png in enumerate(shots[:2], 1):
            try:
                from PIL import Image
                im = Image.open(png).convert("RGB")
                im.save(rd / f"p{i:02d}.jpg", quality=85)
                n += 1
            except Exception:
                pass
        report = got.get("report") or {}
        report.setdefault("ok", (report.get("fails") or 0) == 0)
        report["map_xlsx"] = "out.xlsx"
        rid = _keep(store, pid, "pptx", report, meta, b["request"], [], t0, n or 2, rd)
        run = _read(rd / "run.json")
        run["report"]["more"] = [{"name": "Excel（行动和跟踪）", "en": "Excel (plan and track)", "url": f"/api/same/projects/{pid}/runs/{rid}/table?download=1"}]
        _write(rd / "run.json", run)
        return rid
    if b["make"] == "app":
        return _app(store, pid, b, want, meta, log)
    _poster_only_made = (
        b.get("make") == "deck"
        and bool(re.search(r"海报|喜报|战报|贺卡|易拉宝|邀请函|宣传单|\b(?:poster|flyer)\b", want, re.I))
        and not re.search(r"胶片|幻灯|\bpptx?\b|\bslides?\b|\bdeck\b|presentation|keynote|\d+\s*页", want, re.I)
    )
    if b["make"] == "poster" or _poster_only_made:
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
    if b.get("make") == "deck" and not b.get("sample") and not b.get("sample_lib"):
        pptx_attached = [f for f in (p.get("files") or []) if str(f.get("name") or "").lower().endswith(".pptx")]
        ref_pptx = next((f for f in pptx_attached if B.FORMAT_NAME.search(str(f.get("name") or ""))), None)
        if not ref_pptx and len(pptx_attached) == 1 and (b.get("way") == "same" or B.SAME.search(want)):
            ref_pptx = pptx_attached[0]
        if ref_pptx:
            b = {**b, "way": "same", "sample": ref_pptx["id"]}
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
        same_plan = B.page_count(b.get("pages")) in (2, 3)
        guide = "" if same_plan else _guide(store, b.get("kind"), b.get("make") or "deck", b.get("request") or "", b["lang"])
        saved = (b.get("said") or b.get("request") or want).strip()
        if told:
            saved = (saved + f"\nAnswers of the person:\n{told}").strip()
        run = same.make(store, pid, same.Make(sample=sid, request=(saved + (f"\nHow this kind of file is made here:\n{guide[:2500]}" if guide else ""))[:4000], lang=b["lang"], extra=0, pages=B.page_count(b.get("pages"))), log, known, meta, skip=skip_f, how=how)
        return run["id"]
    record, t0 = [], time.time()
    if b["make"] in ("doc", "sheet") and (form := _form_of(b)):
        return _form(store, pid, form, b, want, known, meta, record, t0, log, render, how)
    if b["make"] != "doc" or not how:
        try:
            facts, lines = _facts(store, pid, log, record, skip=skip_f)
        except Err:
            if not how:
                raise
            facts, lines = [], {}                           # nothing but the request was put in: the process is the content
        papers, facts = facts, facts + (how["facts"] if how else [])
    p = _held(store, pid, b)
    if b["make"] == "deck":
        last = d / "runs" / (b.get("like_run") or "-") / "pages.json"
        like = _read(last) if b["way"] == "same" else None
        seed = like["seed"] if like else _seed({**b, "project": b.get("project") or pid}, pid)
        look = (like or {}).get("style") or b.get("look") or p.get("look")
        asks: list[str] = []
        if b.get("recipe"):                                 # a way of working: its design, its pages, and which paper feeds which page
            rc, mine, where = RC.load(store, b["recipe"]), RC.files_of(d, p), RC.lines_of(d, p)
            m = RC.match(rc, mine)
            like, asks = RC.like(rc, m, facts, where), RC.questions(rc, m, b["lang"])
            seed, look = _seed({**b, "project": b.get("project") or pid}, pid), rc["style"]
        if not like:
            from . import front as FR
            got = FR.try_deck(d, p, papers, want, _ask(record), b, seed, log)
            if got:
                return _deck(store, pid, got, {"seed": seed, "style": {"pack": got["spec"]["style"]["pack"]}, "lang": b["lang"], "source": "front", "front": got.get("front")}, meta, b["request"], record, t0, log, render)
        from . import front as FR
        describe_pictures(store, pid, log)
        p = _held(store, pid, b)
        if not look:                                        # one design for the whole deck, dealt by the request and the seed
            look = SU.draw(1, seed, want, taste=FR.load_taste().get("suites"))[0]["style"]
        from ..learnkit.variety import is_expressive
        if is_expressive(want):
            look = {**look, "pack": "editorial", "expressive": True, "density": "airy", "cover": "page:poster"}
        elif re.search(r"hw-report|华为汇报|按华为汇报|红头汇报", want, re.I):
            look = {**look, "pack": "hw-report"}
        run_look = {**look, "density": "dense"} if b.get("dense") else look
        budget = DeckBudget(record, t0)
        ask_b = _ask(record, budget)
        from . import hand
        use_kb_pick_first = bool(not like and hand.kb_first(store) and not run_look.get("expressive"))
        r = pagewise.write(same._texts(d, p), _pictures(d, p), ruled, ask_b, b["lang"], facts, known, _guide(store, b.get("kind"), "deck", b.get("request") or "", b["lang"]), B.page_count(b.get("pages")), run_look, seed, log, like, dense=bool(b.get("dense")), plan_only=use_kb_pick_first)
        r["cover"] = look.get("cover")
        if not like and r.get("pages"):
            notes = "\n".join(t for _, t in same._texts(d, p))
            find = FR._finder(d) if FR.wants_pictures(want) else None
            kb_done = False
            if use_kb_pick_first and not budget.exhausted():
                try:
                    r = _kb_first(store, r, b["lang"], {f["id"]: f["text"] for f in facts}, seed, pagewise._source(same._texts(d, p), b["lang"]), record, log, render, budget=budget)
                    kb_done = True
                except BudgetExceeded as e:
                    log(f"预算上限，保留当前结果：{e}")
            pages = list(r.get("pages") or [])
            idx = [i for i, pg in enumerate(pages) if not str(pg.get("ref") or "").startswith("kb+/")]
            dressed = {"how": "kb" if kb_done and not idx else "formbank", "forms": [], "fills": [], "fallbacks": []}
            if idx and not budget.exhausted() and not run_look.get("expressive"):
                try:
                    filled, dressed = FR.dress_written([pages[i] for i in idx], notes, ask_b, seed, b["lang"], find, log, run_look)
                    for i, pg in zip(idx, filled):
                        pages[i] = pg
                except BudgetExceeded as e:
                    log(f"预算上限，跳过剩余套版：{e}")
            r["pages"] = pages
            rebuilt = pagewise.finish(pages, r["plan"], b["lang"], run_look, seed, pagewise._source(same._texts(d, p), b["lang"]), log, None, 0, False, 0)
            kb_pages = sum(1 for pg in pages if str(pg.get("ref") or "").startswith("kb+/"))
            r = {**r, **rebuilt, "report": {**r["report"], **rebuilt["report"], "how": dressed.get("how") or "formbank",
                                          "forms": dressed.get("forms") or [], "fills": dressed.get("fills") or [],
                                          "fallbacks": dressed.get("fallbacks") or [],
                                          "kb": (r.get("report") or {}).get("kb") or {"pages": kb_pages, "of": len(pages)}}}
            originals = [dict(s) for s in (r.get("spec") or {}).get("slides") or []]
            r["spec"] = FR.settle_spec(r["spec"], originals)
        elif not like and r.get("spec"):
            originals = [dict(s) for s in r["spec"].get("slides") or []]
            r["spec"] = FR.settle_spec(r["spec"], originals)
        if not p.get("look"):
            change_project(store, pid, look=SU.only(look))
        r["report"]["asks"] = [*asks, *(r["report"].get("asks") or [])]
        if not like and not run_look.get("expressive") and not (r.get("report") or {}).get("kb") and not budget.exhausted():
            try:
                r = _kb_first(store, r, b["lang"], {f["id"]: f["text"] for f in facts}, seed, pagewise._source(same._texts(d, p), b["lang"]), record, log, render, budget=budget)
            except BudgetExceeded as e:
                log(f"预算上限，保留当前结果：{e}")
        if use_kb_pick_first and r.get("pages"):
            pages, stubbed = fill_plan_stubs(list(r.get("pages") or []), facts)
            if stubbed:
                r["pages"] = pages
                rebuilt = pagewise.finish(pages, r["plan"], b["lang"], run_look, seed, pagewise._source(same._texts(d, p), b["lang"]), log, None, 0, False, 0)
                r = {**r, **rebuilt, "report": {**(r.get("report") or {}), **rebuilt["report"]}}
        own_pics = _pictures(d, p)
        r["spec"] = FR.place_own_pictures(r["spec"], own_pics)
        r["spec"] = FR.strip_marks(FR.place_photos(r["spec"], want, d, has_own=bool(own_pics)))
        r["spec"] = FR.spread_layouts(r["spec"], seed)
        originals = [dict(s) for s in (r.get("spec") or {}).get("slides") or []]
        r["spec"] = FR.settle_spec(r["spec"], originals)
        notes = "\n".join(t for _, t in same._texts(d, p))
        if b.get("dense"):
            r["spec"] = FR.fit_dense(r["spec"], notes, b["lang"])
            r["report"] = {**(r.get("report") or {}), "dense": True}
        source = str(b.get("request") or "") + "\n" + notes
        r["spec"] = FR.restore_title_subjects(r["spec"])
        r["spec"] = FR.clean_slide_notes(r["spec"], b["lang"])
        r["spec"] = FR.keep_source_facts(r["spec"], source, b["lang"])
        missed = FR.missing_facts(source, r["spec"])
        if missed:
            r["report"] = {**(r.get("report") or {}), "missing_facts": missed}
        r["report"]["photo_query"] = r["spec"].pop("photo_query", "")
        r["report"]["photo_found"] = r["spec"].pop("photo_found", False)
        unused, notes_pic = picture_notes(d, p, r)
        r["report"]["pictures_unused"] = unused
        r["report"]["pictures_left_out"] = notes_pic
        r["report"]["picture_notes"] = notes_pic
        from ..learnkit import hook as LK
        r = LK.after_kb_first(store, r, seed, b["lang"])
        rid = _deck(store, pid, r, {"seed": seed, "style": SU.only(run_look), "lang": b["lang"], "source": pagewise._source(same._texts(d, p), b["lang"])}, meta, b["request"], record, t0, log, render)
        if not like and budget.remaining_calls() >= 3 and budget.remaining_seconds() >= 30:
            try:
                rid = _better(store, pid, rid, facts, lines, ask_b, record, log, render)
            except BudgetExceeded as e:
                log(f"预算上限，跳过二次润色：{e}")
        if not like:
            # Suite offers are local renders. A spent model budget must not hide the other designs.
            use_ask = ask_b if budget.remaining_calls() >= 1 and budget.remaining_seconds() >= 20 else None
            try:
                suites(store, pid, rid, log, render, ask=use_ask)
            except BudgetExceeded as e:
                log(f"预算上限，跳过额外风格变体：{e}")
                suites(store, pid, rid, log, render, ask=None)
        return rid
    if b["make"] == "sheet":
        from . import workbook
        r = workbook.write(facts, lines, ruled, known, _ask(record), b["lang"], log)
        return _file(store, pid, "xlsx", r["xlsx"], r["report"], meta, b["request"], record, t0, log)
    return _doc(store, pid, b, ruled, known, meta, record, t0, log, render, how)


_PAPER_SKIP = frozenset({
    "kind", "layout", "pack", "licence", "src", "uri", "fit", "frame", "id",
    "x", "y", "w", "h", "size", "color", "bold", "align", "wrap", "font", "line_w",
    "lang", "type", "seed", "density", "role", "variant", "col", "col_weight",
    "across", "weight", "chart", "diagram", "art", "hero", "palette", "bg_tone",
    "variety", "auto_icons",
})
_PAPER_NOISE = frozenset({"rail", "split", "filled", "outline", "canvas", "num", "c"})


def _spec_paper(spec: dict) -> str:
    """All of a deck's content as one paper: canvas boxes, chart values and series, tables, titles.
    Layout, colours and image URIs are skipped. Edit facts come from this, not the instruction alone."""
    lines: list[str] = []

    def walk(o, key: str = "") -> None:
        if key in _PAPER_SKIP:
            if not isinstance(o, (dict, list, tuple)):
                return
            if key in ("layout", "variety", "auto_icons", "role", "variant", "density",
                       "pack", "palette", "bg_tone", "art", "hero", "fit", "frame"):
                return
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, str(k))
            return
        if isinstance(o, (list, tuple)):
            for v in o:
                walk(v, key)
            return
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            lines.append(str(o))
            return
        s = str(o).strip()
        if not s or s.startswith(("http://", "https://", "data:")):
            return
        if re.fullmatch(r"#[0-9A-Fa-f]{3,8}", s):
            return
        if s.lower() in _PAPER_NOISE or re.fullmatch(r"v\d+", s, re.I):
            return
        lines.append(s)

    walk(spec)
    return "\n".join(x for x in lines if str(x).strip())[:12_000]


def _run_pptx(store: Path, pid: str, rid: str) -> tuple[Path, dict]:
    rd = _dir(store, "projects", pid) / "runs" / rid
    return rd / "out.pptx", _read(rd / "run.json") or {}


def make_deck(store: Path, request: str, files: list[tuple[str, str]] | None = None, *,
              lang: str = "en", pack: str = "", log=lambda t: None) -> dict:
    """One deck from a request and files. Same path as the front page (_make -> pagewise). Needs a model."""
    from .. import model, provider, web_facts
    if not model.available():
        return {"ok": False, "errors": [provider.missing_message()], "path": "", "fails": 0}
    request = str(request or "").strip()
    if not request:
        return {"ok": False, "errors": ["request is required"], "path": "", "fails": 0}
    pid = new_project(store, request[:40] or "mcp-deck", request[:600])
    d = _dir(store, "projects", pid)
    if pack:
        change_project(store, pid, look={"pack": pack})
    for name, text in files or []:
        tmp = d / Path(str(name or "note.txt")).name
        tmp.write_text(str(text or ""), encoding="utf-8")
        try:
            same.add_file(store, pid, tmp.name, tmp)
        finally:
            tmp.unlink(missing_ok=True)
    want_web, _ = web_facts.allow_web()
    if want_web:
        look_up.gather(store, pid, request, True, lang, _ask([]) if ready() else None, log)
    b = {"make": "deck", "request": request, "lang": lang, "title": request[:80],
         "way": "new", "kind": "", "pages": None, "web": want_web, "said": request}
    try:
        rid = _make(store, pid, b, "", log, None)
    except (Err, deck_like.DeckLikeError) as e:
        return {"ok": False, "errors": [str(e)[:400]], "path": "", "fails": 0}
    pptx, run = _run_pptx(store, pid, rid)
    fails = int((run.get("report") or {}).get("fails") or 0)
    spec = _dir(store, "projects", pid) / "runs" / rid / "spec.json"
    rec = {"path": str(pptx) if pptx.is_file() else "", "spec": str(spec) if spec.is_file() else "",
           "fails": fails, "notes": []}
    if fails:
        return {"ok": False, "errors": [f"governance fails {fails}"], **rec}
    if not pptx.is_file():
        return {"ok": False, "errors": ["no pptx written"], **rec}
    return {"ok": True, **rec}


def edit_deck(store: Path, spec: dict, instruction: str, *, lang: str = "en",
              slide: int | None = None, pack: str = "", log=lambda t: None) -> dict:
    """Change a deck spec the front-page way (pagewise.write with like). Needs a model."""
    from .. import model, provider
    if not model.available():
        return {"ok": False, "errors": [provider.missing_message()], "path": "", "fails": 0}
    instruction = str(instruction or "").strip()
    if not instruction:
        return {"ok": False, "errors": ["instruction is required"], "path": "", "fails": 0}
    if not isinstance(spec, dict) or not spec.get("slides"):
        return {"ok": False, "errors": ["spec must be a deck with slides"], "path": "", "fails": 0}
    pid = new_project(store, "mcp-edit", instruction[:600])
    d = _dir(store, "projects", pid)
    paper = (_spec_paper(spec) + "\n\n" + instruction).strip()
    tmp = d / "deck.txt"
    tmp.write_text(paper[:16_000], encoding="utf-8")
    try:
        same.add_file(store, pid, "deck.txt", tmp)
    finally:
        tmp.unlink(missing_ok=True)
    style = spec.get("style") if isinstance(spec.get("style"), dict) else {}
    look = {"pack": pack or style.get("pack") or "hw-report"}
    change_project(store, pid, look=look)
    pages = []
    for i, sl in enumerate(spec.get("slides") or []):
        if not isinstance(sl, dict):
            continue
        pages.append({
            "title": sl.get("title") or "", "subtitle": sl.get("subtitle") or "",
            "message": sl.get("message") or "", "blocks": sl.get("blocks") or [],
            "takeaway": sl.get("takeaway") or "", "notes": sl.get("notes") or "",
            "chapter": sl.get("chapter") or "", "k": i, "facts": [],
        })
    parent = _new_run(store, pid)
    _write(parent / "pages.json", {"pages": pages, "plan": {"title": spec.get("title") or "", "pages": []},
                                   "style": look, "seed": 0, "first": 0, "lang": lang, "source": "mcp"})
    _write(parent / "spec.json", spec)
    b = {"make": "deck", "request": instruction, "lang": lang or spec.get("lang") or "en",
         "title": spec.get("title") or "edit", "way": "same", "like_run": parent.name,
         "kind": "", "pages": None, "said": instruction}
    notes = f"Change slide {slide}: {instruction}" if slide is not None else ""
    try:
        rid = _make(store, pid, b, notes, log, None)
    except (Err, deck_like.DeckLikeError) as e:
        return {"ok": False, "errors": [str(e)[:400]], "path": "", "fails": 0}
    pptx, run = _run_pptx(store, pid, rid)
    fails = int((run.get("report") or {}).get("fails") or 0)
    spec_p = _dir(store, "projects", pid) / "runs" / rid / "spec.json"
    rec = {"path": str(pptx) if pptx.is_file() else "", "spec": str(spec_p) if spec_p.is_file() else "",
           "fails": fails, "notes": []}
    if fails:
        return {"ok": False, "errors": [f"governance fails {fails}"], **rec}
    if not pptx.is_file():
        return {"ok": False, "errors": ["no pptx written"], **rec}
    return {"ok": True, **rec}


def _kb_missing_once(store: Path, log) -> None:
    """Say once that this machine has no local pack. Later decks stay quiet."""
    flag = Path(store) / "work" / "kb-missing-said"
    if flag.is_file():
        return
    log("这台机器上还没有资料库，用了自带版式")
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("1", encoding="utf-8")


def _kb_first(store: Path, r: dict, lang: str, known: dict, seed: int, source: str, record: list, log, render, budget: DeckBudget | None = None) -> dict:
    """The pages of a new deck on designs of the knowledge base, before anything is drawn. A page no design carries keeps its own layout,
    and when something goes wrong the deck stays as it was written."""
    from . import hand
    try:
        if not hand.kb_first(store):
            r.setdefault("report", {})["kb"] = {"pages": 0, "of": 0, "why": "这台机器上还没有资料库，用了自带版式"}
            _kb_missing_once(store, log)
            return r
        log("套用资料库版式")
        pages = json.loads(json.dumps(r["pages"], default=str))
        first = r["first"] + 1
        done, kb, kept = hand.dress(pages, list(range(len(pages))), first, r["plan"].get("title") or "", lang, r["spec"]["style"], known, store, _ask(record, budget), render, log)
        if not done:
            return r
        out = pagewise.finish(pages, r["plan"], lang, {**{k: v for k, v in r["spec"]["style"].items() if k in SU.KEEP}, **({"cover": r["cover"]} if r.get("cover") else {})}, seed, source, log, None, 0, False, 0)
        was, now = r["report"], out["report"]
        if (now.get("fails") or 0) > (was.get("fails") or 0):
            return r
        out["report"] = {**was, **now, "asks": was.get("asks") or now.get("asks") or [], "kb": {"pages": kb, "of": len(pages), "kept": kept}}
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


def _as_drawn(p: dict, s: dict) -> dict:
    """One saved page that rebuilds as the slide that was drawn."""
    skip = {"title", "subtitle", "message", "blocks", "source", "notes"}
    own = {**(p.get("own") or {}), **{k: copy.deepcopy(v) for k, v in s.items() if k not in skip}}
    blocks = copy.deepcopy(s.get("blocks") or p.get("blocks") or [])
    old = p.get("blocks") or []
    for i, b in enumerate(blocks):
        if i < len(old) and old[i].get("facts") and not b.get("facts"):
            b["facts"] = copy.deepcopy(old[i]["facts"])
    if s.get("restored_facts"):
        # A restored-facts page is a new plain page, not another fill of the previous form.
        p = {k: v for k, v in p.items() if k not in ("front", "ref", "own")}
        p.update(subtitle="", message="", takeaway="", notes="")
        own = {k: copy.deepcopy(v) for k, v in s.items() if k not in skip}
    return {**p, "title": s.get("title") or p.get("title") or "", "subtitle": s.get("subtitle") or p.get("subtitle") or "",
            "message": s.get("message") or p.get("message") or "", "blocks": blocks, "own": own}


def _cont(title: str) -> bool:
    t = str(title or "")
    return t.endswith("（续）") or t.endswith(" (cont.)")


def _fitted_pages(pages: list[dict], spec: dict) -> list[dict]:
    """Keep the pages that were drawn. A later design rebuilds from pages.json, so an unfit table must not come back.
    A dense split adds a continuation slide; those drawn slides are kept too, or the unsplit page comes back and overflows."""
    slides = list((spec or {}).get("slides") or [])
    start = 1 if slides else 0
    if len(slides) > 1 and slides[1].get("layout") == "agenda":
        start = 2
    body = slides[start:]
    if not pages or len(body) < len(pages):
        return pages
    if len(body) > len(pages):
        out, i = [], 0
        for p in pages:
            if i >= len(body):
                break
            group = [body[i]]
            i += 1
            while i < len(body) and _cont(body[i].get("title")):
                group.append(body[i])
                i += 1
            out.extend(_as_drawn(p, s) for s in group)
        content_match = all(
            x.get("front") == p.get("front")
            for s, x in zip(body, out)
            for p in pages
            if not s.get("restored_facts") and p.get("blocks") and p.get("blocks") == s.get("blocks") and p.get("title") == s.get("title")
            and sum(1 for q in pages if q.get("blocks") == s.get("blocks")) == 1
        )
        if i == len(body) and len(out) == len(body) and content_match:
            return out
        # Existing continuation pages make the greedy grouping lose later continuations.
        # Align saved pages to drawn slides in order; every drawn slide must be saved.
        def base(title):
            return re.sub(r"(?:（续）| \(cont\.\))$", "", str(title or "")).strip()
        n, m = len(pages), len(body)
        inf = float("inf")
        dp = [[inf] * (m + 1) for _ in range(n + 1)]
        prev: list[list[int]] = [[0] * (m + 1) for _ in range(n + 1)]
        dp[0][0] = 0
        for x in range(n):
            for y in range(m):
                if dp[x][y] == inf:
                    continue
                first, own = str(body[y].get("title") or ""), str(pages[x].get("title") or "")
                cost = 0 if first == own else 1 if base(first) == base(own) else 4
                # Repeated continuation titles are ambiguous; the original page content identifies its owner.
                if pages[x].get("blocks") and pages[x].get("blocks") != body[y].get("blocks"):
                    cost += 0.5
                if body[y].get("restored_facts"):
                    cost += 0.5
                elif any(q.get("blocks") == body[y].get("blocks") for q in pages) and pages[x].get("blocks") != body[y].get("blocks"):
                    cost += 2
                for z in range(y + 1, m + 1):
                    if z > y + 1:
                        t = str(body[z - 1].get("title") or "")
                        cost += 0 if _cont(t) and base(t) == base(own) else 3 if _cont(t) else 8
                    if cost >= 8 and z > y + 1 and not _cont(body[z - 1].get("title")) and base(body[z - 1].get("title")) != base(own):
                        break
                    if dp[x][y] + cost < dp[x + 1][z]:
                        dp[x + 1][z] = dp[x][y] + cost
                        prev[x + 1][z] = y
        if dp[n][m] == inf:
            return pages
        groups = []
        z = m
        for x in range(n, 0, -1):
            y = prev[x][z]
            groups.append([_as_drawn(pages[x - 1], sl) for sl in body[y:z]])
            z = y
        return [sl for group in reversed(groups) for sl in group]
    out = []
    for p, s in zip(pages, body):
        drawn = pagewise.slide(p, p.get("k") or 0, (spec or {}).get("meta", {}).get("source") or "")
        if (p.get("blocks") or []) == (s.get("blocks") or []) and drawn.get("layout") == s.get("layout"):
            out.append(p)
            continue
        out.append(_as_drawn(p, s))
    return out


def _deck(store: Path, pid: str, r: dict, how: dict, meta: dict, request: str, record: list, t0: float, log, render, only: list[int] | None = None) -> str:
    """Draws the pages and keeps everything needed to change them later without reading the papers again.
    only: the pages (from 1) that differ from the parent; the pictures of the others are taken over and the file follows."""
    log("画出来")
    if r.get("spec"):
        from . import front as FR
        r["spec"] = FR.fit_kpi_tiles(r["spec"])
        r["spec"] = FR.drop_truncated_card_titles(r["spec"])
    if r.get("pages") and r.get("spec"):
        r["pages"] = _fitted_pages(r["pages"], r["spec"])
    n, was = len(r["spec"]["slides"]), _dir(store, "projects", pid) / "runs" / (meta.get("parent") or "-")
    keep = [i for i in range(1, n + 1) if only and i not in only and (was / f"p{i:02d}.jpg").is_file()]
    with render or contextlib.nullcontext():
        drawn = engine.preview(r["spec"], [i - 1 for i in range(1, n + 1) if i not in keep], 1600)
        shots = drawn["images"]
        gov = drawn.get("report") or {}
        r["report"] = {**(r.get("report") or {}), **{k: gov[k] for k in ("ok", "score", "fails", "warns", "slides", "deck_issues") if k in gov}}
    rd = _new_run(store, pid)
    for i, blob in shots.items():
        (rd / f"p{i + 1:02d}.jpg").write_bytes(blob)
    for i in keep:
        shutil.copyfile(was / f"p{i:02d}.jpg", rd / f"p{i:02d}.jpg")
    _write(rd / "pages.json", {"pages": r["pages"], "plan": r["plan"], "boxes": r["boxes"], "first": r["first"], **how})
    _write(rd / "spec.json", r["spec"])
    rid = _keep(store, pid, "pptx", r["report"], meta, request, record, t0, n, rd)
    _stamp(store, pid, rid, meta.get("brief"), meta.get("parent") or "")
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
    rid = _keep(store, pid, ext, report, meta, request, record, t0, same._previews(rd, ext, blob), rd)
    _stamp(store, pid, rid, meta.get("brief"), meta.get("parent") or "")
    return rid


CHANGED = "What the person wants changed against the last version, the newest last:"


def _form_of(b: dict) -> str:
    from doc_studio import forms
    return forms.kind_of(b.get("said") or b["request"], b.get("kind") or "")


def _form(store, pid, form, b, want, known, meta, record, t0, log, render, how=None) -> str:
    """周报, 会议纪要, 学习总结: a fixed form (doc_studio/forms.py). Word and the workbook with the mail table come from one record.
    The head (name, team, supervisor) is remembered on this computer; the plan of the last weekly report of the project is checked off in the next."""
    from doc_studio import forms
    if not ready():
        raise Err("需要模型来写：" + ai.ready()[1])
    d, zh = _dir(store, "projects", pid), b["lang"] == "zh"
    p = _held(store, pid, b)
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
    if how:                                                 # a report says what happened: the process only gives the right names of roles and papers
        files.append(("how", KU.text(how)[1]))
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


def _doc(store, pid, b, want, known, meta, record, t0, log, render, how=None) -> str:
    """A Word document through the doc studio: its formats, figure check and repair rounds."""
    from doc_studio import formats as F
    from doc_studio import work
    from .. import app as studio, model
    if not ready():
        raise Err("需要模型来写：" + ai.ready()[1])
    d = _dir(store, "projects", pid)
    skip_f, _ = _leave(b)
    files = same._texts(d, _held(store, pid, b))
    sums = [f["text"] for f in same.read_facts(store, pid, log, record, skip=skip_f) if f["type"] == "sum"] if fmt_wants_sums(b["request"] if how else want) and same._papers(_held(store, pid, b)) else []
    if sums:
        files = [*files, ("系统算出的数" if b["lang"] == "zh" else "Worked out by the system", "\n".join(sums))]
    if how:
        files = [*files, KU.text(how)]
    text = "\n\n".join(f"## {n}\n{t}" for n, t in files)
    fmt = {"weekly-report": "weekly", "minutes": "minutes", "probation": "probation"}.get(b.get("kind") or "") or (g if (g := F.guess(b["request"])) != "learning" or re.search("学习|培训总结|心得|learning|course", b["request"], re.I) else "report")
    o = {"prompt": want + (f"\nRemembered:\n{known}" if known else ""), "format": fmt, "lang": b["lang"], "pack": F.get(fmt).get("pack") or "report-blue", "title": b["title"], "answers": "", "sets": [], "private": [], "files": files, "tables": "", "files_text": text[:60_000], "free": want + "\n" + text, "roles": model.info(studio._settings())["roles"], "project": pid, "store": str(store)}
    guide = _guide(store, b.get("kind"), "doc", b.get("request") or "", b["lang"])
    if guide:
        o["prompt"] = o["prompt"] + "\n\n" + guide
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
    rid = _keep(store, pid, "docx", rep, meta, request, record, t0, len(shots[:40]), rd)
    _stamp(store, pid, rid, meta.get("brief"), meta.get("parent") or "")
    return rid


def _app(store, pid, b, want, meta, log) -> str:
    """A small data app through the app studio; it runs inside this studio."""
    from app_studio import router as AR
    from .. import notes, privacy, shape, app as studio
    d = _dir(store, "projects", pid)
    p, t0 = _held(store, pid, b), time.time()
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
    guide = _guide(store, b.get("kind"), "app", b.get("request") or "", b["lang"])
    q["request"] = {"prompt": want + (f"\n{guide}" if guide else ""), "lang": b["lang"], "kind": None}
    q["memory_project"] = pid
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
    rid = _keep(store, pid, "app", {"ok": not r.get("fails"), "score": r.get("score"), "app": f"/api/app/versions/{vid}/run/", "zip": f"/api/app/versions/{vid}/app.zip", "edit": f"/app/#/p/{aid}"}, meta, b["request"], [], t0, len(shots[:8]), rd)
    _stamp(store, pid, rid, meta.get("brief"), meta.get("parent") or "")
    return rid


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


def _pages_from_spec(spec: dict, pages: list[dict]) -> list[dict]:
    """Keep the pages a later change starts from in step with the slides that were actually drawn."""
    slides = (spec.get("slides") or [])[1:]
    out = []
    for i, s in enumerate(slides):
        prev = pages[i] if i < len(pages) else {}
        out.append({"title": s.get("title") or "", "subtitle": s.get("subtitle") or "", "message": s.get("message") or "",
                    "takeaway": prev.get("takeaway") or "", "chapter": prev.get("chapter") or "", "notes": prev.get("notes") or "",
                    "blocks": s.get("blocks") or [], "k": prev.get("k", i), "facts": prev.get("facts") or [],
                    "source": s.get("source", prev.get("source", "")),
                    "own": {"kicker": "", **{x: v for x, v in s.items() if x not in ("title", "subtitle", "message", "blocks", "source")}},
                    **({"front": prev["front"]} if prev.get("front") else {}),
                    **({"ref": prev["ref"]} if prev.get("ref") else {})})
    return out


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


def _again(store: Path, pid: str, rid: str, pages: list[dict], g: dict, r: dict, what: str, record: list, t0: float, log, render, seed: int | None = None, style: dict | None = None, vary: bool = False, tries: int = 5, only: list[int] | None = None, loud: bool | None = None) -> str:
    """A new result from changed pages; nothing is asked again."""
    seed = g["seed"] if seed is None else seed
    own = g.get("own") and not vary
    out = _own(pages, g["own"]) if own else pagewise.finish(pages, g["plan"], g["lang"], style or g["style"], seed, g["source"], log, None, 0, vary, tries, loud)
    out["plan"] = g["plan"]
    out["report"] = {**{k: v for k, v in r["report"].items() if k in ("facts", "lines", "asks", "dropped", "pictures_unused", "suites")}, **out["report"]}
    meta = {"title": r.get("title"), "make": "deck", "skill": r.get("skill", ""), "brief": r.get("brief"), "parent": rid, "what": what}
    rid2 = _deck(store, pid, out, {"seed": seed, "style": SU.only(style or g["style"]), "lang": g["lang"], "source": g["source"], **({"own": g["own"]} if own else {})}, meta, r["request"], record, t0, log, render, only)
    runs = _dir(store, "projects", pid) / "runs"
    for f in (runs / rid).glob("s*-*.jpg"):                 # the other designs stay one press away
        shutil.copyfile(f, runs / rid2 / f.name)
    return rid2


def _rebuilt(pages: list[dict], g: dict) -> dict:
    body = [{**p, "stage": None} for p in pages if p.get("blocks")]
    return pagewise.build_spec(body, g["plan"], g["lang"], g.get("style"), g["seed"], g.get("source") or "")


def _bad_slides(spec: dict) -> set[int]:
    try:
        rep = engine.preview(spec, shots=[])["report"]
    except Exception:
        return set()
    return {int(sl.get("i") or 0) for sl in rep.get("slides") or [] if any(x.get("severity") == "fail" for x in sl.get("issues") or [])}


def _body_start(spec: dict) -> int:
    slides = spec.get("slides") or []
    return 2 if len(slides) > 1 and slides[1].get("layout") == "agenda" else 1


def _refit_pages(pages: list[dict], g: dict) -> list[dict]:
    """A saved page that already overflows is fitted or split before other designs are judged.
    Otherwise every design inherits that page and restyle has nothing to offer.
    The page is measured in the rebuilt deck: the same slide alone can pass."""
    from . import front as FR
    pages = copy.deepcopy(pages)
    lang = g.get("lang") or "zh"
    guard = 0
    skipped: list[dict] = []
    while guard < 24:
        guard += 1
        spec = _rebuilt(pages, g)
        bad = _bad_slides(spec)
        start = _body_start(spec)
        body_i = [i for i, p in enumerate(pages) if p.get("blocks")]
        hit = next((n for n, i in enumerate(body_i) if start + n in bad and pages[i] not in skipped), None)
        if hit is None:
            break
        pi = body_i[hit]
        p = pages[pi]
        s = spec["slides"][start + hit]
        held = FR._held_form({**s, "front": p.get("front"), "ref": p.get("ref"), "own": p.get("own")})
        if held:
            skipped.append(copy.deepcopy(pages[pi]))
            continue
        from deck_engine import critic
        if critic._spec_visuals(s)["total"] == 0:
            iconed = FR._add_visuals(s)
            trial_pages = copy.deepcopy(pages)
            trial_pages[pi] = _as_drawn(p, iconed)
            trial = _rebuilt(trial_pages, g)
            if len(trial["slides"]) == len(spec["slides"]) and start + hit not in _bad_slides(trial):
                pages = trial_pages
                continue
        fixed = None
        for layout in ("stack", "panels", "auto", "columns", "grid", "split"):
            if layout == s.get("layout"):
                continue
            trial_pages = copy.deepcopy(pages)
            trial_pages[pi] = _as_drawn(p, {**s, "layout": layout})
            trial = _rebuilt(trial_pages, g)
            if start + hit not in _bad_slides(trial) and len(trial["slides"]) == len(spec["slides"]):
                fixed = trial_pages
                break
        if fixed is not None:
            pages = fixed
            continue
        parts = FR._split_dense_slide(s, lang)
        if len(parts) > 1:
            trial_pages = copy.deepcopy(pages)
            trial_pages[pi:pi + 1] = [_as_drawn(p, part) for part in parts]
            trial = _rebuilt(trial_pages, g)
            if not (_bad_slides(trial) & set(range(start + hit, start + hit + len(parts)))):
                pages = trial_pages
                continue
        cards = next((b for b in s.get("blocks") or [] if isinstance(b, dict) and b.get("type") == "cards" and len(b.get("items") or []) >= 2), None)
        if cards:
            items = list(cards["items"])
            suffix = "（续）" if str(lang).startswith("zh") else " (cont.)"
            title = str(s.get("title") or "")
            for keep in range(len(items) - 1, 0, -1):
                first_blocks, second_blocks = [], []
                for b in s.get("blocks") or []:
                    if b is cards:
                        first_blocks.append({**b, "items": items[:keep]})
                        second_blocks.append({**b, "items": items[keep:]})
                    else:
                        second_blocks.append(b)
                first = {**s, "blocks": first_blocks}
                second = {**s, "title": title if title.endswith(suffix) else title + suffix, "blocks": second_blocks}
                trial_pages = copy.deepcopy(pages)
                trial_pages[pi:pi + 1] = [_as_drawn(p, first), _as_drawn(p, second)]
                trial = _rebuilt(trial_pages, g)
                if not (_bad_slides(trial) & {start + hit, start + hit + 1}):
                    pages = trial_pages
                    fixed = trial_pages
                    break
            if fixed is not None:
                continue
        small = FR._small_refit_pages(s, lang)
        if len(small) > 1:
            new_pages = [_as_drawn(p, {k: v for k, v in part.items() if k != "text_scale"}) for part in small]
            for j, q in enumerate(new_pages):
                q["own"].pop("text_scale", None)
                q["text_scale"] = 1.0
                if j:
                    q["subtitle"] = q["message"] = ""
            trial_pages = [*pages[:pi], *new_pages, *pages[pi + 1:]]
            new_bad = _bad_slides(_rebuilt(trial_pages, g))
            failing = [j for j in range(len(small)) if start + hit + j in new_bad]
            if len(failing) < len(small) and len(new_bad) <= len(bad):
                pages = trial_pages
                skipped.extend(copy.deepcopy(new_pages[j]) for j in failing)
                continue
        skipped.append(copy.deepcopy(pages[pi]))
    return pages


def suites(store: Path, pid: str, rid: str, log=lambda t: None, render=None, n: int = 4, ask=None) -> list[dict]:
    """Other designs for this whole deck, drawn on its own pages and checked. The words are not touched. A model, when there is
    one, designs some of them for the request; the rest are dealt."""
    from . import front as FR
    rd, r = _run(store, pid, rid)
    g = _read(rd / "pages.json")
    if not g or g.get("same") or g.get("own"):
        return []
    log("画几个整份的风格")
    b = r.get("brief") or {}
    want = f"{b.get('about') or ''} {b.get('request') or r['request']}"
    own = []
    if ask:
        try:
            own = SU.ask_for(ask, want, 2, g["lang"])
        except Exception as e:                              # the dealt ones are as good a start: a slow model costs nothing here
            log(f"模型没有给出风格，用现成的：{type(e).__name__}")
    fitted = _refit_pages(g["pages"], g)
    if fitted != g["pages"]:
        g["pages"] = fitted
        _write(rd / "pages.json", g)
    pages = [p for p in g["pages"] if p.get("blocks")]
    build = lambda st: pagewise.build_spec([{**p, "stage": None} for p in pages], g["plan"], g["lang"], st, g["seed"], g["source"])
    now = json.dumps(g["style"].get("suite") or {}, ensure_ascii=False)
    todo = [x for x in [*own, *SU.draw(n + 2, g["seed"] + 1, want, taste=FR.load_taste().get("suites"))] if json.dumps(x["style"]["suite"], ensure_ascii=False) != now]
    todo = [{**x, "style": SU.packed(x["style"], g["style"])} for x in todo]
    with render or contextlib.nullcontext():
        got = SU.offers(build, todo, n, log)
    out = []
    for i, x in enumerate(got, 1):
        for j, blob in enumerate(x["shots"], 1):
            (rd / f"s{i}-{j}.jpg").write_bytes(blob)
        out.append({k: x[k] for k in ("id", "zh", "en", "accent", "ground", "style")} | {"shots": len(x["shots"]), "by": x.get("by") or "seed"})
    f = rd / "run.json"
    q = _read(f)
    q["report"]["suites"] = out
    _write(f, q)
    return out


def _hands(store: Path, pid: str, g: dict, facts: list, lines: dict, wish: str, ask, only: list[int] | None, log, rounds: int = AG.ROUNDS) -> AG.Deck | None:
    """The harness on a deck of this project (studio/agent.py). None when it could not work; the caller then goes the old way and nothing is lost."""
    from . import front as FR
    d, db = _dir(store, "projects", pid), None
    if (d / "data.db").is_file():
        db = d / "data.db"
    find = FR._finder(d)

    def look_outside(q: str) -> list[dict]:              # only what the person typed may leave: a query with other words is refused
        mine = set(re.findall(r"[A-Za-z]{2,}|[\u3400-\u9fff]", wish.lower()))
        if odd := [w for w in re.findall(r"[A-Za-z]{2,}|[\u3400-\u9fff]", q.lower()) if w not in mine]:
            raise AG.ToolError(f"only words the person typed may go to the internet; these are not: {' '.join(odd[:6])}")
        return [{"text": f"{x['title']}: {x['about']}", "url": x["url"]} for x in look_up.search(q)]
    x = AG.Deck(copy.deepcopy(g["pages"]), g["plan"], g["lang"], copy.deepcopy(g["style"]), g["seed"], g["source"], copy.deepcopy(facts), lines, g["first"], db, look_outside if look_up.wants(wish) else None, lambda q, ratio: find(q, ratio))
    try:
        got = AG.work(x, wish, ask, only, rounds, log)
        x.say, x.tried = got["say"], list(got.get("tried") or [])
    except Exception as e:                                # a model that answers rubbish, a drawing that fails: the deck stays as it was
        log(f"这次没有改成：{type(e).__name__}: {str(e)[:100]}")
        return None
    return x


def restyle(store: Path, pid: str, cid: str | None, rid: str, i: int, log=lambda t: None, render=None) -> dict:
    """The whole deck in another design. Nothing is written again: every word and figure stays. The project keeps the design."""
    from . import front as FR
    rd, r = _run(store, pid, rid)
    g, had = _read(rd / "pages.json"), (r.get("report") or {}).get("suites") or []
    if g and not had:
        suites(store, pid, rid, log, render)
        rd, r = _run(store, pid, rid)
        g, had = _read(rd / "pages.json"), (r.get("report") or {}).get("suites") or []
    if not g or not 0 <= int(i) < len(had):
        raise Err("没有这个风格")
    x, t0 = had[int(i)], time.time()
    for p in g["pages"]:
        p.pop("stage", None)
    g["pages"] = _refit_pages(g["pages"], g)
    t = FR.load_taste()
    SU.learned(t.setdefault("suites", {}), x)
    FR.save_taste(t)
    held = SU.holds_geometry(g["style"])
    if not held:                                              # what fits a packed page is not a design for every deck
        change_project(store, pid, look=x["style"])
    return _tell(store, pid, cid, _again(store, pid, rid, g["pages"], g, r, f"整份换成「{x['zh']}」", [], t0, log, render, style=x["style"], tries=0, loud=not held), f"整份换成了「{x['zh']}」。字和数字没有变，这个项目以后的胶片也用它。")


def _better(store: Path, pid: str, rid: str, facts: list, lines: dict, ask, record: list, log, render) -> str:
    """The model looks at its own deck once: the pages that are measured as weak, three at most. The better deck replaces the draft."""
    rd, r = _run(store, pid, rid)
    g, t0 = _read(rd / "pages.json"), time.time()
    try:
        d = AG.Deck(g["pages"], g["plan"], g["lang"], g["style"], g["seed"], g["source"], [], {}, g["first"])
        rep = {n: TA.judge(s)["score"] - 40 * sum(x["severity"] == "fail" for x in s["issues"]) for n, s in d.measure().items()}
    except Exception:
        return rid
    weak = sorted((n for n, v in rep.items() if v < 75), key=rep.get)[:3]
    if not weak:
        return rid
    log("自己看一遍，改弱的页")
    x = _hands(store, pid, g, facts, lines, "Make these pages better: " + ", ".join(map(str, weak)) + ". Fix what is measured as wrong; the content stays.", ask, weak, log, 2)
    if not x or not x.steps:
        return rid
    new = _again(store, pid, rid, x.pages, g, r, "自己看过一遍", record, t0, log, render, style=x.style, tries=0)
    f = _dir(store, "projects", pid) / "runs" / new / "run.json"
    q = _read(f)
    _write(f, {**{k: v for k, v in q.items() if k != "parent"}, "seconds": (r.get("seconds") or 0) + (q.get("seconds") or 0), "report": {**q["report"], "own_steps": x.steps}})
    shutil.rmtree(rd, ignore_errors=True)
    return new


def keep_recipe(store: Path, pid: str, rid: str, name: str = "") -> dict:
    """This deck becomes a way of working: design, pages, and which paper feeds which page."""
    d = _dir(store, "projects", pid)
    rd, r = _run(store, pid, rid)
    g, p = _read(rd / "pages.json"), _read(d / "project.json")
    if not g or g.get("same") or not g["pages"]:
        raise Err("这份胶片是照样例或示例做的，它的样例就是做法")
    x = RC.learn(g["pages"], g["style"], RC.files_of(d, p), (_read(d / "facts.json", {}) or {}).get("items") or [], RC.lines_of(d, p), name or r.get("title") or "", g["lang"])
    if g.get("own"):                                        # a finished example: only when its pages say it all, so that a colleague can use it
        try:
            RC.share(x)
        except RC.RecipeError:
            raise Err("这份胶片是照样例或示例做的，它的样例就是做法") from None
    return RC.card(RC.save(store, x))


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
    _stamp(store, pid, nd.name, r.get("brief"), rid)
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
    ask_keep = _ask_keep(store, pid, visuals.label(was, g["lang"]), visuals.label(form, g["lang"]), what)
    return _tell(store, pid, cid, rebuild_same(store, pid, rid, r, g, what, t0, log, render), what + "。数字没有变。", ask_keep=ask_keep)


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
    out = _again(store, pid, rid, pages, g, r, what, [], t0, log, render, tries=0, only=[page])
    from ..learnkit import hook as LK
    LK.note_change(store, pages, p, "replace", parent=rid, child=out)
    ask_keep = _ask_keep(store, pid, visuals.label(visuals.form(old), g["lang"]), visuals.label(form, g["lang"]), what)
    return _tell(store, pid, cid, out, what + "。数字没有变。", ask_keep=ask_keep)


def pick(store: Path, pid: str, cid: str | None, rid: str, i: int, log=lambda t: None, render=None) -> dict:
    """The person kept one of the four looks. Remembered on this laptop only."""
    rd, r = _run(store, pid, rid)
    g = _read(rd / "pages.json")
    picks = (g.get("front") or {}).get("picks") or (r.get("report") or {}).get("picks") or []
    if not 0 <= int(i) < len(picks):
        raise Err("没有这个版式")
    from . import front as FR
    full = {**picks[int(i)]}
    spec = _read(rd / "spec.json")
    if spec and spec.get("slides") and int(i) < len(spec["slides"]):
        full["spec"] = {"meta": spec.get("meta") or {"title": "页"}, "style": spec.get("style") or {}, "slides": [spec["slides"][int(i)]]}
    FR.keep(full, 0)
    x = SU.of_page(full, g.get("seed") or 0)               # one page was liked: its colour and its depth become the design of the whole deck
    change_project(store, pid, look=x["style"])
    try:
        from deck_engine.memory import open as open_memory
        open_memory(store).accept(agent="deck", project=pid, note=f"kept look {full.get('zh') or full.get('id') or i}")
    except Exception:
        pass
    return _tell(store, pid, cid, rid, f"记下了「{full.get('zh') or full.get('id') or '这一页'}」。这个项目以后的胶片，整份都用这个风格。")


def look(store: Path, pid: str, cid: str | None, rid: str, log=lambda t: None, render=None) -> dict:
    """The same content with other visuals, arrangement and look. No model."""
    rd, r = _run(store, pid, rid)
    g, t0 = _read(rd / "pages.json"), time.time()
    if not g or g.get("same"):
        raise Err("照着样例做的文件，样子跟着样例走。可以点图形换画法，或者换一份样例")
    seed = g["seed"] + 1
    pages = g["pages"]
    for i, p in enumerate(pages):
        if g.get("own"):                                    # a finished example gives up its layouts; a page on a knowledge base design keeps it
            p.pop("own", None)
        if p.get("own"):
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
    was = g["style"].get("stage")
    new = next(x for x in SU.draw(4, seed, r.get("request") or "") if x["ground"] != was)
    ask_keep = _ask_keep(store, pid, str(was or "look"), str(new.get("ground") or "look"), "换个样子：字和数字不变，换图形和排版" if g["lang"] == "zh" else "another look: same words and figures, new visuals")
    return _tell(store, pid, cid, _again(store, pid, rid, pages, g, r, "换了一个样子", [], t0, log, render, seed, new["style"], True), "换了一个样子：内容和数字没有变，图形、排版和配色换了。", ask_keep=ask_keep)


def _open_ask(c: dict, rid: str) -> dict | None:
    """The question the desk asked about this file, when nothing was said by the desk after it."""
    last = next((m for m in reversed(c["messages"]) if m.get("role") == "desk"), {})
    return last.get("asked") if (last.get("asked") or {}).get("run") == rid else None


def _same_hands(store, pid, cid, rid, r, text, ask, record, t0, log, render, kept) -> dict | None:
    """A deck in the format of a sample: rows, cards, lanes and words are changed in the file itself. None: the person wants it written newly."""
    from .. import same_hand as SH
    rd, zh = _dir(store, "projects", pid) / "runs" / rid, (r.get("lang") or "zh") == "zh"
    was = _open_ask(_chat(store, pid, cid)[1], rid) if cid else None
    wish = f"{was['wish']}\nYou asked: {was['question']}\nThe person answers: {text}" if was else text
    papers = _read(_dir(store, "projects", pid) / "project.json").get("files")
    facts, lines = _facts(store, pid, log, record, skip=_leave(r.get("brief") or {"without": r.get("without")})[0]) if papers else ([], {})
    d = SH.Hand((rd / "out.pptx").read_bytes(), r.get("lang") or "zh", "\n".join([*(f["text"] for f in facts), *lines.values()]), wish)
    try:
        got = SH.work(d, wish, ask, facts, log)
    except Exception as e:                                  # a model that answers rubbish: the file stays, and that is said
        return _tell(store, pid, cid, rid, f"这次没有改成，文件还是原样：{str(e)[:120]}" if zh else f"Not changed, the file is as it was: {str(e)[:120]}", kept=list(kept))
    if got["again"]:
        return None
    if got["ask"]:
        return _say(store, pid, cid, role="desk", kind="text", text=got["ask"]["question"], choices=got["ask"]["choices"], kept=list(kept), asked={"run": rid, "wish": wish, "question": got["ask"]["question"]})
    no = "；".join(dict.fromkeys(got["tried"]))[:300]
    if not got["steps"]:
        return _tell(store, pid, cid, rid, (f"这个改动没有做成，文件还是原样：{no or got['say'] or '没有找到要改的地方'}" if zh else f"Not done, the file is as it was: {no or got['say'] or 'nothing to change was found'}"), kept=list(kept))
    nd = _new_run(store, pid)
    (nd / "out.pptx").write_bytes(d.blob)
    if (rd / "record.md").is_file():
        shutil.copyfile(rd / "record.md", nd / "record.md")
    for f in rd.glob("*.xlsx"):                             # the workbook that belongs to the deck stays beside it
        shutil.copyfile(f, nd / f.name)
    with render or contextlib.nullcontext():
        n = same._previews(nd, "pptx", d.blob)
    _write(nd / "run.json", {**{k: v for k, v in r.items() if k != "id"}, "at": time.time(), "parent": rid, "what": text[:80], "calls": len(record), "previews": n, "seconds": round(time.time() - t0), "hands": got["steps"]})
    _stamp(store, pid, nd.name, r.get("brief"), rid)
    say = got["say"].rstrip("。.") + ("。" if zh else ". ") if got["say"] else ""
    left = (f" 没做成：{no}" if zh else f" Not done: {no}") if no else ""
    out = _tell(store, pid, cid, nd.name, say + ("；" if zh else "; ").join(got["steps"])[:500] + left, kept=list(kept), ask_keep=_ask_keep(store, pid, "", "；".join(got["steps"])[:200], text))
    if cid:
        _learned(store, pid, cid, out["id"], [text])
    return out


def change(store: Path, pid: str, cid: str, rid: str, text: str, log=lambda t: None, kept=(), render=None, files=()) -> dict:
    """What the person says about a finished file."""
    rd, r = _run(store, pid, rid)
    g, t0, record = _read(rd / "pages.json"), time.time(), []
    g = None if g and g.get("same") else g
    if r.get("how") == "hand":
        from . import by_hand
        return by_hand.change(store, pid, cid, rid, r, text, log, kept, render, files, lambda: _same_hands(store, pid, cid, rid, r, text, _ask(record), record, t0, log, render, kept) if ready() else None)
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
        _stamp(store, pid, nd.name, r.get("brief"), rid)
        return _tell(store, pid, cid, nd.name, _done(_read(nd / "run.json")), kept=list(kept))
    if r["kind"] == "film":
        nd = _new_run(store, pid)
        try:
            x = lanes.change_film(nd, r, text, log)
        except Exception:
            shutil.rmtree(nd, ignore_errors=True)
            raise
        _keep(store, pid, "mp4", x["report"], {"title": x["title"], "make": "film", "kind": "film", "skill": "", "brief": r.get("brief"), "parent": rid, "what": text[:80]}, r["request"], [], t0, x["previews"], nd)
        _stamp(store, pid, nd.name, r.get("brief"), rid)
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
            from . import front as FR
            for n in nums:
                FR.touch(g, n, 1)
            return _tell(store, pid, cid, _again(store, pid, rid, left, g, r, f"删掉第 {'、'.join(map(str, nums))} 页", [], t0, log, render), f"删掉了第 {'、'.join(map(str, nums))} 页。")
    if not ready():
        raise Err("改内容要用模型。没有模型时可以点图形换样式，或说「删掉第 5 页」「换个样子」")
    ask = _ask(record)
    if not g and r["kind"] == "deck" and (rd / "out.pptx").is_file() and (done := _same_hands(store, pid, cid, rid, r, text, ask, record, t0, log, render, kept)):
        return done
    if not g:                                               # a document, a workbook, a deck in the format of a sample: written again with the wish
        b = r.get("brief") or {}
        b = {"make": r["kind"], "kind": r.get("skill", ""), "way": "same" if r.get("how") == "same" else "new", "sample": "", "sample_lib": r.get("sample_id") or "", "lang": r.get("lang") or b.get("lang") or "zh", "request": (b.get("request") or r["request"]), "title": r.get("title") or r["sample"], "pages": B.page_count(b.get("pages")), "said": b.get("said") or ""}
        wish = [*(r.get("wishes") or []), text]
        rid2 = _make(store, pid, b, (r.get("told") or "") + f"\n{CHANGED}\n" + "\n".join(f"- {w}" for w in wish), log, render)
        f = _dir(store, "projects", pid) / "runs" / rid2 / "run.json"
        _write(f, {**_read(f), "parent": rid, "wishes": wish, "what": text[:80], "request": b["request"], "brief": r.get("brief"), "told": r.get("told", "")})
        _stamp(store, pid, rid2, b)
        return _tell(store, pid, cid, rid2, "按你说的重新做了一版。", kept=list(kept))
    pages, d = g["pages"], _dir(store, "projects", pid)
    K = _how_more(store, pid, rd, r, text, g["lang"])
    try:
        facts, lines = _facts(store, pid, log, record, skip=_leave(r.get("brief") or {"without": r.get("without")})[0])
    except Err:
        if not K:
            raise
        facts, lines = [], {}
    facts = facts + (K["facts"] if K else [])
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
    before = " | ".join(f"{n}:{pages[n - first].get('title') or ''}" for n in todo)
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
        after = " | ".join(f"{i}:{p.get('title') or ''}" for i, p in enumerate(pages[n - first:n - first + 2], n))
    elif do == "add":
        base = {"title": "", "subtitle": "", "message": "", "blocks": [{"type": "text", "text": "new page"}], "takeaway": "", "notes": "", "chapter": pages[todo[0] - first].get("chapter", ""), "k": pages[todo[0] - first]["k"] + 1, "facts": []}
        new, off = pagewise.rewrite(base, f"Write a new page that follows \"{pages[todo[0] - first]['title']}\". {text}", ask, g["lang"], facts, lines, pics)
        pages.insert(todo[0] - first + 1, new)
        todo = [todo[0] + 1]
        after = f"{todo[0]}:{new.get('title') or ''}"
    elif (d2 := _hands(store, pid, g, facts, lines, text, ask, todo, log)) and d2.steps:      # the harness: tools first, each step measured
        r["report"]["dropped"] = []
        before = " | ".join(f"{n}:{pages[n - first].get('title') or ''}" for n in todo)
        nr = _again(store, pid, rid, d2.pages, g, r, text[:80], record, t0, log, render, style=d2.style, tries=0)
        if d2.style != g["style"]:
            change_project(store, pid, look=d2.style)
        told = "；".join(dict.fromkeys(d2.steps)) if g["lang"] == "zh" else "; ".join(dict.fromkeys(d2.steps))
        after = " | ".join(f"{n}:{d2.pages[n - first].get('title') or ''}" for n in todo if 0 <= n - first < len(d2.pages))
        ask_keep = _ask_keep(store, pid, before, after or told, text)
        out = _tell(store, pid, cid, nr, (d2.say.rstrip("。.") + "。" if d2.say else "") + told[:400], pages=todo, kept=list(kept), ask_keep=ask_keep)
        if cid:
            _learned(store, pid, cid, out["id"], [text])
        return out
    elif d2 is not None and d2.tried:                       # every tool was refused: say so and keep the page
        why = "；".join(dict.fromkeys(d2.tried))[:240]
        return _tell(store, pid, cid, rid, f"这个改动做不成：{why}。这一页没有改。", pages=todo, kept=list(kept))
    elif d2 is None:
        return _tell(store, pid, cid, rid, "这次没有改成，文件还是原样。" if g["lang"] == "zh" else "This change was not made. The file is as it was.", pages=todo, kept=list(kept))
    else:
        def one(n):
            return n, pagewise.rewrite(pages[n - first], text, ask, g["lang"], facts, lines, pics)
        before = " | ".join(f"{n}:{pages[n - first].get('title') or ''}" for n in todo)
        for n, (new, o) in deck_like.together(one, todo):
            new.pop("std", None)                            # it holds the words from before
            if new.get("own") and [b["type"] for b in new["blocks"]] != [b["type"] for b in pages[n - first]["blocks"]]:
                for k in ("own", "std", "ref"):             # other blocks do not stand on the design it had
                    new.pop(k, None)
            pages[n - first] = new
            off += o
        after = " | ".join(f"{n}:{pages[n - first].get('title') or ''}" for n in todo)
    r["report"]["dropped"] = off[:20]
    nr = _again(store, pid, rid, pages, g, r, text[:80], record, t0, log, render)
    ask_keep = _ask_keep(store, pid, before, after, text)
    out = _tell(store, pid, cid, nr, (say.rstrip("。.") + "。" if say else f"改好了第 {'、'.join(map(str, todo))} 页。"), pages=todo, kept=list(kept), ask_keep=ask_keep)
    if cid:
        _learned(store, pid, cid, out["id"], [text])
    return out


def _how_more(store: Path, pid: str, rd: Path, r: dict, text: str, lang: str) -> dict | None:
    """What this deck has from the knowledge shelf, and what the new wish speaks of on top. Kept beside the deck, so the numbers of the facts stay."""
    K, p = KU.of_run(rd), _read(_dir(store, "projects", pid) / "project.json")
    try:
        new = KU.pick(store, p, text, lang, skip=_how_out(r.get("brief") or r))
    except Exception:
        new = None
    if not new:
        return K
    if not K:
        KU.save(rd, new)
        return new
    have = {f["text"] for f in K["facts"]}
    more = [f for f in new["facts"] if f["text"] not in have]
    if more:
        n = max(int(f["id"][1:]) for f in K["facts"])
        K["facts"] += [{**f, "id": f"K{n + i}"} for i, f in enumerate(more, 1)]
        K["all"] = K.get("all", K["used"]) + [u for u in new["used"] if u["id"] not in {x["id"] for x in K.get("all", K["used"])}]
        KU.save(rd, K)
    return K


def _ask_keep(store: Path, pid: str, before: str, after: str, rule: str) -> dict | None:
    """Store the correction. The chat then asks: only this time, or always? Default is only this time."""
    d = _dir(store, "projects", pid)
    got = M.correct(store, d, before=before, after=after, rule=rule, where="change")
    if not got:
        return None
    return {"id": got["id"], "rule": got["rule"], "before": got["before"], "after": got["after"],
            "keep": got["keep"], "answered": not got.get("ask"), "for": got.get("for") or "project"}


def without(store: Path, pid: str, cid: str | None, rid: str, kind: str, iid: str, log=lambda t: None, render=None) -> dict:
    """Leave one used memory, paper or sample out, and make the file again."""
    rd, r = _run(store, pid, rid)
    had = {(x.get("kind"), x.get("id")) for x in r.get("used") or []}
    if (kind, iid) not in had:
        raise Err("没有这一条可用的记忆、资料或样例")
    b = {**(r.get("brief") or {}), "without": [*(r.get("without") or []), {"kind": kind, "id": iid}]}
    if kind == "sample":
        b["way"], b["sample"] = "new", ""
        if b.get("sample_lib") == iid:
            b["sample_lib"] = ""
    if kind in ("file", "sample") and not same._papers(_held(store, pid, b)) and (b.get("make") or r.get("kind")) not in ("poster", "film"):
        raise Err("去掉这份之后就没有资料了。先放一份别的资料，再去掉这一份")
    told = r.get("told") or ""
    rid2 = _make(store, pid, b, told, log, render)
    f = _dir(store, "projects", pid) / "runs" / rid2 / "run.json"
    _write(f, {**_read(f), "parent": rid, "what": "去掉一条再做", "brief": b, "told": told})
    _stamp(store, pid, rid2, b)
    return _tell(store, pid, cid, rid2, "去掉这一条后重新做了一版。")


def answer_without(store: Path, pid: str, cid: str, mid: str, kind: str, iid: str, log=lambda t: None) -> dict:
    """Leave one used memory, paper or sample out, and answer the same question again."""
    _, c = _chat(store, pid, cid)
    m = next((x for x in c["messages"] if x["id"] == mid), None)
    if not m or not m.get("ask"):
        raise Err("没有这一条可用的记忆、资料或样例")
    had = {(x.get("kind"), x.get("id")) for x in m.get("used") or []}
    if (kind, iid) not in had:
        raise Err("没有这一条可用的记忆、资料或样例")
    return answer(store, pid, cid, m["ask"], log, [*(m.get("without") or []), {"kind": kind, "id": iid}])
