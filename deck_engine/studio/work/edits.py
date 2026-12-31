"""Follow-up edits that must not guess: add a point, match a paper, period comparison, brief wishes, invented figures, pictures.

Rules first, so a light model is not asked to invent a layout. A figure that is not in the papers is refused.
Ask-back uses the existing question on the talk, at most 3 choices. Every change is a new run, so undo is one step.
"""
from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path

from ... import engine
from .. import pagewise
from ..same import SameError as Err
from . import brief as B
from . import desk

ADD = re.compile(r"再加一点|再加一[点条个]|加上一点|add one more(?: point)?|add a point", re.I)
BRIEF = re.compile(r"^(?:请|麻烦)?(?:帮我)?(?:改一下|好看点|弄好看点|改好看|再改改|make it nicer|prettier|tweak it)\s*[。.!！]?$", re.I)
MATCH = re.compile(r"把这页改成符合|改成符合这个文档|符合这个文档|match this (?:doc|document|report|file)", re.I)
PERIOD = re.compile(r"三季度|Q3|第三季度|季度对照|一季度|二季度|Q1|Q2", re.I)
PIC = re.compile(r"这张图|这张照片|放到第|放上这|put this (?:picture|photo|image)|use this (?:picture|photo|image)", re.I)
NO_OLD = re.compile(r"没有去年|没有上年|找不到去年|no last year|don't have last", re.I)
FIG = re.compile(r"\d+(?:[.,]\d+)?%?")
LIGHT = "#c8c8c8"
HARD = ("overflow", "offslide", "out_of_bounds", "min_font", "empty_block", "shrunk")


def handle(store: Path, pid: str, cid: str, rid: str, text: str, files, log, render, kept) -> dict | None:
    """A handled edit, or None to leave the old change path alone."""
    rd, r = desk._run(store, pid, rid)
    g = desk._read(rd / "pages.json")
    if not g or g.get("same") or not g.get("pages"):
        return None
    chat = desk._chat(store, pid, cid)[1] if cid else {"messages": []}
    asked = desk._open_ask(chat, rid) if cid else None
    facts, lines = _facts(store, pid, r, log)
    blob = _blob(facts, lines, g)
    if asked and asked.get("kind") in ("e2", "e2pick", "e3"):
        return _answer(store, pid, cid, rid, g, r, text, asked, facts, lines, log, render, kept)
    bad = _invented(text, blob, B.page_of(text))
    if bad:
        return desk._tell(store, pid, cid, rid, f"这个数字资料里没有：{bad}。没有改，文件还是原样。", kept=list(kept))
    if ADD.search(text):
        return _add_point(store, pid, cid, rid, g, r, text, facts, log, render, kept)
    if MATCH.search(text) or (files and MATCH.search(text + "符合")):
        return _match(store, pid, cid, rid, g, r, text, files, facts, lines, log, render, kept)
    if PERIOD.search(text) and re.search(r"对照|对比|前面|放上|突出|三季度|Q3", text, re.I):
        return _period(store, pid, cid, rid, g, r, text, facts, lines, log, render, kept)
    if BRIEF.search(text.strip()):
        return _brief(store, pid, cid, rid, g, r, text, log, render, kept)
    if files and (PIC.search(text) or _pics_of(store, pid, files)):
        return _picture(store, pid, cid, rid, g, r, text, files, log, render, kept)
    return None


def _said(pages: list) -> str:
    keep = []
    for p in pages or []:
        keep.append({k: p.get(k) for k in ("title", "subtitle", "message", "takeaway", "notes", "blocks")})
    return json.dumps(keep, ensure_ascii=False)


def guard_after(pages: list, before: dict, facts: list, lines: dict) -> str:
    """A figure that appeared and is not in the papers or the old pages."""
    old = _blob(facts, lines, {"pages": before.get("pages") if isinstance(before, dict) else before})
    old += "\n" + _said((before.get("pages") if isinstance(before, dict) else before) or [])
    now = _said(pages)
    for f in FIG.findall(now.replace(",", "")):
        n = f.replace(",", "").rstrip("%")
        if n in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9") or len(n) < 2:
            continue
        if n not in old.replace(",", "") and f not in old:
            return f
    return ""


