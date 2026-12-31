"""How far a job is and how long it still takes, for every page and for the tray icon.

One watcher samples the job tables of all lanes twice a second. It turns what a job says ("wrote 3 of 8 pages") into
steps, keeps how long every step took (<store>/pace.json, this computer's own runs only) and answers three questions:

- which step now, and which steps are done;
- how much is left. From the same step in past runs of the same kind (typical runs until this computer has its own), or from the count in the message itself: 3 of 8
  pages in 60 s says what 5 more take. The pace of the count is that of this run, without the moments the computer stood still, and
  early in the count also that of past runs: a hiccup says nothing about the pages still to come. With neither, `left` is None and the page says that the first run has no time yet;
- is it alive. The seconds since the last sign of work, and the questions a model is answering right now.

The bar never goes back and never reaches 100 before the job is done. Nothing here changes a job: a lane that forgets to
say something still shows its time and its steps.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import threading
import time
from pathlib import Path

KEEP = 12                       # runs remembered of one kind
BASE = Path(__file__).with_name("pace_base.json")       # typical runs, measured (python -m deck_engine.studio.pace base <store>), until this computer has its own
COUNT = re.compile(r"(\d+)\s*(?:/|of|／)\s*(\d+)")
WATCH: "Watch | None" = None


def key_of(say: str) -> str:
    """The step a message belongs to: without its numbers, names and titles."""
    s = re.split(r"[:：]", str(say), maxsplit=1)[0]
    return re.sub(r"\s+", " ", re.sub(r"\d[\d,.]*", "#", s)).strip()[:60]


def count_of(say: str) -> tuple[int, int] | None:
    m = COUNT.search(str(say))
    if not m:
        return None
    i, n = int(m[1]), int(m[2])
    return (i, n) if 0 <= i <= n and 1 < n <= 5000 else None


class History:
    """{lane kind: [{"total": s, "steps": [[key, started at s, last count reached at s or null, seconds for each counted one or null], ...]}, ...]}, the newest last."""

    def __init__(self, path: Path):
        self.path = path
        try:
            d = json.loads(path.read_text("utf-8"))
            self.runs = {k: v for k, v in d.items() if isinstance(v, list)}
        except (OSError, ValueError, AttributeError):
            self.runs = {}
        try:
            self.base = json.loads(BASE.read_text("utf-8"))
        except (OSError, ValueError):
            self.base = {}

    def of(self, kind: str) -> list[dict]:
        """The runs to judge by: this computer's own, else the typical ones (a kind is engine:what[:model])."""
        return self.runs.get(kind) or self.base.get(":".join(kind.split(":")[:2]), [])

    def add(self, kind: str, total: float, steps: list) -> None:
        self.runs[kind] = [*self.runs.get(kind, []), {"total": round(total, 1), "steps": [[k, round(t, 1), None if c is None else round(c, 1), None if e is None else round(e, 4)] for k, t, c, e in steps]}][-KEEP:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.runs, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass                # a full or locked disk costs the estimate, never the job

    def left(self, kind: str, step: str, nth: int, spent: float) -> float | None:
        """Seconds from here to the end: the median of the past runs that were at this step, counted from its start."""
        past = []
        for r in self.of(kind):
            at = [i for i, s in enumerate(r["steps"]) if s[0] == step]
            if at:
                i = at[min(nth, len(at) - 1)]
                start = r["steps"][i][1]
                past.append((r["total"] - start, (r["steps"][i + 1][1] if i + 1 < len(r["steps"]) else r["total"]) - start))
        if not past:
            return None
        rest, own = statistics.median(p[0] for p in past), statistics.median(p[1] for p in past)
        after = max(0.0, rest - own)
        return self.rest(after, own, spent)

    def tail(self, kind: str, step: str, nth: int) -> float | None:
        """Seconds from the last count of this step (page 8 of 8) to the end of the job: the work nobody counts."""
        past = []
        for r in self.of(kind):
            at = [s for s in r["steps"] if s[0] == step]
            if at and len(s := at[min(nth, len(at) - 1)]) > 2 and s[2] is not None:
                past.append(r["total"] - s[2])
        return statistics.median(past) if past else None

    def each(self, kind: str, step: str) -> float | None:
        """Seconds for each counted page or frame of this step in past runs."""
        past = [s[3] for r in self.of(kind) for s in r["steps"] if s[0] == step and len(s) > 3 and s[3] is not None]
        return statistics.median(past) if past else None

    @staticmethod
    def rest(after: float, own: float, spent: float) -> float:
        # a step that takes longer than it used to: what comes after it is still ahead, and a little of itself
        return after + (own - spent if spent < own * .9 else max(1.0, own * .1))


STILL = 3.0                     # a gap this many times the usual one is the computer standing still, not the pace of the work


def pace_of(points: list[tuple[float, int]]) -> float | None:
    """Seconds for each counted one, from (time, count) points. With enough gaps to know what is usual, a gap far over it counts as STILL times the usual."""
    gaps = [(b[1] - a[1], b[0] - a[0]) for a, b in zip(points, points[1:])]
    if not gaps:
        return None
    many = sum(n for n, _ in gaps)
    if len(gaps) >= 5:
        usual, seen = 0.0, 0
        for n, secs in sorted(gaps, key=lambda g: g[1] / g[0]):          # the median, every counted one a vote
            usual, seen = secs / n, seen + n
            if seen >= many / 2:
                break
        gaps = [(n, min(secs, STILL * usual * n)) for n, secs in gaps]
    return sum(secs for _, secs in gaps) / many


class Track:
    """One job as the watcher sees it."""

    def __init__(self, kind: str, start: float):
        self.kind, self.start = kind, start
        self.steps: list[list] = []         # [key, started at, what it said last, counted out of, [(time, count), ...], time of the last one (8 of 8)]
        self.beat = start
        self.pct = 0.0
        self.ends: float | None = None      # when it should be ready, smoothed

    def see(self, say: str, now: float) -> None:
        if not say:
            return
        k = key_of(say)
        if not self.steps or self.steps[-1][0] != k:
            self.steps.append([k, now, say, None, [], None])
            self.count(now)
            self.beat = now
        elif self.steps[-1][2] != say:
            self.steps[-1][2] = say
            self.count(now)
            self.beat = now

    def count(self, now: float) -> None:
        s = self.steps[-1]
        if not (c := count_of(s[2])):
            return
        if s[3] != c[1] or c[0] < s[4][-1][1]:       # the count starts later than the step, or starts again
            s[3], s[4], s[5] = c[1], [], None
        if not s[4] or c[0] > s[4][-1][1]:
            s[4].append((now, c[0]))
        if c[0] == c[1]:
            s[5] = now

    def estimate(self, hist: History, now: float) -> tuple[float | None, str]:
        """(seconds left, how we know: runs (of this computer; view() says typical when they are not) | count | end: everything counted is done, the rest has no time yet | none)"""
        if not self.steps:
            totals = [r["total"] for r in hist.of(self.kind)]
            return (max(1.0, statistics.median(totals) - (now - self.start)), "runs") if totals else (None, "none")
        k, at, say, _, points, done = self.steps[-1]
        nth = sum(s[0] == k for s in self.steps) - 1
        past = hist.left(self.kind, k, nth, now - at)
        c = count_of(say)
        if c and len(points) > 1:
            each, usual = pace_of(points), hist.each(self.kind, k)
            if usual is not None:                           # the further the count, the more this run speaks for itself
                each += (usual - each) * (1 - c[0] / c[1])
            here = max(0.0, each * (c[1] - c[0]) - (now - self.beat))
            if past is None:                                # what follows the last page is not known yet
                return (here + each * .5, "count") if c[0] < c[1] else (None, "end")
            tail = hist.tail(self.kind, k, nth)
            if done is not None:                            # counted to the end: only the tail is left
                return (max(1.0, tail - (now - done)), "runs") if tail is not None else (past, "runs")
            return here + (tail or 0.0), "runs"
        return past, "runs" if past is not None else "none"

    def view(self, hist: History, now: float, asking: dict | None = None) -> dict:
        left, by = self.estimate(hist, now)
        if by == "runs" and not hist.runs.get(self.kind):
            by = "typical"
        spent = now - self.start
        if left is not None:
            ends = now + left
            self.ends = ends if self.ends is None else self.ends + (ends - self.ends) * .35
            left = max(1.0, self.ends - now)
            self.pct = max(self.pct, min(98.0, 100 * spent / (spent + left)))
        return {"pct": round(self.pct, 1) if left is not None or by == "end" else None, "left": round(left) if left is not None else None, "by": by,
                "spent": round(spent, 1), "quiet": round(now - self.beat, 1), "count": count_of(self.steps[-1][2]) if self.steps else None,
                "runs": len(hist.runs.get(self.kind, [])), "asking": asking,
                "steps": [{"say": s[2], "secs": round((self.steps[i + 1][1] if i + 1 < len(self.steps) else now) - s[1], 1), "on": i + 1 == len(self.steps)} for i, s in enumerate(self.steps)][-14:]}


# the check points of the engine (budget.py) in words: a talk says them in Chinese (work.js and cases-en.js know the English), a stage in English (zh.js)
POINTS = ((" png", "画第 {i} / {n} 页", "drawing page {i} of {n}"), (" preview", "画第 {i} / {n} 页", "drawing page {i} of {n}"), (" pptx", "写 PowerPoint 第 {i} / {n} 页", "writing PowerPoint page {i} of {n}"),
          (" open", "打开第 {i} / {n} 个页面检查", "opening screen {i} of {n}"), ("fit", "排版，看每页放不放得下", "laying out, does every page fit"), ("doc second pass", "排版，编页码", "laying out, page numbers"),
          ("docx", "写 Word 文件", "writing the Word file"), ("pdf", "写 PDF", "writing the PDF"))


def heard(j: dict, run):
    """`run`, with the engine telling this job which page it is at, and every question to a model written down for it (spend.py)."""
    from .. import budget
    from . import spend

    def tell(where: str, i: int, n: int):
        for end, zh, en in POINTS:
            if where.endswith(end):
                if "stages" not in j:
                    j["say"] = zh.format(i=i, n=n)
                elif s := next((s for s in j["stages"] if s["state"] == "running"), None):
                    s["detail"] = en.format(i=i, n=n)
                return

    def go():
        with budget.hearing(tell), spend.work(**spend.of_job(j)):
            return run()
    return go


def _said(j: dict) -> str:
    """What a job says now: its own words, or the stage that runs."""
    if "stages" not in j:
        return str(j.get("say") or "")
    s = next((s for s in j["stages"] if s["state"] == "running"), None)
    return (s["label"] + (": " + s["detail"] if s.get("detail") else "")) if s else ""


def running(j: dict) -> bool:
    return (j.get("status") or j.get("state")) == "running"


class Watch:
    """tables: {engine: job table}. A table maps id to job and may change under us, so it is copied before it is read."""

    def __init__(self, store: Path, tables: dict[str, dict]):
        self.hist = History(Path(store) / "pace.json")
        self.tables, self.tracks = tables, {}
        self.lock = threading.Lock()
        self.stop = threading.Event()

    @staticmethod
    def kind(engine: str, j: dict) -> str:
        from . import provider
        try:
            who = (provider.direct_model() or provider.which()) if provider.available() else ""
        except Exception:
            who = ""
        return ":".join(str(x) for x in (j.get("engine") or engine, j.get("kind") or j.get("does") or "", who) if x)       # a slow model has times of its own

    def jobs(self):
        for engine, table in self.tables.items():
            for j in list(table.values()):
                yield engine, j

    def sample(self, now: float | None = None) -> int:
        """Look at every job once. Returns how many run."""
        now, n = now or time.time(), 0
        with self.lock:
            for engine, j in self.jobs():
                t = self.tracks.get(j["id"])
                if running(j):
                    n += 1
                    if t is None:
                        t = self.tracks[j["id"]] = Track(self.kind(engine, j), j.get("at") or j.get("created") or now)
                    t.see(_said(j), now)
                elif t is not None:
                    if (j.get("status") or j.get("state")) == "done" and t.steps:
                        self.hist.add(t.kind, now - t.start, [(s[0], s[1] - t.start, None if s[5] is None else s[5] - t.start, pace_of(s[4])) for s in t.steps])
                    del self.tracks[j["id"]]            # a failed run teaches nothing about how long a good one takes
        return n

    def of(self, jid: str) -> dict | None:
        with self.lock:
            t = self.tracks.get(jid)
            if t is None:
                return None
            from . import provider
            ask = provider.asking() if len(self.tracks) == 1 else None       # with two jobs we cannot say whose question it is
            return t.view(self.hist, time.time(), ask)

    def loop(self) -> None:
        while not self.stop.wait(.5 if self.tracks else 1.0):
            try:
                self.sample()
            except Exception as e:              # the watcher may never take the studio down, and never hides why it stopped
                print(f"pace: {type(e).__name__}: {e}")


SEEN = [0.0]                    # when a page that somebody looks at asked last: then no message pops up next to the clock


def now() -> list[dict]:
    """The running jobs with their pace, the oldest first. For the tray icon."""
    if WATCH is None:
        return []
    rows = [(j.get("at") or j.get("created") or 0, j.get("engine") or engine, j["id"]) for engine, j in WATCH.jobs() if running(j)]
    return [{"engine": e, "id": i, "pace": WATCH.of(i)} for _, e, i in sorted(rows)]


def begin(store: Path, tables: dict[str, dict]) -> Watch:
    global WATCH
    if WATCH is not None:
        WATCH.stop.set()
    WATCH = Watch(store, tables)
    threading.Thread(target=WATCH.loop, daemon=True, name="pace").start()
    return WATCH


def add(j: dict) -> dict:
    """The job with its pace, for the page that shows it."""
    if WATCH is None or not running(j):
        return j
    if j["id"] not in WATCH.tracks:
        WATCH.sample()
    return {**j, "pace": WATCH.of(j["id"])}


def make_base(store: Path) -> dict:
    """The typical runs that ship with the program, taken from the measured ones of a store: the last two of every kind, without the model's name."""
    out: dict[str, list] = {}
    for kind, runs in History(Path(store) / "pace.json").runs.items():
        out.setdefault(":".join(kind.split(":")[:2]), []).extend(runs[-2:])
    BASE.write_text(json.dumps(out, ensure_ascii=False, indent=0, sort_keys=True) + "\n", "utf-8")
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != "base":
        raise SystemExit("python -m deck_engine.studio.pace base <store>")
    for k, v in make_base(Path(sys.argv[2])).items():
        print(k, [r["total"] for r in v])
