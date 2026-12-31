"""The same example once with every key, one after the other, side by side: what does the dearer key buy? (docs/SPEND.md)

    python -m deck_engine.studio.compare --demo f-minutes --keys free,default,max -o out/compare
    python -m deck_engine.studio.compare --all --keys free -o out/all

Every run starts from an empty store with the papers of the example, the same words, the same answers and the same seed, and may use one key
only (spend.pin): when that key fails the run has failed, and it says so. Tokens come from the ledger. One run for each key is a hint, no proof.
Kept under STORE/compare/<id>/: compare.json, report.html, and for every run its pages as pictures, its file and the questions that were asked."""
from __future__ import annotations

import html
import json
import os
import re
import secrets
import shutil
import statistics
import threading
import time
import traceback
from pathlib import Path

from . import pace, provider, same, spend

ORDER = ("free", "default", "max")          # the cheapest first
JOBS: dict[str, dict] = {}
STOP: set[str] = set()
ID = re.compile(r"[0-9a-f]{12}")
PIC = re.compile(r"[a-z0-9-]{1,40}\.(?:free|default|max)\.\d{1,2}")
QUIET = 1200                                # seconds without a sign after which a run of another process counts as broken off
MOST = 5
_write, _read = same._write, same._read
# why a question failed, for a person: the kinds the ledger knows
WHY = {"429": ("这把 key 的额度用完了，或者问得太快", "this key is at its limit, or was asked too fast"), "401": ("这把 key 不对，或者过期了", "this key is wrong or expired"), "402": ("这把 key 没有额度了", "this key has no quota left"),
       "403": ("这把 key 不许用这个模型", "this key may not use this model"), "404": ("这把 key 里没有这个模型", "this key has no such model"), "503": ("模型现在没有空，或者停了", "the model is busy or down"),
       "timeout": ("模型太久没有回答", "the model took too long"), "offline": ("连不上模型广场", "the plaza was not reached"), "unreadable": ("广场回的不是答案", "the plaza did not send an answer")}


class CompareError(ValueError):
    """Safe to show."""


def demos() -> list[dict]:
    from .work import router as R
    out = []
    for f in sorted(R.DEMOS.glob("*/demo.json")):
        x = json.loads(f.read_text("utf-8"))
        out.append({"id": f.parent.name, "title": x["title"], "title_en": R.IN_ENGLISH.get(f.parent.name) or x["title"], "make": x["make"], "say": x["say"], "answers": x.get("answers") or [],
                    "size": sum(p.stat().st_size for p in (f.parent / "files").glob("*"))})
    return out


def first_choice(ds: list[dict]) -> str:
    """The smallest example a model has to write: posters, films and ready-made apps hardly ask one."""
    return min((d for d in ds if d["make"] in ("doc", "deck")), key=lambda d: d["size"])["id"]


def slots() -> list[str]:
    return [s for s in ORDER if os.environ.get(spend.KEY_NAMES[s])]


def root(store: Path) -> Path:
    return Path(store) / "compare"


def load(store: Path, cid: str) -> dict:
    c = _read(root(store) / cid / "compare.json") if ID.fullmatch(cid) else None
    if not c:
        raise FileNotFoundError(cid)
    if c["state"] == "running" and (JOBS.get(cid) or {}).get("state") != "running" and time.time() - c.get("beat", 0) > (0 if c.get("pid") == os.getpid() else QUIET):
        c["state"] = "broken"               # the program was closed in the middle
        for r in c["runs"]:
            if r["state"] in ("running", "waiting"):
                r["state"] = "stopped"
    for r in c["runs"]:
        r["said"] = {"zh": said_why(r), "en": said_why(r, False)}
    return {**c, "say": (JOBS.get(cid) or {}).get("say", ""), "verdict": verdict(c), "sums": sums(c)}


def every(store: Path) -> list[dict]:
    got = [load(store, f.parent.name) for f in root(store).glob("*/compare.json") if ID.fullmatch(f.parent.name) and _read(f)]
    return sorted(({k: c.get(k) for k in ("id", "at", "kind", "keys", "times", "state", "demos")} for c in got), key=lambda c: -c["at"])


# ------------------------------------------------------------------ before: what will it use

