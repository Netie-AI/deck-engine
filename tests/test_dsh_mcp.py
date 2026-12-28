"""Isolated DSH home smoke: install overlay, discover names, MCP handle. Never the live ~/.dsh."""
import json
from pathlib import Path

from deck_engine import __main__ as cli
from deck_engine.studio import dsh_bridge, dsh_discover
from deck_engine.studio.dsh_plugin import mcp
from deck_engine.studio.dsh_plugin.install import status

OVERLAY = (Path(__file__).parent / "fixtures" / "dsh" / "cordis.patch.yml").read_text(encoding="utf-8")


def test_cli_install_to_temp_home(tmp_path, capsys):
    home = tmp_path / "dsh"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    rc = cli.main(["dsh", "install", "--home", str(home)])
    assert rc == 0
    out = capsys.readouterr().out
    rec = json.loads(out.split("Restart")[0])
    assert rec["id"] == "mcp-deck-engine" and Path(rec["overlay"]).is_file()
    assert "deepseek:" in Path(rec["overlay"]).read_text(encoding="utf-8")
    rc = cli.main(["dsh", "status", "--home", str(home)])
    assert rc == 0
    st = json.loads(capsys.readouterr().out)
    assert st["installed"] is True
    rc = cli.main(["dsh", "uninstall", "--home", str(home)])
    assert rc == 0
    assert status(home)["installed"] is False


def test_discovery_from_isolated_home(tmp_path):
    home = tmp_path / "dsh"
    prof = home / "profiles" / "desktop"
    prof.mkdir(parents=True)
    (prof / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    snap = dsh_discover.snapshot(home=home, load_keys=False)
    names = {p["id"] for p in snap["providers"]}
    assert "deepseek" in names and "qwen" in names
    assert all(isinstance(p["has_key"], bool) for p in snap["providers"])
    pub = dsh_discover.public(snap)
    assert "DEEPSEEK_API_KEY" not in str(pub)


def test_bridge_boot_skips_keys_when_env_off(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh"))
    rec = dsh_bridge.boot(tmp_path / "store")
    assert rec["dsh"]["found"] is False
    assert rec["skills"]["n"] == 0


def test_mcp_catalog_names_packs():
    body = json.loads(mcp.call_tool("deck_catalog", {})["content"][0]["text"])
    names = [p["name"] if isinstance(p, dict) else p for p in body["packs"]]
    assert "hw-report" in names
