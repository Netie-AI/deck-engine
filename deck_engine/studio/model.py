"""The one place Deck Studio calls a model.

The key comes from the environment (ANTHROPIC_API_KEY, or any credential the Anthropic SDK
resolves). When the environment has none, the studio looks, in order, in a private file the user
writes once (~/.deck-studio/.env, or the file DECK_STUDIO_ENV names; lines of NAME=value), in the
checkout's own .env (git ignores it), and on Windows in the user's saved environment variables
(System Properties or setx write them to HKCU\\Environment, which an app started earlier does not
see). Only the names in ENV_NAMES are read. DECK_STUDIO_ENV=off turns all of this off (the tests do).
The value is never stored elsewhere, logged, written to a deck or returned to the browser; the
browser only learns whether a key was found and where.

Three roles, each with its own model and effort, chosen in the studio's settings:
- understand: reads the request, the data and any reference slides, maps form-like sheets, asks
  the few questions that change the deck. Default Opus 5.5 at low effort: quick and sharp.
- write: writes and repairs the deck spec. Default Sonnet 5.5 at high effort: fast, near-Opus quality.
- review: the panel. Reads the finished deck as a strict review panel (a probation defence, a board)
  and returns a score, the questions it would ask and the fixes. Default Opus 5.5 at high effort.
DECK_STUDIO_MODEL / DECK_STUDIO_EFFORT set the write defaults, DECK_STUDIO_UNDERSTAND_MODEL /
DECK_STUDIO_UNDERSTAND_EFFORT the understand ones.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ENV_OFF = (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"
ENV_FILE = Path(os.environ.get("DECK_STUDIO_ENV") or Path.home() / ".deck-studio" / ".env")
REPO_ENV = Path(__file__).resolve().parents[2] / ".env"
ENV_NAMES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "PEXELS_API_KEY", "CURSOR_API_KEY")
_SOURCE: dict[str, str] = {}     # name -> where it was found: a file path or "windows". Never the value.


def load_env_file(path: Path | None = None) -> list[str]:
    """Set the allowed names from a private .env file when the environment lacks them. Returns the
    names it set (never the values)."""
    f = path or ENV_FILE
    try:
        lines = f.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    done = []
    for ln in lines:
        m = re.match(r"\s*(?:export\s+|set\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*?)\s*$", ln)
        if not m or m.group(1) not in ENV_NAMES or os.environ.get(m.group(1)):
            continue
        v = m.group(2)
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        if v:
            os.environ[m.group(1)] = v
            _SOURCE[m.group(1)] = str(f)
            done.append(m.group(1))
    return done


def load_user_env() -> list[str]:
    """Windows keeps saved environment variables (System Properties, setx) in the registry: the
    user's in HKCU\\Environment, the machine's under Session Manager. An app started before they were
    saved does not see them, so read the allowed names from there, the user's first."""
    if os.name != "nt":
        return []
    import winreg
    done = []
    for root, sub in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (getattr(winreg, "HKEY_LOCAL_MACHINE", None), r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        if root is None:
            continue
        try:
            key = winreg.OpenKey(root, sub)
        except OSError:
            continue
        with key:
            for n in ENV_NAMES:
                if os.environ.get(n):
                    continue
                try:
                    v, _ = winreg.QueryValueEx(key, n)
                except OSError:
                    continue
                if isinstance(v, str) and v.strip():
                    os.environ[n] = v.strip()
                    _SOURCE[n] = "windows"
                    done.append(n)
    return done


def load_env() -> list[str]:
    if ENV_OFF:
        return []
    return load_env_file(ENV_FILE) + load_env_file(REPO_ENV) + load_user_env()


load_env()

MODEL = os.environ.get("DECK_STUDIO_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("DECK_STUDIO_EFFORT", "high")
DEFAULTS = {
    "understand": {"model": os.environ.get("DECK_STUDIO_UNDERSTAND_MODEL", "claude-opus-5-5"),
                   "effort": os.environ.get("DECK_STUDIO_UNDERSTAND_EFFORT", "low")},
    "write": {"model": MODEL, "effort": EFFORT},
    "review": {"model": os.environ.get("DECK_STUDIO_REVIEW_MODEL", "claude-opus-5-5"),
               "effort": os.environ.get("DECK_STUDIO_REVIEW_EFFORT", "high")},
}
MODELS = [
    {"id": "claude-opus-5-5", "label": "Opus 5.5", "note": "Best balance of quality and speed"},
    {"id": "claude-sonnet-5-5", "label": "Sonnet 5.5", "note": "Faster and cheaper, very capable"},
    {"id": "claude-haiku-5-5", "label": "Haiku 5.5", "note": "Fastest, for quick drafts"},
    {"id": "claude-fable-5-2", "label": "Fable 5.2", "note": "Most capable, slowest and dearest"},
]
EFFORTS = [
    {"id": "low", "label": "Light"}, {"id": "medium", "label": "Balanced"}, {"id": "high", "label": "Deep"},
    {"id": "max", "label": "Max"},
]
# On a policy decline the API re-runs the request on a fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
NO_FALLBACK = ("claude-haiku",)   # these reject the fallbacks parameter


class ModelError(Exception):
    """A model call that did not produce a usable answer. The message is safe to show."""


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def credential() -> dict:
    """Where the model credential came from: never the value."""
    names = [n for n in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN") if os.environ.get(n)]
    src, where = None, None
    if names:
        s = _SOURCE.get(names[0])
        src = "windows" if s == "windows" else "file" if s else "environment"
        where = s if src == "file" else None
    return {"found": bool(names), "from": src, "file": where or str(ENV_FILE)}


def clean_role(role: str, value: dict | None) -> dict:
    d = dict(DEFAULTS[role])
    v = value or {}
    if v.get("model") in {m["id"] for m in MODELS} or (isinstance(v.get("model"), str) and v["model"].startswith("claude-")
                                                        and re.fullmatch(r"[a-z0-9.\-]{6,60}", v["model"])):
        d["model"] = v["model"]
    if v.get("effort") in {e["id"] for e in EFFORTS} | {"xhigh"}:
        d["effort"] = v["effort"]
    return d


def info(settings: dict | None = None) -> dict:
    s = settings or {}
    roles = {r: clean_role(r, s.get(r)) for r in DEFAULTS}
    return {"available": available(), "model": roles["write"]["model"] if available() else None,
            "effort": roles["write"]["effort"], "roles": roles, "models": MODELS, "efforts": EFFORTS,
            "credential": credential()}


def ask(system: str, user, *, model: str | None = None, effort: str | None = None, max_tokens: int = 64000,
        progress=None, schema: dict | None = None, tools: list[dict] | None = None, run_tool=None, on_tool=None,
        max_turns: int = 6) -> tuple[str, dict]:
    """One streamed request, or with `tools` an agentic loop. `user` is text or a list of content blocks
    (text and images). Returns (text, usage). `progress(chars)` is called as text arrives. With `schema`,
    the reply is constrained to that JSON schema.

    With `tools` and `run_tool(name, input) -> (text, is_error)`, the model may fetch what it needs in batches
    (several tool calls per turn, up to `max_turns` turns) before it answers; `on_tool(name, input)` reports
    each call as it starts. The first user turn is cached, so each round re-reads it from the cache."""
    if not available():
        raise ModelError("no model key: set ANTHROPIC_API_KEY in the environment that starts the studio")
    import anthropic

    model = model or MODEL
    client = anthropic.Anthropic(max_retries=3, timeout=900)
    cfg: dict = {"effort": effort or EFFORT}
    if schema:
        cfg["format"] = {"type": "json_schema", "schema": schema}
    content = user if isinstance(user, list) else [{"type": "text", "text": user}]
    messages: list[dict] = [{"role": "user", "content": content}]
    args = dict(model=model, max_tokens=max_tokens, output_config=cfg,
                # the skill pack is ~9k tokens and the same on every call: cache it
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages)
    if tools and run_tool:
        # a custom gateway may reject the field; the real API streams tool input as it is written
        eager = not os.environ.get("ANTHROPIC_BASE_URL")
        args["tools"] = [{**t, "eager_input_streaming": True} if eager else dict(t) for t in tools]
        last = dict(content[-1])
        last["cache_control"] = {"type": "ephemeral"}
        messages[0] = {"role": "user", "content": content[:-1] + [last]}

    def run(stream_cm):
        with stream_cm as stream:
            n = 0
            for event in stream:
                if event.type == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                    n += len(event.delta.text)
                    if progress:
                        progress(n)
            return stream.get_final_message()

    fallback = [not model.startswith(NO_FALLBACK)]

    def call():
        if fallback[0]:
            try:
                return run(client.beta.messages.stream(**args, betas=[FALLBACK_BETA], fallbacks="default"))
            except anthropic.BadRequestError as e:
                # an account, model or proxy without the fallback beta: the same request without it
                if not re.search(r"fallback|beta", _short(e), re.I):
                    raise
                fallback[0] = False
        return run(client.messages.stream(**args))

    total = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}
    try:
        turn = 0
        while True:
            try:
                msg = call()
            except ValueError as e:   # tool input the SDK could not parse at all
                if not args.get("tools") or turn >= max_turns:
                    raise ModelError(f"the model returned input that could not be read ({str(e)[:80]})") from None
                turn += 1
                messages.append({"role": "user", "content": [{"type": "text", "text": "Your last tool call was not valid JSON; send it again."}]})
                continue
            u = msg.usage
            total["input_tokens"] += u.input_tokens
            total["output_tokens"] += u.output_tokens
            total["cache_read_tokens"] += getattr(u, "cache_read_input_tokens", 0) or 0
            total["cache_write_tokens"] += getattr(u, "cache_creation_input_tokens", 0) or 0
            uses = [b for b in msg.content if b.type == "tool_use"]
            if msg.stop_reason != "tool_use" or not uses or not run_tool:
                break   # the answer, a refusal or a cut-off: handled below
            turn += 1
            messages.append({"role": "assistant", "content": msg.content})
            results = []
            for b in uses:
                if on_tool:
                    on_tool(b.name, b.input)
                if turn > max_turns:
                    text, err = "Tool budget used up: write the answer now from what you have.", True
                else:
                    text, err = run_tool(b.name, b.input)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": text, **({"is_error": True} if err else {})})
            if turn >= max_turns:
                results.append({"type": "text", "text": "That was the last tool round: write the full answer now, with no more tool calls."})
            messages.append({"role": "user", "content": results})
            if turn > max_turns + 1:
                raise ModelError("the model kept fetching evidence and never wrote the answer")
    except anthropic.AuthenticationError:
        raise ModelError("the model API refused the key (401); check ANTHROPIC_API_KEY") from None
    except anthropic.PermissionDeniedError:
        raise ModelError(f"the key may not use {model} (403); pick another model in Settings") from None
    except anthropic.NotFoundError:
        raise ModelError(f"model '{model}' was not found (404); pick another model in Settings") from None
    except anthropic.RateLimitError:
        raise ModelError("the model API is rate limiting this key (429); try again in a minute") from None
    except anthropic.BadRequestError as e:
        raise ModelError(f"the model API rejected the request (400): {_short(e)}") from None
    except anthropic.APIStatusError as e:
        raise ModelError(f"the model API failed ({e.status_code}); try again") from None
    except anthropic.APIConnectionError:
        raise ModelError("cannot reach the model API (network or proxy)") from None
    if msg.stop_reason == "refusal":
        raise ModelError("the model declined this request")
    text = "".join(b.text for b in msg.content if b.type == "text")
    if msg.stop_reason == "max_tokens":
        raise ModelError("the answer was cut off at the output limit; shorten the request or send less data")
    usage = {"model": msg.model, **total}
    if args.get("tools"):
        usage["tool_turns"] = sum(1 for m in messages if m["role"] == "assistant")
    return text, usage


def _short(e) -> str:
    m = getattr(e, "message", "") or str(e)
    return m[:200]


FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


def json_from(text: str) -> dict:
    """The JSON object in a reply: no fence, no prose around it."""
    t = FENCE.sub("", text.strip())
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a:
        raise ModelError("the model did not return a JSON object")
    try:
        return json.loads(t[a:b + 1])
    except json.JSONDecodeError as e:
        raise ModelError(f"the model returned broken JSON ({e.msg} at character {e.pos})") from None
