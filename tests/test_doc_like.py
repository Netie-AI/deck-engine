"""A finished Word file teaches its format; a new record is written into it. The two recorded answers in tests/fixtures
are what a mid-size model gave for the invented meeting in minutes_samples.py, unedited."""
import copy
import io
import json
import re
from pathlib import Path

import minutes_samples as M
import pytest
from docx import Document

from doc_studio import formats, like

FIX = Path(__file__).parent / "fixtures"


def said(name):
    return json.loads((FIX / name).read_text("utf-8"))


def text(blob):
    return like.words(Document(io.BytesIO(blob)).element.body)


def asker(answer, harvest=None):
    calls = []

    def ask(_system, _prompt, need):
        calls.append(need)
        return copy.deepcopy(harvest or said("minutes_harvest.json")) if need == "items" else copy.deepcopy(answer)
    ask.calls = calls
    return ask


def write(answer, sample=None, **k):
    return like.write((sample or M.headed)(), [("录音.txt", M.RECORD)], "整理成纪要", asker(answer, **k))


def test_both_kinds_of_minutes_are_learned():
    a, b = like.learn(M.headed(), "周会纪要.docx"), like.learn(M.form(), "会议纪要.docx")
    assert a["kind"] == b["kind"] == "minutes" and a["lang"] == "zh"
    assert [s["heading"] for s in a["outline"]] == ["", "一、会议结论", "二、讨论要点", "三、行动项"]
    grid = a["outline"][3]["slots"]
    assert len(grid) == 1 and grid[0]["cols"] == ["序号", "事项", "责任人", "完成时间", "状态"] and grid[0]["rows"] == 3      # a striped row is no second header
    assert a["frame"] == ["示例公司 内部资料"]
    form = b["outline"][0]["slots"]
    assert [x["kind"] for x in form] == ["value"] * 4 + ["text", "grid", "value"] and form[-1]["label"] == "抄送"


def test_a_new_record_in_the_old_format():
    r = write(said("minutes_headed.json"))
    t, rep = text(r["docx"]), r["report"]
    assert rep["ok"] and not rep["dropped"] and not rep["missed"]
    for w in ("压力测试保压24小时", "1月27号", "DN65", "孙示例", "提前5个工作日"):
        assert w in t
    for old in ("搬迁", "叉车", "黄示例", "2025", "春季"):
        assert old not in t                         # nothing of the sample's meeting is left
    assert "面还不错" not in t
    assert "责任人: 确定进场名单负责人" in rep["confirm"]          # nobody was named in the meeting: not guessed
    d = Document(io.BytesIO(r["docx"]))
    assert d.core_properties.author == "" and d.core_properties.title == "示例大学液冷机房事项会议纪要"
    old = Document(io.BytesIO(M.headed()))
    assert [t.style.name for t in d.tables] == [t.style.name for t in old.tables]
    head = lambda x: [c._tc.tcPr.xml.count("C0504D") for c in x.tables[1].rows[0].cells]
    assert head(d) == head(old) == [1] * 5
    assert [r.cells[0].text for r in d.tables[1].rows] == ["序号", "1", "2", "3", "4"]
    assert "FBEAEA" in d.tables[1].rows[2]._tr.xml and "FBEAEA" not in d.tables[1].rows[1]._tr.xml       # stripes go on
    b = [p for p in d.paragraphs if p.text.startswith("同意")][0]
    assert b.runs[0].bold and not b.runs[1].bold


def test_what_the_material_does_not_say_is_taken_off():
    a = said("minutes_headed.json")
    a["sections"][1]["slots"]["t8"].append({"look": "look1", "text": "**同意：** 追加预算 88000 美元。", "src": ["L16"]})
    a["sections"][2]["slots"]["t9"].append({"look": "look1", "text": "大家都很满意。"})
    a["sections"][3]["slots"]["g10"][0]["c"][2] = "钱七八"
    r = write(a)
    t = text(r["docx"])
    assert "88000" not in t and "满意" not in t and "钱七八" not in t
    assert {"88000", "钱七八"} <= set(re.findall(r"88000|钱七八", json.dumps(r["report"]["dropped"], ensure_ascii=False)))