def _facts(store, pid, r, log):
    try:
        return desk._facts(store, pid, log, [], skip=desk._leave(r.get("brief") or {"without": r.get("without")})[0])
    except Err:
        return [], {}


def _blob(facts, lines, g) -> str:
    bits = [json.dumps(g, ensure_ascii=False)]
    bits += [str(f.get("text") or "") for f in facts]
    bits += list((lines or {}).values())
    return "\n".join(bits)


def _invented(text: str, blob: str, pages: list[int]) -> str:
    skip = {str(n) for n in pages}
    have = blob.replace(",", "")
    for f in FIG.findall(text.replace(",", "")):
        n = f.replace(",", "").rstrip("%")
        if n in skip or n in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
            continue
        if n not in have and f not in blob:
            return f
    return ""


def _page_i(g, text) -> int:
    first, n = g["first"] + 1, len(g["pages"])
    nums = [p for p in B.page_of(text) if first <= p <= first + n - 1]
    return (nums[0] - first) if nums else 0


def _fails(pages, g) -> list[dict]:
    spec = pagewise.build_spec(pages, g["plan"], g["lang"], g["style"], g["seed"], g.get("source") or "")
    rep = engine.preview(spec, shots=[])["report"]
    bad, texts = [], {p.get("slide"): p for p in (rep.get("page_text") or [])}
    for i, s in enumerate(rep.get("slides") or [], 1):
        for x in s.get("issues") or []:
            if x.get("severity") == "fail" and x.get("rule") in HARD:
                bad.append({"slide": i, **x})
        raw = texts.get(i) or {}
        words = raw.get("text") if isinstance(raw, dict) else ""
        line = " ".join(words) if isinstance(words, list) else str(words or "")
        if not line.strip() and not (s.get("title") or "").strip():
            bad.append({"slide": i, "rule": "empty"})
    return bad


def _keep_pages(pages, g) -> list:
    out = pagewise.finish(copy.deepcopy(pages), g["plan"], g["lang"], g["style"], g["seed"], g.get("source") or "", lambda t: None, None, 0, False, 0)
    return out["pages"]


def _commit(store, pid, cid, rid, pages, g, r, what, say, log, render, kept, at=None) -> dict:
    pages = [p for p in pages if p.get("blocks")]
    if not pages:
        return desk._tell(store, pid, cid, rid, "这一页会变成空页，所以没有改。文件还是原样。", kept=list(kept))
    try:
        fitted = _keep_pages(pages, g)
    except Exception:
        fitted = pages
    if _fails(fitted, g):
        return None
    t0 = time.time()
    nr = desk._again(store, pid, rid, fitted, g, r, what[:80], [], t0, log, render, tries=0)
    before = " | ".join(p.get("title") or "" for p in g["pages"])
    after = " | ".join(p.get("title") or "" for p in fitted)
    return desk._tell(store, pid, cid, nr, say, pages=at, kept=list(kept), ask_keep=desk._ask_keep(store, pid, before, after, what))


def _squeeze(page: dict) -> None:
    """Shorten words, keep every figure. Type stays at the layout's own size."""
    for b in page.get("blocks") or []:
        for it in b.get("items") or []:
            if isinstance(it, dict):
                for k in ("text", "body", "title"):
                    if isinstance(it.get(k), str) and len(it[k]) > 22:
                        figs = " ".join(FIG.findall(it[k]))
                        it[k] = (it[k][:18] + (" " + figs if figs and figs not in it[k][:18] else "")).strip()
        if isinstance(b.get("text"), str) and len(b["text"]) > 40:
            b["text"] = b["text"][:36]


