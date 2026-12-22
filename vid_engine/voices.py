"""Which voice reads a film. The plaza's voice goes through `media_engine.plaza` (free key first; a key that costs
money only inside `allow_paid(True)`, which the router opens when the person ticked it for this job). Kokoro is used
when it is installed. With neither, the film has captions and no voice: never a made-up humming in its place."""
from __future__ import annotations

import contextlib
import contextvars
import tempfile
import wave
from pathlib import Path

import numpy as np

_PAID: contextvars.ContextVar[bool] = contextvars.ContextVar("film_paid_voice", default=False)
_SAID: contextvars.ContextVar[list | None] = contextvars.ContextVar("film_voice_notes", default=None)
PREFIX = "plaza:"


@contextlib.contextmanager
def allow_paid(yes: bool):
    a, b = _PAID.set(bool(yes)), _SAID.set([])
    try:
        yield
    finally:
        _PAID.reset(a)
        _SAID.reset(b)


def notes() -> list[str]:
    return list(_SAID.get() or [])


def say(msg: str) -> None:
    got = _SAID.get()
    if got is not None and msg not in got:
        got.append(msg)


def _plaza() -> dict:
    try:
        from media_engine import plaza
        return {**plaza.ready(), "voices": list(plaza.VOICES)}
    except Exception:
        return {"on": False, "free": False, "voices": []}


def state() -> dict:
    """{ready, voices: [{id, label, paid}], en, zh}"""
    from . import audio
    p, out = _plaza(), []
    if p["on"]:
        out += [{"id": PREFIX + v, "label": v, "paid": not p["free"]} for v in p["voices"]]
    kokoro = audio.kokoro_ready()
    if kokoro:
        out += [{"id": v["id"], "label": v["label"], "paid": False} for v in audio.KOKORO_VOICES.values() if v["id"] != "none"]
    if p["on"]:
        en = "Voice from the model plaza, " + ("free key first" if p["free"] else "paid key: tick the box to allow it")
        zh = "配音用模型广场，" + ("先用免费 key" if p["free"] else "只有付费 key，要勾选才会用")
    elif kokoro:
        en, zh = "Voice by Kokoro on this computer", "配音用本机的 Kokoro"
    else:
        en = "No voice: add a plaza key on the home page under Connections. Films get captions and music"
        zh = "没有配音：在首页「连接」里填平台 key 即可。现在的片子有字幕和音乐"
    return {"ready": bool(out), "voices": out, "en": en, "zh": zh}


def speak(text: str, voice: str, speed: float, sr: int) -> np.ndarray | None:
    """One line from the plaza at `sr`, or None with the reason noted."""
    from media_engine import plaza
    with tempfile.TemporaryDirectory(prefix="film-voice-") as d:
        f = Path(d) / "line.wav"
        try:
            plaza.speak(text, f, voice.removeprefix(PREFIX), speed, paid=_PAID.get())
            with wave.open(str(f), "rb") as w:
                rate, ch, width, raw = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())
        except plaza.PlazaError as e:
            say(str(e))
            return None
        except (wave.Error, EOFError, OSError):
            say("what came back is not a readable sound file")
            return None
    if width != 2:
        say("the voice came back in a sound format this program does not read")
        return None
    a = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a[:a.size // ch * ch].reshape(-1, ch).mean(axis=1)
    if rate != sr and a.size > 1:
        a = np.interp(np.linspace(0, a.size - 1, max(1, round(a.size * sr / rate))), np.arange(a.size), a).astype(np.float32)
    return a
