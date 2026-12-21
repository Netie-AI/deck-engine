"""A model writes the pages the rules cannot: it reads the papers as a reviewer would, says what does not fit, asks for what is missing
and drafts the rest. What it may not do is decided here, not by the prompt.

1. review   what contradicts, what is claimed but not in the configuration, what a reviewer would stop at -> findings; and questions
2. compose  pages of one chapter at a time from numbered lines of the papers
3. prove    every figure and every product code on a page must stand in the lines it cites. What cannot be shown is taken off and listed.
            A line of the model's own (a proposal for an owner, a step, a mitigation) is allowed only as a draft: it says so on the slide,
            and it may hold no figure and no date that the papers do not have.

The same code serves any deck type: a page of a kind only has to say in `tell` what it is for.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import papers as P

ICONS = "target clock shield calendar flag alert check-circle server network gear laptop gauge money layers trend-up user users book chat search database cloud truck wrench star lightbulb graduation medal trophy team document handshake map-pin milestone briefcase clipboard brain rocket presentation".split()
MOST = 46000
DRAFT = "建议稿"
RULES = 4                   # raise when the prompts or the page checks change: written pages are then asked again


class Book:
    """The papers as numbered lines a model can point at: A12 is line 12 of paper A."""

    ban: tuple = ()                         # words the person wants to keep off the deck

    def __init__(self, papers: list[dict], most: int = MOST):
        self.rows: dict[str, dict] = {}
        self.names: dict[str, str] = {}
        parts, left = [], most
        use = [p for p in papers if p["role"] not in ("deck", "photo") and p["rows"]]
        size = [len({" ".join(r["cells"]) for r in p["rows"]}) * 13 + sum(map(len, {" ".join(r["cells"])[:700] for r in p["rows"]})) for p in use]
        rooms: dict[int, int] = {}
        for i, n in enumerate(sorted(range(len(use)), key=lambda n: size[n])):         # short papers whole; what they leave goes to the long ones
            rooms[n] = max(3000, left // (len(use) - i))
            left -= min(size[n], rooms[n])
        for n, p in enumerate(use):
            a = chr(65 + n) if n < 26 else f"Z{n}"
            self.names[a] = p["name"]
            room = rooms[n]
            out, used = [], 0
            told: set[str] = set()              # a workbook repeats itself (an overview, then the same lines week by week): said once
            for i, r in enumerate(p["rows"], 1):
                t = " | ".join(P._clean(c) for c in r["cells"] if c)
                self.rows[f"{a}{i}"] = {"text": " ".join(r["cells"]), "loc": r["loc"], "paper": p["name"]}
                t = t if len(t) < 700 else t[:700] + "…"
                if len(t) > 24 and t in told:
                    continue
                told.add(t)
                if used + len(t) < room:
                    at = place(r["loc"])
                    spare = p.get("end") and (m := re.match(r"第(\d+)页", at)) and int(m[1]) > p["end"]
                    out.append(f"{a}{i} [{at}{'，备份页' if spare else ''}] {t}")
                    used += len(t) + 12
            parts.append(f"### {a} = {p['name']}\n" + "\n".join(out))
        self.text = "\n\n".join(parts)
        self.all = " ".join(r["text"] for r in self.rows.values())
        # "950 training camp", "the 850 project": a number people use as a name. It stands before a word in line after line, never before a unit
        hits: dict[str, list[bool]] = {}
        for t in {r["text"] for r in self.rows.values()}:
            for m in re.finditer(r"(?<![\d.,:/-])(\d{3,4})(?![\d.,:/%-]) ?(.?)", t):
                hits.setdefault(m[1], []).append(bool(re.match(r"[A-Za-z\u4e00-\u9fff]", m[2])) and not re.match(r"[条台个分元人次项张柜万亿年月日天页份门套块级kKmMGTUW]", m[2]))
        self.called = {x for x, v in hits.items() if len(v) >= 6 and sum(v) >= .6 * len(v)}

    def where(self, ids: list[str]) -> str:
        by: dict[str, list[str]] = {}
        for i in ids:
            r = self.rows.get(i)
            if r:
                x = by.setdefault(Path(r["paper"]).stem, [])
                if place(r["loc"]) not in x:
                    x.append(place(r["loc"]))
        return "；".join(f"{n}（{'、'.join(v[:4])}）" for n, v in by.items())


def place(loc: str) -> str:
    loc = str(loc).replace(P.SCAN, "")
    m = re.search(r"(?:slide|page|第)\s*(\d+)", loc)
    if m and re.search(r"slide|page|页", loc):
        return f"第{m[1]}页"
    for rx, say in ((r"^table (\d+) row (\d+)$", r"表 \1"), (r"^paragraph (\d+)$", r"第 \1 段"), (r"^(.+) row (\d+)$", r"\1 第 \2 行")):
        if re.match(rx, loc):
            return re.sub(rx, say, loc)
    return loc


CODE = re.compile(r"[A-Za-z]{1,6}-?\d{3,}[A-Za-z0-9]*")


def _figs(s: str) -> set[str]:
    return {m[0].replace(",", "").lstrip("0") or "0" for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", str(s))}


def _codes(s: str) -> set[str]:
    return {re.sub(r"[- ]", "", m[0]).upper() for m in CODE.finditer(str(s))}


def proved(text: str, src: list[str], book: Book, pool: str = "", draft: bool = False) -> str:
    """"" when every figure and code of the text stands in its lines, else what does not."""
    text = re.sub(r"第\s*\d+(?:\s*(?:页|[、到至,，-])\s*第?\s*\d+)*\s*页", "", str(text))         # a page number points, it claims nothing
    held = " ".join(book.rows[i]["text"] for i in src if i in book.rows) + " " + pool + (" " + book.all if draft else "")
    f = {x for x in _figs(CODE.sub(" ", text)) if not (x.isdigit() and int(x) <= 12)} - _figs(held) - book.called
    flat = re.sub(r"[- ]", "", held + " " + book.all).upper()         # a product code may come from any line of the papers; a figure only from its own
    c = {x for x in _codes(text) if x not in flat} | {f"不写「{w}」" for w in book.ban if w and w.lower() in text.lower()}
    return "、".join(sorted(f | c))


# ------------------------------------------------------------------ the two jobs

REVIEW = """You are the most careful reviewer on the board, and you read the papers of one project before a {zh}. You get numbered lines (A12 = line 12 of paper A).
Find what would stop the review: two lines that contradict, a product named in the scope but absent from the configuration, a service term that differs between lines, a part of another version left behind, a model number that differs by one digit, optics and cables that do not match, a boundary nobody owns, a date that cannot hold.
Only what the lines show. Quote line numbers. Do not guess reasons.
Then ask what the papers do not say and the deck needs: at most 8 questions, the ones that change the deck most first, each with who can answer and 2 to 4 likely answers to pick from.
Write in {lang}, short. JSON only:
{{"findings": [{{"text": "", "src": ["A12", "A40"], "level": "high|mid", "fix": ""}}], "asks": [{{"ask": "", "why": "", "who": "", "options": [""]}}]}}"""

COMPOSE = """You write pages of a {zh}. Readers are senior and short of time: each page makes one point, the title says it as a sentence with the key part in ==marks==, and the page proves it.
Dense, not crowded: fill the page with real content (6 to 10 table rows, or 3 to 6 cards with 2 to 4 points each, or a table beside a chart). No filler, no praise, no explanation of what the page is.
You get numbered lines of the papers, the facts found, findings of a review, answers of the person, and pictures with ids.
Rules:
- Every figure, date and product code must stand in the lines you cite in "src". Never work out a figure yourself.
- What the papers do not say but the page needs, you may propose as a draft: "draft": true. A draft holds no new figure or date; where one is needed write 待定. Prefer 待定 with a proposed owner role over leaving a page empty.
- Say it as the papers say it. Keep names and product codes as they are written. Point out contradictions, do not hide them.
- Write in {lang}.
Blocks ("b"): each may have "col" 0 or 1 (two columns) and "w" (weight of its column, default 1).
 kpis   {{"b":"kpis","items":[{{"icon","label","value","unit","foot","src":[]}}]}}  3 to 5 real figures
 cards  {{"b":"cards","cols":3,"items":[{{"icon","title","value","unit","label","points":[""],"src":[],"draft":false}}]}}
 table  {{"b":"table","title":"","cols":["",""],"widths":[1,2],"rows":[{{"c":["",""],"src":[],"draft":false}}]}}  put the status or level in a short column
 steps  {{"b":"steps","items":[{{"when":"","title":"","src":[],"draft":false}}]}}  4 to 7 on a time line
 layers {{"b":"layers","bands":[{{"label":"","groups":[{{"title":"","chips":[""]}}],"src":[]}}]}}  who owns what, or a stack
 chart  {{"b":"chart","kind":"column|hbar|line|donut|radar","title":"","unit":"","categories":[""],"values":[0],"src":[]}}
 bullets{{"b":"bullets","title":"","items":[""],"src":[]}}   note {{"b":"note","label":"","text":"","src":[]}}   picture {{"b":"picture","asset":"id"}}
