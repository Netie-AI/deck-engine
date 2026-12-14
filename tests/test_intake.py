"""Intake: any file in, a masked, classified catalog record out (docs/INTAKE.md, docs/LANES.md).

All data is fictional. The model is stubbed; tier 1 OCR is a fake engine except in one test that uses
the real one when it is installed and checks the visible degradation when it is not.
"""
from __future__ import annotations

import json
import re

import pytest

from conftest import ROOT, make_pdf
from test_intake_helpers import (docx, env, fake_tier1, intranet_model, no_tier1, png, pptx,  # noqa: F401
                                 xlsx)

from intake import classify, mask, ocr, org, pipeline, report, store, to_text

CONTRACT = {"id", "file", "received", "uploader", "region", "dept", "team", "role", "doc_type", "artifact",
            "confidence", "project", "task", "text", "ocr", "masked", "secrecy", "status", "ask"}


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


# ---------------------------------------------------------------- to_text

def test_every_type_becomes_markdown_with_markers(env, tmp_path):
    d = docx(tmp_path / "a.docx", "Weekly report W49 (fictional)", ["本周 finished the rack plan."])
    md = to_text.convert(d.name, d.read_bytes())["markdown"]
    assert md.startswith("# Weekly report W49")
    p = pptx(tmp_path / "b.pptx", [("DTRB review", "评审要素"), ("Risks", "交付风险")])
    md = to_text.convert(p.name, p.read_bytes())["markdown"]
    assert "[slide 1]" in md and "[slide 2]" in md and "DTRB review" in md
    x = xlsx(tmp_path / "c.xlsx", {"BOQ": [["型号", "数量"], ["Server A", 4]], "Cover": [["Fictional"]]})
    c = to_text.convert(x.name, x.read_bytes())
    assert "[sheet BOQ]" in c["markdown"] and "| Server A | 4 |" in c["markdown"]
    assert c["sheets"] == ["BOQ", "Cover"]            # the one-row cover sheet still names the file
    pdf = make_pdf([{"text": [(72, 700, 14, "Site survey report, fictional site, page one of two")]},
                    {"text": [(72, 700, 14, "Floor load and power supply checked at the fictional hall")]}])
    c = to_text.convert("s.pdf", pdf)
    assert "[page 1]" in c["markdown"] and "[page 2]" in c["markdown"] and not c["images"]
    c = to_text.convert("t.csv", "task,minutes\nboq,30\n".encode())
    assert "| task | minutes |" in c["markdown"]


def test_scanned_pdf_pages_and_picture_slides_go_to_ocr(env, tmp_path):
    pdf = make_pdf([{"text": [(72, 700, 14, "A real text page with enough characters to count as native")]},
                    {"rect": (100, 100, 200, 200, (200, 200, 200))}])
    c = to_text.convert("scan.pdf", pdf)
    assert [i["page"] for i in c["images"]] == [2]
    p = pptx(tmp_path / "deck.pptx", [("Plan", "里程碑 milestone dates for the fictional project")], picture=png("x"))
    c = to_text.convert(p.name, p.read_bytes())
    assert [i["page"] for i in c["images"]] == [2]


# ---------------------------------------------------------------- OCR tiers

def test_tier1_missing_degrades_visibly_and_never_hides_the_file(env, tmp_path, monkeypatch):
    no_tier1(monkeypatch)
    f = tmp_path / "photo.png"
    f.write_bytes(png("Total RM 12,500.00"))
    rec = pipeline.add(f, uploader="u1")
    assert any("tier 1 unavailable" in n for n in rec["notes"])
    assert any("tier 2 not used" in n for n in rec["notes"])
    assert rec["ocr"]["tier"] == 0 and rec["ocr"]["low_conf_pages"] == [1] and rec["ocr"]["unread_pages"] == [1]
    assert rec["status"] == "ask" and "(no text read on this page)" in pipeline.text_of(rec["id"])


