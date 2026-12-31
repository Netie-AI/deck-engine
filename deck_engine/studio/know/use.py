"""The shelf at work for the front page: decks, documents, workbooks, files in the format of a sample, answers in a talk.

    K = pick(store, d, request, ...)     the processes this request speaks of, as facts K1, K2 ... of type "how", inside a budget
    K["facts"]                           for makers that prove by facts: each one names its place in the book
    text(K)                              for makers that read papers as text: a paper of its own that says what it is
    K["hints"]                           where the papers of the project and the process do not agree
    keep(rd, K, out) / of_run(rd)        beside a result (how.json): what was given, what the file really uses

Facts of type "how" say how things are done, never that they happened: they prove a sentence only when it names them (deck_like.Proof), so a
figure of the process can never carry a claim about the project. A request that names no process and no role gets nothing."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import ask as A
from . import find, shelf

BUDGET = 7000                   # characters of the shelf in one job
MOST = 3                        # processes in one job
RULE = {"zh": "标着 [how] 的事实来自知识架，写的是这件事该怎么做（步骤、谁负责、要哪些资料）。它们不是这个项目发生过的事：可以写“按流程应当……”，不能写成已经做了。发生了什么只看其他事实。用到时在 src 里写它的编号。",
        "en": "Facts marked [how] come from the knowledge shelf: how this is done (steps, roles, papers). They are not things that happened in this project: write 'the process asks for', never that it was done. What happened stands only in the other facts. Name their ids in src when you use them."}
WHICH = """A request for a work file and the chapters of the company's process book. Which chapters does the writer need to do it right? Usually none or one; at most 3. Only when the request is about that work.
JSON only: {"names": [""]}"""
CLASH = """You compare how a company says work is done (K1 ...) with what a project's papers say (L1 ...). List only real contradictions: a time limit not kept, another role did it, a step done before the one it needs. Not what is merely missing.
"quote": copied word for word from that line. JSON only: {"items": [{"k": "K2", "l": "L7", "quote": "", "say": "one short sentence in LANG"}]}"""
DONE = re.compile(r"已(?!经不)|完成|做完|通过|签(?:了|字|完|好)|开(?:了|过|完)|结束|到货|交(?:了|付完)|办好|\b(?:done|finished|completed|passed|signed|held|closed|received|approved)\b", re.I)
NOT = re.compile(r"未|没有?|尚|还没|待|计划|准备|将|不(?:通过|合格)|\b(?:not|pending|open|planned|will|to be|tbd)\b", re.I)
DATE = re.compile(r"(20\d\d)[-/.年](\d{1,2})[-/.月](\d{1,2})|(?<!\d)(\d{1,2})月(\d{1,2})日")


def off(p: dict | None) -> bool:
    """The switch of a project: it wants nothing from the shelf."""
    return bool((p or {}).get("no_knowledge"))


def there(store: Path, p: dict | None = None) -> bool:
    return not off(p) and shelf.there(store) and bool(shelf.view(store)["sources"])


def pick(store: Path, p: dict, request: str, lang: str = "zh", papers: list[tuple[str, str]] | None = None, ask=None, skip=(), log=lambda t: None) -> dict | None:
    """What of the shelf belongs to this request. papers: (name, text) of the project, for the hints."""
    if not there(store, p):
        return None
    v, skip = shelf.view(store), {A.part(i) for i in skip or ()}
    free = lambda x: not any(A.part(a["unit"]) in skip for a in x["at"][:1])            # noqa: E731
    named = [q for _, q in A.about(v, request)]
    hit = [q for q in named if free(q)]
    if named and not hit:                               # the person left it out: nothing else is put in its place
        return None
    names = [q["name"] for q in v["processes"]]
    if not hit and ask and names:                       # "请评估这台吊机能不能出发": the words are others, the model knows which chapter it is
        log("看知识里有没有相关的流程")
        try:
            said = [str(n) for n in (ask(WHICH, f"Request: {request[:1500]}\n\nChapters:\n" + "\n".join(f"- {q['name']}: {q['say'][:80]}" for q in v["processes"][:120]), "names").get("names") or [])]
        except Exception:
            said = []
        hit = [q for q in v["processes"] if q["name"] in said and free(q)]
    hit = [q for n, q in enumerate(hit) if not any(q["name"] in o["name"] and q is not o for o in hit[:n])][:MOST]
    facts, used = [], []
    room, zh = BUDGET, lang == "zh"

    def add(text: str, at: dict, names: list[str], proc: str = "") -> bool:
        nonlocal room
        text = ("按流程：" if zh else "By the process: ") + text       # it says what it is wherever it is shown, also in a prompt without types
        if len(text) > room or any(f["text"] == text for f in facts):
            return False
        room -= len(text)
        c = A.cite(at, lang)
        facts.append({"id": f"K{len(facts) + 1}", "type": "how", "text": text, "when": "", "src": [], "from": f"{re.sub(r'[.]\w{2,5}$', '', at['file'])}" + (f" · {proc}" if proc else ""), "names": [n for n in names if len(n) > 1],
                      "unit": at["unit"], "file": at["file"], "loc": c["loc"], "open": c["open"]})
        return True
    for q in hit:
        P = A._n(q, lang)
        used.append({"kind": "how", "id": q["at"][0]["unit"], "name": f"{P} · {q['at'][0]['file']}", "open": A.link(q["at"][0]["unit"])})
        head = [q["goal"] and (f"目的：{q['goal']}" if zh else f"purpose: {q['goal']}"), q["when"] and (f"时限：{q['when']}" if zh else f"time: {q['when']}")]
        if any(head):
            add((f"「{P}」的" if zh else f"{P}, ") + ("，" if zh else "; ").join(x for x in head if x), (q["note"] or q["at"])[0], [P], P)
        for s in q["steps"]:
            role, need, out = ([x["name"] for x in s[k]] for k in ("role", "in", "out"))
            bits = [role and (f"负责：{'、'.join(role)}" if zh else f"by {', '.join(role)}"), need and (f"需要：{'、'.join(need)}" if zh else f"needs {', '.join(need)}"), out and (f"产出：{'、'.join(out)}" if zh else f"gives {', '.join(out)}"),
                    s["template"] and (f"模板：{'、'.join(s['template'])}" if zh else f"template {', '.join(s['template'])}"), s["when"] and (f"时限：{s['when']}" if zh else f"when: {s['when']}")]
            add((f"「{P}」第 {s['n']} 步 {A._n(s, lang)}。" if zh else f"{P}, step {s['n']}: {A._n(s, lang)}. ") + ("；" if zh else "; ").join(x for x in bits if x), s["at"], [A._n(s, lang), *role, *need, *out], P)
        X = {x["key"]: x for x in v["papers"]}
        for x in q["need"]:
            who = "、".join(g["name"] for g in X[x["key"]]["from"])
            if who:
                add(f"「{P}」要的资料「{x['name']}」由{who}给" if zh else f"{P} needs {x['name']}, given by {who}", x["at"], [x["name"], who], P)
        for r in q["review"]:
            add(f"「{P}」有评审：{r['name']}（{A.say(r['at']['quote'], lang)[:160]}）" if zh else f"{P} has a review: {r['name']} ({A.say(r['at']['quote'], lang)[:160]})", r["at"], [r["name"]], P)
        for n in q["next"]:
            nx = next(y for y in v["processes"] if y["key"] == n)
            add(f"「{P}」之后是「{A._n(nx, lang)}」" if zh else f"After {P} comes {A._n(nx, lang)}", q["at"][0], [A._n(nx, lang)], P)
    if not hit:                                         # no process, but a passage that is about exactly this (a rule, a note)
        words = find.content(re.sub(r"胶片|幻灯片?|演示|文档|报告|汇报|表格|台账|周报|纪要|一?[份张页个]|写|\b(?:deck|slides?|report|document|sheet|workbook|page)s?\b", " ", request))[:14]
        if len(words) >= 2:
            with shelf.db(store) as con:
                for x in find.places(con, words, 6):
                    if x["cover"] >= .75 and A.part(x["id"]) not in skip and add(A.say(x["text"], lang)[:500], {"unit": x["id"], "file": x["file"], "loc": x["loc"], "quote": x["text"]}, []):
                        used.append({"kind": "how", "id": x["id"], "name": f"{x['text'][:24]} · {x['file']}", "open": A.link(x["id"])})
    if not facts:
        return None
    K = {"facts": facts, "used": used, "hints": [], "lang": lang}
    if papers:
        K["hints"] = [h for q in hit for h in check(q, papers, v, lang)]
        if ask and hit:
            log("对照流程和资料")
            K["hints"] += clash(K["facts"], papers, ask, lang)
        K["hints"] = K["hints"][:8]
    return K


def names(store: Path, p: dict, request: str, lang: str = "zh") -> list[str]:
    """The processes a request speaks of, for the line on the plan card. No model."""
    return [A._n(q, lang) for _, q in A.about(shelf.view(store), request)[:MOST]] if there(store, p) else []


def text(K: dict) -> tuple[str, str]:
    """The shelf as a paper of its own for makers that read lines, with a first line that says what it is."""
    zh = K["lang"] == "zh"
    head = "[知识架：这件事该怎么做。不是本项目发生过的事，不能写成已经做了]" if zh else "[knowledge shelf: how this is done. Not what happened in this project; never write it as done]"
    return ("知识：" if zh else "Knowledge: ") + (K["facts"][0]["from"].split(" · ")[0]), head + "\n" + "\n".join(f["text"] for f in K["facts"])


# ------------------------------------------------------------------ the papers against the process

def _date(t: str) -> tuple | None:
    m = DATE.search(t)
    return None if not m else (int(m[1]), int(m[2]), int(m[3])) if m[1] else (0, int(m[4]), int(m[5]))


def _spoken(names: list[str], line: str) -> bool:
    """Is this thing named in the line, whole or with all of its words?"""
    f, bag = find.flat(line), None
    for n in names:
        a = find.flat(n)
        if len(a) >= 2 and a in f:
            return True
        need = [t for t in find.tokens(n) if t not in find.STOP]
        if len(need) >= 3:
            bag = bag if bag is not None else set(find.tokens(line))
            if sum(t in bag for t in need) / len(need) >= .8:
                return True
    return False


def check(p: dict, papers: list[tuple[str, str]], v: dict, lang: str) -> list[dict]:
    """Rules only: a paper the process wants and nobody has seen, a step nobody mentions while a later one is done, two steps in the wrong order."""
    zh, out = lang == "zh", []
    X, P = {x["key"]: x for x in v["papers"]}, A._n(p, lang)
    lines = [(n, ln) for n, t in papers for ln in t.splitlines() if ln.strip()]
    whole = [("", n) for n, _ in papers] + lines
    if not lines:
        return []
    for x in p["need"]:
        y = X[x["key"]]
        if not any(_spoken(y["names"], ln) for _, ln in whole):
            who = "、".join(g["name"] for g in y["from"])
            out.append({"kind": "missing", "text": (f"「{P}」要「{A._n(y, lang)}」，这个项目的资料里没有看到。" + (f"由{who}给。" if who else "")) if zh else f"{P} needs {A._n(y, lang)}; the papers of this project do not show it." + (f" {who} gives it." if who else ""), "open": A.link(x["at"]["unit"]), "loc": A.loc(x["at"]["loc"], lang)})
    seen = []
    for s in p["steps"]:
        names = [c for n in s["names"] for c in find.core(n)]
        got = [ln for _, ln in lines if _spoken(names, ln)]
        done = [ln for ln in got if DONE.search(ln) and not NOT.search(ln)]
        seen.append((s, got, done))
    last = max((i for i, (_, _, d) in enumerate(seen) if d), default=-1)
    for i, (s, got, done) in enumerate(seen):
        made = any(_spoken(X[x["key"]]["names"], ln) for x in s["out"] for _, ln in whole)          # its result is there: the step was done
        if i < last and not got and not made:
            t = seen[last][0]
            out.append({"kind": "skipped", "text": f"「{P}」第 {s['n']} 步「{A._n(s, lang)}」在资料里没有看到，但第 {t['n']} 步「{A._n(t, lang)}」已经写了完成。" if zh else f"{P}: step {s['n']} ({A._n(s, lang)}) is nowhere in the papers, but step {t['n']} ({A._n(t, lang)}) is written as done.", "open": A.link(s["at"]["unit"]), "loc": A.loc(s["at"]["loc"], lang)})
    dated = [(s, next((x for x in map(_date, done) if x), None)) for s, _, done in seen]
    dated = [(s, d) for s, d in dated if d]
    for (a, x), (b, y) in zip(dated, dated[1:]):
        if (y[1:] if not (x[0] and y[0]) else y) < (x[1:] if not (x[0] and y[0]) else x):
            say = lambda d: f"{d[1]}月{d[2]}日" if zh else f"{d[2]}/{d[1]}"         # noqa: E731
            out.append({"kind": "order", "text": f"「{P}」里「{A._n(b, lang)}」（{say(y)}）写在「{A._n(a, lang)}」（{say(x)}）之前，和流程的先后不一样。" if zh else f"{P}: {A._n(b, lang)} ({say(y)}) is dated before {A._n(a, lang)} ({say(x)}); the process has them the other way round.", "open": A.link(b["at"]["unit"]), "loc": A.loc(b["at"]["loc"], lang)})
    return out


def clash(facts: list[dict], papers: list[tuple[str, str]], ask, lang: str) -> list[dict]:
    """What only a reader sees (another role did it, a time limit not kept). Both sides are proved: the place in the book and the words in the paper."""
    lines, size = {}, 0
    for n, t in papers:
        for ln in t.splitlines():
            if len(ln.strip()) > 5 and size < 14_000:
                lines[f"L{len(lines) + 1}"] = (n, ln.strip()[:300])
                size += len(ln)
    by = {f["id"]: f for f in facts}
    try:
        got = ask(CLASH.replace("LANG", "Simplified Chinese" if lang == "zh" else "English"), "Process:\n" + "\n".join(f"{f['id']} {f['text']}" for f in facts) + "\n\nPapers:\n" + "\n".join(f"{k} {ln}" for k, (_, ln) in lines.items()), "items").get("items") or []
    except Exception:
        return []
    out = []
    for x in got[:4]:
        f, ln, q = by.get(x.get("k")) if isinstance(x, dict) else None, lines.get(x.get("l")) if isinstance(x, dict) else None, find.flat(str(x.get("quote") or "")) if isinstance(x, dict) else ""
        if f and ln and len(q) >= 4 and q in find.flat(ln[1]) and str(x.get("say") or "").strip():
            out.append({"kind": "clash", "text": f"{str(x['say']).strip()[:160]}（{ln[0]}：{ln[1][:80]}）" if lang == "zh" else f"{str(x['say']).strip()[:160]} ({ln[0]}: {ln[1][:80]})", "open": f["open"], "loc": f["loc"]})
    return out


# ------------------------------------------------------------------ beside a result

def cited(pages: list[dict]) -> dict[str, list[int]]:
    """{fact id: [pages, from 1]} of a deck whose blocks name their facts."""
    out: dict[str, list[int]] = {}
    for n, p in enumerate(pages, 1):
        for i in dict.fromkeys(i for b in p.get("blocks") or [] for i in b.get("facts") or [] if str(i).startswith("K")):
            out.setdefault(i, []).append(n)
    return out


def _load(f: Path) -> dict | None:
    try:
        return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def of_run(rd: Path) -> dict | None:
    return _load(Path(rd) / "how.json")


def save(rd: Path, K: dict) -> None:
    (Path(rd) / "how.json").write_text(json.dumps(K, ensure_ascii=False, indent=1), "utf-8")


def words_of(rd: Path) -> str:
    """The words of a finished file, for the question whether a role or a paper of the process stands in it."""
    if (spec := _load(rd / "spec.json")):
        return json.dumps(spec, ensure_ascii=False)
    if (rd / "out.pptx").is_file():
        from ..require import pptx_text
        return pptx_text((rd / "out.pptx").read_bytes())
    if (rd / "out.xlsx").is_file():
        from openpyxl import load_workbook
        wb = load_workbook(rd / "out.xlsx", read_only=True, data_only=True)
        try:
            return "\n".join(str(c) for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for c in r if c is not None)
        finally:
            wb.close()
    return ""


def settle(rd: Path, parent: Path | None = None) -> dict | None:
    """how.json of a result, brought up to date with the file: a deck names its facts block by block; in another file a fact counts as used
    when two of its names stand in the words. A changed file takes the facts of the one before it along."""
    K = of_run(rd) or (of_run(parent) if parent else None)
    if not K:
        return None
    g = _load(rd / "pages.json") or {}
    deck = bool(g.get("pages")) and not g.get("same") and not g.get("own")
    where, flat = (cited(g["pages"]), "") if deck else ({}, find.flat(words_of(rd)))
    for f in K["facts"]:
        if deck:
            f["on"] = [n + (g.get("first") or 0) for n in where.get(f["id"], [])]
            f["used"] = bool(f["on"])
        else:
            ns = [n for n in f["names"] if find.flat(n) in flat]
            f["used"] = len(ns) >= min(2, len(f["names"])) if f["names"] else find.flat(f["text"])[4:28] in flat
    live = {f["unit"] for f in K["facts"] if f["used"]} | {f["from"].split(" · ")[-1] for f in K["facts"] if f["used"]}
    K["used"] = [u for u in K.setdefault("all", K["used"]) if u["id"] in live or u["name"].split(" · ")[0] in live]
    save(rd, K)
    return K


def told(K: dict) -> dict:
    """For the page of a result: what of the process stands in this file and where it comes from, and where the papers do not agree."""
    return {"items": [{"text": f["text"], "on": f.get("on") or [], "from": f["from"], "loc": f["loc"], "open": f["open"]} for f in K["facts"] if f.get("used")][:30], "hints": K["hints"]}


# ------------------------------------------------------------------ a question in a talk

MINE = re.compile(r"(?:这个|本|我们|我|该)(?:项目|单|客户|周|月)|(?:了|过)(?:吗|没|没有)|目前|现在|进度|到哪|上周|本周|\b(?:this project|our project|so far|this week|last week|already|status)\b", re.I)


def question(store: Path, p: dict, text: str) -> bool:
    """"交付评审要准备哪些资料" without a question mark is a question all the same, when the book has the answer and no file is asked for."""
    from ..work.brief import WORDS
    if not there(store, p) or not A.HOW.search(text) or any(re.search(w, text, re.I) for _, w in WORDS) or re.search(r"(?:做|写|弄|生成|整理|出)(?:一?[个份张页条封]|成)|\b(?:make|create|write|draft|build)\b", text, re.I):
        return False
    return A.structured(shelf.view(store), text, A.lang_of(text)) is not None


def talk(store: Path, p: dict, q: str, papers: list[tuple[str, str]], ask=None, skip=()) -> dict | None:
    """The answer of the shelf when the question is about how things are done, else None: what happened is a question to the papers."""
    if not there(store, p):
        return None
    how = bool(A.HOW.search(q))
    if papers and (not how or MINE.search(q)):
        return None
    lang = A.lang_of(q)
    r = A.reply(store, q, ask, lang, skip)
    if not r["found"]:
        return r if how and not papers else None
    v, hints = shelf.view(store), []
    if papers and r.get("what") in ("process", "step"):
        hints = [h for x in v["processes"] if x["key"] in r["keys"] for h in check(x, papers, v, lang)][:6]
    used, seen = [], set()
    for c in r["cites"]:
        if (k := A.part(c["id"])) not in seen and len(used) < 8:
            seen.add(k)
            used.append({"kind": "how", "id": c["id"], "name": f"{c['loc'].split(' › ')[0]} · {c['file']}", "open": c["open"]})
    return {**r, "hints": hints, "used": used}
