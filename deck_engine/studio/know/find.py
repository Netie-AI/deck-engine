"""Search in the shelf: names first (processes, roles, papers, by any of their names, a short code, English initials or pinyin
initials), then the places in the text. No model and no index outside the shelf's own file."""
from __future__ import annotations

import re
import unicodedata

WORD = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*|[\u3400-\u9fff]+")
STOP = set("the a an of to for and or in on at is are was be do does did i we you it my our me what which who whom whose how when where why need needs with by from as this that there have has can should must please give gives given tell show"
           " about into over per not no yes any all some if so".split())
# words that carry no matter in a question: they are asked with, not about
ASK = re.compile(r"请问|请|麻烦|帮我|告诉我|我们|我|你|的时候|时候|应该|需要|要准备|准备|需不需要|有没有|是不是|能不能|可以|怎么走|怎么做|怎么办|怎么|如何|什么|哪些|哪个|哪几个|哪里|哪|谁给|谁来|谁|几个|几步|多少|多久|吗|呢|吧|啊|了|的|是|要|在|和|与|及|给|来|去|做|有|到|用|把|被|让|由|按|个|这|那|里|上|下|一下|一个|资料|文件|步骤|流程")
# plain words of everyday project work, Chinese and English: a question in one language finds a book in the other
PAIRS = """交付 delivery|评审 review|勘察 survey|工勘 survey|现场 site|采购 purchase procurement buy|备件 spare parts part|安装 installation install|验收 acceptance accept|移交 handover|抢修 repair emergency|故障 fault breakdown failure|保养 maintenance
维护 maintenance|变更 change|合同 contract|报价 quotation quote|发票 invoice|回款 payment|付款 payment|风险 risk|问题 issue problem|质检 quality|质量 quality|检查 check inspection|记录 record|清单 list|报告 report|模板 template|培训 training
计划 plan|进度 schedule progress|预算 budget|成本 cost|客户 customer client|供应商 supplier vendor|项目 project|经理 manager|工程师 engineer|主管 supervisor officer|队长 lead|专员 specialist|财务 finance|安全 safety|许可 permit|测试 test|上线 launch
立项 kickoff initiation|启动 kickoff start|关闭 closure close|结项 closure|会议 meeting|纪要 minutes|签字 sign signature|审批 approval approve|申请 request application|出厂 factory|到货 arrival delivery|投诉 complaint|运维 operations|升级 escalation upgrade|方案 solution proposal|设计 design|需求 requirement|仓库 warehouse|发货 shipping dispatch|人员 people staff|招聘 hiring|报销 expense|资产 asset|结论 conclusion result|遗留 open"""
EN_ZH: dict[str, list[str]] = {}
ZH_EN: dict[str, list[str]] = {}
for _p in re.split(r"[|\n]", PAIRS):
    _z, *_e = _p.split()
    ZH_EN.setdefault(_z, []).extend(_e)
    for _w in _e:
        EN_ZH.setdefault(_w, []).append(_z)
# the first characters of each letter in GB2312, whose common 3,755 characters stand in pinyin order
_GB = [(0xB0A1, "a"), (0xB0C5, "b"), (0xB2C1, "c"), (0xB4EE, "d"), (0xB6EA, "e"), (0xB7A2, "f"), (0xB8C1, "g"), (0xB9FE, "h"), (0xBBF7, "j"), (0xBFA6, "k"), (0xC0AC, "l"), (0xC2E8, "m"), (0xC4C3, "n"),
       (0xC5B6, "o"), (0xC5BE, "p"), (0xC6DA, "q"), (0xC8BB, "r"), (0xC8F6, "s"), (0xCBFA, "t"), (0xCDDA, "w"), (0xCEF4, "x"), (0xD1B9, "y"), (0xD4D1, "z"), (0xD7FA, "")]


