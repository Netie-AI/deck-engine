"""Give a base URL and a key; everything else is found: which models each key may use, what each model is for,
which of them answer right now, and which one does which job.

- Up to three keys per person for the Ascend Model Plaza (slots max, def, free: the plaza sells the same model to
  different groups, so each key can see a different list). `reach` keeps, per model, the keys that list it.
  provider.py tries them in that order, so a key at its limit is followed by the next one, never by a dead end.
- A model is asked one short question before it gets a job, and a picture model has to read a number off a
  picture. Models billed per task (video, picture making) are listed and never called here.
- A choice the person made by hand stays as long as that model still exists. Only a gone model is replaced,
  and the result says so.
Keys stay in the private env file (connections.set_key); this module returns model names, times and key slots only.
"""
from __future__ import annotations

import base64
import io
import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import connections, provider

log = logging.getLogger("deck-studio")
# In the order they are used: max spends about ten times the quota of default, so it comes last. (Keys typed into the
# env file by hand and never connected keep the older rule: the highest tier, provider._ascend_key_name.)
SLOTS = {"free": "ASCEND_API_FREE", "def": "ASCEND_API_DEF", "": "ASCEND_API_KEY", "max": "ASCEND_API_MAX"}
SLOT_OF = {v: k or "key" for k, v in SLOTS.items()}
# Order of trust for each job, best first; a model no line names comes after them, fastest first. An opinion, not a
# measurement: the probe decides who is up, the figure guard and the critic judge what they write.
PREFER = {
    "write": (r"deepseek-v\d", r"^deepseek", r"glm-[\d.]+$", r"qwen4", r"glm", r"qwen", r"kimi|minimax-m"),
    "fast": (r"deepseek.*flash", r"qwen4.*a3b", r"flash|mini|lite|haiku", r"^deepseek"),
    "strong": (r"glm-[\d.]+$", r"pro|max|plus|sonnet|opus", r"deepseek-v\d", r"qwen4"),
    "vision": (r"qwen[\d.]+-\d+b$", r"-vl", r"deepseek-v\d", r"qwen", r"glm.*v"),
}
FRESH = 20 * 3600


def slots(kind: str) -> list[str]:
    """Names of the keys that are set for this provider, in the order they are tried."""
    import os
    names = tuple(SLOTS.values()) if kind == "ascend" else (connections.KINDS[kind]["key"],)
    return [n for n in names if os.environ.get(n)]


def _get(url: str, key: str, proxy: bool, timeout: float):
    import httpx
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=8.0), trust_env=proxy) as c:
        return c.get(url, headers={"Authorization": f"Bearer {key}"} if key else {})


def listing(base: str, key: str, proxy: bool, timeout: float = 20.0) -> tuple[list[dict], str]:
    """([{id, endpoints, context}], "") from GET {base}/models, or ([], why) in words a person can act on."""
    import httpx
    try:
        r = _get(base + "/models", key, proxy, timeout)
    except httpx.HTTPError as e:
        return [], f"cannot reach {base} ({type(e).__name__}): connect the VPN or the office network, then try again"
    if r.status_code in (401, 403):
        return [], "the key is wrong, expired or switched off"
    if r.status_code != 200:
        return [], f"the address answered {r.status_code}: check that the base URL ends in /v1"
    try:
        rows = r.json().get("data") or []
    except (ValueError, AttributeError):
        return [], "the address did not answer with a model list (a login page or a proxy page?)"
    out = []
    for m in rows:
        if isinstance(m, dict) and connections.MODEL_ID.match(str(m.get("id") or "")):
            ctx = m.get("max_model_len") or m.get("context_length")
            out.append({"id": str(m["id"]), "endpoints": [str(e) for e in m.get("supported_endpoint_types") or []],
                        "context": ctx if isinstance(ctx, int) else None})
    return out[:200], "" if out else "the key works but lists no model: its group has none"


def per_task(base: str, proxy: bool) -> set[str]:
    """Models the plaza bills per task (its public price list). Empty when there is no such list."""
    try:
        r = _get(re.sub(r"/v\d+$", "", base) + "/api/pricing", "", proxy, 8.0)
        return {str(m.get("model_name")) for m in r.json().get("data") or [] if m.get("quota_type") == 1}
    except Exception:           # an extra: names decide without it
        return set()


