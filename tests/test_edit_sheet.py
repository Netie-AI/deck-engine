"""The workbook editor: the file is changed in place, values are fresh, references move, and nothing that was not touched changes."""
import datetime as dt
import io
import random
import re
import time
import zipfile

import openpyxl
import pytest
import xlsxwriter
from openpyxl.utils.datetime import to_excel

from deck_engine.studio import edit
from deck_engine.studio.edit import sheet
from deck_engine.studio.edit.sheet_book import Book, area
from deck_engine.studio.edit.sheet_calc import Engine
from deck_engine.studio.edit.sheet_formula import shifted, stored
from deck_engine.studio.edit.sheet_show import show, typed
from doc_studio.workbook.verify import office, recalc

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8cfc0000003010100c9fe92ef0000000049454e44ae426082")


def sample(path):
    """Orders on one sheet, a summary on the other, and everything an editor likes to lose."""
    wb = xlsxwriter.Workbook(str(path))
    ws, su, tb = wb.add_worksheet("数据"), wb.add_worksheet("My sum"), wb.add_worksheet("表")
    head, day, money = wb.add_format({"bold": True, "bg_color": "#DDEBF7"}), wb.add_format({"num_format": "yyyy/m/d"}), wb.add_format({"num_format": "#,##0.00"})
    ws.write_row("A1", ["区域", "数量", "单价", "金额", "日期", "状态"], head)
    rows = [("华东", 10, 2.5), ("华南", 4, 10), ("华东", 7, 3), ("华北", 1, 99.5), ("华南", 6, 1.25), ("西部", 3, 20)]
    for i, (a, n, p) in enumerate(rows, 1):
        ws.write_row(i, 0, [a, n, p])
        ws.write_formula(i, 3, f"=B{i + 1}*C{i + 1}", money, n * p)
        ws.write_datetime(i, 4, dt.datetime(2026, 1, 5 * i), day)
        ws.write(i, 5, "完成" if i % 2 else "进行中")
    ws.write("A9", "合计")
    ws.write_formula("B9", "=SUM(B2:B7)", None, 31)
    ws.write_formula("D9", "=SUM(D2:D7)", money, 253)
    ws.merge_range("A11:C12", "合并", head)
    ws.data_validation("F2:F7", {"validate": "list", "source": ["完成", "进行中", "延期"]})
    ws.conditional_format("D2:D7", {"type": "cell", "criteria": ">", "value": 50, "format": wb.add_format({"bg_color": "#FFC7CE"})})
    ws.conditional_format("B2:B7", {"type": "data_bar"})
    ws.conditional_format("A2:F7", {"type": "formula", "criteria": '=$F2="延期"', "format": wb.add_format({"font_color": "#FF0000"})})
    ws.autofilter("A1:F7")
    ws.freeze_panes(1, 1)
    ws.write_url("H1", "https://example.com/")
    ws.write_comment("B3", "看一下")
    wb.define_name("Rate", "='数据'!$H$3")
    wb.define_name("Amounts", "='数据'!$D$2:$D$7")
    ws.write("H3", 0.1)
    ch = wb.add_chart({"type": "column"})
    ch.add_series({"name": "='数据'!$B$1", "categories": "='数据'!$A$2:$A$7", "values": "='数据'!$B$2:$B$7"})
    ws.insert_chart("J2", ch)
    ws.insert_image("J20", "x.png", {"image_data": io.BytesIO(PNG)})
    su.write_row("A1", ["区域", "金额", "笔数"], head)
    for i, a in enumerate(["华东", "华南", "华北", "西部"], 1):
        su.write(i, 0, a)
        su.write_formula(i, 1, f"=SUMIFS('数据'!$D$2:$D$7,'数据'!$A$2:$A$7,A{i + 1})", None, sum(n * p for x, n, p in rows if x == a))
        su.write_formula(i, 2, f"=COUNTIF('数据'!A:A,A{i + 1})", None, sum(x == a for x, *_ in rows))
    su.write_formula("B7", "=SUM(Amounts)*(1+Rate)", None, 278.3)
    su.write_formula("B8", "='数据'!B4&\"件\"", None, "7件")
    tb.add_table("B2:D5", {"name": "Stock", "data": [["a", 1, 2], ["b", 3, 4], ["c", 5, 6]], "columns": [{"header": "名"}, {"header": "x"}, {"header": "y"}]})
    tb.write_formula("F2", "=SUM(Stock[x])", None, 9)
    wb.close()
    with zipfile.ZipFile(path, "a") as z:                  # parts this editor knows nothing about
        z.writestr("xl/vbaProject.bin", b"\xd0\xcf macro")
        z.writestr("xl/slicers/slicer1.xml", b"<slicers/>")
    return path


class Ed:
    def __init__(self, store, blob, name="a.xlsx"):
        self.store, self.id = store, edit.open_file(store, name, blob)["id"]

    def do(self, do, **k):
        return edit.step(self.store, self.id, {"do": do, "sheet": 0, **k})

    @property
    def path(self):
        return edit.path(self.store, self.id)[0]

    def view(self, **q):
        return edit.view(self.store, self.id, {k: str(v) for k, v in q.items()})

    def cells(self, ref, n=0):
        return {(r, c): (t, m[0] if m else {}) for r, c, t, _, *m in self.view(sheet=n, ref=ref)["cells"]}

    def text(self, ref, n=0):
        return self.cells(ref, n).get(area(ref)[:2], ("", {}))[0]

    def formula(self, ref, n=0):
        return self.cells(ref, n)[area(ref)[:2]][1].get("e")

    def look(self, ref, n=0):
        v = self.view(sheet=n, ref=ref)
        return v["styles"][v["cells"][0][3]]

    def parts(self, v=None):
        f = self.path if v is None else self.path.parent / f"v{v:04d}{self.path.suffix}"
        with zipfile.ZipFile(f) as z:
            assert z.testzip() is None
            return {n: z.read(n) for n in z.namelist()}


@pytest.fixture
def ed(tmp_path):
    return Ed(tmp_path, sample(tmp_path / "s.xlsx").read_bytes())


def agrees(ed, tmp_path):
    """Every value in the file is the one LibreOffice works out from the same file, and openpyxl can read it."""
    if not office():
        pytest.skip("LibreOffice is not on this computer")
    (d := tmp_path / f"lo{time.monotonic_ns()}").mkdir()
    f = openpyxl.load_workbook(ed.path)
    a, b = openpyxl.load_workbook(ed.path, data_only=True), openpyxl.load_workbook(recalc(ed.path, d), data_only=True)
    n = 0
    for ws in f:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type != "f":
                    continue
                n += 1
                x, y = (w[ws.title][c.coordinate].value for w in (a, b))
                x, y = (to_excel(v) if isinstance(v, (dt.datetime, dt.date)) else v for v in (x, y))
                same = abs(x - y) <= 1e-9 * max(1, abs(y)) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else str(x) == str(y) or (str(x)[:1] == str(y)[:1] == "#")
                assert same, f"{ws.title}!{c.coordinate} {c.value}: here {x!r}, LibreOffice {y!r}"
    return n


