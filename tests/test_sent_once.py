"""A paper goes to the model once in a question, and the program's own files never."""
import json

import pytest
from test_spend import plaza  # noqa: F401

from deck_engine.studio import kb_fill, same
from deck_engine.studio.work import desk
from deck_engine.studio.work import memory as M
from deck_engine.studio.work import router as R

OURS = ("project.json", "ontology.json", "index.sqlite", "facts.json", "Workspace files")


@pytest.fixture()
def asked(plaza, monkeypatch):  # noqa: F811
    """Everything that is asked, as it goes out."""
    got, real = [], kb_fill.ask

    def ask(system, prompt, *a, **k):
        got.append(system + "\n" + prompt)
        return real(system, prompt, *a, **k)
    monkeypatch.setattr(kb_fill, "ask", ask)
    return got


def put(store, demo):
    d, c, ids = R.DEMOS / demo, desk.new_chat(store), []
    for f in sorted((d / "files").glob("*")):
        t = store / f"in-{f.name}"
        t.write_bytes(f.read_bytes())
        ids += [a["id"] for a in same.add_file(store, c["pid"], f.name, t)["added"]]
    return json.loads((d / "demo.json").read_text("utf-8")), c, ids


def test_every_line_of_a_paper_stands_once_in_a_question(asked, tmp_path, needs_browser):
    x, c, ids = put(tmp_path, "f-minutes")
    assert M.add(tmp_path, None, "how", "纪要的标题写结论")
    m = desk.send(tmp_path, c["pid"], c["cid"], x["say"], ids)
    desk.go(tmp_path, c["pid"], c["cid"], m["id"], {"learn": False})
    lines = [t.strip() for t in next((R.DEMOS / "f-minutes" / "files").glob("*")).read_text("utf-8").splitlines() if len(t.strip()) > 12]
    assert len(asked) == 3 and len(lines) > 8                       # what is wanted, the form, its second reader
    for q in asked:
        assert not [t for t in lines if q.count(t.rstrip("。")) > 1] and not [w for w in OURS if w in q]
    form = next(q for q in asked if "You fill in a fixed form" in q)
    assert all(t.rstrip("。") in form for t in lines) and "纪要的标题写结论" in form           # all of the paper, and what is really remembered


@pytest.mark.parametrize("demo", ["a-analysis", "b-training", "d-probation", "g-rollout", "i-book"])
def test_the_programs_own_files_are_in_no_question(asked, tmp_path, demo):
    x, c, ids = put(tmp_path, demo)
    m = desk.send(tmp_path, c["pid"], c["cid"], x["say"], ids)
    b = m["brief"]
    try:
        desk.go(tmp_path, c["pid"], c["cid"], m["id"], {"learn": False})
    except Exception:                                   # nobody answers the later questions here
        pass
    assert asked and b["make"] and not [(w, q[:60]) for q in asked for w in OURS if w in q]


def test_a_paper_somebody_left_out_does_not_come_back_as_a_memory(tmp_path):
    from deck_engine.project import shared_memory as SM
    pid = same.new_project(tmp_path, "x", "")["id"]
    d = tmp_path / "same" / "projects" / pid
    SM.remember(tmp_path, "周报.txt p 3: 回归测试跑完 126 个用例", pid, typ="fact")
    SM.remember(tmp_path, "样例.pptx: 5 pages: 旧标题", pid, typ="style")
    assert M.add(tmp_path, d, "fact", "验收以 12 月 3 日的版本为准")
    assert M.told(tmp_path, d) == "- 验收以 12 月 3 日的版本为准"
    assert "126" in str(SM.retrieve(tmp_path, "回归测试", pid))            # the search over the project still finds it


def test_uploads_ask_nothing_and_a_paper_is_read_once_by_the_work_that_needs_it(asked, plaza, tmp_path):  # noqa: F811
    pid = same.new_project(tmp_path, "x", "")["id"]
    d, c = tmp_path / "same" / "projects" / pid, desk.new_chat(tmp_path, pid)
    line = lambda i: f"回归测试第 {i} 轮跑完 {100 + i} 个用例，关了 {i} 个缺陷。"                   # noqa: E731

    def paper(i):
        t = tmp_path / "in"
        t.write_text(f"第 {i} 份资料\n{line(i)}\n", "utf-8")
        return same.add_file(tmp_path, pid, f"p{i}.txt", t)["added"][0]["id"]
    read = lambda: [q for q in asked if "Return facts that a later answer" in q]                 # noqa: E731
    onto = lambda: json.loads((d / "ontology.json").read_text("utf-8"))                         # noqa: E731
    say = lambda i, u: {"has": "Return facts that a later answer", "say": {"facts": [{"text": "不在资料里", "unit": u, "quote": "不在资料里"}, {"text": f"模型读到第 {i} 轮", "kind": "finding", "unit": u, "quote": line(i)}], "links": []}}      # noqa: E731
    ids = [paper(i) for i in range(4)]
    assert not asked and len(onto()["facts"]) >= 4 and onto()["by_model"] == []
    plaza.canned = [say(3, "U8")]
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 3 轮跑了多少用例？")
    assert len(read()) == 1 and all(read()[0].count(line(i)) == 1 for i in range(4)) and set(onto()["by_model"]) == set(ids)
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 3 轮关了几个缺陷？")
    assert len(read()) == 1
    new = paper(9)
    assert len(read()) == 1 and "模型读到第 3 轮" in str(onto()["facts"])                      # an upload keeps what was read
    plaza.canned = [say(9, "U10")]
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 9 轮跑了多少用例？")
    assert len(read()) == 2 and line(9) in read()[1] and not any(line(i) in read()[1] for i in range(4))
    texts = [f["text"] for f in onto()["facts"]]
    assert "模型读到第 3 轮" in texts and "模型读到第 9 轮" in texts and new in onto()["by_model"] and len({f["id"] for f in onto()["facts"]}) == len(texts)


def test_papers_nobody_could_read_stay_to_be_read(plaza, tmp_path):  # noqa: F811
    from deck_engine.project import ontology
    files = [{"id": "a", "name": "a.txt", "rows": [{"loc": "p 1", "text": "上线时间是 1 月 15 日"}]}, {"id": "b", "name": "b.png", "rows": []}]

    def nobody(*a):
        raise RuntimeError("no answer")
    was = ontology.build(files, ask=nobody)
    assert was["by_model"] == ["b"] and was["facts"][0]["text"] == "上线时间是 1 月 15 日"
    got = ontology.build(files, ask=lambda *a: {"facts": [{"text": "x", "unit": "U1", "quote": "nowhere"}]}, was=was)
    assert set(got["by_model"]) == {"a", "b"} and got["facts"][0]["text"] == "上线时间是 1 月 15 日"        # read, nothing proved: the rules stand
