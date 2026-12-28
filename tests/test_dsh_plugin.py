"""Reversible DSH MCP overlay + skill. Isolated temp home only."""
import io
import json
from pathlib import Path

from deck_engine.studio.dsh_plugin import mcp
from deck_engine.studio.dsh_plugin.install import BEGIN, PLUGIN_ID, bundled, install, status, uninstall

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
    assert "- insert:" in text
    assert "deepseek:" in text and "agent-default-model" in text
    assert rec["backup"] and Path(rec["backup"]).is_file()
    assert (home / "skills" / "deck-engine" / "SKILL.md").is_file()
    assert status(home)["installed"] is True and status(home)["insert"] is True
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
    assert text.count(BEGIN) == 1 and text.count("insert:") == 1


def test_empty_overlay_array_becomes_insert(tmp_path):
    home = tmp_path / "dsh"
    overlay = home / "profiles" / "desktop" / "cordis.patch.yml"
    overlay.parent.mkdir(parents=True)
    overlay.write_text("[]\n", encoding="utf-8")
    install(home, root=tmp_path / "repo")
    text = overlay.read_text(encoding="utf-8")
    assert not text.lstrip().startswith("[]")
    assert "- insert:" in text and PLUGIN_ID in text
    assert (overlay.with_name("cordis.patch.yml.bak")).is_file()


def test_uninstall_only_marked_skill(tmp_path):
    home = tmp_path / "dsh"
    skill = home / "skills" / "deck-engine"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# someone else's skill\n", encoding="utf-8")
    gone = uninstall(home)
    assert gone["skill_removed"] is False
    assert (skill / "SKILL.md").is_file()


def test_bundled_data_files():
    got = bundled()
    assert got["skill"] and got["cmd"]


def test_mcp_initialize_and_tools():
    init = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["protocolVersion"] == mcp.PROTOCOL
    listed = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {"deck_catalog", "deck_check", "deck_compose", "deck_build", "deck_edit",
            "studio_status", "dropconvert_status"} <= names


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


def test_mcp_build_returns_path(tmp_path, monkeypatch):
    def fake_render(spec, dest):
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / "deck.pptx"
        p.write_bytes(b"PK\x03\x04")
        return p
    monkeypatch.setattr(mcp, "_render_pptx", fake_render)
    body = json.loads(mcp.call_tool("deck_build", {
        "request": "Fictional warehouse load is 72 percent. Example data, not real.",
        "files": [{"name": "load.txt", "text": "site,load\nA,72\nB,40\n"}],
        "out": str(tmp_path), "lang": "en", "pack": "consult",
    })["content"][0]["text"])
    assert body["ok"] is True
    assert Path(body["path"]).is_file()
    assert Path(body["spec"]).is_file()


def test_mcp_dropconvert_status_when_down():
    body = json.loads(mcp.call_tool("dropconvert_status", {})["content"][0]["text"])
    assert "up" in body and "url" in body


def test_mcp_stdio_ndjson_roundtrip():
    req = {"jsonrpc": "2.0", "id": 9, "method": "ping"}
    stdin = io.BytesIO((json.dumps(req) + "\n").encode("utf-8"))
    stdout = io.BytesIO()
    mcp.serve(stdin, stdout)
    out = stdout.getvalue()
    assert b"Content-Length:" not in out
    assert b'"id": 9' in out
    assert out.endswith(b"\n")
    line = json.loads(out.decode("utf-8").strip().splitlines()[0])
    assert line["id"] == 9 and "result" in line