def test_tier1_confident_page_stays_local_and_flags_numbers(env, tmp_path, monkeypatch):
    eng = fake_tier1(monkeypatch, [("BOQ fictional\nTotal RM 12,500.00 for 24 units on 2026-12-07", 0.93)])
    calls = intranet_model(monkeypatch, see=lambda p, i: "should not be called")
    f = tmp_path / "boq_scan.png"
    f.write_bytes(png("x"))
    rec = pipeline.add(f, uploader="u1")
    assert eng.calls == 1 and calls["see"] == []
    assert rec["ocr"]["tiers"] == [0, 1, 3] and rec["ocr"]["tier"] == 3 and rec["ocr"]["low_conf_pages"] == []
    flags = {(u["kind"], u["value"]) for u in rec["ocr"]["unchecked"]}
    assert {("amount", "RM 12,500.00"), ("quantity", "24 units"), ("date", "2026-12-07")} <= flags
    assert all(u["note"] == "OCR source, not checked" for u in rec["ocr"]["unchecked"])
    assert "OCR tier 1, confidence 0.93; numbers not checked" in pipeline.text_of(rec["id"])


def test_only_weak_pages_escalate_to_tier2(env, monkeypatch):
    eng = fake_tier1(monkeypatch, [("clear page one text", 0.91), ("bl#rr; p@ge", 0.31), ("clear page three", 0.88)])
    calls = intranet_model(monkeypatch, see=lambda p, imgs: "Page two read by the vision model: 3 racks")
    pdf = make_pdf([{"rect": (100, 100, 50, 50, (90, 90, 90))}] * 3)
    rec = pipeline.add(name="scan.pdf", blob=pdf, uploader="u1")
    assert eng.calls == 3 and len(calls["see"]) == 1
    assert calls["see"][0]["images"][0].startswith("data:image/jpeg;base64,")
    assert rec["ocr"]["low_conf_pages"] == [2] and 2 in rec["ocr"]["tiers"]
    text = pipeline.text_of(rec["id"])
    assert "(OCR tier 2, vision model; numbers not checked)\nPage two read by the vision model" in text
    assert "bl#rr" not in text


def test_threshold_moves_with_intake_ocr_escalate(env, monkeypatch):
    monkeypatch.setenv("INTAKE_OCR_ESCALATE", "0.95")
    fake_tier1(monkeypatch, [("fine text", 0.9)])
    calls = intranet_model(monkeypatch, see=lambda p, i: "read again")
    pipeline.read("x.png", png("x"))
    assert len(calls["see"]) == 1


def test_tier2_refuses_a_public_provider(env, monkeypatch):
    fake_tier1(monkeypatch, [("", 0.0)])
    calls = intranet_model(monkeypatch, see=lambda p, i: "leaked", provider_name="deepseek")
    conv = pipeline.read("x.png", png("x"))
    assert calls["see"] == []
    assert any("not on the intranet list" in n and "deepseek" in n for n in conv["notes"])
    monkeypatch.setenv("INTAKE_PROVIDERS", "ascend,custom")
    from intake import reach
    assert reach.allowed() == ("ascend", "custom")


def test_tier2_failure_is_a_note_not_a_crash(env, monkeypatch):
    from deck_engine.studio import model
    fake_tier1(monkeypatch, [("w3ak", 0.2)])
    intranet_model(monkeypatch)
    monkeypatch.setattr(model, "see", lambda *a, **k: (_ for _ in ()).throw(model.ModelError("plaza busy")))
    conv = pipeline.read("x.png", png("x"))
    assert any("tier 2 failed on page 1: plaza busy" in n for n in conv["notes"])
    assert "w3ak" in conv["markdown"]          # the tier-1 text stays, still labelled with its confidence


def test_real_tier1_reads_or_says_it_is_unavailable(env):
    """The real RapidOCR when installed; otherwise the visible note. Never skipped."""
    ocr.reset()
    eng, note = ocr.engine()
    res = ocr.run([{"page": 1, "png": png("Total RM 12,500.00")}])
    if eng is None:
        assert note.startswith("tier 1 unavailable") and note in res["notes"]
        assert res["unread_pages"] == [1]
    else:
        assert "12,500" in res["pages"][1]["text"] and res["pages"][1]["conf"] > 0.6 and 1 in res["tiers"]


