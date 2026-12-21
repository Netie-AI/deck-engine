"""Pages a model writes: what it may not do is decided by the code. All papers here are invented."""
import io
import json
import re

import pytest
from pptx import Presentation
from pptx.util import Emu

from deck_engine.studio.cases import agree, ai, compose, desk, drawing
from deck_engine.studio.cases import papers as P


def deck_file(pages):
    """[[(text, left, top, width, height)], ...] in inches, or a table as {"rows": [[..]]}."""
    p = Presentation()
    p.slide_width, p.slide_height = Emu(12192000), Emu(6858000)
    for page in pages:
        s = p.slides.add_slide(p.slide_layouts[6])
        for n, x in enumerate(page):
            if isinstance(x, dict):
                t = s.shapes.add_table(len(x["rows"]), len(x["rows"][0]), Emu(500000), Emu(1500000), Emu(9000000), Emu(3000000)).table
                for i, r in enumerate(x["rows"]):
                    for j, v in enumerate(r):
                        t.cell(i, j).text = v
            else:
                s.shapes.add_textbox(Emu(500000), Emu(200000 + n * 600000), Emu(9000000), Emu(500000)).text_frame.text = x
    b = io.BytesIO()
    p.save(b)
    return b.getvalue()


def earlier(finish="2027.6", platform="Contoso X9100 训练集群"):
    return deck_file([["示例客户 AI 集群 SRB 评审材料"], ["项目信息", {"rows": [["项目名称", "示例客户 AI 训练集群", "项目总金额", "6M USD"], ["可参与金额", "2.5M USD", "计划完成交付", finish]]}],
                      ["交付范围", f"硬件平台由我方负责：{platform}，防火墙 2 台"], ["责任矩阵", "待填写"]])


@pytest.fixture()
def zh(monkeypatch):
    monkeypatch.setattr(ai, "ready", lambda: (True, "test"))


def book(k, *files):
    digs = [P.digest(k, n, b) for n, b in files]
    return compose.Book([d for d in digs if d["role"] != "deck"]), digs


def test_an_earlier_review_deck_is_a_paper_and_its_facts_are_read():
    k = P.kind("dtrb")
    d = P.digest(k, "示例项目 SRB DTRB 评审材料 20261204.pptx", earlier())
    assert d["role"] == "srb"
    s = agree.settle(k, [d], {})
    assert s["fields"]["amount"]["show"].startswith("6M")
    assert "2.5M" in s["fields"]["part_amount"]["show"]


def test_the_newest_version_counts_and_the_change_is_said():
    k = P.kind("dtrb")
    a, b = (P.digest(k, f"示例项目 SRB 评审材料 {d}.pptx", earlier(f)) for d, f in (("20261130", "2027.7"), ("20261204", "2027.6")))
    use, notes = agree.versions([a, b])
    assert [x["name"] for x in use] == ["示例项目 SRB 评审材料 20261204.pptx"]
    assert any(c["old"] == "2027.7" and c["new"] == "2027.6" for c in notes[0]["changes"])


def test_a_figure_without_a_line_is_taken_off_and_listed():
    k = P.kind("dtrb")
    bk, _ = book(k, ("示例 SRB 材料.pptx", earlier()))
    line = next(i for i, r in bk.rows.items() if "6M USD" in r["text"])
    row = lambda *c, **x: {"c": list(c), "src": x.get("src", []), "draft": x.get("draft", False)}     # noqa: E731
    dropped = []
    pg = compose.check({"id": "overview", "title": "总金额 6M USD，==利润 37%==", "blocks": [{"b": "table", "cols": ["项", "值"], "rows": [
        row("总金额", "6M USD", src=[line]), row("利润", "37%", src=[line]), row("型号", "X9200", src=[line]), row("安装由谁做", "建议由服务交付负责", draft=True), row("验收", "2027-09-30", draft=True)]}]}, bk, "", dropped, set())
    kept = [r["c"][0] for r in pg["blocks"][0]["rows"]]
    assert kept == ["总金额", "安装由谁做"]                 # the invented margin, the invented model and a draft with a new date are gone
    assert len(dropped) == 4 and any("37" in x["why"] for x in dropped)
    assert "37" not in pg["title"]
    sl = compose.slide(pg, bk, {})
    assert compose.DRAFT in json.dumps(sl, ensure_ascii=False)       # what is proposed says so on the slide


def test_a_word_the_person_does_not_want_never_gets_on():
    k = P.kind("dtrb")
    bk, _ = book(k, ("示例 SRB 材料.pptx", earlier()))
    bk.ban = ("防火墙",)
    line = next(i for i, r in bk.rows.items() if "防火墙" in r["text"])
    assert "防火墙" in compose.proved("防火墙 2 台", [line], bk)


def test_a_number_used_as_a_name_is_no_figure():
    k = P.kind("dtrb")
    text = "\n".join(f"第{i}次 750 训练营课程记录" for i in "一二三四五六七") + "\n本周用了 480 分钟"
    bk = compose.Book([P.digest(k, "记录.txt", text.encode())])
    assert not compose.proved("750 训练营", [], bk)
    assert compose.proved("480 分钟", [], bk)


