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
            "deck_create", "deck_add_page", "deck_many",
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


def test_mcp_build_fails_without_model(tmp_path, monkeypatch):
    monkeypatch.setattr("deck_engine.studio.model.available", lambda: False)
    body = json.loads(mcp.call_tool("deck_build", {
        "request": "Fictional bakery quarterly review deck",
        "files": [{"name": "sales.csv", "text": "month,sales\nJan,120\n"}],
        "out": str(tmp_path),
    })["content"][0]["text"])
    assert body["ok"] is False
    assert body.get("errors")


def test_mcp_build_and_edit_with_fake_model(tmp_path, monkeypatch):
    from deck_engine.studio.work import desk
    spec = {"kind": "deck", "title": "Fictional load 72 percent", "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": "Fictional load is 72 percent", "blocks": []}]}
    called = {"write": 0}

    def fake_write(*a, **k):
        called["write"] += 1
        return {"spec": spec, "pages": [{"title": "Fictional load is 72 percent", "blocks": [], "k": 0, "facts": []}],
                "plan": {"title": "Fictional", "pages": []}, "report": {"fails": 0}, "boxes": {}, "first": 0}

    def fake_deck(store, pid, r, how, meta, request, record, t0, log, render, only=None):
        rd = desk._new_run(store, pid)
        (rd / "out.pptx").write_bytes(b"PK\x03\x04")
        (rd / "spec.json").write_text(json.dumps(r["spec"]), encoding="utf-8")
        return desk._keep(store, pid, "pptx", r.get("report") or {"fails": 0}, meta, request, record, t0, 1, rd)

    monkeypatch.setattr("deck_engine.studio.model.available", lambda: True)
    monkeypatch.setattr("deck_engine.studio.cases.ai.ready", lambda: (True, ""))
    monkeypatch.setattr(desk.pagewise, "write", fake_write)
    monkeypatch.setattr(desk, "_deck", fake_deck)
    monkeypatch.setattr(desk, "_kb_first", lambda store, r, *a, **k: r)
    monkeypatch.setattr(desk, "_facts", lambda store, pid, log, record, skip=(): ([], {}))
    body = json.loads(mcp.call_tool("deck_build", {
        "request": "Fictional warehouse load is 72 percent. Example data, not real.",
        "files": [{"name": "load.txt", "text": "site,load\nA,72\nB,40\nC,11\n" * 10}],
        "out": str(tmp_path / "build"), "lang": "en", "pack": "consult",
    })["content"][0]["text"])
    assert body["ok"] is True, body
    assert Path(body["path"]).is_file()
    assert called["write"] >= 1
    edited = json.loads(mcp.call_tool("deck_edit", {
        "spec": spec, "instruction": "Keep the 72 percent figure in the title.",
        "out": str(tmp_path / "edit"), "lang": "en",
    })["content"][0]["text"])
    assert edited["ok"] is True, edited
    assert Path(edited["path"]).is_file()


