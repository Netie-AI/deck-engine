"""What the studio remembers. Two shelves: about the person (used in every project) and about one project (used only there).

An entry is one plain sentence with where it came from. A newer entry that says something else about the same thing takes the
place of the old one, which stays readable as history. Facts from papers are not copied here: they stay in the papers, with
their line, and are read from there. Nothing that looks like a key, a password or an ID number is ever kept.
"""
from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

KINDS = {"me": "关于我", "how": "做法和偏好", "fact": "项目情况", "people": "人和分工", "word": "叫法", "open": "还没定的"}
MINE = ("me", "how")                    # what may stand on the shelf of the person
MOST, LONG = 120, 200
SECRET = re.compile(r"(?:api[ _-]?key|token|password|passwd|密码|口令|密钥|secret)\s*(?:是|为|[:：=])?\s*\S{4,}|\bsk-[A-Za-z0-9_-]{8,}|\b[A-Za-z0-9+/_-]{32,}\b|(?<!\d)\d{17}[\dXx](?!\d)|(?<!\d)(?:\d[ -]?){15,18}\d(?!\d)|\b[STFGM]\d{7}[A-Z]\b", re.I)
KEEP = re.compile(r"(?:^|[。；;\n，,])\s*(?:请)?(?:帮我)?(?:记住|记一下|记得|remember(?: that)?)[，,:： ]*([^。；;\n]{4,160})|(?:^|[。；;\n])\s*((?:以后|今后|每次|所有(?:的)?(?:胶片|文档|报告)|always|from now on)[^。；;\n]{4,160})", re.I)

LEARN = """You keep the memory of a work assistant. You read what a person said while a file was made and note what will still be true and useful next month, in another chat.
Keep: who they are and what they do (me); how they want things made, a correction they had to give (how); decisions, scope, dates, names of the project (fact); who does what (people); what their words stand for (word); what is open and who settles it (open).
Leave out: the task itself, who one file is for and how long it may take, a wish about one page or one file (it is a habit only when they say always, every time, from now on, or ask for the same thing twice), wording, praise, moods, health, money of a person, anything about private life, keys, passwords, ID numbers, everything the papers already say, everything the assistant said.
"for": "me" only for who they are and for habits they stated as habits; everything else is "project".
One sentence each, at most 60 characters in Chinese or 20 words, in the language they used. At most 5; none is a good answer.
"replaces": the id of a known entry that is now out of date, else "".
JSON only: {"notes": [{"for": "project", "kind": "how", "text": "", "replaces": ""}]}"""


def _path(store: Path, pdir: Path | None) -> Path:
    return (pdir or store / "work") / "memory.json"


def _load(f: Path) -> list[dict]:
    try:
        return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return []


def _save(f: Path, items: list[dict]) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_suffix(".tmp")
    t.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    t.replace(f)


def read(store: Path, pdir: Path | None = None, old: bool = False) -> list[dict]:
    got = _load(_path(store, pdir))
    return [x for x in got if old or not x.get("old")]


def _flat(t: str) -> str:
    return re.sub(r"\W", "", t).lower()


def add(store: Path, pdir: Path | None, kind: str, text: str, by: str = "said", where: str = "", replaces: str = "") -> dict | None:
    """Keeps one sentence. None when it is known already, too short, or something that must not be kept."""
    text = re.sub(r"\s+", " ", str(text)).strip(" ，,。.;；")[:LONG]
    if len(text) < 4 or SECRET.search(text):
        return None
    f = _path(store, pdir)
    items = _load(f)
    kind = kind if kind in KINDS and (pdir or kind in MINE) else "fact" if pdir else "how"
    if any(_flat(x["text"]) == _flat(text) and not x.get("old") for x in items):
        return None
    x = {"id": secrets.token_hex(4), "kind": kind, "text": text, "by": by, "where": where[:80], "at": time.time()}
    for y in items:
        if y["id"] == replaces and not y.get("old"):
            y["old"] = x["id"]
    items.append(x)
    live = [y for y in items if not y.get("old")]
    if len(live) > MOST:                                    # learned lines give way before said ones, oldest first
        gone = min(live, key=lambda y: (y["by"] == "said", y["at"]))
        items.remove(gone)
    _save(f, items)
    return x


def change(store: Path, pdir: Path | None, i: str, text: str) -> dict | None:
    f = _path(store, pdir)
    items = _load(f)
    for x in items:
        if x["id"] == i:
            t = re.sub(r"\s+", " ", text).strip()[:LONG]
            if len(t) < 2 or SECRET.search(t):
                raise ValueError("这句不能记：太短，或者像密码、密钥、证件号")
            x.update(text=t, by="said", at=time.time())
            _save(f, items)
            return x
    return None


def drop(store: Path, pdir: Path | None, i: str) -> bool:
    f = _path(store, pdir)
    items = _load(f)
    left = [x for x in items if x["id"] != i]
    _save(f, left)
    return len(left) < len(items)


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


def shown(store: Path, pdir: Path | None, most: int = 1800, skip=()) -> list[dict]:
    """The memory entries that told() would put in a prompt, in the same order."""
    skip, out, size = set(skip or ()), [], 0
    for d in ([pdir, None] if pdir else [None]):
        for x in sorted(read(store, d), key=lambda x: (x["by"] != "said", -x["at"])):
            if x["id"] in skip:
                continue
            line = f"- {KINDS[x['kind']]}：{x['text']}"
            if size + len(line) > most:
                break
            out.append({**x, "for": "project" if d else "me"})
            size += len(line)
    return out


def told(store: Path, pdir: Path | None, most: int = 1800, skip=()) -> str:
    """The memory as lines for a prompt: what they said before what was learned, new before old, within a size."""
    return "\n".join(f"- {KINDS[x['kind']]}：{x['text']}" for x in shown(store, pdir, most, skip))


def learn(store: Path, pdir: Path | None, said: list[str], ask, where: str = "") -> list[dict]:
    """After a talk: at most five lines worth keeping. Only the person's own words are read, never a paper or an answer."""
    words = "\n".join(f"- {t}" for t in said if t.strip())[-6000:]
    if len(words) < 12:
        return []
    known = "\n".join(f"{x['id']} [{'me' if d is None else 'project'}] {x['text']}" for d in ([None, pdir] if pdir else [None]) for x in read(store, d)[-60:])
    got = ask(LEARN, f"Known already:\n{known or 'nothing'}\n\nWhat the person said:\n{words}", "notes").get("notes") or []
    out = []
    for x in got[:5]:
        if not isinstance(x, dict):
            continue
        d = None if x.get("for") == "me" or not pdir else pdir
        y = add(store, d, str(x.get("kind")), str(x.get("text") or ""), "learned", where, str(x.get("replaces") or ""))
        if y:
            out.append({**y, "for": "me" if d is None else "project"})
    return out
