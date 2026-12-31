"""What the models used: one line for every question a model was asked, and what that is in quota units (docs/SPEND.md).

    STORE/usage/2026-12.jsonl    {"at", "job", "kind", "where", "provider", "key", "model", "in", "out", "cached", "secs", "ok", "why", "try"}
    STORE/usage/prices.json      the price lists of the plaza with their dates, the newest last
    STORE/usage/unit.json        what a person says one quota unit costs

A line never holds a key, a prompt, an answer or the name of a file. A line that cannot be written costs the line, never the job.
Tokens the server did not report are null, never 0. A price is worked out only when every part of it is known.

Jobs run side by side, so the work a question belongs to travels with it in a context variable. A pool does not hand that on by itself:
threads that ask a model come from `Pool` or go through `carry`. The same variable pins one job to one key (compare.py), so the
environment of the whole program is never changed for one job, and it lets a job be stopped before its next question.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KEY_NAMES = {"free": "ASCEND_API_FREE", "default": "ASCEND_API_DEF", "max": "ASCEND_API_MAX", "key": "ASCEND_API_KEY"}
SLOT = {v: k for k, v in KEY_NAMES.items()}
GROUP = {"free": "free", "default": "default", "max": "max"}     # the plaza's group of a key; the group of a single "key" is not known
WORK: contextvars.ContextVar[dict | None] = contextvars.ContextVar("deck_studio_work", default=None)
# why a question failed, for a person: the kinds the ledger knows
WHY = {"429": ("这把 key 的额度用完了，或者问得太快", "this key is at its limit, or was asked too fast"), "401": ("这把 key 不对，或者过期了", "this key is wrong or expired"), "402": ("这把 key 没有额度了", "this key has no quota left"),
       "403": ("这把 key 不许用这个模型", "this key may not use this model"), "404": ("这把 key 里没有这个模型", "this key has no such model"), "503": ("模型现在没有空，或者停了", "the model is busy or down"),
       "timeout": ("模型太久没有回答", "the model took too long"), "offline": ("连不上模型广场", "the plaza was not reached"), "unreadable": ("广场回的不是答案", "the plaza did not send an answer")}
LOCK = threading.Lock()
KEEP_LISTS = 24                 # price lists remembered
OLD = 20 * 3600                 # a price list older than this is asked for again
STORE = None                    # () -> Path, set by the studio when it starts
_READ: dict[str, tuple[tuple, list[dict]]] = {}


class Stopped(BaseException):
    """The person stopped this work. Not an Exception: the lanes answer those by trying again."""


# ------------------------------------------------------------------ the work a question belongs to

@contextlib.contextmanager
def work(job: str, kind: str = "", where: str = "", pin: str | None = None, stop=None):
    """Everything asked inside belongs to this job. pin: the name of the one key it may use. stop() true: no further question goes out."""
    t = WORK.set({"job": job, "kind": kind, "where": where, "pin": pin, "stop": stop})
    try:
        yield
    finally:
        WORK.reset(t)


def inside(job: str, kind: str = "", where: str = ""):
    """`work`, unless this is part of some work already."""
    return contextlib.nullcontext() if WORK.get() else work(job, kind, where)


def carry(fn):
    """fn for another thread: it stays part of the work it was started from."""
    w = WORK.get()

    def go(*a, **k):
        t = WORK.set(w)
        try:
            return fn(*a, **k)
        finally:
            WORK.reset(t)
    return go


class Pool(ThreadPoolExecutor):
    """A thread pool whose threads belong to the work that hands them something to do."""

    def submit(self, fn, /, *a, **k):
        return super().submit(carry(fn), *a, **k)


def pin() -> str | None:
    """The name of the one key this work may use, or None: the usual order of the keys."""
    return (WORK.get() or {}).get("pin")


def job_id() -> str:
    return (WORK.get() or {}).get("job") or ""


def go_on() -> None:
    w = WORK.get()
    if w and w["stop"] and w["stop"]():
        raise Stopped()


def of_job(j: dict) -> dict:
    """The fields of `work` for a job of any lane's table."""
    eng = j.get("engine") or ("chat" if "chat" in j else "deck" if "stages" in j else "")
    return {"job": str(j.get("id") or "other"), "kind": " ".join(str(x) for x in (eng, j.get("does") or j.get("kind")) if x),
            "where": "/".join(str(x) for x in (j.get("project"), j.get("chat")) if x)}


# ------------------------------------------------------------------ writing

