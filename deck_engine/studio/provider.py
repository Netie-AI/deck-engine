"""HTTP provider for Deck Studio generation.

OpenVault (default): POST {OPENVAULT_URL}/v1/chat/completions with a role name,
never a model name. Cursor: the same OpenAI-shaped path when DECK_STUDIO_CURSOR
is exactly the digit 1 (no strip, no true/yes/01). httpx only; no SDK.

Bring your own key (for colleagues without OpenVault): DeepSeek, Qwen (Alibaba
Model Studio) or any OpenAI-compatible endpoint (an internal gateway, a local
vLLM). These send a real model id, since they have no roles: one model serves
all three studio jobs. Picked by DECK_STUDIO_PROVIDER, or found from the key
that is set (DEEPSEEK_API_KEY, DASHSCOPE_API_KEY, DECK_STUDIO_LLM_BASE_URL).
Quality does not ride on the model: every figure is traced and every slide
governed the same way whichever model writes.

Two names never come from a key, only from DECK_STUDIO_PROVIDER itself: `none` (no model call, the studio
lays out with rules even when a key is there) and `mock` (tests: recorded answers from
DECK_STUDIO_MOCK_DIR replayed in the wire format; a request no fixture matches fails, and every deck
built on it says so in its notes). The desktop exe refuses `mock`.

OpenVault and Cursor requests never include a model field. Secrets stay in the
Authorization header and are never logged, stored or returned.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

# OpenVault FreeRoute roles. escalate is the Claude opt-in rung: Studio never sends it.
OV_ROLES = ("sql", "tool", "reason", "summarize", "grain", "ontology")
CURSOR_FLAG = "DECK_STUDIO_CURSOR"
DEFAULT_OV_URL = "http://127.0.0.1:5000"
DEFAULT_CURSOR_BASE = "https://api.cursor.com/v1"
SERVICE_ID = "deck-studio"
PROVIDER_ENV = "DECK_STUDIO_PROVIDER"
# Bring-your-own-key providers. base and model can be overridden with DECK_STUDIO_LLM_BASE_URL and
# DECK_STUDIO_LLM_MODEL; max_tokens is capped (DECK_STUDIO_LLM_MAX_TOKENS) since these reject asks
# above their output limit.
# fallback: models tried in order when the one before fails on a retryable error (timeout, 429, 5xx,
# "no available channel"); DECK_STUDIO_LLM_FALLBACK (comma list) replaces it. vision: the model that reads
# pictures (OCR tier 2), DECK_STUDIO_LLM_VISION_MODEL replaces it. proxy False: ignore the system proxy
# (the Ascend Model Plaza is reached directly on the intranet; DECK_STUDIO_LLM_PROXY=1 turns it back on).
DIRECT = {
    # Huawei Ascend Model Plaza (models.ascend.huawei.com, vLLM on Ascend): plain HTTP on the intranet,
    # W3 key from the plaza, model ids exactly as the plaza lists them.
    "ascend": {"label": "Ascend Model Plaza", "base": "http://models.ascend.huawei.com/v1",
               "keys": ("ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "ASCEND_API_KEY"),
               "model": "deepseek-v4.1-flash", "cap": 32768,
               "fallback": ("qwen4-35b-a3b", "qwen3.8-27b"), "vision": "qwen3.8-27b", "proxy": False},
    "deepseek": {"label": "DeepSeek", "base": "https://api.deepseek.com",
                 "keys": ("DEEPSEEK_API_KEY",), "model": "deepseek-flash", "cap": 32768,
                 "fallback": (), "vision": "deepseek-flash", "proxy": True},
    "qwen": {"label": "Qwen", "base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
             "keys": ("DASHSCOPE_API_KEY", "QWEN_API_KEY"), "model": "qwen3.5-35b-a3b", "cap": 32768,
             "fallback": (), "vision": "qwen3.5-35b-a3b", "proxy": True},
    # Claude through Anthropic's OpenAI-compatible endpoint: the test shim that stands in for the plaza
    # (Haiku as the weak model, Sonnet as the strong one) in battle tests on fictional data. Company
    # content still goes to ascend only (law 3).
    "shim": {"label": "Claude shim", "base": "https://api.anthropic.com/v1",
             "keys": ("DECK_STUDIO_SHIM_KEY", "ANTHROPIC_API_KEY"), "model": "claude-haiku-5-5", "cap": 32000,
             "fallback": ("claude-sonnet-5-6",), "vision": "claude-haiku-5-5", "proxy": True},
    # Optional extra for the shim lane (GEMINI_API_KEY). Not a Connections kind: the exe selftest and
    # the settings page stay at ascend / deepseek / qwen / custom. Company content never goes here
    # (vision_target keeps ascend on the plaza). Set DECK_STUDIO_PROVIDER=gemini to name it.
    # OpenAI-compatible base needs Authorization: Bearer (x-goog-api-key is 404). Model id is
    # DECK_STUDIO_LLM_MODEL / _FALLBACK / _VISION_MODEL; defaults below are the plaza-side aliases.
    "gemini": {"label": "Gemini (optional vision)", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "keys": ("GEMINI_API_KEY",), "model": "gemini-flash-latest", "cap": 16384,
               "fallback": ("gemini-3.8-flash", "gemini-pro-latest"), "vision": "gemini-3.8-flash", "proxy": True},
    "custom": {"label": "OpenAI-compatible", "base": "",
               "keys": ("DECK_STUDIO_LLM_KEY",), "model": "", "cap": 16384,
               "fallback": (), "vision": "", "proxy": True},
}
RETRY_STATUS = (408, 429, 500, 502, 503, 504)
RETRY_WORDS = ("channel", "\u6e20\u9053", "model_not_found", "does not exist", "overloaded", "busy")
OFFLINE = ("none", "mock")
NAMES = ("openvault",) + tuple(DIRECT) + OFFLINE
MOCK_DIR_ENV, MOCK_RECORD_ENV = "DECK_STUDIO_MOCK_DIR", "DECK_STUDIO_MOCK_RECORD"
MOCK_LABELS = ("SIMULATED", "VERIFIED-claude-cli", "VERIFIED-api")
TIMEOUT_ENV = "DECK_STUDIO_PROVIDER_TIMEOUT"
CALL_TIMEOUT_ENV = "DECK_STUDIO_CALL_TIMEOUT"
CHAIN_BUDGET_ENV = "DECK_STUDIO_CHAIN_BUDGET"


class ProviderError(Exception):
    """A provider call that did not produce a usable answer. Safe to show. `retryable` says whether
    another model in the fallback chain may succeed where this one failed."""

    def __init__(self, msg: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(msg)
        self.status = status
        self.retryable = retryable


def use_cursor() -> bool:
    """ON only for the exact digit 1. Any other value, including 01 and true, is off."""
    return os.environ.get(CURSOR_FLAG) == "1"


def openvault_url() -> str:
    for name in ("OPENVAULT_URL", "OPENVAULT_BASE_URL"):
        v = os.environ.get(name)
        if v:
            return v.rstrip("/")
    return DEFAULT_OV_URL


def cursor_base() -> str:
    v = os.environ.get("CURSOR_API_BASE") or os.environ.get("APP_STUDIO_CURSOR_BASE") or DEFAULT_CURSOR_BASE
    return v.rstrip("/")


def openvault_key() -> str:
    return os.environ.get("OPENVAULT_KEY") or ""


def cursor_key() -> str:
    return os.environ.get("CURSOR_API_KEY") or ""


def _openvault_set() -> bool:
    return bool(openvault_key() or os.environ.get("OPENVAULT_URL") or os.environ.get("OPENVAULT_BASE_URL"))


_ASCEND_TIER = {"MAX": "ASCEND_API_MAX", "DEF": "ASCEND_API_DEF", "FREE": "ASCEND_API_FREE", "KEY": "ASCEND_API_KEY"}


def _ascend_key_name() -> str | None:
    """Which plaza key is used. ASCEND_API_TIER picks one (MAX, DEF, FREE, KEY).
    With no tier, the first key that is set wins: MAX, then DEF, then FREE, then ASCEND_API_KEY."""
    tier = (os.environ.get("ASCEND_API_TIER") or "").strip().upper()
    wanted = _ASCEND_TIER.get(tier)
    if wanted and os.environ.get(wanted):
        return wanted
    for k in DIRECT["ascend"]["keys"]:
        if os.environ.get(k):
            return k
    return None


deadline: float | None = None   # unix time: each complete() stops when this is reached
call_cap: float | None = None   # override CALL_TIMEOUT for one long call (planning)
CALL_MIN = 20.0                 # a late step still gets this many seconds; never abort with no deck


def timeout() -> float:
    """Seconds one provider call may take (DECK_STUDIO_PROVIDER_TIMEOUT, default 900).
    When `deadline` is set, each call is also capped by DECK_STUDIO_CALL_TIMEOUT
    (default 60) so one slow call cannot stall the rest. Past the deadline it still
    gets CALL_MIN so planning can finish instead of raising with nothing saved.
    `call_cap` lifts the 60s cap for one call (the page plan) without changing the deadline."""
    try:
        base = max(0.01, float(os.environ.get(TIMEOUT_ENV) or 900))
    except ValueError:
        raise ProviderError(f"{TIMEOUT_ENV} must be a number of seconds") from None
    if deadline is None:
        return base
    try:
        cap = call_cap if call_cap is not None else max(8.0, float(os.environ.get(CALL_TIMEOUT_ENV) or 60))
    except ValueError:
        cap = 60.0 if call_cap is None else call_cap
    left = deadline - time.time()
    if left <= 0.05:
        return min(base, CALL_MIN, cap)
    return max(0.2, min(base, cap, left))


def chain_budget() -> float | None:
    """Wall seconds after a failed attempt, split across the remaining models.

    Unset: no wall; each attempt uses timeout() so a slow healthy call (Ascend) is not cut.
    Set: the first attempt of each call still gets timeout(); only the walk after a retryable
    failure is capped, with a reserved slice per remaining model so fallbacks are not starved.
    """
    raw = os.environ.get(CHAIN_BUDGET_ENV)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return max(0.2, float(raw))
    except ValueError:
        raise ProviderError(f"{CHAIN_BUDGET_ENV} must be a number of seconds") from None


def mock_dir() -> Path:
    return Path(os.environ.get(MOCK_DIR_ENV) or Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "provider")


def _direct_key_name(name: str) -> str | None:
    if name == "ascend":
        return _ascend_key_name()
    for k in DIRECT[name]["keys"]:
        if os.environ.get(k):
            return k
    return None


def which() -> str:
    """Which provider answers: cursor (exact digit 1), else DECK_STUDIO_PROVIDER, else the first one
    configured: OpenVault, DeepSeek, Qwen, a custom endpoint. An unknown DECK_STUDIO_PROVIDER is
    returned as is, so available() is False and the message names it (no silent fallback)."""
    if use_cursor():
        return "cursor"
    p = (os.environ.get(PROVIDER_ENV) or "").strip().lower()
    if p:
        return p if p != "cursor" else "cursor without DECK_STUDIO_CURSOR=1"
    if _openvault_set():
        return "openvault"
    for n in ("ascend", "deepseek", "qwen"):
        if _direct_key_name(n):
            return n
    if os.environ.get("DECK_STUDIO_LLM_BASE_URL"):
        return "custom"
    return "openvault"


def destination() -> str:
    """which(), except that a direct provider whose base URL is overridden (DECK_STUDIO_LLM_BASE_URL) is `custom`:
    the provider's name does not say where the text goes, the URL does. Allow lists for company content read this."""
    n = which()
    base = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or "").strip().rstrip("/")
    if n in DIRECT and n != "custom" and base and base != DIRECT[n]["base"]:
        return "custom"
    return n


