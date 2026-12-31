"""A question to the shelf: answered from what stands in it, every line with its place, or "I do not find this".

Questions about a process (which papers, who gives them, which steps, who does it, which template, what next) are answered by rules from the
joined book: those answers cannot be wrong about what the book says. A free question goes to the places that hold its words; a model, when
one is connected, writes the sentence from them, and what it writes is checked: no figure and no role that the cited places do not hold."""
from __future__ import annotations

import re
from pathlib import Path

from . import find, shelf
from .flows import field

HOW = re.compile(r"流程|步骤|怎么(?:走|办|做|申请|弄)|如何|谁(?:来|给|负责|批|提供|做|主持|参加|出)|找谁|问谁|哪(?:些|几份|几个)(?:资料|材料|文件|文档|角色|人|步)|(?:要|需要)(?:准备|带|交|提交|哪些)|准备什么|模板|下一步|接下来|评审|先做什么|多久|什么时候|时限|"
                 r"\b(?:which|what) (?:papers|documents|docs|files|forms?|steps?|roles?|templates?)|\bwho\b|\bhow (?:do|does|to|is)\b|\bprocess|\bprocedure|\bsteps?\b|\btemplate|\bwhat (?:comes )?next|\bneed(?:ed)? for\b|\bprepare\b", re.I)
PAPERS = re.compile(r"资料|材料|文件|文档|准备|单据|带什么|交什么|papers?|documents?|docs?\b|files?|prepare|need", re.I)
WHO = re.compile(r"谁|找谁|问谁|哪个(?:角色|人|部门)|\bwho\b|whom|responsible|which role", re.I)
STEPS = re.compile(r"步骤|流程|怎么(?:走|做|办)|如何|先.*后|几步|steps?|process|how (?:do|does|to|is)|procedure", re.I)
TEMPLATE = re.compile(r"模板|表单|template|form\b", re.I)
WHEN = re.compile(r"多久|什么时候|时限|几天|多少天|期限|截止|when|how long|deadline|time limit", re.I)
NEXT = re.compile(r"下一(?:步|个)|接下来|之后|后面(?:是|做)|\bnext\b|afterwards|after that", re.I)
OUT = re.compile(r"输出|产出|交付件|出什么|得到什么|output|deliverable|result", re.I)
WHY = re.compile(r"目的|为什么|干什么用|是什么|什么是|what is|purpose|why", re.I)

LABEL = {"zh": {"role": "负责", "in": "需要", "out": "产出", "tmpl": "模板", "review": "评审", "from": "谁给", "ask": "找谁", "next": "下一个流程", "prev": "上一个流程", "when": "时限", "goal": "说明", "code": "简称", "n": "第", "process": "流程", "step": "步骤", "paper": "资料", "steps": "步骤", "name": "", "en": ""},
         "en": {"role": "role", "in": "needs", "out": "gives", "tmpl": "template", "review": "review", "from": "from", "ask": "ask", "next": "next", "prev": "before", "when": "when", "goal": "about", "code": "short", "n": "no.", "process": "process", "step": "step", "paper": "paper", "steps": "steps", "name": "", "en": ""}}
SYSTEM = """You answer a question about how things are done in a company, from numbered places of its own process book. Use only these places. Say it in 1 to 5 short, plain sentences, in the language of the question. Name roles and papers exactly as they stand.
When the places do not say it, answer {"answer": "", "src": []}. Never add what is usual elsewhere.
JSON only: {"answer": "", "src": ["K1"]}"""
WORDS = """Somebody searches a process book. Give 4 to 10 search words that would stand in the passage they need: synonyms, the usual business terms, in Chinese and in English. JSON only: {"words": [""]}"""


def lang_of(t: str) -> str:
    from ..work.brief import lang_of as f
    return f(t)


def say(text: str, lang: str = "zh") -> str:
    """A row or an object of a data book in words a person reads: "name：交付评审 | owner：项目经理" -> "交付评审 | 负责：项目经理"."""
    if "：" not in text:
        return text
    out = []
    for bit in text.split(" | "):
        k, c, v = bit.partition("：")
        f = field(k) if c else ""
        lb = "" if k.lower() in ("text", "内容", "正文") else LABEL[lang].get(f)
        out.append(bit if lb is None else v if not lb else f"{lb}：{v}" if lang == "zh" else f"{lb}: {v}")
    return " | ".join(out)


