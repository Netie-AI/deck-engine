"""Front-page scenarios with a fake model: files, images, mixed, same-mode, no vision, resume after a fail."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from deck_engine.studio import harness, provider, same, skillbook
from deck_engine.studio.work import brief as B, convert, router

PAPER = """# 变更管理 周报（虚构）
12 月共提了 48 单变更，其中 6 单没有回退方案。
提交变更要写清楚影响范围，评审两天内给结论。
执行在每周三 22:00 到 24:00 的窗口做。
张示例负责评审，李示例负责执行。
下一步：1 月 15 日前把模板放到门户。
"""


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (400, 240), "#DDE3E8").save(b, "PNG")
    return b.getvalue()


def model(system, prompt, _n, need):
    if need == "make":
        return {"make": "deck", "title": "变更管理汇报", "about": "变更管理", "request": "做一份变更管理汇报胶片",
                "kind": "", "way": "new", "sample": "", "project": "", "why": "", "lang": "zh", "questions": []}
    if need == "items":
        ln = [x.split(" ")[0] for x in prompt.splitlines() if x.startswith("L")]
        return {"items": [{"type": "info", "text": x.split(" ", 1)[1], "when": "", "src": [x.split(" ")[0]]}
                          for x in prompt.splitlines() if x.startswith("L")]} if ln else {"items": []}
    if need == "pages":
        return {"title": "变更管理 12 月", "subtitle": "虚构", "meta": [], "asks": [],
                "pages": [{"chapter": "结论", "title": "48 单变更里 6 单没有回退方案", "point": "先补回退",
                           "facts": ["H1", "H2", "H3", "H4"], "shows": ["process"], "pics": []}]}
    if need == "boxes":
        return {"boxes": [
            {"i": 0, "x": 0.05, "y": 0.22, "w": 0.9, "h": 0.12},
            {"i": 1, "x": 0.05, "y": 0.36, "w": 0.58, "h": 0.5},
            {"i": 2, "x": 0.66, "y": 0.36, "w": 0.29, "h": 0.5},
        ]}
    if need == "blocks":
        src = ["H1", "H2", "H3", "H4"]
        return {"title": "48 单变更里 6 单没有回退方案", "subtitle": "12 月", "message": "先补回退方案",
                "takeaway": "模板放到门户", "notes": "", "blocks": [
                    {"type": "diagram", "diagram": "process", "title": "三步", "src": src,
                     "steps": [{"label": "提交", "items": ["写清楚影响范围"]}, {"label": "评审", "items": ["两天内"]},
                               {"label": "执行", "items": ["窗口内"]}]},
                    {"type": "table", "title": "谁负责", "src": src,
                     "columns": [{"key": "a", "label": "谁"}, {"key": "b", "label": "做什么"}],
                     "rows": [{"a": "张示例", "b": "评审"}, {"a": "李示例", "b": "执行"}]},
                    {"type": "cards", "title": "要看的", "src": src,
                     "items": [{"title": "回退", "text": "6 单没有回退方案"}, {"title": "模板", "text": "1 月 15 日前放到门户"}]}]}
    return {need: []}


@pytest.fixture
def web(tmp_path, monkeypatch):
    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    app.include_router(same.build(lambda: tmp_path, Now(), None, Path(same.__file__).parent / "static"))
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", model)
    monkeypatch.setattr(provider, "vision_target", lambda: None)
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "1")
    return TestClient(app), tmp_path


def settled(c, r):
    import time
    j = {"state": "running"}
    for _ in range(400):
        j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
        if j["state"] != "running":
            break
        time.sleep(0.05)
    assert j["state"] == "done", j
    return j["result"]


def test_files_only_picks_a_skill_and_makes_a_deck(web, tmp_path):
    c, store = web
    chat = c.post("/api/work/chats").json()
    pid = chat["pid"]
    f = tmp_path / "w.md"
    f.write_text(PAPER, "utf-8")
    added = same.add_file(store, pid, "周报.md", f)
    assert added["added"]
    b = B.rules("做一份周报胶片", [{"id": added["added"][0]["id"], "name": "周报.md", "head": PAPER[:80]}], [], store)
    assert b["way"] == "new" and b["make"] == "deck"
    assert skillbook.match(store, "周报.md " + PAPER[:80], None)


def test_images_only_convert_without_a_mode(web, tmp_path):
    c, store = web
    got = convert.material("scan.png", _png())
    assert got["picture"] is True
    chat = c.post("/api/work/chats").json()
    pid = chat["pid"]
    f = tmp_path / "p.png"
    f.write_bytes(_png())
    added = same.add_file(store, pid, "现场.png", f)
    assert added["added"][0]["kind"] in ("picture", "paper")
    convert.fill(store, pid)


def test_mixed_files_stay_new_mode_without_a_sample_phrase(web, tmp_path):
    c, store = web
    chat = c.post("/api/work/chats").json()
    pid = chat["pid"]
    a = tmp_path / "a.md"
    a.write_text(PAPER, "utf-8")
    same.add_file(store, pid, "纪要.md", a)
    b = tmp_path / "b.png"
    b.write_bytes(_png())
    same.add_file(store, pid, "现场.png", b)
    files = [{"id": "1", "name": "纪要.md", "head": PAPER[:80]}, {"id": "2", "name": "现场.png", "head": ""}]
    r = B.rules("做评审胶片", files, [], store)
    assert r["way"] == "new"


def test_same_mode_only_when_asked(tmp_path):
    files = [{"id": "s", "name": "去年汇报.pptx", "head": ""}, {"id": "p", "name": "周报.md", "head": PAPER[:40]}]
    r = B.rules("照着这个样例做一份胶片", files, [], tmp_path)
    assert r["way"] == "same" and r["sample"] == "s"
    n = B.rules("做一份胶片", files, [], tmp_path)
    assert n["way"] == "new"


def test_no_vision_still_adds_the_picture(web, tmp_path, monkeypatch):
    c, store = web
    monkeypatch.setattr(provider, "vision_target", lambda: None)
    chat = c.post("/api/work/chats").json()
    f = tmp_path / "p.png"
    f.write_bytes(_png())
    same.add_file(store, chat["pid"], "图.png", f)
    p = json.loads((store / "same" / "projects" / chat["pid"] / "project.json").read_text("utf-8"))
    assert p["pictures"] or any(x["kind"] == "picture" for x in p["files"])


def test_harness_resume_after_a_mid_run_failure(tmp_path):
    n = {"i": 0}

    def boom():
        n["i"] += 1
        if n["i"] == 1:
            raise ConnectionError("plaza timeout")
        return {"ok": True}

    run = harness.Run("deck", "scenario-resume", root=tmp_path, log=lambda *_: None)
    with pytest.raises(ConnectionError):
        run.step("place", boom, retries=0)
    assert run.steps["place"].status == "failed"
    got = run.step("place", boom, retries=0)
    assert got == {"ok": True} and run.steps["place"].status == "done"
