"""Teach the studio a kind of deck from a team's own work: past decks and the papers they were made from.

sort     what each file is, which files are versions of one another, and what kind of deck this looks like
learn    pages, chapters, tables and facts of the deck; which paper each one came from; what stays the same every time
refill   the team's own deck with the facts of a new project: same slides, same style, new content
leftover anything of the old project that is still in the new deck, by slide, before a reviewer finds it

The deck keeps its original look because its own file is filled, not redrawn. The learned kind holds labels, headers and page
names; the old values stay in a second file (`old.json`) that never leaves this computer and is used only to find leftovers.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import io
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from . import agree
from . import papers as P

NUM = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,3}|\d{1,2}(?=[.、\s]))[.、\s]*(?=\D)")
GUIDE = re.compile(r"^\s*(说明|填写说明|注意|提示|模板说明|guide|note to author|instructions?)\s*[:：]", re.I)
VERSION = re.compile(r"[\s_\-（(]*(v|ver|版本|rev)\.?\s*\d+(\.\d+)*[)）]?|[\s_\-（(]*\(?\d{1,2}\)(?=\.|$)|[\s_\-]*(20\d\d[-.]?\d{2}[-.]?\d{2}|\d{4})(?=\.|$)|[\s_\-]*(final|终稿|定稿|最终版?|草稿|draft|副本|copy|tuomin|脱敏)", re.I)
OLD_MIN = 2


def slug(s: str) -> str:
    return hashlib.sha1(P.norm(s).encode()).hexdigest()[:8]


def stem(name: str) -> str:
    s, last = Path(name).stem, None
    while s != last:
        s, last = VERSION.sub("", s).strip(" _-."), s
    return P.norm(s)


# ------------------------------------------------------------------ sort

def sort_files(files: list[dict], store: Path | None = None) -> dict:
    """files: [{"name", "rows", "role", "text"}] -> groups a person can check at a glance.
    {"files": [{"name", "role", "same_as", "why"}], "kind": {"id", "zh", "sure"}, "questions": [...]}"""
    out, seen = [], {}
    for f in sorted(files, key=lambda f: f["name"]):
        st = stem(f["name"])
        txt = f.get("text") or ""
        mate = None
        for n, (st2, txt2) in seen.items():
            close = SequenceMatcher(None, txt[:6000], txt2[:6000]).quick_ratio() if txt and txt2 else 0
            if Path(n).suffix.lower() == Path(f["name"]).suffix.lower() and (st == st2 and close > .6 or close > .97):
                mate = n
        seen[f["name"]] = (st, txt)
        out.append({"name": f["name"], "role": f["role"], "same_as": mate or "", "why": "内容几乎一样，是同一份文件的另一版" if mate else ""})
    best = {"id": "", "zh": "", "sure": 0.0}
    text = " ".join((f["name"] + " " + (f.get("text") or "")[:20000]) for f in files if f["role"] == "deck")
    for k in P.kinds(store):
        s = 0.0
        if k.get("detect") and re.search(k["detect"], text, re.I):
            s += .6
        names = [n for p in k["pages"] for n in p.get("names") or [p["zh"]]]
        s += .4 * min(1, sum(bool(re.search(re.escape(n) if len(n) < 3 else n, text, re.I)) for n in names) / max(6, len(k["pages"]) * .5))
        if s > best["sure"]:
            best = {"id": k["id"], "zh": k["zh"], "sure": round(s, 2)}
    return {"files": out, "kind": best}


# ------------------------------------------------------------------ the deck as rows with places

def _walk(shapes):
    for x in shapes:
        if x.shape_type == 6:
            yield from _walk(x.shapes)
        else:
            yield x


def _cells(row):
    return [("" if c.is_spanned else re.sub(r"\s*\n\s*", " ", c.text).strip()) for c in row.cells]


def open_deck(blob: bytes) -> dict:
    """Slides with their title, chapter, own tables, texts, pictures, guidance lines and what repeats on every page."""
    from pptx import Presentation
    try:
        prs = Presentation(io.BytesIO(blob))
    except Exception as e:
        raise P.PaperError(f"the deck could not be opened ({type(e).__name__}). Save it as .pptx without a password.") from e
    count: dict[str, int] = {}
    for s in prs.slides:
        for k in {("T:" + "|".join(_cells(x.table.rows[0]))) if getattr(x, "has_table", False) and x.has_table and len(x.table.rows) == 1 else ("X:" + x.text_frame.text.strip()) if x.has_text_frame and x.text_frame.text.strip() else "" for x in _walk(s.shapes)}:
            if k:
                count[k] = count.get(k, 0) + 1
    many = max(3, len(prs.slides) * .25)
    chrome = {k for k, v in count.items() if v >= many or (k.startswith("T:") and v >= 3)}
    tabs: list[str] = []
    for k in chrome:
        if k.startswith("T:") and len([c for c in k[2:].split("|") if c]) > len(tabs):
            tabs = [c for c in k[2:].split("|") if c]
    slides = []
    H = prs.slide_height
    for n, s in enumerate(prs.slides, 1):
        rec = {"n": n, "title": "", "no": "", "texts": [], "tables": [], "pics": [], "ole": [], "guide": [], "title_at": None}
        cand = []
        for x in _walk(s.shapes):
            if getattr(x, "has_table", False) and x.has_table:
                if len(x.table.rows) == 1 and "T:" + "|".join(_cells(x.table.rows[0])) in chrome:
                    continue
                rec["tables"].append({"sid": x.shape_id, "rows": [_cells(r) for r in x.table.rows]})
                continue
            if x.shape_type == 13:
                rec["pics"].append({"sid": x.shape_id, "area": round((x.width or 0) * (x.height or 0) / (prs.slide_width * H), 3), "sha": hashlib.sha1(x.image.blob).hexdigest() if _has_blob(x) else ""})
                continue
            if x.shape_type in (7, 10):             # embedded or linked object: the old project's attachment
                rec["ole"].append(x.shape_id)
                continue
            if not x.has_text_frame or not x.text_frame.text.strip() or "X:" + x.text_frame.text.strip() in chrome:
                continue
            t = x.text_frame.text.strip()
            if GUIDE.match(t):
                rec["guide"].append(re.sub(r"\s+", " ", t)[:300])
                continue
            top = x.top if x.top is not None else H
            is_title = x.is_placeholder and x.placeholder_format.type in (1, 3)
            if len(t) < 80:
                size = max([r.font.size.pt for p in x.text_frame.paragraphs for r in p.runs if r.font.size] or [0])
                cand.append((0 if is_title else 1 if NUM.match(t) and top < H * .3 else 2 if top < H * .2 and len(t) > 3 else 9, -size, top, t, x.shape_id))
            rec["texts"].append({"sid": x.shape_id, "paras": [p.text if hasattr(p, "text") else "".join(r.text for r in p.runs) for p in x.text_frame.paragraphs]})
        if cand:
            c = min(cand)
            if c[0] < 9:
                rec["title"], rec["title_at"] = re.sub(r"\s+", " ", c[3]), c[4]
        m = NUM.match(rec["title"])
        rec["no"] = m[1] if m else ""
        slides.append(rec)
    shas: dict[str, int] = {}
    for s in slides:
        for h in {p["sha"] for p in s["pics"]}:
            shas[h] = shas.get(h, 0) + 1
    for s in slides:
        s["pics"] = [p for p in s["pics"] if p["area"] > .02 and (not p["sha"] or shas[p["sha"]] < 3)]       # logos and marks are not content
        body = sum(len("".join(t["paras"])) for t in s["texts"])
        first = s["texts"][0]["paras"] if s["texts"] else []
        s["kind"] = "cover" if s["n"] == 1 else "end" if s["n"] == len(slides) and not s["tables"] and body < 30 else \
            "divider" if not s["tables"] and not s["pics"] and not s["texts"] and not s["ole"] else "divider" if not s["tables"] and not s["pics"] and body <= 60 and (len(s["texts"]) <= 2 or P.norm(s["title"]) in ("目录", "contents", "agenda")) and len(first) != 1 else "page"
        no = s["no"].split(".")[0]
        s["section"] = tabs[int(no) - 1] if no and no.isdigit() and 0 < int(no) <= len(tabs) else ""
    last = ""
    for s in slides:
        s["section"] = s["section"] or (last if s["kind"] == "page" else "")
        last = s["section"] or last
    return {"slides": slides, "tabs": tabs, "chrome": sorted(chrome)}


def _has_blob(x) -> bool:
    try:
        return bool(x.image.blob)
    except Exception:
        return False


def as_paper(d: dict, name: str) -> dict:
    rows = []
    for s in d["slides"]:
        for t in s["texts"]:
            for i, p in enumerate(t["paras"]):
                if p.strip():
                    rows.append({"loc": f"第 {s['n']} 页", "at": [s["n"], t["sid"], i, None], "cells": [P._clean(p)], "t": None, "head": t["sid"] == s["title_at"]})
        for t in s["tables"]:
            for i, r in enumerate(t["rows"]):
                if any(r):
                    rows.append({"loc": f"第 {s['n']} 页", "at": [s["n"], t["sid"], i, None], "cells": r, "t": s["n"] * 1000 + t["sid"], "head": False})
    return {"name": name, "role": "other", "rows": rows, "pictures": []}


# ------------------------------------------------------------------ learn

HEADWORD = re.compile(r"(描述|说明|内容|数值|值|名称|时间|备注|结论|结果|description|value|detail|content|remark|note)s?$", re.I)


def is_kv(rows: list[list[str]], known=lambda x: False) -> bool:
    """A table of labels and values (two or four columns), not a table with a header line."""
    wide = max(len(r) for r in rows)
    if wide not in (2, 3, 4) or len(rows) < 2:
        return False
    pairs = [(r[c], r[c + 1] if c + 1 < len(r) else "") for r in rows for c in range(0, wide, 2) if r[c]]
    lab = [a for a, _ in pairs]
    if not lab or HEADWORD.search(rows[0][1] or "") and len(rows[0][1]) <= 8 or len(set(map(P.norm, lab))) < len(lab):
        return False
    short = sum(len(a) <= 14 and not re.search(r"\d", a) for a in lab) / len(lab)
    return short >= .9 and (any(known(a) for a in lab) or len(rows) <= 12 and wide != 3)


def kv_lines(rows: list[dict], skip: set = frozenset()) -> list[tuple[str, str, dict]]:
    """Every "label: value" of a paper, whatever the label says."""
    out = []
    size: dict = {}
    if skip:
        rows = [r for r in rows if r.get("t") not in skip]
    for r in rows:
        if r.get("t") is not None:
            size[r["t"]] = max(size.get(r["t"], 0), len([c for c in r["cells"] if c]))
    grid = {r["t"] for r in rows if r.get("t") is not None and len([c for c in r["cells"] if c]) == 3}      # three columns: a comparison, not labels
    for r in rows:
        cells = [c for c in r["cells"]]
        full = [c for c in cells if c]
        if r.get("t") is not None and size[r["t"]] <= 4 and r["t"] not in grid and len(full) in (2, 4):
            for a, b in zip(full[::2], full[1::2]):
                if 1 < len(a) <= 20 and not re.fullmatch(r"[\d.,% ]+", a):
                    out.append((a.rstrip("：: "), b, r))
        for c in full:
            m = re.match(r"^\s*([^：:]{2,24}?)\s*[：:]\s*(\S.{0,300})$", c)
            if m and not re.search(r"https?$|\d$", m[1]):
                out.append((m[1], m[2], r))
    return out


def guess_type(v: str) -> str:
    v = P._clean(v)
    if P.DATE.fullmatch(v.strip()):
        return "date"
    m = P.money_of(v)
    if m and m[1] and len(v) < 30:
        return "money"
    if re.fullmatch(r"[\d,.]+ ?[%A-Za-z\u4e00-\u9fff/]{0,8}", v) and P.number_of(v) is not None:
        return "number"
    if P.CODE.fullmatch(v):
        return "code"
    return "text"


def header_of(k: dict, rows: list[list[str]]) -> tuple[int, dict, dict] | None:
    """(header row number, table type, {column: key}) for a table of the deck that the kind knows."""
    best = None
    for i, r in enumerate(rows[:3]):
        for spec in k["tables"]:
            h = P._head_of(spec, r)
            if set(spec["need"]) <= set(h.values()) and len(h) >= 2:
                exact = sum(any(P._full(a).match(P.norm(r[c])) for a in spec["cols"][col]) for c, col in h.items())
                sc = exact + .3 * len(h) - .25 * max(0, len([x for x in r if x]) - len(h))
                if exact >= 2 and (best is None or sc > best[0]):
                    best = (sc, i, spec, h)
    return best[1:] if best else None


def _alias(s: str) -> str:
    return re.escape(P.norm(s)).replace(r"\ ", " ")


def _paper_tables(p: dict) -> list[list[dict]]:
    by: dict = {}
    for r in p["rows"]:
        if r.get("t") is not None:
            by.setdefault(r["t"], []).append(r)
    out = []
    for v in by.values():
        while v and len([c for c in v[0]["cells"] if c]) < 2:       # a title line over the table
            v = v[1:]
        if len(v) > 1:
            out.append(v)
    return out


def learn(decks: list[tuple[str, bytes]], digests: list[dict], base: dict, about: dict) -> dict:
    """decks: the newest first; digests: the papers the first deck was made from; base: the kind whose words we start from.
    about: {"zh", "team", "often", "note"} from the person. -> {"kind", "old", "report"}"""
    name, blob = decks[0]
    d = open_deck(blob)
    k = copy.deepcopy(base)
    k["fields"] = [dict(f, must=False) for f in k["fields"]]
    k["tables"] = [dict(t, must=False) for t in k["tables"]]
    zh = about.get("zh") or base["zh"]
    kid = "t-" + slug(zh)
    paper = as_paper(d, name)
    deck_dig = dict(paper, tables=P.tables_in(k, paper), fields={}, lists=P.lists_in(k, paper))
    deck_dig["fields"] = P.fields_in(k, paper)
    papers = [x for x in digests if x["role"] not in ("deck", "photo")]
    old = agree.settle(k, papers + [deck_dig])
    others = [open_deck(b) for _, b in decks[1:]]

    all_text = "\n".join(c for r in paper["rows"] for c in r["cells"])
    big = P.norm(all_text)
    used_f: dict[str, set] = {}
    # facts the vocabulary knows and the deck shows
    for f in k["fields"]:
        g = old["fields"].get(f["id"])
        if g and find(f["type"], g["value"], g["show"], paper["rows"]):
            used_f[f["id"]] = {r["at"][0] for r in find(f["type"], g["value"], g["show"], paper["rows"])}
    # tables
    known = lambda lab: any(P.label_hit(lab, f["alias"]) for f in k["fields"])      # noqa: E731
    homes, new_tables, kvs = [], [], set()
    ptabs = [(p, t) for p in papers for t in _paper_tables(p)]
    for s in d["slides"]:
        for tb in s["tables"]:
            kk = dict(k, tables=k["tables"] + new_tables)
            hit = header_of(kk, tb["rows"])
            if not hit and is_kv(tb["rows"], known):
                kvs.add(s["n"] * 1000 + tb["sid"])
            elif not hit and len(tb["rows"]) >= 2 and len([c for c in tb["rows"][0] if c]) >= 2:
                spec = _same_as_paper(k, tb, ptabs)
                if spec:
                    hit = header_of(dict(k, tables=[spec]), tb["rows"])
                spec = None if hit else _new_table(s, tb, ptabs)
                if spec:
                    new_tables.append(spec)
                    hit = header_of(dict(k, tables=[spec]), tb["rows"])
            if hit:
                i, spec, h = hit
                homes.append({"n": s["n"], "sid": tb["sid"], "head": i, "table": spec["id"], "cols": {str(c): col for c, col in h.items()}})
    # labels nobody told the studio about: a line of a paper whose value stands in the deck, or a label and value on the deck itself
    learned, labels = [], set()
    # a value the vocabulary already has under another label: the deck's label becomes one more name of that fact
    def known_as(ty, v):
        for f in k["fields"]:
            g = old["fields"].get(f["id"])
            if g and f["type"] == ty and ty in ("date", "money", "code") and P.same(g["value"], v):
                return f
    for src, rows in [(p, p["rows"]) for p in papers] + [(None, paper["rows"])]:
        lined = set()                # tables with a header line hold rows, not labels
        if src:
            for t in _paper_tables(src):
                cells = [r["cells"] for r in t]
                if header_of(k, cells) or not is_kv([c + [""] * (max(map(len, cells)) - len(c)) for c in cells], known):
                    lined.add(t[0]["t"])
        for lab, val, r in kv_lines(rows, lined):
            key = P.norm(lab)
            if P.CODE.fullmatch(lab) or not re.search(r"[A-Za-z\u4e00-\u9fff]{2}", lab):
                continue
            # on the deck itself a label only counts in a table of labels, or in front of a date, an amount or a number: "Installation: we do ..." is wording
            if src is None and not (r["t"] in kvs if r.get("t") is not None else guess_type(val) in ("date", "money", "code") and len(val) < 40):
                continue
            if key in labels or known(lab) or P.EMPTY.match(val) or len(P.norm(val)) < 2 or GUIDE.match(lab + "："):
                continue
            if any(P.norm(lab) == P.norm(h) for t in d["slides"] for tb in t["tables"] for h in tb["rows"][0]):
                continue
            ty = guess_type(val)
            v = P.typed(ty, val)
            if v is None or (src is not None and (ty == "number" and len(str(val)) < 3 or not find(ty, v[0], v[1], paper["rows"]))):
                continue
            labels.add(key)
            f0 = known_as(ty, v[0])
            if f0 is not None and src is None:
                f0["alias"].append(_alias(lab))
                used_f.setdefault(f0["id"], set()).add(r["at"][0])
                continue
            if f0 is not None:
                continue
            f = {"id": "x" + slug(lab), "zh": lab, "en": lab, "type": ty, "alias": [_alias(lab)], "wins": [src["role"]] if src else [], "ask": f"{lab}：这次是什么？", "learned": True}
            if any(x["id"] == f["id"] for x in learned):
                continue
            learned.append(f)
            old["fields"][f["id"]] = {"value": v[0], "show": v[1], "paper": src["name"] if src else name, "role": src["role"] if src else "other", "loc": r["loc"], "label": lab, "how": "label", "others": [], "state": "ok"}
            used_f[f["id"]] = {x["at"][0] for x in find(ty, v[0], v[1], paper["rows"])} or ({r["at"][0]} if "at" in r else set())
    k["tables"] += new_tables
    k["fields"] += learned
    for f in k["fields"]:
        if f["id"] in used_f:
            f["must"] = True
            f.setdefault("ask", f"{f['zh']}：这次是什么？")
    in_use = {h["table"] for h in homes}
    for t in k["tables"]:
        if t["id"] in in_use:
            t["must"] = True
            t.setdefault("ask", f"有{t['zh']}的表格吗？需要：{'、'.join((v[0] if v else c) for c, v in list(t['cols'].items())[:5])}")
    k["lists"] = [dict(x, must=False) for x in k["lists"]]
    # pages: what is on each, what comes from papers, what other decks of this kind say there too
    pages, words = [], []
    titles = [{P.norm(NUM.sub("", s["title"])): s for s in o["slides"]} for o in others]
    for s in d["slides"]:
        key = P.norm(NUM.sub("", s["title"]))
        mates = [t for t in titles if key in t or any(SequenceMatcher(None, key, x).ratio() > .8 for x in t)]
        fids = [f["id"] for f in k["fields"] if s["n"] in used_f.get(f["id"], ())]
        tids = [h["table"] for h in homes if h["n"] == s["n"]]
        same = {P.norm(p) for t in mates for x in [t.get(key) or next(v for kk, v in t.items() if SequenceMatcher(None, key, kk).ratio() > .8)] for q in x["texts"] for p in q["paras"]}
        free = []
        for t in s["texts"]:
            if t["sid"] == s["title_at"]:
                continue
            for i, p in enumerate(t["paras"]):
                q = P.norm(p)
                if q in same or len(q) < 4 or len(q) < 13 and not re.search(r"\d", q):
                    continue
                free.append({"n": s["n"], "sid": t["sid"], "p": i, "text": p})
        words += free if s["kind"] == "page" else []
        use = "always" if s["kind"] in ("cover", "divider", "end") or fids or tids else "check" if free or s["pics"] else "fixed"
        pages.append({"id": f"s{s['n']}", "n": s["n"], "zh": NUM.sub("", s["title"]).strip() or {"cover": "封面", "divider": "章节页", "end": "结束页"}.get(s["kind"], f"第 {s['n']} 页"), "kind": s["kind"], "section": s["section"], "use": use,
                      "fields": fids, "tables": tids, "pictures": len(s["pics"]), "attachments": len(s["ole"]), "words": len(free), "guide": s["guide"], "in": 1 + len(mates), "of": 1 + len(others)})
    k.update(id=kid, zh=zh, en=about.get("en") or zh, version=dt.datetime.now().strftime("%Y.%m.%d.%H%M"), status="learned", base=base["id"], team=about.get("team") or "", often=about.get("often") or "", note=about.get("note") or "",
             detect="|".join(sorted({re.escape(x) for x in (zh, about.get("en") or "") if len(x) > 2})) or "$^", template={"pages": pages, "homes": homes, "kvs": sorted(kvs), "tabs": d["tabs"], "deck": len(d["slides"])})
    if about.get("rules") is not True and base["id"] != "dtrb":
        k["checks"] = []
    k["checks"] = [c for c in k["checks"] if c["kind"] in ("le", "order", "sumeq", "qty", "sum100") or c.get("of") in used_f or c.get("of") in in_use]
    from_paper = [f["id"] for f in k["fields"] if f["id"] in used_f and any(p["name"] == old["fields"][f["id"]]["paper"] for p in papers)]
    rep = {"slides": len(d["slides"]), "pages": len([p for p in pages if p["kind"] == "page"]), "facts": len(used_f), "facts_from_papers": len(from_paper), "learned_labels": [f["zh"] for f in learned], "tables": len(homes), "new_tables": [t["zh"] for t in new_tables],
           "words": len(words), "pictures": sum(p["pictures"] for p in pages), "attachments": sum(p["attachments"] for p in pages), "guides": sum(len(p["guide"]) for p in pages)}
    return {"kind": k, "old": {"fields": {i: {"value": old["fields"][i]["value"], "show": old["fields"][i]["show"]} for i in used_f}, "names": names_of(old, d), "words": words, "deck": name}, "report": rep}


def _same_as_paper(k: dict, tb: dict, ptabs: list) -> dict | None:
    """The deck shows a table a paper has, under other headers (资源 for 名称): the deck's headers join the names the kind knows."""
    head = tb["rows"][0]
    for p, t in ptabs:
        cells = [r["cells"] for r in t]
        got = header_of(k, cells)
        if not got:
            continue
        i, spec, h = got
        pairs = {}
        for c, name in enumerate(head):
            mine = [P.norm(r[c]) for r in tb["rows"][1:] if c < len(r) and P.norm(r[c])]
            if not name or len(mine) < 1:
                continue
            for q, col in h.items():
                theirs = {P.norm(r[q]) for r in cells[i + 1:] if q < len(r)}
                nums = all(re.fullmatch(r"[\d.,]+", x) for x in mine)
                if col not in pairs.values() and sum(x in theirs for x in mine) >= max(1, len(mine) * .7) and (not nums or len(set(mine)) > 1 or len(mine) == 1):
                    pairs[c] = col
                    break
        lack = [x for x in spec["need"] if x not in pairs.values()]
        if len(pairs) >= 2 and len(lack) == 1:          # two columns agree and one is left on each side: the names are in another language
            free = [c for c, x in enumerate(head) if x and c not in pairs and not re.fullmatch(r"no\.?|序号|#|s/n", P.norm(x)) and any(P.norm(r[c]) and not re.fullmatch(r"[\d.,]+", r[c]) for r in tb["rows"][1:] if c < len(r))]
            if free:
                pairs[free[0]] = lack[0]
        if len(pairs) >= 2 and set(spec["need"]) <= set(pairs.values()) and len(pairs) >= .5 * len([x for x in head if x and not re.fullmatch(r"no\.?|序号|#|s/n", P.norm(x))]):
            for c, col in pairs.items():
                if not any(P._full(a).match(P.norm(head[c])) for a in spec["cols"][col]):
                    spec["cols"][col].append(_alias(head[c]))
            return spec
    return None


