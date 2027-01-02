"""A finished deck changed by hand, page by page: words and figures typed over, pages moved, copied, dropped, laid out
again, or put on a page design of the knowledge base. Every change is a new result that knows its parent, so undo is
one step back. Only `redesign` asks a model; what it may not do is add a figure the page and its papers do not have."""
from __future__ import annotations

import copy
import contextlib
import json
import os
import re
import time
from pathlib import Path

from ... import engine, visuals
from .. import deck_like, kb_fill as K, pagewise, provider
from ..same import SameError as Err
from . import desk

# never typed over: how a thing is drawn, not what it says
SKIP = (K.STRUCT - {"unit"}) | {"facts", "own", "std", "ref", "tried", "k", "like", "look", "looks", "uid", "head", "uri", "pic", "page", "blob", "colors", "seed", "decimals", "col_weight", "weight",
                                "width", "cols", "numbered", "connect", "panel", "grow", "highlight", "highlight_rows", "size", "x", "y", "w", "h", "at", "new", "as_is", "keep", "drop", "layout", "tab"}
NAMES = {"title": ("标题", "Title"), "subtitle": ("副标题", "Subtitle"), "message": ("关键信息", "Key message"), "takeaway": ("结论", "Takeaway"), "text": ("文字", "Text"), "label": ("名称", "Label"),
         "value": ("数值", "Value"), "unit": ("单位", "Unit"), "points": ("要点", "Points"), "items": ("条目", "Items"), "chapter": ("章节", "Chapter"), "body": ("正文", "Body"), "name": ("名称", "Name"),
         "note": ("备注", "Note"), "delta": ("变化", "Change"), "caption": ("图注", "Caption"), "notes": ("讲稿", "Speaker notes")}
FIGURE = re.compile(r"\d+(?:[.,]\d+)*")


