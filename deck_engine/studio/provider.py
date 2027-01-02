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

from . import spend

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
    "custom": {"label": "OpenAI-compatible", "base": "",
               "keys": ("DECK_STUDIO_LLM_KEY",), "model": "", "cap": 16384,
               "fallback": (), "vision": "", "proxy": True},
}
# The person's own plaza keys in the order they are spent: max costs about ten times the quota of default, so it is last.
CHEAP_FIRST = ("ASCEND_API_FREE", "ASCEND_API_DEF", "ASCEND_API_KEY", "ASCEND_API_MAX")
RETRY_STATUS = (408, 429, 500, 502, 503, 504)
RETRY_WORDS = ("channel", "\u6e20\u9053", "model_not_found", "does not exist", "overloaded", "busy")
OFFLINE = ("none", "mock")
NAMES = ("openvault",) + tuple(DIRECT) + OFFLINE
MOCK_DIR_ENV, MOCK_RECORD_ENV = "DECK_STUDIO_MOCK_DIR", "DECK_STUDIO_MOCK_RECORD"
MOCK_LABELS = ("SIMULATED", "VERIFIED-claude-cli", "VERIFIED-api")
TIMEOUT_ENV = "DECK_STUDIO_PROVIDER_TIMEOUT"


class ProviderError(Exception):
    """A provider call that did not produce a usable answer. Safe to show. `retryable` says whether
    another model in the fallback chain may succeed where this one failed; `why` is its kind in one word, for the usage ledger.
    `answered`: a model did answer, only not usably: asking again makes sense."""

    def __init__(self, msg: str, *, status: int | None = None, retryable: bool = False, why: str = "", answered: bool = False):
        super().__init__(msg)
        self.status = status
        self.why = why or (str(status) if status else "failed")
        self.retryable = retryable
        self.answered = answered


class NobodyAnswers(ProviderError, ValueError):
    """No key and no model answers now. Not "the answer was no use": asking the same again at once only costs calls. The page says
    `said()` and offers to try again."""
    again = False                   # for code that may not import this module (deck_engine/project/harness.py)

    def __init__(self, msg: str, *, status: int | None = None, tried: list[ProviderError] | None = None):
        whys = [e.why for e in tried or []]
        some = [w for w in whys if w != "404"] or whys                  # a key without the model says little about why the others failed
        super().__init__(msg, status=status, retryable=True, why=max(some, key=some.count) if some else "")
        self.calls = len(whys)

    @classmethod
    def of(cls, e: ProviderError, tried: list[ProviderError] | None = None) -> "NobodyAnswers":
        return e if isinstance(e, cls) else cls(str(e), status=e.status, tried=tried or [e])

    def said(self, zh: bool = True) -> str:
        why = spend.WHY.get(self.why)
        if zh:
            return f"现在没有模型能回答{'：' + why[0].replace('这把 key', 'key') if why else ''}。问了 {self.calls} 次就停下了，资料和对话都在。过几分钟再试，或者到「连接」看看 key"
        return f"No model can answer now{': ' + why[1].replace('this key', 'the key') if why else ''}. Stopped after {self.calls} calls; your papers and the chat are kept. Try again in a few minutes, or look at the keys under Connections"


class NotUsable(RuntimeError):
    """A model answered every time, and nothing in it could be used."""

    def said(self, zh: bool = True) -> str:
        return ("模型答了，但答的内容用不上，问了几次都一样。再试一次多半就好；总是这样，就到「连接」换一个模型" if zh else
                "The model answered, but nothing in it could be used, several times. Trying again usually helps; if it goes on, choose another model under Connections")


def nobody(e: Exception) -> NobodyAnswers | None:
    """The "no model answers now" in an error, also when model.py wrapped it."""
    return e if isinstance(e, NobodyAnswers) else getattr(e, "nobody", None)