# ---------- in place

def test_a_typed_value_changes_two_parts_and_the_rest_keeps_its_bytes(ed):
    ed.do("set", at="B2", cells=[["20"]])
    a, b = ed.parts(0), ed.parts()
    changed = {n for n in a if a[n] != b.get(n)}
    assert set(a) == set(b) and changed == {"xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"}, "the calc settings already ask Excel to work it out"
    assert ed.text("D2") == "50.00" and ed.text("D9") == "278.00" and ed.text("B2", 1) == "71" and ed.text("B7", 1) == "305.8"
    rows = [re.findall(rb"<row .*?</row>", x["xl/worksheets/sheet1.xml"], re.S) for x in (a, b)]
    assert [i for i, (x, y) in enumerate(zip(*rows, strict=True)) if x != y] == [1, 7], "only the rows that changed are written again"


def test_undo_gives_the_old_bytes_and_a_step_after_it_is_right(ed):
    ed.do("set", at="B2", cells=[["20"]])
    edit.go(ed.store, ed.id, 0)
    assert ed.text("D9") == "253.00"
    ed.do("set", at="B3", cells=[["5"]])
    assert ed.text("D9") == "263.00" and ed.text("B2") == "10"


def test_a_file_in_another_hand_opens(tmp_path):
    """A prefix on every element, no cell addresses, a comment, inline strings."""
    p = sample(tmp_path / "s.xlsx")
    z = zipfile.ZipFile(p)
    out = io.BytesIO()
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    with zipfile.ZipFile(out, "w") as o:
        for n in z.namelist():
            d = z.read(n)
            if n == "xl/worksheets/sheet1.xml":
                d = (f'<?xml version="1.0"?><x:worksheet xmlns:x="{m}"><!-- hi --><x:sheetData><x:row><x:c><x:v>4</x:v></x:c><x:c t="inlineStr"><x:is><x:t>a &amp; b</x:t></x:is></x:c>'
                     '<x:c><x:f>A1*2</x:f></x:c></x:row></x:sheetData></x:worksheet>').encode()
            o.writestr(n, d)
    e = Ed(tmp_path, out.getvalue())
    assert e.text("B1") == "a & b" and e.text("C1") == "8", "a formula without a value is worked out when it is looked at"
    e.do("set", at="A1", cells=[["5"]])
    assert e.text("C1") == "10"


def test_a_password_file_says_so(tmp_path):
    with pytest.raises(edit.EditError, match="password"):
        edit.open_file(tmp_path, "a.xlsx", b"\xd0\xcf\x11\xe0" + b"0" * 600)
    with pytest.raises(edit.EditError, match="damaged"):
        edit.open_file(tmp_path, "a.xlsx", b"hello")


# ---------- how Excel shows and reads

@pytest.mark.parametrize("v, code, want", [
    (1234.5, "#,##0.00", "1,234.50"), (0.125, "0%", "13%"), (2.5, "0", "3"), (-5, "0;(0)", "(5)"), (0, '0;-0;"-"', "-"), (46023, "yyyy/m/d", "2026/1/1"), (46023.75, "yyyy-mm-dd hh:mm", "2026-01-01 18:00"),
    (1.5, "[h]:mm", "36:00"), (1234567, '0.0,,"M"', "1.2M"), (1.25, "# ??/??", "1 1/4"), (12345678, "000-00000", "123-45678"), (12345, "0.00E+00", "1.23E+04"), ("ab", '@"!"', "ab!"),
    (1 / 3, "General", "0.333333333"), (123456789012, "General", "1.23457E+11"), (.1 + .2, "General", "0.3"), (46023, "aaaa", "星期四"), (2, '[>=3]"hi";"lo"', "lo"), (0.75, "h:mm AM/PM", "6:00 PM"),
    (59, "yyyy/m/d", "1900/2/28"), (61, "yyyy/m/d", "1900/3/1"), (-1234.5, "#,##0.0;[Red]-#,##0.0", "-1,234.5"), (210.49999999999997, "0", "211"), (True, "General", "TRUE")])
def test_a_number_is_shown_the_way_excel_shows_it(v, code, want):
    assert show(v, code)[0] == want


def test_what_is_typed_becomes_what_excel_makes_of_it():
    assert typed("12%") == (.12, "0%") and typed("1,200") == (1200, "#,##0") and typed("2026/3/1") == (46082, "yyyy/m/d") and typed("13:30") == (.5625, "h:mm")
    assert typed("0012")[0] == 12 and typed("'0012") == ("0012", None) and typed("(12)")[0] == -12 and typed("1.2.3")[0] == "1.2.3" and typed("2026-13-1")[0] == "2026-13-1"
    assert typed("110101199003071234")[0] == "110101199003071234", "an ID number keeps all its digits"


def test_a_date_and_a_percent_bring_their_format(ed):
    ed.do("set", at="H10", cells=[["2026/3/1", "12.5%", "='数据'!E2+1", "=B2"]])
    assert [ed.text(x) for x in ("H10", "I10", "J10")] == ["2026/3/1", "12.50%", "2026/1/6"]
    ed.do("set", at="H11", cells=[["=TODAY()"]])
    assert ed.text("H11") == show(typed(dt.date.today().isoformat())[0], "yyyy/m/d")[0]


# ---------- formulas

def _table():
    rnd, names = random.Random(7), ["华东", "华南", "East", "west", "North", "东南亚", "Zürich", "a*b"]
    return [[rnd.choice(names), rnd.randint(-20, 200), round(rnd.uniform(-5, 99), 3), dt.datetime(2026, 1, 1) + dt.timedelta(days=rnd.randint(-200, 500)), rnd.choice([None, None, "x12", 7, "Late", "on time", 0, 3.5]),
             rnd.random() < .5, f"{rnd.choice('abc')}-{rnd.randint(1, 99):03d}", rnd.choice([.1, .25, .5, 1, 2.5, -3])] for _ in range(30)]