def _join(xs, lang: str) -> str:
    return ("、" if lang == "zh" else ", ").join(xs)


def part(uid: str) -> str:
    return uid.rsplit(".", 1)[0]


def link(uid: str) -> str:
    return f"/knowledge/#/at/{uid}"


LOCS = [(r"\bparagraph (\d+)", r"第 \1 段"), (r"\btable (\d+) row (\d+)", r"第 \1 张表第 \2 行"), (r"\btable (\d+)", r"第 \1 张表"), (r"\b(?:page|slide) (\d+)", r"第 \1 页"), (r"\bline (\d+)", r"第 \1 行"), (r"\brow (\d+)", r"第 \1 行"), (r"\bnotes\b", "备注")]


def loc(t: str, lang: str = "zh") -> str:
    """Where it stands, in words: "table 2 row 3" -> "第 2 张表第 3 行"."""
    if lang == "zh":
        for a, b in LOCS:
            t = re.sub(a, b, t)
    return t


def cite(at: dict, lang: str = "zh") -> dict:
    return {"id": at["unit"], "file": at["file"], "loc": loc(at["loc"], lang), "quote": say(at["quote"], lang), "open": link(at["unit"])}


def about(v: dict, text: str) -> list[tuple[float, dict]]:
    """The processes a sentence speaks of, the surest first."""
    got = sorted(((find.mentions(text, p), p) for p in v["processes"]), key=lambda x: -x[0])
    return [(s, p) for s, p in got if s >= .7]


def flow_of(p: dict, lang: str = "zh", R: dict | None = None) -> dict:
    """What the small flow picture of an answer draws."""
    return {"key": p["key"], "name": _n(p, lang), "steps": [{"n": s["n"], "name": _n(s, lang), "role": _join([_n((R or {}).get(x["key"], x), lang) for x in s["role"]], lang), "open": f"/knowledge/#/p/{p['key']}/{s['n']}"} for s in p["steps"]][:12]}


def _n(x: dict, lang: str) -> str:
    """The name in the language of the reader when the book has one."""
    want = (lambda n: bool(re.search(r"[\u3400-\u9fff]", n))) if lang == "zh" else (lambda n: n.isascii())
    return next((n for n in x.get("names") or [] if want(n)), x["name"])


