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
    assert (dest / "harness.py").is_file()
    assert "press Deck" in (dest / "skills" / "deck-studio" / "SKILL.md").read_text(encoding="utf-8")
    recorded = json.loads((dest / "engine.json").read_text(encoding="utf-8"))["root"]
    assert (plugin.Path(recorded) / "studio.cmd").is_file()


def _claw_pack(tmp_path):
    from deck_engine.studio.gdeclaw_plugin import export
    skills = tmp_path / "kb-skills"
    for name in ("biz-talk", "huawei-email-table", "Bad Name"):
        (skills / name).mkdir(parents=True)
        (skills / name / "SKILL.md").write_text(f"---\nname: {name}\n---\nbody", encoding="utf-8")
    out = tmp_path / "claw"
    rep = export.export(out, skills)
    return out, rep


def test_export_lays_out_the_claw_folder(tmp_path):
    out, rep = _claw_pack(tmp_path)
    assert rep["skills"] == ["deck-studio", "media-studio", "biz-talk", "huawei-email-table"]   # a bad folder name is skipped
    man = json.loads((out / "plugin" / "deck-studio" / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert man["meta"]["skills"] == rep["skills"]
    for name in rep["skills"]:
        assert (out / "skills" / name / "SKILL.md").is_file()
        assert (out / "plugin" / "deck-studio" / "skills" / name / "SKILL.md").is_file()
    assert (out / "styles" / "hw-report.json").is_file() and (out / "styles" / "house.json").is_file()
    cmd = (out / "install-claw.cmd").read_bytes()
    assert cmd.isascii() and b"\r\n" in cmd and b"DECK_STUDIO_KB_TOKEN=%KEY%" in cmd
    assert "kbk_" in (out / "README-zh.md").read_text(encoding="utf-8")


def test_install_from_the_pack_links_kb_and_netiedeck(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(plugin, "hook_console", lambda: [])
    out, rep = _claw_pack(tmp_path)
    exe = tmp_path / "NetieDeck.exe"
    exe.write_bytes(b"MZ")
    env = tmp_path / "studio.env"
    env.write_text("ASCEND_API_KEY=keep-me\nDECK_STUDIO_KB_URL=https://old\n", encoding="utf-8")
    dest = plugin.install(home=tmp_path / "home", pack=out, exe=exe, kb_url="https://kb.netie.ai/",
                          kb_key="kbk_secret-key", env_file=env)
    man = json.loads((dest / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert man["meta"]["skills"] == rep["skills"]
    assert (dest / "skills" / "huawei-email-table" / "SKILL.md").is_file() and (dest / "styles" / "hw-report.json").is_file()
    assert json.loads((dest / "engine.json").read_text(encoding="utf-8"))["exe"] == str(exe)
    lines = env.read_text(encoding="utf-8").splitlines()
    assert "ASCEND_API_KEY=keep-me" in lines and "DECK_STUDIO_KB_URL=https://kb.netie.ai" in lines
    assert "DECK_STUDIO_KB_TOKEN=kbk_secret-key" in lines and "DECK_STUDIO_KB_URL=https://old" not in lines


def test_netiedeck_exe_starts_when_there_is_no_checkout(monkeypatch, tmp_path):
    exe = tmp_path / "NetieDeck.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(plugin, "port_open", lambda: False)
    monkeypatch.setattr(plugin, "engine_root", lambda: tmp_path / "no-checkout")
    monkeypatch.setattr(plugin, "engine_exe", lambda: exe)
    launched = []
    monkeypatch.setattr(plugin.subprocess, "Popen", lambda cmd, **k: launched.append(cmd))
    out = plugin.ensure_studio()
    assert out["started"] and out["via"] == "NetieDeck.exe"
    assert launched == [[str(exe), "--port", "8795", "--no-browser"]]
    monkeypatch.setattr(plugin, "engine_exe", lambda: tmp_path / "other.exe")   # only DeckStudio.exe or an old NetieDeck.exe is ever run
    launched.clear()
    assert plugin.ensure_studio()["started"] is False and launched == []
    ds = tmp_path / "DeckStudio.exe"
    ds.write_bytes(b"MZ")
    monkeypatch.setattr(plugin, "engine_exe", lambda: ds)
    out = plugin.ensure_studio()
    assert out["started"] and out["via"] == "DeckStudio.exe"


def test_main_never_prints_the_key(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(plugin, "hook_console", lambda: [])
    monkeypatch.setattr(plugin.Path, "home", lambda: tmp_path)
    plugin.main(["--kb-url", "https://kb.netie.ai", "--kb-key", "kbk_do-not-print"])
    text = capsys.readouterr().out
    assert "kbk_do-not-print" not in text and "Huawei-KB link: set" in text
