"""Workspace file and image tools stay inside one folder. No shell."""
from pathlib import Path

from PIL import Image

from deck_engine.studio import agent_tools
from deck_engine.studio.agent_kit import Kit


def test_read_write_grep_glob(tmp_path):
    (tmp_path / "notes.md").write_text("fictional load 42 percent\n", encoding="utf-8")
    ws = agent_tools.Workspace(tmp_path, write=True)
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


def test_workspace_default_is_readonly(tmp_path):
    ws = agent_tools.Workspace(tmp_path)
    assert "write_file" not in {t["name"] for t in ws.tools()}
    text, err = ws.run("write_file", {"path": "x.md", "text": "no"})
    assert err
    kit = Kit(workspace=tmp_path)
    assert "write_file" not in {t["name"] for t in kit.tools()}


def test_workspace_notes_and_ask_not_a_tool_loop(tmp_path, monkeypatch):
    from deck_engine.studio.cases import ai
    from deck_engine.studio.work import desk
    (tmp_path / "note.txt").write_text("fictional", encoding="utf-8")
    notes = desk._workspace_notes(tmp_path)
    assert "note.txt" in notes
    monkeypatch.setattr(ai, "ready", lambda: (True, ""))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask",
                        lambda system, prompt, n, need: {"answer": "none", "src": []})
    got = desk._ask([])("sys", "user", "answer")
    assert got["answer"] == "none"