def is_direct() -> bool:
    return which() in DIRECT


def label() -> str:
    n = which()
    if n == "cursor":
        return "Cursor API"
    if n in DIRECT:
        return DIRECT[n]["label"]
    if n in OFFLINE:
        return "MOCK answers (a test, not a model)" if n == "mock" else "Rules only"
    return "OpenVault"


def direct_config() -> dict:
    """base, model, cap and the key's name for a bring-your-own-key provider. Never the key value."""
    n = which()
    d = DIRECT[n]
    base = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or d["base"]).rstrip("/")
    mdl = os.environ.get("DECK_STUDIO_LLM_MODEL") or d["model"]
    try:
        cap = int(os.environ.get("DECK_STUDIO_LLM_MAX_TOKENS") or d["cap"])
    except ValueError:
        cap = d["cap"]
    fb = os.environ.get("DECK_STUDIO_LLM_FALLBACK")
    fallback = [m.strip() for m in fb.split(",") if m.strip()] if fb is not None else list(d["fallback"])
    chain = [mdl] + [m for m in fallback if m != mdl]
    vision = os.environ.get("DECK_STUDIO_LLM_VISION_MODEL") or d["vision"]
    proxy_env = os.environ.get("DECK_STUDIO_LLM_PROXY")
    proxy = d["proxy"] if proxy_env is None else proxy_env == "1"
    return {"name": n, "label": d["label"], "base": base, "model": mdl, "chain": chain, "vision": vision,
            "cap": max(256, cap), "proxy": proxy, "key_name": _direct_key_name(n)}