def typ(m: dict, billed: set[str]) -> str:
    t = connections.model_type(m["id"], "")
    if t == "chat" and any("image" in e for e in m["endpoints"]):
        return "image"
    if t == "chat" and (m["id"] in billed or any("video" in e for e in m["endpoints"])):
        return "video"
    return t


def _chat(base: str, keys: list[str], proxy: bool, model: str, content, timeout: float) -> tuple[bool, str, int]:
    """One short chat over the keys that list the model. (ok, answer or reason, ms)"""
    import os
    import httpx
    why, t0 = "no key", time.monotonic()
    for name in keys:
        key = os.environ.get(name, "")
        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout, connect=8.0), trust_env=proxy) as c:
                # room for a model that thinks first: 8 tokens would end inside the thought
                r = c.post(base + "/chat/completions", headers={"Authorization": f"Bearer {key}"} if key else {},
                           json={"model": model, "messages": [{"role": "user", "content": content}], "max_tokens": 512})
            if r.status_code == 200:
                msg = (r.json().get("choices") or [{}])[0].get("message") or {}
                said = provider._drop_thinking(str(msg.get("content") or "")).strip()
                if said or msg.get("reasoning_content"):
                    return True, said[:200], int((time.monotonic() - t0) * 1000)
                why = "answered with nothing"
            else:
                why = f"answered {r.status_code}"
        except httpx.TimeoutException:
            why = f"no answer in {int(timeout)} s"
        except (httpx.HTTPError, ValueError, AttributeError, TypeError) as e:
            why = type(e).__name__
    return False, why, int((time.monotonic() - t0) * 1000)


def _number_picture() -> tuple[str, str]:
    from PIL import Image, ImageDraw, ImageFont
    n = str(random.randint(213, 987))
    im = Image.new("RGB", (320, 160), "white")
    ImageDraw.Draw(im).text((70, 25), n, fill="black", font=ImageFont.load_default(100))
    b = io.BytesIO()
    im.save(b, "PNG")
    return n, "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def order(job: str, ids: list[str], ms: dict[str, int]) -> list[str]:
    def rank(i: str):
        hit = next((n for n, rx in enumerate(PREFER[job]) if re.search(rx, i.lower())), len(PREFER[job]))
        return hit, ms.get(i, 10**9), i
    return sorted(ids, key=rank)


