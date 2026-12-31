"""/knowledge/ and /api/knowledge/...: the shelf "Knowledge" (docs/KNOWLEDGE.md)."""
from __future__ import annotations

import re
import secrets
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from .. import pace
from . import ask as A
from . import find, shelf, share

JOBS: dict[str, dict] = {}
ONE = threading.Lock()                  # sources are read one after the other
EVERY = 60                              # seconds between two looks at the watched folders
EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "process-book" / "bluebay-process-book.html"
_LOOP: set[str] = set()


class Folder(BaseModel):
    path: str = Field(min_length=1, max_length=600)
    watch: bool = True


class Change(BaseModel):
    live: bool | None = None
    watch: bool | None = None


class Mark(BaseModel):
    what: str = Field(max_length=200)
    to: str = Field(max_length=8)


class Answer(BaseModel):
    key: str = Field(max_length=300)
    a: str = Field(max_length=200)


class Question(BaseModel):
    q: str = Field(min_length=1, max_length=600)


class Out(BaseModel):
    name: str = Field("", max_length=60)
    token: str = Field("", max_length=40)


class Switch(BaseModel):
    on: bool


def asker():
    """The model, when company text may go to it (intake.reach: the Ascend plaza), else None."""
    from ..project_space import asker as f
    return f()


def start(store: Path, does: str, label: str, fn) -> dict:
    """A piece of reading in the background, with its progress (pace.py). Its own thread: 3,000 pages must not hold up a deck."""
    jid = secrets.token_hex(6)
    JOBS[jid] = {"id": jid, "project": "", "state": "running", "say": "", "does": does, "label": label[:80], "at": time.time()}
    for old in sorted((j for j in JOBS.values() if j["state"] != "running"), key=lambda j: j["at"])[:-40]:
        JOBS.pop(old["id"], None)

    def work():
        j = JOBS[jid]
        try:
            with ONE:
                j["result"] = fn(lambda t: j.update(say=str(t)))
            j["state"] = "done"
        except (shelf.ShelfError, share.ShareError) as e:
            j.update(state="failed", error=str(e))
        except FileNotFoundError:
            j.update(state="failed", error="找不到了，可能已经删掉 | not found, it may have been deleted")
        except Exception as e:
            traceback.print_exc()
            j.update(state="failed", error=f"没有读成：{type(e).__name__} | could not be read: {type(e).__name__}")
    threading.Thread(target=pace.heard(JOBS[jid], work), daemon=True).start()
    return {"job": jid}


def look(store: Path) -> list[dict]:
    """Reads the watched folders where something changed."""
    out = []
    if any(j["state"] == "running" for j in JOBS.values()):
        return out
    for sid in shelf.due(store):
        out.append(start(store, "watch", "", lambda log, sid=sid: shelf.sync(store, sid, log, asker())))
    return out


def loop(store) -> None:
    """One quiet thread for each store: looks once a minute, and only when there is a shelf."""
    root = str(store())
    if root in _LOOP:
        return
    _LOOP.add(root)

    def run():
        while True:
            time.sleep(EVERY)
            try:
                look(Path(root))
            except Exception as e:
                print(f"knowledge folders: {type(e).__name__}")
    threading.Thread(target=run, daemon=True, name="knowledge-folders").start()