def direct_model() -> str | None:
    return direct_config()["model"] if is_direct() else None


def available() -> bool:
    n = which()
    if n == "cursor":
        return bool(cursor_key())
    if n == "openvault":
        return _openvault_set()
    if n == "custom":
        c = direct_config()
        return bool(c["base"] and c["model"])
    if n in DIRECT:
        return bool(_direct_key_name(n))
    if n == "mock":
        return not getattr(sys, "frozen", False) and mock_dir().is_dir()
    return False


def missing_message() -> str:
    n = which()
    if n == "cursor":
        return "no Cursor key: set CURSOR_API_KEY in the environment that starts the studio"
    if n == "ascend":
        return ("no Ascend Model Plaza key: create one at models.ascend.huawei.com (W3 login), put "
                "ASCEND_API_MAX, ASCEND_API_DEF or ASCEND_API_FREE in ~/.deck-studio/.env and restart the studio")
    if n == "deepseek":
        return "no DeepSeek key: set DEEPSEEK_API_KEY in ~/.deck-studio/.env and restart the studio"
    if n == "qwen":
        return "no Qwen key: set DASHSCOPE_API_KEY in ~/.deck-studio/.env and restart the studio"
    if n == "gemini":
        return "no Gemini key: set GEMINI_API_KEY (optional extra for the shim lane, never for company content)"
    if n == "custom":
        return ("custom endpoint needs DECK_STUDIO_LLM_BASE_URL and DECK_STUDIO_LLM_MODEL "
                "(and DECK_STUDIO_LLM_KEY if it asks for one)")
    if n == "none":
        return f"{PROVIDER_ENV}=none: this studio makes no model call; remove that line and restart to use a model"
    if n == "mock":
        return ("the mock provider is for tests and never runs in the desktop app" if getattr(sys, "frozen", False) else
                f"mock provider: no fixture folder at {mock_dir()} (set {MOCK_DIR_ENV})")
    if n != "openvault":
        return (f"unknown {PROVIDER_ENV} '{n[:40]}': use one of {', '.join(NAMES)} "
                "(Cursor is DECK_STUDIO_CURSOR=1)")
    return ("no provider: set OPENVAULT_KEY (and OPENVAULT_URL if the vault is not on "
            "127.0.0.1:5000), or ASCEND_API_KEY (Huawei Ascend Model Plaza), or DEEPSEEK_API_KEY, "
            "or DASHSCOPE_API_KEY, "
            "or set DECK_STUDIO_CURSOR=1 with CURSOR_API_KEY")


