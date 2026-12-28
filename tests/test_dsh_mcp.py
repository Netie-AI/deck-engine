"""Isolated DSH home smoke: install overlay, discover names, MCP handle. Never the live ~/.dsh."""
import json
from pathlib import Path

from deck_engine import __main__ as cli
from deck_engine.studio import dsh_bridge, dsh_discover
from deck_engine.studio.dsh_plugin import mcp
from deck_engine.studio.dsh_plugin.install import status

OVERLAY = (Path(__file__).parent / "fixtures" / "dsh" / "cordis.patch.yml").read_text(encoding="utf-8")
CREDS = (Path(__file__).parent / "fixtures" / "dsh" / "credentials.yaml").read_text(encoding="utf-8")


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


def test_api_dsh_status_does_not_recurse(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh"))
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as studio
    c = TestClient(studio.create_app(), base_url="http://127.0.0.1:8795")
    r = c.get("/api/dsh/status")
    assert r.status_code == 200
    body = r.json()
    assert body.get("installed") is False
    assert body.get("id") == "mcp-deck-engine"


def test_front_page_has_dsh_model_picker():
    js = (Path(__file__).parents[1] / "deck_engine" / "studio" / "static" / "work.js").read_text(encoding="utf-8")
    assert "/api/dsh" in js and "/api/dsh/use" in js
    assert "DeepSeek Harness" in js


def test_api_dsh_has_key_from_credentials_file(tmp_path, monkeypatch):
    home = tmp_path / "dsh"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    (home / ".credentials.yaml").write_text(CREDS, encoding="utf-8")
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setenv("DSH_HOME", str(home))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    dsh_bridge.attach(app, tmp_path / "store")
    c = TestClient(app, base_url="http://127.0.0.1:8795")
    r = c.get("/api/dsh")
    assert r.status_code == 200, r.text
    ds = next(p for p in r.json()["dsh"]["providers"] if p["id"] == "deepseek")
    assert ds["has_key"] is True
    assert "test-not-a-real-key" not in r.text


def test_api_dsh_use_picks_provider(tmp_path, monkeypatch):
    home = tmp_path / "dsh"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setenv("DSH_HOME", str(home))
    for n in ("DECK_STUDIO_PROVIDER", "DECK_STUDIO_LLM_MODEL", "DEEPSEEK_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    dsh_bridge.attach(app, tmp_path / "store")
    c = TestClient(app, base_url="http://127.0.0.1:8795")
    r = c.post("/api/dsh/use", json={"provider": "deepseek", "model": "deepseek-chat"})
    assert r.status_code == 200, r.text
    assert any(p["id"] == "deepseek" for p in r.json()["providers"])


def test_boot_failure_does_not_stop_studio(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "on")
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "dsh"))
    monkeypatch.setattr(dsh_bridge, "boot", lambda store: (_ for _ in ()).throw(RuntimeError("boom")))
    from fastapi import FastAPI
    app = FastAPI()
    dsh_bridge.attach(app, tmp_path / "store")
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="http://127.0.0.1:8795")
    r = c.get("/api/dsh")
    assert r.status_code == 200
    assert r.json()["dsh"]["found"] is False
