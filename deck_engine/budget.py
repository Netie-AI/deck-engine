"""A wall-clock budget for one render (server mode). The API opens it when a request gets its render
slot; the engine checks it between stages and per slide, so no request holds a slot without limit.
The CLI opens none, so check() does nothing there. The same check points tell whoever listens how far the render is."""
from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager

_DEADLINE: contextvars.ContextVar[tuple[float, float] | None] = contextvars.ContextVar("deck_engine_budget", default=None)

_HEAR: contextvars.ContextVar = contextvars.ContextVar("deck_engine_hearing", default=None)


class RenderTimeout(RuntimeError):
    def __init__(self, seconds: float, where: str):
        super().__init__(f"the render took longer than its {seconds:g} s budget (stopped at {where}); "
                         "split the deck, or show fewer rows per table")
        self.seconds, self.where = seconds, where


@contextmanager
def budget(seconds: float):
    """seconds <= 0: no budget."""
    token = _DEADLINE.set((time.monotonic() + seconds, seconds) if seconds and seconds > 0 else None)
    try:
        yield
    finally:
        _DEADLINE.reset(token)


@contextmanager
def hearing(tell):
    """tell(where, i, n) is called at every check point inside: which page of how many. The studio shows it while it works."""
    token = _HEAR.set(tell)
    try:
        yield
    finally:
        _HEAR.reset(token)


def check(where: str, i: int = 0, n: int = 0) -> None:
    if hear := _HEAR.get():
        hear(where, i, n)
    d = _DEADLINE.get()
    if d is not None and time.monotonic() > d[0]:
        raise RenderTimeout(d[1], where)
