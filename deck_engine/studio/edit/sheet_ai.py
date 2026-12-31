"""A wish in words about what is selected becomes steps of sheet_do. The model never writes the file: its steps are tried on a copy, what would
change is shown, and only the person's yes counts. A figure it types by itself (not a formula, not in the sheet, not in the wish) is named."""
from __future__ import annotations

import re
from pathlib import Path

from . import EditError
from . import sheet as S
from . import sheet_view as V
from .sheet_book import Err, addr, area, col, ref_of
from .sheet_do import around, clip
from .sheet_formula import moved, shown
from .sheet_show import editable, show, typed

ROWS, COLS, TRIES = 40, 26, 3
RULES = """You change an Excel workbook for a person. You get what the person selected and one wish. Answer with steps; the program tries them, shows what would change and asks.

Answer JSON only: {"say": "<Chinese, one short line> | <the same in English>", "steps": [...], "ask": null, "explain": ""}
- The wish can mean two different things and the sheet does not tell which: "steps": [] and "ask": {"q": "<question>", "choices": ["<choice>", "<choice>"]} (2 to 4 choices, in the language of the wish). Otherwise never ask.
- The wish is a question ("what does this formula do", "why is this so high"): "steps": [] and the answer in "explain", short, plain words, in the language of the wish, naming cells.
- Never work out a figure yourself: write a formula. Never invent data. A cell you fill holds a formula, a word of the wish, or something from the sheet.
- Do only what was asked. Keep the look of the neighbours: a new column copies the format of the column beside it (step copy with what formats).
- Formulas are English Excel functions with commas, relative references so they can be filled down. Prefer SUMIFS, COUNTIFS, XLOOKUP, IF, TEXT.
- Use the addresses you see. "sheet" is the name of the tab; leave it out for the tab the person looks at.

Steps:
{"do":"set","at":"D2","cells":[["=B2*C2"],["=B3*C3"]]}   rows of cells, each as a person would type it
{"do":"set","ref":"D2:D90","text":"=B2*C2"}   one formula for a whole range, references move along; best for a column
{"do":"clear","ref":"A1:B2","what":"contents|formats|all"}
{"do":"format","ref":"D2:D90","set":{"num":"0.0%","b":true,"color":"C00000","fill":"FFF2CC","h":"center","wrap":true,"size":12,"border":"all|outer|top|bottom|none"}}   only the keys you change
{"do":"rule","ref":"A2:F90","kind":"formula","formula":"=AND($E2<TODAY(),$F2<>\\"done\\")","look":{"color":"9C0006","fill":"FFC7CE"}}   a colour that follows the data; formula written for the first cell of ref
{"do":"rule","ref":"D2:D90","kind":"cell","op":">|<|>=|<=|=|<>|between","value":"100","value2":"200","look":{}}  also kind "bar", "scale", "same", "top" (value: how many), "text" (value: the text); {"do":"rule","ref":"A2:F90","off":true}
{"do":"insert","what":"row|col","at":5,"n":1}   before row or column number 5      {"do":"delete","what":"row|col","at":5,"n":1}   or {"do":"delete","what":"row","rows":[3,7]}
{"do":"copy","ref":"C1:C90","to":"D1","what":"all|values|formats|formulas"}
{"do":"sort","ref":"A1:F90","keys":[{"col":"D","down":true}],"header":true}      {"do":"dedupe","ref":"A1:F90","header":true,"cols":["A"]}
{"do":"clean","ref":"C2:C90","how":["trim","number","date","half","upper","lower"]}   spaces, numbers and dates that are text, full width signs
{"do":"replace","find":"x","with":"y","ref":"A1:F90"}
{"do":"autosum","ref":"B2:B90","kind":"SUM|AVERAGE|COUNT|MAX|MIN"}   a total below the numbers
{"do":"chart","ref":"A1:B12","type":"column|bar|line|pie|area|scatter","title":"...","at":"H2","stack":false}   the first column names the points, the first row the series
{"do":"list","ref":"F2:F90","values":["done","open"]}      {"do":"merge","ref":"A1:F1"}      {"do":"freeze","at":"A2"}
{"do":"filter","on":"A1:F90"}      {"do":"filter","col":"B","keep":["East"]} or "test":[">","5"]
{"do":"size","what":"col|row","from":2,"to":4,"px":120}   px null fits the content      {"do":"tab","act":"add|rename|copy","name":"..."}
To clean words by meaning (translate, shorten, sort into groups) give the new text of each cell with "set"."""


def cell_text(b, e, i: int, sh, r: int, c: int) -> str:
    k = sh.cell(r, c)
    if k is None or (k.v is None and k.f is None):
        return ""
    v = V.fresh(e, i, r, c, k.v)[0]
    t = show(v, b.styles.code(k.s), b.d1904)[0][:160]
    g = e.forms.get((i, r, c)) if k.f is not None else None
    return f"={shown(moved(g.text, g.dr, g.dc))} -> {t}" if g and g.text else t


