"""Rung 2: the whole studio session (understand, build, review) on the mock provider, replaying the recorded fixtures
in tests/fixtures/provider/studio-flow in the exact wire format. No key, no network, no model."""
import importlib.util
import json
from pathlib import Path

import pytest

FLOW = Path(__file__).resolve().parent / "fixtures" / "provider" / "studio-flow"


def _runner():
    spec = importlib.util.spec_from_file_location("run_flow", FLOW / "run_flow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_fixture_is_labelled_and_in_the_wire_format():
    files = sorted(FLOW.glob("*.json"))
    assert files, "no recorded fixtures"
    for f in files:
        fx = json.loads(f.read_text(encoding="utf-8"))
        assert fx["label"] in ("SIMULATED", "VERIFIED-claude-cli", "VERIFIED-api"), f.name
        if fx["label"] == "SIMULATED":
            assert "not checked" in fx["note"], f.name
        msg = fx["response"]["choices"][0]["message"]
        assert fx["response"]["object"] == "chat.completion" and msg["role"] == "assistant", f.name
        assert isinstance(msg.get("content"), str) or msg.get("tool_calls"), f.name
        assert fx["match"].get("role") and fx["match"].get("contains"), f.name


def test_the_recorded_session_runs_end_to_end_on_the_mock(monkeypatch, tmp_path, policy):
    for k in ("DECK_STUDIO_CURSOR", "OPENVAULT_KEY", "OPENVAULT_URL", "CURSOR_API_KEY", "DECK_STUDIO_MOCK_RECORD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(FLOW))
    from deck_engine import sources
    saved = dict(sources.POLICY)
    try:
        out = _runner().run(tmp_path)
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    assert out["provider"] == "mock"
    assert [s["status"] for s in out["steps"]] == ["done", "done", "done"], out["steps"]
    deck = out["deck"]
    assert deck["provider"] == "mock" and deck["fails"] == 0, deck
    assert any("SIMULATED" in n for n in deck["notes"]), deck["notes"]       # the deck says what it was built on
    assert out["panel"]["score"] is not None


def test_a_request_nobody_recorded_stops_the_session_and_is_saved(monkeypatch, tmp_path, policy):
    """The mock never improvises: an empty fixture folder stops at the first call, which is saved for recording."""
    for k in ("DECK_STUDIO_CURSOR", "OPENVAULT_KEY", "OPENVAULT_URL", "CURSOR_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    empty, rec = tmp_path / "empty", tmp_path / "rec"
    empty.mkdir()
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(empty))
    monkeypatch.setenv("DECK_STUDIO_MOCK_RECORD", str(rec))
    from deck_engine import sources
    saved = dict(sources.POLICY)
    try:
        out = _runner().run(tmp_path / "store")
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
    assert out["steps"] == [{"step": "understand", "status": "error", "error": out["steps"][0]["error"]}]
    assert "no fixture matches" in out["steps"][0]["error"]
    assert (rec / "pending-001.request.json").is_file()
