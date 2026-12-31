"""Give a base URL and a key; everything else is found: which models each key may use, what each model is for,
which of them answer right now, and which one does which job.

- Up to three keys per person for the Ascend Model Plaza (slots max, def, free: the plaza sells the same model to
  different groups, so each key can see a different list). `reach` keeps, per model, the keys that list it.
  provider.py tries them in that order, so a key at its limit is followed by the next one, never by a dead end.
- A model is asked one short question before it gets a job, and a picture model has to read a number off a
  picture. Models billed per task (video, picture making) are listed and never called here.
- A model that only the max key opens gets no daily work (write, fast, step in) while a cheaper key has a model that
  answered: max spends about ten times the quota. Hard corrections and pictures take it only when no cheaper model fits.
- A choice the person made by hand stays as long as that model still exists. Only a gone model is replaced,
  and the result says so.
- A new key is tried before it is saved (`add_keys`). Its group on the public price list says where it belongs, also when it
  was put into another box. A key that is refused is not saved, and a saved key that still works is replaced only by one
  typed into its own box.
Keys stay in the private env file (connections.set_key); this module returns model names, times and key slots only.
"""
from __future__ import annotations

import base64
import io
import logging
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import connections, provider

log = logging.getLogger("deck-studio")
# In the order they are used: max spends about ten times the quota of default, so it comes last.
SLOTS = dict(zip(("free", "def", "", "max"), provider.CHEAP_FIRST))
SLOT_OF = {v: k or "key" for k, v in SLOTS.items()}
NAME_OF = {v: k for k, v in SLOT_OF.items()}
MAX = SLOTS["max"]
GROUPS = {"free": "free", "default": "def", "def": "def", "max": "max"}      # the plaza's name of a group -> the place of its key
# What can go wrong, in words a person can act on: code -> (Chinese, English). The page shows the one in its language.
WHY = {
    "text": ("这里面没有看到 key。请在模型广场点复制，把整串粘进来，一般以 sk- 开头。", "There is no key in that text. Copy the whole key on the model plaza and paste it here; it usually starts with sk-."),
    "network": ("连不上昇腾模型广场。请先连上公司内网或 VPN，再试一次。", "The Ascend model plaza cannot be reached. Connect the office network or the VPN, then try again."),
    "address": ("连不上这个地址。请检查地址有没有写错、网络通不通，再试一次。", "This address cannot be reached. Check the address and the network, then try again."),
    "path": ("这个地址上没有模型名单。请检查地址，一般以 /v1 结尾。", "There is no list of models at this address. Check it; it usually ends in /v1."),
    "key": ("这个 key 不对、过期了，或者被停用了。请到模型广场复制一个新的，再粘进来。", "This key is wrong, expired or switched off. Copy a new one from the model plaza and paste it here."),
    "empty": ("key 是对的，但它名下没有能写内容的模型。请在模型广场新建一个 key，分组选 default，再粘进来。", "The key is right, but no model that writes belongs to it. Make a new key on the model plaza, group default, and paste it here."),
    "login": ("收到的是登录页，不是模型名单。请先在浏览器里登录公司网络，再试一次。", "A sign-in page came back, not the list of models. Sign in to the company network in the browser, then try again."),
    "busy": ("现在用的人太多，或者这个 key 的额度暂时用完了。过几分钟再试一次。", "Too many people are using the models, or this key is at its limit for now. Try again in a few minutes."),
    "silent": ("找到了模型，但现在没有一个回答。过几分钟再试一次；一直这样，就到模型广场新建一个 key，分组选 default。", "Models were found, but none of them answers now. Try again in a few minutes. If it stays like this, make a new key on the model plaza, group default."),
    "full": ("这个 key 没有存：它那一格已经有一个能用的 key。要换掉旧的，就把新的粘进那一格。", "This key was not saved: its box already holds a working key. To replace that one, paste the new key into that box."),
}
# Order of trust for each job, best first; a model no line names comes after them, fastest first. An opinion, not a
# measurement: the probe decides who is up, the figure guard and the critic judge what they write.
PREFER = {
    "write": (r"deepseek-v\d", r"^deepseek", r"glm-[\d.]+$", r"qwen4", r"glm", r"qwen", r"kimi|minimax-m"),
    "fast": (r"deepseek.*flash", r"qwen4.*a3b", r"flash|mini|lite|haiku", r"^deepseek"),
    "strong": (r"glm-[\d.]+$", r"pro|max|plus|sonnet|opus", r"deepseek-v\d", r"qwen4"),
    "vision": (r"qwen[\d.]+-\d+b$", r"-vl", r"deepseek-v\d", r"qwen", r"glm.*v"),
}
FRESH = 20 * 3600
NOW: dict = {"on": False}          # what a search is doing, for the page that waits for it: names and counts, never a key
_ONE = threading.Lock()            # the look at the start and a person's click, one after the other


