"""The one place Deck Studio calls a model.

Generation goes over HTTP to OpenVault (a role name, never a model name) or, when
DECK_STUDIO_CURSOR is exactly the digit 1, to the Cursor API over HTTP, or with a
key of your own to DeepSeek, Qwen or any OpenAI-compatible endpoint (provider.py).
No SDK. The credential comes from the environment (OPENVAULT_KEY / CURSOR_API_KEY /
DEEPSEEK_API_KEY / DASHSCOPE_API_KEY / DECK_STUDIO_LLM_*). When
the environment has none, the studio looks, in order, in a private file the user
writes once (~/.deck-studio/.env, or the file DECK_STUDIO_ENV names; lines of
NAME=value), in the checkout's own .env (git ignores it), and on Windows in the
user's saved environment variables. Only the names in ENV_NAMES are read.
DECK_STUDIO_ENV=off turns all of this off (the tests do). The value is never
stored elsewhere, logged, written to a deck or returned to the browser; the
browser only learns whether a key was found and where.

Three studio jobs, each mapped to an OpenVault role:
- understand: reads the request and the data, asks the few questions that change
  the deck. Default role ontology.
- write: writes and repairs the deck spec. Default role reason.
- review: the panel. Default role summarize.
DECK_STUDIO_MODEL / DECK_STUDIO_EFFORT set the write defaults (MODEL must be an
OpenVault role name; a leftover model id is ignored).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import provider

ENV_OFF = (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"
ENV_FILE = Path(os.environ.get("DECK_STUDIO_ENV") or Path.home() / ".deck-studio" / ".env")
REPO_ENV = Path(__file__).resolve().parents[2] / ".env"
ENV_NAMES = ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL",
             "CURSOR_API_KEY", "CURSOR_API_BASE", "PEXELS_API_KEY",
             "DECK_STUDIO_PROVIDER", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY",
             "DECK_STUDIO_LLM_BASE_URL", "DECK_STUDIO_LLM_KEY", "DECK_STUDIO_LLM_MODEL",
             "DECK_STUDIO_LLM_MAX_TOKENS",
             "ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "ASCEND_API_TIER",
             "DECK_STUDIO_LLM_FALLBACK", "DECK_STUDIO_LLM_VISION_MODEL", "DECK_STUDIO_LLM_PROXY",
             "DECK_STUDIO_KB_URL", "DECK_STUDIO_KB_TOKEN")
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

# "model" on a studio role is an OpenVault role name. A leftover model id is ignored.
_WRITE_ROLE = provider.clean_ov_role(os.environ.get("DECK_STUDIO_MODEL"), "reason")
EFFORT = os.environ.get("DECK_STUDIO_EFFORT", "high")
DEFAULTS = {
    "understand": {"model": provider.clean_ov_role(os.environ.get("DECK_STUDIO_UNDERSTAND_MODEL"), "ontology"),
                   "effort": os.environ.get("DECK_STUDIO_UNDERSTAND_EFFORT", "low")},
    "write": {"model": _WRITE_ROLE, "effort": EFFORT},
    "review": {"model": provider.clean_ov_role(os.environ.get("DECK_STUDIO_REVIEW_MODEL"), "summarize"),
               "effort": os.environ.get("DECK_STUDIO_REVIEW_EFFORT", "high")},
}
# Shown in Settings as the "model" list. Ids are OpenVault role names.
MODELS = [
    {"id": "ontology", "label": "Ontology", "note": "Structured JSON: understand the request"},
    {"id": "reason", "label": "Reason", "note": "Write and repair the deck"},
    {"id": "summarize", "label": "Summarize", "note": "Panel review"},
    {"id": "tool", "label": "Tool", "note": "Shorter replies"},
    {"id": "grain", "label": "Grain", "note": "Short classification"},
]
EFFORTS = [
    {"id": "low", "label": "Light"}, {"id": "medium", "label": "Balanced"}, {"id": "high", "label": "Deep"},
    {"id": "max", "label": "Max"},
]
# Keep MODEL as the write OpenVault role so older call sites that read model.MODEL still work.
MODEL = DEFAULTS["write"]["model"]


class ModelError(Exception):
    """A model call that did not produce a usable answer. The message is safe to show. nobody: no model answers now (provider.NobodyAnswers);
    then `again` is False, the same question at once is of no use."""

    def __init__(self, msg: str = "", nobody: "provider.NobodyAnswers | None" = None):
        super().__init__(msg)
        self.nobody, self.again = nobody, nobody is None


def available() -> bool:
    return provider.available()


def credential() -> dict:
    """Where the model credential came from: never the value."""
    name = provider.credential_name()
    src, where = None, None
    if name:
        s = _SOURCE.get(name)
        src = "windows" if s == "windows" else "file" if s else "environment"
        where = s if src == "file" else None
    return {"found": bool(name), "from": src, "file": where or str(ENV_FILE)}


def clean_role(role: str, value: dict | None) -> dict:
    d = dict(DEFAULTS[role])
    v = value or {}
    if v.get("model") in {m["id"] for m in MODELS} or v.get("model") in provider.OV_ROLES:
        d["model"] = v["model"]
    if v.get("effort") in {e["id"] for e in EFFORTS} | {"xhigh"}:
        d["effort"] = v["effort"]
    return d


def info(settings: dict | None = None) -> dict:
    s = settings or {}
    roles = {r: clean_role(r, s.get(r)) for r in DEFAULTS}
    return {"available": available(), "model": roles["write"]["model"] if available() else None,
            "effort": roles["write"]["effort"], "roles": roles, "models": MODELS, "efforts": EFFORTS,
            "credential": credential(), "provider": provider.which(), "provider_label": provider.label(),
            "llm_model": provider.direct_model() if available() else None}


def start_line() -> str:
    """The model in one line for the window that starts the studio: who writes, or what to do."""
    i = info()
    if i["available"]:
        return "model: " + " · ".join(x for x in (i["provider_label"], i["llm_model"]) if x)
    return "no model yet: paste your Ascend key on the page" if i["provider"] == "ascend" else f"no model: {provider.missing_message()}"


def ask(system: str, user, *, model: str | None = None, effort: str | None = None, max_tokens: int = 64000,
        progress=None, schema: dict | None = None, tools: list[dict] | None = None, run_tool=None, on_tool=None,
        max_turns: int = 6) -> tuple[str, dict]:
    """One HTTP request, or with `tools` a short loop of them. `user` is text or a list of content blocks
    (text; pictures become a note). Returns (text, usage). `model` is an OpenVault role name; a leftover
    model id is ignored.

    With `tools` and `run_tool(name, input) -> (text, is_error)`, the model may fetch what it needs in batches
    (several tool calls per turn, up to `max_turns` turns) before it answers; `on_tool(name, input)` reports
    each call as it starts. The provider sends them as OpenAI-shaped functions."""
    if not available():
        raise ModelError(provider.missing_message())
    from . import prompts
    prompts.log_call(system, user)
    role = provider.clean_ov_role(model, MODEL)
    try:
        text, usage = provider.complete(role, _messages(system, user), max_tokens=max_tokens, schema=schema,
                                        progress=progress, tools=tools if run_tool else None, run_tool=run_tool,
                                        on_tool=on_tool, max_turns=max_turns)
    except provider.ProviderError as e:
        raise ModelError(str(e), provider.nobody(e)) from None
    return text, usage


def see(prompt: str, images: list[str], *, system: str = "", max_tokens: int = 4096) -> tuple[str, dict]:
    """Ask the vision model about pictures (data: URIs). Raises ModelError when there is none."""
    try:
        return provider.see(prompt, images, system=system, max_tokens=max_tokens)
    except provider.ProviderError as e:
        raise ModelError(str(e), provider.nobody(e)) from None


def _messages(system: str, user) -> list[dict]:
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": _user_text(user)})
    return msgs


def _user_text(user) -> str:
    if isinstance(user, str):
        return user
    if not isinstance(user, list):
        return str(user or "")
    parts = []
    for block in user:
        if isinstance(block, str):
            parts.append(block)
            continue
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text":
            parts.append(str(block.get("text") or ""))
        elif kind in ("image", "image_url"):
            parts.append("[image omitted: the provider call is text only]")
        else:
            t = block.get("text")
            if t:
                parts.append(str(t))
    return "\n".join(p for p in parts if p)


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