def credential_name() -> str | None:
    n = which()
    if n == "cursor":
        return "CURSOR_API_KEY" if cursor_key() else None
    if n in DIRECT:
        k = _direct_key_name(n)
        if k:
            return k
        return "DECK_STUDIO_LLM_BASE_URL" if n == "custom" and available() else None
    if n != "openvault":
        return None
    if openvault_key():
        return "OPENVAULT_KEY"
    if os.environ.get("OPENVAULT_URL") or os.environ.get("OPENVAULT_BASE_URL"):
        return "OPENVAULT_URL"
    return None


def clean_ov_role(name: str | None, fallback: str) -> str:
    n = name or ""
    if n in OV_ROLES:
        return n
    return fallback if fallback in OV_ROLES else "reason"


def complete(role: str, messages: list[dict], *, max_tokens: int = 64000,
             schema: dict | None = None, progress=None, tools: list[dict] | None = None,
             run_tool=None, on_tool=None, max_turns: int = 6) -> tuple[str, dict]:
    """One non-streamed chat completion, or with `tools` and `run_tool(name, input) -> (text, is_error)`
    a loop: the model may call several tools per turn, up to `max_turns` turns, before it answers.
    Tools are given in the Anthropic shape (name, description, input_schema) and sent as OpenAI-shaped
    functions; `on_tool(name, input)` reports each call as it starts. Returns (text, usage).
    usage never holds a key."""
    if not available():
        raise ProviderError(missing_message())
    role = clean_ov_role(role, "reason")
    direct = is_direct()
    if direct:
        cfg = direct_config()
        url = cfg["base"] + "/chat/completions"
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "deck-studio"}
        key = os.environ.get(cfg["key_name"]) if cfg["key_name"] else ""
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if schema:
            # json_schema is not supported everywhere (DeepSeek takes json_object only): ask for a JSON
            # object and put the schema in the system text. The studio validates what comes back.
            messages = _with_schema_note(messages, schema)
        body = {"model": cfg["model"], "messages": messages, "max_tokens": min(int(max_tokens), cfg["cap"])}
        trust_env = cfg["proxy"]
    elif use_cursor():
        url = cursor_base() + "/chat/completions"
        headers = {"Authorization": f"Bearer {cursor_key()}",
                   "Content-Type": "application/json", "User-Agent": "deck-studio"}
        body: dict[str, Any] = {"messages": messages, "max_tokens": int(max_tokens)}
        trust_env = True
    else:       # OpenVault, and mock, which answers the same body without the network
        url = openvault_url() + "/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "deck-studio"}
        key = "" if which() == "mock" else openvault_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {"role": role, "messages": messages, "max_tokens": int(max_tokens),
                "service_id": SERVICE_ID}
        trust_env = True
    if schema and not (direct and "api.anthropic.com" in cfg["base"]):     # Claude's endpoint answers 400 to json_object: the JSON is read from the reply (jsonfix)
        body["response_format"] = ({"type": "json_object"} if direct else
                                   {"type": "json_schema", "json_schema": {"name": "studio", "schema": schema}})
    if tools and run_tool:
        body["tools"] = [_function(t) for t in tools]
    if not direct:
        # OpenVault and Cursor: never a model name on the wire
        body.pop("model", None)
    msgs = body["messages"] = list(messages)
    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    fell: list[str] = []
    fixtures: list[str] = []
    turn = 0
    while True:
        if direct:
            data = _post_chain(url, headers, body, cfg["chain"], fell, trust_env, cfg["key_name"])
        elif which() == "mock":
            data = _mock_post(body, turn, fixtures)
        else:
            data = _post(url, headers, body, trust_env)
        _add_usage(total, data)
        calls = _tool_calls(data) if body.get("tools") else []
        if not calls:
            break
        turn += 1
        if turn > max_turns + 1:
            raise ProviderError("the model kept fetching evidence and never wrote the answer")
        said = {"role": "assistant", "content": _content_of(data), "tool_calls": calls}
        thought = _message_of(data).get("reasoning_content")
        if direct and isinstance(thought, str) and thought:
            said["reasoning_content"] = thought  # DeepSeek thinking mode wants it back within a tool turn
        msgs.append(said)
        for c in calls:
            fn = c.get("function") or {}
            name, inp = str(fn.get("name") or ""), _arguments(fn.get("arguments"))
            if on_tool:
                on_tool(name, inp if isinstance(inp, dict) else {})
            if inp is None:
                text, err = "Your tool call arguments were not valid JSON; send the call again.", True
            elif turn > max_turns:
                text, err = "Tool budget used up: write the answer now from what you have.", True
            else:
                text, err = run_tool(name, inp)
            msgs.append({"role": "tool", "tool_call_id": c.get("id") or "", "content": ("Error: " if err else "") + str(text)})
        if turn >= max_turns:
            msgs.append({"role": "user", "content": "That was the last tool round: write the full answer now, "
                                                    "with no more tool calls."})
    text = _text_of(data)
    if direct:
        text = _drop_thinking(text)
    if progress:
        progress(len(text))
    usage = {"model": body["model"] if direct else role, "role": role, "provider": which(), **total}
    if fell:
        # never silent: which models failed before this one answered, and why
        usage["fallback_from"] = fell
    if fixtures:
        usage["fixtures"] = fixtures
        usage["label"] = "SIMULATED" if any(f.endswith("[SIMULATED]") for f in fixtures) else "VERIFIED"
    if body.get("tools"):
        usage["tool_turns"] = turn
    return text, usage


