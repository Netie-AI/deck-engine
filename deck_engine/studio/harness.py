"""The run harness: how every studio job (app, deck, doc, exports) is carried out, the way a coding agent
works a task. Studied from how Cursor and Claude Code drive models (docs/HARNESS.md):

1. Steps, one at a time. A job is a list of named steps; each step's output is saved to
   <store>/runs/<run>/state.json the moment it finishes, so a crash, a closed laptop or a dropped API
   picks up at the step that did not finish (resume), never from the start.
2. Persistent memory. The first answer's failed checks go to lessons.py and lead the next prompt of the
   same kind; the run journal (journal.jsonl) keeps every attempt, score and route for review.
3. Retry. A transient failure (timeout, connection, 429, 5xx, a reply that is not JSON) is retried with
   backoff (1, 2, 4 s ...); a hard failure (bad key, refused content) stops with the reason, never silently.
4. Score until good. A step may have a check (output -> score 0-100 and issues) and a repair
   (output, issues -> new output). Repair rounds run until the score reaches the target or the rounds
   run out; the best output is kept, and a step that ends below target is marked `below_target`, so
   the caller cannot ship it as if it passed.
5. Route by job. Each step names a route (fast, strong, vision); routes map to models
   (DECK_STUDIO_ROUTE_FAST / _STRONG / _VISION; defaults for the Ascend plaza: deepseek-v4.1-flash,
   qwen4-35b-a3b, qwen3.8-27b). Small, checked jobs (pick options, fill slots) go fast; repairs that failed
   once on fast go strong.
6. Verify last. The final step re-reads what was produced (numbers against rows, files open, pictures look
   right) and its result is the run's verdict.

The harness calls a model only through provider.complete, so the security line holds: company content goes
to the provider the studio is set to (ascend for company work), nothing else.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROUTES = {"fast": ("DECK_STUDIO_ROUTE_FAST", "deepseek-v4.1-flash"),
          "strong": ("DECK_STUDIO_ROUTE_STRONG", "qwen4-35b-a3b"),
          "vision": ("DECK_STUDIO_ROUTE_VISION", "qwen3.8-27b")}
TRANSIENT = ("timeout", "timed out", "connection", "temporar", "429", "502", "503", "504", "rate", "overloaded",
             "reset", "unavailable", "not json", "jsondecode")


def store() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def transient(e: BaseException) -> bool:
    if not getattr(e, "again", True):           # every key and model was tried already
        return False
    if getattr(e, "retryable", False):
        return True
    s = f"{type(e).__name__} {e}".lower()
    return any(t in s for t in TRANSIENT)


@contextlib.contextmanager
def route(name: str):
    """Use the model of this route for the calls inside (direct providers only; OpenVault and Cursor route
    by role on their side)."""
    env, default = ROUTES.get(name, ROUTES["fast"])
    want = os.environ.get(env) or (default if os.environ.get("DECK_STUDIO_PROVIDER", "").lower() in ("", "ascend")
                                   and any(os.environ.get(k) for k in ("ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE"))
                                   else None)
    old, back = os.environ.get("DECK_STUDIO_LLM_MODEL"), os.environ.get("DECK_STUDIO_LLM_FALLBACK")
    if want:
        os.environ["DECK_STUDIO_LLM_MODEL"] = want
        if old and old != want and back is not None:        # the model everything else runs on is the first to step in
            os.environ["DECK_STUDIO_LLM_FALLBACK"] = ",".join([old, *[m for m in back.split(",") if m and m != old]])
    try:
        yield want
    finally:
        if want:
            if back is not None:
                os.environ["DECK_STUDIO_LLM_FALLBACK"] = back
            if old is None:
                os.environ.pop("DECK_STUDIO_LLM_MODEL", None)
            else:
                os.environ["DECK_STUDIO_LLM_MODEL"] = old


def asker(route_name: str = "fast", role: str = "studio", max_tokens: int = 4000):
    """ask(prompt) -> text on the given route, or None when no model is set up (callers fall back to rules)."""
    try:
        from . import provider
        if not provider.available():
            return None
    except Exception:
        return None

    def ask(prompt: str, system: str = "") -> str:
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        with route(route_name):
            text, _u = provider.complete(role, msgs, max_tokens=max_tokens)
        return text
    ask.route = route_name
    return ask


@dataclass
class Step:
    name: str
    status: str = "todo"            # todo | done | below_target | failed
    attempts: int = 0
    rounds: int = 0
    score: float | None = None
    issues: list = field(default_factory=list)
    output: Any = None
    secs: float = 0.0


class Run:
    def __init__(self, kind: str, key: str | dict, root: Path | None = None, log: Callable = print):
        """kind: app|deck|doc|export; key: what makes two runs the same job (the request), hashed."""
        k = key if isinstance(key, str) else json.dumps(key, sort_keys=True, ensure_ascii=False, default=str)
        self.id = f"{kind}-{hashlib.sha256(k.encode()).hexdigest()[:12]}"
        self.kind = kind
        self.dir = (root or store()) / "runs" / self.id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_f = self.dir / "state.json"
        self.journal_f = self.dir / "journal.jsonl"
        self.log = log
        st = json.loads(self.state_f.read_text("utf-8")) if self.state_f.exists() else {}
        self.steps: dict[str, Step] = {n: Step(**s) for n, s in (st.get("steps") or {}).items()}

    # ------------------------------------------------------------------ persistence
    def _save(self):
        tmp = self.state_f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"id": self.id, "kind": self.kind, "steps": {n: s.__dict__ for n, s in self.steps.items()}},
                                  ensure_ascii=False, default=str, indent=1), "utf-8")
        tmp.replace(self.state_f)

    def note(self, **kw):
        with self.journal_f.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 1), **kw}, ensure_ascii=False, default=str) + "\n")

    # ------------------------------------------------------------------ one step
    def step(self, name: str, fn: Callable[[], Any], *, check: Callable[[Any], tuple[float, list]] | None = None,
             repair: Callable[[Any, list], Any] | None = None, target: float = 100, rounds: int = 2,
             retries: int = 3, backoff: float = 1.0, route_name: str = "fast", escalate: bool = True,
             fresh: bool = False, lessons_kind: str | None = None) -> Any:
        s = self.steps.get(name)
        if s and s.status == "done" and not fresh:      # below_target and failed steps run again
            self.log(f"[{name}] resumed from the saved run ({s.status})")
            return s.output
        s = Step(name)
        self.steps[name] = s
        t0 = time.time()
        out = self._try(s, fn, retries, backoff, route_name)
        if check is None:
            s.status, s.output = "done", out
        else:
            score, issues = check(out)
            best = (score, out, issues)
            s.score, s.issues = score, issues
            if lessons_kind:
                try:
                    from . import lessons
                    lessons.record(lessons_kind, [i if isinstance(i, dict) else {"severity": "fail", "rule": str(i)[:60], "msg": str(i)}
                                                  for i in issues])
                except Exception:
                    pass
            self.note(step=name, round=0, score=score, issues=len(issues), route=route_name)
            r = 0
            while best[0] < target and repair and r < rounds:
                r += 1
                rname = "strong" if (escalate and r >= 2) else route_name
                cand = self._try(s, lambda: repair(best[1], best[2]), retries, backoff, rname)
                sc, iss = check(cand)
                self.note(step=name, round=r, score=sc, issues=len(iss), route=rname)
                self.log(f"[{name}] repair round {r} on {rname}: {best[0]:.0f} -> {sc:.0f}")
                if sc >= best[0]:
                    best = (sc, cand, iss)
            s.rounds = r
            s.score, s.output, s.issues = best[0], best[1], best[2]
            s.status = "done" if best[0] >= target else "below_target"
        s.secs = round(time.time() - t0, 1)
        self._save()
        self.log(f"[{name}] {s.status}" + (f" score {s.score:.0f}" if s.score is not None else "") + f" in {s.secs}s")
        return s.output

    def _try(self, s: Step, fn, retries: int, backoff: float, route_name: str):
        last = None
        for a in range(retries + 1):
            s.attempts += 1
            try:
                with route(route_name):
                    return fn()
            except Exception as e:   # noqa: BLE001  (a harness must see every failure)
                last = e
                self.note(step=s.name, attempt=a + 1, error=f"{type(e).__name__}: {str(e)[:300]}")
                if not transient(e) or a == retries:
                    s.status = "failed"
                    s.issues = [f"{type(e).__name__}: {str(e)[:300]}"]
                    self._save()
                    raise
                wait = backoff * (2 ** a)
                self.log(f"[{s.name}] {type(e).__name__}: retry {a + 1}/{retries} in {wait:.0f}s")
                time.sleep(wait)
        raise last  # pragma: no cover

    # ------------------------------------------------------------------ verdict
    def verdict(self) -> dict:
        st = {n: s.status for n, s in self.steps.items()}
        return {"run": self.id, "ok": all(v == "done" for v in st.values()), "steps": st,
                "below_target": [n for n, v in st.items() if v == "below_target"],
                "scores": {n: s.score for n, s in self.steps.items() if s.score is not None}, "folder": str(self.dir)}


def trace(e: BaseException) -> str:
    return "".join(traceback.format_exception_only(type(e), e)).strip()
