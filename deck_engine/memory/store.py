"""SQLite + a JSON snapshot under the user data dir. Local first; no external service."""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
from pathlib import Path

from . import secrets as S
from .types import (MemoryError, as_kind, check_id, check_scope, check_type, clean_text, flat, now,
                    subject_of)

LOCK = threading.RLock()
_TOK = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u9fff]")


def re_tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOK.findall(text or "")]
SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL,
  scope TEXT NOT NULL,
  scope_id TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  subject TEXT NOT NULL DEFAULT '',
  importance REAL NOT NULL DEFAULT 0.5,
  valid_from REAL NOT NULL,
  valid_until REAL,
  version INTEGER NOT NULL DEFAULT 1,
  supersedes TEXT NOT NULL DEFAULT '',
  provenance TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL,
  updated REAL NOT NULL,
  accessed REAL NOT NULL DEFAULT 0,
  hits INTEGER NOT NULL DEFAULT 0,
  gone INTEGER NOT NULL DEFAULT 0,
  folded TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS mem_scope ON memories(scope, scope_id, gone);
CREATE INDEX IF NOT EXISTS mem_subject ON memories(subject, scope, scope_id);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def default_root() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def memory_dir(root: Path) -> Path:
    return Path(root) / "memory"


class Store:
    """One person's memory on this computer. Open with memory.open(root)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = memory_dir(self.root)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "memory.sqlite"
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with LOCK:
            self._snapshot()
            self._db.close()

    def _snapshot(self) -> None:
        rows = [self._row(r) for r in self._db.execute("SELECT * FROM memories WHERE gone=0")]
        p = self.dir / "memory.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(p)

    def _row(self, r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            d["provenance"] = json.loads(d.get("provenance") or "{}")
        except ValueError:
            d["provenance"] = {}
        d["kind"] = as_kind(d["type"], d["scope"])
        d["by"] = (d["provenance"] or {}).get("by") or "learned"
        d["where"] = (d["provenance"] or {}).get("where") or ""
        d["at"] = d["updated"]
        return d

    def live(self, *, scope: str | None = None, scope_id: str | None = None, typ: str | None = None,
             at: float | None = None) -> list[dict]:
        t = now() if at is None else at
        q = "SELECT * FROM memories WHERE gone=0 AND valid_from<=? AND (valid_until IS NULL OR valid_until>?)"
        args: list = [t, t]
        if scope:
            q += " AND scope=?"
            args.append(scope)
        if scope_id is not None:
            q += " AND scope_id=?"
            args.append(scope_id)
        if typ:
            q += " AND type=?"
            args.append(typ)
        q += " ORDER BY updated DESC"
        with LOCK:
            return [self._row(r) for r in self._db.execute(q, args)]

    def get(self, i: str) -> dict | None:
        with LOCK:
            r = self._db.execute("SELECT * FROM memories WHERE id=?", (i,)).fetchone()
        return self._row(r) if r else None

    def write(self, text: str, *, typ: str = "fact", scope: str = "user", scope_id: str = "",
              subject: str = "", importance: float = 0.5, provenance: dict | None = None,
              folded: str = "", valid_from: float | None = None, valid_until: float | None = None,
              replace: str = "", ident: str = "") -> dict | None:
        """Keep one memory. None when it is known already, too short, or a secret."""
        text = clean_text(text)
        if len(text) < 2 or S.blocked(text):
            return None
        typ, scope = check_type(typ), check_scope(scope)
        scope_id = str(scope_id or "")[:80]
        if scope == "user":
            scope_id = ""
        if scope != "user" and not scope_id:
            raise MemoryError(f"{scope} memory needs a scope_id")
        subject = subject_of(text, subject)
        importance = min(1.0, max(0.0, float(importance)))
        prov = dict(provenance or {})
        t = now()
        with LOCK:
            if folded:
                old = self._db.execute("SELECT * FROM memories WHERE folded=? AND gone=0", (folded,)).fetchone()
                if old:
                    if old["text"] == text:
                        return self._row(old)
                    self._db.execute("UPDATE memories SET text=?, subject=?, updated=?, importance=? WHERE id=?",
                                     (text, subject, t, importance, old["id"]))
                    self._db.commit()
                    self._snapshot()
                    return self.get(old["id"])
            for r in self._db.execute(
                    "SELECT * FROM memories WHERE gone=0 AND scope=? AND scope_id=? AND (valid_until IS NULL OR valid_until>?)",
                    (scope, scope_id, t)):
                if flat(r["text"]) == flat(text):
                    return None
            i = ident if ident and ID_OK_SAFE(ident) else secrets.token_hex(6)
            if self._db.execute("SELECT 1 FROM memories WHERE id=?", (i,)).fetchone():
                return self.get(i)
            version, supersedes = 1, ""
            target = None
            if replace:
                target = self._db.execute("SELECT * FROM memories WHERE id=? AND gone=0", (replace,)).fetchone()
            if target is None and subject:
                target = self._db.execute(
                    "SELECT * FROM memories WHERE gone=0 AND scope=? AND scope_id=? AND subject=? AND type=? "
                    "AND (valid_until IS NULL OR valid_until>?) ORDER BY version DESC",
                    (scope, scope_id, subject, typ, t)).fetchone()
            if target is None and not folded:
                target = self._near(scope, scope_id, text, t, typ)
            if target is not None and flat(target["text"]) != flat(text):
                version = int(target["version"]) + 1
                supersedes = target["id"]
                self._db.execute("UPDATE memories SET valid_until=?, updated=? WHERE id=?", (t, t, target["id"]))
            elif target is not None:
                return None
            self._db.execute(
                "INSERT INTO memories(id,type,scope,scope_id,text,subject,importance,valid_from,valid_until,"
                "version,supersedes,provenance,created,updated,accessed,hits,gone,folded) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (i, typ, scope, scope_id, text, subject, importance, valid_from or t, valid_until,
                 version, supersedes, json.dumps(prov, ensure_ascii=False), t, t, 0, 0, 0, folded or ""))
            self._db.commit()
            self._snapshot()
        return self.get(i)

    def _near(self, scope: str, scope_id: str, text: str, t: float, typ: str):
        """A live line of the same type and scope that is about the same thing (token overlap)."""
        want = set(re_tokens(text))
        if len(want) < 3:
            return None
        best, score = None, 0.0
        for r in self._db.execute(
                "SELECT * FROM memories WHERE gone=0 AND scope=? AND scope_id=? AND type=? AND folded='' "
                "AND (valid_until IS NULL OR valid_until>?)", (scope, scope_id, typ, t)):
            got = set(re_tokens(r["text"]))
            if not got:
                continue
            j = len(want & got) / len(want | got)
            if j > score:
                best, score = r, j
        return best if score >= 0.7 else None

    def edit(self, i: str, text: str) -> dict:
        check_id(i)
        text = clean_text(text)
        if len(text) < 2 or S.blocked(text):
            raise MemoryError("this line cannot be kept: too short, or it looks like a key, a password or an ID number")
        row = self.get(i)
        if not row or row["gone"]:
            raise MemoryError("no such memory")
        t = now()
        with LOCK:
            self._db.execute("UPDATE memories SET valid_until=?, updated=? WHERE id=?", (t, t, i))
            nid = secrets.token_hex(6)
            prov = dict(row["provenance"] or {})
            prov["by"] = "said"
            self._db.execute(
                "INSERT INTO memories(id,type,scope,scope_id,text,subject,importance,valid_from,valid_until,"
                "version,supersedes,provenance,created,updated,accessed,hits,gone,folded) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (nid, row["type"], row["scope"], row["scope_id"], text, subject_of(text, row["subject"]),
                 row["importance"], t, None, int(row["version"]) + 1, i, json.dumps(prov, ensure_ascii=False),
                 t, t, 0, 0, 0, row.get("folded") or ""))
            self._db.commit()
            self._snapshot()
        return self.get(nid)

    def patch_prov(self, i: str, **prov) -> dict:
        """Change provenance on a live line (keep: once|always) without rewriting the text."""
        check_id(i)
        row = self.get(i)
        if not row or row["gone"]:
            raise MemoryError("no such memory")
        t = now()
        merged = dict(row["provenance"] or {})
        merged.update({k: v for k, v in prov.items() if v is not None})
        with LOCK:
            self._db.execute("UPDATE memories SET provenance=?, updated=?, importance=? WHERE id=?",
                             (json.dumps(merged, ensure_ascii=False), t,
                              0.95 if merged.get("keep") == "always" else row["importance"], i))
            self._db.commit()
            self._snapshot()
        return self.get(i)

    def forget(self, i: str) -> bool:
        """Delete the line, its versions and its successors from the DB, then checkpoint the WAL."""
        check_id(i)
        with LOCK:
            ids, stack = set(), [i]
            while stack:
                cur = stack.pop()
                if cur in ids:
                    continue
                ids.add(cur)
                row = self._db.execute("SELECT supersedes FROM memories WHERE id=?", (cur,)).fetchone()
                if row and row["supersedes"]:
                    stack.append(row["supersedes"])
                for r in self._db.execute("SELECT id FROM memories WHERE supersedes=?", (cur,)):
                    stack.append(r["id"])
            n = 0
            for x in ids:
                n += self._db.execute("DELETE FROM memories WHERE id=?", (x,)).rowcount
            self._db.commit()
            if n:
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self._db.execute("VACUUM")
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self._snapshot()
        return bool(n)

    def touch(self, ids: list[str]) -> None:
        if not ids:
            return
        t = now()
        with LOCK:
            for i in ids:
                self._db.execute("UPDATE memories SET hits=hits+1, accessed=?, importance=MIN(1.0, importance+0.02) WHERE id=?",
                                 (t, i))
            self._db.commit()

    def history(self, i: str) -> list[dict]:
        out, seen = [], set()
        cur = self.get(i)
        while cur and cur["id"] not in seen:
            seen.add(cur["id"])
            out.append(cur)
            cur = self.get(cur["supersedes"]) if cur.get("supersedes") else None
        return out

    def drop_folded_missing(self, keep: set[str]) -> int:
        t, n = now(), 0
        with LOCK:
            for r in self._db.execute("SELECT id, folded FROM memories WHERE folded!='' AND gone=0"):
                if r["folded"] not in keep:
                    self._db.execute("UPDATE memories SET gone=1, valid_until=?, updated=? WHERE id=?", (t, t, r["id"]))
                    n += 1
            if n:
                self._db.commit()
                self._snapshot()
        return n

    def meta(self, k: str, v: str | None = None) -> str:
        with LOCK:
            if v is None:
                r = self._db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
                return r["v"] if r else ""
            self._db.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
            self._db.commit()
            return v


def ID_OK_SAFE(i: str) -> bool:
    from .types import ID_OK
    return bool(ID_OK.match(i))