def why(code: str, kind: str = "ascend") -> dict:
    zh, en = WHY["address" if code == "network" and kind != "ascend" else code]
    return {"code": code, "zh": zh, "en": en}


def slots(kind: str) -> list[str]:
    """Names of the keys that are set for this provider, in the order they are tried."""
    names = tuple(SLOTS.values()) if kind == "ascend" else (connections.KINDS[kind]["key"],)
    return [n for n in names if os.environ.get(n)]


def _get(url: str, key: str, proxy: bool, timeout: float):
    import httpx
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=8.0), trust_env=proxy) as c:
        return c.get(url, headers={"Authorization": f"Bearer {key}"} if key else {})


def listing(base: str, key: str, proxy: bool, timeout: float = 20.0) -> tuple[list[dict], str]:
    """([{id, endpoints, context}], "") from GET {base}/models, or ([], code): a name in WHY."""
    import httpx
    try:
        r = _get(base + "/models", key, proxy, timeout)
    except (httpx.HTTPError, httpx.InvalidURL):
        return [], "network"
    if r.status_code in (401, 403):
        return [], "key"
    if r.status_code == 429 or r.status_code >= 500:
        return [], "busy"
    if 300 <= r.status_code < 400 or r.status_code in (407, 511):
        return [], "login"
    if r.status_code != 200:
        return [], "path"
    try:
        rows = r.json().get("data") or []
    except (ValueError, AttributeError):
        return [], "login"
    out = []
    for m in rows:
        if isinstance(m, dict) and connections.MODEL_ID.match(str(m.get("id") or "")):
            ctx = m.get("max_model_len") or m.get("context_length")
            out.append({"id": str(m["id"]), "endpoints": [str(e) for e in m.get("supported_endpoint_types") or []],
                        "context": ctx if isinstance(ctx, int) else None})
    return out[:200], "" if out else "empty"


def price_list(base: str, proxy: bool) -> tuple[set[str], dict[str, set[str]]]:
    """The plaza's public price list: the models it bills per task, and which models each group of keys may use.
    Empty when there is no such list: an extra, names and labels decide without it."""
    billed, groups = set(), {}
    try:
        r = _get(re.sub(r"/v\d+$", "", base) + "/api/pricing", "", proxy, 8.0)
        for m in r.json().get("data") or []:
            if m.get("quota_type") == 1:
                billed.add(str(m.get("model_name")))
            for g in m.get("enable_groups") or []:
                groups.setdefault(str(g), set()).add(str(m.get("model_name")))
    except Exception:
        return set(), {}
    return billed, groups


def group_of(ids: list[str], groups: dict[str, set[str]]) -> str:
    """free, def or max when exactly one group opens just these models, else "". Not guessed: a max key taken for a cheap
    one would cost ten times as much, so a list that does not show the max group decides nothing."""
    if "max" not in groups:
        return ""
    mine = set(ids) & set().union(*groups.values())
    hit = [g for g, has in groups.items() if mine and has == mine]
    return GROUPS.get(hit[0], "") if len(hit) == 1 else ""


def typ(m: dict, billed: set[str]) -> str:
    t = connections.model_type(m["id"], "")
    if t == "chat" and any("image" in e for e in m["endpoints"]):
        return "image"
    if t == "chat" and (m["id"] in billed or any("video" in e for e in m["endpoints"])):
        return "video"
    return t


def _chat(base: str, keys: list[str], proxy: bool, model: str, content, timeout: float) -> tuple[bool, str, int]:
    """One short chat over the keys that list the model. (ok, answer or reason, ms). Reasons: busy, slow, no."""
    import httpx
    reason, t0 = "no", time.monotonic()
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
                reason = "no"
            else:
                reason = "busy" if r.status_code == 429 else "no"
        except httpx.TimeoutException:
            reason = "slow"
            break                       # the same model behind another key is as slow
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            reason = "no"
    return False, reason, int((time.monotonic() - t0) * 1000)