def _formulas(n, seed):
    q = random.Random(seed)

    def R():
        return q.randint(1, 30)

    def rng(c):
        a, b = sorted((R(), R()))
        return f"{c}{a}:{c}{b}"

    def crit():
        return q.choice(['">50"', '"<=0"', '"<>12"', '"East"', '"e*"', '"?ast"', '"=12"', "12", "A3", '"<>"', '"华东"', '"a~*b"', '">=2026-03-01"'])

    def nc():
        return q.choice("BCH")

    def num():
        return q.choice([f"{nc()}{R()}", str(q.randint(-9, 60)), f"({nc()}{R()}+1)"])
    t = [lambda: f"SUM({rng(nc())},{num()})", lambda: f"AVERAGE({rng(nc())})", lambda: f"MAX({rng(nc())})-MIN({rng(nc())})", lambda: f"COUNT({rng('E')})+COUNTA({rng('E')})*100+COUNTBLANK({rng('E')})*10000",
         lambda: f"COUNTIF(A1:A30,{crit()})", lambda: f"COUNTIF(E1:E30,{crit()})", lambda: f"SUMIF(A1:A30,{crit()},C1:C30)", lambda: f"SUMIFS(C1:C30,A1:A30,{crit()},B1:B30,{crit()})",
         lambda: f"COUNTIFS(A1:A30,{crit()},D1:D30,{crit()})", lambda: f"IFERROR(AVERAGEIF(A1:A30,{crit()},B1:B30),-1)", lambda: f'IF({num()}>{num()},"y","n")&A{R()}', lambda: f"IF(AND({num()}>1,F{R()}),{num()},{num()})",
         lambda: f"ROUND({num()}/7,{q.randint(-1, 4)})", lambda: f"ROUNDUP({num()}*1.37,{q.randint(0, 2)})+ROUNDDOWN({num()}*1.37,1)", lambda: f'INT({num()}/3)&"|"&MOD({num()},7)', lambda: f"INDEX(A1:C30,{R()},{q.randint(1, 3)})",
         lambda: f"MATCH(B{R()},B1:B30,0)", lambda: f"VLOOKUP(A{R()},A1:D30,{q.randint(2, 4)},FALSE)", lambda: f'IFERROR(VLOOKUP("zz",A1:D30,2,0),"-")', lambda: "INDEX(A1:A30,MATCH(MAX(B1:B30),B1:B30,0))",
         lambda: f'SUMPRODUCT((A1:A30="华东")*(B1:B30>{num()})*C1:C30)', lambda: "SUMPRODUCT(--(F1:F30),H1:H30)", lambda: f"""TEXT(C{R()},{q.choice(['"0.00"', '"#,##0.0"', '"0%"', '"0.0;(0.0)"', '"000"'])})""",
         lambda: f"""TEXT(D{R()},{q.choice(['"yyyy-mm-dd"', '"yyyy/m/d"', '"mmm yy"', '"d mmmm"', '"dddd"'])})""", lambda: f"DATE({q.randint(2024, 2027)},{q.randint(-3, 15)},{q.randint(-5, 40)})",
         lambda: f"EDATE(D{R()},{q.randint(-14, 14)})-EOMONTH(D{R()},{q.randint(-3, 3)})", lambda: f"WEEKDAY(D{R()},{q.choice([1, 2, 3])})+WEEKNUM(D{R()},21)*10", lambda: f"NETWORKDAYS(D{R()},D{R()})", lambda: f"WORKDAY(D{R()},{q.randint(-20, 20)},D1:D5)",
         lambda: f"""DATEDIF(MIN(D1:D30),D{R()},{q.choice(['"d"', '"m"', '"y"', '"ym"'])})""", lambda: f"LEFT(G{R()},{q.randint(0, 4)})&RIGHT(G{R()},{q.randint(0, 4)})&MID(G{R()},{q.randint(1, 6)},{q.randint(0, 5)})",
         lambda: f'SUBSTITUTE(UPPER(G{R()}),"-","/")&PROPER("on TIME")', lambda: f'IFERROR(FIND("-",G{R()}),0)+IFERROR(SEARCH("A",A{R()}),50)+LEN(TRIM("  a  b "))', lambda: f'TEXTJOIN(",",TRUE,A{R()},E{R()},"x")', lambda: f"CONCATENATE(A{R()},B{R()},C{R()})",
         lambda: f"LARGE(B1:B30,{q.randint(1, 9)})-SMALL(C1:C30,{q.randint(1, 9)})", lambda: f"RANK(B{R()},B1:B30)+RANK(C{R()},C1:C30,1)*100", lambda: f"MEDIAN({rng('B')})+STDEV(C1:C30)", lambda: f"PERCENTILE(C1:C30,{q.random():.2f})+QUARTILE(B1:B30,{q.randint(0, 4)})",
         lambda: f"SUBTOTAL({q.choice([1, 2, 3, 4, 5, 9, 109])},{rng('B')})", lambda: f"IF(ISNUMBER(E{R()}),1,0)+IF(ISTEXT(E{R()}),10,0)+IF(ISBLANK(E{R()}),100,0)", lambda: f"B{R()}/0", lambda: f"-B{R()}^2+C{R()}%*3", lambda: f"A{R()}<A{R()}",
         lambda: f"SUM(OFFSET(B1,{q.randint(0, 9)},0,{q.randint(1, 9)},2))", lambda: f'SUM(INDIRECT("B"&{R()}&":B"&{R()}))', lambda: f"LOOKUP(2,1/(A1:A30=A{R()}),B1:B30)", lambda: f"SUM(B1:INDEX(B1:B30,{R()}))", lambda: f"PMT(0.05/12,{q.randint(6, 60)},1000)",
         lambda: "0.1+0.2-0.3=0", lambda: f"MROUND({q.randint(1, 99)},{q.choice([.05, 5, 7])})", lambda: "SUM(B:B)+COUNTA(A:A)", lambda: f'SWITCH(LEFT(G{R()},1),"a",1,"b",2,9)', lambda: f'IFS(B{R()}>100,"hi",TRUE,"lo")', lambda: "CORREL(B1:B30,C1:C30)+SLOPE(B1:B30,C1:C30)"]
    return [t[k % len(t)]() for k in range(n)]


def test_two_hundred_formulas_give_what_libreoffice_gives(tmp_path):
    if not office():
        pytest.skip("LibreOffice is not on this computer")
    wb = xlsxwriter.Workbook(str(p := tmp_path / "f.xlsx"))
    ws, day, fs = wb.add_worksheet("T"), wb.add_format({"num_format": "yyyy/m/d"}), _formulas(220, 3)
    for r, row in enumerate(_table()):
        for c, v in enumerate(row):
            if v is not None:
                ws.write(r, c, v, day if c == 3 else None)
    for i, f in enumerate(fs):
        ws.write_formula(i, 9, "=" + stored(f))
    wb.close()
    lo = openpyxl.load_workbook(recalc(p, tmp_path), data_only=True)["T"]
    e = Engine(Book(p.read_bytes()))
    e.stale(True)
    e.settle()
    bad = []
    for i, f in enumerate(fs):
        v, w = e.new.get((0, i + 1, 10)), lo.cell(i + 1, 10).value
        w = to_excel(w) if isinstance(w, (dt.datetime, dt.date)) else 0 if isinstance(w, dt.time) else w
        same = abs(v - w) <= 1e-9 * max(1, abs(w)) if isinstance(v, (int, float)) and isinstance(w, (int, float)) else str(v if v is not None else "") == str(w if w is not None else "")
        if not same or (0, i + 1, 10) in e.unsure:
            bad.append((f, v, w))
    assert not bad