# ---------------------------------------------------------------- mock: recorded answers in the wire format

def _request_text(body: dict) -> str:
    out = []
    for m in body.get("messages") or []:
        c = m.get("content")
        out.append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False))
    return "\n".join(out)


def _mock_post(body: dict, turn: int, used: list[str]) -> dict:
    """Answer one request from a fixture: the first file in mock_dir() whose `match` fits (role, every string in
    `contains` somewhere in the messages, `turn` = tool rounds so far). Its `response` is the provider's JSON
    exactly as the wire carries it; `status` above 299 is an HTTP error; `delay_s` is waited first, and a delay
    past the timeout is a timeout. No fixture: fail, after saving the request when recording."""
    text = _request_text(body)
    for f in sorted(mock_dir().glob("*.json")):
        try:
            fx = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ProviderError(f"mock provider: fixture {f.name} is not JSON") from None
        m = fx.get("match") or {}
        if m.get("role") and m["role"] != body.get("role"):
            continue
        if "turn" in m and int(m["turn"]) != turn:
            continue
        if any(str(x) not in text for x in m.get("contains") or []):
            continue
        label = fx.get("label")
        if label not in MOCK_LABELS:
            raise ProviderError(f"mock provider: fixture {f.name} has no label ({', '.join(MOCK_LABELS)})")
        delay, limit = float(fx.get("delay_s") or 0), timeout()
        if delay > limit:
            time.sleep(limit)
            raise ProviderError(f"the provider timed out after {limit:g} s (mock fixture {f.name} answers after {delay:g} s)")
        if delay:
            time.sleep(delay)
        used.append(f"{f.name} [{label}]")
        status = int(fx.get("status") or 200)
        resp = fx.get("response")
        if status >= 300:
            e = resp.get("error") if isinstance(resp, dict) else None
            raise ProviderError(_explain(status, str((e or {}).get("message") if isinstance(e, dict) else e or "")[:200]))
        if not isinstance(resp, dict):
            raise ProviderError(f"mock provider: fixture {f.name} has no response object")
        return resp
    rec = os.environ.get(MOCK_RECORD_ENV)
    where = ""
    if rec:
        d = Path(rec)
        d.mkdir(parents=True, exist_ok=True)
        k = len(list(d.glob("pending-*.request.json"))) + 1
        out = d / f"pending-{k:03d}.request.json"
        out.write_text(json.dumps({"turn": turn, "body": body}, ensure_ascii=False, indent=1), encoding="utf-8")
        where = f"; saved as {out.name} for recording"
    raise ProviderError(f"mock provider: no fixture matches this request (role {body.get('role')}, tool round {turn}){where}")