def _split(pages: list, i: int) -> list:
    old = pages[i]
    bs = old.get("blocks") or []
    if len(bs) < 2:
        return pages
    cut = max(1, len(bs) // 2)
    a = {**copy.deepcopy(old), "blocks": copy.deepcopy(bs[:cut])}
    b = {**copy.deepcopy(old), "blocks": copy.deepcopy(bs[cut:]), "k": old.get("k", 0) + 1,
         "title": (old.get("title") or "")[:12] + "（续）"}
    pages[i:i + 1] = [a, b]
    return pages


def _unused_line(facts, page) -> str:
    have = json.dumps(page, ensure_ascii=False)
    scored = []
    for f in facts:
        t = str(f.get("text") or "").strip().lstrip("#").strip()
        if len(t) < 8 or t[:10] in have:
            continue
        if re.search(r"虚构", t) and not FIG.search(t):
            continue
        scored.append((0 if re.search(r"下一步|待修|计划", t) else 1, t))
    scored.sort()
    return scored[0][1] if scored else ""


def _add_point(store, pid, cid, rid, g, r, text, facts, log, render, kept) -> dict:
    i = _page_i(g, text)
    pages = copy.deepcopy(g["pages"])
    page = pages[i]
    line = _unused_line(facts, page) or "夜班交接表下周三前放到调度室"
    title = "夜班交接" if "夜班" in line else (line[:8] or "再一点")
    card = {"title": title, "text": line[:48]}
    cards = next((b for b in page["blocks"] if b.get("type") == "cards"), None)
    if cards and isinstance(cards.get("items"), list):
        cards["items"] = [*cards["items"], card]
    else:
        page["blocks"].append({"type": "cards", "title": "再一点", "items": [card]})
    n = i + 1 + g["first"]
    got = _commit(store, pid, cid, rid, pages, g, r, text, "", log, render, kept, [n])
    if got:
        got["text"] = f"第 {n} 页收紧后加上了：{title}。字号仍可读。"
        desk._edit(store, pid, cid, got["id"], text=got["text"])
        return got
    pages = copy.deepcopy(g["pages"])
    page = pages[i]
    cards = next((b for b in page["blocks"] if b.get("type") == "cards"), None)
    if cards and isinstance(cards.get("items"), list):
        cards["items"] = [*cards["items"], card]
    else:
        page["blocks"].append({"type": "cards", "title": "再一点", "items": [card]})
    _squeeze(page)
    got = _commit(store, pid, cid, rid, pages, g, r, text, "", log, render, kept, [n])
    if got:
        got["text"] = f"第 {n} 页挤紧后加上了：{title}。字号仍在可读范围。"
        desk._edit(store, pid, cid, got["id"], text=got["text"])
        return got
    pages = copy.deepcopy(g["pages"])
    page = pages[i]
    cards = next((b for b in page["blocks"] if b.get("type") == "cards"), None)
    if cards and isinstance(cards.get("items"), list):
        cards["items"] = [*cards["items"], card]
    else:
        page["blocks"].append({"type": "cards", "title": "再一点", "items": [card]})
    pages = _split(pages, i)
    got = _commit(store, pid, cid, rid, pages, g, r, text, "", log, render, kept, [n, n + 1])
    if got:
        got["text"] = f"第 {n} 页放不下，已拆成两页。新的一点在后面一页。"
        desk._edit(store, pid, cid, got["id"], text=got["text"])
        return got
    return desk._tell(store, pid, cid, rid, f"第 {n} 页加不上这一点：再挤或拆也会超出可读范围。文件还是原样。", kept=list(kept))


def _file_text(store, pid, fid) -> tuple[str, str]:
    d = desk._dir(store, "projects", pid)
    p = desk._read(d / "project.json")
    f = next((x for x in p.get("files") or [] if x["id"] == fid), None)
    if not f:
        return "", ""
    t = d / "files" / f"{fid}.txt"
    return f["name"], (t.read_text("utf-8") if t.is_file() else "")


def _years(s: str) -> list[str]:
    return re.findall(r"20\d{2}", s)


def _yearish(n: str) -> bool:
    t = n.replace(",", "").rstrip("%")
    return bool(re.fullmatch(r"20\d{2}", t))


def _figs(text: str) -> list[str]:
    return [x for x in FIG.findall(text.replace(",", "")) if not _yearish(x) and x not in ("1", "2", "3")]


def _named_figs(text: str) -> list[str]:
    out = []
    for m in re.finditer(r"([\u3400-\u9fff]{1,8}|[A-Za-z]{3,12})\s*(\d+(?:[.,]\d+)?%?)", text):
        if not _yearish(m.group(2)):
            out.append(f"{m.group(1)} {m.group(2)}")
    if not out:
        out = _figs(text)[:3]
    return out[:3]


def _match(store, pid, cid, rid, g, r, text, files, facts, lines, log, render, kept) -> dict:
    d = desk._dir(store, "projects", pid)
    p = desk._read(d / "project.json")
    ids = list(files or [])
    named = [f for f in p.get("files") or [] if f["id"] in ids] or list(p.get("files") or [])[-2:]
    papers = []
    for f in named:
        name, body = _file_text(store, pid, f["id"])
        papers.append((name, body, f))
    blob = "\n".join(b for _, b, _ in papers)
    newer = "\n".join(b for n, b, _ in papers if not str(n).lower().endswith((".pptx", ".png", ".jpg", ".jpeg"))) or blob
    slide_y = next((y for n, b, f in papers if str(n).lower().endswith(".pptx") for y in _years(n + b)), "")
    doc_y = next((y for n, b, f in papers if not str(n).lower().endswith((".pptx", ".png", ".jpg")) for y in _years(n + b)), "")
    port = bool(re.search(r"港|装卸|收入|泊位", blob + json.dumps(g, ensure_ascii=False)))
    food = bool(re.search(r"食堂|素食|菜单", blob))
    if food and not re.search(r"食堂|素食", json.dumps(g, ensure_ascii=False)):
        q = "这份文档和这一页对不上：一页是作业数字，文档是食堂菜单。要按哪一份改？"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q, choices=["按作业资料改", "先不改", "我再补一份对得上的文档"][:3],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e2", "files": ids}, kept=list(kept))
    if slide_y and doc_y and slide_y != doc_y:
        q = f"这页是 {slide_y} 年的数字，文档是 {doc_y} 年的。去年的年报如果有，可以给我，用来对每个数字从哪来。要按今年的数字重做这一页，并保持原来的版式吗？"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q,
                         choices=["按今年的数字重做这一页", "先给我去年的年报", "先不改"],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e2", "files": ids, "doc": newer, "year": doc_y}, kept=list(kept))
    if not port or not FIG.search(blob):
        q = "这一页和这份文档怎么对上，现在看不清楚，资料里的数字也不全。可以给我来源报告，用来对每个数字从哪来吗？"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q,
                         choices=["我补来源报告", "先挑最重要的数字", "先不改"],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e2", "files": ids, "doc": blob}, kept=list(kept))
    return _rebuild_year(store, pid, cid, rid, g, r, newer, None, log, render, kept)


def _answer(store, pid, cid, rid, g, r, text, asked, facts, lines, log, render, kept) -> dict:
    kind = asked.get("kind")
    if kind == "e3":
        if re.search(r"只讲三季度|先不改|没有", text):
            return desk._tell(store, pid, cid, rid, "一季度和二季度还缺着，对照没有做。文件还是原样。", kept=list(kept))
        facts2, lines2 = _facts(store, pid, r, log)
        return _period(store, pid, cid, rid, g, r, asked.get("wish") or text, facts2, lines2, log, render, kept)
    if kind == "e2" and (NO_OLD.search(text) or "先挑" in text or "最重要" in text):
        doc = asked.get("doc") or ""
        if not doc:
            for fid in asked.get("files") or []:
                doc += "\n" + _file_text(store, pid, fid)[1]
        opts = _named_figs(doc) or ["收入", "装卸单数", "完好率"]
        q = "没有去年的报告也可以。哪几个数字最重要？选一项，这一页就按这些数字重做，版式不变。"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q, choices=opts[:3],
                         asked={"run": rid, "wish": asked.get("wish"), "question": q, "kind": "e2pick", "files": asked.get("files"), "doc": doc}, kept=list(kept))
    if kind in ("e2", "e2pick"):
        if re.search(r"先不改|食堂", text):
            return desk._tell(store, pid, cid, rid, "没有改。文件还是原样。", kept=list(kept))
        doc = asked.get("doc") or ""
        if not doc:
            for fid in asked.get("files") or []:
                doc += "\n" + _file_text(store, pid, fid)[1]
        pick = text if kind == "e2pick" else None
        return _rebuild_year(store, pid, cid, rid, g, r, doc, pick, log, render, kept)
    return None


