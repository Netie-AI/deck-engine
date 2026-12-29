"""What the studio remembers. Compatibility shelf over deck_engine.memory.

Two scopes stay: the person (every project) and one project. The store is the shared SQLite memory;
this module keeps the old read/add/told/learn shapes so chats, tests and the front page keep working.
Facts from papers stay in the papers. Nothing that looks like a key, a password or an ID number is kept.
"""
from __future__ import annotations

import re
from pathlib import Path

from deck_engine.memory import MemoryError, open as open_memory
from deck_engine.memory.extract import ASK as LEARN_NEW, KEEP
from deck_engine.memory.secrets import SECRET
from deck_engine.memory.types import LONG, from_kind

KINDS = {"me": "关于我", "how": "做法和偏好", "fact": "项目情况", "people": "人和分工", "word": "叫法", "open": "还没定的"}
MINE = ("me", "how")
MOST = 120

LEARN = LEARN_NEW


def _mem(store: Path):
    return open_memory(store)


def _pid(pdir: Path | None) -> str:
    return pdir.name if pdir else ""


def _old(row: dict) -> dict:
    """A memory row in the shape the front page already reads."""
    kind = row.get("kind") or "fact"
    if row.get("scope") == "user" and row.get("type") == "preference":
        kind = "me" if re.search(r"我(?:是|叫)|i am |my name", row.get("text") or "", re.I) else "how"
    return {"id": row["id"], "kind": kind if kind in KINDS else "fact", "text": row["text"],
            "by": row.get("by") or "learned", "where": row.get("where") or "", "at": row.get("at") or row.get("updated") or 0}


def read(store: Path, pdir: Path | None = None, old: bool = False) -> list[dict]:
    m = _mem(store)
    if pdir:
        rows = m.live(scope="project", scope_id=_pid(pdir))
    else:
        rows = m.live(scope="user", scope_id="")
    # folded form/taste/lesson lines stay on the map; the old shelf listed only talk memory
    rows = [r for r in rows if not r.get("folded")]
    return [_old(r) for r in rows]


def add(store: Path, pdir: Path | None, kind: str, text: str, by: str = "said", where: str = "", replaces: str = "") -> dict | None:
    """Keeps one sentence. None when it is known already, too short, or something that must not be kept."""
    text = re.sub(r"\s+", " ", str(text)).strip(" ，,。.;；")[:LONG]
    if len(text) < 4 or SECRET.search(text):
        return None
    kind = kind if kind in KINDS and (pdir or kind in MINE) else "fact" if pdir else "how"
    typ, scope = from_kind(kind, bool(pdir))
    if kind == "me":
        typ = "preference"
    got = _mem(store).write(text, typ=typ, scope=scope, scope_id=_pid(pdir),
                            importance=0.85 if by == "said" else 0.55,
                            provenance={"by": by, "where": where[:80]}, replace=replaces)
    return _old(got) if got else None


def change(store: Path, pdir: Path | None, i: str, text: str) -> dict | None:
    try:
        got = _mem(store).edit(i, text)
    except MemoryError as e:
        if "no such memory" in str(e):
            return None
        raise ValueError("这句不能记：太短，或者像密码、密钥、证件号") from None
    return _old(got) if got else None


def drop(store: Path, pdir: Path | None, i: str) -> bool:
    try:
        return _mem(store).forget(i)
    except MemoryError:
        return False


def heard(store: Path, pdir: Path | None, text: str, where: str = "") -> list[dict]:
    """What the person asks to keep in so many words ("记住 ...", "以后都 ..."): kept at once, no model."""
    out = []
    for m in KEEP.finditer(text):
        t = (m[1] or m[2] or "").strip()
        wide = bool(re.search(r"以后|今后|每次|所有|always|from now on|我(?:是|叫|的(?:名字|部门|工号|岗位))", m[0], re.I))
        x = add(store, None if wide or not pdir else pdir, "me" if re.search(r"我(?:是|叫|的)", t) else "how" if wide else "fact", t, "said", where)
        if x:
            out.append({**x, "for": "me" if wide or not pdir else "project"})
    return out


def told(store: Path, pdir: Path | None = None, most: int = 1800, query: str = "") -> str:
    """The memory as lines for a prompt, ranked, within a size."""
    budget = max(40, most // 3)
    text = _mem(store).prompt(query, project=_pid(pdir), budget=budget)
    # prompt() adds a heading; the old callers expect bare lines
    lines = [ln[2:] if ln.startswith("- ") else ln for ln in text.splitlines() if ln.startswith("- ")]
    out, size = [], 0
    for ln in lines:
        if size + len(ln) > most:
            break
        out.append("- " + ln)
        size += len(ln)
    return "\n".join(out)


def learn(store: Path, pdir: Path | None, said: list[str], ask, where: str = "") -> list[dict]:
    """After a talk: at most five lines worth keeping. Only the person's own words are read."""
    words = "\n".join(f"- {t}" for t in said if t.strip())[-6000:]
    if len(words) < 12:
        return []

    def wrapped(system, user):
        try:
            return ask(system, user, "notes")
        except TypeError:
            return ask(system, user)

    got = _mem(store).extract(words, ask=wrapped, project=_pid(pdir),
                              provenance={"by": "learned", "where": where[:80]})
    out = []
    for y in got:
        if y.get("op") == "delete":
            continue
        out.append({**_old(y), "for": "me" if y.get("scope") == "user" else "project"})
    return out