def picture(b, e, i: int, a) -> str:
    """The part of the sheet around the selection, row by row with its addresses, and what else is in the workbook."""
    sh = b.sheets[i].load()
    mr, mc = sh.size()
    box = around(sh, a[0], a[1])
    box = (min(box[0], a[0]), min(box[1], a[1]), max(box[2], min(a[2], mr)), max(box[3], min(a[3], mc)))
    out = [f"Tab the person looks at: {sh.name}. Used: {ref_of((1, 1, max(mr, 1), max(mc, 1)))}. Selected: {ref_of(a)}. The block around it: {ref_of(box)}."]
    rows = list(range(box[0], min(box[2], box[0] + ROWS // 2) + 1))
    rows += [r for r in range(max(a[0] - 2, box[0]), min(a[0] + ROWS // 2, box[2]) + 1) if r not in rows]
    if box[2] not in rows:
        rows.append(box[2])
    cs = range(box[1], min(box[3], box[1] + COLS - 1) + 1)
    for r in rows:
        got = [f"{addr(r, c)}: {t}" for c in cs if (t := cell_text(b, e, i, sh, r, c))]
        out.append(" | ".join(got) if got else f"(row {r} is empty)")
    if len(rows) < box[2] - box[0] + 1:
        out.append(f"({box[2] - box[0] + 1 - len(rows)} rows of the block are not shown)")
    for c in cs:
        kinds: dict = {}
        for r in range(box[0] + 1, min(box[2], box[0] + 3000) + 1):
            k = sh.cell(r, c)
            v = k.v if k else None
            t = "empty" if v is None else "error" if isinstance(v, Err) else "number" if isinstance(v, (int, float)) and not isinstance(v, bool) else "text"
            kinds[t] = kinds.get(t, 0) + 1
        if len(kinds) > 1:
            out.append(f"Column {col(c)}: " + ", ".join(f"{n} {t}" for t, n in kinds.items()))
    out += ["Merged: " + ", ".join(ref_of(m) for m in V.merges(sh)[:30])] if V.merges(sh) else []
    for j, s in enumerate(b.sheets):
        if j != i and s.kind == "sheet" and s.state == "visible" and j < 25:
            s.load()
            top = next((r for r in s.order()[:12] if sum(k.v is not None for k in s.cells(r).values()) > 1), 1)
            heads = [f"{addr(top, c)}: {show(k.v)[0][:24]}" for c, k in sorted(s.cells(top).items())[:14] if k.v is not None]
            out.append(f"Other tab {s.name}: used {ref_of((1, 1, max(s.size()[0], 1), max(s.size()[1], 1)))}; {' | '.join(heads)}")
    return "\n".join(out)


def changes(b, n) -> tuple[list, int, dict, int]:
    """(the first changes with before and after, how many, the areas on each tab, how many cells only look different) between two versions."""
    out, count, areas, looks = [], 0, {}, 0
    old = {s.sid: s for s in b.sheets}
    for j, s in enumerate(n.sheets):
        o = old.get(s.sid)
        if s.kind != "sheet" or (o is not None and o.rows is s.rows):
            continue
        o = o.load() if o else None
        for r in sorted({*s.rows, *(o.rows if o else ())}):
            if o and o.rows.get(r) is s.rows.get(r):
                continue
            x, y = (o.cells(r) if o else {}), s.cells(r)
            for c in sorted({*x, *y}):
                p, q = x.get(c), y.get(c)
                if p is q:
                    continue
                t = [("=" + shown(k.f) if k.f else "") if k and k.f is not None else editable(k.v, w.styles.code(k.s), w.d1904) if k else "" for k, w in ((p, b), (q, n))]
                u = [show(k.v, w.styles.code(k.s), w.d1904)[0] if k else "" for k, w in ((p, b), (q, n))]
                if t[0] == t[1] and u[0] == u[1]:
                    if (p.s if p else 0) != (q.s if q else 0):
                        looks += 1
                        areas.setdefault(j, []).append((r, c))
                    continue
                count += 1
                areas.setdefault(j, []).append((r, c))
                if len(out) < 60:
                    out.append({"tab": s.name, "at": addr(r, c), "was": u[0][:60], "now": u[1][:60], "f": t[1][:120] if t[1].startswith("=") else ""})
    return out, count, {j: blocks(v) for j, v in areas.items()}, looks


def blocks(cells: list[tuple[int, int]]) -> list[list[int]]:
    """Cells as a few rectangles: runs in each column, joined over columns with the same rows."""
    runs: dict = {}
    by: dict = {}
    for r, c in cells:
        by.setdefault(c, []).append(r)
    for c, rs in by.items():
        rs.sort()
        a = p = rs[0]
        for r in [*rs[1:], None]:
            if r != p + 1 if r is not None else True:
                runs.setdefault((a, p), []).append(c)
                a = r
            p = r
    out = []
    for (a, z), cs in runs.items():
        cs.sort()
        x = p = cs[0]
        for c in [*cs[1:], None]:
            if c is None or c != p + 1:
                out.append([a, x, z, p])
                x = c
            p = c
    return out[:400]


def own_figures(b, steps: list, wish: str) -> list[str]:
    """Numbers the model typed that stand neither in the wish nor in the workbook."""
    said = set(re.findall(r"\d+(?:\.\d+)?", wish.replace(",", "")))
    typed_ = []
    for s in steps:
        for t in [c for g in s.get("cells") or [] for c in g] + [s.get("text")]:
            v = typed(str(t))[0] if t is not None and not str(t).startswith("=") else None
            if isinstance(v, (int, float)) and not isinstance(v, bool) and str(t).strip().rstrip("%").replace(",", "") not in said:
                typed_.append((v, str(t)))
    if not typed_:
        return []
    have = {k.v for s in b.sheets if s.kind == "sheet" for r in s.load().order()[:20000] for k in s.cells(r).values() if isinstance(k.v, (int, float))}
    return list(dict.fromkeys(t for v, t in typed_ if v not in have))[:12]


def ask(f: Path, x: dict, model=None) -> dict:
    """{sheet, ref, text, said} -> {steps, say, changes, n, areas, looks, warn} or {ask} or {explain}. The file stays as it is."""
    from ..cases import ai
    wish = str(x.get("text") or "").strip()[:2000]
    if not wish:
        raise EditError("请先说要改什么 | Say what to change first")
    if model is None:
        ok, _ = ai.ready()
        if not ok:
            raise EditError("还没有接上 AI。在首页贴上钥匙就能用，其他功能不受影响 | AI is not connected yet. Paste your key on the home page; everything else works without it")

        def model(system, prompt):
            from .. import kb_fill
            return kb_fill.ask(system, prompt, 8000, "steps")
    with S.LOCK:
        b = S.load(f)
        i = int(x.get("sheet") or 0)
        if not 0 <= i < len(b.sheets) or b.sheets[i].kind != "sheet":
            raise EditError("请先选一页表格 | Choose a sheet with cells first")
        e = S.engine(b)
        a = clip(b.sheets[i].load(), area(str(x.get("ref") or "A1").split(",")[0]))
        seen = picture(b, e, i, a)
    talk = "".join(f"\nEarlier: {str(t)[:400]}" for t in (x.get("said") or [])[-6:])
    prompt, bad = f"{seen}\n{talk}\nThe wish: {wish}", ""
    for _ in range(TRIES):
        try:
            o = model(RULES, prompt + (f"\n\nYour last steps could not be done: {bad}\nAnswer again with steps that work." if bad else ""))
        except RuntimeError as err:
            if not re.search(r"JSON|no 'steps'", str(err).partition(":")[2]):
                raise EditError("AI 现在用不了，请到首页看看它的连接；其他功能不受影响 | AI does not answer now: look at its connection on the home page. Everything else works") from None
            raise EditError("AI 这次没有给出能用的回答，请换个说法再试 | AI gave no answer that can be used. Say it another way and try again") from None
        steps = [s for s in o.get("steps") or [] if isinstance(s, dict)][:60]
        q = o.get("ask")
        if isinstance(q, dict) and q.get("q") and not steps:
            return {"ask": {"q": str(q["q"])[:300], "choices": [str(c)[:80] for c in q.get("choices") or []][:4]}}
        if not steps:
            t = str(o.get("explain") or "").strip()
            if t:
                return {"explain": t[:3000]}
            bad = "there were no steps, no question and no explanation"
            continue
        steps = [{**s, "sheet": s.get("sheet", i)} for s in steps]
        say = str(o.get("say") or "").strip()[:110]
        with S.LOCK:
            b = S.load(f)
            try:
                w, line = S.do(b, {"do": "many", "steps": steps, "say": say})
            except EditError as err:
                bad = str(err).split(" | ")[-1]
                continue
            new = [(k, w.b.sheets[k[0]].cell(*k[1:])) for k in w.e.unsure]
            wrong = []
            got, n, areas, looks = changes(b, w.b)
            fresh = [g for g in got if g["now"].startswith("#") and set(g["now"]) != {"#"} and not g["was"].startswith("#") and g["f"]]
            if fresh and len(fresh) == len([g for g in got if g["f"]]) and not bad:      # every formula it wrote ends in an error: it can do better
                bad = f"{fresh[0]['at']} {fresh[0]['f']} gives {fresh[0]['now']}"
                continue
            if fresh:
                wrong = [g["at"] for g in fresh][:8]
            warn = own_figures(b, steps, wish + talk)
            count = {s.sid for s in b.sheets}
            return {"steps": steps, "say": line, "changes": got, "n": n, "looks": looks, "areas": areas, "warn": warn, "errors": wrong, "excel": len(new),
                    "big": n + looks != 1 or any(s.get("do") in ("insert", "delete", "tab", "chart", "sort", "dedupe") for s in steps) or {s.sid for s in w.b.sheets} != count}
    raise EditError(f"AI 的改法做不了：{bad} | What AI proposed cannot be done: {bad}")