def structured(v: dict, q: str, lang: str) -> dict | None:
    """The answer of the rules, or None when the question names nothing the book has a chapter for."""
    zh = lang == "zh"
    P, R, X = ({x["key"]: x for x in v[k]} for k in ("processes", "roles", "papers"))
    who = lambda k, d="": _join([_n(R[g["key"]], lang) if g["key"] in R else g["name"] for g in X[k]["from"]], lang) or d             # noqa: E731
    cites: dict[str, dict] = {}

    def by(at: dict) -> None:
        cites.setdefault(at["unit"], cite(at, lang))
    hit = about(v, q)
    top = [p for s, p in hit if s >= hit[0][0]][:2] if hit else []
    if top:                                             # "交付评审会" stands inside "交付评审": the longer name was meant
        top = sorted(top, key=lambda p: -max((len(n) for n in p["names"] if find.flat(n) in find.flat(q)), default=0))[:1]
    papers = [x for x in v["papers"] if find.mentions(q, x) >= 1 and len(x["name"]) > 1]
    papers.sort(key=lambda x: -len(x["name"]))
    papers = [x for n, x in enumerate(papers) if not any(x["name"] in y["name"] for y in papers[:n])]
    roles = [r for r in v["roles"] if find.mentions(q, r) >= 1 and (r["does"] or r["gives"] or r["duty"])]
    step, bare = None, find.flat(re.sub("|".join(re.escape(n) for p in top for n in p["names"]) or "$^", " ", q, flags=re.I))
    for p in top or v["processes"]:
        for s in p["steps"]:
            if (find.mentions(q, {"names": s["names"], "codes": []}) >= .75 or any(find.flat(c) in bare for n in s["names"] for c in find.core(n)[1:])) and (not top or WHO.search(q) or TEMPLATE.search(q) or WHEN.search(q) or OUT.search(q) or PAPERS.search(q)):
                if step is None or len(s["name"]) > len(step[1]["name"]):
                    step = (p, s)
    if papers and not (top and PAPERS.search(re.sub("|".join(re.escape(n) for x in papers for n in x["names"]), "", q)) and not TEMPLATE.search(q)):
        x = papers[0]                                   # about one paper: who gives it, its template, where it is needed
        lines = [f"「{_n(x, lang)}」{'由' + who(x['key']) + '给' if who(x['key']) else '：书里没有写谁给'}。" if zh else f"{_n(x, lang)}: " + (f"given by {who(x['key'])}." if who(x["key"]) else "the book does not say who gives it.")]
        for m in x["made"][:2]:
            if m["process"] in P and m["step"]:
                s = P[m["process"]]["steps"][m["step"] - 1]
                lines.append(f"它是「{_n(P[m['process']], lang)}」第 {m['step']} 步「{_n(s, lang)}」的产出。" if zh else f"It comes out of step {m['step']} ({_n(s, lang)}) of {_n(P[m['process']], lang)}.")
                by(s["at"])
        used = list(dict.fromkeys(_n(P[u["process"]], lang) for u in x["used"] if u["process"] in P))
        if used:
            lines.append(f"用在：{_join(used, lang)}。" if zh else f"Needed in: {_join(used, lang)}.")
        if x["template"]:
            lines.append(f"模板：{_join(x['template'], lang)}。" if zh else f"Template: {_join(x['template'], lang)}.")
        by(x["at"])
        return {"answer": "\n".join(lines), "cites": list(cites.values()), "sure": True, "what": "paper", "keys": [x["key"]]}
    if step and (WHO.search(q) or TEMPLATE.search(q) or WHEN.search(q) or OUT.search(q) or PAPERS.search(q) or not top):
        p, s = step
        by(s["at"])
        role = _join([_n(R[r["key"]], lang) if r["key"] in R else r["name"] for r in s["role"]], lang)
        lines = [f"「{_n(p, lang)}」第 {s['n']} 步「{_n(s, lang)}」：{role + '负责' if role else '书里没有写谁负责'}。" if zh else f"{_n(p, lang)}, step {s['n']} ({_n(s, lang)}): " + (f"{role} does it." if role else "the book does not say who does it.")]
        for k, a, b in (("in", "需要", "Needs"), ("out", "产出", "Gives")):
            if s[k]:
                lines.append(f"{a}：{_join([_n(X[x['key']], lang) for x in s[k]], lang)}。" if zh else f"{b}: {_join([_n(X[x['key']], lang) for x in s[k]], lang)}.")
        if s["template"]:
            lines.append(f"模板：{_join(s['template'], lang)}。" if zh else f"Template: {_join(s['template'], lang)}.")
        if s["when"]:
            lines.append(f"时限：{s['when']}。" if zh else f"When: {s['when']}.")
        return {"answer": "\n".join(lines), "cites": list(cites.values()), "sure": True, "what": "step", "keys": [p["key"]], "flow": flow_of(p, lang, R)}
    if top:
        p = top[0]
        lines, asked = [], False
        for x in p["at"][:1]:
            by(x)
        if PAPERS.search(q) and not TEMPLATE.search(q):
            asked = True
            need = p["need"]
            if need:
                lines.append(f"「{_n(p, lang)}」要准备 {len(need)} 份资料：" if zh else f"{_n(p, lang)} needs {len(need)} paper{'s' if len(need) != 1 else ''}:")
                for x in need:
                    y = X[x["key"]]
                    w = who(x["key"], "书里没有写谁给" if zh else "the book does not say who gives it")
                    src = next((g for g in y["from"] if g.get("process") in P and g.get("process") != p["key"]), None)
                    more = (f"（「{_n(P[src['process']], lang)}」第 {src['step']} 步出）" if zh else f" (from {_n(P[src['process']], lang)}, step {src['step']})") if src else ""
                    t = (f"，模板：{y['template'][0]}" if zh else f", template: {y['template'][0]}") if y["template"] else ""
                    lines.append(f"- {_n(y, lang)}：{w}{more}{t}" if zh else f"- {_n(y, lang)}: {w}{more}{t}")
                    by(x["at"])
                    if src:
                        by(P[src["process"]]["steps"][src["step"] - 1]["at"])
            made = [(s, x) for s in p["steps"] for x in s["out"]]
            if made:
                lines.append(("过程中还会产出：" if zh else "Made on the way: ") + _join([f"{_n(X[x['key']], lang)}（{_join([_n(R[r['key']], lang) if r['key'] in R else r['name'] for r in s['role']], lang) or '?'}）" if zh else f"{_n(X[x['key']], lang)} ({_join([_n(R[r['key']], lang) if r['key'] in R else r['name'] for r in s['role']], lang) or '?'})" for s, x in made], lang) + ("。" if zh else "."))
                for s, _ in made:
                    by(s["at"])
            if not need and not made:
                lines.append(f"「{_n(p, lang)}」书里没有写要哪些资料。" if zh else f"The book does not say which papers {_n(p, lang)} needs.")
        if TEMPLATE.search(q):
            asked = True
            ts = [(s, t) for s in p["steps"] for t in s["template"]]
            lines += [f"- {t}：第 {s['n']} 步「{_n(s, lang)}」" if zh else f"- {t}: step {s['n']} ({_n(s, lang)})" for s, t in ts] or [f"「{_n(p, lang)}」书里没有写模板。" if zh else f"The book names no template for {_n(p, lang)}."]
            for s, _ in ts:
                by(s["at"])
        if WHEN.search(q) and p["when"]:
            asked = True
            lines.append(f"时限：{p['when']}。" if zh else f"When: {p['when']}.")
            by((p["note"] or p["at"])[0])
        if NEXT.search(q):
            asked = True
            lines.append((f"下一个流程：{_join([_n(P[n], lang) for n in p['next']], lang)}。" if zh else f"Next: {_join([_n(P[n], lang) for n in p['next']], lang)}.") if p["next"] else ("书里没有写下一个流程。" if zh else "The book names no next process."))
        if not asked or re.search(r"步骤|几步|怎么(?:走|做|办)|\bsteps?\b", q, re.I) and not PAPERS.search(q) and not TEMPLATE.search(q) or WHO.search(q) and not PAPERS.search(q):
            if p["goal"]:
                lines.insert(0, f"「{_n(p, lang)}」：{p['goal']}。" if zh else f"{_n(p, lang)}: {p['goal']}.")
            for s in p["steps"]:
                role = _join([_n(R[r["key"]], lang) if r["key"] in R else r["name"] for r in s["role"]], lang)
                lines.append(f"{s['n']}. {_n(s, lang)}" + ((f"（{role}）" if zh else f" ({role})") if role else ""))
                by(s["at"])
            if not p["steps"] and not p["goal"]:
                return None
        return {"answer": "\n".join(lines), "cites": list(cites.values())[:14], "sure": True, "what": "process", "keys": [p["key"]], "flow": flow_of(p, lang, R)}
    if roles:
        r = roles[0]
        by(r["at"])
        lines = [f"{_n(r, lang)}：{r['duty']}。" if zh and r["duty"] else f"{_n(r, lang)}: {r['duty']}." if r["duty"] else f"{_n(r, lang)}：" if zh else f"{_n(r, lang)}:"]
        for d in r["does"][:10]:
            if d["process"] in P and d["step"]:
                s = P[d["process"]]["steps"][d["step"] - 1]
                lines.append(f"- 「{_n(P[d['process']], lang)}」第 {d['step']} 步「{_n(s, lang)}」" if zh else f"- {_n(P[d['process']], lang)}, step {d['step']}: {_n(s, lang)}")
                by(s["at"])
        if r["gives"]:
            lines.append(("给出的资料：" if zh else "Papers it gives: ") + _join([_n(X[k], lang) for k in r["gives"] if k in X][:10], lang) + ("。" if zh else "."))
        if r["ask"]:
            lines.append(("有问题找：" if zh else "Questions go to: ") + _join([_n(R[a["key"]], lang) if a["key"] in R else a["name"] for a in r["ask"]], lang) + ("。" if zh else "."))
        return {"answer": "\n".join(lines), "cites": list(cites.values())[:12], "sure": True, "what": "role", "keys": [r["key"]]}
    return None


