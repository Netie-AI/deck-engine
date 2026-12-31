"""/api/work/...: the one page of the studio. Uploads, pictures and downloads of a project stay under /api/same/... ."""
from __future__ import annotations

import json
import re
import secrets
import time
import traceback
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import connectors, crunch, deck_like, model, pace, provider, same, sheet_like, spend
from .. import recipe as RC
from ... import engine
from . import desk, guide, hand
from . import memory as M

JOBS: dict[str, dict] = {}
DEMOS = Path(__file__).resolve().parent / "demos"
PLAY = Path(__file__).resolve().parent / "playbook"
ROOT = Path(__file__).resolve().parents[3]      # the repo, or the folder the exe unpacks into: examples/ stands in both
IN_ENGLISH = {"j-erp": "One line to a whole ERP", "a-analysis": "Timesheet to a report deck", "b-training": "Process rules to a training deck", "c-review": "Project papers to a review deck", "d-probation": "Weekly reports to a probation defence", "e-same": "Same format as a sample", "f-minutes": "Recording text to minutes",
              "h-poster": "A line to a poster", "j-film": "Three lines to a film", "i-book": "A list of hours to a workbook and dashboard"}


class Name(BaseModel):
    name: str = Field("", max_length=80)
    about: str = Field("", max_length=600)
    loose: bool = False


class Say(BaseModel):
    text: str = Field("", max_length=6000)
    files: list[str] = Field(default_factory=list, max_length=60)
    kind: str = Field("", max_length=80)


class Go(BaseModel):
    message: str = Field(max_length=12)
    change: dict = Field(default_factory=dict)


class Swap(BaseModel):
    page: int
    block: int | str
    form: str = Field(max_length=20)
    chat: str = Field("", max_length=12)


class Choose(BaseModel):
    i: int = 0
    chat: str = Field("", max_length=12)


class Leave(BaseModel):
    kind: str = Field(max_length=10)
    id: str = Field(max_length=40)
    chat: str = Field("", max_length=12)


class Named(BaseModel):
    name: str = Field("", max_length=24)


class Hand(BaseModel):
    page: int = 0
    do: str = Field("", max_length=10)
    to: int = 0
    sets: list[dict] = Field(default_factory=list, max_length=400)
    rows: list[dict] = Field(default_factory=list, max_length=60)
    pages: list[int] = Field(default_factory=list, max_length=80)
    chat: str = Field("", max_length=12)


class Note(BaseModel):
    text: str = Field(max_length=300)
    kind: str = Field("fact", max_length=10)
    project: str = Field("", max_length=12)


class Keep(BaseModel):
    keep: str = Field("once", max_length=10)
    project: str = Field("", max_length=12)
    chat: str = Field("", max_length=12)
    message: str = Field("", max_length=12)


class Step(BaseModel):
    done: str = Field("", max_length=12)
    later: str = Field("", max_length=12)
    off: bool = False
    at: str | None = Field(None, max_length=16)


class Take(BaseModel):
    token: str = Field(max_length=80)


def title(store: Path, j: dict) -> str:
    return (same._read(store / "same" / "projects" / j["project"] / "chats" / f"{j['chat']}.json") or {}).get("title") or ""