def test_what_only_excel_knows_keeps_its_value_and_is_marked(ed):
    ed.do("set", at="H20", cells=[["=CUBEVALUE(\"x\",B2)", "=H20+1"]])
    a, b = ed.cells("H20:I20").values()
    assert a[1]["u"] == 1 and b[1]["u"] == 1 and a[0] == "", "no guess, and what hangs on it is marked too"
    assert b' ca="1"' in ed.parts()["xl/worksheets/sheet1.xml"]
    sheet.HELD.clear()
    assert ed.cells("H20:I20")[(20, 9)][1]["u"] == 1, "still marked after a restart"


def test_a_formula_that_is_not_complete_or_circular_is_refused(ed):
    for t, why in (("=SUM(B2:B3", None), ("=B2+", "not complete"), ("=D9+B9", None)):
        if why:
            with pytest.raises(edit.EditError, match=why):
                ed.do("set", at="H9", cells=[[t]])
        else:
            ed.do("set", at="H9", cells=[[t]])
    with pytest.raises(edit.EditError, match="refers to itself"):
        ed.do("set", at="B4", cells=[["=B9"]])
    assert ed.text("B4") == "7"


def test_new_functions_are_stored_as_excel_wants_them_and_a_list_runs_over(ed, tmp_path):
    ed.do("set", at="H12", cells=[['=xlookup（"华南"，A2:A7，B2:B7）']])
    assert ed.text("H12") == "4" and b"_xlfn.XLOOKUP(" in ed.parts()["xl/worksheets/sheet1.xml"]
    ed.do("set", at="M2", cells=[["=UNIQUE(A2:A7)"]])
    assert [ed.text(f"M{r}") for r in range(2, 6)] == ["华东", "华南", "华北", "西部"]
    x = ed.parts()
    assert b'<c r="M2" cm="1" t="str"' in x["xl/worksheets/sheet1.xml"].replace(b' t="str" cm="1"', b' cm="1" t="str"') and b'ref="M2:M5"' in x["xl/worksheets/sheet1.xml"] and "xl/metadata.xml" in x
    ed.do("set", at="A4", cells=[["东北"]])
    assert ed.text("M6") == "西部" and b'ref="M2:M6"' in ed.parts()["xl/worksheets/sheet1.xml"]
    with pytest.raises(edit.EditError, match="M2"):
        ed.do("set", at="M3", cells=[["x"]])
    ed.do("clear", ref="M2")
    assert ed.text("M3") == ""


# ---------- fill, copy, paste

def test_the_fill_handle_goes_on(ed):
    ed.do("set", at="H20", cells=[["1", "星期五", "第1期", "2026/1/31", "a"], ["3", None, None, "2026/2/28", None]])
    ed.do("fill", **{"from": "H20:H21", "to": "H20:H24"})
    ed.do("fill", **{"from": "I20", "to": "I20:I23"})
    ed.do("fill", **{"from": "J20", "to": "J20:J22"})
    ed.do("fill", **{"from": "D2", "to": "D2:D3"})
    assert [ed.text(f"H{r}") for r in range(20, 25)] == ["1", "3", "5", "7", "9"] and [ed.text(f"I{r}") for r in range(20, 24)] == ["星期五", "星期六", "星期日", "星期一"]
    assert [ed.text(f"J{r}") for r in range(20, 23)] == ["第1期", "第2期", "第3期"] and ed.formula("D3") == "=B3*C3"
    ed.do("set", at="H30", cells=[["=B2", "=$B$2", "=B$2"]])
    ed.do("fill", **{"from": "H30:J30", "to": "H30:J32"})
    assert [ed.formula(f"{c}32") for c in "HIJ"] == ["=B4", "=$B$2", "=B$2"]


def test_copy_moves_references_and_cut_takes_them_along(ed, tmp_path):
    ed.do("copy", ref="A9:D9", to="A14")
    assert ed.formula("B14") == "=SUM(B7:B12)" and ed.look("D14")["nf"] == "#,##0.00"
    ed.do("copy", ref="D2:D7", to="K40", cut=True)
    assert ed.formula("D9") == "=SUM(K40:K45)" and ed.formula("K40") == "=B2*C2" and ed.text("D2") == "" and "$K$40:$K$45" in ed.formula("B2", 1)
    assert ed.text("D9") == "253.00" and agrees(ed, tmp_path)
    ed.do("copy", ref="K40:K41", to="L40", what="values")
    assert ed.text("L41") == "40" and "e" not in ed.cells("L41")[(41, 12)][1]


def test_paste_from_excel_brings_values_looks_and_merged_cells(ed):
    ed.do("paste", to="H20", cells=[[{"t": "标题", "s": {"b": True, "fill": "FFFF00"}, "cs": 2}, None], ["1,200", "=H21*2"]])
    assert ed.text("H21") == "1,200" and ed.text("I21") == "2400" and ed.look("H20")["bg"] == "#FFFF00" and [20, 8, 20, 9] in ed.view(sheet=0)["merges"]
    ed.do("paste", to="A30:B33", cells=[["x", "y"]])
    assert ed.text("A33") == "x" and ed.text("B31") == "y", "a selection that is a multiple is filled"


def test_find_and_replace(ed):
    f = ed.view(sheet=0, find="华东", all=1)
    assert f["n"] == 3
    assert "3 " in ed.do("replace", find="华东", **{"with": "东区"}, all=True)["steps"][-1]["say"]
    assert ed.text("A2") == "东区" and ed.text("B2", 1) == "46"
    with pytest.raises(edit.EditError):
        ed.do("replace", find="没有的", **{"with": "x"})


# ---------- rows and columns