def test_same_file_is_never_read_twice(env, tmp_path, monkeypatch):
    eng = fake_tier1(monkeypatch, [("Fictional BOQ total RM 900.00", 0.9)])
    f = tmp_path / "BOQ scan.png"
    f.write_bytes(png("x"))
    first = pipeline.add(f, uploader="u1")
    again = pipeline.add(f, uploader="u2")
    assert again["duplicate"] and again["id"] == first["id"] and eng.calls == 1
    moved = pipeline.add(f, uploader="u1", project="ProjZ")        # a new project re-files from the cache
    assert moved["project"] == "ProjZ" and eng.calls == 1
    assert (store.home() / "cache" / f"{first['sha256']}.json").is_file()
    assert [x["action"] for x in store.log_lines()] == ["add", "duplicate", "add"]


# ---------------------------------------------------------------- masking

def test_mask_covers_sg_cn_id_and_staff_ids_but_not_figures():
    text = ("联系人 张伟 00612345; mobile +65 9123 4567; office 6123 4567; NRIC S1234567D; FIN G7654321K; "
            "mail tan.ml@example.com; Tan Mei Ling (w00612345); 工号: 30012345; 身份证 11010519491231002X; "
            "NIK: 3171234567890123; MyKad 900101-14-5678; total RM 12,500.00 on 2026-12-07, 24 台, PO-2026-1207")
    out, counts = mask.mask(text)
    for raw in ("00612345", "9123 4567", "6123 4567", "S1234567D", "G7654321K", "tan.ml@example.com", "w00612345",
                "30012345", "11010519491231002X", "3171234567890123", "900101-14-5678"):
        assert raw not in out, raw
    assert counts == {"staff_id": 3, "phone": 2, "nric_fin": 2, "email": 1, "cn_id": 1, "id_nik": 1, "my_ic": 1}
    for kept in ("RM 12,500.00", "2026-12-07", "24 台", "PO-2026-1207", "张伟", "Tan Mei Ling"):
        assert kept in out, kept


def test_stored_text_is_masked_and_the_original_is_not_copied(env, tmp_path):
    f = docx(tmp_path / "Weekly report Wong.docx", "周报 W49 (fictional)",
             ["本周: 下周 plan. Call +65 8123 4567 or wong.kh@example.com, 工号 00655555."])
    rec = pipeline.add(f, uploader="u1")
    text = (env / rec["text"]).read_text(encoding="utf-8")
    assert "8123 4567" not in text and "wong.kh@example.com" not in text and "00655555" not in text
    assert "[phone]" in text and rec["masked"] == {"email": 1, "phone": 1, "staff_id": 1}
    assert rec["path"] == str(f.resolve())
    assert not [p for p in env.rglob("*") if p.suffix in (".docx", ".pptx", ".xlsx", ".pdf", ".png")]
    cache = json.loads((env / "intake" / "cache" / f"{rec['sha256']}.json").read_text(encoding="utf-8"))
    assert "8123 4567" not in json.dumps(cache, ensure_ascii=False)


# ---------------------------------------------------------------- classify

def test_record_follows_the_lanes_contract(env, tmp_path):
    f = docx(tmp_path / "ProjX_工勘报告_v2.docx", "工勘报告 (fictional site)", ["机房 承重 供电 制冷 走线 checked."])
    rec = pipeline.add(f, uploader="u1")
    assert CONTRACT <= set(rec)
    assert re.fullmatch(r"[0-9a-f]{16}", rec["id"]) and rec["text"] == f"intake/text/{rec['id']}.md"
    assert rec["artifact"] in classify.artifact_keys() and 0 <= rec["confidence"] <= 1
    assert {"tier", "pages", "low_conf_pages"} <= set(rec["ocr"]) and rec["secrecy"] == "internal"
    assert rec["status"] == "filed" and rec["ask"] is None and rec["artifact"] == "site_survey"
    line = _lines(env / "intake" / "catalog.jsonl")[0]
    assert line["id"] == rec["id"]
    lanes = (ROOT / "docs" / "LANES.md").read_text(encoding="utf-8")
    assert all(f"`{k}`" in lanes for k in classify.artifact_keys())   # the artifact vocabulary is the contract's