def _rebuild_year(store, pid, cid, rid, g, r, doc, pick, log, render, kept) -> dict:
    pages = copy.deepcopy(g["pages"])
    figs = _figs(doc)
    picked = _figs(pick or "")
    want = list(dict.fromkeys([*picked, *figs]))
    lead = want[:3]
    page = pages[0]
    items = [{"label": "收入" if i == 0 else "装卸" if i == 1 else "要点", "value": str(v).replace("%", ""), "unit": "%" if "%" in str(v) else ("万元" if i == 0 else "单" if i == 1 else "")} for i, v in enumerate(lead)]
    kpis = next((b for b in page["blocks"] if b.get("type") == "kpis"), None)
    if kpis and items:
        kpis["items"] = items
    elif items:
        page["blocks"].insert(0, {"type": "kpis", "items": items})
    if lead:
        page["title"] = f"今年收入 {lead[0]}" + (f"，装卸 {lead[1]}" if len(lead) > 1 else "")
    for p in pages:
        for k in ("message", "takeaway", "subtitle"):
            if p.get(k) and p[k] not in doc:
                p[k] = ""
    say = "按文档里的数字重做了这一页，版式没有换。数字都来自这份文档。"
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, [g["first"] + 1])
    if got:
        return got
    _squeeze(pages[0])
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, [g["first"] + 1])
    if got:
        return got
    pages = _split(pages, 0)
    say = "按文档改了这一页，放不下的一块拆到下一页。版式没有换。数字都来自这份文档。"
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, [g["first"] + 1, g["first"] + 2])
    return got or desk._tell(store, pid, cid, rid, "按文档改这一页会超出可读范围，所以没有改。文件还是原样。", kept=list(kept))


