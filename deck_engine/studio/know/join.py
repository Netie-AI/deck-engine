"""All sources as one book: the same process out of a web page, a Word file and a list is one process, with every place it was found.

The fullest source gives the steps; the others add what it does not say. Where two sources disagree, where a step has nobody, where two
roles look like one, the person is asked (`asks`), one tap each; the answers are kept in the shelf and hold for later versions too."""
from __future__ import annotations

import re
from collections import defaultdict

from .find import flat, tokens
from .flows import key

MOST_ASKS = 12


def empty() -> dict:
    return {"processes": [], "roles": [], "papers": [], "asks": [], "sources": {}}


def _show(name: str) -> str:
    """现场勘察流程 is shown as 现场勘察 beside the word "process"."""
    t = re.sub(r"(?<=[\u3400-\u9fff]{3})流程$|\s+(?:process|procedure)$", "", name, flags=re.I).strip()
    return t or name


def book(con, all_: bool = False) -> dict:
    live = "" if all_ else " WHERE s.live=1"
    docs = {r["id"]: dict(r) for r in con.execute(f"SELECT d.id, d.name, d.source, s.at, s.kind FROM docs d JOIN sources s ON s.id=d.source{live}")}
    F = {r["id"]: dict(r) for r in con.execute("SELECT * FROM facts") if r["file"] in docs}
    out_of, into = defaultdict(list), defaultdict(list)
    for a, b, k, w in con.execute("SELECT a, b, kind, why FROM links"):
        if a in F and b in F:
            out_of[a].append((k, b, w))
            into[b].append((k, a, w))
    said = {r["key"]: r["a"] for r in con.execute("SELECT key, a FROM answers")}

    # names: 质检工程师 and Quality engineer are one role when any source says so, or the person did
    alias: dict[tuple[str, str], str] = {}

    def top(kind: str, k: str) -> str:
        while (up := alias.get((kind, k))) and up != k:
            k = up
        return k

    def one(kind: str, a: str, b: str) -> None:
        a, b = top(kind, a), top(kind, b)
        if a != b:
            alias[(kind, b)] = a
    shown: dict[tuple[str, str], list[str]] = defaultdict(list)
    for i, f in F.items():
        if f["kind"] in ("process", "role", "paper", "ask", "next", "review"):
            kind = {"ask": "role", "next": "process"}.get(f["kind"], f["kind"])
            k = key(f["text"])
            shown[(kind, k)].append(f["text"])
            for lk, b, _ in out_of[i]:
                if lk == "alias" and key(F[b]["text"]) != k:
                    shown[(kind, key(F[b]["text"]))].append(F[b]["text"])
                    one(kind, k, key(F[b]["text"]))
    for k, a in said.items():
        if k.startswith("role|") and a == "yes":
            _, x, y = k.split("|")
            one("role", x, y)
    group = defaultdict(lambda: defaultdict(int))
    for (kind, k), ns in shown.items():
        for n in ns:
            group[(kind, top(kind, k))][n] += 1

    def names(kind: str, k: str) -> list[str]:
        g = group.get((kind, k)) or {}
        ns = sorted(g, key=lambda n: (-bool(re.search(r"[\u3400-\u9fff]", n)), -g[n], len(n)))
        out, seen = [], set()
        for n in ns:
            n = _show(n) if kind == "process" else n
            if flat(n) not in seen:
                seen.add(flat(n))
                out.append(n)
        return out or [k]

    def at(i: str) -> dict:
        f = F[i]
        return {"unit": f["unit"], "file": f["name"], "loc": f["loc"], "quote": f["quote"]}

    def things(i: str, kind: str, what: str) -> list[dict]:
        out = []
        for k, b, _ in out_of[i]:
            if k == kind:
                kk = top(what, key(F[b]["text"]))
                if not any(x["key"] == kk for x in out):
                    out.append({"key": kk, "name": names(what, kk)[0], "at": at(b), "id": b})
        return out

    def words(i: str, kind: str) -> list[str]:
        return list(dict.fromkeys(F[b]["text"] for k, b, _ in out_of[i] if k == kind))

    # who gives a paper: said in so many words, or the role of the step it comes out of
    giver: dict[str, list[dict]] = defaultdict(list)
    tmpl: dict[str, list[str]] = defaultdict(list)
    for i, f in F.items():
        if f["kind"] == "paper":
            k = top("paper", key(f["text"]))
            giver[k] += [{**x, "said": True} for x in things(i, "from", "role") if not any(x["key"] == y["key"] for y in giver[k])]
            tmpl[k] += [t for t in words(i, "template") if t not in tmpl[k]]

    # processes
    found = defaultdict(list)
    for i, f in F.items():
        if f["kind"] == "process":
            found[top("process", key(f["text"]))].append(i)
    procs, asks = {}, []
    for k, ids in found.items():
        many = []
        for i in ids:
            steps = sorted(((int(w) if str(w).isdigit() else 999, a) for lk, a, w in into[i] if lk == "step"))
            by = [a for _, a in steps]
            many.append({"id": i, "steps": by, "weight": len(by) * 10 + sum(len(out_of[a]) for a in by)})
        full = [m for m in many if m["steps"]]
        full.sort(key=lambda m: -m["weight"])
        # two sources, two orders: who is right?
        shape = lambda m: [key(F[a]["text"]) for a in m["steps"]]            # noqa: E731
        first = {}
        for m in full:
            s = tuple(shape(m))
            if s not in first and not any(_near(s, t) for t in first):
                first[s] = m
        qk = f"steps|{k}"
        pick = full[0] if full else None
        if len(first) > 1 and len({F[m["id"]]["file"] for m in first.values()}) > 1:
            if said.get(qk):
                pick = next((m for m in full if F[m["id"]]["file"] == said[qk]), pick)
            else:
                ms = list({F[m["id"]]["file"]: m for m in first.values()}.values())[:4]
                asks.append({"key": qk, "rank": 0, "kind": "steps", "process": names("process", k)[0], "options": [{"a": F[m["id"]]["file"], "name": F[m["id"]]["name"], "say": " → ".join(F[a]["text"] for a in m["steps"][:7]), "unit": F[m["id"]]["unit"]} for m in ms]})
        steps = []
        for n, a in enumerate(pick["steps"] if pick else [], 1):
            s = {"n": n, "name": F[a]["text"], "names": [F[a]["text"], *words(a, "alias")], "role": things(a, "role", "role"), "in": things(a, "in", "paper"), "out": things(a, "out", "paper"), "template": words(a, "template"), "review": things(a, "review", "review"),
                 "when": " ".join(words(a, "when"))[:200], "goal": " ".join(words(a, "goal"))[:300], "ask": things(a, "ask", "role"), "at": at(a), "also": []}
            sk = key(s["name"])
            for m in full:
                if m is pick:
                    continue
                b = next((b for b in m["steps"] if key(F[b]["text"]) == sk), None)
                if b:
                    s["also"].append(at(b))
                    s["names"] += [w for w in words(b, "alias") if w not in s["names"]]
                    for part, kind, what in (("role", "role", "role"), ("in", "in", "paper"), ("out", "out", "paper"), ("ask", "ask", "role")):
                        s[part] = s[part] or things(b, kind, what)
                    s["template"] = s["template"] or words(b, "template")
                    s["when"] = s["when"] or " ".join(words(b, "when"))[:200]
            if not s["role"] and (a2 := said.get(f"who|{k}|{sk}")) and a2 != "no":
                s["role"] = [{"key": a2, "name": names("role", a2)[0], "at": s["at"], "id": "", "told": True}]
            steps.append(s)
        ns = names("process", k)
        get = lambda kind: list(dict.fromkeys(w for i in ids for w in words(i, kind)))                          # noqa: E731
        both = lambda kind, what: list({x["key"]: x for i in ids for x in things(i, kind, what)}.values())      # noqa: E731
        procs[k] = {"key": k, "name": ns[0], "names": ns, "codes": get("code"), "goal": (get("goal") or [""])[0], "when": (get("when") or [""])[0], "steps": steps, "role": both("role", "role"), "in": both("in", "paper"), "out": both("out", "paper"),
                    "template": get("template"), "review": both("review", "review"), "ask": both("ask", "role"), "next": [x["key"] for x in both("next", "process")], "before": [], "files": list(dict.fromkeys(F[i]["name"] for i in ids)),
                    "at": [at(i) for i in sorted(ids, key=lambda i: -len(into[i]))], "units": sorted({F[i]["unit"] for i in ids} | {F[a]["unit"] for m in many for a in m["steps"]}),
                    "note": [at(b) for i in ids for lk, b, _ in out_of[i] if lk in ("goal", "when")][:1]}
        for i in ids:
            for lk, b, _ in out_of[i]:
                if lk == "prev":
                    procs[k]["before"].append(top("process", key(F[b]["text"])))
    for p in procs.values():
        for s in p["steps"]:
            for x in s["out"]:
                giver[x["key"]] += [{**r, "said": False, "process": p["key"], "step": s["n"]} for r in s["role"] if not any(r["key"] == y["key"] for y in giver[x["key"]])]
    for p in procs.values():
        p["next"] = [n for n in dict.fromkeys(p["next"]) if n in procs and n != p["key"]]
    for p in procs.values():
        for n in p["before"]:
            if n in procs and p["key"] not in procs[n]["next"]:
                procs[n]["next"].append(p["key"])
    for p in procs.values():
        p["before"] = [q["key"] for q in procs.values() if p["key"] in q["next"]]
        made = {x["key"] for s in p["steps"] for x in s["out"]}
        need, seen = [], set()
        for s in [{"in": p["in"], "n": 0}, *p["steps"]]:            # what has to come from outside this process
            for x in s["in"]:
                if x["key"] not in made and x["key"] not in seen:
                    seen.add(x["key"])
                    need.append({**x, "step": s["n"]})
        p["need"] = need
        p["say"] = _say(p)

    # papers and roles, seen from their own side
    papers, roles = {}, {}

    def paper(x: dict) -> dict:
        return papers.setdefault(x["key"], {"key": x["key"], "name": x["name"], "names": names("paper", x["key"]), "codes": [], "from": [], "template": tmpl.get(x["key"], []), "used": [], "made": [], "at": x["at"]})

    def role(x: dict) -> dict:
        return roles.setdefault(x["key"], {"key": x["key"], "name": x["name"], "names": names("role", x["key"]), "codes": [], "does": [], "gives": [], "duty": "", "ask": [], "at": x["at"]})
    for p in procs.values():
        for x in p["role"]:
            role(x)["does"].append({"process": p["key"], "step": 0, "name": p["name"]})
        for s in [{"n": 0, "name": "", "in": p["in"], "out": p["out"], "role": [], "template": []}, *p["steps"]]:
            for x in s["in"]:
                paper(x)["used"].append({"process": p["key"], "step": s["n"]})
            for x in s["out"]:
                y = paper(x)
                y["made"].append({"process": p["key"], "step": s["n"]})
                if s["template"] and len(s["out"]) == 1:
                    y["template"] = list(dict.fromkeys([*y["template"], *s["template"]]))
            for x in s["role"]:
                role(x)["does"].append({"process": p["key"], "step": s["n"], "name": s["name"]})
    for i, f in F.items():
        k = top("role" if f["kind"] in ("role", "ask") else "paper", key(f["text"]))
        x = {"key": k, "at": at(i)}
        if f["kind"] == "paper":
            paper({**x, "name": names("paper", k)[0]})
        if f["kind"] in ("role", "ask"):
            r = role({**x, "name": names("role", k)[0]})
            if (g := words(i, "goal")) and not r["duty"]:
                r["duty"], r["at"] = g[0], at(i)
            r["ask"] += [y for y in things(i, "ask", "role") if y["key"] != k and not any(y["key"] == z["key"] for z in r["ask"])]
    for k, x in papers.items():
        if not giver[k] and (a := said.get(f"give|{k}")) and a not in ("no", "") and a in roles:
            giver[k] = [{"key": a, "name": roles[a]["name"], "said": True, "told": True}]
        x["from"] = [{k2: g[k2] for k2 in ("key", "name", "said", "process", "step", "told") if k2 in g} for g in giver[k]]
        for g in x["from"]:
            if g["key"] in roles and k not in roles[g["key"]]["gives"]:
                roles[g["key"]]["gives"].append(k)
        x["say"] = "、".join(g["name"] for g in x["from"])
    for r in roles.values():
        r["say"] = r["duty"] or "、".join(dict.fromkeys(d["name"] for d in r["does"]))[:60]

    # what it is not sure about
    rs = [r for r in roles.values() if r["does"] or r["gives"]]
    for n, a in enumerate(rs):
        for b in rs[n + 1:]:
            qk = "role|" + "|".join(sorted((a["key"], b["key"])))
            if qk in said or not _alike(a["key"], b["key"]) or {(d["process"], d["step"]) for d in a["does"]} & {(d["process"], d["step"]) for d in b["does"] if d["step"]}:
                continue
            asks.append({"key": qk, "rank": 1, "kind": "role", "a": a["name"], "b": b["name"], "options": [{"a": "yes"}, {"a": "no"}], "unit": b["at"]["unit"]})
    for p in procs.values():
        team = list({x["key"]: x["name"] for s in p["steps"] for x in s["role"]}.items())[:4]
        for s in p["steps"]:
            qk = f"who|{p['key']}|{key(s['name'])}"
            if not s["role"] and team and qk not in said:
                asks.append({"key": qk, "rank": 2, "kind": "who", "process": p["name"], "step": s["name"], "options": [*({"a": a, "name": n} for a, n in team), {"a": "no"}], "unit": s["at"]["unit"]})
        for x in p["need"]:
            qk = f"give|{x['key']}"
            if not papers[x["key"]]["from"] and team and qk not in said and not any(q["key"] == qk for q in asks):
                asks.append({"key": qk, "rank": 3, "kind": "give", "process": p["name"], "paper": x["name"], "options": [*({"a": a, "name": n} for a, n in team), {"a": "no"}], "unit": x["at"]["unit"]})
    asks.sort(key=lambda q: q["rank"])
    order = _order(procs)
    return {"processes": [procs[k] for k in order], "roles": sorted(roles.values(), key=lambda r: -len(r["does"])), "papers": sorted(papers.values(), key=lambda x: -(len(x["used"]) + len(x["made"]))), "asks": asks[:MOST_ASKS], "more_asks": max(0, len(asks) - MOST_ASKS),
            "sources": {d["source"]: d["at"] for d in docs.values()}}