def test_a_thin_page_is_asked_for_once_more(monkeypatch):
    k = dict(P.kind("dtrb"), pages=[p for p in P.kind("dtrb")["pages"] if p["id"] in ("cover", "risks")])
    bk, digs = book(k, ("示例 SRB 材料.pptx", earlier()))
    s = agree.settle(k, digs, {})
    rows = [{"c": [f"风险 {i}", "建议的办法"], "draft": True} for i in "甲乙丙丁戊己庚辛壬癸"]
    said = []

    def ask(system, prompt, need):
        said.append(prompt)
        return {"pages": [{"id": "risks", "title": "风险要先关", "blocks": [{"b": "table", "cols": ["风险", "办法"], "rows": rows[:2] if len(said) == 1 else rows}]}]}
    w = compose.compose(k, s, bk, {"findings": [], "asks": [], "dropped": []}, ask)
    assert len(said) == 2 and "too thin" in said[1]
    assert len(w["pages"]["risks"]["blocks"][0]["rows"]) == 10


def test_the_best_finished_example_is_the_one_to_learn_from():
    k = P.kind("defence")
    blank = deck_file([["新员工转正答辩"], ["姓名 XXX", "工号 XXXXX"], ["培训议程", "xx-xx-20xx"], ["总结", "□ Yes"]])
    good = deck_file([["转正答辩"]] + [[f"第{i}个月交出 {i} 份成果，都有人在用", "示例内容" * 60] for i in range(1, 12)])
    digs = [P.digest(k, "转正答辩模板.pptx", blank), P.digest(k, "转正答辩 示例同事.pptx", good)]
    assert [d["role"] for d in digs] == ["deck", "deck"]
    r = compose.examples(digs, k["minutes"])
    assert r[0]["name"] == "转正答辩 示例同事.pptx" and r[0]["score"] > 60 > r[1]["score"]


def test_the_defence_kind_says_that_it_needs_a_model(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "ready", lambda: (False, "no key"))
    pid = desk.new_project(tmp_path, "示例", "defence")["id"]
    desk.add_file(tmp_path, pid, "周报.txt", "工作周报\n姓名：示例员工\n本周工作：完成 3 门考试".encode())
    with pytest.raises(desk.DeskError, match="模型"):
        desk.make(tmp_path, pid)


def test_a_defence_from_papers_to_slides(zh, tmp_path, monkeypatch):
    pid = desk.new_project(tmp_path, "示例转正", "defence")["id"]
    desk.add_file(tmp_path, pid, "周报 第1周.txt", "工作周报\n姓名：示例员工 00000001\n部门：示例交付部\n上机考试第一次没过，第 2 次 91 分".encode())
    desk.change(tmp_path, pid, told={"重点讲哪个项目？": "示例项目"}, ban=["私人项目"])

    def ask(system, prompt, need):
        if need == "findings":
            return {"findings": [{"text": "上机考试第一次没过", "src": ["A4"], "level": "high", "fix": "写明重考"}], "asks": [{"ask": "导师怎么说？", "options": ["我去要"]}]}
        assert "示例项目" in prompt and "私人项目" in system
        ids = re.findall(r"^- (\w+) \(", prompt.split("in this order:")[1].split("\n\n")[0], re.M) if "in this order:" in prompt else []
        return {"pages": [{"id": i, "title": "上机 91 分，==第 2 次通过==", "blocks": [{"b": "cards", "cols": 3, "items": [{"icon": "star", "title": t, "points": ["第 2 次 91 分"], "src": ["A4"]} for t in ("一", "二", "三")]}]} for i in ids]}
    monkeypatch.setattr(ai, "_ask", ask)
    r = desk.make(tmp_path, pid, look=2)
    assert r["slides"] >= 10 and not [f for f in r["report"]["fails"] if "placeholder" in f]
    assert r["report"]["asks"][0]["ask"] == "导师怎么说？" and r["report"]["findings"][0]["level"] == "high"


def test_letters_stay_readable_in_the_colours_of_their_own_slide():
    from lxml import etree
    from pptx.dml.color import RGBColor
    p = Presentation(io.BytesIO(deck_file([["x"]])))
    b = p.slides[0].shapes.add_shape(1, Emu(500000), Emu(3000000), Emu(2000000), Emu(900000))
    b.fill.solid()
    b.fill.fore_color.rgb = RGBColor(0xD4, 0xF0, 0xF5)
    b.text_frame.text = "GPU"                                          # the shape's style makes it white, on a pale box
    el = b._element
    drawing.recolour(el)
    drawing.readable(el)
    assert "1F1F1F" in etree.tostring(el.txBody).decode()


def test_bars_start_at_zero(tmp_path):
    import zipfile
    from deck_engine import engine
    r = engine.render({"kind": "deck", "meta": {"title": "x", "lang": "zh"}, "style": {"pack": "hw-report", "density": "dense"}, "slides": [
        {"layout": "stack", "title": "三门考试都过了", "source": "示例", "blocks": [{"type": "chart", "chart": "hbar", "title": "分数", "categories": ["甲", "乙", "丙"], "values": [100, 87, 86], "value_labels": "all"}]}]}, formats=("pptx",))
    z = zipfile.ZipFile(io.BytesIO(next(v for n, v in r["files"].items() if n.endswith("pptx"))))
    x = z.read(next(n for n in z.namelist() if re.search(r"charts/chart\d+\.xml$", n))).decode()
    assert re.search(r'<c:min val="0(\.0)?"/>', x)