def test_a_decision_left_out_is_asked_for_and_then_reported():
    a = said("minutes_headed.json")
    del a["sections"][1]["slots"]["t8"][1]          # the acceptance rule
    ask = asker(a)
    r = like.write(M.headed(), [("录音.txt", M.RECORD)], "", ask)
    assert ask.calls == ["items", "sections", "sections"]
    assert not r["report"]["ok"] and "保压 24 小时" in r["report"]["missed"][0]


def test_a_form_in_one_table_keeps_its_labels_and_numbers():
    look = lambda n, t, s: {"look": n, "text": t, "src": [s]}
    s = like.Sample(M.form())
    ids = {x.get("label"): i for i, x in s.slots.items()}
    grid = next(i for i, x in s.slots.items() if x["kind"] == "grid")
    r = write({"sections": [{"like": "s0", "slots": {ids["会议名称"]: {"v": "液冷机房例会"}, ids["会议内容"]: [
        look("look1", "到货", "L5"), look("look2", "机柜晚一周到", "L6"), look("look2", "安装顺延", "L7"), look("look1", "验收", "L23"), look("look2", "保压 24 小时", "L23")],
        grid: [{"c": ["", "问分包人数", "孙示例", ""], "src": ["L9"]}]}}]}, M.form, harvest={"items": []})
    t = text(r["docx"])
    assert "会 议 纪 要" in t and "待确认" not in t
    assert any("抄送" in g for g in r["report"]["confirm"])
    assert [ln for ln in t.split("\n") if "、" in ln[:3]] == ["一、到货", "1、机柜晚一周到", "2、安装顺延", "二、验收", "1、保压 24 小时"]
    assert "展台" not in t and "郑示例" not in t


def test_a_section_can_repeat_per_topic():
    d = Document()
    d.add_paragraph("专题会纪要（示例）")
    for n in (1, 2):
        d.add_heading(f"{'一二'[n - 1]}、议题{n}：旧话题", 1)
        d.add_paragraph("旧内容一段，写得很长很长。")
    b = io.BytesIO()
    d.save(b)
    s = like.Sample(b.getvalue())
    sec = s.sections[1]
    tid = sec["units"][0]["slot"]["id"]
    body = {"sections": [{"like": "s0"}] + [{"like": "s1", "heading": h, "slots": {tid: [{"text": x, "src": [i]}]}} for h, x, i in (("到货", "机柜晚到", "L5"), ("水管", "用大的", "L12"), ("验收", "不漏才算过", "L23"))]}
    r = like.write(b.getvalue(), [("a.txt", M.RECORD)], "", asker(body, {"items": []}))
    assert [p.text for p in Document(io.BytesIO(r["docx"])).paragraphs if p.style.name == "Heading 1"] == ["一、到货", "二、水管", "三、验收"]


def test_a_long_record_is_read_to_the_end():
    lines, cut = like.number([("a.txt", "\n".join(f"第{i}句话，说了一些事情，内容编号 {i}。" for i in range(1, 2001)))])
    seen = []
    like.harvest(lines, lambda _s, p, _n: seen.append(p) or {"items": []})
    assert not cut and len(seen) >= 3 and "编号 2000。" in seen[-1] and "编号 1。" in seen[0]
    _, cut = like.number([("big.txt", "一句话。\n" * 60000)])
    assert "big.txt" in cut                         # never cut in silence


def test_not_word_and_no_material_say_what_to_do():
    with pytest.raises(like.LikeError, match="docx"):
        like.learn(b"not a zip")
    with pytest.raises(like.LikeError, match="material"):
        like.write(M.headed(), [], "", asker({}))


def test_the_minutes_skill_reaches_the_plain_format_too():
    assert "待确认" in formats.outline_text("minutes", "zh") and "待确认" not in formats.outline_text("weekly", "zh")


