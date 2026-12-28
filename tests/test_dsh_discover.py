"""DSH provider discovery. Keys stay in memory; tests use synthetic refs only."""
import os
from pathlib import Path

from deck_engine.studio import dsh_discover as D

OVERLAY = (Path(__file__).parent / "fixtures" / "dsh" / "cordis.patch.yml").read_text(encoding="utf-8")
CREDS = (Path(__file__).parent / "fixtures" / "dsh" / "credentials.yaml").read_text(encoding="utf-8")


def test_parse_providers_and_default_model():
    rows = D.parse_providers(OVERLAY)
    ids = {p["id"] for p in rows}
    assert {"deepseek", "qwen", "custom-lab"} <= ids
    ds = next(p for p in rows if p["id"] == "deepseek")
    assert ds["kind"] == "deepseek" and ds["base"] == "https://api.deepseek.com"
    assert ds["apiKeyEnv"] == "DEEPSEEK_API_KEY"
    assert any(m["id"] == "deepseek-chat" for m in ds["models"])
    qwen = next(p for p in rows if p["id"] == "qwen")
    assert qwen["kind"] == "qwen" and any(m["vision"] for m in qwen["models"])
    default = D.parse_default_model(OVERLAY)
    assert default == {"provider": "deepseek", "model": "deepseek-chat"}


def test_refs_ignore_records():
    refs = D.refs_from_credentials(CREDS)
    assert set(refs) == {"DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY"}
    assert "sessionDump" not in refs and "secret-cookie" not in refs.values()
    assert "sessionDump" in CREDS


def test_apply_keys_only_for_live_matching_provider(monkeypatch):
    for n in ("DECK_STUDIO_PROVIDER", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "LAB_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    refs = {"DEEPSEEK_API_KEY": "test-not-a-real-key-aaaa",
            "DASHSCOPE_API_KEY": "test-not-a-real-key-bbbb",
            "LAB_API_KEY": "test-not-a-real-key-cccc"}
    rows = D.parse_providers(OVERLAY)
    names = D.apply_keys(refs, rows)
    assert names == []
    assert not os.environ.get("DEEPSEEK_API_KEY")
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "deepseek")
    names = D.apply_keys(refs, rows)
    assert names == ["DEEPSEEK_API_KEY"]
    assert os.environ.get("DEEPSEEK_API_KEY") == "test-not-a-real-key-aaaa"
    assert not os.environ.get("DASHSCOPE_API_KEY")


def test_apply_studio_sets_model_when_key_matches(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "deepseek")
    monkeypatch.delenv("DECK_STUDIO_LLM_MODEL", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key-aaaa")
    rows = [{**p, "has_key": p["id"] == "deepseek"} for p in D.parse_providers(OVERLAY)]
    got = D.apply_studio(rows, {"provider": "deepseek", "model": "deepseek-chat"})
    assert "model" in got
    assert os.environ.get("DECK_STUDIO_LLM_MODEL") == "deepseek-chat"
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DECK_STUDIO_LLM_MODEL", raising=False)


def test_apply_keys_adopt_loads_default_only(monkeypatch):
    for n in ("DECK_STUDIO_PROVIDER", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    refs = {"DEEPSEEK_API_KEY": "test-not-a-real-key-aaaa",
            "DASHSCOPE_API_KEY": "test-not-a-real-key-bbbb"}
    rows = D.parse_providers(OVERLAY)
    names = D.apply_keys(refs, rows, live="openvault", adopt=True,
                         default={"provider": "deepseek"})
    assert names == ["DEEPSEEK_API_KEY"]
    assert os.environ.get("DEEPSEEK_API_KEY") == "test-not-a-real-key-aaaa"
    assert not os.environ.get("DASHSCOPE_API_KEY")


def test_pick_sets_active_provider(tmp_path, monkeypatch):
    home = tmp_path / "dsh"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    monkeypatch.setenv("DSH_HOME", str(home))
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    for n in ("DECK_STUDIO_PROVIDER", "DECK_STUDIO_LLM_MODEL", "DEEPSEEK_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    rec = D.pick(tmp_path / "store", "deepseek", "deepseek-chat")
    from deck_engine.studio import connections
    cfg = connections.load(tmp_path / "store")
    assert cfg["active"] == "deepseek"
    ds = next(p for p in cfg["providers"] if p["kind"] == "deepseek")
    assert ds["model"] == "deepseek-chat"
    assert any(p["id"] == "deepseek" for p in rec["providers"])
    assert not os.environ.get("DEEPSEEK_API_KEY")


def test_pick_env_off_does_not_copy_credentials(tmp_path, monkeypatch):
    home = tmp_path / "dsh"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    (home / ".credentials.yaml").write_text(CREDS, encoding="utf-8")
    monkeypatch.setenv("DSH_HOME", str(home))
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    for n in ("DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    D.pick(tmp_path / "store", "deepseek", "deepseek-chat")
    assert not os.environ.get("DEEPSEEK_API_KEY")
    assert not os.environ.get("DASHSCOPE_API_KEY")


def test_apply_studio_does_not_switch_provider(monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key-aaaa")
    from deck_engine.studio import provider
    was = provider.which()
    rows = [{**p, "has_key": p["id"] == "deepseek"} for p in D.parse_providers(OVERLAY)]
    got = D.apply_studio(rows, {"provider": "deepseek", "model": "deepseek-chat"})
    assert "deepseek" not in got
    assert provider.which() == was
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)


def test_snapshot_has_key_boolean_and_public_hides_values(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    snap = D.snapshot(overlay=OVERLAY, credentials=CREDS, load_keys=False)
    ds = next(p for p in snap["providers"] if p["id"] == "deepseek")
    assert ds["has_key"] is True
    assert not os.environ.get("DEEPSEEK_API_KEY")
    qwen = next(p for p in snap["providers"] if p["id"] == "qwen")
    assert qwen["has_key"] is True
    lab = next(p for p in snap["providers"] if p["id"] == "custom-lab")
    assert lab["has_key"] is False
    snap = D.snapshot(overlay=OVERLAY, credentials="", load_keys=False)
    ds = next(p for p in snap["providers"] if p["id"] == "deepseek")
    assert ds["has_key"] is False
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key-aaaa")
    snap = D.snapshot(overlay=OVERLAY, credentials="", load_keys=False)
    ds = next(p for p in snap["providers"] if p["id"] == "deepseek")
    assert ds["has_key"] is True
    pub = D.public(snap)
    dumped = str(pub)
    assert "test-not-a-real-key" not in dumped
    assert "apiKeyEnv" not in dumped
    row = next(p for p in pub["providers"] if p["id"] == "deepseek")
    assert row["has_key"] is True and row["key_env_set"] is True


def test_env_off_does_not_open_live_home(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.delenv("DSH_HOME", raising=False)
    snap = D.snapshot(load_keys=True)
    assert snap["found"] is False and snap["providers"] == [] and snap["keys_loaded"] == []


def test_isolated_home_overlay(tmp_path, monkeypatch):
    home = tmp_path / "dsh"
    prof = home / "profiles" / "desktop"
    prof.mkdir(parents=True)
    (prof / "cordis.patch.yml").write_text(OVERLAY, encoding="utf-8")
    monkeypatch.setenv("DSH_HOME", str(home))
    snap = D.snapshot(home=home, load_keys=False)
    assert snap["found"] and {p["id"] for p in snap["providers"]} >= {"deepseek", "qwen"}
