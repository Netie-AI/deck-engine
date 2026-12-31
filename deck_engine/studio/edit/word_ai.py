"""A wish in words about selected text or the whole document (docs/EDITORS.md, "Word").

The model answers with new wording per paragraph, a table, or text to add. Nothing is written here: the answer becomes steps that the person
sees first. A figure that is not in the words it came from is a fault of the answer, so that line cannot be used; one that went missing or
changed its place is pointed out and not ticked."""
from __future__ import annotations

import re
from pathlib import Path

from .. import trace
from . import EditError
from . import word_flat as F

BATCH, PARAS = 3500, 30
SYSTEM = """You edit a Word document for a busy manager. You get a WISH and numbered LINES (each one is a paragraph or a selected part of one).
Do what the wish says and nothing more. Keep the meaning, the names and the language of the lines unless the wish asks for another one.
Figures: every number, date and amount in your text must be one that stands in the lines; never work out, round or invent one. Never write a number word for another number.
Marks such as [[1]] stand for pictures, notes or tabs: leave them where they belong. No markdown, no quotation marks around the answer. Use plain punctuation, no long dashes.
Answer with ONE JSON object, one of:
{"lines": {"1": "new text", "3": "new text"}}   new wording; leave out lines that stay as they are, one line in gives one line out
{"rows": [["head", "head"], ["cell", "cell"]]}  when the wish asks for a table; the first row is the head
{"add": ["paragraph", "paragraph"]}             when the wish asks to continue or to add text after the lines
{"ask": "one short question", "choices": ["..", ".."]}   only when the wish can mean two really different things"""
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
WORDS = {w: i + 2 for i, w in enumerate("two three four five six seven eight nine ten eleven twelve".split())} | {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split())}
ZH = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
COUNTED = re.compile(r"([二三四五六七八九十百千两]+)(?=[个項项次人天日月年台套家名倍成期周季位条份批点万亿章])")
NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)(?:\s?(k|K|m|M|mn|bn|b|B|million|billion|thousand)(?![A-Za-z])|\s?(万亿|万|亿|千))?")


def zh_value(s: str) -> int:
    total, n = 0, 0
    for c in s:
        u = {"十": 10, "百": 100, "千": 1000}.get(c)
        if u:
            total, n = total + (n or 1) * u, 0
        else:
            n = ZH.get(c, 0)
    return total + n


def figures(text: str) -> list[tuple[str, float, float]]:
    """Every number written in digits, dates too: as written, its bare value, its value with 万, k and so on."""
    out = []
    for m in NUM.finditer(text):
        try:
            v = float(m[1].replace(",", ""))
        except ValueError:
            continue
        out.append((m[0].strip(), v, round(v * (1e12 if m[3] == "万亿" else trace.SCALE.get(m[2] or m[3] or "", 1)), 6)))
    return out


def pool(text: str) -> set[float]:
    out = {x for _, a, b in figures(text) for x in (a, b)}
    out |= {float(zh_value(m)) for m in re.findall(r"[零一二三四五六七八九十百千两〇]+", text)}
    low = text.lower()
    out |= {float(v) for w, v in WORDS.items() if re.search(rf"\b{w}\b", low)} | {float(v) for w, v in MONTHS.items() if re.search(rf"\b{w}[a-z]*\b", low)}
    return out


def judge(was: str, now: str) -> tuple[str | None, str | None]:
    """(why it cannot be used, what to look at)."""
    have = pool(was)
    new = [s for s, a, b in figures(now) if b not in have] + [m for m in COUNTED.findall(now) if float(zh_value(m)) not in have and m not in was]
    new += [w for w, v in WORDS.items() if v > 1 and re.search(rf"\b{w}\b", now.lower()) and float(v) not in have]
    if new:
        n = "、".join(dict.fromkeys(new))
        return f"数字变了：原文没有 {n}，这一处不能用 | A figure changed: {n} is not in the original, so this cannot be used", None
    after = pool(now)
    gone = [s for s, a, b in figures(was) if b not in after and a not in after]
    if gone:
        n = "、".join(dict.fromkeys(gone))
        return None, f"少了数字：{n} | These figures are gone: {n}"
    seq = [b for _, _, b in figures(trace.DATES.sub(" ", was))]             # another language has another order inside a date
    back = [b for _, _, b in figures(now)]
    if [x for x in dict.fromkeys(seq) if x in back] != [x for x in dict.fromkeys(back) if x in seq]:
        return None, "数字的先后变了，请看一眼 | The figures stand in another order: have a look"
    return None, None