def _new_table(s: dict, tb: dict, ptabs: list) -> dict | None:
    """A table nobody described yet: its own headers name the columns, and a paper table with the same cells adds that paper's headers."""
    i = next((i for i, r in enumerate(tb["rows"][:3]) if len([c for c in r if c]) >= 2 and all(len(c) <= 30 for c in r)), None)
    if i is None or len(tb["rows"]) <= i + 1:
        return None
    head = tb["rows"][i]
    if any(re.fullmatch(r"[\d.,% ]+", c) for c in head if c):
        return None
    cols, keys = {}, []
    for c, h in enumerate(head):
        if h and P.norm(h) not in [P.norm(x) for x in keys]:
            cols[f"c{c}"] = [_alias(h)]
            keys.append(h)
    if len(cols) < 2:
        return None
    best = (1, None, {})
    for p, t in ptabs:                  # the one paper table that shares the most columns, not a column from here and one from there
        body = [r["cells"] for r in t[1:]]
        got: dict[str, int] = {}
        for c in cols:
            mine = {P.norm(r[int(c[1:])]) for r in tb["rows"][i + 1:] if int(c[1:]) < len(r) and P.norm(r[int(c[1:])])}
            for q in range(max(len(b) for b in body)):
                if q in got.values() or q >= len(t[0]["cells"]) or not t[0]["cells"][q]:
                    continue
                theirs = {P.norm(b[q]) for b in body if q < len(b)}
                if mine and len(mine & theirs) >= max(1, len(mine) * .6):
                    got[c] = q
                    break
        if len(got) > best[0]:
            best = (len(got), (p, t), got)
    wins = []
    if best[1]:
        p, t = best[1]
        wins.append(p["role"])
        for c, q in best[2].items():
            al = _alias(t[0]["cells"][q])
            if al not in cols[c]:
                cols[c].append(al)
    first = list(cols)[:2] if not re.fullmatch(r"no\.?|序号|#|s/n", P.norm(head[0]) or "") else list(cols)[1:3]
    title = NUM.sub("", s["title"]).strip() or f"第 {s['n']} 页的表"
    return {"id": "t" + slug(title + "|".join(keys)), "zh": title[:30], "en": title[:30], "cols": cols, "wins": list(dict.fromkeys(wins)), "need": first if len(first) == 2 else list(cols)[:2], "learned": True}