def words(e: Exception) -> str:
    """An error of a job for the person who waits for it."""
    n = nobody(e) or e
    return n.said() if isinstance(n, (NobodyAnswers, NotUsable)) else str(e)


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
    With no tier, the first key that is set wins: MAX, then DEF, then FREE, then ASCEND_API_KEY.
    A job pinned to one key (spend.pin) has that one or none, never the next."""
    if one := spend.pin():
        return one if os.environ.get(one) else None
    tier = (os.environ.get("ASCEND_API_TIER") or "").strip().upper()
    wanted = _ASCEND_TIER.get(tier)
    if wanted and os.environ.get(wanted):
        return wanted
    for k in DIRECT["ascend"]["keys"]:
        if os.environ.get(k):
            return k
    return None


def timeout() -> float:
    """Seconds one provider call may take (DECK_STUDIO_PROVIDER_TIMEOUT, default 900)."""
    try:
        return max(0.01, float(os.environ.get(TIMEOUT_ENV) or 900))
    except ValueError:
        raise ProviderError(f"{TIMEOUT_ENV} must be a number of seconds") from None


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
    configured: OpenVault, Ascend, DeepSeek, Qwen, a custom endpoint. Nothing named: Ascend.
    An unknown DECK_STUDIO_PROVIDER is returned as is, so available() is False and the message
    names it (no silent fallback)."""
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
    return "ascend"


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
    if (one := spend.pin()) and n == "ascend":          # a pinned job asks only models its key lists, as far as that is known
        seen = _reach()
        mine = [m for m in seen if one in (seen[m] or [])]
        if mine:
            chain = [m for m in chain if m in mine] or chain
            mdl, vision = chain[0], vision if vision in mine else ""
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


ASCEND_MISSING = ("no Ascend key yet: open Deck Studio, click the model line at the bottom left and paste your key "
                  "(from https://models.ascend.huawei.com/dashboard, W3 login)")


def missing_message() -> str:
    n = which()
    if n == "cursor":
        return "no Cursor key: set CURSOR_API_KEY in the environment that starts the studio"
    if n == "ascend":
        return ASCEND_MISSING
    if n == "deepseek":
        return "no DeepSeek key: set DEEPSEEK_API_KEY in ~/.deck-studio/.env and restart the studio"
    if n == "qwen":
        return "no Qwen key: set DASHSCOPE_API_KEY in ~/.deck-studio/.env and restart the studio"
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
    return (ASCEND_MISSING + ". OpenVault: OPENVAULT_KEY. External model: paste a base URL and key. "
            "Cursor: DECK_STUDIO_CURSOR=1 with CURSOR_API_KEY")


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
            data = _post_twice(url, headers, body, trust_env)
        _add_usage(total, data)
        calls = _tool_calls(data) if body.get("tools") else []
        if not calls:
            break
        turn += 1
        if turn > max_turns + 1:
            raise ProviderError("the model kept fetching evidence and never wrote the answer", answered=True)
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
    ch0 = data.get("choices")[0] if isinstance(data.get("choices"), list) and data.get("choices") else {}
    stop = ""
    if isinstance(ch0, dict):
        stop = str(ch0.get("finish_reason") or ch0.get("stop_reason") or "")
    stop = stop or str(data.get("stop_reason") or data.get("finish_reason") or "")
    if stop:
        usage["stop_reason"] = stop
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