Icons: {icons}
A picture that one of your pages replaces (you drew the same thing better, or it is out of date) goes in "skip"; every other one is shown on a page of its own.
For those give a title in "pictures": what the reader should see in it, one sentence, with "src".
JSON only: {{"pages": [{{"id": "", "title": "", "blocks": []}}], "pictures": [{{"id": "picture id", "title": "", "src": []}}], "skip": ["picture id"]}}"""


def _lang(s: str) -> str:
    return "Chinese (product codes and names as they are)" if s == "zh" else "English"


def _facts(k: dict, s: dict) -> str:
    names = {f["id"]: f["zh"] for f in k["fields"]}
    return "\n".join(f"- {names.get(i, i)}: {g['show']}" for i, g in s["fields"].items())


def review(k: dict, s: dict, book: Book, ask, lang: str = "zh") -> dict:
    got = ask(REVIEW.format(zh=k["zh"], lang=_lang(lang)) + (f"\nFor this deck: {k['review']}" if k.get("review") else ""), f"Facts found:\n{_facts(k, s)}\n\nPapers:\n{book.text}", "findings")
    out, dropped = [], []
    for f in got.get("findings") or []:
        src = [x for x in f.get("src") or [] if x in book.rows]
        bad = proved(f.get("text") or "", src, book) if src else "没有出处"
        if bad:
            dropped.append({"page": "review", "text": str(f.get("text") or "")[:120], "why": f"资料里没有：{bad}"})
        elif f.get("text"):
            out.append({"text": str(f["text"])[:200], "src": src, "level": "high" if f.get("level") == "high" else "mid", "fix": str(f.get("fix") or "")[:120], "where": book.where(src)})
    asks = [{"ask": str(q["ask"])[:140], "why": str(q.get("why") or "")[:140], "who": str(q.get("who") or "")[:40], "options": [str(o)[:60] for o in (q.get("options") or [])[:4]]} for q in got.get("asks") or [] if q.get("ask")][:8]
    return {"findings": out, "asks": asks, "dropped": dropped}


def compose(k: dict, s: dict, book: Book, notes: dict, ask, assets: list[dict] = (), answers: dict | None = None, lang: str = "zh", example: str = "", log=lambda x: None) -> dict:
    """{"pages": {id: page}, "dropped": [what was taken off and why]}"""
    pages = [p for p in k["pages"] if p["id"] != "cover" and p.get("tell")]
    groups: list[list[dict]] = []
    for p in pages:                         # a chapter at a time; a long one in two, a short one with the next
        if groups and len(groups[-1]) < 8 and (groups[-1][-1]["section"] == p["section"] or len(groups[-1]) < 4):
            groups[-1].append(p)
        else:
            groups.append([p])
    out, dropped, skip, heads = {}, list(notes.get("dropped") or []), [], {}
    pool = _facts(k, s) + " " + json.dumps(answers or {}, ensure_ascii=False)
    pics = "\n".join(f"- {a['id']} ({a['kind']}): {a['title'] or a.get('head')}; {exhibit_words(a)}" for a in assets if a["kind"] not in ("lost",) and not a.get("table"))
    how = COMPOSE.format(zh=k["zh"], lang=_lang(lang), icons=" ".join(ICONS)) + (f"\nFor this deck: {k['rules']}" if k.get("rules") else "") + (f"\nNever write: {', '.join(book.ban)}." if book.ban else "")
    learn = f"\n\nThe best finished example here, its pages in order. Learn what a good one shows and how it says it; nothing of its content belongs in this deck:\n{example}" if example else ""
    tail = (f"Facts:\n{_facts(k, s)}\n\nFindings of the review:\n" + "\n".join(f"- [{f['level']}] {f['text']} ({', '.join(f['src'])}) -> {f['fix']}" for f in notes["findings"])
            + "\n\nAnswers of the person:\n" + ("\n".join(f"- {q}: {a}" for q, a in (answers or {}).items()) or "none yet") + f"\n\nPictures:\n{pics or 'none'}{learn}\n\nPapers:\n{book.text}")
    for n, g in enumerate(groups):
        log(f"写第 {n + 1}/{len(groups)} 部分：{g[0]['section']}")
        want = "\n".join(f"- {p['id']} ({p['zh']}, {p['section']}): {p['tell']}" for p in g)
        prompt = f"Pages to write, in this order:\n{want}\n\n{tail}"
        ids = {p["id"] for p in g}
        got = ask(how, prompt, "pages")
        skip += [x for x in got.get("skip") or [] if isinstance(x, str)]
        for x in got.get("pictures") or []:
            src = [i for i in x.get("src") or [] if i in book.rows]
            if x.get("title") and not proved(str(x["title"]), src, book, pool):
                heads[str(x.get("id"))] = str(x["title"])
        for pg in got.get("pages") or []:
            if pg.get("id") in ids and pg.get("title") and pg.get("blocks"):
                x = check(pg, book, pool, dropped, {a["id"] for a in assets})
                if x["blocks"]:
                    out[pg["id"]] = x
    thin = {i: n for i, n in ((i, _empty(pg)) for i, pg in out.items()) if n > 260}
    if thin:                                # a page that would stand a third empty gets one more turn
        log("补充内容少的页面")
        prompt = "These pages are too thin. Return each one again, complete, with one more block or more points from the papers (or a draft). About this much room is free (of 900):\n" \
            + "\n".join(f"- {i}: {n}" for i, n in thin.items()) + "\n\nPages now:\n" + json.dumps([{x: out[i][x] for x in ("id", "title", "blocks")} for i in thin], ensure_ascii=False) + "\n\n" + tail
        for pg in ask(how, prompt, "pages").get("pages") or []:
            if pg.get("id") in thin and pg.get("title") and pg.get("blocks"):
                more = check(pg, book, pool, dropped, {a["id"] for a in assets})
                if _empty(more) < thin[pg["id"]]:
                    out[pg["id"]] = more
    return {"pages": out, "dropped": dropped, "skip": skip, "heads": heads}


def examples(papers: list[dict], minutes: int = 0) -> list[dict]:
    """The finished decks of this kind, best first, scored on what a board sees: a title that says something, something to look at on the
    page, no blanks of a form left, a length that fits the time. [{"name", "score", "why", "outline"}]"""
    out = []
    for p in papers:
        by: dict[str, list[str]] = {}
        for r in p["rows"]:
            if place(r["loc"]).startswith("第"):
                by.setdefault(place(r["loc"]), []).append(" ".join(P._clean(c) for c in r["cells"] if c))
        if p["role"] != "deck" or len(by) < 3:
            continue
        heads = [max((t for t in v[:3]), key=lambda t: 6 < len(t) < 60, default="") for v in by.values()]
        n = len(heads)
        says = sum(bool(re.search(r"[，,：:;；]|\d", h)) and 8 <= len(h) <= 60 for h in heads) / n
        full = sum(sum(len(t) for t in v) > 160 for v in by.values()) / n
        shows = len({place(a["loc"]) for a in p.get("assets") or []} | {q for q, v in by.items() if len(v) > 6}) / n
        blank = sum(bool(re.search(r"X{3,}|xx-xx|\bxxx\b|□", " ".join(v))) for v in by.values()) / n
        fit = 1.0 if not minutes else max(0.0, 1 - abs(n - minutes) / (minutes * 1.5))
        score = round(100 * max(0, .35 * says + .25 * full + .2 * min(1, shows) + .2 * fit - .5 * blank))
        out.append({"name": p["name"], "score": score, "pages": n, "outline": "\n".join(f"{i}. {h[:60]}" for i, h in enumerate(heads, 1)),
                    "why": f"{round(says * 100)}% 的标题是结论，{round(full * 100)}% 的页面内容充实，{n} 页" + (f"，{round(blank * 100)}% 还是空白表格" if blank else "")})
    return sorted(out, key=lambda x: -x["score"])


def _empty(pg: dict) -> int:
    """Pixels of the page nobody would use, by the same guess that shares out its height."""
    s = slide(pg, _NoBook(), {})
    if any(b["type"] in ("image", "diagram", "chart") for b in s["blocks"]) or any(b.get("b") == "picture" for b in pg["blocks"]):
        return 0                            # those take what room there is
    cols: dict = {}
    for b in s["blocks"]:
        cols[b.get("col")] = cols.get(b.get("col"), 0) + (90 if b["type"] == "callout" else _tall(b)) + 16
    across = cols.pop(None, 0)
    return int(900 - across - max(cols.values(), default=0))


class _NoBook:
    rows: dict = {}

    class _Any(dict):
        def __missing__(self, _):
            return {"loc": ""}
    rows = _Any()

    @staticmethod
    def where(_):
        return ""


def exhibit_words(a: dict) -> str:
    return " / ".join(a.get("near") or [])[:160]


def check(pg: dict, book: Book, pool: str, dropped: list, assets: set[str]) -> dict:
    """The page with only what is proved. What is taken off is said, with the figure that has no source."""
    src_all: list[str] = []

    def fine(text: str, x: dict, what: str) -> bool:
        src = [i for i in x.get("src") or [] if i in book.rows]
        x["src"] = src
        bad = proved(text, src, book, pool, bool(x.get("draft")))
        if not bad and not src and not x.get("draft") and _figs(text) - _figs(pool):
            bad = "没有出处"
        if bad:
            dropped.append({"page": pg["id"], "text": f"{what}：{P._clean(text)[:120]}", "why": f"资料里没有：{bad}"})
            return False
        src_all.extend(i for i in src if i not in src_all)
        return True
    bl = []
    for b in pg["blocks"]:
        t = b.get("b")
        if t in ("kpis", "cards", "steps"):
            b["items"] = [x for x in b.get("items") or [] if isinstance(x, dict) and fine(" ".join([str(x.get(q) or "") for q in ("title", "label", "value", "unit", "foot", "when")] + [str(p) for p in x.get("points") or []]), x, "一项")]
            ok = len(b["items"]) >= (2 if t != "cards" else 1)
        elif t == "table":
            n = len(b.get("cols") or [])
            b["rows"] = [r for r in b.get("rows") or [] if isinstance(r, dict) and len(r.get("c") or []) == n and fine(" ".join(map(str, r["c"])), r, "一行")]
            ok = n >= 2 and b["rows"]
        elif t == "layers":
            b["bands"] = [x for x in b.get("bands") or [] if x.get("groups") and fine(" ".join([str(x.get("label"))] + [str(g.get("title")) + " " + " ".join(map(str, g.get("chips") or [])) for g in x["groups"]]), x, "一层")]
            ok = len(b["bands"]) >= 2
        elif t == "chart":
            ok = len(b.get("categories") or []) == len(b.get("values") or []) >= 2 and fine(" ".join(map(str, b["values"])) + " " + str(b.get("title") or ""), b, "图表")
        elif t == "bullets":
            b["items"] = [str(x) for x in b.get("items") or [] if fine(str(x), {"src": b.get("src"), "draft": b.get("draft")}, "一句")]
            ok = bool(b["items"])
        elif t == "note":
            ok = bool(b.get("text")) and fine(str(b["text"]), b, "说明")
        elif t == "picture":
            ok = b.get("asset") in assets
        else:
            ok = False
        if ok:
            bl.append(b)
    title = str(pg["title"])
    bad = proved(title, src_all, book, pool)
    if bad:
        dropped.append({"page": pg["id"], "text": f"标题：{title}", "why": f"资料里没有：{bad}"})
        title = re.sub(r"[^，,；;：:]*(" + "|".join(re.escape(x) for x in bad.split("、")) + r")[^，,；;：:]*", "", title).strip("，,；;：: ") or pg["id"]
        title = title if title.count("==") % 2 == 0 else title.replace("==", "")
    return {"id": pg["id"], "title": title, "blocks": bl, "src": src_all}


# ------------------------------------------------------------------ to slides

def slide(pg: dict, book: Book, assets: dict[str, dict], tight: int = 0) -> dict:
    """The page as an engine slide. tight 1 and 2: shorter lines and fewer rows, when the page did not fit."""
    from . import exhibits as X
    cut = lambda t, n: X.cut(str(t or ""), int(n * (1, .72, .52)[min(2, tight)]))     # noqa: E731
    cap = (12, 8, 6)[min(2, tight)]
    two = any(b.get("col") for b in pg["blocks"])
    out, draft, on = [], False, []
    for b in pg["blocks"]:
        pos = {"col": int(b.get("col") or 0), "col_weight": float(b.get("w") or 1)} if two and b.get("col") is not None else {}
        t = b["b"]
        narrow = bool(pos)
        if t == "kpis":
            out.append({"type": "kpis", "style": "card", "weight": .24, "items": [{"icon": _icon(x), "label": cut(x.get("label"), 14), "value": str(x.get("value") or ""), **({"unit": str(x["unit"])} if x.get("unit") else {}), "foot": cut(x.get("foot"), 24)} for x in b["items"][:6]], **pos})
        elif t == "cards":
            it = []
            for x in b["items"][:8]:
                draft |= bool(x.get("draft"))
                it.append({"icon": _icon(x), "title": cut(re.sub(rf"[（(]({DRAFT}|待定)[）)]", "", str(x.get("title") or "")), 20) + (f"（{DRAFT}）" if x.get("draft") else ""), **({"value": str(x["value"]), "unit": str(x.get("unit") or "")} if x.get("value") else {}), **({"label": cut(x["label"], 40)} if x.get("label") and x.get("value") else {}),
                           **({"points": [*([cut(x["label"], 40)] if x.get("label") and not x.get("value") else []), *[cut(p, 34 if narrow or b.get("cols", 3) >= 4 else 46) for p in (x.get("points") or [])[:(5, 3, 2)[min(2, tight)]]]]} if x.get("points") or x.get("label") and not x.get("value") else {})})
            out.append({"type": "cards", "cols": 1 if pos and len(it) <= 4 and not b.get("cols") else max(1, min(4, int(b.get("cols") or 3), len(it))), "style": "top" if not pos else "outline", "items": it, **pos})
        elif t == "table":
            cols, w = b["cols"], b.get("widths") or []
            some, every = any(r.get("draft") for r in b["rows"]), all(r.get("draft") for r in b["rows"])
            draft |= some
            some = some and not every               # when every line is a proposal the heading says it once
            cs = [{"key": f"c{i}", "label": str(c), "width": float(w[i]) if i < len(w) else 1} for i, c in enumerate(cols)]
            if some:
                cs.append({"key": "s", "label": "依据", "width": .55 * (sum(c["width"] for c in cs) / len(cs))})
            tot = sum(c["width"] for c in cs)
            room = 54 if narrow else 96
            rows = [{**{f"c{i}": cut(v, max(8, room * cs[i]["width"] / tot * 1.7)) for i, v in enumerate(r["c"])}, **({"s": DRAFT if r.get("draft") else _pages(place(book.rows[i]["loc"]) for i in r["src"][:2])} if some else {})} for r in b["rows"][:cap]]
            out.append({"type": "table", "style": "lines", "columns": cs, "rows": rows, **({"title": cut(b.get("title"), 42) + (f"（{DRAFT}，待负责人确认）" if every else "")} if b.get("title") or every else {}), **pos})
            for c in cs:                            # a column of levels or states reads faster as tags
                vs = {str(r.get(c["key"]) or "") for r in rows}
                tones = {v: next((k for k, q in TAGS if q.fullmatch(v)), None) for v in vs}
                if c["key"] == "s":
                    c.update(format="status", tones={v: "warn" if v == DRAFT else "plain" for v in vs})
                elif all(tones.values()) and len(vs) > (1 if c is cs[0] else 0):
                    c.update(format="status", tones=tones)
        elif t == "steps":
            draft |= any(x.get("draft") for x in b["items"])
            out.append({"type": "timeline", "weight": .24, "items": [{"when": cut(x.get("when") or "待定", 10), "title": cut(x.get("title"), 16)} for x in b["items"][:7]], **pos})
        elif t == "layers":
            out.append({"type": "diagram", "diagram": "arch", "bands": [{"label": cut(x.get("label"), 8), "style": "tint" if i % 2 else "dashed", "groups": [{"title": cut(g.get("title"), 20), "tone": _whose(x.get("label")), "chips": [{"text": cut(c, 18), "tone": _whose(x.get("label"))} for c in (g.get("chips") or [])[:4]]} for g in x["groups"][:5]]} for i, x in enumerate(b["bands"][:6])], **pos})
        elif t == "chart":
            kind = {"bar": "hbar"}.get(b.get("kind"), b.get("kind") or "column")
            out.append({"type": "chart", "chart": kind if kind in ("column", "hbar", "line", "donut", "radar") else "column", "title": cut(b.get("title"), 30), "categories": [cut(c, 14) for c in b["categories"]], "values": b["values"], "value_labels": "all", **({"unit": b["unit"]} if b.get("unit") else {}), **pos})
        elif t == "bullets":
            out.append({"type": "bullets", **({"title": cut(b["title"], 20)} if b.get("title") else {}), "items": [cut(x, 44 if narrow else 80) for x in b["items"][:(7, 5, 4)[min(2, tight)]]], **pos})
        elif t == "note":
            draft |= bool(b.get("draft"))
            out.append({"type": "callout", "tone": "soft", "label": cut(b.get("label") or "说明", 8), "text": cut(b["text"], 110), **pos})
        elif t == "picture" and assets.get(b["asset"], {}).get("blob"):
            a = assets[b["asset"]]
            on.append(a)
            out.append({"type": "image", "fit": "contain" if a["kind"] in ("figure", "scan", "drawing") else "smart", **X._src(a), "caption": cut(a["title"] or a.get("head"), 24), **pos})
    src = book.where(pg["src"]) or "项目资料"
    # blocks without a column stand across the page, under the columns
    head = [x for x in out if "col" not in x and x["type"] in ("kpis", "timeline")]
    if two:
        for x in out:
            if "col" not in x and x["type"] not in ("kpis", "callout"):
                x["across"] = "top" if x in head else "bottom"
    out = head + [x for x in out if "col" in x] + [x for x in out if "col" not in x and x not in head] if two else out
    if not two and len(out) > 1:            # each block the height its content asks for, so none stands half empty
        for x in out:
            if x["type"] != "callout":
                x["weight"] = _tall(x)
    one = len(out) == 1 and out[0]["type"] == "table"
    return {"layout": "panels" if two else "table" if one else "stack", "title": pg["title"], "source": X.cut(src, 80) + (f"。标{DRAFT}的由模型草拟，待负责人确认" if draft else ""), "blocks": out, "_assets": on}


# a column whose every value is one of these is shown as coloured tags
TAGS = [("accent", re.compile(r"高|没有|没有写|没有填写|缺|未做|不通过|严重")), ("warn", re.compile(rf"中|待定|待确认|待评议|{DRAFT}|进行中|部分|重考通过")), ("done", re.compile(r"低|有|完成|已完成|通过|已通过|一次通过|100")),
        ("accent", re.compile(r"A/R|R/A")), ("warn", re.compile(r"[RA]")), ("neutral", re.compile(r"[CI]|-|/|"))]


def _pages(xs) -> str:
    """第8页, 第10页 -> 第8、10页"""
    xs = list(dict.fromkeys(xs))
    ns = [re.fullmatch(r"第(\d+)页", x) for x in xs]
    return f"第{'、'.join(m[1] for m in ns)}页" if xs and all(ns) else "、".join(xs)


def _whose(label) -> str:
    """Colour says who owns a layer: ours red, nobody's orange, everyone else blue."""
    s = str(label or "")
    return "orange" if re.search(r"待认领|待定|没有|未定", s) else "accent" if re.search(r"华为|我们|我方", s) else "blue"


def _tall(b: dict) -> float:
    """About how many pixels a block wants on a 1080 page."""
    t = b["type"]
    if t == "table":
        long = max((len(str(v)) for r in b["rows"] for v in r.values()), default=0)
        return 60 + 48 * bool(b.get("title")) + len(b["rows"]) * (62 if long > 34 else 50)
    if t == "cards":
        rows = -(-len(b["items"]) // max(1, b.get("cols") or 1))
        return rows * max(78 + 74 * bool(x.get("value")) + 48 * len(x.get("points") or []) for x in b["items"]) + 20
    if t == "bullets":
        return 60 + 46 * len(b["items"])
    return {"kpis": 150, "timeline": 100, "diagram": 420, "chart": 380, "image": 420}.get(t, 200)


def _icon(x: dict) -> str:
    return x.get("icon") if x.get("icon") in ICONS else "flag"
