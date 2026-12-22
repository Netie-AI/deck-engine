"""Record workbooks in the user's own look (app_studio/logbook.py). The template is built here with fictional rows."""
import datetime as dt
import json

import openpyxl
import pytest
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink

from app_studio import logbook as L

NAVY, BAND1, BAND2, GREEN, YELLOW = "1F3864", "DEEAF6", "BDD6EE", "92D050", "FFFF00"
DAILY = ["工作日期", "任务", "循环阶段", "状态", "工作进展", "下一步计划", "备注"]
WEEKLY = ["周", "类型", "事项", "内容", "状态", "对应记录"]


def fill(c):
    return PatternFill("solid", fgColor=c)


def _header(ws, cols, row=2):
    for j, h in enumerate(cols, 2):
        c = ws.cell(row, j, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fill(NAVY)


def make_template(path):
    wb = openpyxl.Workbook()
    toc = wb.active
    toc.title = "目录"
    _header(toc, ["页签", "内容", "已完成", "合计"], row=4)
    for r, name in ((5, "11月日报"), (6, "11月周报")):
        toc.cell(r, 2, name).hyperlink = Hyperlink(ref=f"B{r}", location=f"'{name}'!A1")
        toc.cell(r, 3, "2026 年 11 月的记录")
        toc.cell(r, 4, f"=COUNTIF('{name}'!E3:E300,\"已完成\")")
        toc.cell(r, 5, f"=SUM(D{r}:D{r})")
    toc.cell(8, 2, "颜色说明")
    ws = wb.create_sheet("11月日报")
    ws["B1"] = "2026年11月"
    _header(ws, DAILY)
    rows = [("2026-11-02", "示例训练营开班", "学习", "已完成"), ("2026-11-03", "示例产品课程", "学习", "已完成"),
            ("2026-11-04", "示例工勘演练", "应用", "进行中")]
    for i, (d, t, s, st) in enumerate(rows):
        r = 3 + i
        ws.cell(r, 2, dt.datetime.fromisoformat(d))
        for j, v in enumerate((t, s, st, "1) 我做了什么：示例", "无", "无"), 3):
            ws.cell(r, j, v)
        for j in range(2, 9):
            ws.cell(r, j).fill = fill(BAND1 if r % 2 else BAND2)
        ws.cell(r, 5).fill = fill(GREEN if st == "已完成" else YELLOW)
    ws.cell(7, 2, "16/12")                       # a scribbled note, not a record
    ws.cell(7, 3, "study the exam bank")
    for w, colr in (("已完成", GREEN), ("进行中", YELLOW), ("未开始", "FF7C80")):
        ws.conditional_formatting.add("E3:E300", FormulaRule(formula=[f'$E3="{w}"'], fill=fill(colr)))
    dv = DataValidation(type="list", formula1='"已完成,进行中,未开始"')
    dv.add("E3:E300")
    ws.add_data_validation(dv)
    dv2 = DataValidation(type="list", formula1='"学习,应用,对标,复盘,分享,事务"')
    dv2.add("D3:D300")
    ws.add_data_validation(dv2)
    for col, w in zip("BCDEFGH", (11, 28, 12, 10, 58, 30, 26)):
        ws.column_dimensions[col].width = w
    wk = wb.create_sheet("11月周报")
    _header(wk, WEEKLY)
    wk.merge_cells("B3:G3")
    wk["B3"] = "第 1 周　11-02 至 11-06"
    wk["B3"].font = Font(bold=True, color="FFFFFF")
    for j in range(2, 8):
        wk.cell(3, j).fill = fill("C55A11")
    for j, v in enumerate((1, "本周学习", "示例产品", "示例内容", "已完成", None), 2):
        wk.cell(4, j, v).fill = fill(BAND1)
    wk.cell(4, 3).fill = fill("9BC2E6")
    wk.cell(4, 6).fill = fill(GREEN)
    wb.save(path)
    return path


DEC = [
    {"工作日期": "2026-12-15", "任务": "示例机房工勘", "循环阶段": "应用", "状态": "已完成", "工作进展": "1) 我做了什么：逐项对照",
     "下一步计划": "出工勘表", "备注": "合作对象：示例同事"},
    {"工作日期": "2026-12-15", "任务": "示例布置图", "循环阶段": "应用", "状态": "进行中", "工作进展": "1) 我做了什么：画平面图",
     "下一步计划": "无", "备注": "无"},
    {"工作日期": "2026-12-16", "任务": "示例题库整理", "循环阶段": "学习", "状态": "进行中", "工作进展": "成绩待补",
     "下一步计划": "无", "备注": "无"},
]


def test_learn_reads_columns_values_and_month_tabs(tmp_path):
    wb = openpyxl.load_workbook(make_template(tmp_path / "t.xlsx"))
    prof = L.learn(wb)
    d = L.describe(prof)["sheets"]["11月日报"]
    assert d["family"] == "日报" and d["month"] == 11 and d["date_column"] == "工作日期"
    assert d["allowed"]["状态"] == ["已完成", "进行中", "未开始"]
    assert d["value_colours"]["状态"]["已完成"] == GREEN
    assert prof["toc"] == "目录"
    assert L.describe(prof)["sheets"]["11月周报"]["sections"] == 1


def test_fill_new_month_tab_in_the_templates_look(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    out = tmp_path / "o.xlsx"
    res = L.fill(src, DEC, out, family="日报")
    assert res["added"] == 3 and not res["issues"]
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames.index("12月日报") == wb.sheetnames.index("11月周报") + 1
    ws = wb["12月日报"]
    assert ws["B1"].value == "2026年12月"                     # month label follows the tab
    assert ws["B2"].value == "工作日期" and ws["B2"].fill.fgColor.rgb.endswith(NAVY)
    assert ws["C3"].value == "示例机房工勘" and ws["E3"].fill.fgColor.rgb.endswith(GREEN)
    assert ws["E4"].fill.fgColor.rgb.endswith(YELLOW)
    assert ws.data_validations.dataValidation and len(ws.conditional_formatting)
    assert ws.column_dimensions["F"].width == 58
    toc = wb["目录"]
    links = {toc.cell(r, 2).hyperlink.location for r in range(5, 9) if toc.cell(r, 2).hyperlink}
    assert "'12月日报'!A1" in links
    row = next(r for r in range(5, 9) if toc.cell(r, 2).value == "12月日报")
    assert toc.cell(row, 4).value == "=COUNTIF('12月日报'!E3:E300,\"已完成\")"
    assert toc.cell(row, 5).value == f"=SUM(D{row}:D{row})"
    assert toc.cell(row, 3).value == "2026 年 12 月的记录"
    assert toc.cell(8, 2).value == "颜色说明"                 # the row below is kept, not overwritten
    rep = L.check(out, DEC, run_office=False, touched=res["written"])
    assert rep["fails"] == 0, rep["issues"]
    assert any("成绩待补" in u for u in rep["unverified"])


def test_fill_is_idempotent(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    L.fill(src, DEC, tmp_path / "a.xlsx", family="日报")
    res = L.fill(tmp_path / "a.xlsx", DEC, tmp_path / "b.xlsx", family="日报")
    assert res["added"] == 0 and res["already_there"] == 3


def test_stray_rows_are_reported_and_tidy_moves_them(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    rep = L.check(src, run_office=False)
    assert any(i["rule"] == "stray" and i["where"] == "11月日报!B7" for i in rep["issues"])
    L.fill(src, DEC, tmp_path / "o.xlsx", family="日报", tidy=True)
    wb = openpyxl.load_workbook(tmp_path / "o.xlsx")
    assert wb["11月日报"]["C7"].value is None
    t = wb[L.TIDY]
    assert ["11月日报", 7, "16/12", "study the exam bank"] == [c.value for c in t[2]][:4]


def test_trailing_space_tab_and_wrong_label_are_fixed(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    wb = openpyxl.load_workbook(src)
    c = wb.copy_worksheet(wb["11月日报"])
    c.title = "12月日报 "
    for r in range(3, 8):
        for j in range(2, 9):
            c.cell(r, j).value = None
    wb.save(src)
    rep = L.check(src, run_office=False)
    rules = {i["rule"] for i in rep["issues"]}
    assert {"tab-name", "month-label"} <= rules and not rep["shippable"]
    res = L.fill(src, DEC, tmp_path / "o.xlsx", family="日报")
    assert any("renamed" in x for x in res["log"]) and any("month label" in x for x in res["log"])
    out = openpyxl.load_workbook(tmp_path / "o.xlsx")
    assert "12月日报" in out.sheetnames and out["12月日报"]["B1"].value == "2026年12月"


def test_gates_catch_bad_values_glyphs_banned_words_and_wrong_month(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    bad = [dict(DEC[0], 状态="完成了"), dict(DEC[1], 工作进展="结论\u2014先改造"), dict(DEC[2], 备注="用 Netie 做的")]
    L.fill(src, bad, tmp_path / "o.xlsx", family="日报")
    wb = openpyxl.load_workbook(tmp_path / "o.xlsx")
    wb["12月日报"]["B5"].value = dt.datetime(2026, 11, 30)
    wb.save(tmp_path / "o.xlsx")
    rep = L.check(tmp_path / "o.xlsx", banned=["Netie"], run_office=False)
    rules = {i["rule"] for i in rep["issues"] if i["level"] == "fail"}
    assert {"allowed", "glyph", "banned", "wrong-month"} <= rules
    assert not rep["shippable"] and all(line.startswith("[") for line in L.repair_lines(rep))


def test_sections_and_links_to_the_day(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    L.fill(src, DEC, tmp_path / "a.xlsx", family="日报")
    weekly = [{"周": 9, "类型": "本周工作", "事项": "示例工勘", "内容": "逐项对照", "状态": "已完成", "_month": 12,
               "_family": "周报", "_section": "第 9 周　12-14 至 12-18",
               "_link": {"col": "对应记录", "family": "日报", "date": "2026-12-15", "text": "日报 12-15"}},
              {"周": 9, "类型": "本周学习", "事项": "示例题库", "内容": "整理", "状态": "进行中", "_month": 12,
               "_family": "周报", "_section": "第 9 周　12-14 至 12-18"}]
    res = L.fill(tmp_path / "a.xlsx", weekly, tmp_path / "b.xlsx")
    assert res["added"] == 2 and not res["issues"]
    assert openpyxl.load_workbook(tmp_path / "b.xlsx").sheetnames == ["目录", "11月日报", "11月周报", "12月日报", "12月周报"]
    ws = openpyxl.load_workbook(tmp_path / "b.xlsx")["12月周报"]
    assert ws["B3"].value.startswith("第 9 周") and "B3:G3" in [str(m) for m in ws.merged_cells.ranges]
    assert ws["B3"].fill.fgColor.rgb.endswith("C55A11")
    assert ws["C4"].fill.fgColor.rgb.endswith("9BC2E6")         # 类型 colour learned from the template row
    assert ws["G4"].value == "日报 12-15" and ws["G4"].hyperlink.location == "'12月日报'!B3"
    assert L.check(tmp_path / "b.xlsx", run_office=False)["fails"] == 0


def test_link_to_a_missing_day_fails(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    rec = [{"周": 9, "类型": "本周工作", "事项": "x", "内容": "y", "_month": 12, "_family": "周报",
            "_link": {"col": "对应记录", "family": "日报", "date": "2026-12-20"}}]
    L.fill(src, DEC, tmp_path / "a.xlsx", family="日报")
    res = L.fill(tmp_path / "a.xlsx", rec, tmp_path / "b.xlsx")
    assert res["issues"] and res["issues"][0]["rule"] == "link"


def test_floor_splits_dated_notes_and_marks_them(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    res = L.notes_to_records("16/12 study HCIE；complete the 工勘表\n15/12 consult sales about 950\n", src, "12月日报",
                             None, year=2026)
    recs = res["records"]
    assert res["by"] == "floor" and len(recs) == 3 and not res["problems"]
    assert recs[0]["工作日期"] == "2026-12-16" and recs[0]["循环阶段"] == "学习" and recs[0]["状态"] == "进行中"
    assert all("待确认" in r["备注"] for r in recs)


def test_model_answer_is_repaired_until_it_passes(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    answers = iter([
        json.dumps({"records": [{"工作日期": "2026-12-16", "任务": "题库", "状态": "做完了"}]}),
        json.dumps({"records": [{"工作日期": "2026-12-16", "任务": "题库", "状态": "进行中"}]}),
    ])
    prompts = []

    def ask(prompt, system=""):
        prompts.append(prompt)
        return next(answers)

    res = L.notes_to_records("16/12 题库", src, "12月日报", ask, rounds=2)
    assert res["by"] == "model" and res["rounds"] == 1 and not res["problems"]
    assert "状态 must be one of" in prompts[1]
    assert "示例训练营开班" in prompts[0]                         # the template's own rows are the style examples


def test_cli_fill_and_check(tmp_path, capsys):
    src = make_template(tmp_path / "t.xlsx")
    (tmp_path / "r.json").write_text(json.dumps(DEC, ensure_ascii=False), encoding="utf-8")
    code = L.main(["fill", str(src), str(tmp_path / "r.json"), "-o", str(tmp_path / "o.xlsx"), "--family", "日报"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["fill"]["added"] == 3 and out["check"]["fails"] == 0


def test_january_after_december_is_the_next_year(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    L.fill(src, DEC, tmp_path / "a.xlsx", family="日报")
    jan = [dict(DEC[0], 工作日期="2027-01-04")]
    res = L.fill(tmp_path / "a.xlsx", jan, tmp_path / "b.xlsx", family="日报")
    assert res["added"] == 1 and not res["issues"]
    wb = openpyxl.load_workbook(tmp_path / "b.xlsx")
    assert wb["1月日报"]["B1"].value == "2027年1月"
    assert wb.sheetnames == ["目录", "11月日报", "11月周报", "12月日报", "1月日报"]
    toc = wb["目录"]
    row = next(r for r in range(5, 12) if toc.cell(r, 2).value == "1月日报")
    assert toc.cell(row, 3).value == "2027 年 1 月的记录"
    assert L.check(tmp_path / "b.xlsx", jan, run_office=False, family="日报")["fails"] == 0


def test_a_record_of_another_year_does_not_go_into_the_old_tab(tmp_path):
    src = make_template(tmp_path / "t.xlsx")
    res = L.fill(src, [dict(DEC[0], 工作日期="2027-11-04")], tmp_path / "o.xlsx", family="日报")
    assert res["added"] == 0 and [i["rule"] for i in res["issues"]] == ["wrong-year"]


def test_the_users_file_is_not_overwritten_and_losses_are_said(tmp_path):
    import zipfile
    src = make_template(tmp_path / "t.xlsx")
    with pytest.raises(ValueError, match="never overwritten"):
        L.fill(src, DEC, src, family="日报")
    with zipfile.ZipFile(src, "a") as z:      # openpyxl does not carry macros over
        z.writestr("xl/vbaProject.bin", b"fictional")
    res = L.fill(src, DEC, tmp_path / "o.xlsx", family="日报")
    assert [i["rule"] for i in res["issues"]] == ["lost"] and "macro" in res["issues"][0]["fix"]


def test_notes_stay_on_the_computer_without_an_intranet_model(tmp_path, monkeypatch, capsys):
    from app_studio.__main__ import main
    from deck_engine.studio import harness
    from intake import reach
    src = make_template(tmp_path / "t.xlsx")
    (tmp_path / "n.txt").write_text("16/12 study HCIE", encoding="utf-8")
    monkeypatch.setattr(reach, "check", lambda: (False, "provider 'deepseek' is not on the intranet list"))
    monkeypatch.setattr(harness, "asker", lambda *a, **k: pytest.fail("the notes were sent to a model"))
    assert main(["logbook", "notes", str(src), str(tmp_path / "n.txt"), "--sheet", "12月日报", "-o", str(tmp_path / "r.json")]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)["by"] == "floor" and "intranet list" in got.err
