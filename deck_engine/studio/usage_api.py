"""/api/usage/...: what the models used and the comparison of the keys, for the page /#/usage (static/usage.js). Logic: spend.py, compare.py."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import compare, provider, spend

SHELVES = {"doc": "docs", "app": "apps", "workbook": "workbooks", "deck": "projects", "cases": "cases/projects"}
MOST = 80


class Unit(BaseModel):
    units: float | None = None
    money: float | None = None
    name: str = Field("", max_length=12)


class Compare(BaseModel):
    demo: str = Field("", max_length=40)
    keys: list[str] = Field(default_factory=list, max_length=3)
    times: int = Field(1, ge=1, le=compare.MOST)
    all: bool = False
    lang: str = Field("zh", max_length=2)


def since(period: str, now: float | None = None) -> float:
    """Where today, this week (from Monday) or this month began on this computer's clock."""
    t = time.localtime(now)
    day = t.tm_mday - (t.tm_wday if period == "week" else 0)
    return time.mktime((t.tm_year, t.tm_mon, 1 if period == "month" else day, 0, 0, 0, 0, 0, -1))


def _json(f: Path) -> dict:
    try:
        v = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def named(store: Path, where: str, kind: str) -> dict:
    """{"title", "open"} of a piece of work, read now from where it lives: the ledger holds no titles."""
    a, _, b = where.partition("/")
    if not re.fullmatch(r"[\w-]{1,40}", a) or b and not re.fullmatch(r"[\w-]{1,40}", b):
        return {"title": "", "open": ""}
    if a == "compare":
        c = _json(compare.root(store) / b / "compare.json")
        return {"title": (c.get("demos") or [{}])[0].get("title", "") if c.get("kind") != "all" else "", "open": f"/#/usage/{b}" if c else ""}
    if b:
        f = store / "same" / "projects" / a / "chats" / f"{b}.json"
        return {"title": str(_json(f).get("title") or "")[:80], "open": f"/#/c/{a}/{b}" if f.is_file() else ""}
    eng = kind.split(" ")[0]
    if eng == "chat":                       # the papers of a project
        x = _json(store / "same" / "projects" / a / "project.json")
        return {"title": str(x.get("name") or "")[:80], "open": f"/#/p/{a}" if x else ""}
    if eng in SHELVES:
        x = _json(store / SHELVES[eng] / a / "project.json")
        return {"title": str(x.get("title") or x.get("name") or "")[:80], "open": ({"doc": "/doc/#/p/", "app": "/app/#/p/", "deck": "/deck/#/p/", "workbook": "/doc/workbook/#", "cases": "/cases/#p/"}[eng] + a) if x else ""}
    return {"title": "", "open": f"/media/#/i/{a}" if eng == "media" else ""}


def _piece(store: Path, where: str) -> str:
    """Papers put into a chat outside a project were read for that chat: one piece of work."""
    if "/" in where or not re.fullmatch(r"[0-9a-f]{12}", where):
        return where
    d = store / "same" / "projects" / where
    chats = sorted(f.stem for f in (d / "chats").glob("*.json")) if _json(d / "project.json").get("loose") else []
    return f"{where}/{chats[0]}" if len(chats) == 1 else where


def page(store: Path, period: str) -> dict:
    rows, lists = spend.lines(since(period)), spend.prices()
    works: dict[str, list[dict]] = {}
    at = {w: _piece(store, w) for w in {x.get("where") or "" for x in rows}}
    for x in rows:
        works.setdefault(at[x.get("where") or ""] or ("other" if x["job"] == "other" else x["job"]), []).append(x)
    work = sorted(({"id": k, "at": max(x["at"] for x in v), "kind": (v[-1].get("kind") or "").split(" ")[0], **named(store, k if v[-1].get("where") else "", v[-1].get("kind") or ""), **spend.total(v, lists)} for k, v in works.items()), key=lambda w: -w["at"])
    size = lambda w: -(w["in"] + w["out"])          # noqa: E731
    last = lists[-1] if lists else None
    return {"period": period, "since": since(period), "total": spend.total(rows, lists), "work": work[:MOST], "more": max(0, len(work) - MOST),
            "keys": sorted(spend.grouped(rows, "key", lists), key=size), "models": sorted(spend.grouped(rows, "model", lists), key=size),
            "prices": last and {"at": last["at"], "seen": last.get("seen", last["at"]), "models": len(last["models"]), "groups": last["groups"]}, "unit": spend.unit(), "plaza": provider.which() == "ascend"}


def build(store, render) -> APIRouter:
    r = APIRouter()

    def run(fn, *a, **k):
        try:
            return fn(*a, **k)
        except FileNotFoundError:
            raise HTTPException(404, {"error": "找不到了，可能已经删掉"}) from None
        except ValueError as e:
            raise HTTPException(422, {"error": str(e)}) from None

    @r.get("/api/usage")
    def usage(period: str = "today"):
        spend.refresh()
        return page(store(), period if period in ("today", "week", "month") else "today")

    @r.post("/api/usage/prices")
    def prices():
        return spend.fetch_prices(force=True)

    @r.put("/api/usage/unit")
    def unit(x: Unit):
        return run(spend.set_unit, x.units, x.money, x.name)

    # ---- the comparison
    @r.get("/api/usage/compare")
    def compares():
        ds = compare.demos()
        return {"demos": [{k: d[k] for k in ("id", "title", "title_en", "make")} for d in ds], "first": compare.first_choice(ds), "keys": compare.slots(), "order": compare.ORDER, "plaza": provider.which() == "ascend", "past": compare.every(store())}

    @r.post("/api/usage/compare/estimate")
    def estimate(x: Compare):
        ids = [d["id"] for d in compare.demos()] if x.all else [x.demo]
        return compare.estimate(store(), ids, [k for k in compare.ORDER if k in x.keys], 1 if x.all else x.times)

    @r.post("/api/usage/compare")
    def start(x: Compare):
        if any(j["state"] == "running" for j in list(compare.JOBS.values())):
            raise HTTPException(409, {"error": "上一次比较还在做，等它做完或者先停下"})
        c = run(compare.begin, store(), [x.demo], x.keys, x.times, x.all, x.lang)
        compare.start(store(), c, render)
        return {"id": c["id"]}

    @r.get("/api/usage/compare/{cid}")
    def see(cid: str):
        c = run(compare.load, store(), cid)
        from . import pace
        j = compare.JOBS.get(cid)
        return {**c, "job": pace.add(j) if j and j["state"] == "running" else None, "unit": spend.unit()}

    @r.post("/api/usage/compare/{cid}/stop")
    def stop(cid: str):
        if (compare.JOBS.get(cid) or {}).get("state") == "running":
            compare.stop(cid)
        return {"ok": True}

    @r.get("/api/usage/compare/{cid}/report.html")
    def paper(cid: str):
        run(compare.load, store(), cid)
        return _file(compare.root(store()) / cid / "report.html")

    @r.get("/api/usage/compare/{cid}/{name}/{f}")
    def made(cid: str, name: str, f: str):
        if not compare.ID.fullmatch(cid) or not compare.PIC.fullmatch(name) or not re.fullmatch(r"p\d\d\.jpg|out\.(?:pptx|docx|xlsx|png|mp4)|record\.md", f):
            raise HTTPException(404, {"error": "没有这个文件"})
        return _file(compare.root(store()) / cid / name / f)

    def _file(p: Path):
        if not p.is_file():
            raise HTTPException(404, {"error": "没有这个文件"})
        return FileResponse(p, filename=None if p.suffix in (".jpg", ".html") else p.name)
    return r