def test_over_http(tmp_path, monkeypatch, policy):
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    import time

    from fastapi.testclient import TestClient

    from deck_engine.studio import app as appmod
    from deck_engine.studio import model
    monkeypatch.setattr(appmod, "STORE", tmp_path)
    c = TestClient(appmod.create_app())
    assert c.post("/api/doc/samples?filename=x.docx", content=b"zzz").status_code == 422
    sid = c.post("/api/doc/samples?filename=周会纪要.docx", content=M.headed()).json()["id"]
    assert [x["id"] for x in c.get("/api/doc/samples").json()] == [sid]
    pid = c.post("/api/doc/projects").json()["id"]
    c.post(f"/api/doc/projects/{pid}/files?filename=录音.txt", content=M.RECORD.encode())
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", lambda system, user, **k: (json.dumps(said("minutes_harvest.json" if "collect what a record" in system else "minutes_headed.json"), ensure_ascii=False), {}))
    job = c.post(f"/api/doc/projects/{pid}/like", json={"sample": sid, "prompt": "整理成纪要"}).json()["job"]
    for _ in range(100):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            break
        time.sleep(.1)
    assert j["status"] == "done", j
    made = c.get(f"/api/doc/projects/{pid}").json()["like"][0]
    assert made["report"]["ok"]
    r = c.get(f"/api/doc/projects/{pid}/like/{made['id']}.docx")
    assert r.status_code == 200 and "压力测试" in text(r.content)
    assert c.get(f"/api/doc/projects/{pid}/like/..%2f..%2fx.docx").status_code == 404
    assert c.delete(f"/api/doc/samples/{sid}").json()["ok"] and c.get("/api/doc/samples").json() == []


@pytest.mark.parametrize("t, kind", [("12 月 29 号下午两点", None), ("1月27号那周", None), ("10 台机柜到货", None), ("3 小时停电窗口", None), ("50 kW 每柜", None), ("1.15 米", None),
                                      ("1、到货", "dec"), ("1. 到货", "dec"), ("1 项目背景", "dec"), ("二、验收", "cn"), ("（一）目标", "par")])
def test_a_date_or_a_quantity_is_not_a_list_number(t, kind):
    assert like._number(t)[0] == kind


def test_a_line_that_starts_with_a_date_keeps_it():
    s = like.Sample(M.form())
    ids = {x.get("label"): i for i, x in s.slots.items()}
    said_ = ["12 月 29 号下午两点再开会", "1 月 27 号开始安装", "3、验收按上次说的"]
    ans = {"sections": [{"like": "s0", "slots": {ids["会议内容"]: [{"look": "look2", "text": x, "src": [i]} for x, i in zip(said_, ("L1", "L2", "L3"), strict=True)]}}]}
    r = like.write(M.form(), [("a.txt", "12 月 29 号下午两点再开会\n1 月 27 号开始安装\n验收按上次说的，3 项都要看")], "", asker(ans, {"items": []}))
    t = text(r["docx"])
    assert "1、12 月 29 号下午两点再开会" in t and "2、1 月 27 号开始安装" in t and "3、验收按上次说的" in t
    assert r["report"]["missed"] == []


def test_chrome_replaces_names_and_years_without_regard_to_case():
    got = like._swap_chrome("OLD MILL | Annual Report 2025 | Founded 1998", "Old Mill", "New Works Review 2026")
    assert "Old Mill" not in got and "OLD MILL" not in got
    assert "New Works Review 2026" in got
    assert "1998" in got and "2026" in got
    titled = like._swap_chrome("OLD MILL | Annual Report 2025 | Founded 1998",
                               "Old Mill Annual Report 2025", "New Works Review 2026")
    assert "2025" not in titled and "1998" in titled and "2026" in titled
    col = like._swap_chrome("2025", "Lantern Theatre", "Lantern Theatre", extra="Actions for 2026")
    assert col == "2026"