def test_mcp_build_fails_when_governance_fails(tmp_path, monkeypatch):
    from deck_engine.studio.work import desk
    spec = {"kind": "deck", "title": "x", "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": "x", "blocks": []}]}

    def fake_write(*a, **k):
        return {"spec": spec, "pages": [], "plan": {}, "report": {"fails": 4}, "boxes": {}, "first": 0}

    def fake_deck(store, pid, r, how, meta, request, record, t0, log, render, only=None):
        rd = desk._new_run(store, pid)
        (rd / "out.pptx").write_bytes(b"PK\x03\x04")
        (rd / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        return desk._keep(store, pid, "pptx", r.get("report") or {"fails": 4}, meta, request, record, t0, 1, rd)

    monkeypatch.setattr("deck_engine.studio.model.available", lambda: True)
    monkeypatch.setattr("deck_engine.studio.cases.ai.ready", lambda: (True, ""))
    monkeypatch.setattr(desk.pagewise, "write", fake_write)
    monkeypatch.setattr(desk, "_deck", fake_deck)
    monkeypatch.setattr(desk, "_kb_first", lambda store, r, *a, **k: r)
    monkeypatch.setattr(desk, "_facts", lambda store, pid, log, record, skip=(): ([], {}))
    body = json.loads(mcp.call_tool("deck_build", {
        "request": "Fictional review with enough words to pass the paper check.",
        "files": [{"name": "a.txt", "text": "fictional load 72 percent " * 20}],
        "out": str(tmp_path),
    })["content"][0]["text"])
    assert body["ok"] is False and body.get("fails") == 4


def test_mcp_parse_error_keeps_running():
    ping = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    stdin = io.BytesIO(b"not-json\n" + ping.encode("utf-8") + b"\n")
    stdout = io.BytesIO()
    mcp.serve(stdin, stdout)
    lines = [json.loads(x) for x in stdout.getvalue().decode("utf-8").splitlines() if x.strip()]
    assert lines[0]["error"]["code"] == -32700
    assert lines[1]["id"] == 2 and "result" in lines[1]


def test_mcp_protocol_only_supported():
    bad = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"protocolVersion": "2029-01-01"}})
    assert bad["result"]["protocolVersion"] == mcp.PROTOCOL
    ok = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2025-11-25"}})
    assert ok["result"]["protocolVersion"] == "2025-11-25"


def test_spec_paper_includes_canvas_boxes_and_chart_series():
    from deck_engine.studio.work import desk
    spec = {
        "kind": "deck", "title": "Canvas review",
        "style": {"pack": "consult", "seed": 3},
        "slides": [{
            "layout": "canvas",
            "boxes": [
                {"x": 0.1, "y": 0.08, "w": 0.5, "h": 0.12, "text": "Fictional load is 72 percent", "size": 44},
                {"x": 0.1, "y": 0.3, "block": {
                    "type": "chart", "chart": "column", "title": "Sales",
                    "categories": ["Jan", "Feb"], "values": [120, 150],
                    "series": [{"name": "Units", "values": [120, 150]}],
                }},
            ],
        }],
    }
    spec["slides"][0]["variety"] = ["rail", "split"]
    spec["slides"][0]["boxes"].append({"text": "outline", "role": "v0"})
    paper = desk._spec_paper(spec)
    assert "72" in paper and "120" in paper and "150" in paper
    assert "Jan" in paper and "Units" in paper
    assert "0.1" not in paper and "consult" not in paper
    assert "rail" not in paper and "split" not in paper
    assert "outline" not in paper and "v0" not in paper


def test_probe_requires_pptx_stack():
    from deck_engine.studio.dsh_plugin import install as I
    assert "pypdfium2" in I.PROBE and "pptx" in I.PROBE and "fastapi" in I.PROBE
    cmd = I.CMD_SRC.read_text(encoding="utf-8")
    assert "pypdfium2" in cmd and "pptx" in cmd and "fastapi" in cmd


def test_usable_python_skips_python_without_pptx(tmp_path, monkeypatch):
    from deck_engine.studio.dsh_plugin import install as I
    work = tmp_path / "deck-engine-dsh"
    work.mkdir()
    sib = tmp_path / "deck-engine" / ".venv" / "Scripts"
    sib.mkdir(parents=True)
    good = sib / "python.exe"
    good.write_bytes(b"x")
    nodeps = tmp_path / "nodeps" / "python.exe"
    nodeps.parent.mkdir()
    nodeps.write_bytes(b"x")

    def fake_probe(py, root):
        p = py.replace("\\", "/")
        if "/deck-engine/.venv/" in p and "dsh" not in p:
            return
        raise RuntimeError("no pypdfium2")

    monkeypatch.setattr(I, "probe_mcp", fake_probe)
    monkeypatch.setattr(I.sys, "executable", str(nodeps))
    monkeypatch.delenv("DECK_ENGINE_PYTHON", raising=False)
    got = I.usable_python(work)
    assert got.resolve() == good.resolve()