def keys_for(model: str, default: str | None) -> list[str | None]:
    """Names of the keys to try for a model, in order: those that list it (DECK_STUDIO_KEY_REACH, found by
    autoconnect.py), else the one key of the provider. A tier the person pinned is the only one used."""
    if which() == "ascend" and _ASCEND_TIER.get((os.environ.get("ASCEND_API_TIER") or "").strip().upper()):
        return [default]
    try:
        names = json.loads(os.environ.get("DECK_STUDIO_KEY_REACH") or "{}").get(model) or []
    except (ValueError, AttributeError):
        names = []
    allowed = DIRECT[which()]["keys"] if which() in DIRECT else ()
    return [n for n in names if n in allowed and os.environ.get(n)] or [default]


def _post_chain(url: str, headers: dict, body: dict, chain: list[str], fell: list[str], trust_env: bool, key_name: str | None = None) -> dict:
    """POST with body["model"]; on a retryable failure move down the chain (sticky: later turns keep the model
    that answered). The first model gets one retry first, since the plaza fails intermittently. A person with more
    than one key: every key that lists the model is tried before the model is given up, and a refused key is not
    used again in this call."""
    start = chain.index(body["model"]) if body["model"] in chain else 0
    last: ProviderError | None = None
    dead: set[str | None] = set()
    t0, budget, failed = time.time(), chain_budget(), False
    for i in range(start, len(chain)):
        body["model"] = chain[i]
        keys = [k for k in keys_for(chain[i], key_name) if k not in dead]
        if not keys:
            continue
        left = max(1, len(chain) - i)
        for n, k in enumerate(keys):
            head = {**headers, "Authorization": f"Bearer {os.environ[k]}"} if k and os.environ.get(k) else headers
            for attempt in range(2 if i == start and n == 0 else 1):
                if failed and budget is not None:
                    remaining = budget - (time.time() - t0)
                    if remaining <= 0.05:
                        raise ProviderError(f"the model chain used its {int(budget)}s budget; last: {last}",
                                            status=last.status if last else None, retryable=False)
                    wait = min(timeout(), max(0.2, remaining / left))
                else:
                    wait = timeout()
                try:
                    return _post(url, head, body, trust_env, wait=wait)
                except ProviderError as e:
                    last = e
                    failed = True
                    if e.status in (401, 402, 403):
                        dead.add(k)
                        break
                    if not e.retryable:
                        raise
                    if e.status == 429:
                        break               # do not retry the same model on a rate limit
        if last and last.status in (401, 402, 403) and not any(set(keys_for(m, key_name)) - dead for m in chain[i + 1:]):
            raise last                      # no key left that may work: say what the provider said
        fell.append(f"{chain[i]}: {last}")
    if budget is not None and last is not None and (time.time() - t0) >= budget:
        raise ProviderError(f"the model chain used its {int(budget)}s budget; last: {last}",
                            status=last.status if last else None, retryable=False)
    raise ProviderError(f"every model in the chain failed ({', '.join(chain)}); last: {last}",
                        status=last.status if last else None)


def _loopback(url: str) -> bool:
    u = (url or "").strip().lower()
    return u.startswith(("http://127.0.0.1", "http://localhost", "https://127.0.0.1", "https://localhost"))


def vision_target() -> dict | None:
    """Where pictures go. Ascend uses the plaza (or the base URL / vision model the person set in
    Settings / providers.json via DECK_STUDIO_LLM_*). Gemini is opt-in: DECK_STUDIO_PROVIDER=gemini,
    or the shim lane with GEMINI_API_KEY. None: callers skip."""
    n = which()
    if n == "ascend":
        cfg = direct_config()
        key = cfg["key_name"] or _ascend_key_name()
        if not key or not cfg["vision"]:
            return None
        return {"name": "ascend", "base": cfg["base"], "vision": cfg["vision"], "cap": cfg["cap"],
                "proxy": cfg["proxy"], "key_name": key}
    if n == "gemini" or (n == "shim" and os.environ.get("GEMINI_API_KEY")):
        d = DIRECT["gemini"]
        if not os.environ.get("GEMINI_API_KEY"):
            return None
        override = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or "").strip().rstrip("/")
        base = override if _loopback(override) else d["base"]
        return {"name": "gemini", "base": base,
                "vision": os.environ.get("DECK_STUDIO_LLM_VISION_MODEL") or d["vision"],
                "cap": d["cap"], "proxy": True, "key_name": "GEMINI_API_KEY"}
    if n in DIRECT:
        cfg = direct_config()
        if cfg["vision"] and (cfg["key_name"] and os.environ.get(cfg["key_name"]) or n == "custom" and cfg["base"]):
            return {"name": n, "base": cfg["base"], "vision": cfg["vision"], "cap": cfg["cap"],
                    "proxy": cfg["proxy"], "key_name": cfg["key_name"]}
    return None