@pytest.mark.parametrize("name,sheets,heading,text,want", [
    ("周报_W49.docx", None, "周报 (fictional)", "本周 下周计划 进展", "weekly_report"),
    ("pricing.xlsx", {"BOQ": [["型号", "数量", "单价"], ["Server A", 4, 12000]]}, None, None, "boq"),
    ("Minutes 2026-12-01.docx", None, "Minutes of meeting (fictional)", "attendees agenda action items", "meeting_minutes"),
    ("PAC certificate.docx", None, "Acceptance certificate (fictional)", "验收 签字 测试结果", "acceptance"),
])
def test_rules_file_confident_cases(env, tmp_path, name, sheets, heading, text, want):
    f = xlsx(tmp_path / name, sheets) if sheets else docx(tmp_path / name, heading, [text])
    rec = pipeline.add(f, uploader="u1")
    assert rec["doc_type"] == want and rec["status"] == "filed" and rec["confidence"] >= 0.6 and rec["method"] == "rules"


def test_unsure_without_a_model_asks_one_short_chinese_question(env, tmp_path):
    f = pptx(tmp_path / "ProjX_review.pptx", [("Status", "评审 遗留问题 for the fictional site")])
    rec = pipeline.add(f, uploader="u1", project="ProjX")
    assert rec["status"] == "ask" and rec["confidence"] < 0.6
    assert rec["ask"] == "这是 ProjX 项目的 DTRB 材料吗？"
    blank = tmp_path / "notes.txt"
    blank.write_text("random thoughts", encoding="utf-8")
    assert pipeline.add(blank)["ask"].startswith("这份文件是什么材料")


def test_model_answers_from_a_closed_list_and_sees_masked_text(env, tmp_path, monkeypatch):
    calls = intranet_model(monkeypatch, ask=lambda s, u, **k: '{"doc_type": "meeting_minutes", "confidence": 0.82}')
    f = tmp_path / "1207.txt"
    f.write_text("Sync with the fictional customer. Call +65 9876 5432 later.", encoding="utf-8")
    rec = pipeline.add(f, uploader="u1")
    assert rec["status"] == "filed" and rec["method"] == "model" and rec["doc_type"] == "meeting_minutes"
    sent = calls["ask"][0]
    assert sent["schema"]["properties"]["doc_type"]["enum"] == classify.type_keys()
    assert "9876 5432" not in sent["user"] and "[phone]" in sent["user"]


def test_model_off_list_or_unsure_still_asks(env, tmp_path, monkeypatch):
    intranet_model(monkeypatch, ask=lambda s, u, **k: '{"doc_type": "invoice", "confidence": 0.99}')
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    rec = pipeline.add(f)
    assert rec["status"] == "ask" and any("not on the list" in n for n in rec["notes"])
    intranet_model(monkeypatch, ask=lambda s, u, **k: '{"doc_type": "risk_register", "confidence": 0.4}')
    g = tmp_path / "b.txt"
    g.write_text("hello again", encoding="utf-8")
    rec = pipeline.add(g, project="ProjQ")
    assert rec["status"] == "ask" and rec["ask"] == "这是 ProjQ 项目的 风险清单吗？"


def test_the_file_name_is_masked_before_the_model_sees_it(env, tmp_path, monkeypatch):
    calls = intranet_model(monkeypatch, ask=lambda s, u, **k: '{"doc_type": "meeting_minutes", "confidence": 0.82}')
    f = tmp_path / "S1234567D notes 9123 4567.txt"
    f.write_text("Sync with the fictional customer.", encoding="utf-8")
    pipeline.add(f, uploader="u1")
    sent = calls["ask"][0]["user"]
    assert "S1234567D" not in sent and "9123 4567" not in sent and "[nric_fin]" in sent