def test_edit_deck_uses_spec_as_paper_through_pagewise(tmp_path, monkeypatch):
    """Real pagewise.write (not stubbed). The deck being edited is a paper, so 'make the title shorter' keeps 72."""
    import re
    from deck_engine.studio import kb_fill, pagewise
    from deck_engine.studio.work import desk

    spec = {
        "kind": "deck", "title": "Fictional quarterly load review with extra words in the heading",
        "style": {"pack": "consult"},
        "slides": [{"layout": "cover", "title": "Fictional load is 72 percent", "blocks": [
            {"type": "text", "text": "Fictional load is 72 percent. Example data, not a live reading."}]}],
    }
    seen = []

    def fake_ask(system, prompt, n, need):
        seen.append((need, prompt))
        ids = re.findall(r"\bL\d+\b", prompt)
        src = ids[:2] or ["L1"]
        if need == "items":
            items = []
            if "72" in prompt:
                items.append({"text": "Fictional load is 72 percent", "type": "data", "src": src})
            return {"items": items or [{"text": "Fictional load is 72 percent", "type": "data", "src": src}]}
        if need == "pages":
            return {"title": "Load is 72 percent", "pages": [
                {"title": "Load is 72 percent", "shows": ["compare"], "facts": ["H1"], "point": "load"}]}
        if need == "blocks":
            body = ("Fictional load is 72 percent. Example data, not a live reading. "
                    "The papers keep this figure. The site stays at this load.")
            return {"title": "Load is 72 percent", "src": ["H1"], "blocks": [
                {"type": "text", "src": ["H1"], "text": body},
                {"type": "kpis", "src": ["H1"], "items": [
                    {"label": "Load", "value": "72", "unit": "%"},
                    {"label": "Scope", "value": "example", "unit": ""}]}
            ], "takeaway": "Fictional load is 72 percent"}
        if need == "keep":
            return {"keep": [0]}
        return {"items": [], "queries": [], "answer": "ok"}

    def fake_preview(spec_in, shots=None, width=960, base_dir=None):
        n = len((spec_in or {}).get("slides") or [])
        return {"report": {"fails": 0, "score": 90, "slides": [{"i": i, "issues": []} for i in range(n)],
                           "boxes": {}}, "images": {}}

    def fake_deck(store, pid, r, how, meta, request, record, t0, log, render, only=None):
        rd = desk._new_run(store, pid)
        (rd / "out.pptx").write_bytes(b"PK\x03\x04")
        (rd / "spec.json").write_text(json.dumps(r["spec"]), encoding="utf-8")
        return desk._keep(store, pid, "pptx", r.get("report") or {"fails": 0}, meta, request, record, t0, 1, rd)

    monkeypatch.setattr("deck_engine.studio.model.available", lambda: True)
    monkeypatch.setattr("deck_engine.studio.cases.ai.ready", lambda: (True, ""))
    monkeypatch.setattr(kb_fill, "ask", fake_ask)
    monkeypatch.setattr(pagewise.engine, "preview", fake_preview)
    monkeypatch.setattr(desk, "_deck", fake_deck)
    monkeypatch.setattr(desk, "_kb_first", lambda store, r, *a, **k: r)

    rec = desk.edit_deck(tmp_path, spec, "Make the title shorter", lang="en")
    assert rec["ok"], rec
    collect = "\n".join(p for n, p in seen if n == "items")
    assert "72" in collect
    assert "Make the title shorter" in collect
    written = json.loads(Path(rec["spec"]).read_text(encoding="utf-8"))
    blob = json.dumps(written)
    assert "72" in blob
    assert rec["path"] and Path(rec["path"]).is_file()


def test_install_probe_refuses_missing_python(tmp_path):
    import pytest
    from deck_engine.studio.dsh_plugin.install import BEGIN, install
    with pytest.raises(RuntimeError):
        install(tmp_path / "dsh", py=str(tmp_path / "no-such-python.exe"), root=tmp_path)
    overlay = tmp_path / "dsh" / "profiles" / "desktop" / "cordis.patch.yml"
    assert not overlay.is_file() or BEGIN not in overlay.read_text(encoding="utf-8")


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