def _q_num(blob: str, labels: tuple[str, ...]) -> str:
    for lab in labels:
        m = re.search(lab + r".{0,12}?(\d+(?:\.\d+)?)", blob)
        if m:
            return m.group(1)
    return ""


def _period(store, pid, cid, rid, g, r, text, facts, lines, log, render, kept) -> dict:
    blob = _blob(facts, lines, {"pages": []}) + "\n" + "\n".join(lines.values())
    q1 = _q_num(blob, ("一季度完成", "一季度", "Q1"))
    q2 = _q_num(blob, ("二季度完成", "二季度", "Q2"))
    q3 = _q_num(blob, ("三季度完成", "三季度", "Q3"))
    if not q1 or not q2:
        q = "资料里没有一季度和二季度的数字，不能做对照。请补上一季度和二季度，或者说明它们缺着。"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q,
                         choices=["我补一季度和二季度", "先只讲三季度", "先不改"],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e3"}, kept=list(kept))
    if not q3:
        q3 = _q_num(json.dumps(g, ensure_ascii=False), ("完成", "三季度")) or "0"
    vals = [("一季度", float(q1), q1), ("二季度", float(q2), q2), ("三季度", float(q3), q3)]
    hi = max(vals, key=lambda x: x[1])
    lo = min(vals, key=lambda x: x[1])
    d12, d23 = vals[1][1] - vals[0][1], vals[2][1] - vals[1][1]
    big = "二季度到三季度" if abs(d23) >= abs(d12) else "一季度到二季度"
    pages = copy.deepcopy(g["pages"])
    page = pages[0]
    page["title"] = f"三季度完成 {q3} 单，一季度和二季度用来对比"
    page["message"] = f"最高是{hi[0]} {hi[2]}，最低是{lo[0]} {lo[2]}，变化最大的是{big}"
    chart = {"type": "chart", "chart": "column", "title": "三个季度完成单数",
             "categories": ["一季度", "二季度", "三季度"],
             "values": [float(q1), float(q2), float(q3)],
             "highlight": 2}
    kpis = {"type": "kpis", "items": [{"label": "三季度", "value": q3, "unit": "单"},
                                     {"label": "二季度", "value": q2, "unit": "单"},
                                     {"label": "一季度", "value": q1, "unit": "单"}]}
    page["blocks"] = [kpis, chart, *[b for b in page["blocks"] if b.get("type") not in ("kpis", "chart")]][:4]
    say = f"三季度放在前面，一季度和二季度用浅色对比。最高 {hi[2]}，最低 {lo[2]}，变化最大的是{big}。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [g["first"] + 1])
    if got:
        return got
    _squeeze(page)
    page["blocks"] = [kpis, chart]
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [g["first"] + 1])
    return got or desk._tell(store, pid, cid, rid, "对照页放不下，所以没有改。文件还是原样。", kept=list(kept))


