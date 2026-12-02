"""HTTP provider for Deck Studio generation.

OpenVault (default): POST {OPENVAULT_URL}/v1/chat/completions with a role name,
never a model name. Cursor: the same OpenAI-shaped path when DECK_STUDIO_CURSOR
is exactly the digit 1 (no strip, no true/yes/01). httpx only; no SDK.

The request never includes a model field. Secrets stay in the Authorization
header and are never logged, stored or returned.
"""
from __future__ import annotations

import json
import os
from typing import Any

# OpenVault FreeRoute roles. escalate is the Claude opt-in rung: Studio never sends it.
OV_ROLES = ("sql", "tool", "reason", "summarize", "grain", "ontology")
CURSOR_FLAG = "DECK_STUDIO_CURSOR"
DEFAULT_OV_URL = "http://127.0.0.1:5000"
DEFAULT_CURSOR_BASE = "https://api.cursor.com/v1"
SERVICE_ID = "deck-studio"


class ProviderError(Exception):
    """A provider call that did not produce a usable answer. Safe to show."""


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
    if use_cursor():
        return bool(cursor_key())
    return bool(openvault_key() or os.environ.get("OPENVAULT_URL") or os.environ.get("OPENVAULT_BASE_URL"))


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
    if not available():
        raise ProviderError(missing_message())
    role = clean_ov_role(role, "reason")
    if use_cursor():
        url = cursor_base() + "/chat/completions"
        headers = {"Authorization": f"Bearer {cursor_key()}",
                   "Content-Type": "application/json", "User-Agent": "deck-studio"}
        body: dict[str, Any] = {"messages": messages, "max_tokens": int(max_tokens)}
    else:
        url = openvault_url() + "/v1/chat/completions"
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
    while True:
        data = _post(url, headers, body)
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
    if progress:
        progress(len(text))
    usage = {"model": role, "role": role, "provider": "cursor" if use_cursor() else "openvault", **total}
    if body.get("tools"):
        usage["tool_turns"] = turn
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
        with httpx.Client(timeout=httpx.Timeout(900.0, connect=15.0)) as c:
            r = c.post(url, json=body, headers=headers)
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
