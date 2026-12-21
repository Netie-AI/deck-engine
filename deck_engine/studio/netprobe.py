"""See whether a model key answers from this PC.

Company square: models.ascend.huawei.com (the same host as provider.py). A company
key is sent only there. Public DeepSeek (api.deepseek.com, model deepseek-flash)
is the outside path: one ping, no file contents. The key is never printed, returned,
or placed in an error string.

    python -m deck_engine.studio.netprobe
"""
from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlparse

from deck_engine.studio import provider

ASCEND_HOST = "models.ascend.huawei.com"
DEEPSEEK_HOST = "api.deepseek.com"
ASCEND_BASE = provider.DIRECT["ascend"]["base"]
ASCEND_MODEL = provider.DIRECT["ascend"]["model"]
ASCEND_TIERS = tuple((name.removeprefix("ASCEND_API_"), name) for name in provider.DIRECT["ascend"]["keys"])
DEEPSEEK_BASE = provider.DIRECT["deepseek"]["base"]
DEEPSEEK_MODEL = provider.DIRECT["deepseek"]["model"]

_VPN_MARKS = ("getaddrinfo", "NameResolution", "timed out", "ConnectError", "ConnectTimeout")
_DEEPSEEK_READY = (
    "The public DeepSeek key works from this network, and customer files must not be sent there."
)
_ASCEND_VPN = (
    "Open the model page once while VPN is connected, then run this probe again. "
    "The company square does not answer from the public internet."
)
_ASCEND_MISMATCH = (
    "The square answered but rejected this model or key. "
    "Open the model page and pick the model again. A long gap does this."
)
_ASCEND_REFUSED = (
    "The key was rejected. Paste a new key into the environment on this PC. "
    "Do not put it in the repo."
)


def classify(status: int | None, error: str) -> str:
    """Map one HTTP result to a state. An empty error with no status is no_key."""
    err = error or ""
    if any(mark in err for mark in _VPN_MARKS):
        return "vpn_or_dns"
    if status == 401:
        return "refused"
    if status in (403, 404):
        return "mismatch"
    if isinstance(status, int) and 200 <= status <= 299:
        return "ready"
    if status is None and not err.strip():
        return "no_key"
    return "down"


def _ascend_key() -> str:
    """Highest configured company tier. The value is not returned to the caller of probe()."""
    for _tier, name in ASCEND_TIERS:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def _deepseek_key() -> str:
    return (os.environ.get("DEEPSEEK_API_KEY") or "").strip()


def _env_off() -> bool:
    return (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"


def _load_studio_env() -> None:
    """Read the same private env file the studio reads. Tests set DECK_STUDIO_ENV=off."""
    if _env_off():
        return
    from deck_engine.studio.model import ENV_FILE, REPO_ENV, load_env_file, load_user_env
    load_env_file(ENV_FILE)
    load_env_file(REPO_ENV)
    load_user_env()


def _studio_targets() -> tuple[str, str, str, str]:
    """(ascend base, ascend model, deepseek base, deepseek model).

    Off mode keeps the module constants so tests stay offline. Otherwise the
    probe uses the studio's own base and the model Claw or ASCEND_MODEL names,
    which is what goes stale after a long gap.
    """
    if _env_off():
        return ASCEND_BASE, ASCEND_MODEL, DEEPSEEK_BASE, DEEPSEEK_MODEL
    from deck_engine.studio import provider
    abase = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or ASCEND_BASE).rstrip("/")
    amodel = (os.environ.get("DECK_STUDIO_LLM_MODEL") or ASCEND_MODEL).strip() or ASCEND_MODEL
    draw = (os.environ.get("DEEPSEEK_BASE_URL") or "").strip()
    dbase = (draw or DEEPSEEK_BASE).rstrip("/")
    dmodel = (os.environ.get("DEEPSEEK_MODEL") or DEEPSEEK_MODEL).strip() or DEEPSEEK_MODEL
    del provider
    return abase, amodel, dbase, dmodel


def _host_ok(url: str, host: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme in ("http", "https")
        and (parsed.hostname or "").lower() == host.lower()
        and not parsed.username
        and not parsed.password
    )


def _safe_error(exc: BaseException, key: str) -> str:
    text = f"{type(exc).__name__}: {exc}"
    if key and key in text:
        text = text.replace(key, "")
    text = text.strip()
    return text or "down"


def _post(url: str, key: str, model: str) -> tuple[int | None, str]:
    """One chat completion. Returns (status, error). The key stays in the header."""
    import httpx

    body = {"model": model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "deck-studio",
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0), follow_redirects=False) as client:
            response = client.post(url, json=body, headers=headers)
        return response.status_code, ""
    except Exception as exc:
        return None, _safe_error(exc, key)


def _call(base: str, host: str, key: str, model: str) -> tuple[int | None, str]:
    url = base.rstrip("/") + "/chat/completions"
    if not _host_ok(url, host):
        return None, "down"
    return _post(url, key, model)


def _one(base: str, host: str, model: str, key: str) -> dict:
    if not key:
        return {"state": classify(None, ""), "host": host, "status": None}
    status, error = _call(base, host, key, model)
    return {"state": classify(status, error), "host": host, "status": status}


def guidance(ascend: str, deepseek: str) -> str:
    """One short sentence for the two states."""
    if ascend == "no_key" and deepseek == "no_key":
        return "No ASCEND_* or DEEPSEEK_API_KEY in the environment."
    if ascend in ("vpn_or_dns", "no_key") and deepseek == "ready":
        return _DEEPSEEK_READY
    if ascend == "vpn_or_dns":
        return _ASCEND_VPN
    if ascend == "mismatch":
        return _ASCEND_MISMATCH
    if ascend == "refused":
        return _ASCEND_REFUSED
    if ascend == "ready":
        return "Company model answers from this network."
    if deepseek == "ready":
        return _DEEPSEEK_READY
    return "Neither host is ready from this network."


def probe() -> dict:
    """ascend and deepseek each as {state, host, status}, plus guidance. No key."""
    _load_studio_env()
    abase, amodel, dbase, dmodel = _studio_targets()
    if abase:
        ascend = _one(abase, ASCEND_HOST, amodel, _ascend_key())
    else:
        ascend = {"state": "down", "host": ASCEND_HOST, "status": None}
    deepseek = _one(dbase, DEEPSEEK_HOST, dmodel, _deepseek_key())
    return {"ascend": ascend, "deepseek": deepseek, "guidance": guidance(ascend["state"], deepseek["state"])}


def exit_code(report: dict) -> int:
    states = (report["ascend"]["state"], report["deepseek"]["state"])
    if "ready" in states:
        return 0
    if "vpn_or_dns" in states:
        return 2
    if "refused" in states or "mismatch" in states:
        return 3
    return 1


def main(argv=None) -> int:
    """Print the probe JSON and return the exit code. argv is accepted and unused."""
    del argv
    report = probe()
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