def test_rows_and_columns_come_and_go_and_everything_moves(ed, tmp_path):
    ed.do("insert", what="row", at=4, n=2)
    v = ed.view(sheet=0)
    assert ed.formula("D11") == "=SUM(D2:D9)" and "$D$2:$D$9" in ed.formula("B2", 1) and ed.formula("B8", 1) == "=数据!B6&\"件\"" and [13, 1, 14, 3] in v["merges"]
    assert v["filters"][0]["a"] == [1, 1, 9, 6] and v["lists"][0]["a"] == [[2, 6, 9, 6]] and v["notes"][0][:2] == [3, 2]
    x = ed.parts()
    assert "数据!$D$2:$D$9" in x["xl/workbook.xml"].decode() and "$B$2:$B$9" in x["xl/charts/chart1.xml"].decode() and "$A$1:$F$9" in x["xl/workbook.xml"].decode()
    d = {g["k"]: g for g in v["draws"]}
    assert d["chart"]["from"][0] == 2 and d["pic"]["from"][0] == 22 and x["xl/vbaProject.bin"] == b"\xd0\xcf macro"
    assert agrees(ed, tmp_path)
    ed.do("delete", what="row", at=2, n=3)
    assert ed.formula("D8") == "=SUM(D2:D6)" and ed.view(sheet=0)["lists"][0]["a"] == [[2, 6, 6, 6]] and not ed.view(sheet=0)["notes"] and agrees(ed, tmp_path)
    ed.do("insert", what="col", at=2)
    assert ed.formula("E8") == "=SUM(E2:E6)" and ed.formula("E3") == "=C3*D3" and ed.view(sheet=0)["freeze"] == [1, 1] and agrees(ed, tmp_path)
    ed.do("delete", what="col", at=4)
    assert ed.formula("D3") == "=C3*#REF!" and ed.text("D3") == "#REF!"


def test_a_rule_whose_first_row_goes_still_reads_its_own_row(ed):
    ed.do("set", at="F5", cells=[["延期"]])
    ed.do("delete", what="row", at=2)
    c = ed.cells("A2:F6")
    assert c[(4, 1)][1]["c"]["c"] == "#FF0000" and "c" not in c[(3, 1)][1] and b'$F2="' in ed.parts()["xl/worksheets/sheet1.xml"]


@pytest.mark.parametrize("seed", range(4))
def test_any_order_of_rows_in_and_out_agrees_with_libreoffice(ed, tmp_path, seed):
    q = random.Random(seed)
    for _ in range(6):
        rows = q.random() < .7
        ed.do(q.choice(["insert", "insert", "delete"]), what="row" if rows else "col", at=q.randint(2, 10 if rows else 9), n=q.randint(1, 2) if rows else 1)
    assert agrees(ed, tmp_path)


def test_shifting_references():
    def s(f, at, n, rows=True):
        return shifted(f, "T", "T", rows, at, n)
    assert s("SUM(A2:A10)+A5+S!A5+$A$1", 5, 2) == "SUM(A2:A12)+A7+S!A5+$A$1" and s("SUM(A5:A6)+A:A", 5, -2) == "SUM(#REF!)+A:A" and s("SUM(B:C)", 2, 1, False) == "SUM(C:D)" and s('"A5"&A5', 5, 1) == '"A5"&A6'


def test_an_excel_table_gets_a_column_with_a_name(ed, tmp_path):
    ed.do("insert", sheet=2, what="col", at=4)
    x = ed.parts()["xl/tables/table1.xml"].decode()
    assert 'ref="B2:E5"' in x and re.findall(r'tableColumn id="\d+" name="([^"]+)"', x) == ["名", "x", "列1", "y"] and ed.text("D2", 2) == "列1" and ed.text("G2", 2) == "9"
    ed.do("set", sheet=2, at="C2", cells=[["新名"]])
    assert 'name="新名"' in ed.parts()["xl/tables/table1.xml"].decode() and ed.formula("G2", 2) == "=SUM(Stock[新名])" and ed.text("G2", 2) == "9", "formulas follow the new name"
    with pytest.raises(edit.EditError, match="head row"):
        ed.do("delete", sheet=2, what="row", at=2)


# ---------- tabs

def test_tabs_can_be_added_named_moved_copied_and_deleted(ed, tmp_path):
    ed.do("tab", act="rename", name="新 数据")
    assert "'新 数据'!$D$2:$D$7" in ed.formula("B2", 1) and "'新 数据'!$B$2:$B$7" in ed.parts()["xl/charts/chart1.xml"].decode() and agrees(ed, tmp_path)
    ed.do("tab", act="copy")
    v = ed.view()["sheets"]
    assert [s["name"] for s in v] == ["新 数据", "新 数据 (2)", "My sum", "表"] and {d["k"] for d in ed.view(sheet=1)["draws"]} == {"chart", "pic"}
    assert "'新 数据 (2)'!$B$2:$B$7" in ed.parts()["xl/charts/chart2.xml"].decode() and agrees(ed, tmp_path)
    ed.do("tab", act="move", to=3)
    assert ed.view()["sheets"][3]["name"] == "新 数据" and ed.text("B2", 1) == "46" and agrees(ed, tmp_path)
    ed.do("tab", act="delete", sheet=3)
    assert "#REF!" in ed.formula("B2", 1) and ed.text("B2", 1) == "#REF!" and "xl/worksheets/sheet1.xml" not in ed.parts()
    ed.do("tab", act="add", name="空")
    ed.do("tab", act="hide", sheet="空")
    assert ed.view()["sheets"][-1]["state"] == "hidden" and openpyxl.load_workbook(ed.path).sheetnames[-1] == "空"
    with pytest.raises(edit.EditError):
        ed.do("tab", act="rename", name="a/b")


# ---------- looks, rules, lists, filter, sort

def test_a_look_is_added_and_the_others_stay(ed):
    before = ed.parts()["xl/styles.xml"]
    ed.do("format", ref="A2:B3", set={"b": True, "color": "#C00000", "fill": "FFFF00", "border": "all", "h": "center", "wrap": True, "num": "0.00"})
    k = ed.look("B2")
    assert (k["b"], k["c"], k["bg"], k["h"], k["w"], k["nf"], k["bt"][0]) == (True, "#C00000", "#FFFF00", "center", 1, "0.00", "thin") and ed.text("B2") == "10.00" and ed.look("D2")["nf"] == "#,##0.00"
    xfs = [re.search(rb"<cellXfs.*?</cellXfs>", x, re.S)[0] for x in (before, ed.parts()["xl/styles.xml"])]
    one, two = (re.findall(rb"<xf .*?(?:/>|</xf>)", x) for x in xfs)
    assert two[:len(one)] == one or len(two) > len(one)
    ed.do("format", ref="B2", more=-1)
    assert ed.text("B2") == "10.0"
    ed.do("format", ref="H:H", set={"fill": "00FF00"})
    ed.do("set", at="H50", cells=[["x"]])
    assert ed.look("H50")["bg"] == "#00FF00", "a new cell of the column has its look"
    with pytest.raises(edit.EditError):
        ed.do("format", ref="A1", set={"color": "url(x)"})


