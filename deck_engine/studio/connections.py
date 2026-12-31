"""Providers and models set in the studio's own Settings page, so nobody has to edit an env file.

Like the provider screen in GDE Claw: pick a provider (Ascend Model Plaza, DeepSeek, Qwen or any
OpenAI-compatible endpoint), give its base URL and key, list its models (id and max output tokens),
test the connection, and make one the active provider.

Where things live (all on this computer, nothing in the repo):
- STORE/providers.json: base URLs, model lists, which one is active, proxy. Never a key.
- the key: one line NAME=value in the private file the studio already reads at start
  (~/.deck-studio/.env, model.ENV_FILE), written with owner-only permissions where the OS has them.
  The browser sends it once; it is never returned, logged or written to a deck. The page only learns
  whether a key is set.

apply() turns the saved choice into the DECK_STUDIO_* settings provider.py reads, for this process.
A computer with no providers.json keeps working from its environment exactly as before.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import provider

# One entry per kind. key: the name the key is saved under (provider.py reads it).
KINDS = {
    "ascend": {"label": "Ascend Model Plaza", "key": "ASCEND_API_KEY", "note": "Huawei intranet, W3 key from models.ascend.huawei.com. The only one for company content."},
    "deepseek": {"label": "DeepSeek", "key": "DEEPSEEK_API_KEY", "note": "api.deepseek.com, your own key."},
    "qwen": {"label": "Qwen (Alibaba Model Studio)", "key": "DASHSCOPE_API_KEY", "note": "DashScope compatible mode, your own key."},
    "custom": {"label": "OpenAI-compatible", "key": "DECK_STUDIO_LLM_KEY", "note": "Any /v1/chat/completions endpoint: a gateway, vLLM, Ollama."},
}
# what a model is for. Only chat models write decks; the others are kept so the list matches the plaza.
TYPES = ("chat", "image", "video", "speech", "asr", "embedding")
MODEL_ID = re.compile(r"^[A-Za-z0-9._:/@+\-]{1,120}$")
URL = re.compile(r"^https?://[^\s'\"<>]{3,300}$")
SET_BY_PAGE = ("DECK_STUDIO_PROVIDER", "DECK_STUDIO_LLM_BASE_URL", "DECK_STUDIO_LLM_MODEL", "DECK_STUDIO_LLM_MAX_TOKENS",
               "DECK_STUDIO_LLM_FALLBACK", "DECK_STUDIO_LLM_VISION_MODEL", "DECK_STUDIO_LLM_PROXY", "ASCEND_API_TIER",
               "DECK_STUDIO_KEY_REACH", "DECK_STUDIO_ROUTE_FAST", "DECK_STUDIO_ROUTE_STRONG", "DECK_STUDIO_ROUTE_VISION")
AUTO = ("reach", "routes", "checked", "picked", "found", "tried")      # what autoconnect.py found; never sent by the page


class ConfigError(ValueError):
    """`zh`: the same line in Chinese, for the pages that speak it."""

    def __init__(self, en: str, zh: str = ""):
        super().__init__(en)
        self.zh = zh


def path(store: Path) -> Path:
    return store / "providers.json"


def preset(kind: str) -> dict:
    d = provider.DIRECT[kind]
    models = [m for m in [d["model"], *d["fallback"], d["vision"]] if m]
    return {"kind": kind, "base": d["base"], "proxy": bool(d["proxy"]),
            "models": [{"id": m, "max_tokens": d["cap"], "type": "chat"} for m in dict.fromkeys(models)],
            "model": d["model"], "vision": d["vision"], "fallback": list(d["fallback"])}


def load(store: Path) -> dict:
    try:
        cfg = json.loads(path(store).read_text("utf-8"))
    except (OSError, ValueError):
        cfg = {}
    saved = {p.get("kind"): p for p in cfg.get("providers", []) if p.get("kind") in KINDS}
    return {"active": cfg.get("active") if cfg.get("active") in KINDS else None,
            "providers": [saved.get(k) or preset(k) for k in KINDS], "saved": bool(cfg)}


def clean(p: dict) -> dict:
    """Check one provider from the page. Raises ConfigError with a line a person can act on."""
    kind = p.get("kind")
    if kind not in KINDS:
        raise ConfigError(f"unknown provider kind {str(kind)[:20]!r}")
    base = str(p.get("base") or "").strip().rstrip("/")
    if not URL.match(base):
        raise ConfigError(f"{KINDS[kind]['label']}: base URL must start with http:// or https://")
    models = []
    for m in p.get("models") or []:
        mid = str((m or {}).get("id") or "").strip()
        if not mid:
            continue
        if not MODEL_ID.match(mid):
            raise ConfigError(f"model id {mid[:40]!r} has characters a model id never has")
        try:
            mt = int((m or {}).get("max_tokens") or 32768)
        except (TypeError, ValueError):
            raise ConfigError(f"{mid}: max output tokens must be a number") from None
        if not 256 <= mt <= 1_000_000:
            raise ConfigError(f"{mid}: max output tokens must be between 256 and 1000000")
        typ = str((m or {}).get("type") or "chat")
        if typ not in TYPES:
            raise ConfigError(f"{mid}: type must be one of {', '.join(TYPES)}")
        if mid not in [x["id"] for x in models]:
            models.append({"id": mid, "max_tokens": mt, "type": typ})
    if len(models) > 40:
        raise ConfigError("at most 40 models per provider")
    ids = [m["id"] for m in models if m["type"] == "chat"]   # decks need a chat model
    model = str(p.get("model") or "").strip() or (ids[0] if ids else "")
    if model and model not in ids:
        raise ConfigError(f"default model {model!r} is not a chat model in the list")
    vision = str(p.get("vision") or "").strip()
    if vision and vision not in ids:
        raise ConfigError(f"picture model {vision!r} is not in the model list")
    fallback = [m for m in (p.get("fallback") or []) if m in ids and m != model]
    return {"kind": kind, "base": base, "proxy": bool(p.get("proxy")), "models": models, "model": model,
            "vision": vision, "fallback": fallback}


def save(store: Path, active: str | None, providers: list[dict], auto: dict | None = None) -> dict:
    """auto: {kind: findings of autoconnect}. Without it a save comes from the page: a changed choice is the person's own."""
    if active is not None and active not in KINDS:
        raise ConfigError(f"unknown active provider {str(active)[:20]!r}")
    got = {p["kind"]: p for p in (clean(p) for p in providers)}
    cur = load(store)
    for p in cur["providers"]:
        new = got.get(p["kind"])
        if new is None:
            continue
        if auto and p["kind"] in auto:
            new.update(auto[p["kind"]])
        elif new["base"] == p["base"]:      # same address: what was found about it still holds
            new.update({a: p[a] for a in AUTO if a in p})
            if (new["model"], new["vision"], new["fallback"]) != (p.get("model"), p.get("vision"), p.get("fallback")):
                new["picked"] = "hand"
    merged = [got.get(p["kind"], p) for p in cur["providers"]]
    act = next((p for p in merged if p["kind"] == active), None)
    if act and (not act.get("model") or not act.get("base")):
        raise ConfigError(f"{KINDS[active]['label']} needs a base URL and a model before it can be used")
    path(store).parent.mkdir(parents=True, exist_ok=True)
    tmp = path(store).with_suffix(".tmp")
    tmp.write_text(json.dumps({"active": active, "providers": merged}, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path(store))
    cfg = load(store)
    apply(cfg)
    return cfg


def apply(cfg: dict) -> None:
    """Make the active provider the one provider.py uses, in this process. No active provider: leave the
    environment as it was (a computer set up with env variables keeps working)."""
    if not cfg.get("active"):
        return
    p = next(x for x in cfg["providers"] if x["kind"] == cfg["active"])
    d = provider.DIRECT[p["kind"]]
    os.environ["DECK_STUDIO_PROVIDER"] = p["kind"]
    if p["base"] and p["base"] != d["base"]:
        os.environ["DECK_STUDIO_LLM_BASE_URL"] = p["base"]
    else:
        os.environ.pop("DECK_STUDIO_LLM_BASE_URL", None)
    if p.get("model"):
        os.environ["DECK_STUDIO_LLM_MODEL"] = p["model"]
        cap = next((m["max_tokens"] for m in p["models"] if m["id"] == p["model"]), d["cap"])
        os.environ["DECK_STUDIO_LLM_MAX_TOKENS"] = str(cap)
    os.environ["DECK_STUDIO_LLM_FALLBACK"] = ",".join(p.get("fallback") or [])
    if p.get("vision"):
        os.environ["DECK_STUDIO_LLM_VISION_MODEL"] = p["vision"]
    else:
        os.environ.pop("DECK_STUDIO_LLM_VISION_MODEL", None)
    os.environ["DECK_STUDIO_LLM_PROXY"] = "1" if p.get("proxy") else "0"
    for r in ("fast", "strong", "vision"):
        m = (p.get("routes") or {}).get(r)
        if m and m in [x["id"] for x in p["models"]]:
            os.environ[f"DECK_STUDIO_ROUTE_{r.upper()}"] = m
    if p.get("reach"):
        os.environ["DECK_STUDIO_KEY_REACH"] = json.dumps(p["reach"])
        if os.environ.get("ASCEND_API_TIER") == "KEY":
            os.environ.pop("ASCEND_API_TIER")       # set by this page before the keys were looked at
        return
    os.environ.pop("DECK_STUDIO_KEY_REACH", None)
    if p["kind"] == "ascend" and os.environ.get("ASCEND_API_KEY"):
        os.environ["ASCEND_API_TIER"] = "KEY"   # the key saved here wins over older tier keys


def key_set(kind: str) -> bool:
    if kind == "ascend":
        return bool(provider._ascend_key_name())
    return bool(os.environ.get(KINDS[kind]["key"]))


def set_env(env_file: Path, name: str, value: str) -> None:
    """Write (or with an empty value, remove) one NAME=value line in the private env file, owner-only,
    and set it in this process. Only names the studio reads at start (model.ENV_NAMES)."""
    from . import model
    if name not in model.ENV_NAMES:
        raise ConfigError(f"{name} is not a studio setting")
    value = (value or "").strip()
    if any(c in value for c in "\r\n\0") or len(value) > 4000:
        raise ConfigError("that value has line breaks or is too long")
    env_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = env_file.read_text("utf-8-sig").splitlines()
    except OSError:
        lines = []
    pat = re.compile(rf"\s*(?:export\s+|set\s+)?{name}\s*=")
    lines = [ln for ln in lines if not pat.match(ln)]
    if value:
        lines.append(f"{name}={value}")
    tmp = env_file.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    tmp.replace(env_file)
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


def set_kb(env_file: Path, url: str | None, token: str | None) -> None:
    """Huawei-KB link for the studio's KB picker: the hub's tailnet URL and its library token."""
    if url is not None:
        url = url.strip().rstrip("/")
        if url and not URL.match(url):
            raise ConfigError("KB address must start with http:// or https://")
        set_env(env_file, "DECK_STUDIO_KB_URL", url)
    if token is not None and (token.strip() or not url):
        set_env(env_file, "DECK_STUDIO_KB_TOKEN", token)


def set_key(env_file: Path, kind: str, key: str, slot: str = "") -> bool:
    """Save (or with an empty key, remove) the provider's key in the private env file and this process.
    Returns whether a key is now set. The value is never returned or logged."""
    if kind not in KINDS:
        raise ConfigError("unknown provider")
    key = (key or "").strip()
    if len(key) > 4000 or any(c in key for c in "\r\n\0"):
        raise ConfigError("that does not look like an API key")
    if slot and kind == "ascend":           # one of the person's three plaza keys: max, def, free
        name = f"ASCEND_API_{slot.upper()}"
        if name not in provider.DIRECT["ascend"]["keys"]:
            raise ConfigError("the plaza keys are max, def and free")
        set_env(env_file, name, key)
        return key_set(kind)
    set_env(env_file, KINDS[kind]["key"], key)
    if key and kind == "ascend":
        os.environ["ASCEND_API_TIER"] = "KEY"
    return key_set(kind)


def _key_for(kind: str) -> str:
    if kind == "ascend":
        n = provider._ascend_key_name()
        return os.environ.get(n, "") if n else ""
    return os.environ.get(KINDS[kind]["key"], "")


def _redact(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text


def test(p: dict, model_id: str | None = None, timeout: float = 25.0) -> dict:
    """One tiny chat completion against the provider as configured on the page (saved or not).
    Returns ok, ms, model and a short reply or the error a person can act on. Never the key."""
    import httpx
    p = clean(p)
    mid = (model_id or p["model"] or "").strip()
    if not mid:
        return {"ok": False, "error": "add a model first"}
    key = _key_for(p["kind"])
    if not key and p["kind"] != "custom":
        return {"ok": False, "error": "no key saved for this provider yet"}
    cap = next((m["max_tokens"] for m in p["models"] if m["id"] == mid), 256)
    headers = {"Content-Type": "application/json", "User-Agent": "deck-studio"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": mid, "messages": [{"role": "user", "content": "Reply with the word ok."}], "max_tokens": min(64, cap)}
    t = time.monotonic()
    try:
        with httpx.Client(timeout=timeout, trust_env=p["proxy"]) as c:
            r = c.post(p["base"] + "/chat/completions", json=body, headers=headers)
    except httpx.TimeoutException:
        return {"ok": False, "model": mid, "error": f"no answer in {int(timeout)} s: the network or proxy blocks it"
                + ("" if p["proxy"] else " (proxy is off for this provider)")}
    except httpx.HTTPError as e:
        return {"ok": False, "model": mid, "error": _redact(f"cannot reach {p['base']}: {type(e).__name__}", key)}
    ms = int((time.monotonic() - t) * 1000)
    if r.status_code != 200:
        msg = _redact(r.text[:300], key)
        hint = {401: "the key is wrong or expired", 403: "the key has no access to this model",
                404: "wrong base URL or model id", 429: "rate limit or no balance"}.get(r.status_code, "")
        if "channel" in msg or "渠道" in msg:
            hint = "this model is not in your key's group: pick another model"
        return {"ok": False, "model": mid, "ms": ms, "status": r.status_code, "error": (hint + ": " if hint else "") + msg}
    try:
        data = r.json()
        reply = (data["choices"][0]["message"].get("content") or "").strip()
    except (ValueError, KeyError, IndexError, TypeError):
        return {"ok": False, "model": mid, "ms": ms, "error": "the endpoint answered, but not in the OpenAI chat shape"}
    return {"ok": True, "model": mid, "ms": ms, "reply": _redact(reply[:80], key)}


def list_models(p: dict, timeout: float = 15.0) -> list[str]:
    """GET {base}/models (OpenAI shape). Empty when the endpoint has no such list."""
    import httpx
    p = clean({**p, "models": p.get("models") or [], "model": "", "vision": "", "fallback": []})
    key = _key_for(p["kind"])
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with httpx.Client(timeout=timeout, trust_env=p["proxy"]) as c:
            r = c.get(p["base"] + "/models", headers=headers)
        ids = [str(m.get("id")) for m in r.json().get("data", []) if isinstance(m, dict) and m.get("id")]
    except Exception:
        return []
    return sorted(i for i in dict.fromkeys(ids) if MODEL_ID.match(i))[:200]


def add_external(store: Path, env_file: Path, base: str, key: str = "", use: bool = False) -> dict:
    """Paste a base URL and key: fetch GET {base}/models, save as custom, keep Ascend active unless use.
    The key is written to the private env file and never returned."""
    from . import autoconnect
    base = str(base or "").strip().rstrip("/")
    if not URL.match(base):
        raise ConfigError("base URL must start with http:// or https://")
    key = (key or "").strip()
    if key:
        set_key(env_file, "custom", key)
    listed, err = autoconnect.listing(base, key or _key_for("custom"), True)
    if not listed:
        # some local servers have no /models: keep a typed id if the env already has one
        mid = (os.environ.get("DECK_STUDIO_LLM_MODEL") or "").strip()
        if not mid:
            w = autoconnect.why(err or "empty", "custom")
            raise ConfigError(w["en"], w["zh"])
        listed = [{"id": mid, "endpoints": [], "context": None}]
    chat = [m["id"] for m in listed if autoconnect.typ(m, set()) == "chat"] or [m["id"] for m in listed]
    chat = chat[:40]
    main = chat[0]
    entry = {"kind": "custom", "base": base, "proxy": True,
             "models": [{"id": i, "max_tokens": 16384, "type": "chat"} for i in chat],
             "model": main, "vision": "", "fallback": chat[1:4]}
    cur = load(store)
    active = "custom" if use else (cur.get("active") or "ascend")
    providers = [entry if p["kind"] == "custom" else {k: p[k] for k in ("kind", "base", "proxy", "models", "model", "vision", "fallback") if k in p}
                 for p in cur["providers"]]
    # keep AUTO fields by saving through save() which merges them
    save(store, active, providers)
    pub = public(store)
    return {"ok": True, "models": chat, "model": main, "active": pub["active"], "using": pub["using"],
            "state": pub}


def public(store: Path) -> dict:
    cfg = load(store)
    out = []
    for p in cfg["providers"]:
        k = KINDS[p["kind"]]
        out.append({**p, "label": k["label"], "note": k["note"], "key_name": k["key"], "key_set": key_set(p["kind"]),
                    "default_base": provider.DIRECT[p["kind"]]["base"],
                    **({"slots": {s: bool(os.environ.get(f"ASCEND_API_{s.upper()}")) for s in ("max", "def", "free", "key")}} if p["kind"] == "ascend" else {})})
    return {"active": cfg["active"], "providers": out, "env_file": str(_env_file()),
            "using": provider.which(), "available": provider.available()}


def _env_file() -> Path:
    from . import model
    return model.ENV_FILE


# ------------------------------------------------------------------ paste a curl
_CURL_URL = re.compile(r"https?://[^\s'\"\\]+")
_SUFFIX = re.compile(r"/(chat/completions|completions|images/generations|images/edits|audio/speech|audio/transcriptions|embeddings)/?$")
_MODEL = re.compile(r"[\"']model[\"']\s*:\s*[\"']([^\"']+)[\"']")
_BEARER = re.compile(r"Authorization:\s*Bearer\s+([^\s'\"\\]+)", re.I)


def model_type(model: str, endpoint: str) -> str:
    m = model.lower()
    if "images" in endpoint or re.search(r"(^|[-_])(image|img|sd|flux|wanx)([-_.]|$)", m):
        return "image"
    if "audio/speech" in endpoint or "tts" in m:
        return "speech"
    if "transcriptions" in endpoint or "asr" in m or "whisper" in m:
        return "asr"
    if "embeddings" in endpoint or "embed" in m or "bge" in m:
        return "embedding"
    if "video" in endpoint or re.search(r"video|hailuo|sora|kling|veo|minimax-h\d|(^|[-_])(wan[\d.]*|t2v|i2v)([-_.]|$)", m):
        return "video"
    return "chat"


def kind_for(base: str) -> str:
    host = base.split("://", 1)[-1].split("/", 1)[0].lower()
    for kind in ("ascend", "deepseek", "qwen"):
        if host == provider.DIRECT[kind]["base"].split("://", 1)[-1].split("/", 1)[0]:
            return kind
    if "dashscope" in host:
        return "qwen"
    return "custom"


def parse_curls(text: str) -> list[dict]:
    """Every `curl ...` the model plaza (or any OpenAI-compatible site) shows: base URL, endpoint, model, type,
    and whether a real key (not $NEW_API_KEY) is in it. The key itself is not returned."""
    out = []
    for chunk in re.split(r"(?=\bcurl\s)", text or ""):
        url = _CURL_URL.search(chunk)
        mdl = _MODEL.search(chunk)
        if not url or not mdl or not chunk.lstrip().startswith("curl"):
            continue
        u = url.group(0).rstrip("/")
        sfx = _SUFFIX.search(u)
        base, endpoint = (u[:sfx.start()], sfx.group(1)) if sfx else (u, "")
        bearer = _BEARER.search(chunk)
        key = bearer.group(1) if bearer and not bearer.group(1).startswith("$") and "{" not in bearer.group(1) else ""
        mid = mdl.group(1).strip()
        if not MODEL_ID.match(mid) or not URL.match(base):
            continue
        out.append({"base": base, "endpoint": endpoint, "model": mid, "type": model_type(mid, endpoint),
                    "kind": kind_for(base), "_key": key})
    return out


def add_from_curls(store: Path, env_file: Path, text: str, save_key: bool = True) -> dict:
    """Add every model in the pasted curls to its provider (by host). A real key in the paste is saved the same
    way as from the key box when save_key is on. Returns what was added; never the key."""
    found = parse_curls(text)
    if not found:
        raise ConfigError("no curl with a URL and a \"model\" found in what you pasted")
    cfg = load(store)
    by_kind = {p["kind"]: p for p in cfg["providers"]}
    added, existed, keys = [], [], set()
    for f in found:
        p = by_kind[f["kind"]]
        if f["kind"] == "custom" or not p.get("base"):
            p["base"] = f["base"]
        elif p["base"].rstrip("/") != f["base"]:
            p["base"] = f["base"]          # the paste is the newer truth for this provider's address
        if f["model"] in [m["id"] for m in p["models"]]:
            if f["model"] not in [a["model"] for a in added]:   # pasted twice in one go is not "already there"
                existed.append(f["model"])
        else:
            p["models"].append({"id": f["model"], "max_tokens": 32768 if f["type"] == "chat" else 4096, "type": f["type"]})
            added.append({"model": f["model"], "type": f["type"], "provider": KINDS[f["kind"]]["label"]})
        if f["_key"] and save_key and f["kind"] not in keys:
            set_key(env_file, f["kind"], f["_key"])
            keys.add(f["kind"])
    kinds = sorted({f["kind"] for f in found})
    save(store, cfg["active"], [by_kind[k] for k in kinds])
    return {"added": added, "already": sorted(set(existed)), "providers": [KINDS[k]["label"] for k in kinds],
            "key_saved": bool(keys), "key_in_paste": any(f["_key"] for f in found)}
