"""Offline probe of the company square and the public DeepSeek path. No live network."""
from __future__ import annotations

import json

import pytest

from deck_engine.studio import netprobe

FAKE = "probe-fake-key-not-real"
_ENV = ("ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "ASCEND_API_KEY", "DEEPSEEK_API_KEY")


@pytest.fixture
def quiet_env(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize(
    ("status", "error", "state"),
    [
        (200, "", "ready"),
        (204, "", "ready"),
        (401, "", "refused"),
        (403, "", "mismatch"),
        (404, "", "mismatch"),
        (None, "ConnectTimeout: timed out", "vpn_or_dns"),
        (None, "[Errno 11001] getaddrinfo failed", "vpn_or_dns"),
        (None, "NameResolution", "vpn_or_dns"),
        (None, "ConnectError: failed", "vpn_or_dns"),
        (None, "", "no_key"),
        (500, "", "down"),
        (None, "boom", "down"),
    ],
)
def test_classify(status, error, state):
    assert netprobe.classify(status, error) == state


def test_missing_key_skips_http(quiet_env, monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("http was called")

    monkeypatch.setattr(netprobe, "_post", boom)
    report = netprobe.probe()
    assert report["ascend"] == {"state": "no_key", "host": "models.ascend.huawei.com", "status": None}
    assert report["deepseek"] == {"state": "no_key", "host": "api.deepseek.com", "status": None}
    assert report["guidance"] == "No ASCEND_* or DEEPSEEK_API_KEY in the environment."


def test_ready_refused_and_mismatch(quiet_env, monkeypatch):
    monkeypatch.setenv("ASCEND_API_KEY", FAKE)
    seen = []

    def post(url, key, model):
        seen.append((url, key, model))
        if len(seen) == 1:
            return 200, ""
        return 200, ""

    monkeypatch.setattr(netprobe, "_post", post)
    ready = netprobe.probe()
    assert ready["ascend"]["state"] == "ready"
    assert ready["ascend"]["status"] == 200
    assert ready["guidance"] == "Company model answers from this network."
    assert seen[0][0] == "http://models.ascend.huawei.com/v1/chat/completions"
    assert seen[0][1] == FAKE
    assert seen[0][2] == netprobe.ASCEND_MODEL
    assert FAKE not in json.dumps(ready)

    def refused(url, key, model):
        return 401, ""

    monkeypatch.setattr(netprobe, "_post", refused)
    bad = netprobe.probe()
    assert bad["ascend"]["state"] == "refused"
    assert bad["ascend"]["status"] == 401

    def mismatch(url, key, model):
        return 403, ""

    monkeypatch.setattr(netprobe, "_post", mismatch)
    gap = netprobe.probe()
    assert gap["ascend"]["state"] == "mismatch"
    assert gap["ascend"]["status"] == 403
    assert "long gap" in gap["guidance"]


def test_connect_timeout_is_vpn_or_dns(quiet_env, monkeypatch):
    import httpx

    monkeypatch.setenv("ASCEND_API_KEY", FAKE)
    seen = {}

    class Client:
        def __init__(self, timeout=None, **kwargs):
            seen["timeout"] = timeout
            seen["kwargs"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def post(self, url, json=None, headers=None):
            seen["url"] = url
            seen["body"] = json
            seen["auth"] = headers.get("Authorization")
            raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(httpx, "Client", Client)
    report = netprobe.probe()
    assert report["ascend"]["state"] == "vpn_or_dns"
    assert report["ascend"]["status"] is None
    assert report["deepseek"]["state"] == "no_key"
    assert seen["url"] == "http://models.ascend.huawei.com/v1/chat/completions"
    assert seen["body"] == {
        "model": netprobe.ASCEND_MODEL,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }
    assert seen["auth"] == f"Bearer {FAKE}"
    assert seen["timeout"].connect == 3.0
    assert seen["timeout"].read == 8.0
    assert seen["kwargs"].get("follow_redirects") is False
    assert "public internet" in report["guidance"]
    assert FAKE not in json.dumps(report)


def test_fake_key_never_appears_in_json(quiet_env, monkeypatch):
    import httpx

    monkeypatch.setenv("ASCEND_API_MAX", FAKE)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-" + FAKE)

    class Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def post(self, url, json=None, headers=None):
            raise httpx.ConnectError(f"failed while holding {headers.get('Authorization')}")

    monkeypatch.setattr(httpx, "Client", Client)
    raw = json.dumps(netprobe.probe())
    assert FAKE not in raw
    assert "deepseek-" + FAKE not in raw
    assert "Authorization" not in raw
    assert "Bearer" not in raw


def test_highest_tier_and_host_lock(quiet_env, monkeypatch):
    monkeypatch.setenv("ASCEND_API_KEY", "low-" + FAKE)
    monkeypatch.setenv("ASCEND_API_MAX", "high-" + FAKE)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-" + FAKE)
    seen = []

    def post(url, key, model):
        seen.append((url, key, model))
        if "deepseek.com" in url:
            return 200, ""
        return None, "ConnectTimeout: timed out"

    monkeypatch.setattr(netprobe, "_post", post)
    report = netprobe.probe()
    assert seen[0][0].startswith("http://models.ascend.huawei.com/")
    assert seen[0][1] == "high-" + FAKE
    assert seen[1] == (
        "https://api.deepseek.com/chat/completions",
        "ds-" + FAKE,
        "deepseek-flash",
    )
    assert report["ascend"]["state"] == "vpn_or_dns"
    assert report["deepseek"]["state"] == "ready"
    assert report["deepseek"]["status"] == 200
    assert report["guidance"] == netprobe._DEEPSEEK_READY
    raw = json.dumps(report)
    assert "high-" + FAKE not in raw
    assert "low-" + FAKE not in raw
    assert "ds-" + FAKE not in raw


def test_the_studio_model_is_what_gets_pinged(quiet_env, monkeypatch):
    """A long gap leaves a stale model id in Claw. The probe must send that id."""
    monkeypatch.setenv("DECK_STUDIO_ENV", "1")
    monkeypatch.setenv("ASCEND_API_KEY", FAKE)
    monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "qwen4-35b-a3b")
    monkeypatch.setattr(netprobe, "_load_studio_env", lambda: None)
    seen = []

    def post(url, key, model):
        seen.append((url, model))
        return 404, ""

    monkeypatch.setattr(netprobe, "_post", post)
    report = netprobe.probe()
    assert seen[0] == ("http://models.ascend.huawei.com/v1/chat/completions", "qwen4-35b-a3b")
    assert report["ascend"]["state"] == "mismatch"
    assert FAKE not in json.dumps(report)


def test_a_foreign_deepseek_base_does_not_send_the_key(quiet_env, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", FAKE)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://evil.example/v1")
    monkeypatch.setattr(netprobe, "_load_studio_env", lambda: None)

    def boom(*_a, **_k):
        raise AssertionError("key left the allowed host")

    monkeypatch.setattr(netprobe, "_post", boom)
    report = netprobe.probe()
    assert report["deepseek"]["state"] == "down"
    assert FAKE not in json.dumps(report)


def test_wrong_host_does_not_send_the_key(quiet_env, monkeypatch):
    monkeypatch.setenv("ASCEND_API_KEY", FAKE)
    monkeypatch.setattr(netprobe, "ASCEND_BASE", "https://evil.example/v1")

    def boom(*_a, **_k):
        raise AssertionError("key left the allowed host")

    monkeypatch.setattr(netprobe, "_post", boom)
    report = netprobe.probe()
    assert report["ascend"]["state"] == "down"
    assert report["ascend"]["status"] is None
    assert FAKE not in json.dumps(report)


def test_cli_exit_codes(quiet_env, monkeypatch, capsys):
    assert netprobe.main([]) == 1
    first = capsys.readouterr()
    assert first.err == ""
    assert json.loads(first.out)["ascend"]["state"] == "no_key"
    assert FAKE not in first.out

    monkeypatch.setenv("ASCEND_API_KEY", FAKE)

    monkeypatch.setattr(netprobe, "_post", lambda *_a, **_k: (401, ""))
    assert netprobe.main([]) == 3
    assert json.loads(capsys.readouterr().out)["ascend"]["state"] == "refused"

    monkeypatch.setattr(netprobe, "_post", lambda *_a, **_k: (403, ""))
    assert netprobe.main([]) == 3
    assert json.loads(capsys.readouterr().out)["ascend"]["state"] == "mismatch"

    monkeypatch.setattr(netprobe, "_post", lambda *_a, **_k: (None, "ConnectTimeout: timed out"))
    assert netprobe.main([]) == 2
    vpn = json.loads(capsys.readouterr().out)
    assert vpn["ascend"]["state"] == "vpn_or_dns"
    assert FAKE not in json.dumps(vpn)

    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-" + FAKE)

    def mixed(url, key, model):
        if "deepseek.com" in url:
            return 200, ""
        return None, "getaddrinfo failed"

    monkeypatch.setattr(netprobe, "_post", mixed)
    assert netprobe.main([]) == 0
    both = json.loads(capsys.readouterr().out)
    assert both["deepseek"]["state"] == "ready"
    assert "ds-" + FAKE not in json.dumps(both)
