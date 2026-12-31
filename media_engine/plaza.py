"""The connector to the picture, video and voice models of the plaza the studio is connected to.

Pictures and clips are tasks: POST /videos, then GET /videos/{id} until it is done, then the file. Voice is one
request (POST /audio/speech). Three rules shape this module:

1. Free first. A person may have several keys for the same plaza (autoconnect.SLOTS: free, def, key, max). The keys
   that list the model are tried in that order, and a key that costs money is used only when the caller says it may
   (`paid=True`). Which key answered, and which were passed over and why, is part of the result: never silent.
2. Never pay twice. A submit is repeated only when the plaza certainly did not take it (connection refused, 429,
   503 or a refused key). When it is not certain (a timeout after sending, 502, 504) it stops and says so. The task
   id is handed to the caller the moment it exists, so a closed laptop picks the task up again instead of buying a
   new one.
3. The key stays in the header. It is not logged, stored, returned or left in an error text.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from deck_engine.studio import autoconnect, provider, spend

IMAGE_MODEL = "qwen-image-2.1"
VIDEO_MODEL = "minimax-h3"
VOICE_MODEL = "platform-tts"
VIDEO_SIZES = ("480p-16:9", "576p-16:9", "720p-16:9", "480p-9:16", "720p-9:16")
VOICES = ("知性女声", "沉稳男声", "元气女声", "少年音")
FREE_KEY = "ASCEND_API_FREE"
TASK_ID = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
ART_KEY = re.compile(r"^[a-z]+(_\d{1,2})?$")
MAX_FILE = 400 * 1024 * 1024
_PRICES: dict[str, tuple[float, dict]] = {}


class PlazaError(Exception):
    """Safe to show. `kind`: offline | key | model | refused | failed | unsure | slow | money."""

    def __init__(self, msg: str, kind: str = "failed", task: str | None = None):
        super().__init__(msg)
        self.kind, self.task = kind, task


@dataclass
class Task:
    id: str
    model: str
    key: str                                    # the name of the key, never its value
    passed: list[str] = field(default_factory=list)

    def public(self) -> dict:
        return {"id": self.id, "model": self.model, "key": slot(self.key), "free": self.key == FREE_KEY, "passed": self.passed}


def slot(name: str) -> str:
    return autoconnect.SLOT_OF.get(name, "key")


def base() -> str:
    b = os.environ.get("MEDIA_BASE_URL")
    if not b and provider.which() == "ascend":
        b = provider.direct_config()["base"]
    return (b or provider.DIRECT["ascend"]["base"]).rstrip("/")


def model_id(kind: str) -> str:
    env, default = {"image": ("MEDIA_IMAGE_MODEL", IMAGE_MODEL), "video": ("MEDIA_VIDEO_MODEL", VIDEO_MODEL),
                    "voice": ("MEDIA_VOICE_MODEL", VOICE_MODEL)}[kind]
    return os.environ.get(env) or default


def keys(model: str, paid: bool = True) -> list[str]:
    """Names of the keys to try for this model, free first. A tier the person pinned is the only one used."""
    have = [n for n in autoconnect.SLOTS.values() if os.environ.get(n)]
    pinned = spend.pin() or provider._ASCEND_TIER.get((os.environ.get("ASCEND_API_TIER") or "").strip().upper())
    if pinned:
        have = [n for n in have if n == pinned]
    else:
        try:
            listed = json.loads(os.environ.get("DECK_STUDIO_KEY_REACH") or "{}").get(model) or []
        except (ValueError, AttributeError):
            listed = []
        have = [n for n in have if n in listed] or have
    return have if paid else [n for n in have if n == FREE_KEY]


def ready() -> dict:
    names = [n for n in autoconnect.SLOTS.values() if os.environ.get(n)]
    return {"on": bool(names), "free": FREE_KEY in names, "keys": [slot(n) for n in names],
            "models": {k: model_id(k) for k in ("image", "video", "voice")}}


def _client(timeout: float):
    import httpx
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0), trust_env=os.environ.get("DECK_STUDIO_LLM_PROXY") == "1")


def _why(r, key: str) -> str:
    try:
        j = r.json()
        e = j.get("error") if isinstance(j, dict) else None
        msg = str((e.get("message") if isinstance(e, dict) else e) or (j.get("message") if isinstance(j, dict) else "") or "")
    except ValueError:
        msg = ""
    return (msg.replace(key, "***") if key else msg)[:240]


def _send(path: str, body: dict, model: str, paid: bool, timeout: float):
    """POST over the keys in order. Returns (response, key name, passed over)."""
    import httpx
    names = keys(model, paid)
    if not names:
        if keys(model):
            raise PlazaError("only a free key may be used and none is set: allow a paid key for this job, or add a free key", "money")
        raise PlazaError("no key for the media models: open Connections on the home page and paste one from the model plaza", "key")
    passed: list[str] = []
    with _client(timeout) as c:
        for name in names:
            key, tries = os.environ[name], 0
            while True:
                tries += 1
                spend.go_on()
                t0, turn = time.monotonic(), "retry" if tries > 1 else "key" if passed else "first"
                note = lambda why="": spend.call("ascend", name, model, time.monotonic() - t0, why=why, turn=turn, task=True)      # noqa: B023, E731
                try:
                    r = c.post(base() + path, json=body, headers={"Authorization": f"Bearer {key}"})
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    note("offline")
                    if tries < 3:
                        time.sleep(_pause(tries))
                        continue
                    raise PlazaError("cannot reach the model plaza: connect the VPN or the office network, then try again", "offline") from None
                except httpx.HTTPError:
                    note("unsure")
                    raise PlazaError("the plaza did not confirm the order. It may have taken it, so it is not sent again: look in "
                                     "the plaza's task list first, then try again here", "unsure") from None
                note("" if r.status_code < 300 else str(r.status_code))
                if r.status_code < 300:
                    return r, name, passed
                why = _why(r, key)
                gone = "model_not_found" in r.text or "channel" in why.lower() or "渠道" in why
                if r.status_code in (429, 503) and not gone and tries < 3:
                    time.sleep(_pause(tries))
                    continue
                if r.status_code in (401, 402, 403, 404, 429, 503) or gone:
                    passed.append(f"{slot(name)}: {why or r.status_code}")
                    break
                if r.status_code in (502, 504):
                    raise PlazaError("the plaza's gateway broke off after the order was sent. It may have taken it, so it is not sent "
                                     "again: look in the plaza's task list first", "unsure")
                raise PlazaError(f"the plaza refused the order ({r.status_code}): {why or 'no reason given'}", "refused")
    raise PlazaError(f"no key could use {model}: " + "; ".join(passed), "model")


def _pause(n: int) -> float:
    return float(os.environ.get("MEDIA_BACKOFF") or 2) * n


def submit(body: dict, paid: bool = True) -> Task:
    """Order a picture or a clip. `body` as the plaza takes it: model, prompt, size, n | seconds, first_frame ..."""
    r, name, passed = _send("/videos", body, body["model"], paid, 90)
    try:
        tid = str(r.json().get("id") or "")
    except (ValueError, AttributeError):
        tid = ""
    if not TASK_ID.match(tid):
        raise PlazaError("the plaza took the order but gave no task number: look in the plaza's task list", "unsure")
    return Task(tid, body["model"], name, passed)


def wait(task: Task, every: float = 5, limit: float = 1800, on=None, stop=None) -> dict:
    """Poll until done. A lost connection is not a failure: the task goes on at the plaza."""
    import httpx
    t0, bad = time.monotonic(), 0
    key = os.environ.get(task.key) or ""
    with _client(30) as c:
        while True:
            if stop and stop():
                raise PlazaError("stopped here; the plaza may still finish the task", "slow", task.id)
            try:
                r = c.get(f"{base()}/videos/{task.id}", headers={"Authorization": f"Bearer {key}"})
                if r.status_code in (401, 403, 404):
                    raise PlazaError(f"the plaza no longer shows this task ({r.status_code})", "failed", task.id)
                j = r.json() if r.status_code == 200 else None
                bad = 0 if isinstance(j, dict) else bad + 1
            except (httpx.HTTPError, ValueError):
                j, bad = None, bad + 1
            if j:
                if j.get("status") == "completed":
                    return j
                if j.get("status") == "failed":
                    e = j.get("error") or {}
                    raise PlazaError("the plaza could not make it: " + str(e.get("message") if isinstance(e, dict) else e)[:240], "failed", task.id)
                if on:
                    on(str(j.get("status") or "running"), int(time.monotonic() - t0))
            if bad >= 12:
                raise PlazaError("lost the plaza while waiting; the task goes on there and can be picked up again", "slow", task.id)
            if time.monotonic() - t0 > limit:
                raise PlazaError(f"not ready after {int(limit / 60)} min; it can be picked up again", "slow", task.id)
            time.sleep(every)


KINDS = {"png": (b"\x89PNG", b"\xff\xd8\xff", b"RIFF"), "mp4": (b"",)}


def _get_file(c, url: str, key: str, out: Path, kind: str) -> Path:
    tmp = out.with_suffix(out.suffix + ".part")
    with c.stream("GET", url, headers={"Authorization": f"Bearer {key}"}, follow_redirects=True) as r:
        if r.status_code != 200:
            raise PlazaError(f"the finished file did not download ({r.status_code})", "slow")
        n = 0
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                n += len(chunk)
                if n > MAX_FILE:
                    raise PlazaError("the finished file is too large", "failed")
                f.write(chunk)
    head = tmp.open("rb").read(16)
    ok = head.startswith(KINDS["png"]) if kind == "png" else head[4:8] == b"ftyp"
    if not ok:                              # a login page saved as .png is worse than an error
        tmp.unlink(missing_ok=True)
        raise PlazaError("what came back is not a " + ("picture" if kind == "png" else "video") + " (a login or proxy page?)", "failed")
    tmp.replace(out)
    return out


def fetch(task: Task, folder: Path, stem: str, kind: str = "png") -> list[Path]:
    """Download what the task made: one file, or every picture of a batch."""
    import httpx
    folder.mkdir(parents=True, exist_ok=True)
    key = os.environ.get(task.key) or ""
    for attempt in range(4):
        try:
            with _client(600) as c:
                found: list[str] = []
                if kind == "png":
                    r = c.get(f"{base()}/tasks/{task.id}/artifacts", headers={"Authorization": f"Bearer {key}"})
                    rows = (r.json().get("artifacts") or []) if r.status_code == 200 else []
                    found = sorted({str(a.get("key")) for a in rows if isinstance(a, dict) and ART_KEY.match(str(a.get("key") or "")) and "_" in str(a["key"])},
                                   key=lambda k: int(k.rsplit("_", 1)[1]))
                if len(found) > 1:
                    return [_get_file(c, f"{base()}/tasks/{task.id}/artifacts/{k}/content", key, folder / f"{stem}-{i}.png", kind) for i, k in enumerate(found)]
                return [_get_file(c, f"{base()}/videos/{task.id}/content", key, folder / f"{stem}-0.{kind}", kind)]
        except (httpx.HTTPError, ValueError):
            if attempt == 3:
                raise PlazaError("the finished file did not download; it can be picked up again", "slow", task.id) from None
            time.sleep(_pause(attempt + 1))
        except PlazaError as e:
            e.task = task.id
            if e.kind != "slow" or attempt == 3:
                raise
            time.sleep(_pause(attempt + 1))
    raise AssertionError("unreachable")


def speak(text: str, out: Path, voice: str = VOICES[0], speed: float = 1.0, paid: bool = True) -> dict:
    r, name, passed = _send("/audio/speech", {"model": model_id("voice"), "input": text, "voice": voice, "speed": speed, "response_format": "wav"},
                            model_id("voice"), paid, 300)
    if r.content[:4] != b"RIFF":
        raise PlazaError("what came back is not a sound file", "failed")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(r.content)
    return {"key": slot(name), "free": name == FREE_KEY, "passed": passed}


# ---------------------------------------------------------------- money

def prices(timeout: float = 6.0) -> dict[str, float]:
    """{model: price of one unit} from the plaza's own list (a picture, a second of video). {} when it cannot be read:
    the page then says the price is not known. MEDIA_PRICE_IMAGE / _VIDEO, typed by the person, win."""
    out: dict[str, float] = {}
    b = base()
    hit = _PRICES.get(b)
    if hit and time.monotonic() - hit[0] < 600:
        out = dict(hit[1])
    elif ready()["on"]:
        try:
            with _client(timeout) as c:
                for m in c.get(re.sub(r"/v\d+$", "", b) + "/api/pricing").json().get("data") or []:
                    if isinstance(m, dict) and m.get("quota_type") == 1 and isinstance(m.get("model_price"), (int, float)):
                        out[str(m.get("model_name"))] = float(m["model_price"])
        except Exception:                       # an extra: the job works without it
            pass
        _PRICES[b] = (time.monotonic(), dict(out))
    for kind in ("image", "video"):
        v = os.environ.get(f"MEDIA_PRICE_{kind.upper()}")
        try:
            if v:
                out[model_id(kind)] = float(v)
        except ValueError:
            pass
    return out


def estimate(kind: str, units: float) -> dict:
    """What a job would cost. `cost` is None when the price is not known; `free` when the first key tried is the free one."""
    p = prices().get(model_id(kind))
    names = keys(model_id(kind))
    return {"kind": kind, "units": units, "unit_price": p, "cost": None if p is None else round(p * units, 2),
            "first_key": slot(names[0]) if names else None, "free": bool(names) and names[0] == FREE_KEY}
