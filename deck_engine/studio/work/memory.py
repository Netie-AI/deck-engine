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


def papers_ok() -> bool:
    """Company-paper lines may go to a model only on the intranet provider."""
    try:
        from intake.reach import check
        return bool(check()[0])
    except Exception:
        return False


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


ALWAYS = re.compile(r"以后都|今后都|每次都|一直这样|always|from now on|keep (?:this|it)", re.I)
ONCE = re.compile(r"只这一次|仅这一次|这次就好|only this time|just this once", re.I)


def _rule_of(row: dict) -> str:
    return str((row.get("provenance") or {}).get("rule") or row.get("text") or "")


def correct(store: Path, pdir: Path | None, *, before: str, after: str, rule: str, where: str = "") -> dict | None:
    """Keep a correction: before, after, and one plain rule. Default keep is only this time.
    The same rule a second time becomes always."""
    rule = re.sub(r"\s+", " ", str(rule or "")).strip(" ，,。.;；")[:LONG]
    before, after = str(before or "")[:200], str(after or "")[:200]
    if len(rule) < 4 or SECRET.search(rule) or SECRET.search(before) or SECRET.search(after):
        return None
    m = _mem(store)
    scope, sid = ("project", _pid(pdir)) if pdir else ("user", "")
    same = None
    for r in m.live(scope=scope, scope_id=sid, typ="correction"):
        if flat_rule(_rule_of(r)) == flat_rule(rule):
            same = r
            break
    keep = "always" if same else "once"
    text = rule if keep == "once" else f"Always: {rule}"
    got = m.write(text, typ="correction", scope=scope, scope_id=sid, subject=flat_rule(rule)[:80],
                  importance=0.95 if keep == "always" else 0.5,
                  provenance={"by": "said", "where": where[:80], "before": before, "after": after,
                              "rule": rule, "keep": keep})
    if not got and same:
        got = same
    if got and keep == "always":
        got = m.patch_prov(got["id"], keep="always", before=before, after=after, rule=rule)
        if same and same["id"] != got["id"]:
            try:
                m.patch_prov(same["id"], keep="always")
            except MemoryError:
                pass
    if not got:
        return None
    out = _old(got)
    out.update({"before": before, "after": after, "rule": rule, "keep": (got.get("provenance") or {}).get("keep") or keep,
                "for": "project" if pdir else "me", "ask": keep != "always"})
    return out


def flat_rule(text: str) -> str:
    return re.sub(r"\W+", "", str(text or "")).lower()


def keep(store: Path, pdir: Path | None, i: str, how: str) -> dict | None:
    """only this time (once) or always. always is what later files follow."""
    how = "always" if how == "always" else "once"
    m = _mem(store)
    try:
        row = m.get(i)
    except MemoryError:
        return None
    if not row or row.get("gone") or row.get("type") != "correction":
        return None
    rule = _rule_of(row)
    text = f"Always: {rule}" if how == "always" else rule
    got = m.patch_prov(i, keep=how)
    if text != got["text"]:
        try:
            got = m.edit(i, text)
            got = m.patch_prov(got["id"], keep=how, rule=rule,
                               before=(row.get("provenance") or {}).get("before") or "",
                               after=(row.get("provenance") or {}).get("after") or "")
        except MemoryError:
            pass
    out = _old(got)
    out.update({"rule": rule, "keep": how, "for": "project" if pdir else "me", "ask": False})
    return out


def pending_always(text: str) -> str:
    """'' | 'always' | 'once' from a short reply to the keep question."""
    t = (text or "").strip()
    if ALWAYS.search(t) and len(t) < 40:
        return "always"
    if ONCE.search(t) and len(t) < 40:
        return "once"
    return ""


def shown(store: Path, pdir: Path | None = None, most: int = 1800, skip=(), query: str = "") -> list[dict]:
    """The memory entries that told() would put in a prompt, in the same order. Lines the index copied out of a paper stay out: every prompt
    of a talk holds the papers themselves, and a paper somebody left out must not come back this way."""
    skip = set(skip or ())
    budget = max(40, most // 3)
    scopes = [("user", "")]
    if pdir:
        scopes.append(("project", _pid(pdir)))
    rows = _mem(store).retrieve(query, scopes=scopes, budget=budget, papers_ok=papers_ok(), index=False)
    out, size = [], 0
    for r in rows:
        if r["id"] in skip:
            continue
        x = {**_old(r), "for": "project" if r.get("scope") == "project" else "me"}
        if (r.get("provenance") or {}).get("keep") == "always":
            rule = str((r.get("provenance") or {}).get("rule") or x["text"])
            x["text"] = x["text"] if str(x["text"]).startswith("Always:") else f"Always: {rule}"
        line = f"- {x['text']}"
        if size + len(line) > most:
            break
        out.append(x)
        size += len(line)
    return out


def told(store: Path, pdir: Path | None = None, most: int = 1800, query: str = "", skip=()) -> str:
    """The memory as lines for a prompt, ranked, within a size. skip leaves those ids out."""
    return "\n".join("- " + x["text"] for x in shown(store, pdir, most, skip, query))



def learn(store: Path, pdir: Path | None, said: list[str], ask, where: str = "", papers: bool = False) -> list[dict]:
    """After a talk: at most five lines worth keeping. Only the person's own words are read.
    When the project holds papers, the lines are tagged and a model sees them only on Ascend."""
    words = "\n".join(f"- {t}" for t in said if t.strip())[-6000:]
    if len(words) < 12:
        return []

    def wrapped(system, user):
        try:
            return ask(system, user, "notes")
        except TypeError:
            return ask(system, user)

    use = ask if ask and (papers_ok() or not papers) else None
    got = _mem(store).extract(words, ask=wrapped if use else None, project=_pid(pdir),
                              provenance={"by": "learned", "where": where[:80]},
                              papers=papers, papers_ok=papers_ok())
    out = []
    for y in got:
        if y.get("op") == "delete":
            continue
        out.append({**_old(y), "for": "me" if y.get("scope") == "user" else "project"})
    return out
