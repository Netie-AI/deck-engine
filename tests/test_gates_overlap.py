"""Gates overlap: glossary (seed synonyms plus string similarity) and artifact x gate reuse matrix
from a folder of fictional checklists in md, txt, docx and xlsx."""
import openpyxl
import pytest
from docx import Document

from gates import cli
from gates import ontology as O
from gates import overlap as OV


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "checklists"
    f.mkdir()
    (f / "DTRB 检查表 (示例).md").write_text(
        "# DTRB 检查表 (示例, 虚构)\n- 工勘报告: 供电与机柜\n- BOQ 与配置清单一致\n- 风险清单 有责任人\n"
        "- risk assessment done\n- 联系人: someone@example.com\n", encoding="utf-8")
    (f / "ATB checklist.txt").write_text(
        "ATB checklist (fictional)\n1. site survey attached\n2. bill of quantities checked\n3. risk assesment done\n"
        "4. scope of work signed\n", encoding="utf-8")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["检查项", "材料", "说明"])
    ws.append(["1", "现场勘测", "示例"])
    ws.append(["2", "交付计划", "里程碑"])
    ws.append(["3", "风险登记表", "示例"])
    wb.save(f / "DR1 清单.xlsx")
    d = Document()
    d.add_heading("PMO 例行检查 (示例)", 1)
    d.add_paragraph("项目周报")
    d.add_paragraph("里程碑计划")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "风险清单"
    t.rows[0].cells[1].text = "每两周更新"
    d.save(f / "PMO 模板.docx")
    return f


def test_glossary_merges_seed_synonyms_across_files(folder, tmp_path):
    r = OV.run(folder, tmp_path / "out")
    g = {row["canonical"]: row for row in r["glossary"]}
    survey = g["工勘报告"]
    assert {"现场勘测", "site survey"} <= set(survey["aliases"]) | {survey["canonical"]}
    assert len(survey["source"]) >= 3 and survey["artifact"] == "site_survey" and survey["status"] == "unconfirmed"
    risk = g["风险清单"]
    assert "风险登记表" in risk["aliases"] and len(risk["source"]) >= 3
    assert "bill of quantities" in g["BOQ"]["aliases"]
    assert all(row["status"] == "unconfirmed" for row in r["glossary"])


def test_similar_terms_cluster_without_seed(folder, tmp_path):
    r = OV.run(folder, tmp_path / "out")
    row = next(x for x in r["glossary"] if "risk assessment done" in [x["canonical"]] + x["aliases"])
    assert "risk assesment done" in [row["canonical"]] + row["aliases"] and row["artifact"] is None
    assert len(row["source"]) == 2


def test_private_values_never_become_terms(folder, tmp_path):
    r = OV.run(folder, tmp_path / "out")
    assert not any("example.com" in t or "someone" in t for row in r["glossary"] for t in [row["canonical"]] + row["aliases"])


def test_reuse_matrix(folder, tmp_path):
    r = OV.run(folder, tmp_path / "out")
    m = {row["artifact"]: row for row in r["reuse"]["rows"]}
    assert m["site_survey"]["cells"]["DTRB"] == "RM1"        # required by the draft ontology and named in a DTRB list
    assert m["site_survey"]["cells"]["ATB"] == "M1"          # named in the ATB list, not required there
    assert m["risk_register"]["files_mentioning"] == 3        # the ATB list spells it "risk assesment": no seed alias
    need = sum(1 for g in O.load()["gates"] if "delivery_plan" in g["required_artifacts"])
    assert m["delivery_plan"]["gates_needing"] == need
    files = {f["file"]: f for f in r["reuse"]["files"]}
    assert files["DR1 清单.xlsx"]["gates"] == ["DR1"] and "delivery_plan" in files["DR1 清单.xlsx"]["artifacts"]


def test_outputs_xlsx_and_md(folder, tmp_path, capsys):
    out = tmp_path / "out"
    assert cli.main(["overlap", str(folder), "-o", str(out)]) == 0
    wb = openpyxl.load_workbook(out / "overlap.xlsx")
    assert wb.sheetnames == ["glossary", "reuse", "terms"]
    assert [c.value for c in wb["glossary"][1]] == list(OV.GLOSSARY_COLS)
    assert [c.value for c in wb["glossary"][1]][:4] == ["canonical", "aliases", "source", "status"]
    assert wb["reuse"]["A1"].value == "artifact"
    md = (out / "overlap.md").read_text(encoding="utf-8")
    assert "## Glossary" in md and "## Artifact x gate reuse" in md and "unconfirmed" in md
    assert "\u2014" not in md and "\u2192" not in md
    assert "4 files" in capsys.readouterr().out