NUM = re.compile(r"\d+(?:[.,]\d+)*")


def holds(answer: str, places: list[dict], v: dict) -> bool:
    """Nothing in the answer that the cited places do not hold: no figure, no role, no paper of the book."""
    blob = " ".join(p["text"] for p in places)
    if any(n not in NUM.findall(blob) for n in NUM.findall(re.sub(r"(?m)^\s*\d{1,2}[.、)]\s", "", answer))):
        return False
    f, b = find.flat(answer), find.flat(blob)
    if re.search(r"[\u3400-\u9fff]", answer) and re.search(r"[\u3400-\u9fff]", blob):         # an answer about something the places do not speak of
        said, have = find.content(answer), set(find.tokens(blob))
        if said and sum(w in have for w in said) / len(said) < .5:
            return False
    for x in [*v["roles"], *v["papers"]]:
        if len(x["name"]) > 2 and find.flat(x["name"]) in f and not any(find.flat(n) in b for n in x["names"]):
            return False
    return True


def reply(store: Path, q: str, ask=None, lang: str = "", skip=()) -> dict:
    """{"answer", "cites", "found", "flow"?}. ask(system, prompt, need) is the model, or None."""
    lang, v = lang or lang_of(q), shelf.view(store)
    zh = lang == "zh"
    none = {"answer": "知识里没有找到这个。" if zh else "I do not find this in the knowledge shelf.", "cites": [], "found": False}
    if not v["sources"]:
        return {**none, "answer": "知识里还没有资料。先放一份流程手册。" if zh else "There is nothing in the knowledge shelf yet. Put in a process book first."}
    skip = {part(i) for i in skip or ()}
    words = find.content(q)
    if (got := structured(v, q, lang)) and not any(part(c["id"]) in skip for c in got["cites"][:1]):
        got["cites"] = [c for c in got["cites"] if part(c["id"]) not in skip]
        if not HOW.search(q):                           # "is the permit fine two days late": what the book says about it in other words belongs to the answer
            with shelf.db(store) as con:
                more = [x for x in find.places(con, words, 4) if x["cover"] >= .99 and part(x["id"]) not in skip and x["id"] not in {c["id"] for c in got["cites"]}][:2]
            got["answer"] += "".join(f"\n- {say(x['text'], lang)[:260]}" for x in more)
            got["cites"] += [_place(x, lang) for x in more]
        return {**got, "found": True}
    with shelf.db(store) as con:
        got = [x for x in find.places(con, words, 12) if part(x["id"]) not in skip]
        need = 1 if len(words) < 3 else .6
        good, sure = [x for x in got if x["cover"] >= need], True
        if not good and ask and words:                  # other words for the same thing: the model knows synonyms, the shelf knows the facts
            try:
                more = [str(w) for w in (ask(WORDS, f"Question: {q}\nChapters of the book: {_join([p['name'] for p in v['processes']][:60], 'en')}", "words").get("words") or [])][:12]
            except Exception:
                more = []
            seen = {}
            for w in more:
                for x in find.places(con, find.content(w), 4):
                    if x["cover"] >= 1 and part(x["id"]) not in skip:
                        seen[x["id"]] = x
            good, sure = list(seen.values())[:10], False            # found by other words: only an answer the model proves from them counts
        near = [x for x in got if x["cover"] >= .34][:3]
    if good and ask:
        told = "\n".join(f"K{n} [{x['file']} | {x['loc']}] {say(x['text'], lang)}" for n, x in enumerate(good, 1))
        try:
            a = ask(SYSTEM, f"Question: {q}\n\nPlaces:\n{told}", "answer")
        except Exception:
            a = None
        if isinstance(a, dict):
            text, src = str(a.get("answer") or "").strip(), [good[int(s[1:]) - 1] for s in a.get("src") or [] if re.fullmatch(r"K\d+", str(s)) and 0 < int(s[1:]) <= len(good)]
            if not text:
                return {**none, "near": [_place(x, lang) for x in near]}
            if src and holds(text, src, v):
                return {"answer": text, "cites": [_place(x, lang) for x in src], "found": True, "what": "text"}
    direct = good[:4] if sure else []
    if direct:
        return {"answer": ("书里是这样写的：" if zh else "This is what the book says:") + "\n" + "\n".join(f"- {say(x['text'], lang)[:260]}" for x in direct), "cites": [_place(x, lang) for x in direct], "found": True, "what": "text"}
    return {**none, "near": [_place(x, lang) for x in near]}


def _place(x: dict, lang: str) -> dict:
    return {"id": x["id"], "file": x["file"], "loc": loc(x["loc"], lang), "quote": say(x["text"], lang), "open": link(x["id"])}