def _number_picture() -> tuple[str, str]:
    from PIL import Image, ImageDraw, ImageFont
    n = str(random.randint(213, 987))
    im = Image.new("RGB", (320, 160), "white")
    ImageDraw.Draw(im).text((70, 25), n, fill="black", font=ImageFont.load_default(100))
    b = io.BytesIO()
    im.save(b, "PNG")
    return n, "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def order(job: str, ids: list[str], ms: dict[str, int], dear: set[str] = frozenset()) -> list[str]:
    """Best first. `dear`: models only the max key opens. Daily work takes them last. Hard corrections are rare: a dear model
    may do them when no cheaper one is of the strong kind (the first two lines)."""
    def rank(i: str):
        hit = next((n for n, rx in enumerate(PREFER[job]) if re.search(rx, i.lower())), len(PREFER[job]))
        return (hit >= 2 if job == "strong" else i in dear), i in dear, hit, ms.get(i, 10**9), i
    return sorted(ids, key=rank)


def read_keys(text: str) -> list[str]:
    """The keys in what somebody pasted: one or several, one per line or with spaces or commas between them."""
    parts = (w.strip("\"'`") for w in re.split(r"[\s,;，；、]+", text or ""))
    return list(dict.fromkeys(w for w in parts if re.fullmatch(r"[A-Za-z0-9._\-]{6,400}", w) and re.search(r"[-0-9]", w)))


def add_keys(env_file: Path, base: str, proxy: bool, paste: str = "", typed: dict[str, str] | None = None) -> list[dict]:
    """Try each new plaza key, then save it. `typed`: box -> key. The box is the person's word; the group on the public price list
    is the plaza's, and wins. `paste`, and what else stands in one box, are keys without a box.
    [{code, slot, group, box}] per new key: slot is where it went, code "" saved, "same" already there, "new" took the place of a
    refused one, or a name in WHY with its words."""
    if set(typed or {}) - set(SLOTS):
        raise connections.ConfigError("the plaza keys are max, def and free")
    out, new = [], {}
    for box, text in [*(typed or {}).items(), (None, paste)]:
        got = read_keys(text)
        if text.strip() and not got:
            out.append({**why("text"), "slot": box or "", "group": "", "box": box})
        for n, k in enumerate(got):
            if k in new:
                out.append({"code": "same", "slot": new[k] or "", "group": "", "box": box})
            else:
                new[k] = box if n == 0 else None
    with ThreadPoolExecutor(4) as pool:
        lists = dict(zip(new, pool.map(lambda k: listing(base, k, proxy), new)))
    groups = price_list(base, proxy)[1] if any(rows for rows, _c in lists.values()) else {}
    group = {k: group_of([m["id"] for m in rows], groups) for k, (rows, _c) in lists.items()}
    fresh: set[str] = set()
    # a key in its own box first: one that belongs elsewhere must not push it out
    for key in sorted(new, key=lambda k: (new[k] is None, bool(group[k]) and new[k] != group[k])):
        slot, code = new[key], lists[key][1]
        if not code:
            was = next((s for s, n in SLOTS.items() if os.environ.get(n) == key), None)
            slot, code = _place(key, slot, group[key], was, fresh, base, proxy)
            if code in ("", "new"):
                connections.set_env(env_file, SLOTS[slot], key)
                if was is not None:                     # it moved: one key stands in one place
                    connections.set_env(env_file, SLOTS[was], "")
            if code != "full":
                fresh.add(slot)
        out.append({**(why(code) if code in WHY else {"code": code}), "slot": slot or "", "group": group[key], "box": new[key]})
    return out


def _place(key: str, box: str | None, group: str, was: str | None, fresh: set[str], base: str, proxy: bool) -> tuple[str, str]:
    """Where a key goes. Only a key of the free group, or one the person calls free, goes to free: media work spends that one unasked."""
    goal = group or box
    if was is not None and goal in (None, was):
        return was, "same"
    if goal is not None and goal == box and goal not in fresh:
        return goal, ""                                 # typed into its own box: that is a wish to replace what is there
    want = ["max"] if goal == "max" else list(dict.fromkeys([goal, ""] if goal else ["", "def"]))
    for s in want:
        if os.environ.get(SLOTS[s], key) in ("", key):
            return s, "same" if s == was else ""
    for s in want:
        if s not in fresh and listing(base, os.environ[SLOTS[s]], proxy)[1] == "key":
            return s, "new"
    return want[0], "full"


def discover(store: Path, kind: str, base: str | None = None, proxy: bool | None = None, probe: bool = True,
             timeout: float = 60.0) -> dict:
    """Find, test and route the models of one provider, save the result and use it. Returns what a page shows."""
    with _ONE:
        try:
            return _discover(store, kind, base, proxy, probe, timeout)
        finally:
            NOW.clear()
            NOW["on"] = False