def test_chrome_moves_only_the_sample_report_year():
    got = like._swap_chrome("Base 2024 | Compared with 2025 | Annual Report 2025",
                            "Old Mill Annual Report 2025", "New Works Review 2026")
    assert "Base 2024" in got and "Compared with 2025" in got
    assert "Annual Report 2026" in got and "Founded" not in got


def test_chrome_year_when_sample_name_has_no_year():
    got = like._swap_chrome(
        "BLUEWATER POOL | Annual Report 2025 | Founded 1998 | Base 2024 | Compared with 2025",
        "BLUEWATER POOL", "Bluewater Pool Review 2026")
    assert "Annual Report 2026" in got
    assert "Founded 1998" in got and "Base 2024" in got and "Compared with 2025" in got
    assert like._swap_chrome("2025", "BLUEWATER POOL", "Bluewater Pool Review 2026") == "2026"


def test_chrome_prefers_title_year_over_body_meeting_date():
    extra = "Key figures. The AGM is on 18 February 2027."
    got = like._swap_chrome("Annual Report 2025", "Old Mill", "Annual Report 2026", extra)
    assert "Annual Report 2026" in got and "2027" not in got
    assert like._swap_chrome("2025", "Old Mill", "Annual Report 2026", extra) == "2026"


def test_body_section_numbers_start_at_one():
    r = write(said("minutes_headed.json"))
    d = Document(io.BytesIO(r["docx"]))
    heads = [p.text for p in d.paragraphs if p.text.startswith(("一、", "二、", "三、", "四、"))]
    assert heads and heads[0].startswith("一、")
    assert not any(p.text.startswith("五、") for p in d.paragraphs)


def test_section_count_starts_at_the_first_numbered_heading():
    d = Document()
    d.add_heading("Annual Report 2025", 0)
    d.add_paragraph("Founded 1998. The mill at North bank.")
    d.add_heading("1. Key figures", 1)
    d.add_paragraph("North mill packed 100 crates in June.")
    d.add_heading("2. Notes", 1)
    d.add_paragraph("Board meets in June.")
    blob = io.BytesIO()
    d.save(blob)
    s = like.Sample(blob.getvalue())
    numbered = [x for x in s.sections if like._number(x["heading"])[0]]
    assert numbered, [x["heading"] for x in s.sections]
    secs = []
    for x in s.sections:
        slots = {}
        for u in x["units"]:
            sl = u.get("slot")
            if not sl:
                continue
            if sl["kind"] in ("text",):
                look = next(iter(sl.get("looks") or {"look1": 0}))
                slots[sl["id"]] = [{"look": look, "text": "North mill packed 100 crates in June.", "src": ["L1"]}]
            elif sl["kind"] == "value":
                slots[sl["id"]] = "100"
            else:
                slots[sl["id"]] = []
        secs.append({"like": x["id"], "heading": x["heading"], "slots": slots})
    out = like.build(s, secs)
    t = text(out)
    assert "1. Key figures" in t and "2. Notes" in t
    assert not t.strip().startswith("2.")


def test_grid_accepts_a_list_of_lists_and_empty_grid_fails_ok():
    a = said("minutes_headed.json")
    a["sections"][-1]["slots"]["g10"] = [
        ["", "询问分包春节前能否出6个人，并回复周示例", "孙示例", "本周五之前", "待办"],
    ]
    r = write(a)
    assert "询问分包春节前能否出6个人" in text(r["docx"])
    a["sections"][-1]["slots"]["g10"] = []
    r2 = write(a)
    assert not r2["report"]["ok"]


def test_words_lost_while_building_are_reported(monkeypatch):
    whole = like._put
    monkeypatch.setattr(like, "_put", lambda p, t, st, keep="": whole(p, t.replace("DN65", "DN"), st, keep))
    r = write(said("minutes_headed.json"))
    assert not r["report"]["ok"] and any("DN65" in x for x in r["report"]["missed"])