def home() -> Path | None:
    """STORE/usage. None when nobody named a store and this is a test run: a test never writes into somebody's own ledger."""
    usual = Path.home() / ".deck-studio"
    s = Path(STORE()) if STORE else Path(os.environ.get("DECK_STUDIO_STORE") or usual)
    if s == usual and (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off":
        return None
    return s / "usage"


def _count(v) -> int | None:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def reported(data: dict | None) -> tuple[int | None, int | None, int | None]:
    """(tokens in, tokens out, of the first the cached ones) as the server says; None for what it does not say."""
    d = data if isinstance(data, dict) else {}
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    some = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    return (_count(u.get("prompt_tokens", d.get("tokens_in"))), _count(u.get("completion_tokens", d.get("tokens_out"))),
            _count(some.get("cached_tokens", u.get("cache_read_input_tokens"))))


def call(provider: str, key: str | None, model: str, secs: float, data: dict | None = None, why: str = "", turn: str = "first", task: bool = False) -> None:
    """One question to a model. key: the NAME of the key. why: the kind of failure, "" when it answered. turn: first, retry (the same model and key
    again), key (another key) or model (another model). task: a picture, clip or voice line, which has a price of its own and no tokens."""
    try:
        w = WORK.get() or {}
        i, o, c = (None, None, None) if why or task else reported(data)
        line = {"at": round(time.time(), 1), "job": w.get("job") or "other", "kind": w.get("kind") or "", "where": w.get("where") or "", "provider": provider,
                "key": SLOT.get(key or "", "key" if key else "none"), "model": str(model)[:80], "in": i, "out": o, "cached": c, "secs": round(secs, 1), "ok": not why, "why": why[:24], "try": turn}
        if task:
            line["task"] = True
        d = home()
        if d is None:
            return
        with LOCK:
            d.mkdir(parents=True, exist_ok=True)
            with (d / f"{time.strftime('%Y-%m', time.localtime(line['at']))}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception as e:                  # a full disk costs the line, never the job
        print(f"usage line not written: {type(e).__name__}")


# ------------------------------------------------------------------ reading

def _month(f: Path) -> list[dict]:
    try:
        st = f.stat()
        mark = (st.st_mtime_ns, st.st_size)
        if (hit := _READ.get(str(f))) and hit[0] == mark:
            return hit[1]
        rows = []
        for ln in f.read_text("utf-8", errors="replace").splitlines():
            try:
                x = json.loads(ln)
                rows += [x] if isinstance(x, dict) and isinstance(x.get("at"), (int, float)) and x.get("job") else []
            except ValueError:              # a line cut by a power loss
                continue
        _READ[str(f)] = (mark, rows)
        return rows
    except OSError:
        return []


def lines(since: float = 0, until: float | None = None) -> list[dict]:
    d = home()
    if d is None:
        return []
    first = time.strftime("%Y-%m", time.localtime(since)) if since else ""
    return [x for f in sorted(d.glob("????-??.jsonl")) if f.stem >= first for x in _month(f) if x["at"] >= since and (until is None or x["at"] <= until)]


def busy(rows: list[dict]) -> float:
    """Seconds in which at least one model was answering: questions side by side count once."""
    total, end = 0.0, 0.0
    for a, b in sorted((x["at"] - x.get("secs", 0), x["at"]) for x in rows):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return round(total, 1)


def total(rows: list[dict], lists: list[dict] | None = None) -> dict:
    """What these lines come to. `quota` is None as soon as one answer of them has no price; `priced` says how many have one."""
    lists = prices() if lists is None else lists
    done, tasks = [x for x in rows if x.get("ok") and not x.get("task")], [x for x in rows if x.get("ok") and x.get("task")]
    q = [quota(x, lists) for x in done]
    known = [v for v in q if v is not None]
    models: dict[str, int] = {}
    for x in done:
        models[x["model"]] = models.get(x["model"], 0) + 1
    return {"calls": len(rows), "failed": sum(not x.get("ok") for x in rows), "again": sum(x.get("try") != "first" for x in rows), "tasks": len(tasks),
            "in": sum(x["in"] or 0 for x in done), "out": sum(x["out"] or 0 for x in done), "unknown": sum(x.get("in") is None or x.get("out") is None for x in done),
            "secs": busy(rows), "quota": round(sum(known), 1) if known and len(known) == len(done) and not tasks else None, "priced": len(known), "answers": len(done),
            "keys": [k for k in (*KEY_NAMES, "none") if any(x.get("key") == k and x.get("ok") for x in rows)], "models": sorted(models, key=lambda m: -models[m])}


def grouped(rows: list[dict], by: str, lists: list[dict]) -> list[dict]:
    got: dict[str, list[dict]] = {}
    for x in rows:
        got.setdefault(str(x.get(by) or ""), []).append(x)
    return [{"id": k, "at": max(x["at"] for x in v), **total(v, lists)} for k, v in got.items()]


def by_job(ids: set[str], since: float = 0) -> dict[str, dict]:
    """{job: total} for the results of a chat."""
    got: dict[str, list[dict]] = {}
    for x in lines(since) if ids else []:
        if x["job"] in ids:
            got.setdefault(x["job"], []).append(x)
    lists = prices()
    return {k: total(v, lists) for k, v in got.items()}


def onto(runs: list[dict]) -> None:
    """Puts `spend` on the results of a chat: what the job that made each one used. A result from before the ledger has none."""
    mine = [r for r in runs if r.get("job")]
    got = by_job({r["job"] for r in mine}, min((r.get("at") or 0 for r in mine), default=0) - 86400)
    for r in mine:
        r["spend"] = got.get(r["job"])


# ------------------------------------------------------------------ prices

def _load(name: str, other):
    d = home()
    try:
        v = json.loads((d / name).read_text("utf-8")) if d else other
    except (OSError, ValueError):
        return other
    return v if isinstance(v, type(other)) else other


def _save(name: str, v) -> None:
    d = home()
    if d is None:
        return
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"{name}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(v, ensure_ascii=False), "utf-8")
    os.replace(tmp, d / name)


def prices() -> list[dict]:
    return [x for x in _load("prices.json", []) if isinstance(x, dict) and isinstance(x.get("models"), dict) and isinstance(x.get("groups"), dict)]


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9 else None


def read_list(j) -> dict:
    """{"models": {name: [model_ratio, completion_ratio]}, "groups": {group: ratio}} from the plaza's public list. What is not a number is left out,
    never put to 1. ValueError when it is no such list."""
    if not isinstance(j, dict) or not isinstance(j.get("data"), list):
        raise ValueError("no price list")
    models = {str(m["model_name"])[:80]: [_num(m.get("model_ratio")), _num(m.get("completion_ratio"))]
              for m in j["data"] if isinstance(m, dict) and m.get("model_name") and m.get("quota_type") == 0}
    groups = {str(g)[:40]: _num(r) for g, r in (j.get("group_ratio") if isinstance(j.get("group_ratio"), dict) else {}).items()}
    return {"models": {m: v for m, v in models.items() if None not in v}, "groups": {g: r for g, r in groups.items() if r is not None}}


def quota(x: dict, lists: list[dict]) -> float | None:
    """(tokens in + tokens out x completion_ratio) x model_ratio x group_ratio, with the list that held on that day; None when a part is not known."""
    if x.get("provider") != "ascend" or x.get("task") or x.get("in") is None or x.get("out") is None or not lists:
        return None
    p = next((p for p in reversed(lists) if p.get("at", 0) <= x["at"]), lists[0])
    m, g = p["models"].get(x["model"]), p["groups"].get(GROUP.get(x["key"], ""))
    return None if not m or g is None else (x["in"] + x["out"] * m[1]) * m[0] * g


ASKED: dict[str, float] = {}


def fetch_prices(force: bool = False, timeout: float = 8.0) -> dict:
    """Asks the plaza for its price list when ours is old. -> {"ok", "why"}. The list is public: no key is sent."""
    from . import provider
    if provider.which() != "ascend":
        return {"ok": False, "why": "not the plaza"}
    c = provider.direct_config()
    got = prices()
    if not force and (time.time() - ASKED.get(c["base"], 0) < 600 or got and got[-1].get("base") == c["base"] and time.time() - got[-1].get("seen", 0) < OLD):
        return {"ok": True, "why": ""}
    ASKED[c["base"]] = time.time()
    import httpx
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=5.0), trust_env=c["proxy"]) as h:
            new = read_list(h.get(re.sub(r"/v\d+$", "", c["base"]) + "/api/pricing").json())
    except httpx.HTTPError:
        return {"ok": False, "why": "not reached"}
    except ValueError:
        return {"ok": False, "why": "not a price list"}
    with LOCK:
        got, now = prices(), round(time.time())
        if got and all(got[-1].get(k) == v for k, v in {**new, "base": c["base"]}.items()):
            got[-1]["seen"] = now
        else:
            got.append({"at": now, "seen": now, "base": c["base"], **new})
        try:
            _save("prices.json", got[-KEEP_LISTS:])
        except OSError:
            return {"ok": False, "why": "not saved"}
    return {"ok": True, "why": ""}


def refresh() -> None:
    """fetch_prices, without making anybody wait for it."""
    threading.Thread(target=fetch_prices, daemon=True, name="prices").start()


def unit() -> dict:
    """{"units", "money", "name"}: so many quota units cost so much. {} until a person typed it."""
    u = _load("unit.json", {})
    return u if _num(u.get("units")) and _num(u.get("money")) is not None else {}


def set_unit(units: float | None, money: float | None, name: str = "") -> dict:
    if units is None or money is None:
        _save("unit.json", {})
    elif not _num(units) or _num(money) is None:
        raise ValueError("数量要大于 0，钱数不能是负的")
    else:
        _save("unit.json", {"units": float(units), "money": float(money), "name": re.sub(r"[<>\x00-\x1f]", "", name).strip()[:12]})
    return unit()