class Marks:
    """Things in a line that are not letters go to the model as [[1]] and come back to their place."""

    def __init__(self):
        self.ch: list[str] = []

    def out(self, s: str) -> str:
        def one(m):
            self.ch.append(m[0])
            return f"[[{len(self.ch)}]]"
        return re.sub("[\ufffc\t\n\f]", one, s)

    def back(self, s: str) -> str:
        s = re.sub(r"\[\[(\d+)\]\]", lambda m: self.ch[int(m[1]) - 1] if 0 < int(m[1]) <= len(self.ch) else "", s)
        return re.sub(r"[\r\n]+(?![\ufffc\t\f])", lambda m: m[0] if "\n" in self.ch else " ", s).strip(" ") if s else s


def _ask(prompt: str) -> dict:
    from ..cases import ai
    from .. import kb_fill
    ok, _ = ai.ready()
    if not ok:
        raise EditError("还没有连上 AI。到首页贴上你的钥匙就能用，其他编辑功能不受影响 | The AI is not connected yet. Paste your key on the home page; everything else here works without it")
    try:
        return kb_fill.ask(SYSTEM, prompt, 8000)
    except RuntimeError:
        raise EditError("AI 这次没有给出能用的答案，请再试一次，或换个说法 | The AI gave no usable answer. Try again or say it in other words") from None