def test_an_overridden_base_url_is_not_the_intranet_plaza(env, monkeypatch):
    """ASCEND_API_KEY names the provider, but DECK_STUDIO_LLM_BASE_URL decides where the text goes: anywhere else
    than the plaza is `custom`, which is not on the default list (company text and the W3 key stay put)."""
    from gates import reviewer
    from intake import reach
    monkeypatch.delenv("GATES_MODEL_PROVIDERS", raising=False)
    monkeypatch.setenv("ASCEND_API_KEY", "fictional-key")
    assert reach.check() == (True, "ascend") and reviewer.model_ready()[0]
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", "https://gateway.example.com/v1")
    ok, why = reach.check()
    assert not ok and "'custom'" in why
    assert not reviewer.model_ready()[0]
    monkeypatch.setenv("INTAKE_PROVIDERS", "ascend,custom")      # a local vLLM the user lists on purpose
    assert reach.check() == (True, "custom")


def test_public_provider_is_not_asked_to_classify(env, tmp_path, monkeypatch):
    calls = intranet_model(monkeypatch, ask=lambda s, u, **k: '{"doc_type": "sow", "confidence": 0.9}',
                           provider_name="qwen")
    f = tmp_path / "a.txt"
    f.write_text("company plans", encoding="utf-8")
    rec = pipeline.add(f)
    assert calls["ask"] == [] and rec["status"] == "ask"


def test_confirm_records_a_new_line_and_learns_the_cue(env, tmp_path):
    first = xlsx(tmp_path / "Bintan 机房摸底表 v2.xlsx", {"Sheet1": [["项目", "值"], ["楼层", "3F"]]})
    rec = pipeline.add(first, uploader="u1")
    assert rec["status"] == "ask"
    done = pipeline.confirm(rec["id"], artifact="工勘报告", project="Bintan", who="u1")
    assert done["artifact"] == "site_survey" and done["status"] == "confirmed" and done["confidence"] == 1.0
    assert {(r["cue"], r["pattern"]) for r in done["learned"]} >= {("filename", "机房摸底表")}
    lines = _lines(env / "intake" / "catalog.jsonl")
    assert [x["status"] for x in lines] == ["ask", "confirmed"]
    assert store.catalog()[rec["id"]]["status"] == "confirmed"          # the later line wins
    nxt = xlsx(tmp_path / "Batam 机房摸底表 v1.xlsx", {"Sheet1": [["Item", "Value"], ["Floor", "5F"]]})
    again = pipeline.add(nxt, uploader="u1")       # only the name cue is shared
    assert again["status"] == "filed" and again["doc_type"] == "site_survey" and again["method"] == "learned"
    assert again["why"] == ["learned name cue '机房摸底表'"]
    same_form = xlsx(tmp_path / "copy.xlsx", {"Sheet1": [["项目", "值"], ["楼层", "7F"]]})
    form = pipeline.add(same_form)                     # same template, other name
    assert form["doc_type"] == "site_survey" and "learned heading cue '| 项目 | 值 |'" in form["why"]
    log = store.log_lines()
    assert [x["action"] for x in log] == ["add", "confirm", "add", "add"]
    assert log[1]["before"]["status"] == "ask" and log[1]["labels"]["artifact"] == "site_survey"