def where(store: Path, kind: str, base: str | None = None, proxy: bool | None = None) -> tuple[str, bool]:
    """(address, through the system proxy): what was given, else what this process was started with, else what is saved."""
    p = next(x for x in connections.load(store)["providers"] if x["kind"] == kind)
    mine = provider.which() == kind
    env = os.environ.get("DECK_STUDIO_LLM_BASE_URL") if mine else ""
    if proxy is None:
        said = os.environ.get("DECK_STUDIO_LLM_PROXY") if mine else None
        proxy = bool(p.get("proxy")) if said is None else said == "1"
    base = (base or env or p.get("base") or provider.DIRECT[kind]["base"]).strip().rstrip("/")
    if not connections.URL.match(base):
        raise connections.ConfigError("the base URL must start with http:// or https://")
    return base, proxy


def _discover(store: Path, kind: str, base: str | None, proxy: bool | None, probe: bool, timeout: float) -> dict:
    old = dict(next(x for x in connections.load(store)["providers"] if x["kind"] == kind))
    base, proxy = where(store, kind, base, proxy)
    names = slots(kind) or ([""] if kind == "custom" else [])
    if not names:
        raise connections.ConfigError("paste a key first")
    NOW.update(on=True, stage="list", models=[])
    with ThreadPoolExecutor(4) as pool:
        lists = dict(zip(names, pool.map(lambda n: listing(base, os.environ.get(n, "") if n else "", proxy), names)))
    billed, groups = price_list(base, proxy) if any(got for got, _c in lists.values()) else (set(), {})
    group = {n: group_of([m["id"] for m in got], groups) if kind == "ascend" else "" for n, (got, _c) in lists.items()}
    # what a key costs: its group when the price list shows it, else its label. A key labelled max stays max.
    cost = {n: list(SLOTS).index(group[n] or SLOT_OF[n].replace("key", "")) if n in SLOT_OF else 0 for n in names}
    top = {n for n in names if n == MAX or group[n] == "max"}
    names.sort(key=lambda n: (n in top, cost[n]))
    keys = [{"slot": SLOT_OF.get(n, "key"), "group": group[n], "models": len(lists[n][0]), "why": why(lists[n][1], kind) if lists[n][1] else None,
             "error": why(lists[n][1], kind)["en"] if lists[n][1] else ""} for n in names]
    models: dict[str, dict] = {}
    reach: dict[str, list[str]] = {}
    for n in names:
        for m in lists[n][0]:
            models.setdefault(m["id"], m)
            reach.setdefault(m["id"], []).append(n)
    if not models:
        w = next(k["why"] for k in keys if k["why"])
        return {"ok": False, "kind": kind, "base": base, "keys": keys, "why": w, "error": w["en"]}
    dear = {i for i, r in reach.items() if all(n in top for n in r)}
    types = {i: typ(m, billed) for i, m in models.items()}
    every = [i for i in models if types[i] == "chat"]
    by_hand = old.get("picked") == "hand" and old.get("model") in every
    # a public provider lists hundreds: only those that could get a job are asked, and one or two of the dear ones in case no other answers
    chat = [old["model"], old["vision"]] if by_hand else []
    for j, n in (("write", 6), ("strong", 3), ("fast", 3), ("vision", 4)):
        line = order(j, every, {}, dear)
        chat += line[:n] + [i for i in line[n:] if i in dear][:2]
    chat = [i for i in dict.fromkeys(chat) if i in every]
    said: dict[str, tuple[bool, str, int]] = {}
    sees: dict[str, bool] = {}
    if probe:
        NOW.update(stage="ask", found=len(models), of=len(chat), models=[])

        def one(i: str):
            a = _chat(base, reach[i], proxy, i, "Reply with the word ok.", timeout)
            NOW["models"] = [*NOW.get("models", []), {"id": i, "up": a[0]}]
            return a
        with ThreadPoolExecutor(3) as pool:         # gentle: a shared plaza
            said = dict(zip(chat, pool.map(one, chat)))
        up = [i for i in chat if said[i][0]]
        for k in keys if kind == "ascend" and len(keys) > 1 else ():      # each key by itself: a list says nothing about a limit that is used up
            mine = order("fast", [i for i in up if NAME_OF[k["slot"]] in reach[i]], {})
            if mine and not k["why"]:
                ok, reason, _ms = _chat(base, [NAME_OF[k["slot"]]], proxy, mine[0], "Reply with the word ok.", timeout)
                k["why"] = None if ok else why("busy" if reason == "busy" else "silent", kind)
                k["error"] = "" if ok else k["why"]["en"]
        if not up:
            w = why("empty" if not chat else "busy" if all(said[i][1] == "busy" for i in chat) else "silent", kind)
            for k in keys:
                k["why"] = k["why"] or w
            return {"ok": False, "kind": kind, "base": base, "keys": keys, "models": _rows(models, types, reach, said, sees, dear), "why": w, "error": w["en"]}
        NOW.update(stage="see")
        n, pic = _number_picture()
        ask = [{"type": "text", "text": "Which number is written in this picture? Digits only."}, {"type": "image_url", "image_url": {"url": pic}}]
        line = order("vision", up, {}, dear)
        for some in ([i for i in line if i not in dear][:4], [i for i in line if i in dear][:4]):       # the dear ones only when no other can see
            if some and not any(sees.values()):
                with ThreadPoolExecutor(2) as pool:
                    sees.update({i: ok and n in t for i, (ok, t, _ms) in zip(some, pool.map(lambda i: _chat(base, reach[i], proxy, i, ask, timeout), some))})
    else:
        up = chat
    ms = {i: said[i][2] for i in up if i in said}
    main = old["model"] if by_hand else order("write", up, ms, dear)[0]
    can_see = [i for i in order("vision", up, ms, dear) if sees.get(i)]
    vision = old["vision"] if by_hand and old.get("vision") in every else (can_see[0] if can_see else "" if probe else (old.get("vision") if old.get("vision") in up else ""))
    daily = [i for i in up if i not in dear] or up
    routes = {"fast": order("fast", daily, ms)[0], "strong": next((i for i in order("strong", up, ms, dear) if i != main), main), "vision": vision or main}
    fallback = [i for i in order("write", daily, ms) if i != main][:3]
    changed = [f"{old['model']} is gone, now {main}"] if old.get("checked") and old.get("model") and old["model"] not in models else []
    caps = {m["id"]: m["max_tokens"] for m in old.get("models") or []}
    entry = {"kind": kind, "base": base, "proxy": proxy, "model": main, "vision": vision, "fallback": fallback,
             "models": [{"id": i, "type": types[i], "max_tokens": caps.get(i) or (min(32768, max(1024, (models[i]["context"] or 131072) // 4)) if types[i] == "chat" else 4096)}
                        for i in sorted(models, key=lambda i: (i not in chat, types[i] != "chat", i))][:40]}
    kept = {m["id"] for m in entry["models"]}
    rows = _rows(models, types, reach, said, sees, dear)
    auto = {"reach": {i: r for i, r in reach.items() if i in kept and any(r)}, "routes": routes, "checked": int(time.time()),
            "picked": "hand" if by_hand else "auto", "found": rows, "tried": keys}
    connections.save(store, kind, [entry], auto={kind: auto})
    return {"ok": True, "kind": kind, "base": base, "keys": keys, "model": main, "vision": vision, "fallback": fallback, "routes": routes,
            "changed": changed, "models": rows}


def pick(store: Path, kind: str, mid: str) -> dict:
    """The person chooses the model that writes. It has to answer first; then it stays theirs. An empty name gives the choice back."""
    p = next(x for x in connections.load(store)["providers"] if x["kind"] == kind)
    mine = {a: p[a] for a in connections.AUTO if a in p}
    if mid:
        if mid not in [m["id"] for m in p["models"] if m["type"] == "chat"]:
            raise connections.ConfigError("that model is not in the list any more: look again first")
        names = (p.get("reach") or {}).get(mid) or slots(kind) or [""]
        ok, reason, _ms = _chat(p["base"], [n for n in names if not n or os.environ.get(n)], bool(p.get("proxy")), mid, "Reply with the word ok.", 60.0)
        if not ok:
            w = why("busy" if reason == "busy" else "silent", kind)
            return {"ok": False, "why": w, "error": w["en"]}
        if mid != p["model"]:
            p = {**p, "model": mid, "fallback": [i for i in dict.fromkeys([p["model"], *p["fallback"]]) if i != mid][:3]}
    connections.save(store, kind, [p], auto={kind: {**mine, "picked": "hand" if mid else "auto"}})
    return {"ok": True, "model": p["model"]}


def _rows(models, types, reach, said, sees, dear) -> list[dict]:
    return [{"id": i, "type": types[i], "keys": [SLOT_OF.get(n, "key") for n in reach[i] if n], "up": said[i][0] if i in said else None,
             "ms": said[i][2] if i in said else None, "why": "" if i not in said or said[i][0] else said[i][1], "sees": bool(sees.get(i)), "dear": i in dear}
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
        try:
            r = discover(store, kind)
            log.info("models of %s: %s", kind, r["model"] if r["ok"] else r["error"])
        except Exception as e:              # a start must never fail on this
            log.warning("model check of %s failed: %s", kind, type(e).__name__)
    t = threading.Thread(target=go, daemon=True, name="autoconnect")
    t.start()
    return t
