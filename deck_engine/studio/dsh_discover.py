"""Read DeepSeek Harness providers and models. Keys stay in memory.

Discovers names from the profile overlay (cordis.patch.yml). Reuses a key the
harness already has for that provider by copying the env name from credentials
`refs` into this process only, and only sending it to that provider's own base
URL (provider.py). Browser-session records are never opened. Values are never
logged, printed, committed or written to the studio store.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import provider

DSH_HOME_ENV = "DSH_HOME"
DEFAULT_PROFILE = "desktop"
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
KIND_HOST = (
    ("ascend", "ascend.huawei.com"),
    ("deepseek", "api.deepseek.com"),
    ("qwen", "dashscope"),
)


def dsh_home(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home)
    raw = (os.environ.get(DSH_HOME_ENV) or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".dsh"


def profile_dir(home: Path | None = None, profile: str = DEFAULT_PROFILE) -> Path:
    return dsh_home(home) / "profiles" / (profile or DEFAULT_PROFILE)


def _kind(pid: str, base: str) -> str:
    p, b = (pid or "").lower(), (base or "").lower()
    if p in provider.DIRECT:
        return p
    for kind, mark in KIND_HOST:
        if mark in b:
            return kind
    return "custom"


def _scalar(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        return s[1:-1]
    return s


def _indent(ln: str) -> int:
    return len(ln) - len(ln.lstrip(" "))


def parse_providers(text: str) -> list[dict]:
    """Provider blocks from a cordis overlay. Names, base URLs, model ids, apiKeyEnv. Never a key value."""
    lines = (text or "").replace("\t", "  ").splitlines()
    out: list[dict] = []
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i]
        if re.match(r"\s+providers:\s*$", ln):
            base_indent = _indent(ln)
            i += 1
            while i < n:
                row = lines[i]
                if not row.strip() or row.lstrip().startswith("#"):
                    i += 1
                    continue
                ind = _indent(row)
                if ind <= base_indent:
                    break
                m = re.match(r"\s+([A-Za-z0-9_-]+):\s*$", row)
                if m and ind == base_indent + 2:
                    block, i = _mapping(lines, i + 1, ind)
                    pid = m.group(1)
                    models = []
                    for item in block.get("models") or []:
                        if isinstance(item, dict) and item.get("id"):
                            models.append({
                                "id": str(item.get("id")),
                                "name": str(item.get("name") or item.get("id")),
                                "vision": "image" in [str(x).lower() for x in (item.get("input") or [])],
                            })
                    base = str(block.get("baseURL") or block.get("base_url") or "").rstrip("/")
                    out.append({
                        "id": pid, "kind": _kind(pid, base),
                        "label": str(block.get("displayName") or pid),
                        "base": base,
                        "api": str(block.get("api") or ""),
                        "apiKeyEnv": str(block.get("apiKeyEnv") or ""),
                        "models": models,
                    })
                    continue
                i += 1
            continue
        i += 1
    return out


def parse_default_model(text: str) -> dict:
    """{provider, model} from the agent-default-model overlay, else {}."""
    got = {}
    in_block = False
    for ln in (text or "").splitlines():
        if re.search(r"\bid:\s*agent-default-model\b", ln):
            in_block = True
            continue
        if in_block and ln.lstrip().startswith("- id:"):
            break
        if in_block:
            m = re.match(r"\s+(provider|model):\s*(.+)$", ln)
            if m:
                got[m.group(1)] = _scalar(m.group(2))
    return got


def _mapping(lines: list[str], start: int, parent: int) -> tuple[dict, int]:
    """Parse an indented mapping; nested list of maps under a key. Returns (obj, next_index)."""
    obj: dict = {}
    i, n = start, len(lines)
    while i < n:
        ln = lines[i]
        if not ln.strip() or ln.lstrip().startswith("#"):
            i += 1
            continue
        ind = _indent(ln)
        if ind <= parent:
            break
        key_m = re.match(r"\s+([A-Za-z0-9_-]+):\s*(.*)$", ln)
        if not key_m:
            i += 1
            continue
        key, rest = key_m.group(1), key_m.group(2).strip()
        if rest:
            obj[key] = _scalar(rest)
            i += 1
            continue
        # nested: list or mapping
        if i + 1 < n and lines[i + 1].lstrip().startswith("- "):
            items, i = _list(lines, i + 1, ind)
            obj[key] = items
        else:
            nested, i = _mapping(lines, i + 1, ind)
            obj[key] = nested
    return obj, i


def _list(lines: list[str], start: int, parent: int) -> tuple[list, int]:
    items: list = []
    i, n = start, len(lines)
    while i < n:
        ln = lines[i]
        if not ln.strip() or ln.lstrip().startswith("#"):
            i += 1
            continue
        ind = _indent(ln)
        if ind <= parent:
            break
        if ln.lstrip().startswith("- "):
            body = ln.lstrip()[2:]
            km = re.match(r"([A-Za-z0-9_-]+):\s*(.*)$", body)
            if km:
                item = {km.group(1): _scalar(km.group(2))} if km.group(2).strip() else {km.group(1): None}
                nested, i = _mapping(lines, i + 1, ind)
                item.update(nested)
                # list values under a key already in item
                items.append({k: v for k, v in item.items() if v is not None or k == "input"})
                continue
            items.append(_scalar(body))
            i += 1
            continue
        break
    return items, i


def refs_from_credentials(text: str) -> dict[str, str]:
    """Only the top-level `refs:` map. Browser-session `records` are not parsed."""
    refs: dict[str, str] = {}
    in_refs = False
    refs_indent = 0
    for ln in (text or "").replace("\t", "  ").splitlines():
        if re.match(r"refs:\s*$", ln):
            in_refs = True
            refs_indent = _indent(ln)
            continue
        if not in_refs:
            continue
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        ind = _indent(ln)
        if ind <= refs_indent:
            break
        m = re.match(r"\s+([A-Za-z0-9_]+):\s*(.*)$", ln)
        if m and ENV_NAME.match(m.group(1)):
            refs[m.group(1)] = _scalar(m.group(2))
    return refs


def _norm_base(url: str) -> str:
    u = (url or "").strip().rstrip("/").lower()
    if u.endswith("/v1"):
        u = u[:-3]
    return u.rstrip("/")


def bases_match(a: str, b: str) -> bool:
    na, nb = _norm_base(a), _norm_base(b)
    return bool(na and nb and na == nb)


def studio_bases() -> list[dict]:
    """Deck Studio destinations that may receive a reused key. Never a key value."""
    rows = [{"kind": n, "base": d["base"], "keys": d["keys"]} for n, d in provider.DIRECT.items()]
    custom = (os.environ.get("DECK_STUDIO_LLM_BASE_URL") or "").strip().rstrip("/")
    if custom:
        rows.append({"kind": "custom", "base": custom, "keys": provider.DIRECT["custom"]["keys"]})
    return rows


def apply_keys(refs: dict[str, str], providers: list[dict] | None = None,
               live: str | None = None, *, adopt: bool = False,
               default: dict | None = None) -> list[str]:
    """Load apiKeyEnv only for the Studio provider already in use, matching base.

    When adopt=True and nothing is configured, load only the harness default
    provider's matching key. Returns the env names it set, never the values.
    """
    set_names = []
    live = (live or provider.which() or "").strip().lower()
    if live in ("openvault", "none", "cursor", ""):
        if not adopt:
            return set_names
        prefer = (default or {}).get("provider") or ""
        match = next((p for p in (providers or []) if p.get("id") == prefer), None)
        live = str((match or {}).get("kind") or "")
        if not live:
            return set_names
    wanted: set[str] = set()
    targets = [t for t in studio_bases() if t["kind"] == live or (live == "custom" and t["kind"] == "custom")]
    for p in providers or []:
        env_name = str(p.get("apiKeyEnv") or "")
        if not ENV_NAME.match(env_name):
            continue
        kind = p.get("kind") or "custom"
        if kind != live and not (live == "custom" and kind == "custom"):
            continue
        base = str(p.get("base") or "")
        for t in targets:
            if t["base"] and bases_match(base, t["base"]):
                wanted.add(env_name)
    for name in wanted:
        value = (refs or {}).get(name)
        if not value or os.environ.get(name):
            continue
        os.environ[name] = value
        set_names.append(name)
    return set_names


def apply_studio(providers: list[dict], default: dict | None = None,
                 *, adopt: bool = False) -> list[str]:
    """Never set DECK_STUDIO_PROVIDER unless adopt=True and nothing is configured.

    Sets DECK_STUDIO_LLM_MODEL from the harness default when the live kind already
    matches. Returns the kinds it enabled, never key values.
    """
    enabled = []
    default = default or {}
    live = provider.which()
    prefer = default.get("provider") or ""
    match = next((p for p in providers if p.get("id") == prefer), None)
    if match and match.get("kind") == live and default.get("model"):
        if not os.environ.get("DECK_STUDIO_LLM_MODEL"):
            os.environ["DECK_STUDIO_LLM_MODEL"] = str(default["model"])
            enabled.append("model")
    if not adopt:
        return enabled
    if os.environ.get(provider.PROVIDER_ENV) or provider._ascend_key_name():
        return enabled
    if provider.available() and live not in ("openvault", "none"):
        return enabled
    order = [p for p in providers if p.get("id") == prefer] + [p for p in providers if p.get("id") != prefer]
    for p in order:
        if not p.get("has_key"):
            continue
        kind = p.get("kind") or "custom"
        models = p.get("models") or []
        mid = default.get("model") if p.get("id") == prefer else ""
        mid = mid or (models[0]["id"] if models else "")
        if kind in ("ascend", "deepseek", "qwen"):
            os.environ[provider.PROVIDER_ENV] = kind
            if mid and not os.environ.get("DECK_STUDIO_LLM_MODEL"):
                os.environ["DECK_STUDIO_LLM_MODEL"] = str(mid)
            enabled.append(kind)
            break
        if kind == "custom" and p.get("base"):
            if not os.environ.get("DECK_STUDIO_LLM_BASE_URL"):
                os.environ["DECK_STUDIO_LLM_BASE_URL"] = str(p["base"]).rstrip("/")
            if mid and not os.environ.get("DECK_STUDIO_LLM_MODEL"):
                os.environ["DECK_STUDIO_LLM_MODEL"] = str(mid)
            env_name = str(p.get("apiKeyEnv") or "")
            if env_name and os.environ.get(env_name) and not os.environ.get("DECK_STUDIO_LLM_KEY"):
                os.environ["DECK_STUDIO_LLM_KEY"] = os.environ[env_name]
            os.environ[provider.PROVIDER_ENV] = "custom"
            enabled.append("custom")
            break
    return enabled


def pick(store: Path, provider_id: str, model_id: str = "") -> dict:
    """Make a discovered DSH provider the Studio choice. Persists via connections.save."""
    from . import connections
    snap = snapshot(load_keys=False)
    p = next((x for x in snap["providers"] if x.get("id") == provider_id), None)
    if not p:
        raise ValueError(f"unknown DSH provider {provider_id}")
    kind = p["kind"] if p["kind"] in connections.KINDS else "custom"
    models = [{"id": m["id"], "max_tokens": 32768, "type": "chat"} for m in p.get("models") or []]
    mid = str(model_id or "") or (models[0]["id"] if models else "")
    if mid and mid not in [m["id"] for m in models]:
        models.insert(0, {"id": mid, "max_tokens": 32768, "type": "chat"})
    if not mid:
        raise ValueError("that provider has no model id")
    cfg = connections.load(store)
    rows = []
    ids = [m["id"] for m in models]
    for row in cfg["providers"]:
        if row["kind"] == kind:
            vis = row.get("vision") or ""
            if vis and vis not in ids:
                vis = ""
            rows.append({
                **row,
                "base": p.get("base") or row["base"],
                "model": mid,
                "models": models or row["models"],
                "vision": vis,
                "fallback": [f for f in (row.get("fallback") or []) if f in ids],
            })
        else:
            rows.append(row)
    connections.save(store, kind, [r for r in rows if r["kind"] == kind])
    env_off = (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"
    snapshot(load_keys=not env_off)
    return public(snapshot(load_keys=False))


def _skip_live_home(home: Path | None) -> bool:
    """Tests set DECK_STUDIO_ENV=off and must not open the user's ~/.dsh."""
    if home is not None or (os.environ.get("DSH_HOME") or "").strip():
        return False
    return (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"


def snapshot(home: Path | None = None, profile: str = DEFAULT_PROFILE, *,
             overlay: str | None = None, credentials: str | None = None,
             load_keys: bool = False) -> dict:
    """Providers and models. has_key is a boolean. load_keys copies refs into memory only."""
    root = dsh_home(home)
    prof = profile_dir(root, profile)
    patch_path = prof / "cordis.patch.yml"
    cred_path = root / ".credentials.yaml"
    skip_live = _skip_live_home(home)
    if overlay is None:
        if skip_live:
            overlay = ""
        else:
            try:
                overlay = patch_path.read_text(encoding="utf-8")
            except OSError:
                overlay = ""
    if credentials is None and cred_path.is_file() and not skip_live:
        try:
            credentials = cred_path.read_text(encoding="utf-8")
        except OSError:
            credentials = ""
    providers = parse_providers(overlay or "")
    default = parse_default_model(overlay or "")
    refs = refs_from_credentials(credentials or "")
    loaded = []
    adopt = (os.environ.get("DECK_STUDIO_DSH_KEYS") or "").strip() == "1"
    if load_keys and refs:
        loaded = apply_keys(refs, providers, adopt=adopt, default=default)
    rows = []
    for p in providers:
        env_name = p.get("apiKeyEnv") or ""
        in_file = bool(env_name and str(refs.get(env_name) or "").strip())
        has = bool(env_name and (os.environ.get(env_name) or in_file))
        if p["kind"] == "ascend" and not has:
            has = bool(provider._ascend_key_name())
        rows.append({**p, "has_key": has})
    studio = []
    if load_keys:
        studio = apply_studio(rows, default, adopt=adopt)
    return {
        "home": str(root), "profile": profile, "found": bool((overlay or "").strip()),
        "providers": rows, "default": default, "keys_loaded": loaded, "studio": studio,
    }


def public(snap: dict) -> dict:
    """Safe to return over HTTP: names, models, has_key. No key names that hold values, no values."""
    return {
        "found": bool(snap.get("found")), "profile": snap.get("profile"),
        "default": snap.get("default") or {},
        "providers": [
            {"id": p["id"], "kind": p["kind"], "label": p["label"], "base": p["base"],
             "has_key": bool(p.get("has_key")),
             "models": [{"id": m["id"], "name": m["name"], "vision": bool(m.get("vision"))} for m in p.get("models") or []],
             "key_env_set": bool(p.get("apiKeyEnv"))}
            for p in snap.get("providers") or []
        ],
    }