def test_confirm_refuses_unknown_labels_and_ids(env, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    rec = pipeline.add(f)
    with pytest.raises(pipeline.IntakeError):
        pipeline.confirm(rec["id"], artifact="spaceship")
    with pytest.raises(KeyError):
        pipeline.confirm("0" * 16, artifact="boq")


def test_numbers_ok_clears_the_ocr_flags(env, tmp_path, monkeypatch):
    fake_tier1(monkeypatch, [("BOQ total RM 5,000.00", 0.9)])
    f = tmp_path / "boq.png"
    f.write_bytes(png("x"))
    rec = pipeline.add(f, uploader="u1")
    assert rec["ocr"]["unchecked"]
    done = pipeline.confirm(rec["id"], who="u1", numbers_ok=True)
    assert done["ocr"]["unchecked"] == [] and done["ocr"]["numbers_checked_by"] == "u1"
    assert done["learned"] == []                     # nothing to learn: the type was not changed


def test_confidential_files_are_marked(env, tmp_path):
    f = docx(tmp_path / "plan.docx", "交付计划 (fictional)", ["机密 internal plan, 里程碑 milestone"])
    assert pipeline.add(f)["secrecy"] == "confidential"


# ---------------------------------------------------------------- org and tasks

ORG_ZH = [["华为新加坡 AI 作业复制 组织表 (虚构数据)"], [], ["工号", "姓名", "地区部", "部门", "团队", "角色"],
          ["u1", "Alice Tan", "SEA", "Delivery", "DC-1", "FAE"], ["u2", "Bob Lim", "SEA", "Delivery", "DC-2", "PM"]]
TASKS_ZH = [["作业编号", "作业名称", "部门", "团队", "角色", "产出物", "每次耗时(分钟)", "每月次数", "关键词"],
            ["T01", "写工勘报告", "Delivery", "DC-1", "FAE", "工勘报告", 120, 4, "机房, 承重"],
            ["T02", "做 BOQ", "Delivery", "DC-1", "FAE", "BOQ", 90, 6, "型号 单价"],
            ["T03", "写周报", "Delivery", "", "PM", "周报", 30, 4, "本周"]]


def test_org_and_task_sheets_load_by_chinese_headers(env, tmp_path):
    kit = xlsx(tmp_path / "kit.xlsx", {"组织": ORG_ZH, "作业清单": TASKS_ZH})
    n = org.import_xlsx(kit)
    assert n == {"uploaders": 2, "tasks": 3, "projects": 0}
    o = org.load_org()
    assert o["uploaders"]["u1"] == {"name": "Alice Tan", "region": "SEA", "dept": "Delivery", "team": "DC-1", "role": "FAE"}
    assert o["teams"] == ["DC-1", "DC-2"] and o["roles"] == ["FAE", "PM"]
    t = {x["id"]: x for x in org.load_tasks()}
    assert t["T01"]["artifact"] == "site_survey" and t["T02"]["artifact"] == "boq" and t["T03"]["artifact"] == "weekly_report"
    assert t["T01"]["minutes_per_run"] == 120 and t["T01"]["runs_per_month"] == 4 and t["T01"]["keywords"] == ["机房", "承重"]


def test_english_headers_and_an_xlsx_dropped_in_the_store(env, tmp_path):
    (env / "intake").mkdir(parents=True)
    xlsx(env / "intake" / "tasks.xlsx", {"Tasks": [["Task ID", "Task", "Role", "Artifact", "Minutes per run",
                                                     "Runs per month", "Keywords"],
                                                    ["E1", "Survey", "FAE", "site_survey", 60, 2, "rack"]]})
    xlsx(env / "intake" / "org.xlsx", {"People": [["Staff ID", "Name", "Dept", "Team", "Role"],
                                                  ["u9", "Chen Wei", "Presales", "AI", "FAE"]]})
    assert org.load_tasks()[0]["id"] == "E1" and org.profile("u9")["team"] == "AI"
    assert org.field_of("每次耗时（分钟）") == "minutes" and org.field_of("作业编号") == "task_id" and org.field_of("作业") == "task"


def test_task_match_uses_artifact_role_and_keywords(env, tmp_path):
    org.import_xlsx(xlsx(tmp_path / "kit.xlsx", {"组织": ORG_ZH, "作业清单": TASKS_ZH}))
    prof = org.profile("u1")
    assert org.match_task("site_survey", prof, "a.docx", "机房 承重") == ("T01", 1.0)
    assert org.match_task("site_survey", org.profile("u2"), "a.docx", "") == (None, 0.4)   # other team: 0.5 x 0.8
    assert org.match_task("weekly_report", org.profile("u2"), "a.docx", "本周") == ("T03", 1.0)
    assert org.match_task("sow", prof, "a.docx", "机房")[0] is None


def test_profile_fills_the_record_and_projects_are_found(env, tmp_path):
    org.import_xlsx(xlsx(tmp_path / "kit.xlsx", {"组织": ORG_ZH, "作业清单": TASKS_ZH,
                                                  "项目": [["项目", "名称", "别名"], ["PX01", "Fictional DC", "Bintan DC"]]}))
    f = docx(tmp_path / "Bintan DC 工勘报告.docx", "工勘报告 (fictional)", ["机房 承重 供电"])
    rec = pipeline.add(f, uploader="u1")
    assert (rec["region"], rec["dept"], rec["team"], rec["role"]) == ("SEA", "Delivery", "DC-1", "FAE")
    assert rec["project"] == "PX01" and rec["task"] == "T01"


# ---------------------------------------------------------------- reports, my data, forget

def _three_files(env, tmp_path):
    org.import_xlsx(xlsx(tmp_path / "kit.xlsx", {"组织": ORG_ZH, "作业清单": TASKS_ZH}))
    a = pipeline.add(docx(tmp_path / "工勘报告 A.docx", "工勘报告 (fictional)", ["机房 承重"]), uploader="u1")
    b = pipeline.add(xlsx(tmp_path / "BOQ A.xlsx", {"BOQ": [["型号", "单价"], ["S", 1]]}), uploader="u1")
    c = tmp_path / "misc.txt"
    c.write_text("nothing to see", encoding="utf-8")
    c = pipeline.add(c, uploader="u2")
    return a, b, c


def test_boss_report_is_three_lines_and_labels_the_estimate(env, tmp_path):
    a, b, c = _three_files(env, tmp_path)
    n = report.numbers()
    assert (n["files"], n["auto_filed"], n["waiting"], n["matched"]) == (3, 2, 1, 2)
    assert n["hours_est"] == 3.5 and n["monthly_hours_est"] == 17.0          # (120 + 90) / 60; (120x4 + 90x6) / 60
    zh = report.boss(lang="zh").splitlines()
    en = report.boss(lang="en").splitlines()
    assert len(zh) == 3 and len(en) == 3
    assert "67%" in zh[1] and "估算" in zh[2] and "非实测" in zh[2]
    assert "estimate from tasks.json" in en[2] and "3.5 h" in en[2]
    pipeline.confirm(c["id"], artifact="other", who="u2")
    assert report.numbers()["auto_filed"] == 2                            # a person's answer is not auto-filed


def test_team_digest_and_my_data(env, tmp_path):
    a, b, c = _three_files(env, tmp_path)
    digest = report.team(lang="zh")
    assert "Alice Tan (DC-1): 2 份" in digest and "工勘报告 x1" in digest and "待确认 1 份" in digest
    m = report.mine("u1")
    assert m["count"] == 2 and {i["id"] for i in m["items"]} == {a["id"], b["id"]}
    assert all(i["stored_text"].endswith(".md") for i in m["items"]) and "forget --uploader u1" in m["delete"]


def test_forget_deletes_records_text_cache_and_log_lines(env, tmp_path):
    a, b, c = _three_files(env, tmp_path)
    assert pipeline.forget("u1") == 2
    cat = store.catalog()
    assert set(cat) == {c["id"]}
    assert not (env / a["text"]).exists() and not (env / "intake" / "cache" / f"{a['sha256']}.json").exists()
    log = store.log_lines()
    assert all(x.get("id") not in (a["id"], b["id"]) for x in log) and log[-1]["action"] == "forget"
    assert report.mine("u1")["count"] == 0


def test_forget_also_drops_the_cues_learned_from_those_files(env, tmp_path):
    f = tmp_path / "Bintan handover.txt"
    f.write_text("# Handover for Tan Mei Ling at the fictional rack room\nsome words\n", encoding="utf-8")
    rec = pipeline.add(f, uploader="u1")
    pipeline.confirm(rec["id"], artifact="acceptance", who="u1")
    assert any(r["from"] == rec["id"] for r in classify.learned())
    pipeline.forget("u1")
    left = classify.learned_file().read_text(encoding="utf-8")
    assert rec["id"] not in left and "Tan Mei Ling" not in left


# ---------------------------------------------------------------- audio, watch, CLI

def test_audio_uses_a_transcript_or_says_why_not(env, tmp_path):
    f = tmp_path / "call.m4a"
    f.write_bytes(b"\x00" * 64)
    rec = pipeline.add(f)
    assert any("no local transcriber" in n for n in rec["notes"]) and rec["status"] == "ask"
    g = tmp_path / "meeting.m4a"
    g.write_bytes(b"\x01" * 64)
    (tmp_path / "meeting.txt").write_text("会议纪要: attendees agenda action items 参会 议题", encoding="utf-8")
    rec = pipeline.add(g)
    assert rec["doc_type"] == "meeting_minutes" and any("transcript read" in n for n in rec["notes"])


def test_watch_files_a_drop_folder_once_with_uploader_subfolders(env, tmp_path):
    org.import_xlsx(xlsx(tmp_path / "kit.xlsx", {"组织": ORG_ZH}))
    drop = tmp_path / "drop"
    (drop / "u2").mkdir(parents=True)
    docx(drop / "u2" / "周报 W49.docx", "周报 (fictional)", ["本周 下周"])
    docx(drop / "Minutes.docx", "Minutes of meeting (fictional)", ["attendees agenda"])
    (drop / "~$Minutes.docx").write_bytes(b"lock")
    recs = pipeline.watch(drop, uploader="u1", once=True)
    who = {r["file"]: r["uploader"] for r in recs}
    assert who == {"周报 W49.docx": "u2", "Minutes.docx": "u1"}
    with pytest.raises(pipeline.IntakeError):
        pipeline.watch(tmp_path / "missing", once=True)


def test_cli_add_confirm_report_forget(env, tmp_path, capsys):
    from intake.__main__ import main
    f = tmp_path / "misc notes.txt"
    f.write_text("plain words", encoding="utf-8")
    assert main(["add", str(f), "--uploader", "u7"]) == 0
    out = capsys.readouterr().out
    rid = re.search(r"\[([0-9a-f]{16})\]", out).group(1)
    assert "这份文件是什么材料" in out and f"confirm {rid}" in out
    assert main(["confirm", rid, "--artifact", "work_log", "--who", "u7"]) == 0
    out = capsys.readouterr().out
    assert "learned: filename 'notes' means work_log" in out and "model not asked" not in out
    assert main(["report", "--week", "--lang", "en"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 3
    assert main(["report", "--mine", "u7"]) == 0 and "1 files from u7" in capsys.readouterr().out
    assert main(["forget", "--uploader", "u7"]) == 0 and "deleted 1 records" in capsys.readouterr().out
    assert main(["add", str(tmp_path / "nope.docx")]) == 1


def test_docs_are_laptop_ascii():
    for p in [ROOT / "docs" / "INTAKE.md", *sorted((ROOT / "intake").glob("*.py")), ROOT / "intake" / "doc_types.json"]:
        text = p.read_text(encoding="utf-8")
        bad = [ch for ch in text if ch in "\u2014\u2013\u2018\u2019\u201c\u201d\u2192\u2190\u21d2\u2194"]
        assert not bad, f"{p.name}: {set(bad)}"


def test_mask_catches_case_spacing_fullwidth_and_more_phone_shapes():
    from intake import mask
    for raw, kind in [("s1234567d", "nric_fin"), ("S 1234567 D", "nric_fin"), ("Ｓ1234567Ｄ", "nric_fin"),
                      ("alice＠example.com", "email"), ("w30012345", "staff_id"), ("Staff 30012345", "staff_id"),
                      ("6591234567", "phone"), ("+86 138 0013 8000", "phone")]:
        out, counts = mask.mask(f"contact {raw} today")
        assert counts.get(kind), (raw, out)
        assert raw not in out
    assert mask.mask("Total 12,500.00 for 2026")[1] == {}


def test_pipeline_masks_fullwidth_ids_in_stored_text(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
    from intake import pipeline
    f = tmp_path / "note.txt"
    f.write_text("handover to \uff331234567\uff24, mail alice\uff20example.com", encoding="utf-8")
    text = pipeline.read(f.name, f.read_bytes(), f)["markdown"]
    assert "1234567" not in text and "example.com" not in text, text