def leaves(o, at: tuple = ()):
    """(path, value) of everything a page says."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in SKIP:
                yield from leaves(v, (*at, k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from leaves(v, (*at, i))
    elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
        yield at, o


def _cell(at, v) -> dict:
    return {"at": list(at), "v": v, "num": not isinstance(v, str)}


def grid(b: dict, at: tuple) -> dict | None:
    """A chart or table as rows, the way its numbers are typed: a line per category or row."""
    if b.get("type") == "table" and isinstance(b.get("rows"), list) and isinstance(b.get("columns"), list):
        cols = [c if isinstance(c, dict) else {"label": c} for c in b["columns"]]
        rows = []
        for i, r in enumerate(b["rows"]):
            if isinstance(r, dict) and not isinstance(r.get("cells"), list):
                keys = [c.get("key") for c in cols]
                rows.append([_cell((*at, "rows", i, k), r[k]) if isinstance(r.get(k), (str, int, float)) else None for k in keys])
            else:
                cells, p = (r["cells"], (*at, "rows", i, "cells")) if isinstance(r, dict) else (r, (*at, "rows", i))
                rows.append([_cell((*p, j), v) if isinstance(v, (str, int, float)) else None for j, v in enumerate(cells)])
        return {"cols": [str(c.get("label") or "") for c in cols], "rows": rows, "list": [*at, "rows"]}
    if b.get("type") == "chart" and isinstance(b.get("categories"), list):
        ser = [((*at, "series", k, "values"), s.get("name") or "", s["values"]) for k, s in enumerate(b.get("series") or []) if isinstance(s, dict) and isinstance(s.get("values"), list)]
        if isinstance(b.get("values"), list):
            ser.insert(0, ((*at, "values"), b.get("name") or "", b["values"]))
        if ser and all(len(v) == len(b["categories"]) for _, _, v in ser):
            return {"cols": ["", *(str(n) for _, n, _ in ser)], "list": [*at, "categories"],
                    "rows": [[_cell((*at, "categories", i), c), *(_cell((*p, i), v[i]) if v[i] is not None else None for p, _, v in ser)] for i, c in enumerate(b["categories"])]}
    return None


def _state(store: Path, pid: str, rid: str) -> tuple[Path, dict, dict, list]:
    rd, r = desk._run(store, pid, rid)
    g = desk._read(rd / "pages.json")
    if not g:
        raise Err("这份文件不能在这里逐页改。可以用一句话说要改什么，或者下载后改")
    return rd, r, g, g["pages"]


def _index(g: dict, r: dict, page: int) -> int:
    if g.get("same") and r.get("previews") != len(g["pages"]):
        raise Err("这份文件的页和样例对不上，请用一句话说要改什么")
    i = page - 1 - g.get("first", 0)
    if not 0 <= i < len(g["pages"]):
        raise Err("封面和目录跟着内容走，改内容页就会一起变" if page <= g.get("first", 0) else "没有这一页")
    return i


def fields(store: Path, pid: str, rid: str, page: int) -> dict:
    """What can be typed over on a page: loose lines, and a grid for each chart or table."""
    _, r, g, pages = _state(store, pid, rid)
    p, zh = pages[_index(g, r, page)], g["lang"] == "zh"
    grids, taken = [], set()
    blocks = [(b, ("blocks", j)) for j, b in enumerate(p.get("blocks") or [])]
    if g.get("same"):
        blocks = [(v["chart"], ("slots", k, "chart")) for k, v in p["slots"].items() if isinstance(v, dict) and isinstance(v.get("chart"), dict)]
        blocks += [(q["draw"], ("slots", k, *((("items", n),)[0] if "items" in v else ()), "draw")) for k, v in p["slots"].items() if isinstance(v, dict) for n, q in enumerate(v.get("items") or [v]) if isinstance(q, dict) and "draw" in q]
        blocks += [(b, ("add", j)) for j, b in enumerate(p.get("add") or [])]
    for b, at in blocks:
        if x := grid(b if b.get("type") else {**b, "type": "chart"}, at):
            grids.append({**x, "title": str(b.get("title") or visuals.label(visuals.form(b), g["lang"]) if b.get("type") else "")})
            taken |= {tuple(c["at"]) for row in x["rows"] for c in row if c}
    lines = []
    for at, v in leaves(p):
        if at in taken or (isinstance(v, str) and not v.strip()):
            continue
        name = next((k for k in reversed(at) if isinstance(k, str) and k in NAMES), "text")
        lines.append({**_cell(at, v), "name": NAMES[name][0 if zh else 1], "block": at[1] if at[0] == "blocks" else -1})
    return {"page": page, "lines": lines, "grids": grids}


def _go(o, at):
    for k in at:
        o = o[k]
    return o


def _typed(old, new):
    """A figure stays a figure; anything else is words."""
    if isinstance(old, str):
        return str(new).strip()
    t = str(new).strip().replace(",", "").replace("，", "")
    try:
        v = float(t)
    except ValueError:
        raise Err(f"「{str(new)[:20]}」不是数字，这一格要填数字") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise Err("这一格要填数字")
    return int(v) if v.is_integer() else v


def _rebuild(store, pid, rid, pages, g, r, what, t0, log, render, only=None) -> str:
    if g.get("same"):
        return desk.rebuild_same(store, pid, rid, r, {**g, "pages": pages}, what, t0, log, render)
    return desk._again(store, pid, rid, pages, g, r, what, [], t0, log, render, tries=0, only=only)


def edit(store: Path, pid: str, cid: str | None, rid: str, page: int, sets: list, rows: list, log=lambda t: None, render=None) -> dict:
    """sets: [{at, v}] typed over what stands there. rows: [{at: list, i, do: add|drop}] on a grid. No model."""
    t0 = time.time()
    _, r, g, pages = _state(store, pid, rid)
    n = _index(g, r, page)
    p, was = pages[n], []
    may = {at for at, _ in leaves(p)}
    for s in sets:
        at = tuple(s["at"])
        if at not in may:
            raise Err("这一处改不了，页面可能已经变过，请重新打开")
        old, new = _go(p, at), _typed(_go(p, at), s["v"])
        if at == ("title",) and not new:
            raise Err("标题不能是空的")
        if new != old:
            _go(p, at[:-1])[at[-1]] = new
            was.append((old, new))
    lists = {tuple(x["list"]): x for x in (fields(store, pid, rid, page)["grids"] if rows else [])}
    for x in sorted(rows, key=lambda q: -int(q["i"])):          # from the end, so the places of the others stay
        at, i = tuple(x["at"]), int(x["i"])
        if at not in lists or not 0 <= i < len(lists[at]["rows"]):
            raise Err("这一行改不了，请重新打开这一页")
        box = _go(p, at[:-1])
        cols = [box["rows"]] if at[-1] == "rows" else [box["categories"], *([box["values"]] if isinstance(box.get("values"), list) else []), *(s["values"] for s in box.get("series") or [])]
        if x["do"] == "drop" and len(cols[0]) <= 2:
            raise Err("至少要留两行")
        for c in cols:
            if x["do"] == "drop":
                c.pop(i)
            else:
                c.insert(i + 1, copy.deepcopy(c[i]))
        for k in ("highlight", "highlight_rows", "notes", "cagr"):                 # they point at a row by its number
            box.pop(k, None)
        was.append(("", ""))
    if not was:
        raise Err("没有改动")
    p.pop("std", None)                                  # the words it had before are old now: another layout starts from what was typed
    log("重新画这一页")
    say = "；".join(f"{str(a)[:24]} 改成{str(b)[:24]}" for a, b in was[:3] if a != b) or "改了行"
    out = _rebuild(store, pid, rid, pages, g, r, f"手工改第 {page} 页：{say}"[:120], t0, log, render, [page])
    from ..learnkit import hook as LK
    LK.note_change(store, pages, p, "edit", parent=rid, child=out)
    old = {f for a, _ in was for f in FIGURE.findall(str(a)) if len(re.sub(r"\D", "", f)) > 1} - {f for _, b in was for f in FIGURE.findall(str(b))}
    still = {}
    for i, q in enumerate(pages):
        for at, v in leaves(q):
            for f in old & set(FIGURE.findall(str(v))):
                still.setdefault(f, set()).add(i + 1 + g.get("first", 0))
    left = "；".join(f"{f} 还写在第 {'、'.join(map(str, sorted(on)))} 页" for f, on in sorted(still.items())[:4])
    text = f"改好了第 {page} 页。" + (f"请看一下：{left}，要不要一起改？" if left else "")
    from . import front as FR
    FR.touch(g, page, 0.5)
    before = "；".join(str(a)[:40] for a, b in was[:3] if a != b) or "page"
    after = "；".join(str(b)[:40] for a, b in was[:3] if a != b) or say
    rule = say if say and say != "改了行" else f"page {page}: {after}"
    ask_keep = desk._ask_keep(store, pid, before, after, rule)
    return desk._tell(store, pid, cid, out, text, pages=[page], ask_keep=ask_keep)


def arrange(store: Path, pid: str, cid: str | None, rid: str, page: int, do: str, to: int = 0, log=lambda t: None, render=None) -> dict:
    """move (to the place of page `to`), copy, drop. No model."""
    t0 = time.time()
    _, r, g, pages = _state(store, pid, rid)
    n = _index(g, r, page)
    if do == "move":
        m = _index(g, r, to)
        if m == n:
            raise Err("已经在这个位置了")
        pages.insert(m, pages.pop(n))
        what = f"第 {page} 页移到第 {to} 页"
    elif do == "copy":
        pages.insert(n + 1, copy.deepcopy(pages[n]))
        what = f"复制第 {page} 页"
    elif do == "drop":
        if len(pages) < 2:
            raise Err("只剩这一页了，不能删")
        from . import front as FR
        FR.touch(g, page, 1)
        pages.pop(n)
        what = f"删掉第 {page} 页"
    else:
        raise Err("不认识这个动作")
    log("重新排一遍")
    ask_keep = desk._ask_keep(store, pid, f"page {page}", what, what)
    return desk._tell(store, pid, cid, _rebuild(store, pid, rid, pages, g, r, what, t0, log, render), what + "。内容没有变。", ask_keep=ask_keep)


def relayout(store: Path, pid: str, cid: str | None, rid: str, page: int, log=lambda t: None, render=None) -> dict:
    """One page laid out another way with a sister form of its main visual; the words and figures stay. No model."""
    t0 = time.time()
    _, r, g, pages = _state(store, pid, rid)
    if g.get("same"):
        raise Err("照着样例做的文件，版式跟着样例走。可以点图形换画法，或者直接改字")
    i = _index(g, r, page)
    p = pages[i]
    if p.get("std"):                                    # it stands on a knowledge base design: back to its own blocks
        p.update(p.pop("std"))
    p.pop("own", None)
    p["k"] += 1
    main = next((b for b in p["blocks"] if visuals.form(b) not in visuals.QUIET), None)
    if main and p["k"] % 2:
        bare = {k: v for k, v in main.items() if k != "facts"}
        may = [f for f, auto in visuals.forms(visuals.matter(bare), 2.0) if auto and f not in (visuals.form(main), "table")]
        if may:
            facts, new = main.get("facts"), visuals.swap(bare, may[p["k"] // 2 % len(may)])
            main.clear()
            main.update(new, facts=facts)
    pages[i] = pagewise.finish([p], g["plan"], g["lang"], g["style"], g["seed"], g["source"], log, None, 0, False)["pages"][0]         # fitted alone: no other page moves
    if g.get("own"):                                    # an example keeps every page as it was laid out: so does this one, with its new layout
        q, sl = pages[i], pagewise.slide(pages[i], pages[i]["k"], "")
        q["std"] = {k: copy.deepcopy(q.get(k)) for k in ("title", "subtitle", "message", "takeaway", "blocks")}
        q.update(blocks=sl.pop("blocks"), takeaway="", own={k: v for k, v in sl.items() if k not in ("title", "subtitle", "message", "notes", "kicker")})
    out = desk._again(store, pid, rid, pages, g, r, f"第 {page} 页换了排法", [], t0, log, render, tries=0, only=[page])
    ask_keep = desk._ask_keep(store, pid, f"page {page} layout", f"page {page} laid out another way", f"page {page}: lay the page out another way")
    return desk._tell(store, pid, cid, out, f"第 {page} 页换了排法。数字和文字没有变。", pages=[page], ask_keep=ask_keep)


def undo(store: Path, pid: str, cid: str | None, rid: str) -> dict:
    rd, r = desk._run(store, pid, rid)
    up = r.get("parent")
    if not up:
        raise Err("这已经是第一版了")
    pages = (desk._read(rd / "pages.json") or {}).get("pages")
    desk._run(store, pid, up)
    from ..learnkit import hook as LK
    LK.note_feedback(store, pages, "undo", parent=up, child=rid)
    return desk._tell(store, pid, cid, up, "回到了上一版。")


# ------------------------------------------------------------------ page designs of the knowledge base

FIXED = {"cover", "agenda", "section", "closing"}
MOMENT = (({"gantt", "timeline", "roadmap", "milestones"}, "roadmap_timeline"), ({"process", "swimlane", "loop", "funnel"}, "process_flow"), ({"fishbone"}, "root_cause"), ({"layers", "arch", "stack", "tree"}, "architecture"),
          ({"matrix", "quadrant", "swot"}, "risk_issue"), ({"compare", "versus", "proscons"}, "comparison"), ({"line", "area", "column", "grouped", "hbar", "stacked", "waterfall", "tiles", "rings", "combo"}, "kpi_dashboard"),
          ({"table"}, "spec_table"), ({"cards", "bullets", "icons"}, "value_props"))


class Shelf(K.Ledger):
    """Every page design may come back; one that was used lately waits behind the others."""

    def full(self, t: dict) -> bool:
        return False


def designs(store: Path) -> list[dict]:
    """The redrawn pages of the knowledge base (native, editable), then the dense pages every studio has."""
    from ..learnkit.pack import attach_pack, template_dirs
    seen, out = set(), []
    dirs = template_dirs(store)
    state = dirs[0] if dirs else Path(store) / "cases" / "templates"
    for d in dirs:
        for t in attach_pack(K.polished(d), d):
            if t["ref"] in seen:
                continue
            seen.add(t["ref"])
            out.append(t)
    return [t for t in out + K.label_patterns(K.patterns(), state) if t["moment"] not in FIXED]


def _lines(p: dict) -> list[str]:
    """The page as lines a figure can be proved against: a table row or a chart category to a line."""
    out = [str(p.get(k)) for k in ("title", "subtitle", "message", "takeaway", "notes") if p.get(k)]
    for j, b in enumerate(p["blocks"]):
        x = grid(b, ("blocks", j))
        if x:
            out += [str(b.get("title") or ""), " | ".join(x["cols"])] + [" | ".join("" if c is None else str(c["v"]) for c in row) for row in x["rows"]]
            out += [str(b[k]) for k in ("takeaway", "note", "unit") if b.get(k)]
        else:
            row: dict = {}
            for at, v in leaves(b):
                row.setdefault(at[:2] if len(at) > 2 else at[:1], []).append(str(v))
            out += [" ".join(v) for v in row.values()]
    return [x for x in out if x.strip()]


def _filler(new: dict, ok) -> list[str]:
    """Key figures nobody gave: a tile that shows 0 for "no data" to fill the place of a design. Small numbers count here."""
    out = []
    for b in K.walk_blocks(new):
        for x in (b.get("items") or []) if b.get("type") in ("kpis", "cards", "big_number") else []:
            m = re.fullmatch(r"\s*[-+]?(\d+(?:[.,]\d+)*)\s*%?\s*", str(x.get("value", ""))) if isinstance(x, dict) else None
            if m and not any(abs(q - float(m[1].replace(",", ""))) < 1e-9 for q in ok.p) and not ok.ok(m[1] if float(m[1].replace(",", "")) > 12 else "99999999"):
                out.append(f"{m[1]} ({str(x.get('label') or x.get('title') or '')[:20]})")
    return out


def _uneven(new: dict) -> list[str]:
    """Cards side by side of which some carry a small chart and others a hole."""
    out = []
    for b in K.walk_blocks(new):
        it = [x for x in b.get("items") or [] if isinstance(x, dict)] if b.get("type") == "cards" else []
        for k in ("chart", "spark", "mini"):
            n = sum(bool(x.get(k)) for x in it)
            if 1 < n < len(it):
                out.append(f"only {n} of {len(it)} cards have a {k}: give every card its own from the materials, or none")
    return out


def _tiny(new: dict, base: dict) -> list[str]:
    """A chart of one or two bars that the page did not have before: a slot of the design filled for its own sake."""
    def small(p):
        return [b for b in K.walk_blocks(p) if b.get("type") == "chart" and b.get("chart") in ("column", "hbar", "line", "area", "donut", "stacked") and len(b.get("categories") or []) in (1, 2)
                and len(b.get("series") or [1]) < 2]
    return [f"the chart \"{str(b.get('title') or '')[:30]}\" shows only {len(b['categories'])} figures, which is no chart: use a real series from the materials, or put key figures, points or a table there" for b in small(new)] if not small(base) else []


def _moment(p: dict) -> str:
    have = {visuals.form(b) for b in p["blocks"]}
    return next((m for fs, m in MOMENT if fs & (have - {"tiles", "rings", "cards", "bullets"})), None) or next((m for fs, m in MOMENT if fs & have), "business_insight")


def _onto(p: dict, page: int, of: int, title: str, cands: list[dict], facts: list[str], lang: str, style: dict, ask, render, log, first_only: bool = False) -> tuple[dict, dict] | None:
    """The content of a page on the first design that carries it without a fault."""
    from ... import icons
    body = _lines(p)
    ok = K.Figures("\n".join(body), "\n".join(facts))
    zh = lang == "zh"
    for t in (cands[:1] if first_only else cands):
        notes = ""
        for _ in range(1 if first_only else 2):
            try:
                got = ask("You adapt finished slides exactly. JSON only.", K.ADAPT.format(deck=title, no=page, of=of, moment=t["moment"], title=p["title"], points="; ".join(body[:40]), facts="; ".join(facts[:40]) or "see the materials",
                          missing="nothing", materials="\n".join(body + facts), page=json.dumps(t["native"], ensure_ascii=False), lang="Chinese (keep product names)" if zh else "English",
                          icons=", ".join(sorted(icons.NAMES)[:140]), label="", notes=notes, slots=K.slot_context(t)), "layout")
                new, issues = K.adapt(t, got)
                try:
                    from ..learnkit.pack import restore_chrome, reuse_pictures
                    new = restore_chrome(new, t.get("native") or {})
                    new = reuse_pictures(new, None)
                except Exception:
                    pass
                bad, other = K.untraced(new, ok) + _filler(new, ok), K.foreign(new, lang)
                hard = [x for x in issues if "old words" in x or "lost blocks" in x or "too thin" in x]
                hard += [f"figures not in the materials: {', '.join(bad[:8])}"] if bad else []
                hard += _uneven(new) + _tiny(new, {"blocks": p["blocks"]})
                hard += [f"wrong language: {'; '.join(other[:3])}"] if other else []
                own = {k: v for k, v in new.items() if k not in ("title", "subtitle", "message", "blocks", "kicker", "source")}
                q = {**p, **{k: str(new.get(k) or "") for k in ("title", "subtitle", "message")}, "takeaway": "", "blocks": new.get("blocks") or [], "own": own, "ref": t["ref"],
                     "std": p.get("std") or {k: copy.deepcopy(p[k]) for k in ("title", "subtitle", "message", "takeaway", "blocks")}}
                if any(b.get("type") == "image" for b in K.walk_blocks(new)):
                    hard.append("lost blocks: leave out pictures")
                with render or contextlib.nullcontext():
                    rep = engine.preview({"kind": "deck", "meta": {"title": title, "lang": lang}, "style": style, "slides": [pagewise.own_slide(q, "")]}, shots=[])["report"]
                hard += [f"{x.get('rule')}: {x.get('msg')}" for x in pagewise._bad(rep).get(0, []) if x.get("severity") == "fail"]
            except provider.NobodyAnswers as e:            # the next design would find nobody either: the page keeps its own layout
                log(f"第 {page} 页：{e.said()[:80]}")
                return None
            except RuntimeError as e:                      # the model gave no usable page: the next design (or stop on budget)
                from .desk import BudgetExceeded
                if isinstance(e, BudgetExceeded):
                    log(f"第 {page} 页：达到预算上限，保留当前结果")
                    return None
                log(f"第 {page} 页：{str(e)[:80]}")
                break
            except Exception as e:                          # a page the engine cannot read or draw costs this try, never the deck
                hard = [str(x)[:200] for x in (getattr(e, "errors", None) or [f"{type(e).__name__}: {e}"])[:8]]
            if not hard:
                return q, t
            notes = "The last version had these problems, fix every one:\n- " + "\n- ".join(hard[:12])
    return None


def kb_first(store: Path) -> bool:
    """New decks stand on the company's own page designs when this computer has them (owner, 24 Dec 2026)."""
    return os.environ.get("DECK_STUDIO_KB_FIRST", "1") != "0" and any(t.get("polished") for t in designs(store))