def build(store, static: Path) -> APIRouter:
    r = APIRouter()
    if shelf.there(store()):                # folders somebody watches are looked at from the start, also when nobody opens the page
        loop(store)

    def do(fn, *a, **k):
        try:
            return fn(store(), *a, **k)
        except FileNotFoundError:
            raise HTTPException(404, {"error": "找不到了，可能已经删掉 | not found, it may have been deleted"}) from None
        except (shelf.ShelfError, share.ShareError) as e:
            raise HTTPException(422, {"error": str(e)}) from None

    def lang(q: str = "") -> str:
        return "en" if q == "en" else "zh"

    @r.get("/knowledge", include_in_schema=False)
    @r.get("/knowledge/", include_in_schema=False)
    def page():
        return HTMLResponse((static / "knowledge.html").read_text("utf-8"), headers={"Cache-Control": "no-store"})

    @r.get("/api/knowledge")
    def home(lg: str = ""):
        from ..cases import ai
        s = store()
        loop(store)
        v = shelf.view(s)
        g = lang(lg)
        ok, why = ai.ready()
        return {"sources": shelf.sources(s), "ai": ok, "asks": v["asks"], "more_asks": v.get("more_asks", 0),
                "processes": [{"key": p["key"], "name": A._n(p, g), "other": [n for n in p["names"] if n != A._n(p, g)][:2], "say": p["say"], "steps": len(p["steps"]), "next": p["next"], "codes": p["codes"][:2]} for p in v["processes"]],
                "roles": [{"key": x["key"], "name": A._n(x, g), "say": x["say"], "does": len(x["does"]), "gives": len(x["gives"])} for x in v["roles"] if x["does"] or x["gives"] or x["duty"]], "papers": len(v["papers"]),
                "jobs": [pace.add(j) for j in list(JOBS.values()) if j["state"] == "running"]}

    @r.get("/api/knowledge/search")
    def search(q: str = "", lg: str = ""):
        if not shelf.there(store()):
            return {"q": q, "processes": [], "roles": [], "papers": [], "steps": [], "places": []}
        v, g = shelf.view(store()), lang(lg)
        with shelf.db(store()) as con:
            got = find.search(con, v, q)
        got["places"] = [A._place(x, g) for x in got["places"]]
        for k in ("processes", "roles", "papers"):
            by = {x["key"]: x for x in v[k]}
            got[k] = [{**x, "name": A._n(by[x["key"]], g)} for x in got[k]]
        return got

    @r.post("/api/knowledge/ask")
    def ask(x: Question):
        return A.reply(store(), x.q.strip(), asker())

    @r.get("/api/knowledge/process/{key:path}")
    def process(key: str, lg: str = ""):
        v, g = shelf.view(store()), lang(lg)
        p = next((p for p in v["processes"] if p["key"] == key), None)
        if not p:
            raise HTTPException(404, {"error": "没有这个流程了 | this process is not here"})
        P, R, X = ({x["key"]: x for x in v[k]} for k in ("processes", "roles", "papers"))
        nm = lambda by, xs: [{"key": x["key"], "name": A._n(by[x["key"]], g) if x["key"] in by else x["name"]} for x in xs]        # noqa: E731
        near = lambda ks: [{"key": k, "name": A._n(P[k], g), "say": P[k]["say"]} for k in ks if k in P]                             # noqa: E731
        with shelf.db(store()) as con:
            m = shelf.marks(con)
        own = {A.part(u) for u in p["units"]}
        return {"key": key, "name": A._n(p, g), "other": [n for n in p["names"] if n != A._n(p, g)], "codes": p["codes"], "goal": p["goal"], "when": p["when"], "files": p["files"], "at": [A.cite(a, g) for a in p["at"][:6]],
                "mark": "share" if own and all(m.get(i) == "share" for i in own) else "me" if all(m.get(i, "me") == "me" for i in own) else "some",
                "steps": [{"n": s["n"], "name": A._n(s, g), "role": nm(R, s["role"]), "in": nm(X, s["in"]), "out": nm(X, s["out"]), "template": s["template"], "review": [x["name"] for x in s["review"]], "when": s["when"], "goal": s["goal"], "ask": nm(R, s["ask"]), "at": [A.cite(a, g) for a in [s["at"], *s["also"]][:4]]} for s in p["steps"]],
                "need": [{**y, "from": nm(R, X[y["key"]]["from"]), "template": X[y["key"]]["template"], "out_of": next(({"key": f["process"], "name": A._n(P[f["process"]], g), "step": f["step"]} for f in X[y["key"]]["from"] if f.get("process") in P and f["process"] != key), None), "at": A.cite(x["at"], g)} for x, y in zip(p["need"], nm(X, p["need"]))],
                "review": [{"name": x["name"], "at": A.cite(x["at"], g)} for x in p["review"]], "before": near(p["before"]), "next": near(p["next"])}

    @r.get("/api/knowledge/role/{key:path}")
    def role(key: str, lg: str = ""):
        v, g = shelf.view(store()), lang(lg)
        x = next((x for x in v["roles"] if x["key"] == key), None)
        if not x:
            raise HTTPException(404, {"error": "没有这个角色了 | this role is not here"})
        P, X = {p["key"]: p for p in v["processes"]}, {q["key"]: q for q in v["papers"]}
        return {"key": key, "name": A._n(x, g), "other": [n for n in x["names"] if n != A._n(x, g)], "duty": x["duty"], "at": A.cite(x["at"], g), "ask": [{"key": a["key"], "name": a["name"]} for a in x["ask"]],
                "does": [{"process": d["process"], "in": A._n(P[d["process"]], g), "step": d["step"], "name": A._n(P[d["process"]]["steps"][d["step"] - 1], g) if d["step"] else ""} for d in x["does"] if d["process"] in P],
                "gives": [{"key": k, "name": A._n(X[k], g), "used": [{"key": u["process"], "name": A._n(P[u["process"]], g)} for u in {u["process"]: u for u in X[k]["used"]}.values() if u["process"] in P]} for k in x["gives"] if k in X]}

    @r.get("/api/knowledge/at/{uid}")
    def at(uid: str, lg: str = ""):
        got, g = do(shelf.place, uid), lang(lg)
        return {**got, "loc": A.loc(got["loc"], g), "rows": [{"id": x["id"], "text": A.say(x["quote"], g), "loc": A.loc(x["loc"], g), "part": x["part"]} for x in got["rows"]]}

    @r.get("/api/knowledge/file/{did}")
    def file(did: str):
        """The original, always as a download: a page from outside is never opened on the address of the studio."""
        name, f = do(shelf.original_of, did)
        return FileResponse(f, media_type="application/octet-stream", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "X-Content-Type-Options": "nosniff"})

    # ---- putting in
    @r.post("/api/knowledge/files")
    async def upload(filename: str, request: Request):
        name = re.sub(r"[\\/\x00-\x1f]+", "_", filename)[-160:]
        t = shelf.home(store()) / "incoming"
        t.mkdir(parents=True, exist_ok=True)
        f, n = t / (secrets.token_hex(8) + Path(name).suffix.lower()[:8]), 0
        try:
            with f.open("wb") as o:
                async for b in request.stream():
                    n += len(b)
                    if n > shelf.MOST_FILE * 5:
                        raise HTTPException(422, {"error": "文件太大（最多 2 GB）。放在文件夹里，用“连接一个文件夹” | too large (2 GB at most), connect the folder instead"})
                    o.write(b)
        except BaseException:
            f.unlink(missing_ok=True)
            raise
        s = store()

        def work(log):
            try:
                return share.take(s, f) if share.is_pack(f) else shelf.add_file(s, name, f, "me", log, asker())
            finally:
                f.unlink(missing_ok=True)
        return start(s, "file", name, work)

    @r.post("/api/knowledge/folders")
    def folder(x: Folder):
        s = store()
        loop(store)
        return start(s, "folder", Path(x.path.strip().strip('"')).name, lambda log: shelf.add_folder(s, x.path.strip().strip('"'), x.watch, "me", log, asker()))

    @r.post("/api/knowledge/example")
    def example():
        s = store()
        if not EXAMPLE.is_file():
            raise HTTPException(404, {"error": "这个版本没有带示例 | this build has no example"})
        return start(s, "file", EXAMPLE.name, lambda log: shelf.add_file(s, "虚构示例：蓝湾港机流程手册.html", EXAMPLE, "me", log, None))

    @r.get("/api/knowledge/jobs/{jid}")
    def job(jid: str):
        if jid not in JOBS:
            raise HTTPException(404, {"error": "这件事的记录不在了，请刷新 | no such job, reload the page"})
        return pace.add(JOBS[jid])

    @r.get("/api/knowledge/sources/{sid}")
    def source(sid: str):
        return do(shelf.tree, sid)

    @r.post("/api/knowledge/sources/{sid}/read")
    def again(sid: str):
        s = store()
        return start(s, "folder", "", lambda log: shelf.sync(s, sid, log, asker()))

    @r.patch("/api/knowledge/sources/{sid}")
    def change(sid: str, x: Change):
        do(shelf.change, sid, live=x.live, watch=x.watch)
        loop(store)
        return {"ok": True}

    @r.delete("/api/knowledge/sources/{sid}")
    def gone(sid: str):
        with ONE:
            do(shelf.remove, sid)
        return {"ok": True}

    @r.post("/api/knowledge/mark")
    def mark(x: Mark):
        return {"parts": do(shelf.mark, x.what, x.to)}

    @r.post("/api/knowledge/answer")
    def answer(x: Answer):
        q = next((q for q in shelf.view(store())["asks"] if q["key"] == x.key), None)
        if not q or x.a not in {o["a"] for o in q["options"]}:
            raise HTTPException(422, {"error": "这个问题已经不在了，请刷新 | this question is gone, reload the page"})
        do(shelf.answer, x.key, x.a)
        v = shelf.view(store())
        return {"asks": v["asks"], "more_asks": v.get("more_asks", 0)}

    # ---- the edition for colleagues
    @r.get("/api/knowledge/share")
    def out_list(name: str = ""):
        return do(share.look, name)

    @r.post("/api/knowledge/share")
    def out(x: Out):
        name, blob = do(share.write, x.token, x.name)
        return Response(blob, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    # ---- the switch of a project
    @r.patch("/api/knowledge/projects/{pid}")
    def switch(pid: str, x: Switch):
        from ..work import desk
        do(lambda s: desk.change_project(s, pid, no_knowledge=not x.on))
        return {"on": x.on}
    return r
