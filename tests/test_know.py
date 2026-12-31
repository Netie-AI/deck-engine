"""The shelf "Knowledge": an invented process book in four forms goes in, everything uses it, only the marked part goes out."""
from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path

import pytest

from deck_engine.studio.know import ask as A
from deck_engine.studio.know import find, flows, js_data, read, sharpen, shelf, share, use
from tests import process_book as B
from tests.test_work import done, model, web  # noqa: F401

NAMES = [f[0] for f in B.FLOWS]


def put(store, name, blob, **k):
    f = store / ("in" + Path(name).suffix)
    f.write_bytes(blob)
    try:
        return shelf.add_file(store, name, f, **k)
    finally:
        f.unlink()


def proc(v, name):
    return next(p for p in v["processes"] if p["name"] == name)


# ------------------------------------------------------------------ reading

@pytest.mark.parametrize("name,blob", [("手册.html", B.one_file()), ("手册.docx", B.word()), ("清单.xlsx", B.excel())])
def test_the_same_book_is_understood_from_a_page_a_word_file_and_a_list(tmp_path, name, blob):
    put(tmp_path, name, blob)
    v = shelf.view(tmp_path)
    assert sorted(p["name"] for p in v["processes"]) == sorted(NAMES)
    p = proc(v, "交付评审")
    assert [(s["name"], [r["name"] for r in s["role"]]) for s in p["steps"]] == [(s[0], [s[2]]) for s in B.FLOWS[1][6]]
    assert [x["name"] for x in p["need"]] == ["勘察报告", "备件到货清单", "吊装许可"]
    assert all(s["at"]["quote"] and s["at"]["loc"] and s["name"] in s["at"]["quote"] for q in v["processes"] for s in q["steps"])