def stem(w: str) -> str:
    w = w.lower()
    return w[:-3] + "y" if len(w) > 4 and w.endswith("ies") else w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def tokens(text: str) -> list[str]:
    """English words without a plural s, codes whole and joined, Chinese in pairs of characters (one character alone stays)."""
    out = []
    for w in WORD.findall(unicodedata.normalize("NFKC", text or "")):
        if "\u3400" <= w[0] <= "\u9fff":
            out += [w[i:i + 2] for i in range(len(w) - 1)] or [w]
        else:
            bits = re.split(r"[-_.]", w.lower())
            out += [stem(b) for b in bits if b]
            if len(bits) > 1:
                out.append("".join(bits))
    return out


def initials(name: str) -> str:
    """交付评审 -> jfps. A character outside the common 3,755 has none and is left out."""
    out = ""
    for c in name:
        if "\u3400" <= c <= "\u9fff":
            try:
                b = c.encode("gb2312")
            except UnicodeEncodeError:
                continue
            v = b[0] << 8 | b[1]
            out += next((x for a, x in reversed(_GB) if v >= a), "")
        elif c.isascii() and c.isalnum():
            out += c.lower()
    return out


def acronym(name: str) -> str:
    w = [x for x in re.findall(r"[A-Za-z]+", name) if x.lower() not in STOP]
    return "".join(x[0] for x in w).lower() if len(w) > 1 else ""


