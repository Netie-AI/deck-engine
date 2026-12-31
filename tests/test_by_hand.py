"""A result changed in the editor goes back into its chat as the newest version, and no later wish throws his changes away unasked."""
import dataclasses
import io

import pytest

from deck_engine.studio import edit, same
from deck_engine.studio.edit import router
from deck_engine.studio.work import by_hand, desk


def docx(*lines) -> bytes:
    import docx as D
    d = D.Document()
    for x in lines:
        d.add_paragraph(x)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def words(blob: bytes) -> list[str]:
    import docx as D
    return [p.text for p in D.Document(io.BytesIO(blob)).paragraphs]


@pytest.fixture
def made(tmp_path, monkeypatch):
    router.build(lambda: tmp_path, tmp_path)
    monkeypatch.setattr(same, "_previews", lambda rd, ext, blob, most=40: 1)
    c = desk.new_chat(tmp_path)
    pid, cid = c["pid"], c["cid"]
    rid = desk._file(tmp_path, pid, "docx", docx("交付周报", "本周完成 12 个站点"), {"ok": True}, {"title": "交付周报", "make": "doc", "brief": {"make": "doc", "request": "写周报"}}, "写周报", [], 0.0, lambda t: None)
    desk._tell(tmp_path, pid, cid, rid, "写好了")
    return tmp_path, pid, cid, rid


def test_what_he_changed_is_the_newest_version_and_the_one_before_stays(made, monkeypatch):
    store, pid, cid, rid = made
    m = edit.open_file(store, "交付周报.docx", (desk._run(store, pid, rid)[0] / "out.docx").read_bytes(), {"pid": pid, "cid": cid, "rid": rid})
    with pytest.raises(edit.EditError):
        by_hand.put_back(store, pid, cid, m["id"])
    monkeypatch.setitem(edit.KINDS, "word", dataclasses.replace(edit.KINDS["word"], apply=lambda f, s: (docx("交付周报", s["say"]), s["say"])))
    edit.step(store, m["id"], {"say": "本周完成 12 个站点，两个待验收"})
    out = by_hand.put_back(store, pid, cid, m["id"])
    rd, r = desk._run(store, pid, out["run"])
    assert words((rd / "out.docx").read_bytes()) == ["交付周报", "本周完成 12 个站点，两个待验收"]
    assert r["how"] == "hand" and r["parent"] == rid and r["title"] == "交付周报" and not r["report"].get("ok")      # nobody checked what he typed
    assert words((desk._run(store, pid, rid)[0] / "out.docx").read_bytes())[1] == "本周完成 12 个站点"
    assert desk.view(store, pid, cid)["chat"]["messages"][-1]["run"] == out["run"]
    assert edit.state(edit.path(store, m["id"])[1])["back"] == 1


def test_a_wish_that_writes_anew_asks_first_and_starts_from_the_version_before_his(made, monkeypatch):
    store, pid, cid, rid = made
    nd = desk._new_run(store, pid)
    (nd / "out.docx").write_bytes(docx("交付周报", "我自己写的"))
    desk._write(nd / "run.json", {**{k: v for k, v in desk._run(store, pid, rid)[1].items() if k != "id"}, "how": "hand", "parent": rid})
    desk._tell(store, pid, cid, nd.name, "放回来了")
    monkeypatch.setattr(desk, "ready", lambda: True)
    made_from = []
    monkeypatch.setattr(desk, "_make", lambda *a, **k: made_from.append(a) or pytest.fail("written anew without asking"))
    q = desk.change(store, pid, cid, nd.name, "语气更正式")
    assert "没有了" in q["text"] and q["choices"][0] == by_hand.ANEW[0] and not made_from
    said = desk.change(store, pid, cid, nd.name, by_hand.MYSELF[0])
    assert "自己动手改" in said["text"]
    desk.change(store, pid, cid, nd.name, "语气更正式")
    monkeypatch.setattr(desk, "_make", lambda store, pid, b, told, log, render: made_from.append(told) or rid)
    desk.change(store, pid, cid, nd.name, by_hand.ANEW[0])
    assert len(made_from) == 1 and "语气更正式" in made_from[0] and by_hand.ANEW[0] not in made_from[0]


def test_only_the_chat_it_came_from_can_take_it(made):
    store, pid, cid, rid = made
    other = desk.new_chat(store)
    m = edit.open_file(store, "x.docx", docx("a"), {"pid": pid, "cid": cid, "rid": rid})
    with pytest.raises(FileNotFoundError):
        by_hand.put_back(store, other["pid"], other["cid"], m["id"])
