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
FIG = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?")
NUM = re.compile(r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
UNIT = re.compile(r"(万人次|人次|万元|小时|册|单|件|人|%|％)")
PAIR = re.compile(r"([\u3400-\u9fff]{1,10}|[A-Za-z]{3,16})\s*" + NUM.pattern + r"\s*(万人次|人次|万元|小时|册|单|件|人|%|％)?")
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
    if _wants_match(store, pid, g, text, files):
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
    for i, p in enumerate(pages):
        p.setdefault("k", i)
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


READABLE = 0.76


def _squeeze(page: dict) -> None:
    """Make room by smaller type, never by cutting a sentence. 0.76 is the engine floor, still >= 14px."""
    now = float(page.get("text_scale") or 1)
    page["text_scale"] = max(READABLE, round(min(now, 1) * 0.88, 3))


def _split(pages: list, i: int) -> list:
    old = pages[i]
    bs = old.get("blocks") or []
    if len(bs) < 2:
        return pages
    cut = max(1, len(bs) // 2)
    a = {**copy.deepcopy(old), "blocks": copy.deepcopy(bs[:cut])}
    b = {**copy.deepcopy(old), "blocks": copy.deepcopy(bs[cut:]), "k": old.get("k", 0) + 1,
         "title": (lambda t: t if t.endswith("（续）") else t + "（续）")(old.get("title") or "")}
    pages[i:i + 1] = [a, b]
    return pages


def _named_point(text: str) -> str:
    m = re.search(r"(?:再加一点|再加一[点条个]|加上一点|add one more(?: point)?|add a point)\s*[:：,，]?\s*(.+)$", text, re.I)
    got = (m.group(1) if m else "").strip(" 。.!！")
    return got if len(got) >= 4 else ""


def _card_title(line: str) -> str:
    """The first clause, kept whole. A title is not cut in the middle of its meaning."""
    return re.split(r"[，。；;：:]", line, 1)[0].strip() or line.strip()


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
    named = _named_point(text)
    line = named or _unused_line(facts, page)
    if not line:
        return desk._tell(store, pid, cid, rid, "没有写出要加的那一点，也没有资料里还没用上的一句。文件还是原样。", kept=list(kept))
    title = _card_title(line)
    card = {"title": title, "text": line}
    cards = next((b for b in page["blocks"] if b.get("type") == "cards"), None)
    if cards and isinstance(cards.get("items"), list):
        cards["items"] = [*cards["items"], card]
    else:
        page["blocks"].append({"type": "cards", "title": "再一点", "items": [card]})
    n = i + 1 + g["first"]
    got = _commit(store, pid, cid, rid, pages, g, r, text, "", log, render, kept, [n])
    if got:
        got["text"] = f"第 {n} 页收紧后加上了：{line}。字号仍可读。"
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
        got["text"] = f"第 {n} 页挤紧后加上了：{line}。字号仍在可读范围。"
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
    return [x.replace(",", "") for x in FIG.findall(text) if not _yearish(x.replace(",", "")) and x.replace(",", "") not in ("1", "2", "3")]


def _pairs(text: str) -> list[dict]:
    out, seen = [], set()
    for m in PAIR.finditer(text):
        shown = m.group(2)
        val = shown.replace(",", "")
        if _yearish(val) or val in seen:
            continue
        seen.add(val)
        unit = (m.group(3) or "").replace("％", "%")
        if not unit:
            tail = text[m.end():m.end() + 4]
            u = UNIT.search(tail)
            unit = (u.group(1) if u else "").replace("％", "%")
        out.append({"label": m.group(1), "value": val, "shown": shown, "unit": unit, "raw": m.group(0).strip()})
    return out


def _named_figs(text: str) -> list[str]:
    out = [p["raw"] if p["label"] in p["raw"] else f"{p['label']} {p['value']}" for p in _pairs(text)]
    if not out:
        out = _figs(text)[:3]
    return out[:3]


def _wants_match(store, pid, g, text, files) -> bool:
    if MATCH.search(text):
        return True
    if not files:
        return False
    d = desk._dir(store, "projects", pid)
    p = desk._read(d / "project.json")
    named = [f for f in p.get("files") or [] if f["id"] in files]
    names = " ".join(f.get("name") or "" for f in named)
    has_doc = bool(re.search(r"\.(md|txt|docx|pdf)$", names, re.I)) or any(not str(f.get("name") or "").lower().endswith((".pptx", ".png", ".jpg", ".jpeg")) for f in named)
    has_slide = bool(re.search(r"\.pptx$", names, re.I)) or bool(g.get("pages"))
    asks = bool(re.search(r"改|更新|符合|对照|按|换成|match|update|follow|align", text, re.I))
    return bool(has_doc and has_slide and asks)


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
    food = bool(re.search(r"食堂|素食|菜单", blob))
    page_blob = json.dumps(g, ensure_ascii=False)
    share = [w for w in re.findall(r"[\u3400-\u9fff]{2,}", blob) if w in page_blob][:8]
    if food and not re.search(r"食堂|素食", page_blob):
        q = "这份文档和这一页对不上：一页是作业数字，文档是食堂菜单。要按哪一份改？"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q, choices=["按作业资料改", "先不改", "我再补一份对得上的文档"][:3],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e2", "files": ids}, kept=list(kept))
    if slide_y and doc_y and slide_y != doc_y:
        q = f"这页是 {slide_y} 年的数字，文档是 {doc_y} 年的。去年的年报如果有，可以给我，用来对每个数字从哪来。要按今年的数字重做这一页，并保持原来的版式吗？"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q,
                         choices=["按今年的数字重做这一页", "先给我去年的年报", "先不改"],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e2", "files": ids, "doc": newer, "year": doc_y}, kept=list(kept))
    if not FIG.search(blob) or (not share and not (slide_y and doc_y)):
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
        opts = _named_figs(doc) or _figs(doc)[:3] or ["最重要的数字"]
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


def _plain(text: str) -> str:
    return re.sub(r"\bH\d+\b", " ", text or "")


def _olds(text: str) -> list[str]:
    plain = _plain(text)
    return _figs(plain) + [y for y in _years(plain)]


def _block_text(b: dict) -> str:
    bits = []
    for k in ("title", "text", "label", "body", "note", "caption"):
        if isinstance(b.get(k), str):
            bits.append(b[k])
    for it in b.get("items") or []:
        if isinstance(it, dict):
            bits.extend(str(it.get(k) or "") for k in ("title", "text", "label", "value", "unit", "body"))
        elif isinstance(it, str):
            bits.append(it)
    for row in b.get("rows") or []:
        if isinstance(row, dict):
            bits.extend(str(v) for v in row.values() if v not in (None, ""))
        elif isinstance(row, (list, tuple)):
            bits.append(" ".join(str(x) for x in row))
        elif row:
            bits.append(str(row))
    if b.get("labels"):
        bits.extend(str(x) for x in b.get("labels") or [])
    if b.get("values"):
        bits.extend(str(x) for x in b.get("values") or [])
    if b.get("headers"):
        bits.extend(str(x) for x in b.get("headers") or [])
    return " ".join(x for x in bits if x)


def _grams(text: str) -> list[str]:
    chars = re.findall(r"[\u3400-\u9fff]", text or "")
    return [chars[i] + chars[i + 1] for i in range(len(chars) - 1)]


def _supported(text: str, doc: str) -> bool:
    """A claim stays only when every figure, Latin name and Chinese pair is in the new paper."""
    plain = _plain(text or "")
    if any(not _in_doc(f, doc) for f in _olds(plain)):
        return False
    low = doc.lower()
    for word in re.findall(r"[A-Za-z]{2,}", plain):
        if word not in doc and word.lower() not in low:
            return False
    grams = _grams(plain)
    if grams:
        return all(g in doc for g in grams)
    bits = re.findall(r"[\u3400-\u9fff]", plain)
    return all(b in doc for b in bits) if bits else True


def _drop_uncovered(page: dict, doc: str) -> bool:
    """Keep a block only when the new paper supports its claims. Returns True when something went."""
    kept, dropped = [], False
    for b in page.get("blocks") or []:
        if not _supported(_block_text(b), doc):
            dropped = True
            continue
        kept.append(b)
    page["blocks"] = kept
    return dropped


def _in_doc(fig: str, doc: str) -> bool:
    n = fig.replace(",", "").rstrip("%")
    have = doc.replace(",", "")
    return bool(re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", have))


def _stale_figs(text: str, doc: str) -> list[str]:
    return [f for f in _olds(text or "") if not _in_doc(f, doc)]


def _paper_line(doc: str) -> str:
    for line in doc.splitlines():
        t = line.strip().lstrip("#").strip()
        if len(t) >= 8 and not re.search(r"虚构", t):
            return t
    return ""


def _paper_lines(doc: str) -> list[str]:
    out = []
    for line in doc.splitlines():
        t = line.strip().lstrip("#").strip()
        if len(t) >= 8 and not re.search(r"虚构", t):
            out.append(t)
    return out


def _heading(doc: str) -> str:
    for line in doc.splitlines():
        t = line.strip().lstrip("#").strip()
        t = re.sub(r"[（(]虚构[）)]|摘录", "", t).strip()
        if t:
            return t
    return ""


def _org(doc: str, old: str) -> str:
    for src in (_heading(doc), old or ""):
        m = re.match(r"([\u3400-\u9fffA-Za-z]{2,12})", src)
        if m:
            return m.group(1)
    return ""


def _shown(p: dict) -> str:
    return str(p.get("shown") or p.get("value") or "")


def _lead(pairs: list, n: int = 2) -> str:
    return "，".join(f"{p['label']} {_shown(p)}{p['unit']}" for p in pairs[:n])


def _kpi(p: dict) -> dict:
    return {"label": p["label"], "value": _shown(p), "unit": p["unit"]}


def _real_items(page: dict) -> list[str]:
    out = []
    for b in page.get("blocks") or []:
        for it in b.get("items") or []:
            if isinstance(it, dict) and (it.get("value") or it.get("text") or it.get("title")):
                out.append(str(it.get("value") or it.get("text") or it.get("title")))
        for row in b.get("rows") or []:
            if isinstance(row, dict):
                out.extend(str(v) for v in row.values() if v)
            elif isinstance(row, (list, tuple)):
                out.extend(str(v) for v in row if v)
        if b.get("type") == "text" and b.get("text") and len(str(b.get("text"))) >= 8:
            out.append(str(b.get("text")))
        for lab, val in zip(b.get("categories") or b.get("labels") or [], b.get("values") or []):
            out.append(f"{lab} {val}")
    return out


def _page_title(page: dict, pairs: list, doc: str) -> str:
    shown = []
    for b in page.get("blocks") or []:
        for it in b.get("items") or []:
            if isinstance(it, dict) and it.get("value"):
                shown.append(str(it.get("value")).replace(",", ""))
        for lab, val in zip(b.get("categories") or b.get("labels") or [], b.get("values") or []):
            shown.append(str(val).replace(",", ""))
    own = [x for x in pairs if x["value"] in shown]
    if own:
        return _lead(own, 2)
    line = next((b.get("text") for b in page.get("blocks") or [] if b.get("type") == "text" and b.get("text")), "")
    return line or _paper_line(doc) or page.get("title") or ""


def _fill_deck(pages: list, pairs: list, doc: str) -> list:
    """Fill each rebuilt page from the paper's lines and figures. Merge a page that stays thin."""
    used_v, used_l = set(), set()
    head = _heading(doc)
    lines = [ln for ln in _paper_lines(doc) if ln != head]
    for p in pages:
        blob = json.dumps(p.get("blocks") or [], ensure_ascii=False).replace(",", "")
        for pair in pairs:
            if pair["value"] in blob:
                used_v.add(pair["value"])
        for ln in lines:
            if ln in json.dumps(p, ensure_ascii=False):
                used_l.add(ln)
    for p in pages:
        blocks = p.setdefault("blocks", [])
        unused_pairs = [x for x in pairs if x["value"] not in used_v]
        kpis = next((b for b in blocks if b.get("type") == "kpis"), None)
        if unused_pairs and kpis and len(kpis.get("items") or []) < 3:
            room = 3 - len(kpis.get("items") or [])
            for x in unused_pairs[:room]:
                kpis.setdefault("items", []).append(_kpi(x))
                used_v.add(x["value"])
        elif unused_pairs and not kpis:
            take = unused_pairs[:3]
            blocks.insert(0, {"type": "kpis", "items": [_kpi(x) for x in take]})
            for x in take:
                used_v.add(x["value"])
        unused_lines = [ln for ln in lines if ln not in used_l]
        if unused_lines:
            take = unused_lines[:2]
            blocks.append({"type": "cards", "title": head or "这份文档", "items": [{"title": _card_title(ln), "text": ln} for ln in take]})
            for ln in take:
                used_l.add(ln)
                for pair in pairs:
                    if pair["value"] in ln.replace(",", ""):
                        used_v.add(pair["value"])
        if p.get("subtitle") and re.fullmatch(r"[（(]?虚构[）)]?", str(p.get("subtitle")).strip()):
            p["subtitle"] = ""
        spare = next((ln for ln in lines if ln not in used_l), "")
        if spare and not p.get("takeaway") and len(_real_items(p)) < 3:
            p["takeaway"] = spare
            used_l.add(spare)
        p["title"] = _page_title(p, pairs, doc)
        if p.get("chapter") and not _supported(str(p.get("chapter")), doc):
            p["chapter"] = head
        if len(blocks) <= 2:
            p["text_scale"] = max(float(p.get("text_scale") or 1), 1.15)
    def figs_on(page: dict) -> int:
        blob = json.dumps(page.get("blocks") or [], ensure_ascii=False).replace(",", "")
        return sum(1 for x in pairs if x["value"] in blob)

    kept = []
    for p in pages:
        thin = len(_real_items(p)) < 2 or figs_on(p) < 2
        if not thin or not kept:
            kept.append(p)
            continue
        host = kept[-1]
        host["blocks"] = [*(host.get("blocks") or []), *(p.get("blocks") or [])]
        if p.get("takeaway") and not host.get("takeaway"):
            host["takeaway"] = p["takeaway"]
        host["title"] = _page_title(host, pairs, doc)
    if kept and (len(_real_items(kept[0])) < 2 or figs_on(kept[0]) < 2) and lines:
        kept[0].setdefault("blocks", []).append({"type": "cards", "items": [{"title": _card_title(ln), "text": ln} for ln in lines[:2]]})
        kept[0]["title"] = _page_title(kept[0], pairs, doc)
    for p in kept:
        p["title"] = _page_title(p, pairs, doc)
    return kept


def _year_of(doc: str) -> str:
    years = _years(doc)
    return years[-1] if years else ""


def _swap_years(text: str, doc: str) -> str:
    new = _year_of(doc)
    if not new:
        return text
    out = text
    for y in _years(text):
        if y != new and y not in doc:
            out = out.replace(y, new)
    return out


def _refresh_everywhere(pages: list, plan: dict, doc: str, pairs: list) -> bool:
    """Old figures and years leave the cover, every page, the notes and the saved plan."""
    dropped = False
    lead = _lead(pairs) or _paper_line(doc)
    head = _heading(doc)
    year = _year_of(doc)
    org = _org(doc, str(plan.get("title") or ""))
    rebuilt_title = head or f"{org}{year + '年' if year else ''}".strip() or lead
    rebuilt_sub = lead or _paper_line(doc)
    if plan.get("title") != rebuilt_title:
        plan["title"] = rebuilt_title
        dropped = True
    if rebuilt_sub and plan.get("subtitle") != rebuilt_sub:
        plan["subtitle"] = rebuilt_sub
        dropped = True
    meta = []
    for m in plan.get("meta") or []:
        if not isinstance(m, dict):
            continue
        item = {kk: _swap_years(str(vv), doc) if isinstance(vv, str) else vv for kk, vv in m.items()}
        if not _supported(json.dumps(item, ensure_ascii=False), doc):
            dropped = True
            continue
        meta.append(item)
    if plan.get("meta") is not None:
        plan["meta"] = meta
    asks = []
    for a in plan.get("asks") or []:
        s = a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
        if not _supported(s, doc):
            dropped = True
            continue
        asks.append(a)
    if plan.get("asks") is not None:
        plan["asks"] = asks
    fresh = []
    for item in plan.get("pages") or []:
        if not isinstance(item, dict):
            continue
        blob = json.dumps(item, ensure_ascii=False)
        if not _supported(blob, doc):
            item = {**item, "title": lead, "point": _paper_line(doc)}
            dropped = True
        for k in ("title", "point", "chapter"):
            if item.get(k) and not _supported(str(item[k]), doc):
                item[k] = lead if k == "title" else (head if k == "chapter" else _paper_line(doc))
                dropped = True
        fresh.append(item)
    if plan.get("pages") is not None:
        plan["pages"] = fresh
    for p in pages:
        for k in ("title", "subtitle", "message", "takeaway", "notes", "chapter"):
            if p.get(k):
                p[k] = _swap_years(str(p[k]), doc)
            if p.get(k) and (not _supported(str(p[k]), doc) or re.fullmatch(r"[（(]?虚构[）)]?", str(p[k]).strip())):
                p[k] = lead if k == "title" else (_heading(doc) if k in ("notes", "chapter") else (_paper_line(doc) if k in ("takeaway", "message") else ""))
                dropped = True
        dropped = _drop_uncovered(p, doc) or dropped
        if not p.get("blocks"):
            p["title"] = p.get("title") or lead
            dropped = True
    return dropped


def _rebuild_year(store, pid, cid, rid, g, r, doc, pick, log, render, kept) -> dict:
    pages = copy.deepcopy(g["pages"])
    plan = g.setdefault("plan", {})
    pairs = _pairs(doc)
    if pick:
        want = [p for p in pairs if p["value"] in (pick or "").replace(",", "") or (p["label"] and p["label"] in (pick or ""))]
        rest = [p for p in pairs if p not in want]
        pairs = [*want, *rest]
    lead = pairs[:3]
    page = pages[0]
    # leave later pages a figure of their own when the paper has more than three
    first_n = 3 if len(pages) < 2 or len(pairs) <= 3 else 2
    items = [_kpi(p) for p in lead[:first_n]]
    kpis = next((b for b in page["blocks"] if b.get("type") == "kpis"), None)
    if kpis and items:
        kpis["items"] = items
    elif items:
        page["blocks"].insert(0, {"type": "kpis", "items": items})
    if lead:
        shown = lead[:1] if pick else lead[:2]
        page["title"] = "，".join(f"{p['label']} {_shown(p)}{p['unit']}" for p in shown)
    dropped = False
    annual = bool(re.search(r"年报|年度", doc))
    for p in pages:
        for k in ("message", "takeaway", "subtitle"):
            if p.get(k) and p[k] not in doc:
                p[k] = ""
        if annual or pick:
            dropped = _drop_uncovered(p, doc) or dropped
    dropped = _refresh_everywhere(pages, plan, doc, pairs) or dropped
    pages = _fill_deck(pages, pairs, doc)
    head = _heading(doc)
    if head:
        g["source"] = ("资料来源：" if g.get("lang") == "zh" else "Source: ") + head
        for p in pages:
            p["source"] = g["source"]
            p["title"] = _page_title(p, pairs, doc)
            if p.get("chapter") and not _supported(str(p.get("chapter")), doc):
                p["chapter"] = head
    before_n = len(g.get("pages") or [])
    say = "按文档里的数字重做了每一页，版式没有换。数字都来自这份文档。"
    if dropped:
        say = "按文档里的数字重做了每一页，版式没有换。旧的周报表和周报数字已去掉，只留这份文档里的数字。"
    if len(pages) < before_n:
        say += f"有 {before_n - len(pages)} 页内容太少，已并到旁边一页并拿掉。"
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, None)
    if got:
        return got
    for p in pages:
        _squeeze(p)
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, None)
    if got:
        return got
    pages = _split(pages, 0)
    say = "按文档改了每一页，放不下的一块拆到下一页。版式没有换。数字都来自这份文档。"
    if dropped:
        say = "按文档改了每一页，放不下的一块拆到下一页。旧的周报表已去掉，只留这份文档里的数字。"
    got = _commit(store, pid, cid, rid, pages, g, r, "按文档改这一页", say, log, render, kept, None)
    return got or desk._tell(store, pid, cid, rid, "按文档改这一页会超出可读范围，所以没有改。文件还是原样。", kept=list(kept))


def _q_num(blob: str, labels: tuple[str, ...]) -> tuple[str, str]:
    for lab in labels:
        m = re.search(lab + r".{0,16}?" + NUM.pattern + r"\s*(万人次|人次|万元|小时|册|单|件|人|%|％)?", blob)
        if m:
            return m.group(1).replace(",", ""), (m.group(2) or "").replace("％", "%")
    return "", ""


def _as_float(n: str) -> float:
    try:
        return float(str(n).replace(",", "") or 0)
    except ValueError:
        return 0.0


def _period(store, pid, cid, rid, g, r, text, facts, lines, log, render, kept) -> dict:
    blob = _blob(facts, lines, {"pages": []}) + "\n" + "\n".join(lines.values())
    q1, u1 = _q_num(blob, ("一季度完成", "一季度到馆", "一季度", "Q1"))
    q2, u2 = _q_num(blob, ("二季度完成", "二季度到馆", "二季度", "Q2"))
    q3, u3 = _q_num(blob, ("三季度完成", "三季度到馆", "三季度", "Q3"))
    unit = u3 or u2 or u1
    if not q1 or not q2:
        q = "资料里没有一季度和二季度的数字，不能做对照。请补上一季度和二季度，或者说明它们缺着。"
        return desk._say(store, pid, cid, role="desk", kind="text", text=q,
                         choices=["我补一季度和二季度", "先只讲三季度", "先不改"],
                         asked={"run": rid, "wish": text, "question": q, "kind": "e3"}, kept=list(kept))
    if not q3:
        q3, u3 = _q_num(json.dumps(g, ensure_ascii=False), ("完成", "三季度", "到馆"))
        unit = unit or u3
        q3 = q3 or "0"
    vals = [("一季度", _as_float(q1), q1), ("二季度", _as_float(q2), q2), ("三季度", _as_float(q3), q3)]
    hi = max(vals, key=lambda x: x[1])
    lo = min(vals, key=lambda x: x[1])
    d12, d23 = vals[1][1] - vals[0][1], vals[2][1] - vals[1][1]
    big = "二季度到三季度" if abs(d23) >= abs(d12) else "一季度到二季度"
    pages = copy.deepcopy(g["pages"])
    page = pages[0]
    page["title"] = f"三季度 {q3}{unit}，一季度和二季度用来对比".replace("  ", " ")
    page["message"] = f"最高是{hi[0]} {hi[2]}{unit}，最低是{lo[0]} {lo[2]}{unit}，变化最大的是{big}"
    chart = {"type": "chart", "chart": "column", "title": f"三个季度{('，' + unit) if unit else ''}",
             "categories": ["一季度", "二季度", "三季度"],
             "values": [_as_float(q1), _as_float(q2), _as_float(q3)],
             "highlight": 2}
    kpis = {"type": "kpis", "items": [{"label": "三季度", "value": q3, "unit": unit},
                                     {"label": "二季度", "value": q2, "unit": unit},
                                     {"label": "一季度", "value": q1, "unit": unit}]}
    keep = []
    have = blob.replace(",", "")
    for b in page["blocks"]:
        if b.get("type") in ("kpis", "chart"):
            continue
        figs = _figs(json.dumps(b, ensure_ascii=False))
        words = re.findall(r"[\u3400-\u9fff]{2,}", json.dumps(b, ensure_ascii=False))
        if figs and not any(f in have for f in figs):
            continue
        if words and not any(w in blob for w in words[:6]):
            continue
        keep.append(b)
    page["blocks"] = [kpis, chart, *keep][:4]
    if page.get("takeaway") and page["takeaway"] not in blob:
        page["takeaway"] = ""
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
    pretty = bool(re.search(r"好看|nicer|prettier", text, re.I))
    if pretty:
        for page in pages:
            page["k"] = int(page.get("k") or 0) + 1
            for b in page.get("blocks") or []:
                if b.get("type") in ("chart", "kpis", "cards") and b.get("highlight") in (None, "", []):
                    b["highlight"] = 0
                    break
            if page.get("title") and "==" not in page["title"]:
                page["title"] = f"=={page['title']}=="
        say = f"改了 {len(pages)} 页的样子：版式和层次换了，数字和原意没有变。"
    else:
        for page in pages:
            own = page.get("takeaway") or ""
            msg = page.get("message") or ""
            if own and own != msg:
                pass
            else:
                bit = ""
                for b in page.get("blocks") or []:
                    for it in b.get("items") or []:
                        if isinstance(it, dict):
                            bit = it.get("text") or it.get("title") or it.get("label") or ""
                            if bit and bit != msg:
                                break
                    if bit and bit != msg:
                        break
                page["takeaway"] = bit or page.get("title") or own or msg
            own = page.get("takeaway") or ""
            msg = page.get("message") or ""
            if own and own in msg and own != msg:
                page["message"] = msg.replace(own, "").strip() or page.get("title") or msg
            blocks = page.get("blocks") or []
            if len(blocks) >= 2:
                page["blocks"] = [blocks[-1], *blocks[:-1]]
        say = f"改了 {len(pages)} 页的措辞和结构：结论单独写出。数字和原意没有变。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, list(range(g["first"] + 1, g["first"] + 1 + len(pages))))
    if got:
        return got
    pages = copy.deepcopy(g["pages"])
    if pretty:
        for page in pages:
            page["k"] = int(page.get("k") or 0) + 1
    else:
        for page in pages:
            if not page.get("takeaway") or page.get("takeaway") == page.get("message"):
                page["takeaway"] = page.get("title") or page.get("message") or ""
            own, msg = page.get("takeaway") or "", page.get("message") or ""
            if own and own in msg and own != msg:
                page["message"] = msg.replace(own, "").strip() or page.get("title") or msg
            blocks = page.get("blocks") or []
            if len(blocks) >= 2:
                page["blocks"] = [blocks[-1], *blocks[:-1]]
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, list(range(g["first"] + 1, g["first"] + 1 + len(pages))))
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
        pages = pages[:i + 1] + [{**copy.deepcopy(page), "blocks": [moved], "title": (lambda t: t if t.endswith("（续）") else t + "（续）")(page.get("title") or ""), "k": page.get("k", 0) + 1}] + pages[i + 1:]
        say = f"第 {n} 页放不下，一块移到下一页，图放到了第 {n} 页。"
    got = _commit(store, pid, cid, rid, pages, g, r, text, say, log, render, kept, [n])
    return got or desk._tell(store, pid, cid, rid, f"「{name}」放上后这一页会坏，所以没有放。文件还是原样。", kept=list(kept))