def test_rules_and_lists_are_seen_and_can_be_added(ed):
    c = ed.cells("A1:F9")
    assert c[(5, 4)][1]["c"]["bg"] == "#FFC7CE" and "c" not in c[(2, 4)][1] and c[(2, 2)][1]["c"]["bar"][1] == 100 and ed.view(sheet=0, list="F3")["list"] == ["完成", "进行中", "延期"]
    ed.do("rule", ref="E2:E7", kind="formula", formula="=E2<DATE(2026,1,12)", look={"fill": "FF0000"})
    assert [ed.cells(f"E{r}")[(r, 5)][1].get("c", {}).get("bg") for r in (2, 3, 4)] == ["#FF0000", "#FF0000", None]
    ed.do("rule", ref="B2:B7", kind="scale")
    assert ed.cells("B5")[(5, 2)][1]["c"]["bg"] == "#F8696B"
    ed.do("list", ref="F3", values=["是", "否"])
    assert ed.view(sheet=0, list="F3")["list"] == ["是", "否"] and ed.view(sheet=0, list="F2")["list"][0] == "完成"
    openpyxl.load_workbook(ed.path)


def test_sort_and_filter(ed, tmp_path):
    ed.do("sort", ref="A1:F7", keys=[{"col": "B", "down": True}])
    assert [ed.text(f"B{r}") for r in range(1, 8)] == ["数量", "10", "7", "6", "4", "3", "1"] and ed.formula("D3") == "=B3*C3" and ed.text("D9") == "253.00" and agrees(ed, tmp_path)
    ed.do("sort", ref="A1:F7", keys=[{"col": "A"}])
    assert [ed.text(f"A{r}") for r in range(2, 8)] == ["华北", "华东", "华东", "华南", "华南", "西部"], "Chinese words by their sound"
    ed.do("set", at="H9", cells=[["=SUBTOTAL(9,B2:B7)"]])
    ed.do("filter", col="A", keep=["华东"])
    assert ed.text("H9") == "17" and ed.view(sheet=0, sum="B2:B7")["sum"] == "17" and [r for r in ed.view(sheet=0)["rowh"] if r[2] == 0] == [[2, 2, 0], [5, 7, 0]]
    assert next(d for d in ed.view(sheet=0)["draws"] if d["k"] == "chart")["chart"]["series"][0]["v"] == [10, 7], "a chart leaves out rows that are hidden"
    assert [v[:2] for v in ed.view(sheet=0, values="A1")["values"]] == [["华北", 1], ["华东", 2], ["华南", 2], ["西部", 1]]
    ed.do("filter", col="A", keep=None)
    ed.do("filter", col="B", test=[">", "5"])
    assert ed.text("H9") == "23"
    ed.do("filter", off=True)
    assert ed.text("H9") == "31" and not ed.view(sheet=0)["filters"] and not [r for r in ed.view(sheet=0)["rowh"] if r[2] == 0]


def test_merge_freeze_size_sum_and_clean(ed):
    ed.do("merge", ref="H20:I21")
    assert [20, 8, 21, 9] in ed.view(sheet=0)["merges"]
    ed.do("merge", ref="H20", off=True)
    ed.do("freeze", at="C4")
    ed.do("size", what="col", **{"from": 2, "to": 3}, px=140)
    ed.do("size", what="row", **{"from": 5}, hide=True)
    v = ed.view(sheet=0)
    assert [20, 8, 21, 9] not in v["merges"] and v["freeze"] == [3, 2] and [c[2] for c in v["colw"] if c[0] in (2, 3)] == [140, 140] and [5, 5, 0] in v["rowh"]
    ed.do("autosum", ref="C8")
    ed.do("autosum", ref="B2:B4")
    assert ed.formula("C8") == "=SUM(C2:C7)" and ed.formula("B8") == "=SUM(B2:B4)", "the first free cell below"
    ed.do("set", at="K1", cells=[["'  a　b "], ["'12"], ["'2026/3/1"]])
    ed.do("clean", ref="K1:K3", how=["trim", "number", "date"])
    assert [ed.cells(f"K{r}")[(r, 11)][1]["k"] for r in (1, 2, 3)] == ["s", "n", "n"] and ed.text("K1") == "a b" and ed.text("K3") == "2026/3/1"


def test_many_steps_are_one(ed):
    m = ed.do("many", steps=[{"do": "insert", "sheet": 0, "what": "row", "at": 2}, {"do": "set", "sheet": 0, "at": "A2", "cells": [["东北", "2", "3", "=B2*C2"]]}], say="加一行")
    assert m["now"] == 1 and ed.formula("D2") == "=B2*C2" and ed.text("D2") == "6.00"
    with pytest.raises(edit.EditError):
        ed.do("many", steps=[{"do": "set", "sheet": 0, "at": "A1", "cells": [["坏"]]}, {"do": "nothing"}])
    assert ed.text("A1") == "区域", "one bad step and none counts"


# ---------- the workbooks of this app

def test_the_example_workbooks_open_with_the_values_they_have(tmp_path):
    from doc_studio.workbook import demo
    demo.build(tmp_path / "x", ["sales-quarter"], check=False)
    b = Book(next((tmp_path / "x").rglob("sales-quarter.xlsx")).read_bytes())
    e = Engine(b)
    e.stale(True)
    e.settle()
    off = [(k, b.sheets[k[0]].cell(*k[1:]).f, v) for k, v in e.new.items() if str(v) != str(b.sheets[k[0]].cell(*k[1:]).v) and abs(v - b.sheets[k[0]].cell(*k[1:]).v) > 1e-6]
    assert len(e.new) > 50 and not off and not e.unsure


def test_fifty_thousand_rows_open_in_time(tmp_path):
    wb = xlsxwriter.Workbook(str(p := tmp_path / "big.xlsx"), {"constant_memory": True})
    ws = wb.add_worksheet()
    ws.write_formula("K1", "=SUM(B1:B50000)", None, 1249975000)
    for r in range(50000):
        ws.write_row(r, 0, [f"项目{r % 500}", r, r * 1.5, "华东", 46000 + r % 300, r % 7, "进行中", "x"])
        if r:
            ws.write_formula(r, 8, f"=B{r + 1}*2", None, r * 2)
    wb.close()
    blob = p.read_bytes()                                  # the clock of this process: the machine may be busy with something else
    t = time.process_time()
    e = Ed(tmp_path, blob)
    e.view()
    e.view(sheet=0)
    e.view(sheet=0, ref="A1:Z60")
    opened = time.process_time() - t
    t = time.process_time()
    assert e.text("I40000") == str(39999 * 2)
    e.view(sheet=0, ref="A40000:Z40060")
    scroll = time.process_time() - t
    t = time.process_time()
    e.do("set", at="B1", cells=[["5"]])
    step = time.process_time() - t
    t = time.process_time()
    e.do("set", at="B2", cells=[["7"]])
    again = time.process_time() - t
    print(f"open {opened:.2f} s, scroll {scroll * 1000:.0f} ms, first step {step:.2f} s, next {again:.2f} s")
    assert opened < 3 and scroll < .3 and again < 1.5 and e.text("K1") == str(1249975000 + 5 + 6) and e.text("I2") == "14"


