"""Fixed forms (doc_studio/forms.py): what the model says is proved, nothing promised is lost, Word and Excel always have the same shape. Invented data."""
import io

import openpyxl
import pytest

from deck_engine import schema
from doc_studio import forms as F
from doc_studio import like

TALK = """2026-12-07 14:00 港口调度项目周会 线上
陈示例：先过进度。
林示例：回归测试跑完了，126 个用例，9 个缺陷，关了 7 个。
吴示例：报表那两个没有索引，我 12 月 25 日前改完。
陈示例：上线还是 1 月 15 日，压测 200 并发 1.8 秒，合同写的是 1.5 秒。
陈示例：周示例你跟客户要名单，12 月 18 日前。
周示例：客户的网络只开了一个端口，联调可能会卡。"""
ITEMS = [{"type": "action", "text": "跟客户要培训名单", "who": "周示例", "when": "12 月 18 日前", "src": ["L6"]}, {"type": "action", "text": "报表查询加索引", "who": "吴示例", "when": "12 月 25 日前", "src": ["L4"]}]
GOT = {"title": "港口调度项目周会", "info": [{"k": "时间", "v": "2026-12-07 14:00", "src": ["L1"]}, {"k": "地点 / 形式", "v": "线上"}, {"k": "天气", "v": "晴"}],
       "lead": [{"t": "上线日期不变，压测还差 0.3 秒", "src": ["L5"]}, {"t": "上线日期还是 1 月 15 日", "src": ["L5"]}],
       "nums": [{"v": "126", "u": "个", "t": "回归用例", "src": ["L3"]}, {"v": "1.8", "u": "秒", "t": "200 并发", "src": ["L5"]}, {"v": "98", "u": "%", "t": "通过率", "src": ["L3"]}],
       "decisions": [{"t": "上线日期保持 1 月 15 日", "why": "", "who": "陈示例", "src": ["L5"]}],
       "actions": [{"t": "报表查询加索引", "who": "王五", "when": "12 月 25 日前", "out": "待定", "state": "in progress", "src": ["L4"]}, {"t": "补一份报告", "who": "", "when": "12 月 30 日前", "src": ["L4"]}],
       "topics": [{"h": "测试", "points": [{"t": "关了 7 个缺陷", "src": ["L3"]}, {"t": "没有出处的话", "src": []}]}],
       "opens": [{"t": "=客户网络只开了一个端口", "who": "周示例", "src": ["L7"]}], "fixes": [{"was": "索引", "now": "索引"}], "asks": ["谁来搭演示环境？"]}


def asker(got, items=ITEMS, calls=None):
    def ask(system, prompt, need):
        if calls is not None:
            calls.append((need, prompt))
        return {"items": items} if need == "items" else got
    return ask


def test_only_what_the_material_holds_is_printed_and_no_promise_is_lost():
    r = F.write("minutes", [("周会.txt", TALK)], "", asker(GOT))
    rec, why = r["record"], " ".join(x["text"] for x in r["report"]["dropped"])
    assert [x["t"] for x in rec["lead"]] == ["上线日期还是 1 月 15 日"]                        # 0.3 was worked out by the model
    assert [x["v"] for x in rec["nums"]] == ["126", "1.8"] and [x["k"] for x in rec["info"]] == ["时间", "地点 / 形式"]
    a = {x["t"]: x for x in rec["actions"]}
    assert a["报表查询加索引"]["who"] == "待确认" and "王五" in why                                # not named by anybody
    assert a["补一份报告"]["when"] == "待确认"                                                    # 12-30 is no date of the talk
    assert a["跟客户要培训名单"]["who"] == "周示例" and r["report"]["put_back"] == ["跟客户要培训名单"]    # the writer forgot it twice, code did not
    assert len(rec["topics"][0]["points"]) == 1 and not rec["fixes"]
    assert r["report"]["ok"] and "责任人: 报表查询加索引" in r["report"]["confirm"]


def test_two_runs_have_the_same_shape_in_word_and_excel():
    other = {**GOT, "title": "", "lead": [], "nums": [], "topics": [{"h": "别的说法", "points": [{"t": "跑了 126 个用例", "src": ["L3"]}]}]}
    one, two = (F.write("minutes", [("a", TALK)], "", asker(g)) for g in (GOT, other))
    heads = [[b["text"] for b in r["spec"]["body"] if b["type"] == "heading" and b["level"] == 1] for r in (one, two)]
    assert heads[0] == heads[1] == ["会议决定", "待办事项", "讨论要点", "未决问题与风险"] and not schema.validate(one["spec"]) and not schema.validate(two["spec"])
    books = [openpyxl.load_workbook(io.BytesIO(r["xlsx"])) for r in (one, two)]
    assert books[0].sheetnames == books[1].sheetnames == ["邮件表", "会议决定", "待办事项", "讨论要点", "未决问题与风险"]
    ws = books[0]["待办事项"]
    head = [c.value for c in ws[1]]
    assert head[-2:] == ["截止日期", "剩余天数"] and ws.cell(2, head.index("截止日期") + 1).value.date().isoformat() == "2026-12-25"
    assert ws.data_validations.dataValidation and ws.freeze_panes == "A2"
    assert not [c for w in books[0] for row in w for c in row if c.data_type == "f" and "TODAY" not in str(c.value)]                 # words are never a formula
    assert one["spec"]["meta"]["title"] == "港口调度项目周会纪要"