def names_of(old: dict, d: dict) -> list[str]:
    """Words that belong to the old project and must not survive: customer, project, numbers, people."""
    out = []
    f = old["fields"]
    for i in ("customer", "project", "po_no"):
        if i in f:
            out.append(str(f[i]["show"]))
    c, p = str((f.get("customer") or {}).get("show") or ""), str((f.get("project") or {}).get("show") or "") + " " + (d["slides"][0]["title"] if d["slides"] else "")
    out += [w for w in re.findall(r"[A-Z][A-Za-z0-9&]{1,}", c) if len(w) > 1 and re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", p) and w.lower() not in ("bank", "the", "ltd", "university", "group", "limited", "pte", "company")]
    for t, cols in (("risks", ("owner",)), ("milestones", ("owner",)), ("conditions", ("owner",)), ("assumptions", ("owner",)), ("eox", ("owner",)), ("requests", ("owner", "ticket"))):
        for r in (old["tables"].get(t) or {}).get("rows") or []:
            for col in cols:
                out += [x.strip() for x in re.split(r"[/、,，;；]", r.get(col) or "") if len(x.strip()) >= OLD_MIN]
    return list(dict.fromkeys(x for x in out if len(x) >= OLD_MIN and not re.fullmatch(r"[A-Za-z]{1,2}|客户|产品线|我方|分包商|待定|tbd", x, re.I)))


# ------------------------------------------------------------------ find and swap values

def find(ty: str, value, show: str, rows: list[dict]) -> list[dict]:
    """The lines that hold a value, in whatever form it is written."""
    out = []
    n = P.norm(show)
    for r in rows:
        for c in r["cells"]:
            if not c:
                continue
            if ty == "date":
                ok = any(P.date_of(m[0]) == value for m in P.DATE.finditer(c))
            elif ty == "money":
                ok = any(abs(float(m["n"].replace(",", "")) * P.KM.get((m["k"] or "").lower(), 1) - value["n"]) < 1 for m in P.MONEY.finditer(c)) and value["n"] >= 100
            elif ty == "number":
                ok = False if value is None else any(P.number_of(m[0]) == value for m in re.finditer(P.NUM, c)) and any(True for _ in [0]) and len(r["cells"]) > 1
            else:
                ok = len(n) >= 2 and n in P.norm(c)
            if ok:
                out.append(r)
                break
    return out


def like(old: str, new_iso: str) -> str:
    """A date written the way the old one was."""
    d = dt.date.fromisoformat(new_iso)
    m = re.fullmatch(r"(20\d\d)(\s*[-/.年]\s*)(\d{1,2})(\s*[-/.月]\s*)(\d{1,2})(\s*日)?", old.strip())
    if m:
        two = len(m[3]) == 2 and (m[3][0] == "0" or len(m[5]) == 2 and m[5][0] == "0" or "年" not in m[2])
        return f"{d.year}{m[2]}{d.month:02d}{m[4]}{d.day:02d}{m[6] or ''}" if two else f"{d.year}{m[2]}{d.month}{m[4]}{d.day}{m[6] or ''}"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d\d", old):
        return d.strftime("%d/%m/%Y")
    if re.match(r"\d", old):
        return f"{d.day} {d.strftime('%B' if len(re.sub(r'[^A-Za-z]', '', old)) > 3 else '%b')} {d.year}"
    return f"{d.strftime('%B' if len(re.sub(r'[^A-Za-z]', '', old)) > 3 else '%b')} {d.day}, {d.year}"


def amount_like(old: str, n: float) -> str:
    m = P.MONEY.search(old)
    unit = P.KM.get((m["k"] or "").lower(), 1) if m else 1
    dec = len(m["n"].split(".")[1]) if m and "." in m["n"] else 0
    v = n / unit
    if unit > 1 and not dec and v != int(v):
        dec = 1
    s = f"{v:,.{dec}f}" if m and "," in m["n"] or unit == 1 and n >= 1000 and "," in old else f"{v:.{dec}f}"
    return old[:m.start("n")] + s + old[m.end("n"):] if m else s


def swap_text(t: str, pairs: list[tuple[str, dict, dict]]) -> str:
    """Old facts to new facts in one paragraph. pairs: (type, old, new)."""
    marks: list[str] = []

    def hold(new: str) -> str:              # a swapped piece is not looked at again: A to B, then B to C, would be wrong
        marks.append(new)
        return f"\u0001{len(marks) - 1}\u0002"
    for ty, o, n in pairs:
        gap = ty.startswith("gap-")
        ty = ty.removeprefix("gap-")
        if gap and ty in ("date", "money"):
            rx, eq = (P.DATE, lambda m: P.date_of(m[0]) == o["value"]) if ty == "date" else (P.MONEY, lambda m: abs(float(m["n"].replace(",", "")) * P.KM.get((m["k"] or "").lower(), 1) - o["value"]["n"]) < 1 and o["value"]["n"] >= 100)
            t = rx.sub(lambda m: hold(n["show"]) if eq(m) else m[0], t)
        elif ty in ("text", "code"):
            a, b = str(o["show"]), str(n["show"])
            if gap and len(a) < 12 and P.norm(t) != P.norm(a):
                continue            # a short word inside a sentence is wording: the person reads that sentence anyway
            if len(a) >= 2:
                rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(a)}(?![A-Za-z0-9])" if a.isascii() else re.escape(a))
                t = rx.sub(lambda m: hold(b), t)
        elif ty == "date":
            t = P.DATE.sub(lambda m: hold(like(m[0], n["value"])) if P.date_of(m[0]) == o["value"] else m[0], t)
        elif ty == "money" and o["value"]["n"] >= 100:
            def one(m):
                v = float(m["n"].replace(",", "")) * P.KM.get((m["k"] or "").lower(), 1)
                if abs(v - o["value"]["n"]) >= 1:
                    return m[0]
                x = amount_like(m[0], n["value"]["n"])
                a, b = o["value"].get("cur"), n["value"].get("cur")
                if a and b and a != b:
                    x = re.sub(re.escape(m["c1"] or m["c2"] or "\u0003"), b, x)
                return hold(x)
            t = P.MONEY.sub(one, t)
    return re.sub("\u0001(\\d+)\u0002", lambda m: marks[int(m[1])], t)