def say(path: Path, x: dict, ask=None) -> dict:
    """x: wish, and a, b (a selection as [paragraph, place]) or from (the whole document, one part after the other)."""
    wish = str(x.get("wish") or "").strip()[:1000]
    if not wish:
        raise EditError("先说想怎么改 | Say what should change first")
    with F.Doc(path) as d:
        ps = F.paragraphs(d.body)
        texts = [F.text_of(p) for p in ps]
        contents = _contents(d.body, ps) if "from" in x else set()
        cell = [any(a.tag == F.TC for a in p.iterancestors()) for p in ps]
    nxt, parts = None, []
    if "from" in x:
        size, i = 0, max(0, int(x["from"]))
        while i < len(ps) and (size < BATCH and len(parts) < PARAS):
            t = texts[i]
            if i not in contents and re.search(r"[^\W\d_]", t):
                parts.append((i, 0, len(t)))
                size += len(t)
            i += 1
        nxt = i if i < len(ps) else None
        if not parts:
            return {"changes": [], "next": nxt}
    else:
        (i, a), (j, b) = x["a"], x["b"]
        if not (0 <= i <= j < len(ps)):
            raise EditError("选中的文字已经不在了，请重新选 | The selected words are gone: select them again")
        for k in range(i, j + 1):
            t = texts[k]
            s, e = F.points(t, a) if k == i else 0, F.points(t, b) if k == j else len(t)
            if t[s:e].strip():
                parts.append((k, s, e))
        if not parts:
            raise EditError("先选中几个字 | Select a few words first")
        if sum(e - s for _, s, e in parts) > 12000:
            raise EditError("选得太多，请选「全文」，会一段一段来 | That is a lot of text: choose the whole document, it goes part by part")
    marks = [Marks() for _ in parts]
    lines = "\n".join(f"{n + 1}. {'(table cell) ' if cell[k] else ''}{m.out(texts[k][s:e])}" for n, ((k, s, e), m) in enumerate(zip(parts, marks)))
    got = (ask or _ask)(f"WISH: {wish}\n\nLINES:\n{lines}" + ("\n\nThis is one part of a longer document: answer only with \"lines\"." if "from" in x else ""))
    source = "\n".join(texts[k][s:e] for k, s, e in parts)
    if got.get("ask"):
        return {"ask": str(got["ask"])[:300], "choices": [str(c)[:80] for c in got.get("choices") or []][:4]}
    if "from" not in x and isinstance(got.get("rows"), list) and got["rows"]:
        rows = [[re.sub(r"\[\[\d+\]\]", "", str(c if c is not None else "")) for c in (r if isinstance(r, list) else [r])] for r in got["rows"][:200]]
        flat = "\n".join(" ".join(r) for r in rows)
        bad, note = judge(source, flat)
        if bad:
            return {"changes": [], "steps": None, "show": {"rows": rows}, "bad": bad}
        k0, s0, _ = parts[0]
        k1, _, e1 = parts[-1]
        whole = s0 == 0 and e1 == len(texts[k1]) and not any(m.ch.count(F.OBJ) for m in marks) and not cell[k0] and not cell[k1] and not note
        cells = [[{"t": c, "b": n == 0} for c in r] for n, r in enumerate(rows)]
        steps = [{"do": "del", "a": [k0, 0], "b": [k1, _u16(texts[k1])]}, {"do": "newtable", "p": k0, "cells": cells}] if whole else [{"do": "newtable", "p": k1, "cells": cells}]
        return {"changes": [], "steps": steps, "show": {"rows": rows}, "bad": note, "keeps": not whole}
    if "from" not in x and isinstance(got.get("add"), list) and got["add"]:
        new = [re.sub(r"\[\[\d+\]\]", "", F.clean(t)).strip() for t in got["add"][:20] if str(t).strip()]
        bad, _ = judge("\n".join(texts), "\n".join(new))
        if bad:
            return {"changes": [], "steps": None, "show": {"text": "\n".join(new)}, "bad": bad}
        k = parts[-1][0]
        return {"changes": [], "steps": [{"do": "paste", "at": [k, _u16(texts[k])], "blocks": [{"runs": [{"t": ""}]}, *({"runs": [{"t": t}]} for t in new)]}], "show": {"text": "\n".join(new)}, "bad": None}
    out, said = [], got.get("lines") if isinstance(got.get("lines"), dict) else {}
    for n, ((k, s, e), m) in enumerate(zip(parts, marks)):
        now, was = said.get(str(n + 1)), texts[k][s:e]
        if not isinstance(now, str) or not now.strip():
            continue
        lead = was[:len(was) - len(was.lstrip(" \u3000"))]
        now = lead + m.back(re.sub(r"^\(table cell\) ", "", now)).lstrip(" \u3000")
        if now == was:
            continue
        bad, note = judge(was, now)
        clean = lambda v: re.sub("[\ufffc\t\n\f]+", " ", v).strip()                          # noqa: E731
        out.append({"p": k, "was": clean(was)[:600], "now": clean(now)[:900], "bad": bad, "note": note, "step": {"do": "retext", "p": k, "a": _u16(texts[k][:s]), "b": _u16(texts[k][:e]), "was": was, "now": now}})
    return {"changes": out, "next": nxt}


def _u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _contents(body, ps) -> set[int]:
    """The paragraphs of a contents table: Word writes them itself, they are not for rewording."""
    at, stack, out = {id(p): i for i, p in enumerate(ps)}, [], set()
    for e in body.iter(F.P, F.FCHAR, F.INSTR):
        if e.tag == F.P and id(e) in at:
            cur = at[id(e)]
            if any("TOC" in s for s in stack):
                out.add(cur)
        elif e.tag == F.FCHAR:
            k = e.get(F.q("w:fldCharType"))
            if k == "begin":
                stack.append("")
            elif k == "end" and stack:
                stack.pop()
        elif e.tag == F.INSTR and stack:
            stack[-1] += e.text or ""
            if "TOC" in stack[-1].split():
                out.add(cur)
    return out