def _reach() -> dict:
    """{model: names of the keys that list it}, as autoconnect.py found it; {} when nobody looked."""
    try:
        got = json.loads(os.environ.get("DECK_STUDIO_KEY_REACH") or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def keys_for(model: str, default: str | None) -> list[str | None]:
    """Names of the keys to try for a model, in order: those that list it (DECK_STUDIO_KEY_REACH, found by
    autoconnect.py), else every plaza key that is set, the cheapest first, else the one key of the provider.
    A tier the person pinned is the only one used."""
    if spend.pin() or which() == "ascend" and _ASCEND_TIER.get((os.environ.get("ASCEND_API_TIER") or "").strip().upper()):
        return [default]
    names = _reach().get(model) or []
    allowed = DIRECT[which()]["keys"] if which() in DIRECT else ()
    found = [n for n in names if n in allowed and os.environ.get(n)]
    if not found and which() == "ascend":
        found = [n for n in CHEAP_FIRST if os.environ.get(n)]
    return found or [default]


MOST_CALLS = 8          # what one question may cost at most, over every key and every model
WAIT = 4.0              # seconds before the last of them, when the plaza said "busy" or "too fast"


def _post_twice(url: str, headers: dict, body: dict, trust_env: bool) -> dict:
    """One address that picks the model itself (OpenVault, Cursor): asked again once, after a pause when it was busy."""
    try:
        return _post(url, headers, body, trust_env, credential_name())
    except ProviderError as e:
        if not e.retryable:
            raise
        time.sleep(WAIT if e.status in (429, 503) else 0)
        try:
            return _post(url, headers, body, trust_env, credential_name(), "retry")
        except ProviderError as again:
            raise NobodyAnswers.of(again, [e, again]) from None


def _post_chain(url: str, headers: dict, body: dict, chain: list[str], fell: list[str], trust_env: bool, key_name: str | None = None) -> dict:
    """POST with body["model"]; on a retryable failure move down the chain (sticky: later turns keep the model
    that answered). The first model gets one retry first, since the plaza fails intermittently. A person with more
    than one key: every key that lists the model is tried before the model is given up; a refused key, and one that is
    at its limit for two models, is not used again in this call. A key that was passed over is named in `fell`, also when
    the next one answers. When all that was busy, it waits once (WAIT) and asks the first of them again. Never more than
    MOST_CALLS calls; then NobodyAnswers, and asking the same again at once is of no use."""
    start = chain.index(body["model"]) if body["model"] in chain else 0
    tried: list[ProviderError] = []
    busy: list[tuple[int, str | None]] = []         # who may answer after a moment: (model, key)
    dead: set[str | None] = set()
    limit: set[str | None] = set()                  # keys that said "at my limit" once

    def once(i: int, k: str | None, turn: str) -> dict:
        body["model"] = chain[i]
        head = {**headers, "Authorization": f"Bearer {os.environ[k]}"} if k and os.environ.get(k) else headers
        try:
            return _post(url, head, body, trust_env, k, turn)
        except ProviderError as e:
            tried.append(e)
            if e.status in (429, 503):
                busy.append((i, k))
            if e.status in (401, 402, 403) or e.status == 429 and k in limit:
                dead.add(k)
            if e.status == 429:
                limit.add(k)
            raise

    for i in range(start, len(chain)):
        keys = [k for k in keys_for(chain[i], key_name) if k not in dead]
        if not keys or len(tried) >= MOST_CALLS - 1:            # the last call is kept for after the wait
            continue
        passed: list[str] = []
        last = tried[-1] if tried else None
        for n, k in enumerate(keys):
            for attempt in range(2 if i == start and n == 0 else 1):
                if len(tried) >= MOST_CALLS - 1:
                    break
                try:
                    data = once(i, k, "model" if i > start else "key" if n else "retry" if attempt else "first")
                    fell.extend(p for p in passed if p not in fell)
                    return data
                except ProviderError as e:
                    last = e
                    if e.status in (401, 402, 403, 404, 429):   # this key: refused, without this model, or at its limit: the next one, at once
                        break
                    if not e.retryable:
                        raise
            passed.append(f"{(k or 'the').removeprefix('ASCEND_API_').lower()} key: {last}")
        if last and last.status in (401, 402, 403) and not any(set(keys_for(m, key_name)) - dead for m in chain[i + 1:]):
            raise NobodyAnswers.of(last, tried)                 # no key left that may work: say what the provider said
        fell.append(f"{chain[i]}: {last}")
    if again := next(((i, k) for i, k in busy), None):
        time.sleep(WAIT)
        try:
            return once(*again, "retry")
        except ProviderError:
            pass
    raise NobodyAnswers(f"every model in the chain failed ({', '.join(chain)}); last: {tried[-1] if tried else 'no key'}", status=tried[-1].status if tried else None, tried=tried)


def see(prompt: str, images: list[str], *, system: str = "", max_tokens: int = 4096) -> tuple[str, dict]:
    """Ask the provider's vision model about pictures (data: URIs or http URLs). For OCR tier 2 and reading
    screenshots. Raises ProviderError when no vision model is configured: callers fall back to a person."""
    if not available():
        raise ProviderError(missing_message())
    if not is_direct():
        raise ProviderError("pictures need a direct provider with a vision model (ASCEND_API_KEY, "
                            "DEEPSEEK_API_KEY, DASHSCOPE_API_KEY or DECK_STUDIO_LLM_VISION_MODEL)")
    cfg = direct_config()
    if not cfg["vision"]:
        raise ProviderError("no vision model: set DECK_STUDIO_LLM_VISION_MODEL")
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "deck-studio"}
    key = os.environ.get(cfg["key_name"]) if cfg["key_name"] else ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    content = [{"type": "text", "text": prompt}] + [{"type": "image_url", "image_url": {"url": u}} for u in images]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    body = {"model": cfg["vision"], "messages": msgs, "max_tokens": min(int(max_tokens), cfg["cap"])}
    fell: list[str] = []
    data = _post_chain(cfg["base"] + "/chat/completions", headers, body, [cfg["vision"]], fell, cfg["proxy"], cfg["key_name"])
    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    _add_usage(total, data)
    return _drop_thinking(_text_of(data)), {"model": cfg["vision"], "provider": which(), **total, **({"fallback_from": fell} if fell else {})}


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