def test_a_folder_of_pages_and_all_forms_together_are_one_book(tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    for n, b in B.pages().items():
        (d / n).write_bytes(b)
    got = shelf.add_folder(tmp_path / "store", str(d))
    assert got["docs"] == 9 and not got["bad"]
    put_all = tmp_path / "store"
    put(put_all, "手册.html", B.one_file())
    put(put_all, "手册.docx", B.word())
    put(put_all, "清单.xlsx", B.excel())
    v = shelf.view(put_all)
    assert sorted(p["name"] for p in v["processes"]) == sorted(NAMES)
    p = proc(v, "交付评审")
    assert "Delivery review" in p["names"] and len(p["files"]) == 4 and p["next"] == [flows.key("吊机安装")] and flows.key("现场勘察") in p["before"]
    assert not [a for a in v["asks"] if a["kind"] == "steps"]           # four times the same is no contradiction


def test_a_script_is_read_as_text_and_never_run(tmp_path):
    mark = tmp_path / "ran.txt"
    nasty = f"""<script>
    require('fs').writeFileSync({json.dumps(str(mark))}, 'x'); fetch('http://127.0.0.1:9/ran'); while (true) {{}}
    const DATA = {{flows: [{{name: '应急演练流程', steps: [{{name: '发通知', owner: '安全主管', output: ['演练通知']}}, {{name: '做演练', owner: '安装队长', input: ['演练通知'], output: [make('x')]}},]}}, ]}};
    </script><script type="application/json">{{"papers": [{{"name": "演练通知", "from": "安全主管"}}]}}</script><img src=x onerror="alert(1)">"""
    t0 = time.time()
    got = read.read("x.html", nasty.encode())
    assert time.time() - t0 < 2 and not mark.exists()
    know = flows.understand(got["units"])
    assert [f["text"] for f in know["facts"] if f["kind"] == "step"] == ["发通知", "做演练"]
    assert "writeFileSync" not in json.dumps(got["units"]) and "make('x')" not in json.dumps(got["units"])


def test_pages_kept_as_markup_in_a_script_and_words_of_a_drawing():
    pages = B.pages()
    body = lambda n: re.search(r"<h2>.*</table>.*?</p>", pages[n].decode(), re.S)[0]          # noqa: E731
    js = "const PAGES = [" + ",".join("{id: %r, title: %r, html: `%s`}" % (c, t, body(c + ".html")) for c, t in (("jf", "交付评审"), ("ys", "验收移交"))) + "];"
    got = read.read("b.html", f"<h1>手册</h1><svg><text>先勘察</text><text>再评审</text></svg><script>{js}</script>".encode())
    assert {"先勘察", "再评审"} <= {u["text"] for u in got["units"]}
    know = flows.understand(got["units"])
    procs = [i for i, f in enumerate(know["facts"]) if f["kind"] == "process"]
    assert [know["facts"][i]["text"] for i in procs] == ["交付评审", "验收移交"]
    steps = [know["facts"][a]["text"] for a, b, k, _ in know["links"] if k == "step" and b == procs[0]]
    assert steps == [s[0] for s in B.FLOWS[1][6]] and any(u["loc"] == "交付评审 › table 1 row 3" for u in got["units"])


def test_rules_written_as_sentences_give_steps_and_roles():
    """A management rule as people write it (the invented one of the training example): "变更经理判断类别" says who and what."""
    f = Path(__file__).parents[1] / "deck_engine/studio/work/demos/b-training/files/变更管理办法 V2.3.md"
    know = flows.understand(read.read(f.name, f.read_bytes())["units"])
    F, steps = know["facts"], [a for a, _, k, _ in know["links"] if k == "step"]
    who = [next((F[b]["text"] for a, b, k, _ in know["links"] if a == s and k == "role"), "") for s in steps]
    assert [x["text"] for x in F if x["kind"] == "process"] == ["生产变更管理办法"]
    assert who == ["申请人", "申请人", "技术负责人", "变更经理", "变更经理", "变更经理", "客户经理", "实施工程师", "申请人"]
    assert "实施工程师" in [x["text"] for x in F if x["kind"] == "role"] and any(x["kind"] == "goal" and "不得临时增加步骤" in x["text"] for x in F)


def test_plain_data_of_a_script():
    s = """window.A = {a: "说明一段足够长的中文文字", 'b': [1, -2.5, 0x10, true, null,], c: 'it\\'s \\u4e2d', d: `多行
    文字`, e: "一" + "二", f: function(x) { return {y: ","}; }, g: new Date(1, 2), /* note */ h: 3};"""
    v = js_data.find(s)[0]
    assert v == {"a": "说明一段足够长的中文文字", "b": [1, -2.5, 16, True, None], "c": "it's 中", "d": "多行\n    文字", "e": "一二", "f": None, "g": None, "h": 3}
    assert js_data.find("""const x = JSON.parse('{"title": "这是一本很长的手册名字啊", "n": 1}')""") == [{"title": "这是一本很长的手册名字啊", "n": 1}]
    assert js_data.find("if (a) { b = [1, 2]; } const s = {color: 'red'};") == []


def test_only_what_changed_is_read_again_and_a_watched_folder_notices(tmp_path, monkeypatch):
    d, st = tmp_path / "book", tmp_path / "store"
    d.mkdir()
    for n, b in B.pages().items():
        (d / n).write_bytes(b)
    sid = shelf.add_folder(st, str(d))["id"]
    assert shelf.due(st) == []
    with monkeypatch.context() as m:                    # an unchanged file is not even opened
        m.setattr(Path, "read_bytes", lambda p: (_ for _ in ()).throw(AssertionError(p)))
        assert shelf.sync(st, sid)["same"] == 9
    time.sleep(.02)
    (d / "jf.html").write_bytes(B.pages()["jf.html"].replace("开评审会".encode(), "开线上评审会".encode()))
    (d / "bg.html").unlink()
    assert shelf.due(st) == [sid]
    got = shelf.sync(st, sid)
    assert (got["read"], got["same"], got["gone"]) == (1, 7, 1)
    v = shelf.view(st)
    assert proc(v, "交付评审")["steps"][2]["name"] == "开线上评审会" and "变更管理" not in [p["name"] for p in v["processes"]]
    (d / "bad.docx").write_bytes(b"not a word file")
    assert shelf.due(st) == [sid] and shelf.due(st) == []               # a file that cannot be read is tried once, not every minute
    assert "bad.docx" in shelf.sync(st, sid)["bad"][0]


def test_three_thousand_pages_in_time(tmp_path):
    d, st = tmp_path / "big", tmp_path / "store"
    d.mkdir()
    for n in range(3000):
        (d / f"p{n:04d}.html").write_text(f"<h1>规程 {n}</h1>" + "".join(f"<p>第 {k} 条：编号 {n}-{k} 的设备在使用前由值班员检查，并把结果写进登记本。</p>" for k in range(12)), "utf-8")
    (d / "jf.html").write_bytes(B.pages()["jf.html"])
    t0, said = time.time(), []
    got = shelf.add_folder(st, str(d), log=said.append)
    first = time.time() - t0
    assert got["docs"] == 3001 and first < 90, first
    assert any("/ 3001" in s for s in said) and len(said) > 100
    t0 = time.time()
    assert shelf.sync(st, got["id"])["read"] == 0 and time.time() - t0 < 5
    t0 = time.time()
    r = A.reply(st, "交付评审要准备哪些资料？")
    assert r["found"] and "勘察报告" in r["answer"] and time.time() - t0 < 5
    t0 = time.time()
    with shelf.db(st) as con:
        assert "2999-7" in find.search(con, shelf.view(st), "2999-7")["places"][0]["text"] and time.time() - t0 < 2


def test_a_pdf_has_no_page_limit(tmp_path):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument.new()
    for _ in range(260):                                # more than the 200 pages a review paper is read to
        pdf.new_page(200, 200)
    b = io.BytesIO()
    pdf.save(b)
    got = read.read("x.pdf", b.getvalue())
    assert got["pages"] == 260 and got["note"] == "scan 260"


# ------------------------------------------------------------------ search and answers

@pytest.mark.parametrize("q,want", [("交付评审", "交付评审"), ("评审", "交付评审"), ("delivery review", "交付评审"), ("review delivery", "交付评审"), ("jfps", "交付评审"), ("JF", "交付评审"), ("xckc", "现场勘察"), ("emergency", "故障抢修")])
def test_search_finds_a_process_by_any_of_its_names(tmp_path, q, want):
    put(tmp_path, "手册.html", B.one_file())
    with shelf.db(tmp_path) as con:
        assert find.search(con, shelf.view(tmp_path), q)["processes"][0]["name"] == want


def test_who_gives_which_papers_with_the_right_source(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    for q in ("交付评审要准备哪些资料，谁给？", "交付评审资料有哪些", "which papers do I need for a delivery review and who gives them"):
        r = A.reply(tmp_path, q)
        assert r["found"] and r["flow"]["steps"][1]["name"] in ("做出厂检查", "Do the factory check")
        lines = {ln.split("：")[0].split(":")[0].strip("- "): ln for ln in r["answer"].splitlines() if ln.startswith("- ")}
        assert set(lines) == {"勘察报告", "备件到货清单", "吊装许可"}
        assert re.search("勘察工程师|Survey engineer", lines["勘察报告"]) and re.search("安全主管|Safety officer", lines["吊装许可"])
        at = shelf.place(tmp_path, next(c for c in r["cites"] if "吊装许可" in c["quote"] and "办" in c["quote"])["id"])
        assert at["file"] == "手册.html" and "现场勘察" in at["loc"] and at["file_there"]


def test_what_is_not_there_is_not_found(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    for q in ("年假有几天？", "what is the capital of France?", "谁批出差报销？"):
        r = A.reply(tmp_path, q)
        assert not r["found"] and not r["cites"], r

    def liar(system, prompt, need):
        return {"answer": "出差报销由财务专员批，3 天内到账。", "src": ["K1"]} if need == "answer" else {"words": ["开票", "发票"]}
    r = A.reply(tmp_path, "谁批出差报销？", liar)             # the model has an opinion; the book does not
    assert not r["found"] and "3 天" not in r["answer"] and "发票" not in r["answer"]


def test_a_model_answers_free_text_only_from_the_places_it_names(tmp_path):
    put(tmp_path, "规定.md", "# 场地规定\n\n码头风速超过 13 米每秒时不能吊装。\n\n钢丝绳每 90 天检查一次，由班组长记录。\n".encode())
    good = A.reply(tmp_path, "风速多少不能吊装", lambda s, p, n: {"answer": "风速超过 13 米每秒不能吊装。", "src": ["K1"]})
    assert good["found"] and good["answer"] == "风速超过 13 米每秒不能吊装。" and good["cites"][0]["loc"] == "第 3 行"
    bad = A.reply(tmp_path, "风速多少不能吊装", lambda s, p, n: {"answer": "风速超过 15 米每秒不能吊装。", "src": ["K1"]})
    assert "15" not in bad["answer"] and "13 米每秒" in bad["answer"]


def test_a_process_told_in_sentences_needs_a_model_and_is_proved(tmp_path):
    text = "# 夜班交接\n\n先由值班长把当天的异常写进交接单，然后把交接单交给夜班长。\n\n夜班长到现场逐台确认，最后在交接单上签字。有问题先打电话。\n"
    asked = []

    def ask(system, prompt, need):
        asked.append(need)
        return {"processes": [{"name": "夜班交接", "unit": "U1", "steps": [
            {"name": "把当天的异常写进交接单", "role": "值班长", "in": [], "out": ["交接单"], "unit": "U2"}, {"name": "到现场逐台确认", "role": "夜班长", "in": ["交接单", "备用钥匙"], "out": [], "unit": "U3"},
            {"name": "向总经理汇报", "role": "总经理", "in": [], "out": [], "unit": "U3"}]}]}
    put(tmp_path, "交接.md", text.encode(), ask=ask)
    p = proc(shelf.view(tmp_path), "夜班交接")
    assert [(s["name"], s["role"][0]["name"]) for s in p["steps"]] == [("把当天的异常写进交接单", "值班长"), ("到现场逐台确认", "夜班长")]     # the invented third step is out
    assert "备用钥匙" not in json.dumps(shelf.view(tmp_path), ensure_ascii=False) and asked == ["processes"]
    put(tmp_path, "交接.md", (text + "\n# 附录说明\n\n新的一行。\n").encode(), ask=ask)
    assert asked == ["processes"] and proc(shelf.view(tmp_path), "夜班交接")          # the same words are not asked about twice
    assert sharpen.prove({"processes": "nonsense"}, {}) == {"facts": [], "links": []}


def test_what_it_is_not_sure_about_is_asked_once(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    put(tmp_path, "旧版.docx", _word({"交付评审流程": ["1. 开评审会（项目经理）", "2. 做出厂检查（质检员）", "3. 收齐评审资料"]}))
    v = shelf.view(tmp_path)
    q = next(a for a in v["asks"] if a["kind"] == "steps")
    assert q["process"] == "交付评审" and {o["name"] for o in q["options"]} == {"手册.html", "旧版.docx"}
    shelf.answer(tmp_path, q["key"], next(o["a"] for o in q["options"] if o["name"] == "旧版.docx"))
    r = next(a for a in shelf.view(tmp_path)["asks"] if a["kind"] == "role")
    assert {r["a"], r["b"]} == {"质检工程师", "质检员"}
    shelf.answer(tmp_path, r["key"], "yes")
    v = shelf.view(tmp_path)
    p = proc(v, "交付评审")
    assert [s["name"] for s in p["steps"]] == ["开评审会", "做出厂检查", "收齐评审资料"] and not [a for a in v["asks"] if a["kind"] in ("steps", "role")]
    assert len([x for x in v["roles"] if "质检" in x["name"]]) == 1
    put(tmp_path, "旧版.docx", _word({"交付评审流程": ["1. 开评审会（项目经理）", "2. 做出厂检查（质检员）", "3. 收齐评审资料"], "附录": ["一句话"]}))
    assert not [a for a in shelf.view(tmp_path)["asks"] if a["kind"] in ("steps", "role")]       # the answers hold for the next version


def _word(chapters):
    from docx import Document
    d = Document()
    for h, lines in chapters.items():
        d.add_heading(h, 1)
        for ln in lines:
            d.add_paragraph(ln)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


# ------------------------------------------------------------------ the papers of a project against the process

BAD_PAPERS = [("项目周报.md", "12月8日 已和客户一起验收，验收单已签字。\n12月2日 出厂检查已完成。\n勘察报告已交给客户。\n12月10日 评审会已开完，结论单已签字。\n")]


def test_planted_contradictions_are_said(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    K = use.pick(tmp_path, {}, "做一份交付评审胶片", "zh", BAD_PAPERS)
    got = {(h["kind"], w) for h in K["hints"] for w in ("备件到货清单", "吊装许可", "勘察报告", "收齐评审资料", "开评审会") if f"「{w}」" in h["text"]}
    assert ("missing", "备件到货清单") in got and ("missing", "吊装许可") in got and ("missing", "勘察报告") not in got
    assert ("skipped", "收齐评审资料") in got and all(h["open"].startswith("/knowledge/#/at/") for h in K["hints"])
    late = use.check(proc(shelf.view(tmp_path), "交付评审"), [("a.md", "12月10日 出厂检查已完成\n12月2日 评审会已开完\n评审资料已收齐\n备件到货清单、吊装许可、勘察报告都在")], shelf.view(tmp_path), "zh")
    assert [h["kind"] for h in late] == ["order"]
    fine = use.check(proc(shelf.view(tmp_path), "交付评审"), [("a.md", "12月1日 评审资料已收齐：备件到货清单、吊装许可、勘察报告\n12月2日 出厂检查已完成\n12月5日 评审会已开完")], shelf.view(tmp_path), "zh")
    assert fine == []


def test_a_contradiction_a_model_sees_needs_both_sides(tmp_path):
    put(tmp_path, "手册.html", B.one_file())

    def ask(system, prompt, need):
        ln = next(x for x in prompt.splitlines() if x.startswith("L") and "客户经理" in x)
        k = next(x for x in prompt.splitlines() if x.startswith("K") and "做出厂检查" in x)
        return {"items": [{"k": k.split()[0], "l": ln.split()[0], "quote": "出厂检查由客户经理完成", "say": "流程要质检工程师做出厂检查"}, {"k": k.split()[0], "l": ln.split()[0], "quote": "没有这句话", "say": "编的"}]}
    K = use.pick(tmp_path, {}, "做一份交付评审胶片", "zh", [("周报.md", "出厂检查由客户经理完成。")], ask)
    assert [h["text"].split("（")[0] for h in K["hints"] if h["kind"] == "clash"] == ["流程要质检工程师做出厂检查"]


def test_the_process_never_proves_what_happened():
    from deck_engine.studio.deck_like import Proof
    facts = [{"id": "H1", "type": "info", "text": "评审会已开", "when": "", "src": []}, {"id": "K1", "type": "how", "text": "按流程：发货前 45 个工作日开评审会", "when": "", "src": []}]
    pr = Proof(facts, {}, "zh")
    assert pr.ok("流程要求发货前 45 个工作日开评审会", ["K1"], "a")
    assert not pr.ok("评审会提前 45 个工作日开了", ["H1"], "a") and not pr.ok("提前 45 个工作日", [], "a")


def test_a_request_about_something_else_gets_nothing(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    assert use.pick(tmp_path, {}, "帮我写本周周报", "zh") is None and use.pick(tmp_path, {}, "a birthday card for Mia", "en") is None
    assert use.pick(tmp_path, {}, "做一份交付评审胶片", "zh")
    assert use.pick(tmp_path, {"no_knowledge": True}, "做一份交付评审胶片", "zh") is None
    shelf.change(tmp_path, shelf.sources(tmp_path)[0]["id"], live=False)
    assert use.pick(tmp_path, {}, "做一份交付评审胶片", "zh") is None and not A.reply(tmp_path, "交付评审有哪些步骤")["found"]


# ------------------------------------------------------------------ the front page

def how_model(system, prompt, n, need):
    """The canned model of test_work, which also uses a step of the process on its page."""
    if need == "names":
        return {"names": []}
    if need == "make":
        ask = re.search(r"(?:做|给|把).*(?:胶片|表格)", prompt)
        return {**model(system, prompt, n, need), "title": "交付评审", "about": "", "request": ask[0] if ask else "交付评审胶片"}
    if need == "items" and "contradictions" in system:
        return {"items": []}
    got = model(system, prompt, n, need)
    ks = [ln.split()[0] for ln in prompt.splitlines() if re.match(r"K\d+ ", ln) and "第 2 步" in ln]
    if need == "pages" and "content pages" in system and ks:
        got["pages"][0]["facts"] = ["H2", "H3", *ks]
    if need == "blocks" and ks and "content pages" not in system:
        got["blocks"][1] = {"type": "table", "title": "按流程", "src": ks, "columns": [{"key": "a", "label": "谁"}, {"key": "b", "label": "做什么"}], "rows": [{"a": "质检工程师", "b": "做出厂检查"}, {"a": "质检工程师", "b": "交出厂检查记录表"}]}
    if need == "sheets":
        return {"title": "资料", "asks": [], "sheets": [{"name": "资料", "note": "", "columns": ["资料", "谁给"], "rows": [{"c": ["勘察报告", "勘察工程师"], "src": [re.search(r"^(K\d+) .*「勘察报告」由", prompt, re.M)[1]]}, {"c": ["吊装许可", "安全主管"], "src": [re.search(r"^(K\d+) .*「吊装许可」由", prompt, re.M)[1]]}]}]}
    return got


@pytest.fixture
def desk(web, tmp_path, monkeypatch):  # noqa: F811
    from deck_engine.studio.work import desk as D
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", how_model)
    monkeypatch.setattr(D, "suites", lambda *a, **k: [])               # other designs and the second look draw the deck five times; they have tests of their own
    monkeypatch.setattr(D, "_better", lambda store, pid, rid, *a: rid)
    put(tmp_path, "港机流程手册.html", B.one_file())
    return web


def make(c, text, files=(), **change):
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    ids = [c.post(f"/api/same/projects/{pid}/files?filename={n}", content=t.encode()).json()["added"][0]["id"] for n, t in files]
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": text, "files": ids}))
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": change}))
    return pid, cid, next(r for r in c.get(f"/api/work/projects/{pid}/chats/{cid}").json()["runs"] if r["id"] == out["run"])


PAPER = "滨海示例项目周报（虚构）\n滨海示例项目 12月3日 出厂检查已完成，48 项里 6 项要整改。\n滨海示例项目 12月9日 评审会已开完。\n勘察报告已归档，客户经理已收到。\n整改由安装队长在 1 月 15 日前做完。\n"


def test_a_deck_uses_a_step_names_it_and_says_what_is_missing(desk, tmp_path):
    from pptx import Presentation
    pid, cid, r = make(desk, "做一份交付评审汇报胶片", [("项目周报.md", PAPER)])
    chip = [x for x in r["used"] if x["kind"] == "how"]
    assert [x["name"] for x in chip] == ["交付评审 · 港机流程手册.html"] and chip[0]["open"].startswith("/knowledge/#/at/")
    assert r["how"] == "new"                            # the page shows its design buttons by this word
    step = next(x for x in r["knowledge"]["items"] if "做出厂检查" in x["text"])
    assert step["on"] == [2] and step["loc"] == "交付评审 › 2. 做出厂检查" and shelf.place(tmp_path, step["open"].rsplit("/", 1)[1])["file"] == "港机流程手册.html"
    assert any("吊装许可" in h["text"] for h in r["knowledge"]["hints"]) and not any("勘察报告" in h["text"] for h in r["knowledge"]["hints"])
    blob = desk.get(f"/api/same/projects/{pid}/runs/{r['id']}/file").content
    words = " ".join(s.text_frame.text for sl in Presentation(io.BytesIO(blob)).slides for s in sl.shapes if s.has_text_frame)
    assert "做法：港机流程手册 · 交付评审" in words
    new = done(desk, desk.post(f"/api/work/projects/{pid}/runs/{r['id']}/without", json={"kind": "how", "id": chip[0]["id"], "chat": cid}))
    r2 = next(x for x in desk.get(f"/api/work/projects/{pid}").json()["runs"] if x["id"] == new["run"])
    assert not [x for x in r2["used"] if x["kind"] == "how"] and not r2.get("knowledge")


def test_the_process_alone_is_content_enough_and_a_changed_deck_keeps_its_source(desk):
    pid, cid, r = make(desk, "给新同事讲讲交付评审怎么走，做成胶片")
    assert r["report"]["pages"] >= 2 and [x["name"] for x in r["used"] if x["kind"] == "how"]
    parts = desk.get(f"/api/work/projects/{pid}/runs/{r['id']}/parts").json()
    b = next(b for p in parts["pages"] for b in p["parts"] if len(b["options"]) > 2)
    page = next(p["page"] for p in parts["pages"] if b in p["parts"])
    new = done(desk, desk.post(f"/api/work/projects/{pid}/runs/{r['id']}/swap", json={"page": page, "block": b["block"], "form": next(o["form"] for o in b["options"] if not o["now"]), "chat": cid}))
    r2 = next(x for x in desk.get(f"/api/work/projects/{pid}").json()["runs"] if x["id"] == new["run"])
    assert [x["name"] for x in r2["used"] if x["kind"] == "how"] and r2["knowledge"]["items"]


def test_a_workbook_takes_roles_from_the_shelf(desk, tmp_path):
    from openpyxl import load_workbook
    pid, _, r = make(desk, "把交付评审要的资料和谁给做成 Excel 表格", [("项目周报.md", PAPER)], make="sheet")
    ws = load_workbook(io.BytesIO(desk.get(f"/api/same/projects/{pid}/runs/{r['id']}/file").content)).active
    assert [c.value for c in ws[5]][:2] == ["勘察报告", "勘察工程师"] and [c.value for c in ws[6]][:2] == ["吊装许可", "安全主管"]
    assert [x for x in r["used"] if x["kind"] == "how"] and any("吊装许可" in x["text"] for x in r["knowledge"]["items"])


def test_a_document_gets_the_process_as_a_paper_that_says_what_it_is(desk, monkeypatch):
    from deck_engine.studio.work import desk as D
    from doc_studio import work
    seen = {}

    def write(o, stage):
        seen.update(o)
        return {"untraced": [], "leaks": [], "gaps": [], "spec": {"kind": "doc", "meta": {"title": "说明"}, "style": {"pack": "memo"}, "body": [{"type": "p", "text": "吊装许可由安全主管给，出厂检查由质检工程师做。"}]}}

    def out(store, pid, spec, rep, meta, request, record, t0, log, render):
        rd = D._new_run(store, pid)
        D._write(rd / "spec.json", spec)
        return D._keep(store, pid, "docx", rep, meta, request, record, t0, 0, rd)
    monkeypatch.setattr(work, "write", write)
    monkeypatch.setattr(D, "_doc_out", out)
    _, _, r = make(desk, "写一份交付评审说明文档", [("项目周报.md", PAPER)], make="doc")
    name, text = seen["files"][-1]
    assert name.startswith("知识：") and text.startswith("[知识架：这件事该怎么做。不是本项目发生过的事") and "不能写成已经做了" in seen["prompt"]
    assert [x["name"] for x in r["used"] if x["kind"] == "how"] and not any("收齐评审资料" in x["text"] for x in r["knowledge"]["items"])       # only what stands in the document is named
    assert any("安全主管" in x["text"] for x in r["knowledge"]["items"])


def test_a_workbook_in_the_format_of_a_sample_uses_the_process(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from deck_engine.studio import same
    from tests.test_same_format import FACTS, PAPERS, book

    def ask(system, prompt, _n, need, images=None):
        if need == "items":
            return {"items": FACTS}
        if need != "blocks":
            return {need: {} if need == "learn" else []}
        assert "[how]" in prompt and "不是这个项目发生过的事" in prompt
        k = re.search(r"^(K\d+) \[how\] .*第 2 步 做出厂检查", prompt, re.M)[1]
        return {"title": "出厂计划", "blocks": [{"form": {}, "rows": [{"c": ["出厂", "做出厂检查", "交出厂检查记录表", "质检工程师"], "src": [k]}, {"c": ["出厂", "提前量", "发货前 5 个工作日已开评审会", ""], "src": ["H2"]}, {"c": ["入门", "写用例", "第 3 周完成 14 个用例", "林示例"], "src": ["H2"]}]}]}
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", ask)
    monkeypatch.setattr(same, "_previews", lambda *a, **k: 0)
    put(tmp_path, "手册.html", B.one_file().replace("发货前 5 个工作日".encode(), "发货前 77 个工作日".encode()))
    pid = same.new_project(tmp_path, "出厂", "")["id"]
    f = tmp_path / "w.md"
    f.write_text(PAPERS[0][1], "utf-8")
    same.add_file(tmp_path, pid, "周报.md", f)
    sid = same.add_sample(tmp_path, "计划.xlsx", book())["id"]
    K = use.pick(tmp_path, {}, "照着这个做交付评审的计划", "zh")
    run = same.make(tmp_path, pid, same.Make(sample=sid, request="照着这个做交付评审的计划"), how=K)
    ws = load_workbook(io.BytesIO((same._dir(tmp_path, "projects", pid) / "runs" / run["id"] / "out.xlsx").read_bytes())).worksheets[0]
    t = " ".join(str(c.value) for r in ws.iter_rows() for c in r if c.value is not None)
    assert "质检工程师" in t and "14 个用例" in t


def test_a_question_goes_to_the_shelf_or_to_the_papers(desk):
    ch = desk.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    say = lambda t: done(desk, desk.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": t, "files": []}))      # noqa: E731
    a = say("交付评审要准备哪些资料，谁给？")
    assert "安全主管" in a["text"] and a["used"][0]["kind"] == "how" and a["flow"]["steps"] and a["src"] and not a["hints"]
    assert "安全主管" in say("交付评审要准备哪些资料")["text"]           # no question mark: still a question
    assert say("给新同事做一份交付评审流程的胶片")["kind"] == "plan"
    ch = desk.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    assert "没有找到" in say("出差报销的流程怎么走？")["text"]
    desk.post(f"/api/same/projects/{pid}/files?filename=周报.md", content=PAPER.encode())
    a = say("交付评审要准备哪些资料，谁给？")
    assert any("备件到货清单" in h["text"] for h in a["hints"])
    assert "质检工程师" in say("出厂检查谁负责？")["text"]
    a = say("我们项目的出厂检查做了吗，谁负责整改？")
    assert not a.get("flow") and not [x for x in a["used"] if x["kind"] == "how"]           # what happened stands in the papers


# ------------------------------------------------------------------ the edition for colleagues

def _all_bytes(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return blob + b"".join(z.read(i) + i.filename.encode() for i in z.infolist())


def _nowhere(text, raw):
    """Not in UTF-8, UTF-16, GBK or as \\u escapes, whole or in its pieces."""
    for t in [text, *re.split(r"[，。；：]", text)]:
        if len(t) >= 5:
            for form in (t.encode(), t.encode("utf-16-le"), t.encode("gb18030"), json.dumps(t)[1:-1].encode()):
                assert form not in raw, t


def test_only_me_is_in_no_byte_of_the_file(tmp_path):
    put(tmp_path, "手册.html", B.one_file(True))
    sid = shelf.sources(tmp_path)[0]["id"]
    with pytest.raises(share.ShareError):
        share.write(tmp_path, "x")                     # nothing is shared until somebody says so
    shelf.mark(tmp_path, sid, "share")
    tree = shelf.tree(tmp_path, sid)
    note = next(p for p in tree["docs"][0]["parts"] if p["name"].startswith("我的笔记"))
    shelf.mark(tmp_path, note["id"], "me")
    shelf.mark(tmp_path, "p:" + flows.key("变更管理"), "me")
    lst = share.look(tmp_path, "给新同事")
    assert "交付评审" in lst["processes"] and "变更管理" not in json.dumps(lst["processes"], ensure_ascii=False) and lst["blotted"] and lst["left_out"]["parts"] == 2
    name, blob = share.write(tmp_path, lst["token"], "给新同事")
    raw = _all_bytes(blob)
    for t in [B.PRIVATE["title"], B.PRIVATE["text"], "Ravenna Quill", "48,650", "变更管理", "Change control", "变更申请单", "变更评估表", "写变更申请", str(tmp_path), sid]:
        _nowhere(t, raw)
    with shelf.db(tmp_path) as con:                     # and every private line of the shelf, piece by piece
        marks = shelf.marks(con)
        units = [dict(r) for r in con.execute("SELECT id, quote FROM units")]
    ours = "\n".join(u["quote"] for u in units if marks[u["id"].rsplit(".", 1)[0]] == "share")
    mine = [u["quote"] for u in units if marks[u["id"].rsplit(".", 1)[0]] == "me"]
    assert len(mine) >= 5
    for q in mine:
        for bit in re.split(r" \| |[，。：]", q):
            if len(bit) >= 5 and bit not in ours:
                _nowhere(bit, raw)
    assert "交付评审".encode() in raw


def test_the_last_wall_stops_a_leak_the_first_ones_missed(tmp_path, monkeypatch):
    put(tmp_path, "手册.html", B.one_file(True))
    shelf.mark(tmp_path, shelf.sources(tmp_path)[0]["id"], "share")
    note = next(p for p in shelf.tree(tmp_path, shelf.sources(tmp_path)[0]["id"])["docs"][0]["parts"] if p["name"].startswith("我的笔记"))
    shelf.mark(tmp_path, note["id"], "me")
    real = share.build

    def leaky(store, name=""):
        x = real(store, name)
        x["book"]["docs"][0]["name"] = "报价底价 48,650 写在紫色本子里"
        return x
    token = share.look(tmp_path)["token"]
    monkeypatch.setattr(share, "build", leaky)
    with pytest.raises(share.ShareError, match="检查没有通过"):
        share.write(tmp_path, token)


def test_a_private_chapter_with_a_new_name_stays_private(tmp_path):
    put(tmp_path, "笔记.md", "# 公开\n\n大家都能看的一段话在这里。\n\n# 我的底价\n\n底价是 71,300 元，不要说。\n".encode())
    sid = shelf.sources(tmp_path)[0]["id"]
    shelf.mark(tmp_path, sid, "share")
    shelf.mark(tmp_path, next(p["id"] for p in shelf.tree(tmp_path, sid)["docs"][0]["parts"] if p["name"] == "我的底价"), "me")
    put(tmp_path, "笔记.md", "# 公开\n\n大家都能看的一段话在这里。\n\n# 价格想法\n\n底价是 71,300 元，不要说。\n".encode())
    _, blob = share.write(tmp_path, share.look(tmp_path)["token"])
    _nowhere("71,300 元", _all_bytes(blob))


def test_the_list_must_be_the_one_that_was_seen(tmp_path):
    put(tmp_path, "手册.html", B.one_file())
    shelf.mark(tmp_path, shelf.sources(tmp_path)[0]["id"], "share")
    old = share.look(tmp_path)["token"]
    put(tmp_path, "手册.html", B.one_file().replace("开评审会".encode(), "开大会".encode()))
    with pytest.raises(share.ShareError, match="又变了"):
        share.write(tmp_path, old)


def test_a_colleague_puts_it_in_and_later_a_newer_one(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    put(a, "手册.html", B.one_file(True))
    shelf.mark(a, shelf.sources(a)[0]["id"], "share")
    _, one = share.write(a, share.look(a, "手册")["token"], "手册")
    f = tmp_path / "one.zip"
    f.write_bytes(one)
    assert share.is_pack(f) and share.take(b, f)["news"] == "new" and share.take(b, f)["news"] == "same"
    r = A.reply(b, "交付评审要准备哪些资料，谁给？")
    assert "安全主管" in r["answer"] and r["cites"][0]["file"] == "手册.html"
    time.sleep(.01)
    put(a, "手册.html", B.one_file().replace("开评审会".encode(), "开线上评审会".encode()))
    _, two = share.write(a, share.look(a, "手册")["token"], "手册")
    g = tmp_path / "two.zip"
    g.write_bytes(two)
    assert share.take(b, g)["news"] == "newer" and proc(shelf.view(b), "交付评审")["steps"][2]["name"] == "开线上评审会" and len(shelf.sources(b)) == 1
    with pytest.raises(share.ShareError, match="旧"):
        share.take(b, f)
    with pytest.raises(share.ShareError, match="自己"):
        share.take(a, g)
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("list.md", "")
        z.writestr("book.json", json.dumps({"kind": share.KIND, "v": 1, "id": "0" * 12, "docs": [], "parts": [], "units": [["../../x", "", ""]], "facts": [], "links": []}))
    with pytest.raises(share.ShareError, match="不是知识包"):
        share.take(b, f)


def test_what_is_taken_out_is_gone_from_the_disk(tmp_path):
    put(tmp_path, "笔记.md", "# 甲\n\n紫色本子里的底价是 71300 Quillfeather。\n".encode())
    shelf.remove(tmp_path, shelf.sources(tmp_path)[0]["id"])
    assert not any(b"uillfeather" in p.read_bytes() for p in shelf.home(tmp_path).rglob("*") if p.is_file())


# ------------------------------------------------------------------ over HTTP, as the page does it

@pytest.fixture
def c(tmp_path, monkeypatch):
    from deck_engine.studio import app as studio, same
    from fastapi.testclient import TestClient
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    return TestClient(studio.create_app(), base_url="http://127.0.0.1:8795")


def ready(c, r):
    assert r.status_code == 200, r.text
    for _ in range(300):
        j = c.get(f"/api/knowledge/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            return j
        time.sleep(.05)
    raise AssertionError(j)


def test_the_page_from_an_empty_shelf_to_an_export(c, tmp_path):
    assert "knowledge.js" in c.get("/knowledge/").text and c.get("/api/knowledge").json()["sources"] == []
    assert ready(c, c.post("/api/knowledge/example"))["state"] == "done"
    d = tmp_path / "pages"
    d.mkdir()
    for n, b in B.pages().items():
        (d / n).write_bytes(b)
    assert ready(c, c.post("/api/knowledge/folders", json={"path": f'"{d}"'}))["result"]["docs"] == 9          # Explorer's "Copy as path" puts quotes round it
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("a/手册.docx", B.word())
        w.writestr("a/清单.xlsx", B.excel())
        w.writestr("a/setup.exe", b"MZ")
    assert ready(c, c.post("/api/knowledge/files?filename=all.zip", content=z.getvalue()))["result"]["docs"] == 2
    h = c.get("/api/knowledge?lg=en").json()
    assert len(h["processes"]) == 8 and len(h["sources"]) == 3 and any(p["name"] == "Delivery review" for p in h["processes"])
    p = c.get("/api/knowledge/process/" + flows.key("交付评审")).json()
    assert p["mark"] == "me" and p["need"][2]["from"][0]["name"] == "安全主管" and p["need"][2]["out_of"]["name"] == "现场勘察" and len(p["steps"][1]["at"]) == 4
    at = c.get("/api/knowledge/at/" + p["steps"][0]["at"][0]["id"]).json()
    f = c.get("/api/knowledge/file/" + at["doc"])
    assert f.headers["content-disposition"].startswith("attachment") and f.headers["content-type"] == "application/octet-stream"        # never opened as a page of the studio
    assert c.get("/api/knowledge/role/" + flows.key("安全主管")).json()["gives"]
    assert c.get("/api/knowledge/search?q=jfps").json()["processes"][0]["name"] == "交付评审"
    assert "勘察报告" in c.post("/api/knowledge/ask", json={"q": "交付评审要准备哪些资料？"}).json()["answer"]
    assert c.get("/api/knowledge/share").json()["token"] == ""
    assert c.post("/api/knowledge/mark", json={"what": "p:" + flows.key("交付评审"), "to": "share"}).json()["parts"] >= 4
    lst = c.get("/api/knowledge/share?name=x").json()
    out = c.post("/api/knowledge/share", json={"name": "x", "token": lst["token"]})
    assert out.status_code == 200 and lst["processes"] == ["交付评审"] and "吊机安装".encode() not in _all_bytes(out.content)
    assert c.post("/api/knowledge/share", json={"name": "x", "token": "0"}).status_code == 422
    q = c.get("/api/knowledge").json()["asks"][0]
    assert c.post("/api/knowledge/answer", json={"key": q["key"], "a": "nonsense"}).status_code == 422 and c.post("/api/knowledge/answer", json={"key": q["key"], "a": q["options"][0]["a"]}).status_code == 200
    bad = ready(c, c.post("/api/knowledge/files?filename=x.exe", content=b"MZ"))
    assert bad["state"] == "failed" and "Word" in bad["error"]
    assert ready(c, c.post("/api/knowledge/folders", json={"path": str(tmp_path)}))["state"] == "failed"           # the program's own data is no book
    for s in h["sources"]:
        assert c.delete("/api/knowledge/sources/" + s["id"]).status_code == 200
    assert c.get("/api/knowledge").json()["processes"] == [] and not list((shelf.home(tmp_path) / "files").glob("*"))
    pid = c.post("/api/work/projects", json={"name": "港口"}).json()["pid"]
    c.patch(f"/api/knowledge/projects/{pid}", json={"on": False})
    assert c.get(f"/api/work/projects/{pid}").json()["no_knowledge"] is True
