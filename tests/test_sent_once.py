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


def test_ten_uploads_are_read_together_once_and_only_when_an_answer_needs_it(asked, plaza, tmp_path):  # noqa: F811
    pid = same.new_project(tmp_path, "x", "")["id"]
    c = desk.new_chat(tmp_path, pid)

    def paper(i):
        t = tmp_path / "in"
        t.write_text(f"第 {i} 份资料\n回归测试第 {i} 轮跑完 {100 + i} 个用例，关了 {i} 个缺陷。\n", "utf-8")
        same.add_file(tmp_path, pid, f"p{i}.txt", t)
    for i in range(4):
        paper(i)
    assert not asked
    quote = "回归测试第 3 轮跑完 103 个用例，关了 3 个缺陷。"
    plaza.canned = [{"has": "Return facts that a later answer", "say": {"facts": [{"text": quote, "kind": "finding", "unit": f"U{i}", "quote": quote} for i in range(1, 9)], "links": []}}]
    read = lambda: sum("Return facts that a later answer" in q for q in asked)                  # noqa: E731
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 3 轮跑了多少用例？")
    q = next(q for q in asked if "Return facts that a later answer" in q)
    assert read() == 1 and all(q.count(f"跑完 {100 + i} 个用例") == 1 for i in range(4))
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 3 轮关了几个缺陷？")
    assert read() == 1
    paper(9)
    desk.answer(tmp_path, pid, c["cid"], "回归测试第 9 轮跑了多少用例？")
    assert read() == 2