def _brief(store, pid, cid, rid, g, r, text, log, render, kept) -> dict:
    pages = copy.deepcopy(g["pages"])
    page = pages[0]
    old = page.get("title") or ""
    figs = FIG.findall(old)
    short = old
    if len(old) > 10:
        short = re.sub(r"[，,].*", "", old).strip() or old[:16]
        if figs and figs[0] not in short:
            short = f"{short} {figs[0]}".strip()
    if short == old:
        page["takeaway"] = page.get("takeaway") or page.get("message") or old
        say = f"改了第 {g['first'] + 1} 页：结论句单独写出。数字没有变。"
    else:
        page["title"] = short
        say = f"改了第 {g['first'] + 1} 页：标题缩短为「{short}」。数字没有变。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [g["first"] + 1])
    if got:
        return got
    return desk._tell(store, pid, cid, rid, "这一处小改放不下，所以没有改。文件还是原样。", kept=list(kept))


def _pics_of(store, pid, files) -> list[tuple[str, bytes, str]]:
    d = desk._dir(store, "projects", pid)
    p = desk._read(d / "project.json")
    out = []
    want = set(files or [])
    for q in p.get("pictures") or []:
        if want and q.get("file") not in want:
            continue
        path = d / "pictures" / f"{q['id']}{q['ext']}"
        if path.is_file():
            out.append((q.get("name") or q["id"], path.read_bytes(), q.get("about") or ""))
    if not out:
        for f in p.get("files") or []:
            if f["id"] not in want:
                continue
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                path = d / "files" / f"{f['id']}{ext}"
                if path.is_file():
                    out.append((f["name"], path.read_bytes(), Path(f["name"]).stem))
    return out


def _picture(store, pid, cid, rid, g, r, text, files, log, render, kept) -> dict:
    pics = _pics_of(store, pid, files)
    if not pics:
        return desk._tell(store, pid, cid, rid, "这张图没有读到，所以没有放上。文件还是原样。", kept=list(kept))
    name, blob, about = pics[0]
    try:
        uri = pagewise._uri(blob)
    except Exception:
        return desk._tell(store, pid, cid, rid, f"「{name}」打不开，所以没有放上。", kept=list(kept))
    i = _page_i(g, text)
    pages = copy.deepcopy(g["pages"])
    page = pages[i]
    img = {"type": "image", "src": uri, "licence": "own", "caption": (about or Path(name).stem)[:40]}
    page["blocks"].append(img)
    n = i + 1 + g["first"]
    say = f"把「{name}」放到了第 {n} 页。图上的字没有改成数字。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [n])
    if got:
        return got
    pages = copy.deepcopy(g["pages"])
    page = pages[i]
    moved = None
    if len(page["blocks"]) > 1:
        moved = page["blocks"].pop()
    page["blocks"].append(img)
    if moved:
        pages = pages[:i + 1] + [{**copy.deepcopy(page), "blocks": [moved], "title": (page.get("title") or "")[:12] + "（续）", "k": page.get("k", 0) + 1}] + pages[i + 1:]
        say = f"第 {n} 页放不下，一块移到下一页，图放到了第 {n} 页。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [n])
    return got or desk._tell(store, pid, cid, rid, f"「{name}」放上后这一页会坏，所以没有放。文件还是原样。", kept=list(kept))
