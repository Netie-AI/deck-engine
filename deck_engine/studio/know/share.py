"""The edition for colleagues: one file with the parts marked "for colleagues" and nothing else, seen by the person before it is written.

    look(store)            what would be in it, what was left out, a token for exactly this content
    write(store, token)    the file (a zip with book.json and a list); refused when the shelf changed since the person looked
    take(store, blob)      put in on another computer; a newer one of the same edition replaces the older

What is "only me" can never be in the file. Three walls: only units of shared parts are taken; the name of a private process or chapter is
blotted out of a shared line that mentions it; and before a byte is given out, every private line is searched for in the finished bytes
(gate). Paths of folders, names of files without a shared part, marks, answers that name something private and dates of reading stay here too."""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import time
import zipfile
from pathlib import Path

from . import find, shelf
from .flows import key
from .join import _show

KIND = "deck-studio-knowledge"
MOST = 80_000_000
BLOT = "（未分享）"
ID = re.compile(r"^[0-9a-f]{12}$")


class ShareError(ValueError):
    pass


def _rows(con) -> tuple[dict, dict, list, list, list, list]:
    m = shelf.marks(con)
    docs = {r["id"]: dict(r) for r in con.execute("SELECT d.* FROM docs d JOIN sources s ON s.id=d.source WHERE s.live=1")}
    parts = [dict(r) for r in con.execute("SELECT * FROM parts ORDER BY doc, seq") if r["doc"] in docs]
    units = [dict(r) for r in con.execute("SELECT * FROM units ORDER BY file, para")]
    facts = [dict(r) for r in con.execute("SELECT * FROM facts")]
    links = [tuple(r) for r in con.execute("SELECT a, b, kind, why FROM links")]
    return m, docs, parts, units, facts, links


def _part(uid: str) -> str:
    return uid.rsplit(".", 1)[0]


def _bits(t: str) -> list[str]:
    """The pieces of a line that would give it away: cells and sentences of six characters and more."""
    out = [t]
    for a in t.split(" | "):
        out += [a, a.partition("：")[2]]
        out += re.split(r"[。；;！？!?\n]|(?<=[a-z])\.\s", a)
    return [x.strip() for x in out if len(find.flat(x)) >= 6]


def build(store: Path, name: str = "") -> dict:
    """{"book": what is written, "list": what the person sees, "token"}"""
    with shelf.db(store) as con:
        m, docs, parts, units, facts, links = _rows(con)
        said = {r["key"]: r["a"] for r in con.execute("SELECT key, a FROM answers")}
        eid = (con.execute("SELECT v FROM meta WHERE k='edition'").fetchone() or {"v": ""})["v"]
        if not eid:
            eid = secrets.token_hex(6)
            con.execute("INSERT INTO meta VALUES('edition', ?)", (eid,))
    open_ = {p["id"] for p in parts if m.get(p["id"]) == "share"}
    ours, mine = [u for u in units if _part(u["id"]) in open_], [u for u in units if _part(u["id"]) not in open_]
    # names that only private parts have: a private process, a private chapter
    both = {key(p["name"]) for p in parts if p["id"] in open_} | {key(f["text"]) for f in facts if f["kind"] in ("process", "alias") and _part(f["unit"]) in open_}
    of = {f["id"]: f for f in facts}
    hidden = {f["text"] for f in facts if f["kind"] == "process" and _part(f["unit"]) not in open_} | {of[b]["text"] for a, b, k, _ in links if k == "alias" and a in of and b in of and of[a]["kind"] == "process" and _part(of[a]["unit"]) not in open_}
    hidden |= {p["name"] for p in parts if p["id"] not in open_ and (len(find.flat(p["name"])) >= 4 and not p["name"].isascii() or len(p["name"]) >= 8 and " " in p["name"])}
    hidden |= {re.sub(r"(?<=[\u3400-\u9fff]{2})流程$", "", n) for n in hidden}
    from .flows import field
    hidden = sorted({n for n in hidden if len(find.flat(n)) >= 3 and key(n) not in both and not field(n)}, key=len, reverse=True)
    blot = re.compile("|".join(re.escape(n) for n in hidden), re.I) if hidden else None
    count = [0]

    def clean(t: str) -> str:
        if not blot or not blot.search(t):
            return t
        count[0] += 1
        return blot.sub(BLOT, t)
    used = {u["file"] for u in ours}
    ids = {d: hashlib.sha1((eid + d).encode()).hexdigest()[:8] for d in used}                   # new ids: the old ones are made from paths
    pid = {p["id"]: ids[p["doc"]] + "-" + p["id"].split("-")[1] for p in parts if p["id"] in open_ and p["doc"] in used}
    uid = {u["id"]: f"{pid[_part(u['id'])]}.{u['id'].rsplit('.', 1)[1]}" for u in ours}
    good = [f for f in facts if f["unit"] in uid and not (blot and blot.search(f["text"]))]
    fid = {f["id"]: n for n, f in enumerate(good)}
    names = {key(f["text"]) for f in good}
    book = {"kind": KIND, "v": 1, "id": eid, "name": name.strip()[:60] or "流程知识", "made": round(time.time(), 3),
            "docs": [{"id": ids[d["id"]], "name": clean(d["name"]), "pages": d["pages"]} for d in docs.values() if d["id"] in used],
            "parts": [{"id": pid[p["id"]], "name": clean(p["name"])} for p in parts if p["id"] in pid],
            "units": [[uid[u["id"]], clean(u["loc"]), clean(u["quote"])] for u in ours],
            "facts": [[f["kind"], f["text"], uid[f["unit"]]] for f in good],
            "links": [[fid[a], fid[b], k, w] for a, b, k, w in links if a in fid and b in fid],
            "answers": {k: a for k, a in said.items() if k.startswith(("role|", "who|", "give|")) and all(x in names for x in k.split("|")[1:]) and (a in ("yes", "no") or a in names)}}
    procs = {key(f["text"]) for f in good if f["kind"] == "process"}
    hiddenp = {key(f["text"]): f["text"] for f in facts if f["kind"] == "process" and _part(f["unit"]) not in open_}
    lst = {"name": book["name"], "docs": [{"name": d["name"], "parts": [p["name"] for p in book["parts"] if p["id"].startswith(d["id"])], "lines": sum(u[0].startswith(d["id"]) for u in book["units"])} for d in book["docs"]],
           "processes": sorted({key(f["text"]): _show(f["text"]) for f in good if f["kind"] == "process"}.values()), "blotted": count[0],
           "left_out": {"parts": len(parts) - len(pid), "lines": len(mine), "files": sorted({docs[p["doc"]]["name"] for p in parts} - {docs[d]["name"] for d in used})[:40]},
           "twice": sorted(t for k, t in hiddenp.items() if k in procs)}            # the same process is "only me" in one source and shared in another: the person should look
    body = json.dumps({k: v for k, v in book.items() if k != "made"}, ensure_ascii=False, sort_keys=True)
    return {"book": book, "list": lst, "token": hashlib.sha256(body.encode()).hexdigest()[:32], "mine": mine, "ours": ours, "hidden": hidden}