# ---------- charts, pictures, AI

@pytest.mark.parametrize("kind", ["column", "bar", "line", "pie", "area", "scatter"])
def test_a_native_chart_is_added_and_the_old_one_keeps_its_bytes(ed, tmp_path, kind):
    before = ed.parts()
    ed.do("chart", ref="A1:B7" if kind != "scatter" else "B1:C7", type=kind, title="数量")
    x = ed.parts()
    assert x["xl/charts/chart1.xml"] == before["xl/charts/chart1.xml"] and "'" not in re.search(rb"<c:f>[^<]*</c:f>", x["xl/charts/chart2.xml"])[0].decode()
    got = [d["chart"] for d in ed.view(sheet=0)["draws"] if d["k"] == "chart"]
    assert len(got) == 2 and got[1]["series"][0]["v"] == ([10, 4, 7, 1, 6, 3] if kind != "scatter" else [2.5, 10, 3, 99.5, 1.25, 20]) and got[1]["title"] == "数量"
    ws = openpyxl.load_workbook(ed.path)["数据"]
    assert len(ws._charts) == 2, "another reader finds both charts"
    ed.do("chart", sheet=1, ref="A1:B5", type=kind)
    assert len(openpyxl.load_workbook(ed.path)["My sum"]._charts) == 1, "a sheet that had no drawing"
    ed.do("draw", n=2, off=True)
    assert [d["k"] for d in ed.view(sheet=0)["draws"]] == ["pic", "chart"] and "xl/charts/chart2.xml" not in ed.parts()
    ed.do("draw", n=1, at="C30", dx=5, dy=5, px=[300, 200])
    d = ed.view(sheet=0)["draws"][1]
    assert d["from"] == [30, 3, 5, 5] and d["ext"] == [300, 200] and d["chart"]


def _ai(ed, answers, text="改一下", ref="D2:D7", seen=None):
    from deck_engine.studio.edit import sheet_ai
    it = iter(answers)

    def model(system, prompt):
        if seen is not None:
            seen.append(prompt)
        return next(it)
    return sheet_ai.ask(ed.path, {"sheet": 0, "ref": ref, "text": text}, model)


def test_ai_steps_are_shown_first_and_are_one_undo(ed):
    before, seen = ed.path.read_bytes(), []
    j = _ai(ed, [{"say": "金额加税 | Tax", "steps": [{"do": "set", "ref": "D2:D7", "text": "=B2*C2*(1+Rate)"}]}], seen=seen)
    assert j["n"] >= 7 and j["big"] and not j["warn"] and j["changes"][0]["at"] == "D2" and j["changes"][0]["now"] == "27.50" and [2, 4, 7, 4] in j["areas"][0]
    assert ed.path.read_bytes() == before and "D2: =B2*C2 -> 25.00" in seen[0] and "Selected: D2:D7" in seen[0]
    ed.do("many", steps=j["steps"], say=j["say"])
    assert ed.text("D9") == "278.30"
    edit.go(ed.store, ed.id, 0)
    assert ed.text("D9") == "253.00"


def test_ai_gets_its_mistake_back_and_figures_of_its_own_are_named(ed):
    seen = []
    j = _ai(ed, [{"steps": [{"do": "set", "at": "H5", "cells": [["=SUM(B2:"]]}], "say": "x"}, {"steps": [{"do": "set", "at": "H5", "cells": [["777"]]}], "say": "x"}], seen=seen)
    assert "not complete" in seen[1] and j["warn"] == ["777"] and not j["big"]
    assert _ai(ed, [{"steps": [], "ask": {"q": "哪一列？", "choices": ["数量", "金额"]}}])["ask"]["choices"] == ["数量", "金额"]
    assert _ai(ed, [{"steps": [], "explain": "D2 是数量乘单价。"}])["explain"].startswith("D2")
    with pytest.raises(edit.EditError, match="cannot be done"):
        _ai(ed, [{"steps": [{"do": "fly"}]}] * 3)


# ---------- the page