def see(prompt: str, images: list[str], *, system: str = "", max_tokens: int = 4096) -> tuple[str, dict]:
    """Ask the provider's vision model about pictures (data: URIs or http URLs). For OCR tier 2 and reading
    screenshots. Raises ProviderError when no vision model is configured: callers fall back to a person."""
    tgt = vision_target()
    if tgt:
        return see_at(tgt, prompt, images, system=system, max_tokens=max_tokens)
    if not available():
        raise ProviderError(missing_message())
    if not is_direct():
        raise ProviderError("pictures need a direct provider with a vision model (ASCEND_API_KEY, "
                            "DEEPSEEK_API_KEY, DASHSCOPE_API_KEY or DECK_STUDIO_LLM_VISION_MODEL)")
    cfg = direct_config()
    if not cfg["vision"]:
        raise ProviderError("no vision model: set DECK_STUDIO_LLM_VISION_MODEL")
    return see_at({"name": which(), "base": cfg["base"], "vision": cfg["vision"], "cap": cfg["cap"],
                   "proxy": cfg["proxy"], "key_name": cfg["key_name"]}, prompt, images,
                  system=system, max_tokens=max_tokens)


def see_at(tgt: dict, prompt: str, images: list[str], *, system: str = "", max_tokens: int = 4096) -> tuple[str, dict]:
    """Vision call against a target from vision_target(). Never logs the key."""
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "deck-studio"}
    key = os.environ.get(tgt["key_name"]) if tgt.get("key_name") else ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    content = [{"type": "text", "text": prompt}] + [{"type": "image_url", "image_url": {"url": u}} for u in images]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    body = {"model": tgt["vision"], "messages": msgs, "max_tokens": min(int(max_tokens), tgt["cap"])}
    data = _post_chain(tgt["base"] + "/chat/completions", headers, body, [tgt["vision"]], [], tgt["proxy"], tgt.get("key_name"))
    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    _add_usage(total, data)
    return _drop_thinking(_text_of(data)), {"model": tgt["vision"], "provider": tgt.get("name") or which(), **total}


def _with_schema_note(messages: list[dict], schema: dict) -> list[dict]:
    note = ("Reply with one JSON object only, no prose and no code fence. It must match this JSON Schema:\n"
            + json.dumps(schema, ensure_ascii=False))
    out = [dict(m) for m in messages]
    if out and out[0].get("role") == "system" and isinstance(out[0].get("content"), str):
        out[0]["content"] = out[0]["content"] + "\n\n" + note
    else:
        out.insert(0, {"role": "system", "content": note})
    return out


def _drop_thinking(text: str) -> str:
    """Local Qwen and similar servers can put <think>...</think> before the answer. Keep the answer."""
    t = text.lstrip()
    if t.startswith("<think>") and "</think>" in t:
        rest = t.split("</think>", 1)[1].strip()
        return rest or text
    return text


def _function(tool: dict) -> dict:
    """An Anthropic-shaped tool (name, description, input_schema) as an OpenAI-shaped function."""
    if tool.get("type") == "function":
        return tool
    return {"type": "function", "function": {"name": tool["name"], "description": tool.get("description") or "",
                                             "parameters": tool.get("input_schema") or {"type": "object"}}}


def _add_usage(total: dict, data: dict) -> None:
    u = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    total["input_tokens"] += int(u.get("prompt_tokens") or data.get("tokens_in") or 0)
    total["output_tokens"] += int(u.get("completion_tokens") or data.get("tokens_out") or 0)
    total["cache_read_tokens"] += int((u.get("prompt_tokens_details") or {}).get("cached_tokens")
                                      or u.get("cache_read_input_tokens") or 0)
    if "web_searches" in u:          # the cli shim counts web searches: web research trusts only a searched answer
        total["web_searches"] = total.get("web_searches", 0) + int(u.get("web_searches") or 0)


def _message_of(data: dict) -> dict:
    choices = data.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        msg = choices[0].get("message")
        return msg if isinstance(msg, dict) else {}
    return {}


def _tool_calls(data: dict) -> list[dict]:
    calls = _message_of(data).get("tool_calls")
    return [c for c in calls if isinstance(c, dict) and isinstance(c.get("function"), dict)] if isinstance(calls, list) else []


def _content_of(data: dict) -> str:
    c = _message_of(data).get("content")
    return c if isinstance(c, str) else ""