def look(store: Path, name: str = "") -> dict:
    if not shelf.there(store):
        raise ShareError("知识里还没有资料 | the shelf is empty")
    x = build(store, name)
    return {**x["list"], "token": x["token"] if x["book"]["units"] else ""}


def gate(blob: bytes, mine: list[dict], ours: list[dict], hidden: list[str]) -> None:
    """The last wall: the finished file is unpacked again and every private line is searched for in all of its bytes."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        whole = "\n".join(z.read(i).decode("utf-8") + "\n" + i.filename for i in z.infolist())
    said = find.flat(whole.replace("\\n", "\n"))
    free = find.flat("\n".join(u["quote"] + "\n" + u["loc"] for u in ours))              # what a shared line says itself is not a secret
    for u in mine:
        for t in _bits(u["quote"]):
            f = find.flat(t)
            if f in said and f not in free:
                raise ShareError("检查没有通过：一段“仅自己”的内容还在里面，文件没有写出来 | check failed: something marked only me was still in it, no file was written")
    for n in hidden:
        if n.lower() in whole.lower():
            raise ShareError("检查没有通过：一个“仅自己”的名字还在里面，文件没有写出来 | check failed: a private name was still in it, no file was written")


def write(store: Path, token: str, name: str = "") -> tuple[str, bytes]:
    x = build(store, name)
    if not x["book"]["units"]:
        raise ShareError("还没有标成“可以给同事”的内容 | nothing is marked for colleagues yet")
    if not token or token != x["token"]:
        raise ShareError("看过清单以后内容又变了，请再看一次清单 | the content changed after you checked the list, please look again")
    lst = x["list"]
    page = [f"# {lst['name']}", "", *(f"- {d['name']}（{d['lines']}）\n" + "\n".join(f"  - {p}" for p in d["parts"]) for d in lst["docs"])]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("book.json", json.dumps(x["book"], ensure_ascii=False))
        z.writestr("list.md", "\n".join(page))
    gate(b.getvalue(), x["mine"], x["ours"], x["hidden"])
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", lst["name"])
    return f"{safe}.knowledge.zip", b.getvalue()


def is_pack(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return "book.json" in z.namelist() and "list.md" in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def _check(b) -> dict:
    """The shape of a pack from somebody else: text only, inside limits, every link to something that is there."""
    bad = ShareError("这个文件不是知识包，或者坏了 | this is not a knowledge pack, or it is damaged")
    try:
        if b["kind"] != KIND or b["v"] != 1 or not ID.match(b["id"]):
            raise bad
        docs = {d["id"]: (str(d["name"])[:160], int(d.get("pages") or 1)) for d in b["docs"]}
        parts = {p["id"]: str(p["name"])[:120] for p in b["parts"]}
        if not all(re.fullmatch(r"[0-9a-f]{8}", d) for d in docs) or not all(re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{6}", p) and p[:8] in docs for p in parts) or len(b["units"]) > 1_000_000:
            raise bad
        units = {}
        for i, loc, q in b["units"]:
            if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{6}\.\d{1,8}", i) or _part(i) not in parts or i in units:
                raise bad
            units[i] = (str(loc)[:200], str(q)[:1200])
        kinds = {"process", "step", "role", "paper", "template", "review", "ask", "alias", "goal", "when", "code", "next", "prev"}
        facts = [(str(k), str(t)[:300], u) for k, t, u in b["facts"]]
        if any(k not in kinds or u not in units for k, _, u in facts):
            raise bad
        n = len(facts)
        links = [(int(a), int(c), str(k)[:20], str(w)[:20]) for a, c, k, w in b["links"]]
        if any(not (0 <= a < n and 0 <= c < n) for a, c, _, _ in links):
            raise bad
        return {"id": b["id"], "name": str(b["name"])[:60], "made": float(b["made"]), "docs": docs, "parts": parts, "units": units, "facts": facts, "links": links, "answers": {str(k)[:300]: str(a)[:200] for k, a in (b.get("answers") or {}).items()}}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise bad from None


def take(store: Path, path: Path) -> dict:
    """A colleague's edition becomes a source of its own. {"id", "docs", "news": "new"|"newer"|"same"}"""
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("book.json").file_size > MOST:
                raise ShareError("这个知识包太大 | this pack is too large")
            b = _check(json.loads(z.read("book.json")))
    except (KeyError, zipfile.BadZipFile, UnicodeDecodeError):
        raise ShareError("这个文件不是知识包，或者坏了 | this is not a knowledge pack, or it is damaged") from None
    news, sid = "new", b["id"][:8]
    with shelf.LOCK, shelf.db(store) as con:
        if (own := con.execute("SELECT v FROM meta WHERE k='edition'").fetchone()) and own["v"] == b["id"]:
            raise ShareError("这是你自己导出的那一份，内容已经在这里了 | this is your own edition, it is here already")
        old = con.execute("SELECT * FROM sources WHERE pack=?", (b["id"],)).fetchone()
        if old:
            if old["made"] > b["made"]:
                raise ShareError("这一份比已经装上的旧，没有换 | this one is older than what is here, nothing was changed")
            if old["made"] == b["made"]:
                return {"id": old["id"], "docs": len(b["docs"]), "news": "same", "name": b["name"]}
            news, sid = "newer", old["id"]
        was = {r["id"]: (r["mark"], {p["id"]: p["mark"] for p in con.execute("SELECT id, mark FROM parts WHERE doc=?", (r["id"],))}) for r in con.execute("SELECT id, mark FROM docs WHERE source=?", (sid,)).fetchall()}
        for d in was:
            shelf._drop_doc(con, d)
        if old:
            con.execute("UPDATE sources SET name=?, at=?, made=? WHERE id=?", (b["name"], time.time(), b["made"], sid))
        else:
            con.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?)", (sid, "pack", b["name"], "", 0, "me", 1, time.time(), "", b["id"], b["made"]))
        for d, (name, pages) in b["docs"].items():
            con.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?)", (d, sid, name, name, "", 0, 0, pages, "", was.get(d, ("", {}))[0], time.time()))
        for n, (p, name) in enumerate(b["parts"].items()):
            con.execute("INSERT INTO parts VALUES(?,?,?,?,?)", (p, p[:8], name, n, was.get(p[:8], ("", {}))[1].get(p, "")))
        for i, (loc, q) in b["units"].items():
            cur = con.execute("INSERT INTO units VALUES(?,?,?,?,?,?)", (i, i[:8], b["docs"][i[:8]][0], loc, int(i.rsplit(".", 1)[1]), q))
            con.execute("INSERT INTO words(rowid, toks) VALUES(?,?)", (cur.lastrowid, " ".join(find.tokens(q))))
        ids = [f"{sid}:p{n}" for n in range(len(b["facts"]))]
        con.executemany("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)", [(ids[n], k, t, b["units"][u][1][:500], u[:8], b["docs"][u[:8]][0], b["units"][u][0], u) for n, (k, t, u) in enumerate(b["facts"])])
        con.executemany("INSERT INTO links VALUES(?,?,?,?)", [(ids[a], ids[c], k, w) for a, c, k, w in b["links"]])
        con.executemany("INSERT OR IGNORE INTO answers VALUES(?,?,?)", [(k, a, time.time()) for k, a in b["answers"].items()])
        shelf._touch(con)
    return {"id": sid, "docs": len(b["docs"]), "news": news, "name": b["name"]}
