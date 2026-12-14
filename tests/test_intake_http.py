"""Intake over HTTP (intake/router.py) and through a fake Ascend Model Plaza on 127.0.0.1.

Fictional data only. The router is mounted on a bare FastAPI app here; the studio mounts it for real.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_intake_helpers import docx, env, fake_tier1, png  # noqa: F401

from intake import pipeline, router, store


def _client():
    app = FastAPI()
    app.include_router(router.router)
    return TestClient(app)


def test_multipart_upload_catalog_confirm_report_and_delete(env, tmp_path):
    c = _client()
    f = docx(tmp_path / "周报 W49.docx", "周报 (fictional)", ["本周 下周计划 进展. Call +65 9123 4567."])
    g = tmp_path / "misc.txt"
    g.write_text("plain words", encoding="utf-8")
    r = c.post("/api/intake/files", data={"uploader": "u1", "project": "PX01"},
               files=[("file", (f.name, f.read_bytes())), ("file", (g.name, g.read_bytes()))])
    assert r.status_code == 200, r.text
    recs = r.json()["records"]
    assert [x["artifact"] for x in recs] == ["weekly_report", "other"]
    assert all(x["uploader"] == "u1" and x["project"] == "PX01" and x["path"] is None for x in recs)
    assert recs[0]["masked"] == {"phone": 1} and recs[1]["status"] == "ask"
    assert not [p for p in env.rglob("*") if p.suffix in (".docx", ".txt")]   # nothing of the upload kept on disk

    r = c.get("/api/intake/catalog", params={"status": "ask"})
    assert r.json()["count"] == 1
    r = c.post("/api/intake/confirm", json={"id": recs[1]["id"], "artifact": "work_log", "who": "u1"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert c.post("/api/intake/confirm", json={"id": "0" * 16, "artifact": "boq"}).status_code == 404
    assert c.post("/api/intake/confirm", json={"id": recs[0]["id"], "artifact": "spaceship"}).status_code == 422
    assert c.post("/api/intake/confirm", json={"id": "not-an-id"}).status_code == 422

    boss = c.get("/api/intake/report", params={"kind": "boss", "lang": "en"}).json()
    assert len(boss["text"].splitlines()) == 3 and boss["numbers"]["files"] == 2
    team = c.get("/api/intake/report", params={"kind": "team"}).json()["text"]
    assert "u1" in team
    mine = c.get("/api/intake/report", params={"kind": "mine"}, headers={"X-Intake-Uploader": "u1"}).json()
    assert mine["count"] == 2
    assert c.get("/api/intake/report", params={"kind": "mine"}).status_code == 422
    assert c.get("/api/intake/report", params={"kind": "nope"}).status_code == 422

    r = c.delete("/api/intake/mine", params={"uploader": "u1"})
    assert r.json() == {"uploader": "u1", "deleted": 2}
    assert c.get("/api/intake/catalog").json()["count"] == 0


def test_raw_body_upload_and_bad_requests(env, monkeypatch):
    c = _client()
    monkeypatch.setenv("INTAKE_UPLOADER", "u5")
    r = c.post("/api/intake/files", params={"filename": "Minutes 1201.txt"},
               content="会议纪要 attendees agenda action items 参会 议题".encode())
    rec = r.json()["records"][0]
    assert rec["doc_type"] == "meeting_minutes" and rec["uploader"] == "u5"
    assert c.post("/api/intake/files", content=b"x").status_code == 422
    r = c.post("/api/intake/files", content=b"--b--\r\n", headers={"content-type": "multipart/form-data; boundary=b"})
    assert r.status_code == 422


def test_multipart_parser_reads_unicode_names_and_fields():
    body = ("--XyZ\r\nContent-Disposition: form-data; name=\"uploader\"\r\n\r\nu3\r\n"
            "--XyZ\r\nContent-Disposition: form-data; name=\"file\"; filename*=UTF-8''%E5%B7%A5%E5%8B%98.txt\r\n"
            "Content-Type: text/plain\r\n\r\nhello\r\n--XyZ--\r\n").encode()
    files, fields = router.parse_multipart("multipart/form-data; boundary=XyZ", body)
    assert files == [("工勘.txt", b"hello")] and fields == {"uploader": "u3"}


# ---------------------------------------------------------------- a fake Ascend Model Plaza

def _plaza(seen):
    class Plaza(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append({"path": self.path, "body": body})
            if body["model"] == "qwen3.8-27b":         # the vision model: tier 2
                text = "Sync with Alice (fictional) about the rack plan\nCall +65 8765 4321\nTotal RM 3,200.00"
            else:
                text = json.dumps({"doc_type": "meeting_minutes", "confidence": 0.85, "reason": "minutes"})
            raw = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}],
                              "usage": {"prompt_tokens": 3, "completion_tokens": 5}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    srv = HTTPServer(("127.0.0.1", 0), Plaza)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_weak_scan_goes_to_the_plaza_masked_and_classified(env, monkeypatch, tmp_path):
    seen = []
    srv = _plaza(seen)
    try:
        monkeypatch.setenv("ASCEND_API_KEY", "test-not-a-real-key")
        from deck_engine.studio import provider          # the fake plaza stands at the plaza's own address
        monkeypatch.setitem(provider.DIRECT["ascend"], "base", f"http://127.0.0.1:{srv.server_port}/v1")
        fake_tier1(monkeypatch, [("m33t1ng n0tes ??", 0.22)])
        f = tmp_path / "IMG_2041.png"
        f.write_bytes(png("x"))
        rec = pipeline.add(f, uploader="u1")
    finally:
        srv.shutdown()
    vision = [s for s in seen if s["body"]["model"] == "qwen3.8-27b"]
    text_calls = [s for s in seen if s["body"]["model"] != "qwen3.8-27b"]
    assert len(vision) == 1 and len(text_calls) == 1
    part = vision[0]["body"]["messages"][-1]["content"][1]
    assert part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/jpeg;base64,")
    sent = json.dumps(text_calls[0]["body"], ensure_ascii=False)
    assert "8765 4321" not in sent and "[phone]" in sent and "meeting_minutes" in sent   # masked, closed list
    assert rec["ocr"]["tiers"] == [0, 1, 2, 3] and rec["ocr"]["low_conf_pages"] == [1]
    assert rec["doc_type"] == "meeting_minutes" and rec["method"] == "model" and rec["status"] == "filed"
    assert {"kind": "amount", "value": "RM 3,200.00"}.items() <= rec["ocr"]["unchecked"][0].items()
    stored = (env / rec["text"]).read_text(encoding="utf-8")
    assert "8765 4321" not in stored and "OCR tier 2, vision model" in stored
    assert "test-not-a-real-key" not in json.dumps(store.log_lines()) + json.dumps(rec)


def test_the_studio_refuses_other_hosts_and_cross_site_writes(env, tmp_path, monkeypatch, policy):
    """The studio binds 127.0.0.1, but a web page in the user's browser can still reach it: by DNS rebinding
    (Host is the attacker's name) or by a plain cross-site form POST (Origin is the attacker's). Neither may
    read the catalog or file anything; the studio's own page (same origin) still can."""
    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path / "st")
    c = TestClient(studio.create_app())
    form = {"files": [("file", ("notes.txt", b"plain words"))], "data": {"uploader": "u1"}}
    assert c.get("/api/intake/catalog", headers={"Host": "rebind.example:8795"}).status_code == 403
    assert c.post("/api/intake/files", headers={"Origin": "http://evil.example"}, **form).status_code == 403
    assert c.post("/api/intake/files", headers={"Origin": "null"}, **form).status_code == 403
    assert c.get("/api/intake/catalog").json()["count"] == 0
    ok = c.post("/api/intake/files", headers={"Host": "127.0.0.1:8795", "Origin": "http://127.0.0.1:8795"}, **form)
    assert ok.status_code == 200 and c.get("/api/intake/catalog", headers={"Host": "localhost:8795"}).json()["count"] == 1
