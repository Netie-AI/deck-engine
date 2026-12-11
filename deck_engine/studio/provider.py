"""Providers for Deck Studio generation, picked by name and never swapped silently.

DECK_STUDIO_PROVIDER names one of PROVIDERS. Unset, the legacy rule picks: Cursor when
DECK_STUDIO_CURSOR is exactly the digit 1, else OpenVault when it is configured, else
none (rules only, no model call). Every report and the UI say which one ran
(`kind()`: none | mock | claude-cli | api). An unknown name fails loud; a chosen
provider that cannot run fails loud at start (`validate`) and on every call. There is
no fallback from one provider to another.

- none        no model call: the studio reads and lays out with rules.
- mock        replays fixtures from DECK_STUDIO_MOCK_DIR (default tests/fixtures/provider)
              in the exact OpenAI chat.completion wire format, through the same loop as
              HTTP (tool calls included), with scripted delays for timeout tests. A request
              no fixture matches fails; with DECK_STUDIO_MOCK_RECORD=<dir> it is saved there
              first, so a new flow can be acted out and recorded.
- claude-cli  `claude -p --output-format json` on this machine's Claude login, with its
              own tools off (never --bare). Local only: it never ships and never serves
              other users (DECK_STUDIO_CLI_OFF=1, set in the image, refuses it), and it runs
              no studio tools; a call that asked for tools says so in its usage note.
- openvault   POST {OPENVAULT_URL}/v1/chat/completions with a role name, never a model
              name (the paid path, kind "api").
- cursor      the same OpenAI-shaped path to the Cursor API (kind "api").

httpx only; no SDK. Secrets stay in the Authorization header and are never logged,
stored or returned.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

# OpenVault FreeRoute roles. escalate is the Claude opt-in rung: Studio never sends it.
OV_ROLES = ("sql", "tool", "reason", "summarize", "grain", "ontology")
CURSOR_FLAG = "DECK_STUDIO_CURSOR"
DEFAULT_OV_URL = "http://127.0.0.1:5000"
DEFAULT_CURSOR_BASE = "https://api.cursor.com/v1"
SERVICE_ID = "deck-studio"


class ProviderError(Exception):
    """A provider call that did not produce a usable answer. Safe to show."""


PROVIDERS = ("none", "mock", "claude-cli", "openvault", "cursor")
KIND = {"none": "none", "mock": "mock", "claude-cli": "claude-cli", "openvault": "api", "cursor": "api"}
PROVIDER_ENV = "DECK_STUDIO_PROVIDER"
MOCK_DIR_ENV, MOCK_RECORD_ENV = "DECK_STUDIO_MOCK_DIR", "DECK_STUDIO_MOCK_RECORD"
CLI_OFF_ENV, CLI_EXE_ENV, CLI_RECORD_ENV = "DECK_STUDIO_CLI_OFF", "DECK_STUDIO_CLAUDE", "DECK_STUDIO_CLI_RECORD"
TIMEOUT_ENV = "DECK_STUDIO_PROVIDER_TIMEOUT"
LABELS = ("SIMULATED", "VERIFIED-claude-cli", "VERIFIED-api")
REPO = Path(__file__).resolve().parents[2]


def chosen() -> str | None:
    """The provider DECK_STUDIO_PROVIDER names, or None when it is unset. An unknown name fails loud."""
    v = os.environ.get(PROVIDER_ENV)
    if v is None or v == "":
        return None
    if v not in PROVIDERS:
        raise ProviderError(f"{PROVIDER_ENV}={v[:40]!r} is not a provider; use one of: {', '.join(PROVIDERS)}")
    return v


def openvault_configured() -> bool:
    return bool(openvault_key() or os.environ.get("OPENVAULT_URL") or os.environ.get("OPENVAULT_BASE_URL"))


def name() -> str:
    """The provider that runs: the chosen one, else the legacy rule (Cursor flag, configured OpenVault, none)."""
    c = chosen()
    if c:
        return c
    if use_cursor():
        return "cursor"
    return "openvault" if openvault_configured() else "none"


def kind() -> str:
    """How a report labels it: none | mock | claude-cli | api."""
    return KIND[name()]


def timeout() -> float:
    try:
        return max(0.01, float(os.environ.get(TIMEOUT_ENV) or 900))
    except ValueError:
        raise ProviderError(f"{TIMEOUT_ENV} must be a number of seconds") from None


def mock_dir() -> Path:
    return Path(os.environ.get(MOCK_DIR_ENV) or REPO / "tests" / "fixtures" / "provider")


def cli_exe() -> str | None:
    return shutil.which(os.environ.get(CLI_EXE_ENV) or "claude")


def problem() -> str | None:
    """Why the provider that would run cannot, or None. `none` has no problem: it is the rules-only mode,
    and every report says so."""
    n = name()
    if n == "mock":
        return None if mock_dir().is_dir() else f"mock provider: no fixture folder at {mock_dir()} (set {MOCK_DIR_ENV})"
    if n == "claude-cli":
        if os.environ.get(CLI_OFF_ENV) == "1":
            return f"claude-cli is refused here ({CLI_OFF_ENV}=1): it runs on your own machine only and never ships"
        if not cli_exe():
            return "claude-cli: no claude executable on PATH; install Claude Code and log in on this machine"
        return None
    if n == "cursor":
        return None if cursor_key() else "no Cursor key: set CURSOR_API_KEY in the environment that starts the studio"
    if n == "openvault":
        return None if openvault_configured() else missing_message()
    return None


def validate() -> str:
    """Fail loud before anything runs: an unknown provider, or a chosen one that cannot run. Returns its name."""
    n = name()
    why = problem()
    if why:
        raise ProviderError(f"{PROVIDER_ENV or 'provider'} {n}: {why}")
    return n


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


def available() -> bool:
    """A model call can be made: the provider is not `none` and nothing stops it."""
    return name() != "none" and problem() is None


def missing_message() -> str:
    if use_cursor():
        return "no Cursor key: set CURSOR_API_KEY in the environment that starts the studio"
    return ("no provider: set OPENVAULT_KEY (and OPENVAULT_URL if the vault is not on "
            "127.0.0.1:5000), or set DECK_STUDIO_CURSOR=1 with CURSOR_API_KEY")


def credential_name() -> str | None:
    if use_cursor():
        return "CURSOR_API_KEY" if cursor_key() else None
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
    n = name()
    if n == "none":
        raise ProviderError("provider none: this studio makes no model call (" + missing_message() + ")")
    why = problem()
    if why:
        raise ProviderError(why)
    role = clean_ov_role(role, "reason")
    if n == "claude-cli":
        return _cli_complete(role, messages, max_tokens=max_tokens, schema=schema, progress=progress,
                             tools=tools if run_tool else None)
    if n == "cursor":
        url = cursor_base() + "/chat/completions"
        headers = {"Authorization": f"Bearer {cursor_key()}",
                   "Content-Type": "application/json", "User-Agent": "deck-studio"}
        body: dict[str, Any] = {"messages": messages, "max_tokens": int(max_tokens)}
    else:   # openvault, and mock (which answers in the same wire format without the network)
        url = "mock://fixtures" if n == "mock" else openvault_url() + "/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "deck-studio"}
        key = openvault_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {"role": role, "messages": messages, "max_tokens": int(max_tokens),
                "service_id": SERVICE_ID}
    if schema:
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": "studio", "schema": schema}}
    if tools and run_tool:
        body["tools"] = [_function(t) for t in tools]
    # never a model name on the wire
    body.pop("model", None)
    msgs = body["messages"] = list(messages)
    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    turn = 0
    fixtures: list[str] = []
    while True:
        data = _mock_post(body, turn, fixtures) if n == "mock" else _post(url, headers, body)
        _add_usage(total, data)
        calls = _tool_calls(data) if body.get("tools") else []
        if not calls:
            break
        turn += 1
        if turn > max_turns + 1:
            raise ProviderError("the model kept fetching evidence and never wrote the answer")
        msgs.append({"role": "assistant", "content": _content_of(data), "tool_calls": calls})
        for c in calls:
            fn = c.get("function") or {}
            tool, inp = str(fn.get("name") or ""), _arguments(fn.get("arguments"))
            if on_tool:
                on_tool(tool, inp if isinstance(inp, dict) else {})
            if inp is None:
                text, err = "Your tool call arguments were not valid JSON; send the call again.", True
            elif turn > max_turns:
                text, err = "Tool budget used up: write the answer now from what you have.", True
            else:
                text, err = run_tool(tool, inp)
            msgs.append({"role": "tool", "tool_call_id": c.get("id") or "", "content": ("Error: " if err else "") + str(text)})
        if turn >= max_turns:
            msgs.append({"role": "user", "content": "That was the last tool round: write the full answer now, "
                                                    "with no more tool calls."})
    text = _text_of(data)
    if progress:
        progress(len(text))
    usage = {"model": role, "role": role, "provider": n, "kind": KIND[n], **total}
    if fixtures:
        usage["fixtures"] = fixtures
        usage["label"] = "SIMULATED" if any(f.endswith("[SIMULATED]") for f in fixtures) else "VERIFIED"
    if body.get("tools"):
        usage["tool_turns"] = turn
    return text, usage


# ---------------------------------------------------------------- mock: fixtures in the wire format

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
        if label not in LABELS:
            raise ProviderError(f"mock provider: fixture {f.name} has no label ({', '.join(LABELS)})")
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


# ---------------------------------------------------------------- claude-cli: this machine's Claude login, local only

CLI_SYSTEM = ("You are the model inside a deck studio. The message holds your full instructions under SYSTEM and the "
              "request under REQUEST. Follow them exactly and reply with the answer only.")


def _cli_complete(role: str, messages: list[dict], *, max_tokens: int, schema: dict | None, progress,
                  tools: list[dict] | None) -> tuple[str, dict]:
    """One `claude -p --output-format json` run with Claude Code's own tools off. The studio's instructions go in
    the message (long system prompts do not fit a Windows command line). Never --bare."""
    exe = cli_exe()
    system = "\n\n".join(str(m.get("content") or "") for m in messages if m.get("role") == "system")
    asks = "\n\n".join(str(m.get("content") or "") for m in messages if m.get("role") != "system")
    prompt = f"SYSTEM\n{system}\n\nREQUEST\n{asks}"
    if schema:
        prompt += "\n\nReply with one JSON object that follows this JSON schema and nothing else:\n" + json.dumps(schema)
    cmd = [exe, "-p", "--output-format", "json", "--tools", "", "--system-prompt", CLI_SYSTEM]
    assert "--bare" not in cmd
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout())
    except subprocess.TimeoutExpired:
        raise ProviderError(f"claude-cli timed out after {timeout():g} s") from None
    except OSError as e:
        raise ProviderError(f"claude-cli could not start ({type(e).__name__})") from None
    if r.returncode != 0:
        raise ProviderError(f"claude-cli failed (exit {r.returncode}): {(r.stderr or r.stdout or '').strip()[:200]}")
    try:
        data = json.loads(r.stdout)
    except ValueError:
        raise ProviderError("claude-cli did not print JSON (is --output-format json supported by this version?)") from None
    if not isinstance(data, dict) or data.get("is_error") or data.get("subtype") not in (None, "success"):
        why = (data.get("result") or data.get("subtype") or "error") if isinstance(data, dict) else "not an object"
        raise ProviderError(f"claude-cli returned an error: {str(why)[:200]}")
    text = data.get("result")
    if not isinstance(text, str) or not text.strip():
        raise ProviderError("claude-cli returned no text")
    if progress:
        progress(len(text))
    u = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    usage = {"model": role, "role": role, "provider": "claude-cli", "kind": "claude-cli",
             "input_tokens": int(u.get("input_tokens") or 0), "output_tokens": int(u.get("output_tokens") or 0),
             "cache_read_tokens": int(u.get("cache_read_input_tokens") or 0)}
    if tools:
        usage["note"] = "claude-cli runs no studio tools: this answer was written from the prompt alone"
    rec = os.environ.get(CLI_RECORD_ENV)
    if rec:   # a real reply, kept in the mock's wire format so a SIMULATED fixture can be checked against it
        d = Path(rec)
        d.mkdir(parents=True, exist_ok=True)
        k = len(list(d.glob("cli-*.json"))) + 1
        body = {"role": role, "messages": messages, "max_tokens": int(max_tokens)}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "studio", "schema": schema}}
        (d / f"cli-{k:03d}.json").write_text(json.dumps({
            "label": "VERIFIED-claude-cli", "match": {"role": role, "turn": 0, "contains": []}, "request": body,
            "response": {"id": f"chatcmpl-cli-{k:03d}", "object": "chat.completion", "created": 0, "model": "claude-cli",
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": usage["input_tokens"], "completion_tokens": usage["output_tokens"]}}},
            ensure_ascii=False, indent=1), encoding="utf-8")
    return text, usage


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


def _post(url: str, headers: dict, body: dict) -> dict:
    import httpx
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout(), connect=min(15.0, timeout()))) as c:
            r = c.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise ProviderError(f"the provider timed out after {timeout():g} s") from None
    except httpx.HTTPError:
        kind = "Cursor API" if use_cursor() else "OpenVault"
        raise ProviderError(f"cannot reach the {kind} (network or proxy)") from None
    if r.status_code < 300:
        try:
            data = r.json()
        except ValueError:
            raise ProviderError("the provider returned something that is not JSON") from None
        if not isinstance(data, dict):
            raise ProviderError("the provider returned something that is not a JSON object")
        return data
    raise ProviderError(_explain(r.status_code, _error_text(r)))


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
    kind = "Cursor API" if use_cursor() else "OpenVault"
    extra = f": {msg}" if msg else ""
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