def _say(p: dict) -> str:
    return p["goal"] or " → ".join(s["name"] for s in p["steps"][:4])


def _near(a: tuple, b: tuple) -> bool:
    """The same steps in the same order, written a little differently or in the other language."""
    if a == b:
        return True
    if len(a) != len(b):
        return False
    zh = lambda t: sum(any("\u3400" <= c <= "\u9fff" for c in x) for x in t) * 2 > len(t)       # noqa: E731
    if zh(a) != zh(b):                          # one book in Chinese, one in English, as many steps: not a contradiction
        return True
    same = sum(x == y or _part(x, y) >= .5 for x, y in zip(a, b))
    return same == len(a)


def _part(a: str, b: str) -> float:
    x, y = set(tokens(a)) or {a}, set(tokens(b)) or {b}
    return len(x & y) / len(x | y)


def _alike(a: str, b: str) -> bool:
    """质检工程师 and 质检员, project manager and project managers."""
    if a.isascii() != b.isascii():
        return False
    if a.isascii():
        return a.rstrip("s") == b.rstrip("s") or (min(len(a), len(b)) > 5 and (a in b or b in a))
    tail = re.compile(r"(?:工程师|专员|经理|主管|负责人|队长|员|师|岗|部)$")
    x, y = tail.sub("", a), tail.sub("", b)
    return len(x) >= 2 and x == y and x not in (a, b) and not {a[-2:], b[-2:]} >= {"经理", "程师"} or min(len(a), len(b)) > 3 and (a in b or b in a)


def _order(procs: dict) -> list[str]:
    """First what comes first: along the "next" links, else as found."""
    out, busy = [], set()

    def go(k: str) -> None:
        if k in busy:
            return
        busy.add(k)
        for b in procs[k]["before"]:
            go(b)
        out.append(k)
    for k in procs:
        go(k)
    return out