def flat(t: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", t or "")).lower()


def match(q: str, x: dict) -> float:
    """How well a typed word names this thing (a process, a role, a paper): 0 to 1. x["names"], x["codes"]."""
    f = flat(q)
    if not f:
        return 0
    best = 0.0
    for n in x["names"]:
        a = flat(n)
        if not a:
            continue
        if a == f:
            return 1
        if a.startswith(f):
            best = max(best, .92 - .2 * (1 - len(f) / len(a)))
        elif f in a and (len(f) > 1 or not f.isascii()):
            best = max(best, .8 - .2 * (1 - len(f) / len(a)))
    if f in {flat(c) for c in x["codes"]}:
        return .98
    if f.isascii() and f.isalnum() and 2 <= len(f) <= 12:
        for n in x["names"]:
            if re.search(r"[\u3400-\u9fff]", n) and initials(n).startswith(f) or (a := acronym(n)) and a == f:
                best = max(best, .85 if len(f) >= 2 else .5)
    if best < .6:                               # words in any order: "review delivery", "评审 交付"
        want = set(tokens(q))
        for n in x["names"]:
            have = set(tokens(n))
            if want and want <= have:
                best = max(best, .7)
    return best


def mentions(text: str, x: dict) -> float:
    """Does a sentence speak of this thing? 1 for its full name, less for all of its words in another order or language."""
    f, best = flat(text), 0.0
    for n in x["names"]:
        a = flat(n)
        if len(a) < 2:
            continue
        if a in f if not a.isascii() else re.search(rf"\b{re.escape(n.lower())}s?\b", text.lower()):
            best = max(best, 1.0 if len(a) > 2 else .8)
    for c in x["codes"]:
        if len(c) >= 2 and re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", text):
            best = max(best, .9)
    if best < .6:
        have = set(tokens(text))
        more = have | {t for w in have for z in EN_ZH.get(w, []) for t in tokens(z)} | {stem(e) for w in have for e in ZH_EN.get(w, [])}
        for n in x["names"]:
            need = [t for t in tokens(n) if t not in STOP]
            if "\u3400" <= n[:1] <= "\u9fff":           # 交付评审: its words are 交付 and 评审, the pair 付评 is none
                z = re.sub(r"[^\u3400-\u9fff]", "", n)
                if len(z) % 2 == 0:
                    need = [z[i:i + 2] for i in range(0, len(z), 2)]
            if len(need) >= 2 and all(t in more for t in need):
                best = max(best, .75)
    return best


def core(name: str) -> list[str]:
    """办吊装许可 -> 吊装许可: people name a step without its verb, in papers and in questions."""
    t = re.sub(r"^(?:做|开|写|办|收齐|收|列|排|跟踪|评估|更换|接|约|量|提交|准备|组织|召开|完成)(?=.{3,})", "", name)
    return [name, t] if t != name else [name]


def content(q: str) -> list[str]:
    """What a question is about: its words without the asking words."""
    t = ASK.sub(" ", q)
    return list(dict.fromkeys(w for w in tokens(t) if w not in STOP and (len(w) > 1 or not w.isascii())))


def wider(words: list[str]) -> list[list[str]]:
    """Each word with the same word in the other language: a place that has one of them has the word."""
    return [[w, *dict.fromkeys([*(t for z in EN_ZH.get(w, []) for t in tokens(z)), *(stem(e) for e in ZH_EN.get(w, []))])] for w in words]


def places(con, words: list[str], limit: int = 20, live: bool = True) -> list[dict]:
    """Units that hold these words, the best first. "cover" is the share of the words found, "score" bm25."""
    groups = wider(words)
    if not groups:
        return []
    ask = " OR ".join('"' + w.replace('"', "") + '"' for g in groups for w in g)
    rows = con.execute(f"""SELECT u.id, u.quote, u.name, u.loc, u.file, w.toks, w.score FROM (SELECT rowid r, toks, bm25(words) score FROM words WHERE words MATCH ? ORDER BY rank LIMIT 400) w
        JOIN units u ON u.rowid = w.r JOIN docs d ON d.id = u.file JOIN sources s ON s.id = d.source {'WHERE s.live = 1' if live else ''}""", (ask,)).fetchall()
    out = []
    for r in rows:
        have = set(r["toks"].split())
        hit = sum(any(w in have for w in g) for g in groups)
        out.append({"id": r["id"], "text": r["quote"], "file": r["name"], "loc": r["loc"], "doc": r["file"], "cover": hit / len(groups), "score": -r["score"]})
    out.sort(key=lambda x: (-x["cover"], -x["score"]))
    seen, keep = set(), []
    for x in out:                               # the same sentence in the book and in the Word file is one hit
        k = flat(x["text"])[:200]
        if k not in seen:
            seen.add(k)
            keep.append(x)
    return keep[:limit]


def search(con, v: dict, q: str, limit: int = 20) -> dict:
    """What the box of the page shows while somebody types."""
    q = q.strip()[:200]
    out = {"q": q, "processes": [], "roles": [], "papers": [], "steps": [], "places": []}
    if not q:
        return out
    for kind, most in (("processes", 8), ("roles", 6), ("papers", 8)):
        got = sorted(((max(match(q, x), mentions(q, x) if len(flat(q)) > 3 else 0), x) for x in v[kind]), key=lambda s: -s[0])
        out[kind] = [{"key": x["key"], "name": x["name"], "say": x.get("say") or "", "score": round(s, 3)} for s, x in got if s >= .5][:most]
    for p in v["processes"]:
        for s in p["steps"]:
            if (m := match(q, {"names": s["names"], "codes": []})) >= .5:
                out["steps"].append({"key": p["key"], "process": p["name"], "n": s["n"], "name": s["name"], "score": round(m, 3)})
    out["steps"] = sorted(out["steps"], key=lambda s: -s["score"])[:6]
    words = content(q) or tokens(q)
    out["places"] = [x for x in places(con, words, limit) if x["cover"] >= .5 or len(words) == 1]
    if not out["places"] and len(flat(q)) == 1:
        out["places"] = [{"id": r["id"], "text": r["quote"], "file": r["name"], "loc": r["loc"], "doc": r["file"], "cover": 1, "score": 0} for r in con.execute(
            "SELECT u.* FROM units u JOIN docs d ON d.id=u.file JOIN sources s ON s.id=d.source WHERE s.live=1 AND u.quote LIKE ? LIMIT ?", (f"%{q}%", limit))]
    return out