def set_par(p, new: str) -> None:
    """New words in the first run that had words, so the format stays."""
    runs = [r for r in p.runs]
    if not runs:
        p.add_run().text = new
        return
    keep = max(runs, key=lambda r: len(r.text))
    for r in runs:
        r.text = new if r._r is keep._r else ""


def swap_par(p, pairs) -> bool:
    was = "".join(r.text for r in p.runs)
    if not was.strip():
        return False
    now = swap_text(was, pairs)
    if now == was:
        return False
    for r in p.runs:                        # first inside each run, so a bold figure stays bold
        x = swap_text(r.text, pairs)
        if x != r.text:
            r.text = x
    if "".join(r.text for r in p.runs) != now:
        set_par(p, now)
    return True


# ------------------------------------------------------------------ refill

def _gone(x) -> None:
    """Take a shape off the slide, with the fallback picture Office keeps beside an embedded object."""
    el = x._element
    while el.getparent() is not None and el.getparent().tag.endswith(("}Choice", "}Fallback", "}AlternateContent")):
        el = el.getparent()
    el.getparent().remove(el)


KEEP_RELS = ("/slideLayout", "/notesSlide", "/slideMaster", "/theme", "/tags")


def _drop_dead_parts(slide) -> int:
    """Taking a shape off a slide leaves its file in the package: the old customer's workbook would travel inside the new deck.
    Every relation the slide no longer names goes, and embedded files, controls, comments and their drawings always go."""
    from lxml import etree
    xml = etree.tostring(slide._element).decode("utf-8", "ignore")
    used = set(re.findall(r'r:(?:embed|id|link|pict|dm|lo|qs|cs)="(rId\d+)"', xml)) | set(re.findall(r':(?:embed|id|link)="(rId\d+)"', xml))
    n = 0
    for rid, rel in list(slide.part.rels.items()):
        kind = rel.reltype
        if kind.endswith(KEEP_RELS):
            continue
        dead = rid not in used or kind.endswith(("/oleObject", "/package", "/vmlDrawing", "/control", "/comments"))
        if dead and not (kind.endswith("/package") and rid in used):
            slide.part.rels.pop(rid)
            n += 1
    return n