def dress(pages: list[dict], todo: list[int], first: int, title: str, lang: str, style: dict, known: dict, store: Path, ask, render, log) -> tuple[list[int], int, list[int]]:
    """Puts pages[i] for i in todo on designs of the knowledge base, all different, in place. (page numbers done, how many on company pages, page numbers kept)."""
    pool, shelf = designs(store), Shelf(Path(store) / "same" / "designs.json")
    if not pool:
        raise Err("资料库里还没有可用的版式")
    from ..learnkit import catalog as C
    from ..learnkit import feedback as FB
    cards, weights = C.load(store), FB.weights(store)
    blocked = {c["ref"] for c in cards if not C.is_usable(c)}
    pool = [t for t in pool if t.get("ref") not in blocked]
    by_ref = {t["ref"]: t for t in pool}
    seed = int((style or {}).get("seed") or 0)
    taken = {p.get("ref") for p in pages if p.get("ref")}
    plan, prev = [], []
    for i in todo:
        p = pages[i]
        base = {**p, **(p.get("std") or {})}
        seen = set(p.get("tried") or [])
        avail = [t for t in pool if t["ref"] not in taken | seen]
        role = C.role_of_page(base)
        linked = [c for c in cards if c.get("ref") in {t["ref"] for t in avail}]
        order = []
        if linked:
            picked = C.pick_n(linked, topic=str(base.get("title") or ""), role=role,
                              seed=seed + i * 17, used=taken | seen, n=3, weights=weights)
            for c in picked:
                t = by_ref.get(c["ref"])
                if t:
                    cs = c.get("slots")
                    slots = cs if isinstance(cs, list) and cs else t.get("slots")
                    extra = {**t, "slots": slots, "ref": c["ref"]}
                    if isinstance(slots, dict) and isinstance(cs, list):
                        extra["catalog_slots"] = cs
                    order.append(extra)
        polished = [t for t in avail if t.get("polished") or str(t.get("ref") or "").startswith("kb+/")]
        if polished and os.environ.get("DECK_STUDIO_KB_FIRST", "1") != "0":
            # Catalog picks stay when they are already a polished design. Otherwise rank the polished pages that carry rank fields.
            polished_refs = {t["ref"] for t in polished}
            kb_picks = [t for t in order if t.get("ref") in polished_refs]
            if kb_picks:
                rest = [t for t in polished if t["ref"] not in {x["ref"] for x in kb_picks}]
                order = [*kb_picks, *rest][:2]
            else:
                rankable = [t for t in polished if isinstance(t.get("slots"), dict) and all(k in t for k in ("what", "path", "skeleton", "quality", "fidelity"))]
                ranked = K.rank({"moment": _moment(base), "title": base["title"], "keywords": " ".join(visuals.form(b) for b in base["blocks"]), "points": base["blocks"]}, rankable, shelf, "", prev) if rankable else []
                order = (ranked or polished)[:2]
        elif not order:
            order = K.rank({"moment": _moment(base), "title": base["title"], "keywords": " ".join(visuals.form(b) for b in base["blocks"]), "points": base["blocks"]}, avail, shelf, "", prev)
            order = sorted(order[:12], key=lambda t: not t.get("polished"))[:2]
        if order:
            taken.add(order[0]["ref"])
        prev = (prev + order[:1])[-3:]
        plan.append((i, base, order))
    n = [0]

    def one(x, first_only=False):
        i, base, order = x
        ids = {f for b in base["blocks"] for f in b.get("facts") or []} | set(base.get("facts") or [])
        own = [known[f] for f in sorted(ids) if f in known]
        rest = [known[f] for f in sorted(known) if f not in ids]
        got = _onto(base, i + first, len(pages) + first - 1, title, order, own + rest, lang, style, ask, render, log, first_only)
        n[0] += 1
        log(f"写好 {n[0]} / {len(todo)} 页")
        return i, got, [t["ref"] for t in order]
    done, kb, kept = [], 0, []
    # One KB attempt on every page before any page retries or tries another design.
    first_pass = list(deck_like.together(lambda x: one(x, True), plan))
    failed = [job for job, (i, got, refs) in zip(plan, first_pass) if not got]
    later = {r[0]: r for r in deck_like.together(one, failed)} if failed else {}
    for i, got, refs in first_pass:
        if not got and i in later:
            i, got, refs = later[i]
        if got:
            q, t = got
            q["tried"] = ((pages[i].get("tried") or []) + [t["ref"]])[-30:]
            pages[i] = q
            shelf.take(t)
            done.append(i + first)
            kb += bool(t.get("polished"))
        else:
            pages[i]["tried"] = ((pages[i].get("tried") or []) + refs)[-30:]
            kept.append(i + first)
    return done, kb, kept


