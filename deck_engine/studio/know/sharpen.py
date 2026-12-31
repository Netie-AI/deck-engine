"""What the rules could not read, a model may: processes told in free sentences. Every step it names is proved: its unit exists, and the
name, the role and the papers stand in that unit word for word. A part is asked about once: the answer is
kept with the hash of the text and used again when the file is read again. Company text goes to a model only when intake.reach allows it (the caller passes `ask`, or None)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import find, shelf

MOST_PARTS = 60                 # for one change of the shelf
SIGN = re.compile(r"流程|步骤|首先|然后|接着|之后|最后|负责|提交|评审|审批|确认|\b(?:first|then|after(?:wards)?|finally|responsible|approv|submit|review|step)\w*", re.I)
SYSTEM = """You read numbered lines of a company's process book and write down the processes they describe. A process is work done in steps by people. Leave out everything else.
For every step: "name" (a few words), "role" (who does it), "in" (papers or things needed), "out" (papers or things it gives), "unit" (the line it stands in). Copy every name word for word from that line; what the line does not say stays "" or [].
JSON only: {"processes": [{"name": "", "unit": "U1", "steps": [{"name": "", "role": "", "in": [""], "out": [""], "unit": "U3"}]}]}"""


def _in(word: str, text: str) -> bool:
    w = find.flat(word)
    return len(w) > 1 and w in find.flat(text)


def prove(got: dict, units: dict[str, dict]) -> dict:
    """{"facts", "links"} in the shape of flows.understand, with "unit" ids. Anything that does not stand in its line is left out."""
    facts, links = [], []

    def fact(kind: str, text: str, u: dict) -> int:
        facts.append({"kind": kind, "text": str(text).strip()[:300], "unit": u})
        return len(facts) - 1
    for p in got.get("processes") or [] if isinstance(got, dict) else []:
        if not isinstance(p, dict):
            continue
        steps = []
        for s in p.get("steps") or []:
            u = units.get(str(s.get("unit") or "")) if isinstance(s, dict) else None
            if u and _in(s.get("name") or "", u["quote"]):
                steps.append((s, u))
        head = units.get(str(p.get("unit") or "")) or (steps[0][1] if steps else None)
        if len(steps) < 2 or not head or not any(_in(p.get("name") or "", x["quote"]) for x in units.values()):
            continue
        a = fact("process", p["name"], head)
        for n, (s, u) in enumerate(steps, 1):
            b = fact("step", s["name"], u)
            links.append((b, a, "step", str(n)))
            if _in(s.get("role") or "", u["quote"]):
                links.append((b, fact("role", s["role"], u), "role", ""))
            for kind in ("in", "out"):
                for x in s.get(kind) if isinstance(s.get(kind), list) else []:
                    if isinstance(x, str) and _in(x, u["quote"]):
                        links.append((b, fact("paper", x, u), kind, ""))
    return {"facts": facts, "links": links}


def docs(store: Path, ids: list[str], ask, log=lambda t: None) -> int:
    """The free text of these files, part by part. Returns how many processes were added."""
    todo = []
    with shelf.db(store) as con:
        for d in ids:
            busy = {r["unit"].rsplit(".", 1)[0] for r in con.execute("SELECT unit FROM facts WHERE file=? AND kind IN ('step', 'review')", (d,))}
            for p in con.execute("SELECT * FROM parts WHERE doc=? ORDER BY seq", (d,)).fetchall():
                if p["id"] in busy or len(todo) >= MOST_PARTS:
                    continue
                us = [dict(r) for r in con.execute("SELECT * FROM units WHERE id >= ? AND id < ? ORDER BY para", (p["id"] + ".", p["id"] + "/"))]
                text = "\n".join(u["quote"] for u in us)
                if 60 <= len(text) <= 12_000 and len(SIGN.findall(text)) >= 3:
                    h = hashlib.sha1(text.encode()).hexdigest()
                    old = con.execute("SELECT v FROM meta WHERE k=?", ("sharp:" + h,)).fetchone()
                    todo.append((d, p["id"], us, h, json.loads(old["v"]) if old else None))
    added, n, new, dead = 0, 0, sum(t[4] is None for t in todo), ask is None
    for d, pid, us, h, got in todo:
        units = {f"U{i}": u for i, u in enumerate(us, 1)}
        if got is None:
            if dead:
                continue
            n += 1
            log(f"模型在看第 {n} / {new} 段")
            try:
                got = ask(SYSTEM, "\n".join(f"{k} {u['quote']}" for k, u in units.items()), "processes")
            except Exception as e:                  # no answer: the text is still in the shelf and can be found
                log(f"模型没有回答：{type(e).__name__}")
                dead = True
                continue
        know = prove(got, units)
        with shelf.LOCK, shelf.db(store) as con:
            if not con.execute("SELECT 1 FROM parts WHERE id=?", (pid,)).fetchone():
                continue
            base = f"{d}:m{h[:6]}"
            con.executemany("INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?,?)", [(f"{base}{i}", f["kind"], f["text"], f["unit"]["quote"][:500], d, f["unit"]["name"], f["unit"]["loc"], f["unit"]["id"]) for i, f in enumerate(know["facts"])])
            con.executemany("INSERT INTO links VALUES(?,?,?,?)", [(f"{base}{a}", f"{base}{b}", k, w) for a, b, k, w in know["links"]])
            con.execute("INSERT OR REPLACE INTO meta VALUES(?, ?)", ("sharp:" + h, json.dumps(got, ensure_ascii=False)))
            shelf._touch(con)
        added += sum(f["kind"] == "process" for f in know["facts"])
    return added