def discover(store: Path, kind: str, base: str | None = None, proxy: bool | None = None, probe: bool = True,
             timeout: float = 60.0) -> dict:
    """Find, test and route the models of one provider, save the result and use it. Returns what a page shows."""
    import os
    cfg = connections.load(store)
    p = next(x for x in cfg["providers"] if x["kind"] == kind)
    old = dict(p)
    base = (base or p.get("base") or provider.DIRECT[kind]["base"]).strip().rstrip("/")
    if not connections.URL.match(base):
        raise connections.ConfigError("the base URL must start with http:// or https://")
    proxy = bool(p.get("proxy")) if proxy is None else proxy
    names = slots(kind) or ([""] if kind == "custom" else [])
    if not names:
        raise connections.ConfigError("paste a key first")
    with ThreadPoolExecutor(4) as pool:
        lists = dict(zip(names, pool.map(lambda n: listing(base, os.environ.get(n, "") if n else "", proxy), names)))
    keys = [{"slot": SLOT_OF.get(n, "key"), "models": len(got), "error": err} for n, (got, err) in lists.items()]
    models: dict[str, dict] = {}
    reach: dict[str, list[str]] = {}
    for n, (got, _e) in lists.items():
        for m in got:
            models.setdefault(m["id"], m)
            reach.setdefault(m["id"], []).append(n)
    if not models:
        return {"ok": False, "kind": kind, "base": base, "keys": keys, "error": next((k["error"] for k in keys if k["error"]), "no model found")}
    billed = per_task(base, proxy)
    types = {i: typ(m, billed) for i, m in models.items()}
    every = [i for i in models if types[i] == "chat"]
    # a public provider lists hundreds: only those that could get a job are asked
    chat = list(dict.fromkeys(([old["model"], old["vision"]] if old.get("picked") == "hand" else [])
                              + [i for j, n in (("write", 6), ("strong", 3), ("fast", 3), ("vision", 4)) for i in order(j, every, {})[:n]]))
    chat = [i for i in chat if i in every]
    said: dict[str, tuple[bool, str, int]] = {}
    sees: dict[str, bool] = {}
    if probe:
        with ThreadPoolExecutor(3) as pool:         # gentle: a shared plaza
            said = dict(zip(chat, pool.map(lambda i: _chat(base, reach[i], proxy, i, "Reply with the word ok.", timeout), chat)))
        up = [i for i in chat if said[i][0]]
        if up:
            n, pic = _number_picture()
            ask = [{"type": "text", "text": "Which number is written in this picture? Digits only."}, {"type": "image_url", "image_url": {"url": pic}}]
            some = order("vision", up, {})[:4]
            with ThreadPoolExecutor(2) as pool:
                sees = {i: ok and n in t for i, (ok, t, _ms) in zip(some, pool.map(lambda i: _chat(base, reach[i], proxy, i, ask, timeout), some))}
        if not up:
            return {"ok": False, "kind": kind, "base": base, "keys": keys, "models": _rows(models, types, reach, said, sees),
                    "error": "the keys list models, but none of them answered: " + "; ".join(f"{i} {said[i][1]}" for i in chat[:4])}
    else:
        up = chat
    ms = {i: said[i][2] for i in up if i in said}
    by_hand = old.get("picked") == "hand"
    main = old["model"] if by_hand and old.get("model") in up else order("write", up, ms)[0]
    can_see = [i for i in order("vision", up, ms) if sees.get(i)]
    vision = old["vision"] if by_hand and old.get("vision") in up else (can_see[0] if can_see else "" if probe else (old.get("vision") if old.get("vision") in up else ""))
    routes = {"fast": order("fast", up, ms)[0], "strong": next((i for i in order("strong", up, ms) if i != main), main), "vision": vision or main}
    fallback = [i for i in order("write", up, ms) if i != main][:3]
    changed = [f"{old['model']} is gone, now {main}"] if old.get("model") and old["model"] not in models else []
    caps = {m["id"]: m["max_tokens"] for m in old.get("models") or []}
    entry = {"kind": kind, "base": base, "proxy": proxy, "model": main, "vision": vision, "fallback": fallback,
             "models": [{"id": i, "type": types[i], "max_tokens": caps.get(i) or (min(32768, max(1024, (models[i]["context"] or 131072) // 4)) if types[i] == "chat" else 4096)}
                        for i in sorted(models, key=lambda i: (i not in chat, types[i] == "chat", i))][:40]}
    kept = {m["id"] for m in entry["models"]}
    auto = {"reach": {i: r for i, r in reach.items() if i in kept and any(r)}, "routes": routes, "checked": int(time.time()), "picked": "hand" if by_hand else "auto"}
    connections.save(store, kind, [entry], auto={kind: auto})
    return {"ok": True, "kind": kind, "base": base, "keys": keys, "model": main, "vision": vision, "fallback": fallback, "routes": routes,
            "changed": changed, "models": _rows(models, types, reach, said, sees)}


def _rows(models, types, reach, said, sees) -> list[dict]:
    return [{"id": i, "type": types[i], "keys": [SLOT_OF.get(n, "key") for n in reach[i] if n], "up": said[i][0] if i in said else None,
             "ms": said[i][2] if i in said else None, "why": "" if i not in said or said[i][0] else said[i][1], "sees": bool(sees.get(i))}
            for i in sorted(models, key=lambda i: (types[i] != "chat", i))]


def refresh(store: Path) -> threading.Thread | None:
    """At start: when the provider in use was last checked a day ago or never, look again in the background. Off the
    network nothing changes: the last good setup stays."""
    kind = provider.which()
    if kind not in connections.KINDS or not slots(kind):
        return None
    p = next(x for x in connections.load(store)["providers"] if x["kind"] == kind)
    if time.time() - (p.get("checked") or 0) < FRESH:
        return None

    def go():
        import os
        try:
            r = discover(store, kind, base=os.environ.get("DECK_STUDIO_LLM_BASE_URL") or None)
            log.info("models of %s: %s", kind, r["model"] if r["ok"] else r["error"])
        except Exception as e:              # a start must never fail on this
            log.warning("model check of %s failed: %s", kind, type(e).__name__)
    t = threading.Thread(target=go, daemon=True, name="autoconnect")
    t.start()
    return t
