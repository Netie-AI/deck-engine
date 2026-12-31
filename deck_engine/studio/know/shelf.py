"""The shelf "Knowledge": how things are done, for every project of this person.

It is one more project index (deck_engine/project/store.py, the same tables: units, facts, links), in STORE/knowledge/. Why that one and not
the memory: a project index already keeps what is needed here (a fact, its quote, its place, links between facts), a memory line is one
sentence of 400 characters and every write copies the whole memory. Added in the same file: where a source came from, what was read, the
marks "only me" and "for colleagues", the answers of the person, and the words of every unit for the search.

    source   a file, a folder that may be watched, or a pack from a colleague
    doc      one file of a source; read again only when its bytes changed
    part     a chapter, a process, a sheet: the smallest thing that can be marked (id: doc-part)
    unit     one line, row or object with its place (id: part.number)

Everything is "only me" until the person says otherwise. A part that changed its name after it was marked "only me" stays "only me"."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

from ...project import store as PS
from . import find, flows, read

LOCK = threading.RLock()
MOST_FILE = 400_000_000
MOST_FILES = 20_000
MARKS = ("me", "share")
SKIP = re.compile(r"(^|/)(__MACOSX|\.|~\$|Thumbs\.db|desktop\.ini|node_modules)", re.I)
MORE = """
CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, kind TEXT, name TEXT, path TEXT, watch INTEGER, mark TEXT, live INTEGER, at REAL, note TEXT, pack TEXT, made REAL);
CREATE TABLE IF NOT EXISTS docs (id TEXT PRIMARY KEY, source TEXT, rel TEXT, name TEXT, sha TEXT, size INTEGER, mtime REAL, pages INTEGER, note TEXT, mark TEXT, at REAL);
CREATE TABLE IF NOT EXISTS parts (id TEXT PRIMARY KEY, doc TEXT, name TEXT, seq INTEGER, mark TEXT);
CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, a TEXT, at REAL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE INDEX IF NOT EXISTS units_file ON units(file);
CREATE INDEX IF NOT EXISTS facts_file ON facts(file);
CREATE INDEX IF NOT EXISTS links_a ON links(a);
CREATE INDEX IF NOT EXISTS docs_source ON docs(source);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(toks, tokenize = "unicode61 remove_diacritics 0");
"""


class ShelfError(ValueError):
    pass


def home(store: Path) -> Path:
    return Path(store) / "knowledge"


def there(store: Path) -> bool:
    return (home(store) / "index.sqlite").is_file()


@contextmanager
def db(store: Path):
    """One connection for one piece of work, closed at the end (Windows keeps an open file locked)."""
    d = home(store)
    d.mkdir(parents=True, exist_ok=True)
    con = PS._db(d)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(MORE)
        con.execute("PRAGMA secure_delete=ON")          # what a person takes out is not left in free pages of the file
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def _touch(con) -> None:
    con.execute("INSERT INTO meta VALUES('stamp', ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (secrets.token_hex(6),))


def stamp(store: Path) -> str:
    if not there(store):
        return ""
    with db(store) as con:
        r = con.execute("SELECT v FROM meta WHERE k='stamp'").fetchone()
        return r["v"] if r else ""


def _short(*a) -> str:
    return hashlib.sha1("\0".join(map(str, a)).encode()).hexdigest()


# ------------------------------------------------------------------ putting in

def add_file(store: Path, name: str, path: Path, mark: str = "me", log=lambda t: None, ask=None) -> dict:
    """A file, or a zip with many. The bytes are kept on this computer beside the index, so a place can be opened later."""
    name = re.sub(r"[\\/\x00-\x1f]+", "_", name)[-160:]
    ext = Path(name).suffix.lower()
    if ext not in read.EXT | {".zip"}:
        raise ShelfError(f"{name}：放 HTML、Word、Excel、PowerPoint、PDF、Markdown，或者一个压缩包 | use HTML, Word, Excel, PowerPoint, PDF, Markdown, or a zip")
    with db(store) as con:
        old = con.execute("SELECT * FROM sources WHERE kind='file' AND name=?", (name,)).fetchone()
        sid = old["id"] if old else secrets.token_hex(4)
        if not old:
            con.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?)", (sid, "file", name, "", 0, mark if mark in MARKS else "me", 1, time.time(), "", "", 0))
    try:
        got = sync(store, sid, log, ask, inside(name, path))
    except BaseException:
        if not old:
            remove(store, sid)
        raise
    if not old and not got["docs"]:
        remove(store, sid)
        raise ShelfError("；".join(got["bad"][:3]) or f"{name}：里面没有读到字 | nothing to read in it")
    return got


def add_folder(store: Path, path: str, watch: bool = True, mark: str = "me", log=lambda t: None, ask=None) -> dict:
    from ..connectors import ConnectorError, _check_folder
    try:
        p = _check_folder(path)
    except ConnectorError as e:
        raise ShelfError(str(e)) from None
    if Path(p) in Path(store).resolve().parents or Path(p) == Path(store).resolve():
        raise ShelfError("这个文件夹里是程序自己的数据，请选放资料的文件夹 | this folder holds the program's own data")
    with db(store) as con:
        old = con.execute("SELECT id FROM sources WHERE kind='folder' AND path=?", (p,)).fetchone()
        sid = old["id"] if old else secrets.token_hex(4)
        if old:
            con.execute("UPDATE sources SET watch=? WHERE id=?", (int(watch), sid))
        else:
            con.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?,?)", (sid, "folder", Path(p).name, p, int(watch), mark if mark in MARKS else "me", 1, time.time(), "", "", 0))
    return sync(store, sid, log, ask)


def inside(name: str, path: Path) -> list[tuple]:
    """[(rel, size, mtime, open)] of a file or of the files in a zip. The zip is read one file at a time."""
    if Path(name).suffix.lower() != ".zip":
        return [(name, path.stat().st_size, 0.0, path.read_bytes)]
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if any(i.flag_bits & 1 for i in infos):
                raise ShelfError(f"{name}：压缩包有密码，请解压后再放 | the zip has a password, unpack it first")
    except zipfile.BadZipFile:
        raise ShelfError(f"{name}：压缩包坏了 | this zip is damaged") from None
    out = []
    for i in infos:
        rel = i.filename
        if not i.flag_bits & 0x800:                 # Windows zips carry Chinese names in GBK
            try:
                rel = rel.encode("cp437").decode("gb18030")
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        rel = rel.replace("\\", "/")
        if SKIP.search(rel) or Path(rel).suffix.lower() not in read.EXT or i.file_size > MOST_FILE:
            continue

        def take(i=i):
            with zipfile.ZipFile(path) as z:
                return z.read(i)
        out.append((rel, i.file_size, 0.0, take))
    if len(out) > MOST_FILES or sum(x[1] for x in out) > 8_000_000_000:
        raise ShelfError(f"{name}：压缩包太大（最多 {MOST_FILES} 个文件），请分几次放 | the zip is too large, put it in in parts")
    return out


def walk(root: str) -> list[tuple]:
    base = Path(root)
    if not base.is_dir():
        raise ShelfError(f"文件夹不在了：{base.name}。连上硬盘或网盘再试 | the folder is not there: {base.name}")
    out = []
    for d, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not SKIP.search(x))
        for f in sorted(files):
            p = Path(d) / f
            if SKIP.search(f) or p.suffix.lower() not in read.EXT or p.is_symlink():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size <= MOST_FILE:
                out.append((p.relative_to(base).as_posix(), st.st_size, st.st_mtime, p.read_bytes))
        if len(out) > MOST_FILES:
            raise ShelfError(f"文件夹里的文件太多（最多 {MOST_FILES} 个），请选小一点的文件夹 | too many files, choose a smaller folder")
    return out


def sync(store: Path, sid: str, log=lambda t: None, ask=None, files: list[tuple] | None = None) -> dict:
    """Reads what is new or changed in a source and forgets what is gone. {"docs", "read", "same", "gone", "bad"}"""
    with db(store) as con:
        s = con.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
        if not s:
            raise FileNotFoundError(sid)
        have = {r["rel"]: dict(r) for r in con.execute("SELECT * FROM docs WHERE source=?", (sid,))}
    if files is None:
        if s["kind"] != "folder":
            return {"id": sid, "docs": len(have), "read": 0, "same": len(have), "gone": 0, "bad": []}
        files = walk(s["path"])
    out = {"id": sid, "docs": 0, "read": 0, "same": 0, "gone": 0, "bad": []}
    todo = []
    for rel, size, mtime, take in files:
        old = have.get(rel)
        if old and mtime and old["size"] == size and old["mtime"] == mtime:
            out["same"] += 1
        else:
            todo.append((rel, size, mtime, take, old))
    batch, fresh = [], []
    for n, (rel, size, mtime, take, old) in enumerate(todo, 1):
        if n % 5 == 0 or len(todo) < 60 or n == len(todo):
            log(f"读了 {n} / {len(todo)} 份")
        try:
            blob = take()
            sha = hashlib.sha1(blob).hexdigest()
            if old and old["sha"] == sha:
                batch.append(("same", rel, size, mtime, old["id"]))
                out["same"] += 1
            else:
                got = read.read(rel, blob)
                got["know"] = flows.understand(got["units"], got["title"], Path(rel).stem)
                batch.append(("new", rel, size, mtime, sha, got, blob if s["kind"] == "file" else None))
                out["read"] += 1
        except (read.ReadError, OSError, MemoryError) as e:
            out["bad"].append(str(e) if isinstance(e, read.ReadError) else f"{Path(rel).name}：打不开 | could not be opened")
        if len(batch) >= 100 or sum(len(b[5]["units"]) for b in batch if b[0] == "new") > 20_000 or n == len(todo):
            fresh += _put(store, sid, batch)
            batch = []
    if batch:
        fresh += _put(store, sid, batch)
    seen = {f[0] for f in files}
    gone = [r["id"] for rel, r in have.items() if rel not in seen]
    with LOCK, db(store) as con:
        for i in gone:
            _drop_doc(con, i)
        out["gone"] = len(gone)
        out["docs"] = con.execute("SELECT count(*) FROM docs WHERE source=?", (sid,)).fetchone()[0]
        con.execute("UPDATE sources SET at=?, note=? WHERE id=?", (time.time(), "；".join(out["bad"][:20])[:2000], sid))
        if gone or fresh:
            _touch(con)
    for i in gone:
        for f in (home(store) / "files").glob(f"{i}.*"):
            f.unlink(missing_ok=True)
    if fresh:                                   # without a model: only what a model said before about the same words
        from . import sharpen
        out["sharpened"] = sharpen.docs(store, fresh, ask, log)
    return out


def _drop_doc(con, did: str) -> None:
    con.execute("DELETE FROM words WHERE rowid IN (SELECT rowid FROM units WHERE file=?)", (did,))
    con.execute("DELETE FROM links WHERE a IN (SELECT id FROM facts WHERE file=?) OR b IN (SELECT id FROM facts WHERE file=?)", (did, did))
    for t in ("units", "facts"):
        con.execute(f"DELETE FROM {t} WHERE file=?", (did,))
    con.execute("DELETE FROM parts WHERE doc=?", (did,))
    con.execute("DELETE FROM docs WHERE id=?", (did,))


def _put(store: Path, sid: str, batch: list[tuple]) -> list[str]:
    new = []
    with LOCK, db(store) as con:
        for b in batch:
            if b[0] == "same":
                con.execute("UPDATE docs SET size=?, mtime=? WHERE id=?", (b[2], b[3], b[4]))
                continue
            _, rel, size, mtime, sha, got, blob = b
            did = _short(sid, rel)[:8]
            old = con.execute("SELECT mark FROM docs WHERE id=?", (did,)).fetchone()
            was = {r["id"]: r["mark"] for r in con.execute("SELECT id, mark FROM parts WHERE doc=?", (did,))}
            _drop_doc(con, did)
            put_doc(con, did, sid, rel, sha, size, mtime, got, old["mark"] if old else "", was)
            new.append(did)
            if blob is not None:
                f = home(store) / "files" / f"{did}{Path(rel).suffix.lower()}"
                f.parent.mkdir(exist_ok=True)
                f.write_bytes(blob)
        if new:
            _touch(con)
    return new


def put_doc(con, did: str, sid: str, rel: str, sha: str, size: int, mtime: float, got: dict, mark: str, was: dict[str, str]) -> None:
    """Units, facts and links of one file. was: the marks its parts had before."""
    name, units, know = Path(rel).name, got["units"], got["know"]
    con.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?)", (did, sid, rel, name, sha, size, mtime, got.get("pages") or 1, got.get("note") or "", mark, time.time()))
    parts, seen = know["parts"] or [{"name": Path(rel).stem, "at": 0}], {}
    ids = []
    for p in parts:
        k = flows.key(p["name"]) or "-"
        seen[k] = seen.get(k, 0) + 1
        ids.append(f"{did}-{_short(k, seen[k])[:6]}")
    lost = any(m == "me" and i not in ids for i, m in was.items())      # a chapter kept private was renamed: what is new here stays private too
    con.executemany("INSERT OR IGNORE INTO parts VALUES(?,?,?,?,?)", [(i, did, p["name"], n, was.get(i, "me" if lost else "")) for n, (i, p) in enumerate(zip(ids, parts))])
    at, uid = 0, []
    for n, u in enumerate(units):
        while at + 1 < len(parts) and parts[at + 1]["at"] <= n:
            at += 1
        uid.append(f"{ids[at]}.{n}")
        cur = con.execute("INSERT INTO units VALUES(?,?,?,?,?,?)", (uid[-1], did, name, u["loc"][:200], n, u["text"]))
        con.execute("INSERT INTO words(rowid, toks) VALUES(?,?)", (cur.lastrowid, " ".join(find.tokens(u["text"]))))
    fid = [f"{did}:{n}" for n in range(len(know["facts"]))]
    con.executemany("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)", [(fid[n], f["kind"], f["text"], units[f["u"]]["text"][:500], did, name, units[f["u"]]["loc"][:200], uid[f["u"]]) for n, f in enumerate(know["facts"])])
    con.executemany("INSERT INTO links VALUES(?,?,?,?)", [(fid[a], fid[b], k, w) for a, b, k, w in know["links"]])


# ------------------------------------------------------------------ taking out, marks, switches

def remove(store: Path, sid: str) -> None:
    with LOCK, db(store) as con:
        docs = [r["id"] for r in con.execute("SELECT id FROM docs WHERE source=?", (sid,))]
        for d in docs:
            _drop_doc(con, d)
        n = con.execute("DELETE FROM sources WHERE id=?", (sid,)).rowcount
        _touch(con)
        con.execute("INSERT INTO words(words) VALUES('optimize')")          # the search keeps old words until its pieces are merged
        con.commit()
        con.execute("VACUUM")
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for d in docs:
        for f in (home(store) / "files").glob(f"{d}.*"):
            f.unlink(missing_ok=True)
    if not n and not docs:
        raise FileNotFoundError(sid)


def change(store: Path, sid: str, **k) -> None:
    with LOCK, db(store) as con:
        if not con.execute("SELECT 1 FROM sources WHERE id=?", (sid,)).fetchone():
            raise FileNotFoundError(sid)
        if k.get("live") is not None:
            con.execute("UPDATE sources SET live=? WHERE id=?", (int(bool(k["live"])), sid))
        if k.get("watch") is not None:
            con.execute("UPDATE sources SET watch=? WHERE id=? AND kind='folder'", (int(bool(k["watch"])), sid))
        _touch(con)


def mark(store: Path, what: str, to: str) -> int:
    """Marks a source, a file, a part, or a whole process ("p:<key>") in every source it stands in. Returns how many parts it holds for."""
    if to not in MARKS:
        raise ShelfError("只能是“仅自己”或“可以给同事” | only me, or for colleagues")
    with LOCK, db(store) as con:
        if what.startswith("p:"):
            v = view(store)
            p = next((p for p in v["processes"] if p["key"] == what[2:]), None)
            if not p:
                raise FileNotFoundError(what)
            ids = {u.rsplit(".", 1)[0] for u in p["units"]}
        elif "-" in what:
            ids = {what}
        elif con.execute("SELECT 1 FROM docs WHERE id=?", (what,)).fetchone():
            con.execute("UPDATE docs SET mark=? WHERE id=?", (to, what))
            con.execute("UPDATE parts SET mark='' WHERE doc=? AND mark='share'", (what,))       # what was kept private one by one stays private
            _touch(con)
            return con.execute("SELECT count(*) FROM parts WHERE doc=?", (what,)).fetchone()[0]
        elif con.execute("SELECT 1 FROM sources WHERE id=?", (what,)).fetchone():
            con.execute("UPDATE sources SET mark=? WHERE id=?", (to, what))
            con.execute("UPDATE docs SET mark='' WHERE source=? AND mark='share'", (what,))
            con.execute("UPDATE parts SET mark='' WHERE mark='share' AND doc IN (SELECT id FROM docs WHERE source=?)", (what,))
            _touch(con)
            return con.execute("SELECT count(*) FROM parts WHERE doc IN (SELECT id FROM docs WHERE source=?)", (what,)).fetchone()[0]
        else:
            raise FileNotFoundError(what)
        n = sum(con.execute("UPDATE parts SET mark=? WHERE id=?", (to, i)).rowcount for i in ids)
        if not n:
            raise FileNotFoundError(what)
        _touch(con)
        return n


def marks(con) -> dict[str, str]:
    """part id -> "me" or "share", the nearest mark counts: part, file, source."""
    return {r["id"]: r["a"] or r["b"] or r["c"] or "me" for r in con.execute("SELECT p.id, p.mark a, d.mark b, s.mark c FROM parts p JOIN docs d ON d.id=p.doc JOIN sources s ON s.id=d.source")}


def sources(store: Path) -> list[dict]:
    if not there(store):
        return []
    with db(store) as con:
        out = []
        for s in con.execute("SELECT * FROM sources ORDER BY at DESC"):
            d = con.execute("SELECT count(*) n, sum(pages) pages, sum(note LIKE 'scan%') scans FROM docs WHERE source=?", (s["id"],)).fetchone()
            m = con.execute("SELECT count(*) n, sum(coalesce(nullif(p.mark,''), nullif(d.mark,''), ?)='me') me FROM parts p JOIN docs d ON d.id=p.doc WHERE d.source=?", (s["mark"], s["id"])).fetchone()
            out.append({**dict(s), "docs": d["n"], "pages": d["pages"] or 0, "scans": d["scans"] or 0, "parts": m["n"], "mine": m["me"] or 0})
        return out


def tree(store: Path, sid: str) -> dict:
    """The files and parts of a source with their marks."""
    with db(store) as con:
        s = con.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
        if not s:
            raise FileNotFoundError(sid)
        m = marks(con)
        docs = [dict(r) for r in con.execute("SELECT * FROM docs WHERE source=? ORDER BY rel LIMIT 3000", (sid,))]
        for d in docs:
            d["parts"] = [{"id": r["id"], "name": r["name"], "mark": m[r["id"]], "own": bool(r["mark"])} for r in con.execute("SELECT * FROM parts WHERE doc=? ORDER BY seq LIMIT 400", (d["id"],))] if len(docs) <= 60 else []
        return {**dict(s), "docs": docs}


def place(store: Path, uid: str, around: int = 60) -> dict:
    """One place in a source with what stands before and after it."""
    with db(store) as con:
        u = con.execute("SELECT * FROM units WHERE id=?", (uid,)).fetchone()
        if not u:
            raise FileNotFoundError(uid)
        part = uid.rsplit(".", 1)[0]
        d = con.execute("SELECT d.*, s.name source_name, s.kind source_kind, s.path path FROM docs d JOIN sources s ON s.id=d.source WHERE d.id=?", (u["file"],)).fetchone()
        rows = [dict(r) for r in con.execute("SELECT id, loc, quote, para FROM units WHERE file=? AND para BETWEEN ? AND ? ORDER BY para", (u["file"], u["para"] - around // 3, u["para"] + around))]
        names = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM parts WHERE doc=?", (u["file"],))}
        for r in rows:
            r["part"] = names.get(r["id"].rsplit(".", 1)[0], "")
        return {"id": uid, "file": d["name"], "rel": d["rel"], "doc": d["id"], "source": d["source"], "source_name": d["source_name"], "loc": u["loc"], "part": part, "part_name": names.get(part, ""),
                "mark": marks(con).get(part, "me"), "rows": rows, "file_there": original(store, d) is not None}


def original(store: Path, d) -> Path | None:
    f = Path(d["path"]) / d["rel"] if d["path"] else next((home(store) / "files").glob(f"{d['id']}.*"), None)
    return f if f and f.is_file() else None


def original_of(store: Path, did: str) -> tuple[str, Path]:
    with db(store) as con:
        d = con.execute("SELECT d.*, s.path path FROM docs d JOIN sources s ON s.id=d.source WHERE d.id=?", (did,)).fetchone()
    f = original(store, d) if d else None
    if not f:
        raise FileNotFoundError(did)
    return d["name"], f


# ------------------------------------------------------------------ everything together

_VIEWS: dict[str, tuple[str, dict]] = {}


def view(store: Path, all_: bool = False) -> dict:
    """All sources that are switched on as one book (join.py). Kept until something changes."""
    from . import join
    if not there(store):
        return join.empty()
    k = f"{Path(store).resolve()}|{all_}"
    st = stamp(store)
    if (got := _VIEWS.get(k)) and got[0] == st:
        return got[1]
    with db(store) as con:
        v = join.book(con, all_)
    _VIEWS[k] = (st, v)
    return v


def answer(store: Path, k: str, a: str) -> None:
    with LOCK, db(store) as con:
        con.execute("INSERT INTO answers VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET a=excluded.a, at=excluded.at", (k[:300], a[:200], time.time()))
        _touch(con)


def wipe(store: Path) -> None:
    shutil.rmtree(home(store), ignore_errors=True)


# ------------------------------------------------------------------ watched folders

def due(store: Path) -> list[str]:
    """Watched folders where a file is new, changed or gone. Only names, sizes and times are looked at."""
    if not there(store):
        return []
    out = []
    with db(store) as con:
        for s in con.execute("SELECT id, path FROM sources WHERE kind='folder' AND watch=1 AND live=1").fetchall():
            had = {r["rel"]: (r["size"], r["mtime"]) for r in con.execute("SELECT rel, size, mtime FROM docs WHERE source=?", (s["id"],))}
            bad = json.loads((con.execute("SELECT v FROM meta WHERE k=?", ("bad:" + s["id"],)).fetchone() or {"v": "{}"})["v"])
            try:
                now = {rel: (size, mtime) for rel, size, mtime, _ in walk(s["path"])}
            except ShelfError:
                continue                        # the drive is away: what was read stays
            new = {r: list(v) for r, v in now.items() if had.get(r) != v and bad.get(r) != list(v)}
            if new or set(had) - set(now):
                con.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", ("bad:" + s["id"], json.dumps({**bad, **new})))      # a file that cannot be read is tried once for each change
                out.append(s["id"])
    return out
