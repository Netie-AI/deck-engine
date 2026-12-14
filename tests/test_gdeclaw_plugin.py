"""Deck Studio inside GDE Claw: local pane only. No live Claw, no network."""
from __future__ import annotations

import json

from deck_engine.studio.gdeclaw_plugin import plugin


def test_the_pane_script_is_inserted_once(tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<html><body><div id=\"app\"></div></body></html>", encoding="utf-8")
    assert plugin.patch_index(page) is True
    assert plugin.patch_index(page) is False
    text = page.read_text(encoding="utf-8")
    assert text.count(plugin.MARKER) == 1
    assert text.index("/api/deck-studio/inject.js") < text.index("</body>")


def test_an_open_port_is_left_alone(monkeypatch):
    monkeypatch.setattr(plugin, "port_open", lambda: True)
    monkeypatch.setattr(plugin.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("launched")))
    assert plugin.ensure_studio() == {"up": True, "started": False, "url": "http://127.0.0.1:8795/"}


def test_a_missing_studio_is_not_launched(monkeypatch, tmp_path):
    monkeypatch.setattr(plugin, "port_open", lambda: False)
    monkeypatch.setattr(plugin, "engine_root", lambda: tmp_path)
    monkeypatch.setattr(plugin.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("launched")))
    out = plugin.ensure_studio()
    assert out["started"] is False and out["up"] is False
    assert out["url"] == "http://127.0.0.1:8795/"


def test_ensure_starts_only_the_local_studio_command(monkeypatch, tmp_path):
    root = tmp_path / "deck"
    py = root / ".venv" / "Scripts" / "python.exe"
    py.parent.mkdir(parents=True)
    py.write_bytes(b"")
    monkeypatch.setattr(plugin, "port_open", lambda: False)
    monkeypatch.setattr(plugin, "engine_root", lambda: root)
    launched = []
    monkeypatch.setattr(plugin.subprocess, "Popen", lambda cmd, **k: launched.append((cmd, k)))
    out = plugin.ensure_studio()
    assert out["started"] is True and out["url"].startswith("http://127.0.0.1:")
    assert launched == [([str(py), "-m", "deck_engine", "studio", "--port", "8795"],
                         {"cwd": str(root), "close_fds": True})]


def test_install_copies_the_plugin_and_records_this_repo(monkeypatch, tmp_path):
    monkeypatch.setattr(plugin, "hook_console", lambda: [])
    dest = plugin.install(home=tmp_path)
    manifest = json.loads((dest / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "deck-studio" and manifest["type"] == "business_extension"
    assert (dest / "plugin.py").is_file() and (dest / "inject.js").is_file()
    assert "press Deck" in (dest / "skills" / "deck-studio" / "SKILL.md").read_text(encoding="utf-8")
    recorded = json.loads((dest / "engine.json").read_text(encoding="utf-8"))["root"]
    assert (plugin.Path(recorded) / "studio.cmd").is_file()