def estimate(store: Path, ids: list[str], keys: list[str], times: int = 1) -> dict:
    """From finished runs of the same examples on this computer. Tokens hang on the work and not on the key, so a run with another key counts when
    there is none with this one. `missing`: the examples that were never made here; then the sums are for the others only."""
    past: dict[tuple, list[dict]] = {}
    for f in root(store).glob("*/compare.json"):
        for r in (_read(f) or {}).get("runs") or []:
            if r["state"] == "done" and r.get("usage") and not r["usage"]["unknown"]:
                past.setdefault((r["demo"], r["slot"]), []).append(r)
    lists, out, missing = spend.prices(), {}, set()
    for k in keys:
        t = {"tokens": 0, "secs": 0.0, "quota": 0.0, "runs": 0}
        for d in ids:
            rows = past.get((d, k)) or [r for s in ORDER for r in past.get((d, s), [])]
            if not rows:
                missing.add(d)
                continue
            r = sorted(rows, key=lambda r: r["usage"]["in"] + r["usage"]["out"])[len(rows) // 2]
            t["runs"] += times
            t["tokens"] += times * (r["usage"]["in"] + r["usage"]["out"])
            t["secs"] += times * r["secs"]
            q = [spend.quota({"provider": "ascend", "at": time.time(), "key": k, "model": m, "in": a, "out": b}, lists) for m, (a, b) in r["by_model"].items()]
            t["quota"] = None if t["quota"] is None or None in q else t["quota"] + times * sum(q)
        out[k] = t if t["runs"] else None
    return {"keys": out, "missing": sorted(missing), "ratio": _ratio(lists)}


def _ratio(lists: list[dict]) -> float | None:
    """What max costs against default, from the price list."""
    g = lists[-1]["groups"] if lists else {}
    return round(g["max"] / g["default"], 1) if g.get("max") and g.get("default") else None


# ------------------------------------------------------------------ making

def begin(store: Path, ids: list[str], keys: list[str], times: int = 1, every_demo: bool = False, lang: str = "zh") -> dict:
    """A new comparison, not started. CompareError when it could not be fair or could not run."""
    known = {d["id"]: d for d in demos()}
    keys = [k for k in ORDER if k in keys]
    ids = list(known) if every_demo else ids[:1]
    if provider.which() != "ascend":
        raise CompareError("比 key 要用昇腾模型广场的 key，现在用的是别的模型")
    if not ids or ids[0] not in known:
        raise CompareError("没有这个示例")
    if not keys:
        raise CompareError("先选要用的 key")
    if gone := [k for k in keys if k not in slots()]:
        raise CompareError(f"还没有填这把 key：{'、'.join(gone)}。先到「连接」里填好")
    if every_demo and len(keys) > 1:
        raise CompareError("全部示例一次只用一把 key 做")
    times = 1 if every_demo else max(1, min(MOST, int(times)))
    c = {"id": secrets.token_hex(6), "at": time.time(), "beat": time.time(), "pid": os.getpid(), "kind": "all" if every_demo else "keys", "keys": keys, "times": times, "seed": 7, "lang": lang, "state": "running",
         "demos": [{k: known[i][k] for k in ("id", "title", "title_en", "make")} for i in ids],
         "runs": [{"demo": i, "slot": k, "n": n + 1, "state": "waiting"} for n in range(times) for i in ids for k in keys]}       # round by round: a slow hour hits every key
    _write(_made(store, c) / "compare.json", c)
    return c


def _made(store: Path, c: dict) -> Path:
    d = root(store) / c["id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _count(x) -> int:
    return int(x) if isinstance(x, (int, float)) else len(x or [])


def faults(R: dict) -> int:
    """What the checks still hold against a file."""
    n = sum(_count(R.get(k)) for k in ("fails", "empty", "require", "open", "lost", "left", "over", "no_room"))
    n += sum(len(x.get("fails") or []) if isinstance(x, dict) else 1 for x in R.get("layout") or [])
    return n or (0 if R.get("ok") else max(1, _count(R.get("dropped"))))


def one(d: Path, c: dict, r: dict, render=None, log=lambda t: None, stop=None) -> None:
    """Makes one example with one key and writes what came of it into r."""
    from .work import desk
    from .work import router as R
    name = f"{r['demo']}.{r['slot']}.{r['n']}"
    x, src = json.loads((R.DEMOS / r["demo"] / "demo.json").read_text("utf-8")), R.DEMOS / r["demo"] / "files"
    box, job, t0 = d / "box" / name, f"{c['id']}.{name}", time.time()
    try:
        with spend.work(job, f"compare {r['demo']}", f"compare/{c['id']}", spend.KEY_NAMES[r["slot"]], stop):
            spend.go_on()
            chat, ids = desk.new_chat(box), []
            for f in sorted(src.glob("*")):
                t = box / secrets.token_hex(8)
                shutil.copyfile(f, t)
                ids += [a["id"] for a in same.add_file(box, chat["pid"], f.name, t)["added"]]
            m = desk.send(box, chat["pid"], chat["cid"], x["say"], ids, log, render)
            if m.get("kind") != "plan":
                raise CompareError(m.get("text") or "没有听懂示例里的话")
            asked = [q["q"] for q in m["brief"].get("questions") or []]
            said = [{"q": asked[i] if i < len(asked) else "", "a": a} for i, a in enumerate(x.get("answers") or [])]
            out = desk.go(box, chat["pid"], chat["cid"], m["id"], {"make": x["make"], "answers": said, "seed": c["seed"], "learn": False}, log, render)
        rd, run = desk._run(box, chat["pid"], out["run"])
        to = d / name
        to.mkdir(parents=True, exist_ok=True)
        pics = sorted(p.name for p in rd.glob("p??.jpg"))
        for p in [*(rd / n for n in pics), *rd.glob("out.*"), rd / "record.md"]:
            if p.is_file():
                shutil.copyfile(p, to / p.name)
        rep = run["report"]
        r.update(state="done", ok=bool(rep.get("ok")), faults=faults(rep), score=rep.get("score") if isinstance(rep.get("score"), (int, float)) else None, pages=run.get("previews") or 0, pics=pics,
                 file=next((p.name for p in sorted(to.glob("out.*"))), ""))
    except spend.Stopped:
        r["state"] = "stopped"
        raise
    except Exception as e:                  # one key that fails is a result, not an end
        if not isinstance(e, (ValueError, RuntimeError)):
            traceback.print_exc()
        r.update(state="failed", error=str(e)[:300] or type(e).__name__)
    finally:
        rows = [q for q in spend.lines(t0 - 1) if q["job"] == job]
        by: dict[str, list[int]] = {}
        for q in rows:
            if q["ok"] and not q.get("task"):
                b = by.setdefault(q["model"], [0, 0])
                b[0], b[1] = b[0] + (q["in"] or 0), b[1] + (q["out"] or 0)
        if r["state"] == "failed" and rows and not rows[-1]["ok"]:          # it ended on questions nobody answered: say why, in words
            r["why"] = max((q["why"] for q in rows if not q["ok"]), key=[q["why"] for q in rows].count)
        r.update(secs=round(time.time() - t0, 1), usage=spend.total(rows), by_model=by)
        shutil.rmtree(box, ignore_errors=True)


def run(store: Path, c: dict, render=None, log=lambda t: None) -> dict:
    d = _made(store, c)

    def keep(**k):
        c.update(k, beat=time.time())
        _write(d / "compare.json", c)

    def tell(t):
        log(str(t))
        if time.time() - c["beat"] > 30:
            keep()
    try:
        for r in c["runs"]:
            r.update(state="running", at=time.time())
            keep()
            one(d, c, r, render, tell, lambda: c["id"] in STOP)
            keep()
        keep(state="done")
    except (spend.Stopped, KeyboardInterrupt):
        for r in c["runs"]:
            if r["state"] in ("running", "waiting"):
                r["state"] = "stopped"
        keep(state="stopped")
    finally:
        STOP.discard(c["id"])
        shutil.rmtree(d / "box", ignore_errors=True)
        (d / "report.html").write_text(report(c), "utf-8")
    return c


def start(store: Path, c: dict, render=None) -> dict:
    """The same in the background, for the page."""
    j = JOBS[c["id"]] = {"id": c["id"], "state": "running", "say": "", "engine": "usage", "does": f"compare {c['kind']} {c['demos'][0]['id']} {len(c['runs'])}", "at": time.time()}

    def go():
        try:
            got = run(store, c, render, lambda t: j.update(say=t))
            j["state"] = "done" if got["state"] in ("done", "stopped") else "failed"
        except Exception as e:
            traceback.print_exc()
            j.update(state="failed", error=f"{type(e).__name__}: {str(e)[:200]}")
    spend.fetch_prices()
    threading.Thread(target=pace.heard(j, go), daemon=True, name="compare").start()
    return c


def stop(cid: str) -> None:
    """No further question goes out; an answer that is on its way is still waited for, it is paid anyway."""
    STOP.add(cid)


# ------------------------------------------------------------------ after: what it says

def _mid(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 1) if xs else None


def sums(c: dict) -> dict[str, dict]:
    """For every key: how many runs were made, and the middle value of each measure over the finished ones."""
    out = {}
    for k in c["keys"]:
        rows = [r for r in c["runs"] if r["slot"] == k]
        done = [r for r in rows if r["state"] == "done"]
        use = [r["usage"] for r in rows if r.get("usage")]
        out[k] = {"runs": len(rows), "done": len(done), "ok": sum(bool(r["ok"]) for r in done), "failed": sum(r["state"] == "failed" for r in rows),
                  "secs": _mid([r["secs"] for r in done]), "faults": _mid([r["faults"] for r in done]), "score": _mid([r["score"] for r in done]), "pages": _mid([r["pages"] for r in done]),
                  "calls": _mid([r["usage"]["calls"] for r in done]), "tokens": _mid([None if r["usage"]["unknown"] else r["usage"]["in"] + r["usage"]["out"] for r in done]),
                  "quota": _mid([r["usage"]["quota"] for r in done]) if done and all(r["usage"]["quota"] is not None for r in done) else None,
                  "models": sorted({m for r in rows for m in r.get("by_model") or {}}),
                  "all_tokens": sum(u["in"] + u["out"] for u in use), "all_secs": round(sum(r.get("secs") or 0 for r in rows), 1), "unknown": sum(u["unknown"] for u in use),
                  "all_quota": round(sum(u["quota"] for u in use if u["answers"]), 1) if any(u["answers"] for u in use) and all(u["quota"] is not None for u in use if u["answers"]) else None}
    return out


def verdict(c: dict) -> dict:
    """{"enough": the cheapest key that did as well as the best one or None, "zh", "en"}. As well: every run came through, no more faults, the score at
    most 3 lower, and at most twice the time. With one run for each key it is worded as a hint."""
    if c["kind"] != "keys":
        n = sum(r["state"] != "done" for r in c["runs"])
        return {"enough": None, "zh": n and f"有 {n} 个示例没做成，它们只算到停下的地方。真的全部做完，会比下面的总数多。" or "", "en": n and f"{n} example(s) were not made and count only up to where they stopped. Making everything takes more than the sum below." or ""}
    if c["state"] != "done":
        return {"enough": None, "zh": "没有做完，还不能比。", "en": "Not finished, so there is nothing to compare yet."}
    s = sums(c)
    bad = [k for k in c["keys"] if s[k]["done"] < s[k]["runs"]]
    zh = "".join(f"{k} 有 {s[k]['runs'] - s[k]['done']} 次没做成。" for k in bad)
    en = " ".join(f"{k} failed {s[k]['runs'] - s[k]['done']} time(s)." for k in bad)
    good = [k for k in c["keys"] if k not in bad]
    if len(c["keys"]) < 2 or not good:
        return {"enough": None, "zh": zh + ("只用了一把 key，没有可比的。" if len(c["keys"]) < 2 else "没有一把 key 每次都做成，这次分不出哪把够用。"), "en": (en + " " + ("Only one key was used: nothing to compare." if len(c["keys"]) < 2 else "No key came through every time, so this does not say which is enough.")).strip()}
    clean, few, fast = max(s[k]["ok"] for k in good), min(s[k]["faults"] for k in good), min(s[k]["secs"] for k in good)
    top = max((s[k]["score"] for k in good if s[k]["score"] is not None), default=None)
    pick = next((k for k in good if clean and s[k]["ok"] == clean and s[k]["faults"] <= few and (top is None or (s[k]["score"] or 0) >= top - 3) and s[k]["secs"] <= 2 * max(fast, 1)), None)
    if not pick:
        zh, en = zh + "各有长短：最干净的不是最快的，或者都没通过检查。数字分不出哪把够用，请看下面的页面。", en + " Mixed: the cleanest was not the fastest, or none passed its checks. The figures do not settle it, look at the pages."
    elif c["times"] < 3:
        zh, en = zh + f"看起来 {pick} 就够日常用：毛病不比别的 key 多，时间也差不多。每把 key 只做了 {c['times']} 次，这是提示，不是证明；各做 3 次更可靠。", en + f" It looks as if {pick} is enough for daily use: no more faults than the others and about the same time. With {c['times']} run(s) for each key this is a hint, not proof; three times each tells more."
    else:
        zh, en = zh + f"这类事日常用 {pick} 就够：{s[pick]['runs']} 次都做成，毛病不比别的 key 多，时间不到最快的两倍。只对这个示例这样的事成立。", en + f" For work like this {pick} is enough for daily use: all {s[pick]['runs']} runs came through with no more faults than the others, in under twice the best time. It holds for work like this example only."
    if len({tuple(s[k]["models"]) for k in good}) == 1 and len(good) > 1:
        zh, en = zh + "几把 key 用的是同一个模型，所以写得好坏的差别多半是碰巧；不同的是额度和快慢。", en + " All keys used the same model, so differences in the writing are mostly chance; what differs is price and speed."
    return {"enough": pick, "zh": zh, "en": en.strip()}


def said_why(r: dict, zh: bool = True) -> str:
    return WHY[r["why"]][0 if zh else 1] if r.get("why") in WHY else r.get("error") or ""


def _n(v, zh: bool = True) -> str:
    if v is None:
        return "不知道" if zh else "not known"
    return f"{v / 1e4:.1f} 万" if zh and v >= 1e4 else f"{v:,.0f}" if v >= 100 or v == int(v) else f"{v:.1f}"


def _t(s) -> str:
    return "" if s is None else f"{int(s // 60)} min {int(s % 60)} s" if s >= 60 else f"{s:.0f} s"


def report(c: dict) -> str:
    """One page that opens without the program, next to the pictures."""
    zh, s, e = c.get("lang") != "en", sums(c), html.escape
    L = lambda a, b: a if zh else b                                                             # noqa: E731
    state = {"done": L("做成", "made"), "failed": L("没做成", "failed"), "stopped": L("停了", "stopped"), "waiting": "", "running": ""}
    rows = "".join(f"<tr><td>{e(next(L(d['title'], d['title_en']) for d in c['demos'] if d['id'] == r['demo']))}</td><td>{r['slot']}</td><td>{r['n']}</td><td>{state[r['state']]} {e(said_why(r, zh))}</td><td>{_t(r.get('secs'))}</td>"
                   + (f"<td>{r['usage']['calls']}</td><td>{L('不知道', 'not known') if r['usage']['unknown'] else _n(r['usage']['in'] + r['usage']['out'], zh)}</td><td>{_n(r['usage']['quota'], zh)}</td>" if r.get("usage") else "<td></td><td></td><td></td>")
                   + f"<td>{r.get('faults', '')}</td><td>{'' if r.get('score') is None else r['score']}</td><td>{r.get('pages', '')}</td></tr>" for r in c["runs"])
    pics = "".join(f"<h3>{r['demo']} {r['slot']} {r['n']}</h3><div class=p>" + "".join(f"<img loading=lazy src='{r['demo']}.{r['slot']}.{r['n']}/{p}' alt=''>" for p in r["pics"]) + "</div>" for r in c["runs"] if r.get("pics"))
    total = "" if c["kind"] != "all" else "<p>" + L("一共", "Total") + f": {_n(s[c['keys'][0]]['all_tokens'], zh)} tokens, {_t(s[c['keys'][0]]['all_secs'])}, {L('额度', 'quota')} {_n(s[c['keys'][0]]['all_quota'], zh)}</p>"
    head = [L("示例", "Example"), "key", L("第几次", "Run"), L("结果", "Result"), L("用时", "Time"), L("问模型", "Calls"), "tokens", L("额度", "Quota units"), L("毛病", "Faults"), L("分数", "Score"), L("页数", "Pages")]
    v = verdict(c)
    return (f"<!doctype html><html lang={'zh-CN' if zh else 'en'}><meta charset=utf-8><meta name=viewport content='width=device-width'><title>{L('比一比我的 key', 'My keys compared')}</title>"
            "<style>body{font:15px/1.6 system-ui,'Microsoft YaHei',sans-serif;margin:32px;color:#222;max-width:1100px}table{border-collapse:collapse}td,th{border:1px solid #ddd;padding:6px 10px;text-align:left}.p{display:flex;flex-wrap:wrap;gap:8px}.p img{width:240px;border:1px solid #ddd}div.t{overflow-x:auto}</style>"
            f"<h1>{L('比一比我的 key', 'My keys compared') if c['kind'] == 'keys' else L('全部示例做一遍', 'Every example once')}</h1><p>{time.strftime('%Y-%m-%d %H:%M', time.localtime(c['at']))}</p><p><b>{e(v['zh' if zh else 'en'])}</b></p>{total}"
            f"<div class=t><table><tr>{''.join(f'<th>{h}</th>' for h in head)}</tr>{rows}</table></div>{pics}</html>")


# ------------------------------------------------------------------ the command line

def _say_estimate(e: dict, times: int) -> str:
    out = []
    for k, t in e["keys"].items():
        out.append(f"  {k}: " + ("first time, no estimate" if t is None else f"about {_n(t['tokens'], False)} tokens, {_t(t['secs'])}, {'price not known' if t['quota'] is None else _n(t['quota'], False) + ' quota units'}"))
    if e["missing"] and any(e["keys"].values()):
        out.append(f"  not counted, never made here: {', '.join(e['missing'])}")
    out.append("  max costs about ten times default" + (f" (price list: {e['ratio']:g} times)" if e["ratio"] else ""))
    return "\n".join(out)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.compare", description="The same example once with every key, side by side.")
    ap.add_argument("--demo", default="", help="one of: " + ", ".join(d["id"] for d in demos()) + " (default: the smallest one that needs a model)")
    ap.add_argument("--keys", default="free,default,max")
    ap.add_argument("--times", type=int, default=1, help="runs for each key (3 tells more than 1)")
    ap.add_argument("--all", action="store_true", help="every example once, with one key: what does everything cost?")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh")
    ap.add_argument("--yes", action="store_true", help="do not ask before it starts")
    ap.add_argument("-o", "--out", default="", help="folder (default: the studio's own, then the page Usage lists it too)")
    a = ap.parse_args(argv)
    from . import app as studio
    from . import connections, model
    model.load_env()
    if provider.which() not in provider.OFFLINE:
        connections.apply(connections.load(studio.STORE))
    spend.STORE = lambda: studio.STORE
    ids, keys = [a.demo or first_choice(demos())], [{"def": "default"}.get(k.strip(), k.strip()) for k in a.keys.split(",") if k.strip()]
    if wrong := [k for k in keys if k not in ORDER]:
        ap.error(f"no key is called {', '.join(wrong)}: use {', '.join(ORDER)}")
    if a.all and len(keys) > 1:
        ap.error("--all uses one key: add --keys free")
    store = Path(a.out) if a.out else studio.STORE
    spend.fetch_prices()
    print(("every example" if a.all else ids[0]) + f", {a.times if not a.all else 1} run(s) for each key: {', '.join(keys)}")
    print(_say_estimate(estimate(store, [d["id"] for d in demos()] if a.all else ids, keys, 1 if a.all else a.times), a.times))
    if not a.yes and input("Start? It uses your keys. [y/N] ").strip().lower() not in ("y", "yes"):
        return 1
    try:
        c = begin(store, ids, keys, a.times, a.all, a.lang)
    except CompareError as e:
        print(e)
        return 2
    last = [""]

    def log(t):
        r = next((r for r in c["runs"] if r["state"] == "running"), {})
        s = f"{r.get('demo')} {r.get('slot')} {r.get('n')}: {t}"
        if s != last[0]:
            print(s, flush=True)
            last[0] = s
    c = run(store, c, None, log)
    for k, x in sums(c).items():
        print(f"{k}: {x['done']}/{x['runs']} made, {x['ok']} passed the checks, faults {x['faults']}, score {x['score']}, {_t(x['all_secs'])}, {_n(x['all_tokens'], False)} tokens"
              + (f" ({x['unknown']} answers did not say)" if x["unknown"] else "") + f", quota {_n(x['all_quota'], False)}")
    for r in c["runs"]:
        if r["state"] == "failed":
            print(f"  {r['demo']} {r['slot']} {r['n']} failed: {said_why(r, False)}\n    {r['error']}")
    print(verdict(c)[a.lang])
    print(root(store) / c["id"] / "report.html")
    return 0 if c["state"] == "done" else 3


if __name__ == "__main__":
    raise SystemExit(main())
