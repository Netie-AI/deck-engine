"""The base of the editors: the original is never written to, every step can be undone, two windows cannot write over each other."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.studio import edit
from deck_engine.studio.edit import router


def _apply(path, s):
    if not s.get("add"):
        raise edit.EditError("写点什么 | Write something")
    return path.read_bytes() + s["add"].encode(), f"加了 {s['add']} | Added {s['add']}"


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setitem(edit.KINDS, "note", edit.Kind("note", ("note",), lambda p, q: {"text": p.read_text()}, _apply))
    (tmp_path / "static").mkdir()
    app = FastAPI()
    app.include_router(router.build(lambda: tmp_path, tmp_path / "static"))
    c = TestClient(app)
    c.store = tmp_path
    return c


def _open(web):
    return web.post("/api/edit?filename=a b.note", content=b"one").json()["id"]


def _text(web, i):
    return web.get(f"/api/edit/{i}/view").json()["text"]


def test_steps_undo_redo_and_the_original(web):
    i = _open(web)
    for n, t in enumerate(" two", 0):
        web.post(f"/api/edit/{i}/step", json={"step": {"add": t}, "at": n})
    assert _text(web, i) == "one two"
    assert web.post(f"/api/edit/{i}/go/1").json()["redo"].startswith("加了 t")
    assert _text(web, i) == "one "
    m = web.post(f"/api/edit/{i}/step", json={"step": {"add": "!"}, "at": 1}).json()
    assert _text(web, i) == "one !" and m["redo"] is None and m["now"] == 2 and len(m["history"]) == 2, "what was undone is gone after a new step"
    d = web.store / "edit" / i
    assert (d / "v0000.note").read_bytes() == b"one" and sorted(f.name for f in d.glob("v*")) == ["v0000.note", "v0001.note", "v0002.note"]
    r = web.get(f"/api/edit/{i}/file")
    assert r.content == b"one !" and "a%20b.note" in r.headers["content-disposition"]


def test_a_window_that_is_behind_is_told_and_a_refused_step_changes_nothing(web):
    i = _open(web)
    web.post(f"/api/edit/{i}/step", json={"step": {"add": "x"}, "at": 0})
    r = web.post(f"/api/edit/{i}/step", json={"step": {"add": "y"}, "at": 0})
    assert r.status_code == 422 and "another window" in r.json()["detail"]["error"]
    assert web.post(f"/api/edit/{i}/step", json={"step": {}, "at": 1}).status_code == 422
    assert _text(web, i) == "onex" and web.get(f"/api/edit/{i}").json()["now"] == 1


def test_what_cannot_be_opened_says_so_and_leaves_nothing_behind(web, monkeypatch):
    monkeypatch.setitem(edit.KINDS, "bad", edit.Kind("bad", ("bad",), lambda p, q: 1 / 0, _apply))
    r = web.post("/api/edit?filename=x.bad", content=b"1")
    assert r.status_code == 422 and "cannot be opened" in r.json()["detail"]["error"] and not list((web.store / "edit").iterdir())
    assert web.post("/api/edit?filename=x.exe", content=b"1").status_code == 422
    for bad in ("../../etc", "zz", "0" * 12):
        assert web.get(f"/api/edit/{bad}").status_code == 404


def test_a_result_opened_twice_is_the_same_work(tmp_path, monkeypatch):
    monkeypatch.setitem(edit.KINDS, "note", edit.Kind("note", ("note",), lambda p, q: {}, _apply))
    o = {"pid": "p", "cid": "c", "rid": "r"}
    a = edit.open_file(tmp_path, "a.note", b"1", o)
    edit.step(tmp_path, a["id"], {"add": "2"})
    assert edit.open_file(tmp_path, "a.note", b"1", o)["id"] == a["id"] and edit.path(tmp_path, a["id"])[0].read_bytes() == b"12"


def test_old_versions_go_but_the_original_stays(tmp_path, monkeypatch):
    monkeypatch.setitem(edit.KINDS, "note", edit.Kind("note", ("note",), lambda p, q: {}, _apply))
    monkeypatch.setattr(edit, "KEEP", 3)
    i = edit.open_file(tmp_path, "a.note", b"")["id"]
    for _ in range(6):
        edit.step(tmp_path, i, {"add": "x"})
    d = tmp_path / "edit" / i
    assert sorted(f.stem for f in d.glob("v*")) == ["v0000", "v0004", "v0005", "v0006"] and json.loads((d / "meta.json").read_text())["now"] == 6
    with pytest.raises(edit.EditError):
        edit.go(tmp_path, i, 2)


def test_no_route_needs_a_package_the_exe_does_not_have():
    """fastapi's File() and Form() want python-multipart: it was on the machine of the writer and not in requirements.txt."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    found = [str(p) for d in ("deck_engine", "doc_studio", "app_studio", "media_engine", "vid_engine", "intake", "gates") for p in (root / d).rglob("*.py") if re.search(r"\bUploadFile\b|= (?:File|Form)\(", p.read_text("utf-8"))]
    assert not found or "python-multipart" in (root / "requirements.txt").read_text("utf-8"), found


def test_the_editors_are_in_the_menu_and_every_page_has_its_mark_in_the_tab():
    from pathlib import Path
    s = Path(edit.__file__).resolve().parents[1] / "static"
    shell = (s / "shell.js").read_text("utf-8")
    work = (s / "work.js").read_text("utf-8")
    assert 'path.startsWith("/edit")' in shell and "/edit/" in work          # the editor stays reachable; it is no longer a left-rail row
    assert [p.name for p in s.glob("*.html") if 'rel="icon"' not in p.read_text("utf-8")] == []
    named = (s / "edit/edit.js").read_text("utf-8").split("const NAMED")[1].split("\n")[0]
    router.build(lambda: s, s)
    assert len(edit.KINDS) >= 4 and all(f"{k}: " in named for k in edit.KINDS)                  # a person reads PowerPoint and Excel, not a list of file endings
