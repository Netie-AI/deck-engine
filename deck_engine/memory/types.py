"""Typed memories, scopes and the schema every write must pass.

A memory is one fact with a type, a scope, a subject key (so a newer line can replace an older one),
importance, and a validity window. Folded rows point at an existing learning store and never copy
that store's payload.
"""
from __future__ import annotations

import re
import time

TYPES = (
    "preference",   # how the person wants things made
    "style",        # look, pack, palette, form taste
    "correction",   # a fix they had to give
    "fact",         # a project fact
    "person",       # who does what
    "word",         # what their words stand for
    "open",         # still undecided
    "form",         # a folded form-bank page
    "lesson",       # a check that broke before
    "pick",         # a form or look they kept
    "edit",         # a change they made by hand
    "delete",       # something they threw away
    "session",      # this chat only
)
SCOPES = ("user", "project", "session")
OPS = ("add", "update", "delete", "none")
# old work-memory kinds -> new types
KIND_TO_TYPE = {"me": "preference", "how": "preference", "fact": "fact", "people": "person",
                "word": "word", "open": "open", "habit": "preference"}
TYPE_TO_KIND = {"preference": "how", "style": "how", "correction": "how", "fact": "fact",
                "person": "people", "word": "word", "open": "open", "form": "how", "lesson": "how",
                "pick": "how", "edit": "how", "delete": "how", "session": "fact"}
LONG = 400
ID_OK = re.compile(r"^[A-Za-z0-9:_-]{4,80}$")


class MemoryError(ValueError):
    """A write the store refuses: bad type, empty text, a secret, a missing id."""


def now() -> float:
    return time.time()


def clean_text(text: str, n: int = LONG) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip(" \t,.;:，。；：")
    return t[:n]


def flat(text: str) -> str:
    return re.sub(r"\W+", "", str(text or "")).lower()


def subject_of(text: str, given: str = "") -> str:
    """A short key for 'the same thing'. Given wins; else the first few content words."""
    s = clean_text(given, 80).lower()
    if s:
        return s
    words = re.findall(r"[\u3400-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]{2,}", text or "")
    return " ".join(w.lower() for w in words[:6])[:80]


def check_type(t: str) -> str:
    t = str(t or "").strip().lower()
    if t not in TYPES:
        raise MemoryError(f"unknown memory type '{t}'")
    return t


def check_scope(s: str) -> str:
    s = str(s or "user").strip().lower()
    if s not in SCOPES:
        raise MemoryError(f"unknown memory scope '{s}'")
    return s


def check_id(i: str) -> str:
    i = str(i or "")
    if not ID_OK.match(i):
        raise MemoryError("bad memory id")
    return i


def as_kind(typ: str, scope: str) -> str:
    if scope == "user" and typ == "preference":
        return "how"
    return TYPE_TO_KIND.get(typ, "fact")


def from_kind(kind: str, project: bool) -> tuple[str, str]:
    typ = KIND_TO_TYPE.get(str(kind or ""), "fact" if project else "preference")
    if not project and typ not in ("preference", "style", "correction"):
        typ = "preference"
    return typ, ("project" if project else "user")