EXCEL = """<html xmlns:x="urn:schemas-microsoft-com:office:excel"><head><style><!--
.xl65 {mso-number-format:"\\#\\,\\#\\#0\\.00"; text-align:right;}
.xl66 {font-weight:700; background:#FFFF00; color:red;}
--></style></head><body><table><tr height=20><td class=xl66 colspan=2 style='width:96pt'>季度</td></tr><tr><td>甲</td><td class=xl65 align=right>1,234.50</td></tr></table></body></html>"""


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    import threading

    import uvicorn
    from playwright.sync_api import sync_playwright

    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    mp = pytest.MonkeyPatch()
    mp.setenv("DECK_STUDIO_PREWARM", "0")
    mp.setattr(studio, "STORE", store := tmp_path_factory.mktemp("web"))
    mp.setattr(model, "available", lambda: False)
    server = uvicorn.Server(uvicorn.Config(studio.create_app(), host="127.0.0.1", port=0, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(.05)
    base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge", None):
            try:
                b = p.chromium.launch(channel=ch, args=["--no-sandbox"])
                break
            except Exception:
                continue
        assert b is not None, "no Chrome, Edge or Playwright Chromium"
        yield base, b, store
        b.close()
    server.should_exit = True
    th.join(10)
    mp.undo()


class Page:
    def __init__(self, page, blob, name="样例.xlsx", **ctx):
        base, chrome, self.store = page
        self.ed = Ed(self.store, blob, name)
        c = chrome.new_context(**{"viewport": {"width": 1366, "height": 768}, "locale": "zh-CN", **ctx})
        c.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        self.pg, self.errs = c.new_page(), []
        self.pg.on("pageerror", lambda e: self.errs.append(str(e)))
        self.pg.goto(f"{base}/edit/#/{self.ed.id}")
        self.pg.wait_for_selector(".xs-t")
        self.saved()

    def saved(self):
        self.pg.wait_for_timeout(60)
        self.pg.wait_for_function("document.querySelector('.e-top .saved') && document.querySelector('.e-top .saved').textContent === '已保存'")
        self.pg.wait_for_timeout(250)

    def go(self, ref):
        self.pg.fill(".xs-fx input", ref)
        self.pg.keyboard.press("Enter")

    def type(self, *keys):
        for k in keys:
            self.pg.keyboard.press(k[1:-1]) if k.startswith("<") else self.pg.keyboard.type(k)

    def seen(self, text):
        return self.pg.locator(".xs-t", has_text=re.compile("^" + re.escape(text) + "$")).count()


def test_a_person_types_fills_pastes_inserts_and_undoes(page, tmp_path):
    p = Page(page, sample(tmp_path / "s.xlsx").read_bytes())
    pg, ed = p.pg, p.ed
    p.go("B2")
    p.type("20", "<Tab>", "3", "<Enter>")
    p.saved()
    assert ed.text("D2") == "60.00" and p.seen("60.00") and pg.input_value(".xs-fx input") == "B3", "Enter goes back to where the tabs began"
    p.go("G2")
    p.type("=D2*2", "<Control+Enter>")
    p.saved()
    h = pg.locator(".xs-fill").bounding_box()
    pg.mouse.move(h["x"] + 4, h["y"] + 4)
    pg.mouse.down()
    pg.mouse.move(h["x"], h["y"] + 105, steps=6)
    pg.mouse.up()
    p.saved()
    assert ed.formula("G7") == "=D7*2" and ed.text("G7") == "120.00"
    p.go("A25")
    pg.evaluate("""([h, t]) => { const d = new DataTransfer(); d.setData('text/html', h); d.setData('text/plain', t);
        document.activeElement.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }""", [EXCEL, "季度\t\r\n甲\t1,234.50"])
    p.saved()
    assert ed.text("B26") == "1,234.50" and ed.look("A25")["bg"] == "#FFFF00" and ed.look("A25")["c"].upper() == "#FF0000" and [25, 1, 25, 2] in ed.view(sheet=0)["merges"]
    p.go("A1:D3")
    p.type("<Control+c>")
    p.go("A30")
    p.type("<Control+v>")
    p.saved()
    assert ed.formula("D31") == "=B31*C31" and pg.evaluate("navigator.clipboard.readText()").splitlines()[1] == "华东\t20\t3\t60.00"
    p.go("3:3")
    p.type("<Control+=>")
    p.saved()
    assert ed.formula("D10") == "=SUM(D2:D8)"
    p.type("<Control+z>")
    p.saved()
    assert ed.formula("D9") == "=SUM(D2:D7)"
    p.type("<Control+y>")
    p.saved()
    assert ed.formula("D10") == "=SUM(D2:D8)" and not p.errs, p.errs
    pg.context.close()


def test_chinese_input_is_not_cut_in_half_and_a_formula_can_be_pointed(page, tmp_path):
    p = Page(page, sample(tmp_path / "s.xlsx").read_bytes())
    pg, ed = p.pg, p.ed
    p.go("H5")
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("Input.imeSetComposition", {"text": "zhong", "selectionStart": 5, "selectionEnd": 5})
    pg.wait_for_timeout(80)
    assert ed.text("H5") == "" and pg.input_value(".xs-in") == "zhong"
    pg.evaluate("document.querySelector('.xs-in').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }))")
    pg.wait_for_timeout(80)
    assert pg.input_value(".xs-in") == "zhong", "the Enter that chooses a word does not close the cell"
    cdp.send("Input.insertText", {"text": "中国"})
    p.type("<Enter>")
    p.saved()
    assert ed.text("H5") == "中国"
    p.type("=SU", "<Tab>")
    b = pg.locator(".xs-view").bounding_box()

    def at(r, c):
        return b["x"] + 48 + 64 * (c - 1) + 30, b["y"] + 22 + 20 * (r - 1) + 10
    pg.mouse.move(*at(2, 2))
    pg.mouse.down()
    pg.mouse.move(*at(7, 2), steps=4)
    pg.mouse.up()
    assert pg.input_value(".xs-fx textarea") == "=SUM(B2:B7"
    p.type("<Enter>")
    p.saved()
    assert ed.formula("H6") == "=SUM(B2:B7)" and ed.text("H6") == "31"
    pg.mouse.dblclick(*at(4, 1))
    p.type("<End>", "旧", "<Escape>")
    p.go("A4")
    assert ed.text("A4") == "华东" and pg.input_value(".xs-fx textarea") == "华东" and not p.errs, p.errs
    pg.context.close()


def test_ai_on_the_page_shows_first_and_counts_after_a_yes(page, tmp_path, monkeypatch):
    from deck_engine.studio import kb_fill
    from deck_engine.studio.cases import ai
    monkeypatch.setattr(ai, "ready", lambda: (True, "x"))
    monkeypatch.setattr(kb_fill, "ask", lambda *a, **k: {"say": "加一列 | A column", "steps": [{"do": "set", "ref": "G2:G7", "text": "=D2*2"}]})
    p = Page(page, sample(tmp_path / "s.xlsx").read_bytes())
    p.go("G2:G7")
    p.pg.click(".xs-bar .ai")
    p.pg.locator(".e-side textarea").fill("金额翻倍")
    p.type("<Enter>")
    p.pg.get_by_role("button", name="就这样改").wait_for()
    assert p.ed.text("G2") == "" and p.pg.locator(".xs-new").count() and p.pg.locator(".xs-chg div").count() == 6 and p.pg.locator(".xs-new.t").count() == 6
    assert "null" not in p.pg.locator(".e-side").text_content()
    p.pg.get_by_role("button", name="就这样改").click()
    p.saved()
    assert p.ed.text("G2") == "50.00" and edit.state(edit.path(p.store, p.ed.id)[1])["history"][-1]["by"] == "model" and not p.errs
    p.pg.context.close()


def test_the_phone_and_every_button_has_a_name(page, tmp_path):
    p = Page(page, sample(tmp_path / "s.xlsx").read_bytes(), viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    pg = p.pg
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390
    b = pg.locator(".xs-view").bounding_box()
    pg.touchscreen.tap(b["x"] + 48 + 64 * 2 + 20, b["y"] + 22 + 70)
    pg.wait_for_timeout(150)
    assert pg.input_value(".xs-fx input") == "C4" and pg.evaluate("document.querySelector('.xs-in').inputMode") == "none", "one tap selects and does not open the keyboard"
    pg.touchscreen.tap(b["x"] + 48 + 64 * 2 + 20, b["y"] + 22 + 70)
    pg.wait_for_timeout(150)
    p.type("5", "<Enter>")
    p.saved()
    assert p.ed.text("C4") == "35"
    bad = pg.evaluate("""[...document.querySelectorAll('.xs button, .xs input, .xs select, .xs textarea')].filter((b) => !(b.getAttribute('aria-label') || b.textContent.trim())).map((b) => b.outerHTML.slice(0, 120))""")
    assert not bad and not p.errs, (bad, p.errs)
    pg.context.close()