def _arguments(raw) -> dict | None:
    """A tool call's arguments: a JSON object string (OpenAI) or an object. None when unreadable."""
    if isinstance(raw, dict):
        return raw
    if raw is None or raw == "":
        return {}
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return v if isinstance(v, dict) else None


FLIGHT: dict[int, tuple[float, str]] = {}       # the questions a model is answering now: (asked at, model)
TOOK: dict[str, list[float]] = {}               # seconds of the last answers, by model


def asking() -> dict | None:
    """Is a model answering right now, how many questions, for how long, and how long it took before. For the progress card."""
    now = list(FLIGHT.values())
    if not now:
        return None
    took = sorted(TOOK.get(now[0][1], []))
    return {"n": len(now), "secs": round(time.time() - min(t for t, _ in now), 1), "usual": round(took[len(took) // 2], 1) if len(took) >= 3 else None}


def _post(url: str, headers: dict, body: dict, trust_env: bool = True, wait: float | None = None) -> dict:
    me, t0, who = object(), time.time(), str(body.get("model") or body.get("role") or "")
    FLIGHT[id(me)] = (t0, who)
    try:
        data = _send(url, headers, body, trust_env, wait=wait)
        TOOK[who] = [*TOOK.get(who, []), time.time() - t0][-20:]
        return data
    finally:
        FLIGHT.pop(id(me), None)


def _send(url: str, headers: dict, body: dict, trust_env: bool = True, wait: float | None = None) -> dict:
    import httpx
    limit = timeout() if wait is None else max(0.01, min(timeout(), float(wait)))
    try:
        with httpx.Client(timeout=httpx.Timeout(limit, connect=min(15.0, limit)), trust_env=trust_env) as c:
            r = c.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise ProviderError(f"the {label()} timed out", retryable=True) from None
    except httpx.HTTPError:
        hint = "" if trust_env else " (the system proxy is skipped for this provider; DECK_STUDIO_LLM_PROXY=1 uses it)"
        raise ProviderError(f"cannot reach the {label()} (network or proxy){hint}", retryable=True) from None
    if r.status_code < 300:
        try:
            data = r.json()
        except ValueError:
            raise ProviderError("the provider returned something that is not JSON", retryable=True) from None
        if not isinstance(data, dict):
            raise ProviderError("the provider returned something that is not a JSON object")
        return data
    msg = _scrub(_error_text(r), headers)
    # a refusal (key, budget, caller) is final: another model on the same host gets the same key
    retry = r.status_code not in (401, 402, 403) and (r.status_code in RETRY_STATUS
                                                       or any(w in msg.lower() for w in RETRY_WORDS))
    raise ProviderError(_explain(r.status_code, msg), status=r.status_code, retryable=retry)


def _scrub(msg: str, headers: dict) -> str:
    """A provider error can quote the request back. Never let the key through."""
    auth = str(headers.get("Authorization") or "")
    key = auth[7:] if auth.startswith("Bearer ") else ""
    return msg.replace(key, "***") if key else msg


def _error_text(r) -> str:
    try:
        j = r.json()
    except ValueError:
        return ""
    if not isinstance(j, dict):
        return ""
    e = j.get("error")
    if isinstance(e, dict):
        return str(e.get("message") or e.get("type") or "")[:200]
    if isinstance(e, str):
        return e[:200]
    return str(j.get("message") or "")[:200]


def _explain(status: int, msg: str) -> str:
    kind = label()
    extra = f": {msg}" if msg else ""
    if status == 400 and is_direct():
        return (f"the {kind} rejected the request (400){extra}. If it names max_tokens, lower "
                "DECK_STUDIO_LLM_MAX_TOKENS; if it names the model, set DECK_STUDIO_LLM_MODEL")
    if status == 401:
        return f"the {kind} refused the key (401); check the key in the environment that starts the studio"
    if status == 402:
        return f"the {kind} refused on budget (402){extra}"
    if status == 403:
        return f"the {kind} refused this caller (403){extra}"
    if status == 404:
        return f"the {kind} did not find that path (404)"
    if status == 422:
        return f"the {kind} rejected the request (422){extra}"
    if status == 429:
        return f"the {kind} is rate limiting this key (429); try again in a minute"
    return f"the {kind} failed ({status}){extra}"


def _text_of(data: dict) -> str:
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        ch0 = choices[0] if isinstance(choices[0], dict) else {}
        msg = ch0.get("message") if isinstance(ch0.get("message"), dict) else {}
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and p.get("type") in ("text", "output_text"):
                    parts.append(str(p.get("text") or ""))
                elif isinstance(p, str):
                    parts.append(p)
            joined = "".join(parts)
            if joined.strip():
                return joined
    for k in ("result", "text", "content"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            return v
    raise ProviderError("the provider returned no text")