def redesign(store: Path, pid: str, cid: str | None, rid: str, only: list[int] | None = None, log=lambda t: None, render=None) -> dict:
    """Pages put on designs of the knowledge base, all different; asked again, a page gets the next one."""
    t0, record = time.time(), []
    _, r, g, pages = _state(store, pid, rid)
    if g.get("same"):
        raise Err("照着样例做的文件，版式跟着样例走。要用资料库版式，请不带样例再做一份")
    if not desk.ready():
        raise Err("用资料库版式要用模型。没有模型时可以点「换个排法」")
    first = g["first"] + 1
    todo = [_index(g, r, n) for n in only] if only else list(range(len(pages)))
    old_pages = [copy.deepcopy(pages[i]) for i in todo]
    known = {} if g.get("own") else {f["id"]: f["text"] for f in [*desk._facts(store, pid, log, record)[0], *(desk.KU.of_run(desk._run(store, pid, rid)[0]) or {"facts": []})["facts"]]}
    style = desk._read(desk._run(store, pid, rid)[0] / "spec.json")["style"]
    done, kb, kept = dress(pages, todo, first, g["plan"].get("title") or "", g["lang"], style, known, store, desk._ask(record), render, log)
    if not done:
        raise Err("这几页试了三种版式都放不好，保持原样。可以再点一次换别的版式")
    out = desk._again(store, pid, rid, pages, g, r, f"第 {'、'.join(map(str, done))} 页用了资料库版式", record, t0, log, render, tries=0, only=done)
    from ..learnkit import hook as LK
    LK.note_feedback(store, old_pages, "replace", parent=rid, child=out)
    skipped = set(todo)
    LK.note_feedback(store, [pages[i] for i in range(len(pages)) if i not in skipped], "keep",
                     parent=rid, child=out)
    say = f"{len(done)} 页换上了新版式" + (f"，其中 {kb} 页来自你的资料库" if kb else "，来自自带的版式库" if not any(t.get("polished") for t in designs(store)) else "") + "。"
    ask_keep = desk._ask_keep(store, pid, "old layout", "knowledge-base layout", "pages use a knowledge-base layout")
    return desk._tell(store, pid, cid, out, say + (f"第 {'、'.join(map(str, kept))} 页没有合适的，保持原样。" if kept else ""), pages=done, ask_keep=ask_keep)