def _clean_package(blob: bytes) -> bytes:
    """docProps/app.xml lists the old slide titles and the company; python-pptx carries it over unread."""
    import zipfile
    src, out = zipfile.ZipFile(io.BytesIO(blob)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            data = src.read(i)
            if i.filename == "docProps/app.xml":
                data = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>Microsoft Office PowerPoint</Application></Properties>'
            elif i.filename == "docProps/custom.xml":
                data = re.sub(rb"(<Properties[^>]*>).*(</Properties>)", rb"\1\2", data, flags=re.S)
            z.writestr(i.filename, data)
    return out.getvalue()


def audit(blob: bytes, names: list[str]) -> list[dict]:
    """The raw file, not the slides: files hidden inside it, and old names in any text part (alt text, properties, link targets)."""
    import html
    import zipfile
    out = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in z.namelist():
            if "/embeddings/" in n and "/charts/" not in n:
                owner = [m for m in z.namelist() if m.endswith(".rels") and "charts" in m and Path(n).name in z.read(m).decode("utf-8", "ignore")]
                if not owner:
                    out.append({"n": 0, "what": Path(n).name, "line": "文件里还藏着旧附件"})
            if n.endswith((".xml", ".rels", ".vml")):
                t = html.unescape(re.sub(r"</a:p>", "\n", z.read(n).decode("utf-8", "ignore")))
                flat = t if n.endswith(".rels") else t + "\n" + re.sub(r"<[^>]+>", "", t)
                m = re.search(r"slides/(?:_rels/)?slide(\d+)", n)
                for x in names:
                    if re.search(rf"(?<![A-Za-z0-9]){re.escape(x)}(?![A-Za-z0-9])" if x.isascii() else re.escape(x), flat):
                        out.append({"n": 0, "what": x, "line": f"在文件内部：{n}" + (f"（幻灯片文件 {m[1]}）" if m else "")})
    return out


def _no_links(p) -> None:
    """The old project's web and file links do not travel under new words."""
    for r in p.runs:
        pr = r._r.rPr
        for h in list(pr) if pr is not None else []:
            if h.tag.endswith(("}hlinkClick", "}hlinkMouseOver")):
                pr.remove(h)


def _set_cell(c, text: str) -> None:
    ps = c.text_frame.paragraphs
    _no_links(ps[0])
    set_par(ps[0], text)
    for p in ps[1:]:
        p._p.getparent().remove(p._p)


def fill_table(tbl, home: dict, rows: list[dict]) -> int:
    """The body of a table with new rows: the first body row gives the format. Returns the rows written."""
    trs = list(tbl._tbl.tr_lst)
    head = home["head"]
    body = trs[head + 1:]
    if not body:
        return 0
    cols = {int(c): col for c, col in home["cols"].items()}

    def plain(tr):
        return not any(tc.get("rowSpan") or tc.get("vMerge") or tc.get("gridSpan") or tc.get("hMerge") for tc in tr.tc_lst)
    keep = copy.deepcopy(next((b for b in body if plain(b)), body[0]))
    for tc in keep.tc_lst:
        for a in ("rowSpan", "vMerge", "gridSpan", "hMerge"):
            if tc.get(a):
                del tc.attrib[a]
    total = next((b for b in body[-1:] if len(body) > 1 and any(P.TOTAL.match("".join(tc.itertext()).strip()) for tc in b.tc_lst)), None)
    high = sum(int(b.get("h") or 0) for b in body if b is not total)
    for b in body:
        b.getparent().remove(b)
    rows = rows or [{}]
    for i, r in enumerate(rows):
        tbl._tbl.append(copy.deepcopy(keep))
        row = tbl.rows[head + 1 + i]
        for c, cell in enumerate(row.cells):
            col = cols.get(c)
            hd = P.norm(tbl.cell(head, c).text)
            v = r.get(col) if col else ""
            if (col == "no" or re.fullmatch(r"no\.?|序号|#|s/n", hd)) and any(x for x in r.values()):
                v = str(i + 1)
            if v and P.DATE.fullmatch(str(v)):
                v = P.date_of(v) or v
            _set_cell(cell, str(v or ""))
    if len(rows) > len(body) and high:              # more lines than before: the same height, shared
        h = max(int(high / len(rows)), 230000)
        for tr in list(tbl._tbl.tr_lst)[head + 1:]:
            tr.set("h", str(h))
    return len(rows)


def refill(kind: dict, blob: bytes, old: dict, s: dict, placed: dict[str, list[dict]] | None = None, names: dict | None = None, rewrite=None) -> dict:
    """The team's deck with this project's facts. names: {old short name: new short name} the person gave.
    rewrite(list of {"n", "text", "page"}) -> list of new texts (a model, optional). -> {"pptx", "report"}"""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    ty = {f["id"]: f["type"] for f in kind["fields"]}
    pages = {p["n"]: p for p in kind["template"]["pages"]}
    pairs, used, missing, blank_at = [], [], [], set()
    for fid, o in old["fields"].items():
        n = s["fields"].get(fid)
        zh = next((f["zh"] for f in kind["fields"] if f["id"] == fid), fid)
        if not n:
            missing.append({"id": fid, "zh": zh, "old": o["show"], "pages": [p["n"] for p in pages.values() if fid in p["fields"]]})
            if ty.get(fid) == "number" or len(str(o["show"])) < 3 and ty.get(fid) in ("text", "code"):
                blank_at.add(fid)
            else:                           # no new value: the old one may not stay on the slide
                w = f"【待填：{zh}】"
                pairs.append(("gap-" + ty[fid], o, {"show": w, "value": w}))
        elif ty.get(fid) != "number":
            pairs.append((ty[fid], o, n))
            used.append(fid)
    for a, b in (names or {}).items():
        if a and b:
            pairs.append(("text", {"show": a, "value": a}, {"show": b, "value": b}))
    pairs.sort(key=lambda x: (0 if x[0].removeprefix("gap-") in ("text", "code") else 1, -len(str(x[1]["show"]))))
    rep = {"filled": [], "empty": [], "missing": missing, "swapped": 0, "attachments": 0, "pictures_kept": [], "pictures_new": 0, "check": [], "dropped": [], "left": []}
    homes = {(h["n"], h["sid"]): h for h in kind["template"]["homes"]}
    kvs = set(kind["template"].get("kvs") or [])
    numeric = {f["id"]: f for f in kind["fields"] if f["type"] == "number"}
    stock = {n: [a for a in v if a.get("blob") or a["kind"] == "chart"] for n, v in (placed or {}).items()}       # {page number: graphs, pictures, drawings}
    shown: dict[str, int] = {}
    words = {(w["n"], w["sid"], w["p"]): w["text"] for w in old.get("words") or []}
    todo = []
    for n, sl in enumerate(prs.slides, 1):
        pg = pages.get(n) or {"use": "always", "fields": [], "tables": [], "zh": f"第 {n} 页", "pictures": 0}
        for x in list(_walk(sl.shapes)):
            if getattr(x, "has_table", False) and x.has_table:
                h = homes.get((n, x.shape_id))
                if h:
                    rows = (s["tables"].get(h["table"]) or {}).get("rows") or []
                    fill_table(x.table, h, rows)
                    (rep["filled"] if rows else rep["empty"]).append({"n": n, "page": pg["zh"], "table": h["table"], "rows": len(rows)})
                    for c in x.table.rows[h["head"]].cells:
                        for p in c.text_frame.paragraphs:
                            rep["swapped"] += swap_par(p, pairs)
                    continue
                known_kv = (n * 1000 + x.shape_id) in kvs
                if not known_kv and not (len(x.table.rows) == 1):
                    if any(hh[0] == n for hh in homes) and len(x.table.columns) >= 3:       # the rest of a table that ran on: its rows are the old project's
                        _gone(x)
                        rep["check"].append({"n": n, "page": pg["zh"], "what": "table", "text": "接在后面的旧表格已拿掉，新内容都在主表里"})
                        continue
                    rep["check"].append({"n": n, "page": pg["zh"], "what": "table", "text": "这张表看不懂，内容还是旧的：" + " / ".join(c for c in _cells(x.table.rows[0]) if c)[:80]})
                for r in x.table.rows:
                    cells = list(r.cells)
                    for i, c in enumerate(cells):
                        # a number is only changed next to its own label: "15" on its own means nothing
                        lab = cells[i - 1].text if i else ""
                        for fid, f in numeric.items():
                            if fid in old["fields"] and fid in s["fields"] and lab and P.label_hit(lab, f["alias"]) and P.number_of(c.text) == old["fields"][fid]["value"]:
                                m = re.search(P.NUM, c.text)
                                _set_cell(c, c.text[:m.start()] + f"{s['fields'][fid]['value']:g}" + c.text[m.end():])
                        for fid in blank_at:
                            f = next(x for x in kind["fields"] if x["id"] == fid)
                            if lab and P.label_hit(lab, f["alias"]) and P.norm(c.text) and P.norm(str(old["fields"][fid]["show"])) in P.norm(c.text):
                                _set_cell(c, f"【待填：{f['zh']}】")
                        for p in c.text_frame.paragraphs:
                            rep["swapped"] += swap_par(p, pairs)
                continue
            if x.shape_type in (7, 10):             # the old project's file inside the slide must not go to the next customer
                _gone(x)
                rep["attachments"] += 1
                rep["check"].append({"n": n, "page": pg["zh"], "what": "attachment", "text": "旧附件已拿掉，要放新的附件"})
                continue
            if x.shape_type == 13:
                continue
            if getattr(x, "has_chart", False) and x.has_chart:      # an old chart carries the old project's figures inside: new figures, or a marked gap
                a = _chart_for(x.chart, stock.get(str(n)) or [], pg["zh"])
                if a and _fill_chart(x.chart, a["chart"]):
                    shown[a["id"]] = n
                    rep["pictures_new"] += 1
                else:
                    _gap(sl, x, f"【待填：图表{'，' + _chart_name(x.chart) if _chart_name(x.chart) else ''}】", pairs)
                    rep["check"].append({"n": n, "page": pg["zh"], "what": "chart", "text": "旧图表已拿掉。把带数据的 Excel 或 PPT 图表放进资料，这里会自动换上"})
                continue
            if not x.has_text_frame:
                continue
            if GUIDE.match(x.text_frame.text.strip()):
                _gone(x)     # writing instructions do not belong in a deck that is shown
                continue
            for i, p in enumerate(x.text_frame.paragraphs):
                rep["swapped"] += swap_par(p, pairs)
                if (n, x.shape_id, i) in words and pg["use"] != "fixed":
                    todo.append({"n": n, "page": pg["zh"], "sid": x.shape_id, "p": i, "text": p.text, "par": p})
        own = [p for p in (x for x in _walk(sl.shapes) if x.shape_type == 13) if (p.width or 0) * (p.height or 0) > .02 * prs.slide_width * prs.slide_height]
        if pg.get("pictures"):
            want = re.search(r"照片|现场|工勘|机房|photo|site|survey", pg["zh"], re.I)
            here = [a for a in stock.get(str(n)) or [] if a["kind"] in ("photo", "figure") and a["id"] not in shown]
            here += [a for a in stock.get("more") or [] if want and a["kind"] == "photo" and a["id"] not in shown]
            for x in own[: pg["pictures"]]:
                if here and _put_picture(sl, x, here[0]["blob"], here[0]["kind"] == "figure"):
                    shown[here.pop(0)["id"]] = n
                    rep["pictures_new"] += 1
                else:
                    rep["pictures_kept"].append({"n": n, "page": pg["zh"]})
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame is not None:
            sl.notes_slide.notes_text_frame.text = ""
    if rewrite and todo:
        new = rewrite([{"n": w["n"], "page": w["page"], "text": w["text"]} for w in todo])
        for w, t in zip(todo, new or []):
            if t and t != w["text"]:
                set_par(w["par"], t)
                w["done"] = True
    for w in todo:
        if not w.get("done"):
            rep["check"].append({"n": w["n"], "page": w["page"], "what": "words", "text": w["text"][:160]})
    for sl in prs.slides:
        for x in _walk(sl.shapes):          # alt text is written by people too
            nv = x._element.xpath(".//p:cNvPr")
            for el in nv:
                for a in ("descr", "title", "name"):
                    if el.get(a):
                        el.set(a, swap_text(el.get(a), pairs) if a != "descr" else "")
        _drop_dead_parts(sl)
    rid = {i + 1: e.rId for i, e in enumerate(prs.slides._sldIdLst)}
    more = _more_pages(prs, stock, shown, pages)
    # pages the person does not want this time
    drop = [n for n, p in pages.items() if p["use"] == "drop" or p["use"] == "if" and not any((s["tables"].get(t) or {}).get("rows") for t in p["tables"]) and not any(f in s["fields"] for f in p["fields"])]
    ids = prs.slides._sldIdLst
    for n in sorted(drop, reverse=True):
        el = next(e for e in ids if e.rId == rid[n])
        prs.part.drop_rel(el.rId)
        ids.remove(el)
        rep["dropped"].append(pages[n]["zh"])
    where = {e.rId: i + 1 for i, e in enumerate(ids)}
    rep["used"] = {**{a: where[rid[n]] for a, n in shown.items() if rid[n] in where}, **{a["id"]: where[r] for a, r in more if r in where}}
    rep["pages_new"] = len({r for _, r in more})
    cp = prs.core_properties
    cp.author = cp.last_modified_by = cp.comments = cp.keywords = cp.subject = ""
    cp.title = str((s["fields"].get("project") or {}).get("show") or kind["zh"])
    b = io.BytesIO()
    prs.save(b)
    out = _clean_package(b.getvalue())
    mine = {P.date_of(str(c)) for t in s["tables"].values() for r in t["rows"] for c in r.values() if P.DATE.search(str(c))} | {str(v["value"]) for v in s["fields"].values()} | {P.norm(str(v["show"])) for v in s["fields"].values()} | {P.norm(str(c)) for t in s["tables"].values() for r in t["rows"] for c in r.values()}
    extra = {k_ for k_, v in (names or {}).items() if v}
    rep["left"] = leftovers(out, old, mine, extra)
    seen = {x["what"] for x in rep["left"]}
    hidden = [x for x in dict.fromkeys(list(old.get("names") or []) + sorted(extra)) if not any(P.norm(x) in w for w in mine)]
    rep["left"] += [x for x in audit(out, hidden) if x["what"] not in seen]
    return {"pptx": out, "report": rep}


def _chart_name(ch) -> str:
    try:
        return re.sub(r"\s+", " ", ch.chart_title.text_frame.text).strip()[:30] if ch.has_title and ch.chart_title.has_text_frame else ""
    except Exception:
        return ""


def _chart_for(ch, here: list[dict], page: str) -> dict | None:
    """The new graph that says the same thing as the old one: by its title and series names, else the only one placed on this page."""
    from . import assets as A
    cand = [a for a in here if a["kind"] == "chart" and not a["chart"].get("points")]
    try:
        name = _chart_name(ch) + " " + " ".join(str(s.name) for s in ch.plots[0].series)
    except Exception:
        name = _chart_name(ch)
    best = max(cand, key=lambda a: A.like(name, a["title"] + " " + " ".join(s["name"] for s in a["chart"]["series"])), default=None)
    if best is not None and (len(cand) == 1 or A.like(name, best["title"] + " " + " ".join(s["name"] for s in best["chart"]["series"])) > 0):
        return best
    return None


def _fill_chart(ch, b: dict) -> bool:
    """New figures in the team's own chart: its type, colours and place stay."""
    from pptx.chart.data import CategoryChartData
    if len(list(ch.plots)) != 1 or "scatter" in str(ch.chart_type).lower() or "XY" in str(ch.chart_type):
        return False
    d = CategoryChartData()
    d.categories = b["categories"]
    for s in b["series"]:
        d.add_series(s["name"], s["values"])
    try:
        ch.replace_data(d)
        if ch.has_title:
            ch.chart_title.text_frame.text = b.get("title") or ""
            if not b.get("title"):
                ch.has_title = False
    except Exception:
        return False
    return True


def _gap(slide, shape, text: str, pairs) -> None:
    """A marked empty place where an old chart was."""
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Pt
    x, y, w, h = shape.left, shape.top, shape.width, shape.height
    _gone(shape)
    b = slide.shapes.add_shape(1, x, y, w, h)
    b.fill.solid()
    b.fill.fore_color.rgb = RGBColor(0xF5, 0xF5, 0xF5)
    b.line.color.rgb = RGBColor(0xC0, 0xC0, 0xC0)
    b.shadow.inherit = False
    tf = b.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER
    r = tf.paragraphs[0].add_run()
    r.text = swap_text(text, pairs)
    r.font.size = Pt(14)
    r.font.color.rgb = RGBColor(0x59, 0x59, 0x59)


def _more_pages(prs, stock: dict[str, list[dict]], shown: dict[str, int], pages: dict[int, dict]) -> list[tuple[dict, str]]:
    """What found no frame in the team's deck gets a page of its own right after the page it belongs to: that page's title and
    repeated parts, and the graph (native), the drawing (its shapes) or up to two pictures with the paper's words."""
    from . import exhibits as X
    ids = prs.slides._sldIdLst
    rid = {i + 1: e.rId for i, e in enumerate(ids)}
    n_old = len(ids)
    body = [n for n, p in pages.items() if p["kind"] == "page" and p["use"] != "drop"]
    if not body:
        return []
    out = []
    left = MOST_NEW
    for key in sorted(stock, key=lambda k: int(k) if k.isdigit() else 9999):
        todo = [a for a in stock[key] if a["id"] not in shown and a["kind"] in ("chart", "photo", "figure", "drawing")]
        at = int(key) if key.isdigit() and int(key) <= n_old else body[-1]
        groups = [[a] for a in todo if a["kind"] != "photo"]
        ph = [a for a in todo if a["kind"] == "photo"]
        groups += [ph[i:i + 2] for i in range(0, len(ph), 2)]
        prev = rid[at]
        for g in groups:
            if left <= 0:
                break
            sl = _page_like(prs, prs.slides[at - 1], X, g)
            if sl is None:
                continue
            left -= 1
            el = ids[-1]
            ids.remove(el)
            i = [e.rId for e in ids].index(prev)
            ids.insert(i + 1, el)
            prev = el.rId
            out += [(a, el.rId) for a in g]
    return out


MOST_NEW = 12


def _page_like(prs, model, X, g: list[dict]):
    """A new page in the look of `model`: its layout, its title in place, everything else free for the graph or picture."""
    import copy
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE as T, XL_LEGEND_POSITION
    from pptx.util import Pt
    W, H = prs.slide_width, prs.slide_height
    sl = prs.slides.add_slide(model.slide_layout)
    for ph in list(sl.placeholders):
        ph._element.getparent().remove(ph._element)
    a = g[0]
    if a["kind"] == "chart":
        block, title, outs = X.chart_block(a)
    elif len(g) > 1:
        block, title, outs = None, "、".join(X.cut(q["title"], 16) for q in g if q["title"]) or "现场照片", []
    else:
        block, title, outs = None, re.sub("==", "", X._head(a)), []
    title = re.sub("==", "", title)
    old = _title_shape(model, H)
    top = int(H * .16)
    if old is not None:
        el = copy.deepcopy(old._element)
        sl.shapes._spTree.append(el)
        new = sl.shapes[-1]
        if new.is_placeholder and new._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm") is None and old.width:
            new.left, new.top, new.width, new.height = old.left, old.top, old.width, old.height
        set_par(new.text_frame.paragraphs[0], title)
        for p in list(new.text_frame.paragraphs)[1:]:
            p._p.getparent().remove(p._p)
        size = max([r.font.size.pt for r in new.text_frame.paragraphs[0].runs if r.font.size] or [28])
        if not new.is_placeholder:
            new.left, new.width = min(new.left, int(W * .05)) if (new.left or 0) > W * .3 else new.left, int(W * .88) - min(new.left or 0, int(W * .3))
        new.text_frame.word_wrap = True
        room = (new.width or W * .9) / 12700 / (size * .52)        # letters on a line; two lines at most, else smaller
        if X.A._w(title) > room * 1.05:
            for r in new.text_frame.paragraphs[0].runs:
                r.font.size = Pt(max(14, int(size * max(.55, room / X.A._w(title)))))
        top = max(int((old.top or 0) + (old.height or 0) + H * .02), int(H * .12))
    else:
        tb = sl.shapes.add_textbox(int(W * .05), int(H * .04), int(W * .9), int(H * .09))
        tb.text_frame.text = title
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
    foot = int(H * .055)
    x, w, h = int(W * .05), int(W * .9), H - top - foot - int(H * .03)
    words = [f"{o['label']}：{o['value']}（{o['foot']}）" for o in outs[:4]] + [X.cut(t, 90) for q in g[:1] for t in q["near"][:4]] if a["kind"] != "drawing" and len(g) == 1 else []
    main = int(w * .66) if words else w
    if a["kind"] == "chart" and block.get("points") is None:
        d = CategoryChartData()
        ser = block.get("series") or [{"name": block.get("name") or a["title"], "values": block["values"]}]
        hz = block["chart"] == "hbar"           # PowerPoint draws bars from the bottom up
        o = (lambda v: list(reversed(v))) if hz else list
        d.categories = o(block["categories"])
        for q in ser:
            d.add_series(q["name"], o(q["values"]))
        kind = {"line": T.LINE_MARKERS, "area": T.AREA, "donut": T.DOUGHNUT, "hbar": T.BAR_CLUSTERED, "stacked": T.COLUMN_STACKED, "stacked100": T.COLUMN_STACKED_100, "radar": T.RADAR}.get(block["chart"], T.COLUMN_CLUSTERED)
        ch = sl.shapes.add_chart(kind, x, top, main, h, d).chart
        ch.font.size = Pt(12)
        ch.has_legend = len(ser) > 1 or kind == T.DOUGHNUT
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.has_title = False
        if len(block["categories"]) * len(ser) <= 24:
            ch.plots[0].has_data_labels = True
            ch.plots[0].data_labels.font.size = Pt(11)
    elif a["kind"] == "drawing" and a.get("_shapes"):
        from . import drawing
        drawing.put(sl, a["_plain"], a["_box"], x, top, w, h, a["_from"])
    elif a["kind"] == "chart":
        return None
    else:
        gap = int(W * .02)
        each = (main - gap * (len(g) - 1)) // len(g)
        cap = int(H * .05) if len(g) > 1 else 0
        for i, q in enumerate(g):
            k = min(each / q["w"], (h - cap) / q["h"])
            pw, ph_ = int(q["w"] * k), int(q["h"] * k)
            px, py = x + i * (each + gap) + (each - pw) // 2, top + (h - cap - ph_) // 2
            sl.shapes.add_picture(io.BytesIO(q["blob"]), px, py, pw, ph_)
            if cap:
                _note(sl, px, py + ph_, pw, cap, [X.cut(q["title"], 28)], 12)
    if words:
        _note(sl, x + main + int(W * .02), top, w - main - int(W * .02), h, words, 14)
    _note(sl, x, H - foot, w, foot, ["来源：" + "；".join(dict.fromkeys(X.from_(q) for q in g))], 10)
    return sl


def _title_shape(slide, H):
    t = slide.shapes.title
    if t is not None and t.has_text_frame:
        return t
    top = [x for x in slide.shapes if x.has_text_frame and x.text_frame.text.strip() and (x.top or 0) < H * .16 and x._element.tag.endswith("}sp")]
    size = lambda x: max([r.font.size.pt for p in x.text_frame.paragraphs for r in p.runs if r.font.size] or [0])      # noqa: E731
    return max(top, key=lambda x: (size(x), -(x.top or 0)), default=None)


def _note(slide, x, y, w, h, lines: list[str], size: int) -> None:
    from pptx.util import Pt
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    for i, t in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = t
        r.font.size = Pt(size)
        p.space_after = Pt(8 if size > 11 else 0)


def _put_picture(slide, shape, blob: bytes, whole: bool = False) -> bool:
    """A new photo in the frame of the old one: same place, cropped to the frame, never stretched. whole: a graph or a screenshot is
    shown in full on white, nothing of it cut off."""
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(blob))).convert("RGB")
    except Exception:
        return False
    w, h = shape.width, shape.height
    box = (1400, max(1, int(1400 * h / w)))
    im = ImageOps.pad(im, box, color="white") if whole else ImageOps.fit(im, box)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=86)
    b.seek(0)
    _, rid = slide.part.get_or_add_image_part(b)
    blip = shape._element.blipFill.blip
    blip.rEmbed = rid
    for x in list(blip):                    # effects of the old photo (recolour, svg twin) would show the old one
        blip.remove(x)
    src = shape._element.blipFill.find("{http://schemas.openxmlformats.org/drawingml/2006/main}srcRect")
    if src is not None:
        src.getparent().remove(src)
    return True