def build(store, pool, render) -> APIRouter:
    r = APIRouter()
    errors = (same.SameError, deck_like.DeckLikeError, sheet_like.SheetLikeError, crunch.CrunchError, engine.SpecError, ValueError)

    def run(fn, *a, **k):
        try:
            return fn(store(), *a, **k)
        except FileNotFoundError:
            raise HTTPException(404, {"error": "找不到了，可能已经删掉"}) from None
        except errors as e:
            raise HTTPException(422, {"error": str(e)}) from None

    def pdir(pid: str):
        return run(lambda s: same._dir(s, "projects", pid))

    def job(chat: str, fn, pid: str, *a, does: str = "", again: dict | None = None, **k) -> dict:
        """One job per talk at a time; the page asks for its state, also after a reload. again: how to do it once more; the talk offers
        that when it stopped because no model answered."""
        if any(j["chat"] == chat and j["state"] == "running" for j in JOBS.values() if chat):
            raise HTTPException(409, {"error": "上一件事还在做，等它做完再说"})
        jid = secrets.token_hex(6)
        JOBS[jid] = {"id": jid, "chat": chat, "project": pid, "state": "running", "say": "", "does": does or fn.__name__, "at": time.time()}
        for old in sorted((j for j in JOBS.values() if j["state"] != "running"), key=lambda j: j["at"])[:-60]:
            JOBS.pop(old["id"], None)

        def work():
            j = JOBS[jid]
            try:
                j["result"] = fn(store(), pid, *a, log=lambda m: j.update(say=str(m)), **k)
                j["state"] = "done"
            except (provider.NobodyAnswers, provider.NotUsable, model.ModelError) as e:
                j.update(state="failed", error=provider.words(e))
                _fail_chat(pid, chat, provider.words(e), **({"again": again} if again and (provider.nobody(e) or isinstance(e, provider.NotUsable)) else {}))
            except errors as e:
                many = getattr(e, "errors", [])                       # a list of ours; a method of pydantic's error
                err = "；".join(many[:3] if isinstance(many, list) else []) or str(e)
                j.update(state="failed", error=err)
                _fail_chat(pid, chat, err)
            except Exception as e:
                traceback.print_exc()
                err = f"没有做成：{type(e).__name__}: {str(e)[:200]}"
                j.update(state="failed", error=err)
                _fail_chat(pid, chat, err)

        def _fail_chat(pid: str, chat: str, err: str, **more) -> None:
            if not chat:
                return
            try:
                desk._say(store(), pid, chat, role="desk", kind="text", text=err, **more)
            except Exception:
                traceback.print_exc()
        pool.submit(pace.heard(JOBS[jid], work))
        return {"job": jid}

    @r.get("/api/work")
    def home():
        return {**run(desk.home), "demos": demos()}

    @r.get("/api/work/jobs/{jid}")
    def job_state(jid: str):
        if jid not in JOBS:
            raise HTTPException(404, {"error": "这件事的记录不在了，请刷新"})
        return pace.add(JOBS[jid])

    # ---- projects and talks
    @r.post("/api/work/projects")
    def new(x: Name):
        return {"pid": run(desk.new_project, x.name.strip() or "新项目", x.about, x.loose)}

    @r.patch("/api/work/projects/{pid}")
    def patch(pid: str, x: Name):
        run(desk.change_project, pid, name=x.name.strip() or None, about=x.about.strip() or None)
        return run(desk.view, pid)

    @r.post("/api/work/chats")
    def chat(pid: str = ""):
        return run(desk.new_chat, pid or None)

    @r.get("/api/work/projects/{pid}")
    def see(pid: str):
        return run(desk.view, pid)

    @r.get("/api/work/projects/{pid}/chats/{cid}")
    def see_chat(pid: str, cid: str):
        v = run(desk.view, pid, cid)
        spend.onto(v["runs"])
        v["busy"] = next((pace.add(j) for j in list(JOBS.values()) if j["chat"] == cid and j["state"] == "running"), None)
        return v

    @r.patch("/api/work/projects/{pid}/chats/{cid}")
    def name_chat(pid: str, cid: str, x: Name):
        run(desk.rename_chat, pid, cid, x.name)
        return {"ok": True}

    @r.delete("/api/work/projects/{pid}/chats/{cid}")
    def drop_chat(pid: str, cid: str):
        run(desk.drop_chat, pid, cid)
        return {"ok": True}

    @r.post("/api/work/projects/{pid}/move")
    def move(pid: str, into: str = "", name: str = ""):
        into = into or run(desk.new_project, name.strip()[:80] or "新项目")
        return {"pid": run(desk.move, pid, into)}

    @r.post("/api/work/projects/{pid}/files/{fid}/role/{what}")
    def role(pid: str, fid: str, what: str):
        run(desk.role, pid, fid, what)
        return {"ok": True}

    @r.post("/api/work/projects/{pid}/take")
    def take(pid: str, x: Take):
        """What a connector fetched becomes a paper of the project."""
        name, blob = run(connectors.taken, x.token)
        t = store() / "same" / "incoming"
        t.mkdir(parents=True, exist_ok=True)
        f = t / secrets.token_hex(8)
        f.write_bytes(blob)
        try:
            return run(same.add_file, pid, re.sub(r"[\\/\x00-\x1f]+", "_", name)[-160:], f)
        finally:
            f.unlink(missing_ok=True)

    # ---- talking and making
    @r.post("/api/work/projects/{pid}/chats/{cid}/say")
    def say(pid: str, cid: str, x: Say):
        pdir(pid)
        if not x.text.strip() and not x.files:
            raise HTTPException(422, {"error": "写一句要做什么，或者放一份资料"})
        return job(cid, desk.send, pid, cid, x.text.strip(), x.files, render=render, kind=x.kind, again={"do": "say", "text": x.text.strip(), "files": x.files, "kind": x.kind})

    @r.post("/api/work/projects/{pid}/chats/{cid}/go")
    def go(pid: str, cid: str, x: Go):
        pdir(pid)
        plan = next((m for m in run(desk.view, pid, cid)["chat"]["messages"] if m["id"] == x.message), {})
        make = str(x.change.get("make") or (plan.get("brief") or {}).get("make") or "")
        return job(cid, desk.go, pid, cid, x.message, x.change, does="make " + make, render=render, again={"do": "go", "message": x.message, "change": x.change})

    @r.post("/api/work/projects/{pid}/chats/{cid}/hand/{eid}")
    def by_hand(pid: str, cid: str, eid: str):
        """The file he changed in the editor becomes the newest version of the result it came from."""
        from .by_hand import put_back
        pdir(pid)
        return job(cid, put_back, pid, cid, eid, render=render, does="hand")

    @r.post("/api/work/projects/{pid}/chats/{cid}/messages/{mid}/again")
    def once_more(pid: str, cid: str, mid: str):
        """"Try again" under a message that said no model answered: the same step, and that message is gone."""
        pdir(pid)
        if any(j["chat"] == cid and j["state"] == "running" for j in list(JOBS.values())):
            raise HTTPException(409, {"error": "上一件事还在做，等它做完再说"})
        a = run(desk.take_back, pid, cid, mid)
        return go(pid, cid, Go(message=a["message"], change=a["change"])) if a["do"] == "go" else say(pid, cid, Say(text=a["text"], files=a["files"], kind=a["kind"]))

    @r.get("/api/work/projects/{pid}/runs/{rid}/parts")
    def parts(pid: str, rid: str):
        return run(desk.parts, pid, rid)

    @r.get("/api/work/projects/{pid}/runs/{rid}/swap/{page}/{block}/{form}.jpg")
    def swap_pic(pid: str, rid: str, page: int, block: str, form: str):
        try:
            return Response(run(desk.preview, pid, rid, page, block, form, render), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
        except (IndexError, KeyError, TypeError, StopIteration):
            raise HTTPException(404, {"error": "没有这个图形"}) from None

    @r.post("/api/work/projects/{pid}/runs/{rid}/swap")
    def swap(pid: str, rid: str, x: Swap):
        pdir(pid)
        return job(x.chat, desk.swap, pid, x.chat or None, rid, x.page, str(x.block), x.form, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/look")
    def look(pid: str, rid: str, chat: str = ""):
        pdir(pid)
        return job(chat, desk.look, pid, chat or None, rid, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/pick")
    def pick(pid: str, rid: str, x: Choose):
        pdir(pid)
        return job(x.chat, desk.pick, pid, x.chat or None, rid, x.i, render=render)

    # ---- the design of the whole deck, and the deck as a way of working
    @r.post("/api/work/projects/{pid}/runs/{rid}/suites")
    def more_suites(pid: str, rid: str, chat: str = ""):
        pdir(pid)
        return job(chat, lambda s, **k: {"run": rid, "suites": desk.suites(s, pid, rid, **k)}, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/restyle")
    def restyle(pid: str, rid: str, x: Choose):
        pdir(pid)
        return job(x.chat, desk.restyle, pid, x.chat or None, rid, x.i, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/recipe")
    def keep_recipe(pid: str, rid: str, x: Named):
        pdir(pid)
        return run(desk.keep_recipe, pid, rid, x.name.strip())

    @r.get("/api/work/recipes")
    def recipes():
        return [RC.card(q) for q in RC.every(store())]

    @r.get("/api/work/recipes/{i}/file")
    def recipe_file(i: str):
        q = run(RC.load, i)
        return Response(run(lambda s: RC.share(q)), media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(q['zh'])}.recipe.zip"})

    @r.post("/api/work/recipes")
    async def recipe_in(request: Request):
        blob = await request.body()
        if len(blob) > RC.MOST:
            raise HTTPException(413, {"error": "这个文件太大，不是做法"})
        return RC.card(run(RC.install, blob))

    @r.delete("/api/work/recipes/{i}")
    def recipe_out(i: str):
        run(RC.load, i)
        (RC.home(store()) / f"{i}.json").unlink(missing_ok=True)
        return {"ok": True}

    # ---- by hand, page by page
    @r.get("/api/work/projects/{pid}/runs/{rid}/fields/{page}")
    def fields(pid: str, rid: str, page: int):
        return run(hand.fields, pid, rid, page)

    @r.post("/api/work/projects/{pid}/runs/{rid}/edit")
    def edit(pid: str, rid: str, x: Hand):
        pdir(pid)
        try:
            sets, rows = [{"at": list(s["at"]), "v": s["v"]} for s in x.sets], [{"at": list(s["at"]), "i": int(s["i"]), "do": str(s["do"])} for s in x.rows]
        except (KeyError, TypeError, ValueError):
            raise HTTPException(422, {"error": "改动的格式不对"}) from None
        return job(x.chat, hand.edit, pid, x.chat or None, rid, x.page, sets, rows, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/page")
    def page(pid: str, rid: str, x: Hand):
        pdir(pid)
        if x.do == "layout":
            return job(x.chat, hand.relayout, pid, x.chat or None, rid, x.page, render=render)
        return job(x.chat, hand.arrange, pid, x.chat or None, rid, x.page, x.do, x.to, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/design")
    def design(pid: str, rid: str, x: Hand):
        pdir(pid)
        return job(x.chat, hand.redesign, pid, x.chat or None, rid, x.pages or None, render=render)

    @r.post("/api/work/projects/{pid}/runs/{rid}/undo")
    def undo(pid: str, rid: str, chat: str = ""):
        pdir(pid)
        return run(hand.undo, pid, chat or None, rid)

    @r.post("/api/work/projects/{pid}/runs/{rid}/without")
    def leave_run(pid: str, rid: str, x: Leave):
        pdir(pid)
        return job(x.chat, desk.without, pid, x.chat or None, rid, x.kind, x.id, render=render)

    @r.post("/api/work/projects/{pid}/chats/{cid}/messages/{mid}/without")
    def leave_answer(pid: str, cid: str, mid: str, x: Leave):
        pdir(pid)
        return job(cid, desk.answer_without, pid, cid, mid, x.kind, x.id)

    # ---- memory
    def shelf(project: str):
        return pdir(project) if project else None

    @r.get("/api/work/memory")
    def memory(project: str = ""):
        return {"me": M.read(store()), "project": M.read(store(), shelf(project)) if project else [], "kinds": M.KINDS}

    @r.post("/api/work/memory")
    def remember(x: Note):
        got = M.add(store(), shelf(x.project), x.kind, x.text)
        if not got:
            raise HTTPException(422, {"error": "这句不能记：已经有了、太短，或者像密码、密钥、证件号"})
        return got

    @r.post("/api/work/memory/{i}/keep")
    def keep_line(i: str, x: Keep):
        got = M.keep(store(), shelf(x.project), i, x.keep)
        if not got:
            raise HTTPException(404, {"error": "这一条已经不在了"})
        if x.project and x.chat and x.message:
            try:
                desk._edit(store(), x.project, x.chat, x.message, ask_keep={"id": i, "keep": got["keep"], "answered": True, "rule": got.get("rule") or got["text"]})
            except Exception:
                pass
        return got

    @r.patch("/api/work/memory/{i}")
    def rethink(i: str, x: Note):
        got = run(M.change, shelf(x.project), i, x.text)
        if not got:
            raise HTTPException(404, {"error": "这一条已经不在了"})
        return got

    @r.delete("/api/work/memory/{i}")
    def forget(i: str, project: str = ""):
        return {"ok": M.drop(store(), shelf(project), i)}

    # ---- first steps: which levels are done (ids and dates only)
    @r.get("/api/work/guide")
    def guide_state():
        return run(guide.state)

    @r.post("/api/work/guide")
    def guide_mark(x: Step):
        return run(guide.mark, x.done, x.later, x.off, x.at)

    # ---- examples to try: invented papers and the words to type
    def demos() -> list[dict]:
        out = []
        for d in sorted(DEMOS.glob("*/demo.json")):
            x = json.loads(d.read_text("utf-8"))
            lang = x.get("lang") or "zh"
            out.append({"id": d.parent.name, **{k: x.get(k) for k in ("title", "say", "make", "about", "answers", "then", "project")}, "lang": lang,
                        "title_en": x.get("title_en") or IN_ENGLISH.get(d.parent.name) or x["title"], "say_en": x.get("say_en") or x["say"], "about_en": x.get("about_en") or x.get("about") or "",
                        "title_zh": x.get("title_zh") or x["title"], "say_zh": x.get("say_zh") or x["say"], "about_zh": x.get("about_zh") or x.get("about") or "",
                        "files": [f.name for f in sorted((d.parent / "files").glob("*"))], "finished": (d.parent / "golden.json").is_file()})
        return out

    @r.post("/api/work/demos/{did}")
    def demo(did: str):
        """A talk with the example's papers in it; the words are put into the box, the person sends them."""
        d = DEMOS / did
        if not re.fullmatch(r"[a-z0-9-]{1,40}", did) or not (d / "demo.json").is_file():
            raise HTTPException(404, {"error": "没有这个示例"})
        x = json.loads((d / "demo.json").read_text("utf-8"))
        c = run(desk.new_chat, None)
        t, ids = store() / "same" / "incoming", []
        t.mkdir(parents=True, exist_ok=True)
        import shutil
        for f in sorted((d / "files").glob("*")):
            q = t / secrets.token_hex(8)
            shutil.copyfile(f, q)
            try:
                ids += [a["id"] for a in run(same.add_file, c["pid"], f.name, q)["added"]]
            finally:
                q.unlink(missing_ok=True)
        return {**c, "say": x["say"], "say_en": x.get("say_en") or x["say"], "say_zh": x.get("say_zh") or x["say"], "files": ids}

    # ---- the playbook: every case with its words, papers and finished file (playbook/cases.json is the one source)
    def cases() -> dict:
        return json.loads((PLAY / "cases.json").read_text("utf-8"))

    @r.get("/api/work/playbook")
    def playbook():
        from . import playbook as PB
        got, own = cases(), {d["id"]: d for d in demos()}
        for c in got["cases"]:
            d = own.get(c["do"].get("demo") or "")
            c["files"] = d["files"] if d else [f.name for f in PB.papers(c)]
            c["finished"] = bool(d and d["finished"] or c["do"].get("spec"))
        return {**got, "guide": (PLAY / "guide.pdf").is_file()}

    @r.post("/api/work/playbook/{cid}/finished")
    def play_finished(cid: str):
        c = next((c for c in cases()["cases"] if c["id"] == cid), None)
        if c and c["do"].get("demo"):
            return demo_finished(c["do"]["demo"])
        if not c or not c["do"].get("spec"):
            raise HTTPException(404, {"error": "这个例子没有成品"})
        f = ROOT / c["do"]["spec"]
        t = run(desk.new_chat, None)
        return {**t, **job(t["cid"], desk.finished, t["pid"], t["cid"], json.loads(f.read_text("utf-8")), f.parent, c["zh"]["title"], render=render)}

    @r.get("/api/work/playbook/{name}")
    def play_file(name: str):
        if name == "pack.zip":
            from . import playbook as PB
            return Response(PB.pack(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="Playbook-Pack.zip"'})
        own = next((p for p in (PLAY / "files").glob("*/*") if p.name == name), None)
        if own:
            return FileResponse(own, filename=own.name)
        f = PLAY / name if name == "guide.pdf" else PLAY / "pics" / Path(name).name
        if not f.is_file():
            raise HTTPException(404, {"error": "没有这个文件"})
        return FileResponse(f)

    @r.post("/api/work/demos/{did}/finished")
    def demo_finished(did: str):
        """The same talk with the finished file in it, drawn from the example's own pages: nothing is asked of a model."""
        f = DEMOS / did / "golden.json"
        if not re.fullmatch(r"[a-z0-9-]{1,40}", did) or not f.is_file():
            raise HTTPException(404, {"error": "这个示例没有成品"})
        c = demo(did)
        return {**c, **job(c["cid"], desk.finished, c["pid"], c["cid"], json.loads(f.read_text("utf-8")), f.parent, c["say"], render=render)}

    @r.get("/api/work/demos/{did}/{name}")
    def demo_file(did: str, name: str):
        f = DEMOS / did / "files" / Path(name).name
        if not re.fullmatch(r"[a-z0-9-]{1,40}", did) or not f.is_file():
            raise HTTPException(404, {"error": "没有这个文件"})
        return FileResponse(f, filename=f.name)

    try:
        from ..learnkit.router import mount as learnkit_mount
        learnkit_mount(r, store, run)
    except Exception as e:          # a learnkit import must not take down Deck Studio
        print(f"learnkit skipped: {type(e).__name__}: {e}")
    return r