def _post(url: str, headers: dict, body: dict, trust_env: bool = True, key: str | None = None, turn: str = "first") -> dict:
    """Every question to a chat model leaves here, so here is where it is counted (spend.py) and where stopped work stops.
    key: the NAME of the key. turn: first, retry, key or model."""
    spend.go_on()
    me, t0, who = object(), time.time(), str(body.get("model") or body.get("role") or "")
    FLIGHT[id(me)] = (t0, who)
    try:
        data = _send(url, headers, body, trust_env)
        served = str(data.get("served_model") or "")
        asked = str(body.get("model") or "")
        if served and asked and served != asked:
            raise ProviderError(f"asked for {asked} but {served} answered", why="model_mismatch")
        TOOK[who] = [*TOOK.get(who, []), time.time() - t0][-20:]
        spend.call(which(), key, who, time.time() - t0, data, turn=turn)
        return data
    except ProviderError as e:
        spend.call(which(), key, who, time.time() - t0, why=e.why, turn=turn)
        raise
    finally:
        FLIGHT.pop(id(me), None)


def _send(url: str, headers: dict, body: dict, trust_env: bool = True) -> dict:
    import httpx
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout(), connect=min(15.0, timeout())), trust_env=trust_env) as c:
            r = c.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise ProviderError(f"the {label()} timed out", retryable=True, why="timeout") from None
    except httpx.HTTPError:
        hint = "" if trust_env else " (the system proxy is skipped for this provider; DECK_STUDIO_LLM_PROXY=1 uses it)"
        raise ProviderError(f"cannot reach the {label()} (network or proxy){hint}", retryable=True, why="offline") from None
    if r.status_code < 300:
        try:
            data = r.json()
        except ValueError:
            raise ProviderError("the provider returned something that is not JSON", retryable=True, why="unreadable") from None
        if not isinstance(data, dict):
            raise ProviderError("the provider returned something that is not a JSON object", why="unreadable")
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
    raise ProviderError("the provider returned no text", answered=True)
