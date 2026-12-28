"""Workspace file and image tools stay inside one folder. No shell."""
from pathlib import Path

from PIL import Image

from deck_engine.studio import agent_tools
from deck_engine.studio.agent_kit import Kit


def test_read_write_grep_glob(tmp_path):
    (tmp_path / "notes.md").write_text("fictional load 42 percent\n", encoding="utf-8")
    ws = agent_tools.Workspace(tmp_path)
    text, err = ws.run("read_file", {"path": "notes.md"})
    assert not err and "42" in text
    text, err = ws.run("write_file", {"path": "out/a.json", "text": '{"n": 1}'})
    assert not err and (tmp_path / "out" / "a.json").is_file()
    text, err = ws.run("grep_search", {"query": "42", "glob": "*.md"})
    assert not err and "notes.md:1:" in text
    text, err = ws.run("glob_search", {"pattern": "*.md"})
    assert not err and "notes.md" in text


def test_jail_refuses_escape(tmp_path):
    ws = agent_tools.Workspace(tmp_path)
    for path in ("../secret.md", "C:/Windows/notepad.exe", "/etc/passwd", ".env"):
        text, err = ws.run("read_file", {"path": path})
        assert err, path


def test_view_image(tmp_path):
    p = tmp_path / "mark.png"
    Image.new("RGB", (64, 32), "white").save(p)
    ws = agent_tools.Workspace(tmp_path)
    text, err = ws.run("view_image", {"path": "mark.png"})
    assert not err and "64x32" in text


def test_kit_files_only_when_workspace(tmp_path):
    kit = Kit()
    assert "read_file" not in {t["name"] for t in kit.tools()}
    kit = Kit(workspace=tmp_path)
    (tmp_path / "a.md").write_text("hello", encoding="utf-8")
    text, err = kit.run("read_file", {"path": "a.md"})
    assert not err and text == "hello"
    assert Path(tmp_path / "a.md").is_file()


def test_work_ask_passes_workspace_tools(tmp_path, monkeypatch):
    from deck_engine.studio.cases import ai
    from deck_engine.studio.work import desk
    called = {}
    monkeypatch.setattr(ai, "ready", lambda: (True, ""))
    def fake_ask(system, prompt, tools=None, run_tool=None, **k):
        called["names"] = [t["name"] for t in (tools or [])]
        return '{"answer": "none", "src": []}', {}
    monkeypatch.setattr("deck_engine.studio.model.ask", fake_ask)
    (tmp_path / "note.txt").write_text("fictional", encoding="utf-8")
    got = desk._ask([], tmp_path)("sys", "user", "answer")
    assert "read_file" in called["names"]
    assert got["answer"] == "none"
