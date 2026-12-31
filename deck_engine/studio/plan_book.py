"""The workbook beside the two pages of a plan. One row for each thing, one row for each of its steps, tied by the name of the thing and nothing else.

The name is a merged cell a person reads; a hidden column repeats it on every row for the formulas. The words are the ones the model sorted."""
from __future__ import annotations

import io
import re
from datetime import date

BLUE, GREY, INK, RED, LINE = "0070C0", "F2F2F2", "262626", "C00000", "D0D0D0"
WORDS = {
    "zh": {"sheets": ("总表", "跟踪"), "states": ("已完成", "进行中", "未开始", "持续跟进"), "late": "有逾期", "all": "都做完了", "none": "未上胶片", "pick": "从列表里选",
           "sum": ("组", "做的事", "怎么算完成", "完成时间", "进度", "状态", "下一步（自动）", "证明"), "page": "胶片第 {} 页", "keep": "持续",
           "steps": ("组", "做的事", "步", "做到什么算完成", "计划里的时间", "截止", "状态", "实际完成", "证明（链接或文件名）", "Word 计划原文", "名字"),
           "stage": ("阶段", "阶段名", "这个阶段做什么"), "note": "点「做的事」跳到它的每一步", "fill": "只填浅黄色三列，总表自己更新", "head": '="已完成 "&{d}&" 步，共 "&{n}&" 步；另有 "&{k}&" 步持续跟进；逾期 "&{l}&" 步"'},
    "en": {"sheets": ("Summary", "Tracking"), "states": ("Done", "In progress", "Not started", "Ongoing"), "late": "Overdue", "all": "All done", "none": "Not on a page", "pick": "Pick from the list",
           "sum": ("Group", "Thing", "What counts as done", "Done by", "Progress", "Status", "Next step (automatic)", "Proof"), "page": "Page {}", "keep": "ongoing",
           "steps": ("Group", "Thing", "Step", "What counts as done", "Time in the plan", "Due", "Status", "Done on", "Proof (link or file)", "Words of the plan", "Name"),
           "stage": ("Stage", "Stage name", "What is done in it"), "note": "Click a thing to see its steps", "fill": "Fill the three yellow columns, the summary follows", "head": '="Done "&{d}&" of "&{n}&" steps; "&{k}&" ongoing; overdue "&{l}'}}
KEYS = ("done", "doing", "todo", "ongoing")
ASKED = (("group", r"步骤|阶段|支柱|类别|分组|phase|step|group|pillar"), ("n", r"^(?:编号|序号|id|no\.?)$"), ("when", r"季度|时间|截止|日期|quarter|due|date"), ("state", r"状态|status"),
         ("proof", r"证明|证据|proof|evidence"), ("goal", r"目标|完成标准|行动|做什么|target|action"), ("name", r"事项|任务|项目|名称|item|task|name"))


