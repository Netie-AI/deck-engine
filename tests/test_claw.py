"""The Claw tab reads a local app and drops channel secrets. No live Claw, no network."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from fastapi.testclient import TestClient

from deck_engine.studio import claw


def _serve(routes):
    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, obj):
            raw = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._send(*routes["GET"](self.path))

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            routes["seen"].append({"path": self.path, "body": body})
            self._send(*routes["POST"](self.path, body))

    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_another_address_is_refused_and_files_on_disk_still_show(tmp_path, monkeypatch):
    monkeypatch.setenv("GDECLAW_HOME", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
    monkeypatch.setenv("GDECLAW_URL", "https://evil.example/v1")
    skill = tmp_path / "workspaces" / "default" / "skills" / "minutes"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Meeting notes\nbody", encoding="utf-8")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "reviewer.md").write_text("# Reviewer\n", encoding="utf-8")
    (tmp_path / "workspaces" / "default" / "memory").mkdir()
    (tmp_path / "workspaces" / "default" / "memory" / "2026-12-08.md").write_text("note", encoding="utf-8")
    (tmp_path / "workspaces" / "default" / "agent.json").write_text(
        json.dumps({"active_model": {"model": "qwen3.8-27b", "provider_id": "ascend"},
                    "channels": {"welink": {"enabled": True, "sk": "SECRET-SK", "ak": "SECRET-AK"},
                                 "whatsapp": {"enabled": False}},
                    "mcp": {"clients": {"search": {"name": "search", "enabled": False,
                                                   "headers": {"Authorization": "SECRET-HDR"},
                                                   "description": "web"}}}}), encoding="utf-8")
    snap = claw.snapshot()
    raw = json.dumps(snap)
    assert snap["reachable"] is False and "refused" in snap["error"]
    assert "SECRET-SK" not in raw and "SECRET-AK" not in raw and "SECRET-HDR" not in raw and "evil.example" not in raw
    assert snap["skills"][0]["name"] == "minutes"
    assert snap["channels"] == [{"name": "welink", "enabled": True}, {"name": "whatsapp", "enabled": False}]
    assert snap["model"] == "qwen3.8-27b"
    assert snap["mcp"] == [{"name": "search", "about": "web", "enabled": False}]
    assert snap["memory"]["daily_count"] == 1
    assert snap["agents"][0]["name"] == "reviewer"
    assert "SECRET" not in (tmp_path / "store" / "claw-keep.json").read_text(encoding="utf-8")


def test_live_read_keeps_names_and_drops_secrets_and_ask_returns_text(tmp_path, monkeypatch):
    seen = []

    def on_get(path):
        if path == "/api/health":
            return 200, {"status": "ok"}
        if path == "/api/version":
            return 200, {"version": "1.2.3", "shutdown_token": "SECRET-TOKEN"}
        if path == "/api/skills":
            return 200, [{"name": "meeting-notes", "description": "writes the note"}]
        if path == "/api/config/channels":
            return 200, {"welink": {"enabled": True, "sk": "SECRET-SK"}}
        if path == "/api/gdeclaw/sub-agents":
            return 200, {"items": [{"name": "reviewer", "description": "checks the draft", "enabled": True}], "total": 1}
        if path == "/api/mcp":
            return 200, [{"name": "search", "description": "web", "enabled": True, "api_key": "SECRET-MCP"}]
        if path == "/api/gdeclaw/memory/overview":
            return 200, {"daily_count": 3, "preference_count": 0, "process_count": 1, "common_count": 0, "total_count": 4}
        return 404, {"error": "no"}

    def on_post(path, body):
        return 200, {"output": [{"role": "assistant", "content": [{"type": "text", "text": "Draft is ready."}]}]}

    srv = _serve({"GET": on_get, "POST": on_post, "seen": seen})
    try:
        monkeypatch.setenv("GDECLAW_URL", f"http://127.0.0.1:{srv.server_port}")
        monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
        monkeypatch.setenv("GDECLAW_HOME", str(monkeypatch))  # not a directory; disk fallback stays empty
        snap = claw.snapshot()
        reply = claw.ask("write the note")
    finally:
        srv.shutdown()
    raw = json.dumps(snap) + json.dumps(reply)
    assert snap["reachable"] is True and snap["version"] == "1.2.3"
    assert snap["skills"][0]["name"] == "meeting-notes"
    assert snap["channels"] == [{"name": "welink", "enabled": True}]
    assert snap["agents"][0]["name"] == "reviewer"
    assert snap["mcp"][0]["name"] == "search"
    assert snap["memory"]["daily_count"] == 3
    assert reply["text"] == "Draft is ready."
    assert "SECRET" not in raw
    assert seen[0]["path"] == "/api/console/chat"
    assert seen[0]["body"]["input"][0]["content"][0]["text"] == "write the note"


def test_studio_page_lists_claw_and_refuses_a_blank_ask(monkeypatch, tmp_path, policy):
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("GDECLAW_HOME", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
    monkeypatch.setenv("GDECLAW_URL", "http://127.0.0.1:9")
    from deck_engine.studio.app import create_app
    c = TestClient(create_app())
    page = c.get("/claw/")
    assert page.status_code == 200 and "Start here" in page.text and "Kept here" in page.text
    assert 'href="/claw/"' in c.get("/").text
    bad = c.post("/api/claw/ask", json={"text": "  "})
    assert bad.status_code == 422 and "write what you want" in bad.text and "SECRET" not in bad.text
    kept = c.put("/api/claw/keep", json={"note": "sk=SECRET-NOTE stay"})
    assert kept.status_code == 200 and "SECRET-NOTE" not in kept.text and "stay" in kept.json()["note"]


def test_a_locked_console_is_answered_by_the_studio(tmp_path, monkeypatch):
    def on_get(path):
        if path == "/api/health":
            return 200, {"status": "ok"}
        if path == "/api/skills":
            return 200, [{"name": "meeting-notes", "description": "notes"}]
        if path == "/api/config/channels":
            return 200, {"welink": {"enabled": False}}
        return 200, []

    def on_post(path, body):
        return 401, {"detail": "GDE_BACKEND_AUTH_REQUIRED"}

    srv = _serve({"GET": on_get, "POST": on_post, "seen": []})
    try:
        monkeypatch.setenv("GDECLAW_URL", f"http://127.0.0.1:{srv.server_port}")
        monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
        monkeypatch.setenv("GDECLAW_HOME", str(srv))
        from deck_engine.studio import model
        monkeypatch.setattr(model, "available", lambda: True)
        monkeypatch.setattr(model, "ask", lambda *a, **k: ("Turn WeLink on in the Claw window, then send one sample note.", {}))
        reply = claw.ask("how do I start WeLink")
    finally:
        srv.shutdown()
    assert reply["by"] == "studio" and "WeLink" in reply["text"]


def test_start_launches_only_the_named_program(tmp_path, monkeypatch):
    exe = tmp_path / "gdeclaw.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("GDECLAW_EXE", str(exe))
    monkeypatch.setenv("GDECLAW_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("GDECLAW_HOME", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
    launched = []
    monkeypatch.setattr(claw.subprocess, "Popen", lambda cmd, **k: launched.append(cmd))
    assert claw.start() == {"started": True, "already": False}
    assert launched == [[str(exe)]]
    other = tmp_path / "other.exe"
    other.write_bytes(b"MZ")
    monkeypatch.setenv("GDECLAW_EXE", str(other))
    try:
        claw.start()
        raised = False
    except claw.ClawError:
        raised = True
    assert raised and launched == [[str(exe)]]


def test_a_field_claw_drops_on_update_stays_in_the_studio_copy(tmp_path, monkeypatch):
    home = tmp_path / "claw"
    monkeypatch.setenv("GDECLAW_HOME", str(home))
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path / "store"))
    monkeypatch.setenv("GDECLAW_URL", "http://127.0.0.1:9")
    ws = home / "workspaces" / "default"
    skill = ws / "skills" / "minutes"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Meeting notes\n", encoding="utf-8")
    (ws / "agent.json").write_text(json.dumps({
        "name": "Default",
        "language": "zh",
        "thinking_level": "high",
        "approval_level": "AUTO",
        "active_model": {"model": "qwen3.8-27b", "provider_id": "ascend", "api_key": "SECRET-KEY"},
        "tone": "plain words",
        "system_prompt_files": ["AGENTS.md", "SOUL.md"],
        "channels": {"welink": {"enabled": True, "sk": "SECRET-SK"}},
    }), encoding="utf-8")
    first = claw.snapshot()
    assert first["profile"]["language"] == "zh"
    assert first["profile"]["model"] == "qwen3.8-27b"
    assert first["profile"]["prompts"] == ["AGENTS.md", "SOUL.md"]
    assert any(e["name"] == "tone" and e["value"] == "plain words" and not e.get("kept") for e in first["profile"]["extras"])
    raw = (tmp_path / "store" / "claw-keep.json").read_text(encoding="utf-8")
    assert "SECRET" not in raw and "api_key" not in raw
    # The update rewrites agent.json and drops the extra field, the language, and the skill.
    (ws / "agent.json").write_text(json.dumps({
        "name": "Default",
        "channels": {"welink": {"enabled": True, "sk": "SECRET-SK"}},
    }), encoding="utf-8")
    for child in skill.iterdir():
        child.unlink()
    skill.rmdir()
    second = claw.snapshot()
    blob = json.dumps(second)
    assert "SECRET" not in blob
    tone = next(e for e in second["profile"]["extras"] if e["name"] == "tone")
    assert tone["value"] == "plain words" and tone["kept"] is True
    assert second["profile"]["language"] == "zh" and "language" in second["profile"]["from_keep"]
    assert second["profile"]["model"] == "qwen3.8-27b" and "model" in second["profile"]["from_keep"]
    assert "prompts" in second["profile"]["from_keep"]
    assert any(s["name"] == "minutes" and s.get("kept") for s in second["skills"])
    saved = claw.save_note("sk=SECRET-NOTE keep the tone")
    assert "SECRET-NOTE" not in saved["note"] and "keep the tone" in saved["note"]
    assert "SECRET" not in (tmp_path / "store" / "claw-keep.json").read_text(encoding="utf-8")
    third = claw.snapshot()
    assert "keep the tone" in third["note"] and "SECRET" not in json.dumps(third)
