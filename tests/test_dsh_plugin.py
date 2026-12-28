"""Reversible DSH MCP overlay + skill. Isolated temp home only."""
import json
from pathlib import Path

from deck_engine.studio.dsh_plugin import mcp
from deck_engine.studio.dsh_plugin.install import BEGIN, PLUGIN_ID, install, status, uninstall

FIXTURE = Path(__file__).parent / "fixtures" / "dsh" / "cordis.patch.yml"
EV = {"title": "Fictional review", "lang": "en",
      "sections": [{"title": "Load is 72 percent", "body": "Example data, not real.",
                    "kpis": [{"label": "Load", "value": "72", "unit": "%"}]}]}


def test_install_uninstall_leaves_other_overlay(tmp_path):
    home = tmp_path / "dsh"
    overlay = home / "profiles" / "desktop" / "cordis.patch.yml"
    overlay.parent.mkdir(parents=True)
    overlay.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    rec = install(home, root=tmp_path / "repo")
    text = Path(rec["overlay"]).read_text(encoding="utf-8")
    assert BEGIN in text and PLUGIN_ID in text and "serverName: deck-engine" in text
    assert "deepseek:" in text and "agent-default-model" in text
    assert (home / "skills" / "deck-engine" / "SKILL.md").is_file()
    assert status(home)["installed"] is True
    gone = uninstall(home)
    assert gone["overlay_removed"] and gone["skill_removed"]
    after = overlay.read_text(encoding="utf-8")
    assert BEGIN not in after and "deepseek:" in after
    assert not (home / "skills" / "deck-engine").exists()


def test_install_is_idempotent(tmp_path):
    home = tmp_path / "dsh"
    install(home)
    install(home)
    text = (home / "profiles" / "desktop" / "cordis.patch.yml").read_text(encoding="utf-8")
    assert text.count(BEGIN) == 1


def test_mcp_initialize_and_tools():
    init = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["protocolVersion"] == mcp.PROTOCOL
    listed = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {"deck_catalog", "deck_check", "deck_compose", "studio_status", "dropconvert_status"} <= names


def test_mcp_check_and_compose():
    bad = mcp.call_tool("deck_check", {"spec": {"kind": "deck"}})
    body = json.loads(bad["content"][0]["text"])
    assert body["ok"] is False and body["errors"]
    spec = {"kind": "deck", "title": "Fictional", "slides": [
        {"layout": "cover", "title": "Fictional load 72 percent", "blocks": []}]}
    ok = mcp.call_tool("deck_check", {"spec": spec})
    body = json.loads(ok["content"][0]["text"])
    assert body["ok"] is True
    composed = mcp.call_tool("deck_compose", {"evidence": EV})
    body = json.loads(composed["content"][0]["text"])
    assert body["ok"] is True and body["spec"]["slides"]


def test_mcp_dropconvert_status_when_down():
    body = json.loads(mcp.call_tool("dropconvert_status", {})["content"][0]["text"])
    assert "up" in body and "url" in body


def test_mcp_stdio_roundtrip():
    import io
    req = {"jsonrpc": "2.0", "id": 9, "method": "ping"}
    raw = json.dumps(req).encode("utf-8")
    stdin = io.BytesIO(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    stdout = io.BytesIO()
    mcp.serve(stdin, stdout)
    out = stdout.getvalue()
    assert b"Content-Length:" in out and b'"id": 9' in out