def build(got: dict, spots: dict[str, list[str]], lines: dict, lang: str = "zh", asked: list[str] | None = None, quarters: bool = False, hide: list[str] | None = None, stages: dict | None = None) -> bytes:
    """stages (plan_stage.sort_stages): then the rows are sorted by time, a thing has a row in each stage where it has a step, and what runs along stands last."""
    from openpyxl import Workbook
    from openpyxl.formatting.rule import DataBarRule, FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.hyperlink import Hyperlink

    from .plan_sort import when
    w = WORDS["en" if lang == "en" else "zh"]
    state = dict(zip(KEYS, w["states"]))
    face = "微软雅黑" if lang != "en" else "Calibri"
    font = lambda size=10.5, bold=False, color=INK, **k: Font(name=face, size=size, bold=bold, color=color, **k)      # noqa: E731
    fill = lambda c: PatternFill("solid", fgColor=c)      # noqa: E731
    thin = Side(style="thin", color=LINE)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    mid = lambda h="left": Alignment(horizontal=h, vertical="center", wrap_text=True)      # noqa: E731
    day = lambda s: date.fromisoformat(s) if s else None      # noqa: E731
    things = [t for g in dict.fromkeys(t["group"] for t in got["things"]) for t in got["things"] if t["group"] == g]      # groups stay together, in the order they came
    units = _units(things, stages, lang)
    wb = Workbook()
    a, t = wb.active, wb.create_sheet(w["sheets"][1])
    a.title = w["sheets"][0]
    end, spare = 3 + sum(len(x["steps"]) for x in units), 20
    rng = lambda c: f"'{t.title}'!${c}$4:${c}${end + spare}"      # noqa: E731
    name, due, st, what, stg = rng("K"), rng("F"), rng("G"), rng("D"), rng("L")
    count = lambda k: f'COUNTIF({st},"{state[k]}")'      # noqa: E731

    def heads(ws, r, names, widths):
        for i, (h, wd) in enumerate(zip(names, widths), 1):
            c = ws.cell(r, i, h)
            c.font, c.fill, c.alignment, c.border = font(10.5, True, "FFFFFF"), fill(BLUE), mid("center"), box
            ws.column_dimensions[L(i)].width = wd

    def tall(texts_widths):
        return max(21, 15 * max(-(-sum(2 if ord(q) > 0x2E7F else 1 for q in str(s or "")) // max(1, wd - 2)) for s, wd in texts_widths))
    # ---- every step
    cols = (20 if stages else 14, 17, 6, 46, 18, 13, 12, 13, 26, 50, 14, 12)
    t["A1"], t["A2"] = got["title"], w["fill"]
    t["A1"].font, t["A2"].font = font(16, True, BLUE), font(10, False, "7F7F7F")
    heads(t, 3, [w["stage"][0] if stages else w["steps"][0], *w["steps"][1:], w["stage"][1]], cols)
    r, first = 4, {}
    for x in units:
        first[x["top"], x["name"]] = r
        for n, s in enumerate(x["steps"], 1):
            src = "\n".join(re.sub(r"^[|#]\s*", "", lines[i]["text"]) for i in s["src"] if i in lines)
            for h in hide or []:
                src = "" if h in src else src
            vals = [x["label"] if n == 1 else None, x["name"] if n == 1 else None, n, s["what"], when(s, quarters, lang) or None, day(s["date"]), state.get(s["status"]),
                    None, s["proof"] or None, src or None, x["name"], x["top"]]
            for i, v in enumerate(vals, 1):
                c = t.cell(r, i, v)
                c.font, c.border, c.alignment = font(10.5, i <= 2), box, mid("center" if i in (1, 2, 3, 5, 6, 7, 8) else "left")
                if i in (6, 8):
                    c.number_format = "yyyy-mm-dd"
                if i in (7, 8, 9):
                    c.fill = fill("FFFBEA")
            t.row_dimensions[r].height = tall([(s["what"], 46), (s["proof"], 26)])
            r += 1
        if len(x["steps"]) > 1:
            t.merge_cells(start_row=first[x["top"], x["name"]], end_row=r - 1, start_column=2, end_column=2)
    _merge_same(t, [(first[x["top"], x["name"]], first[x["top"], x["name"]] + len(x["steps"]) - 1, x["label"]) for x in units], 1)
    for k in range(r, end + spare + 1):                     # room for steps of one's own
        t.cell(k, 11, f'=IF(B{k}<>"",B{k},"")')
        t.cell(k, 12, f'=IF(A{k}<>"",A{k},"")')
        t.cell(k, 3, f'=IF(K{k}="","",COUNTIFS($K$4:$K{k},K{k},$L$4:$L{k},L{k}))' if stages else f'=IF(K{k}="","",COUNTIF($K$4:$K{k},K{k}))')
        for i in range(1, 11):
            t.cell(k, i).border, t.cell(k, i).font = box, font()
            if i in (6, 8):
                t.cell(k, i).number_format = "yyyy-mm-dd"
    pick = DataValidation(type="list", formula1='"' + ",".join(w["states"]) + '"', allow_blank=True, showErrorMessage=True, error=w["pick"])
    pick.add(f"G4:G{end + spare}")
    t.add_data_validation(pick)
    if stages:
        which = DataValidation(type="list", formula1='"' + ",".join(dict.fromkeys(x["top"] for x in units)) + '"', allow_blank=True, showErrorMessage=True, error=w["pick"])
        which.add(f"A{end + 1}:A{end + spare}")
        t.add_data_validation(which)
    for c in "JKL":
        t.column_dimensions[c].outlineLevel = 1
        t.column_dimensions[c].hidden = True
    t.freeze_panes = "D4"
    # ---- one row a thing: the columns the request names stand first, in its order and its words
    pages = max((len(v) for v in spots.values()), default=0)
    plain = dict(zip(("group", "name", "goal", "when", "bar", "state", "next", "proof"), zip(w["sum"], (14, 17, 40, 14, 10, 12, 40, 30))))
    if stages:                                              # first the stage, then what the thing does in it
        plain = {"stage": (w["stage"][0], 20), "group": plain["group"], "name": plain["name"], "does": (w["stage"][2], 34), **{k: v for k, v in plain.items() if k not in ("group", "name")}}
    plain.update({f"p{i}": (w["page"].format(i + 1), 20) for i in range(pages)})
    order = _order([*(k for k in plain if k != "proof"), "proof"], asked or [])
    at = {k: i for i, (k, _) in enumerate(order, 1)}
    of = {k: L(i) for k, i in at.items()}
    a["A1"], a["A2"] = got["title"], got["goal"]["text"]
    late = f'COUNTIFS({due},"<"&TODAY(),{due},">0",{st},"<>{state["done"]}",{st},"<>{state["ongoing"]}")'
    real = f'(COUNTIF({st},"?*")-{count("ongoing")})'
    a["A3"] = w["head"].format(d=count("done"), n=real, k=count("ongoing"), l=late)
    a["A1"].font, a["A2"].font, a["A3"].font = font(18, True, BLUE), font(11, True), font(11)
    heads(a, 4, [h or plain[k][0] for k, h in order], [plain[k][1] if k in plain else 12 for k, _ in order])
    for r, x in enumerate(units, 5):
        me = f"${of['name']}{r}"
        key = f"{name},{me}" + (f',{stg},"{x["top"]}"' if stages else "")
        ok, on, going = (f'COUNTIFS({key},{st},"{state[k]}")' for k in ("done", "ongoing", "doing"))
        tot, behind = f"(COUNTIFS({key})-{on})", late.replace("COUNTIFS(", f"COUNTIFS({key},")
        days = [s["date"] for s in x["steps"] if s["date"]]
        fine = max(x["steps"], key=lambda s: s["date"]) if days else x["steps"][-1]
        there = spots.get(x["name"], [])
        vals = {"group": x["group"], "name": x["name"], "stage": x["label"], "does": x["does"], "goal": x["done"] or x["steps"][-1]["what"], "when": when(fine, True, lang) if quarters else day(max(days)) if days else fine["due"] or None,
                "bar": f'=IF({tot}=0,"{w["keep"]}",{ok}/{tot})',
                "state": f'=IF({behind}>0,"{w["late"]}",IF({tot}=0,"{state["ongoing"]}",IF({ok}={tot},IF({on}>0,"{state["ongoing"]}","{state["done"]}"),IF({ok}+{going}>0,"{state["doing"]}","{state["todo"]}"))))',
                "next": f'=IFERROR(INDEX({what},MATCH(1,INDEX(({name}={me}){f'*({stg}="{x["top"]}")' if stages else ""}*({st}<>"{state["done"]}"),0),0)),"{w["all"]}")',
                "proof": "；".join(dict.fromkeys(s["proof"] for s in x["steps"] if s["proof"])) or None, "n": r - 4,
                **{f"p{i}": q or ("" if any(there) else w["none"]) for i, q in enumerate(there or [""] * pages)}}
        for k, i in at.items():
            c = a.cell(r, i, vals.get(k))
            c.font, c.border, c.alignment = font(10.5, k in ("stage", "group", "name")), box, mid("left" if k in ("does", "goal", "next", "proof") else "center")
        go = a.cell(r, at["name"])
        go.hyperlink = Hyperlink(ref=go.coordinate, location=f"'{t.title}'!B{first[x['top'], x['name']]}")
        go.font = font(10.5, True, BLUE, underline="single")
        a.cell(r, at["when"]).number_format, a.cell(r, at["bar"]).number_format = "yyyy-mm-dd", "0%"
        a.row_dimensions[r].height = tall([(vals["goal"], 40), (vals["does"], 34), (vals["proof"], 30), (max((s["what"] for s in x["steps"]), key=len), 40), *((q, 20) for q in there)])
    low = 4 + len(units)
    _merge_same(a, [(r, r, (x["top"], x["group"])) for r, x in enumerate(units, 5)], at["group"])
    if stages:
        _merge_same(a, [(r, r, x["label"]) for r, x in enumerate(units, 5)], at["stage"])
    for ws, col, top in ((a, at.get("stage", at["group"]), 5), (t, 1, 4)):
        for k in range(top, (low if ws is a else end) + 1):
            ws.cell(k, col).fill = fill(GREY)
    a.conditional_formatting.add(f"{of['bar']}5:{of['bar']}{low}", DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color="9DC3E6"))
    own = DataValidation(type="list", formula1=f"'{a.title}'!${of['name']}$5:${of['name']}${low}", allow_blank=True)
    own.add(f"B{end + 1}:B{end + spare}")
    t.add_data_validation(own)
    for ws, col, top, bot in ((a, of["state"], 5, low), (t, "G", 4, end + spare)):
        for word, fc, bg in ((state["done"], "2E7D32", "E8F5E9"), (w["late"], RED, "FDECEA"), (state["doing"], BLUE, "E3F0FA"), (state["ongoing"], "7F6000", "FFF6DD")):
            ws.conditional_formatting.add(f"{col}{top}:{col}{bot}", FormulaRule(formula=[f'{col}{top}="{word}"'], font=Font(color=fc, bold=True), fill=fill(bg)))
    a.cell(low + 1, 1, w["note"]).font = font(9.5, False, "7F7F7F")
    a.freeze_panes = f"{L(at['name'] + 1)}5"
    for ws, last in ((a, f"{L(len(order))}{low + 1}"), (t, f"I{end}")):
        ws.sheet_view.showGridLines = False
        ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_area = f"A1:{last}"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _units(things: list[dict], stages: dict | None, lang: str) -> list[dict]:
    """[{top, label, group, name, steps, does, done}]: the rows of the summary, each with the steps it stands for. No step stands in two rows, none is left out."""
    if not stages:
        return [{"top": x["group"], "label": x["group"], "group": x["group"], "name": x["name"], "steps": x["steps"], "does": "", "done": ""} for x in things]
    from .plan_stage import stage_of
    said, out = {(q["stage"], q["thing"]): q for q in stages["rows"]}, []
    for q in [*stages["stages"], stages["along"], {"name": "", "about": ""}]:
        days = f"{q['from'].isoformat()} {'至' if lang != 'en' else 'to'} {q['to'].isoformat()}" if q.get("from") else ""
        for x in things:
            if mine := [s for s in x["steps"] if stage_of(s, x["name"], stages) == q["name"]]:
                row = said.get((q["name"], x["name"]), {})
                out.append({"top": q["name"] or ("未分阶段" if lang != "en" else "No stage"), "label": "\n".join(t for t in (q["name"] or ("未分阶段" if lang != "en" else "No stage"), q["about"], days) if t),
                            "group": x["group"], "name": x["name"], "steps": mine, "does": row.get("does") or "", "done": row.get("done") or ""})
    return out


def _merge_same(ws, runs: list[tuple[int, int, str]], col: int) -> None:
    """One group, one cell."""
    from openpyxl.styles import Alignment
    k = 0
    while k < len(runs):
        j = k
        while j + 1 < len(runs) and runs[j + 1][2] == runs[k][2]:
            j += 1
        top, bot = runs[k][0], runs[j][1]
        for r in range(top + 1, bot + 1):
            ws.cell(r, col).value = None
        if bot > top:
            ws.merge_cells(start_row=top, end_row=bot, start_column=col, end_column=col)
        ws.cell(top, col).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        k = j + 1


def _order(plain: list[str], asked: list[str]) -> list[tuple[str, str]]:
    """[(field, its head in the request's words or "")]: first the columns the request names, then the others. A column nobody can place stays empty, to fill in."""
    out: list[tuple[str, str]] = []
    for q in asked:
        k = next((k for k, pat in ASKED if re.search(pat, q, re.I) and k not in {f for f, _ in out}), q)
        out.append((k, q))
    return out + [(k, "") for k in plain if k not in {f for f, _ in out}]


def check(xlsx: bytes, got: dict) -> list[str]:
    """The finished book read again: every thing in both sheets under its own name, every step once, no formula with an error in it."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    a, t = wb.worksheets
    out = [f"formula error in {ws.title} {c.coordinate}" for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=") and re.search(r"#(REF|NAME|VALUE|N/A)", c.value)]
    names = {c.value for row in a.iter_rows(min_row=5) for c in row if c.hyperlink}
    held = [(t.cell(r, 11).value, t.cell(r, 4).value) for r in range(4, 4 + sum(len(x["steps"]) for x in got["things"]))]
    if names != {x["name"] for x in got["things"]}:
        out.append("workbook: the things of the summary are not the things of the plan")
    if sorted(map(str, held)) != sorted(str((x["name"], s["what"])) for x in got["things"] for s in x["steps"]):
        out.append("workbook: the steps are not the steps of the plan")
    return out