def own_words(kind: dict, old: dict, s: dict, names: dict | None = None) -> dict[int, list[str]]:
    """The sentences the team wrote itself, with this project's facts in them, by page."""
    ty = {f["id"]: f["type"] for f in kind["fields"]}
    pairs = [(ty[i], o, s["fields"][i]) for i, o in old["fields"].items() if i in s["fields"] and ty.get(i) not in (None, "number")]
    pairs += [("text", {"show": a}, {"show": b}) for a, b in (names or {}).items() if a and b]
    pairs.sort(key=lambda x: (0 if x[0] in ("text", "code") else 1, -len(str(x[1]["show"]))))
    skip = {p["n"] for p in kind["template"]["pages"] if p["kind"] != "page"}
    out: dict[int, list[str]] = {}
    for w in old.get("words") or []:
        if w["n"] not in skip and len(P.norm(w["text"])) >= 8:
            out.setdefault(w["n"], []).append(swap_text(w["text"], pairs).strip())
    return out


def leftovers(blob: bytes, old: dict, new_words: set[str] = frozenset(), extra: set[str] = frozenset()) -> list[dict]:
    """What of the old project still stands on a slide. A word the new project uses too (the same owner) is not a leftover."""
    d = open_deck(blob)
    names = [x for x in dict.fromkeys(list(old.get("names") or []) + list(extra)) if not any(P.norm(x) in w for w in new_words)]
    dates = {v["value"] for v in old["fields"].values() if isinstance(v["value"], str) and re.fullmatch(r"20\d\d-\d\d-\d\d", v["value"])}
    amounts = [v["value"]["n"] for v in old["fields"].values() if isinstance(v["value"], dict)]
    out = []
    for s in d["slides"]:
        lines = [p for t in s["texts"] for p in t["paras"]] + [c for t in s["tables"] for r in t["rows"] for c in r]
        for ln in lines:
            for x in names:
                if re.search(rf"(?<![A-Za-z0-9]){re.escape(x)}(?![A-Za-z0-9])" if x.isascii() else re.escape(x), ln):
                    out.append({"n": s["n"], "what": x, "line": ln[:120]})
            for m in P.DATE.finditer(ln):
                v = P.date_of(m[0])
                if v in dates and v not in new_words:
                    out.append({"n": s["n"], "what": m[0], "line": ln[:120]})
            for a in amounts:
                if a >= 1000 and f"{a:,.0f}" in ln and P.norm(f"{a:,.0f}") not in " ".join(new_words):
                    out.append({"n": s["n"], "what": f"{a:,.0f}", "line": ln[:120]})
    seen, res = set(), []
    for x in out:
        if (x["n"], x["what"]) not in seen:
            seen.add((x["n"], x["what"]))
            res.append(x)
    return res