def test_weekly_keeps_the_head_checks_last_week_and_changes_only_what_is_asked():
    got = {"info": [{"k": "报告周期", "v": "12 月 14 日 - 12 月 18 日"}], "done": [{"h": "回归测试完成", "state": "已完成", "points": [{"t": "126 个用例跑完", "src": ["L1"]}]}], "plan": [{"t": "做压测", "src": ["L2"]}]}
    calls: list = []
    log = "12 月 14 日 回归测试 126 个用例跑完，由林示例和我一起做的\n12 月 18 日 下周做压测，先约机器再定日期"
    r = F.write("weekly", [("日志", log)], "写周报", asker(got, [], calls), head=[["人员", "林示例"], ["天气", "晴"]])
    assert [(x["k"], x["v"]) for x in r["record"]["info"]] == [("人员", "林示例"), ("报告周期", "12 月 14 日 - 12 月 18 日")]
    assert r["record"]["plan"][0]["when"] == "待确认" and r["record"]["plan"][0]["state"] == "未开始" and r["spec"]["meta"]["title"].startswith("工作与学习周报（12 月 14 日")
    moved = {**got, "changes": ["plan"], "done": [{"h": "被改掉的标题", "state": "延期", "points": [{"t": "别的话", "src": ["L1"]}]}], "plan": [{"t": "先做压测", "src": ["L2"]}]}
    new = F.write("weekly", [("日志", log)], "", asker(moved, [], calls), last=r["record"], wish="计划写短")
    asked = next(p for need, p in calls if need == "changes")
    assert "计划写短" in asked and "last version" in asked
    assert new["record"]["done"] == r["record"]["done"] and new["record"]["info"] == r["record"]["info"] and [x["t"] for x in new["record"]["plan"]] == ["先做压测"]


@pytest.mark.parametrize("text,skill,want", [("写个纪要", "", "minutes"), ("帮我写这周的周报", "", "weekly"), ("把周会录音整理成会议纪要", "", "minutes"), ("根据这些周报写一份转正自评报告", "", ""), ("用这几份纪要做一个方案", "", ""),
                                             ("写一份学习总结", "", "learning"), ("anything", "weekly-report", "weekly"), ("写一份采购方案", "", ""), ("write the weekly report", "", "weekly"), ("turn my notes into minutes", "", "minutes")])
def test_which_form(text, skill, want):
    assert F.kind_of(text, skill) == want


def test_an_empty_answer_is_an_error_not_an_empty_report():
    with pytest.raises(like.LikeError):
        F.write("minutes", [("a", TALK)], "", asker({"info": []}, []))


def test_admin_is_left_out_of_a_weekly_and_forgotten_work_is_told():
    got = {"info": [], "done": [{"h": "回归测试完成", "state": "已完成", "points": [{"t": "126 个用例跑完", "src": ["L1"]}]}], "plan": []}
    items = [{"type": "done", "text": "补工时编码", "src": ["L3"]}, {"type": "done", "text": "给仓储组讲了自动化", "src": ["L6"]}, {"type": "plan", "text": "下周做压测", "who": "", "when": "", "src": ["L9"]}]
    text = "回归测试 126 个用例跑完\n一\n补了工时编码\n二\n三\n给仓储组讲了自动化\n四\n五\n下周做压测"
    r = F.write("weekly", [("日志", text)], "", asker(got, items))
    assert "工时" not in str(r["record"]) and "工时" not in str(r["report"]["skipped"])
    assert r["report"]["skipped"] == ["给仓储组讲了自动化"] and [x["t"] for x in r["record"]["plan"]] == ["下周做压测"] and r["report"]["ok"]


def test_the_desk_remembers_the_head_and_the_plan_for_next_week(tmp_path, monkeypatch):
    from deck_engine.studio import same
    from deck_engine.studio.work import desk
    seen = []
    weeks = [{"info": [{"k": "人员", "v": "林示例"}], "done": [{"h": "回归测试完成", "state": "已完成", "points": [{"t": "126 个用例跑完", "src": ["L2"]}]}], "plan": [{"t": "做压测复测", "src": ["L3"]}]},
             {"info": [], "done": [{"h": "压测达标", "state": "已完成", "points": [{"t": "响应 1.2 秒", "src": ["L2"]}]}], "review": [{"t": "做压测复测", "state": "已完成", "src": ["L2"]}]}]

    def ask(system, prompt, _n, need):
        seen.append(prompt)
        return {"items": []} if need == "items" else weeks["1.2 秒" in prompt]
    monkeypatch.setattr(desk, "ready", lambda: True)
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "x"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", ask)
    monkeypatch.setattr(same, "_previews", lambda *a, **k: 0)
    pid = same.new_project(tmp_path, "测试组", "")["id"]
    b = {"make": "sheet", "kind": "weekly-report", "way": "new", "lang": "zh", "request": "写周报", "said": "写周报", "title": ""}
    d = tmp_path / "same" / "projects" / pid
    for text in ("林示例 回归测试 126 个用例跑完了\n下周做压测复测，约好机器", "压测复测 响应 1.2 秒，达到要求了，机器已经还掉"):
        p = tmp_path / "log.md"
        p.write_text(text, "utf-8")
        for f in same._read(d / "project.json")["files"]:
            same.drop_file(tmp_path, pid, f["id"])
        same.add_file(tmp_path, pid, "log.md", p)
        rid = desk._make(tmp_path, pid, b, "", lambda t: None, None)
    rec = same._read(d / "runs" / rid / "form.json")["record"]
    assert [x["v"] for x in rec["info"]] == ["林示例"] and rec["review"][0]["t"] == "做压测复测" and "做压测复测 | " in seen[-1]
    assert (d / "runs" / rid / "out.xlsx").is_file()
