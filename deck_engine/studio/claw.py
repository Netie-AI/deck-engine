"""A read of the local Claw app (skills, channels, agents, memory) and one short ask.

Claw listens on this computer (default http://127.0.0.1:8088). The studio never
follows a redirect and refuses any other host, so a setting cannot send the
request off the machine. Keys, tokens and channel secrets are dropped before
anything is returned to the browser. Binding a channel (QR code, access key)
stays in the Claw app.

Claw saves agent.json through a model that drops keys it does not know, so an
update removes fields that were only in this computer's copy. The studio keeps
the public ones (names, on/off, language, a short note) in its own store.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

_SECRET = re.compile(r"(key|token|secret|password|authorization|cookie|credential)", re.I)
_HOSTS = {"127.0.0.1", "localhost", "::1"}
READS = (
    "/api/health",
    "/api/version",
    "/api/skills",
    "/api/mcp",
    "/api/config/channels",
    "/api/gdeclaw/memory/overview",
    "/api/gdeclaw/sub-agents",
)
ASK_PATH = "/api/console/chat"


class ClawError(Exception):
    """Safe to show. Never holds a key."""


def home() -> Path:
    raw = os.environ.get("GDECLAW_HOME")
    return Path(raw).expanduser() if raw else Path.home() / ".gdeclaw"


def base_url() -> str:
    raw = (os.environ.get("GDECLAW_URL") or "http://127.0.0.1:8088").strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in _HOSTS or parsed.username or parsed.password:
        raise ClawError("Claw stays on this computer. Another address was refused.")
    return raw.rstrip("/")


def _client(timeout: float):
    import httpx
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=1.5), trust_env=False, follow_redirects=False)


def _get(path: str) -> tuple[int, object]:
    if path not in READS:
        raise ClawError("that Claw path is not one the studio calls")
    url = base_url() + path
    try:
        with _client(3.0) as c:
            r = c.get(url, headers={"Accept": "application/json", "User-Agent": "deck-studio"})
    except Exception:
        raise ClawError("Claw is not running on this computer") from None
    return r.status_code, _body(r)


def _post(path: str, body: dict, timeout: float) -> tuple[int, object]:
    if path != ASK_PATH:
        raise ClawError("that Claw path is not one the studio calls")
    url = base_url() + path
    try:
        with _client(timeout) as c:
            r = c.post(url, json=body, headers={"Accept": "application/json", "User-Agent": "deck-studio"})
    except Exception:
        raise ClawError("Claw is not running on this computer") from None
    return r.status_code, _body(r)


def _body(r) -> object:
    text = r.text[:20000]
    try:
        return json.loads(text)
    except ValueError:
        return text


def snapshot() -> dict:
    """What the Claw tab shows. Always returns, even when Claw is closed.

    Public fields are merged with the studio copy, so a name Claw dropped on
    its last save is still listed and marked kept.
    """
    return _retain(_snapshot())


def _snapshot() -> dict:
    url = ""
    try:
        url = base_url()
    except ClawError as e:
        return {"reachable": False, "url": "", "error": str(e), "skills": local_skills(),
                "channels": local_channels(), "agents": local_agents(), "mcp": local_mcp(),
                "memory": local_memory(), "model": local_model(), "version": ""}
    health = _try("/api/health")
    reachable = isinstance(health, dict) and health.get("_status") == 200
    if not reachable:
        return {"reachable": False, "url": url,
                "error": "Claw is not answering. Open it on this computer, then refresh.",
                "version": "", "skills": local_skills(), "channels": local_channels(),
                "agents": local_agents(), "mcp": local_mcp(), "memory": local_memory(),
                "model": local_model()}
    return {
        "reachable": True,
        "url": url,
        "error": "",
        "version": _version(_try("/api/version")),
        "skills": _skills(_try("/api/skills")) or local_skills(),
        "channels": _channels(_try("/api/config/channels")) or local_channels(),
        "agents": _agents(_try("/api/gdeclaw/sub-agents")) or local_agents(),
        "mcp": _mcp(_try("/api/mcp")) or local_mcp(),
        "memory": _memory(_try("/api/gdeclaw/memory/overview")) or local_memory(),
        "model": local_model(),
    }


def ask(text: str) -> dict:
    """One short request to the local console. The reply text is capped."""
    prompt = (text or "").strip()
    if not prompt:
        raise ClawError("write what you want Claw to do")
    if len(prompt) > 2000:
        raise ClawError("keep it under 2000 characters")
    status, data = 0, None
    try:
        status, data = _post(ASK_PATH, {
            "input": [{"role": "user", "content": [{"type": "text", "text": prompt}]}],
            "stream": False,
        }, 45.0)
    except ClawError:
        status = 0
    if status == 200:
        bits = []
        _texts(data, bits)
        reply = "\n".join(dict.fromkeys(b.strip() for b in bits if b and b.strip()))
        reply = reply[:4000]
        if prompt and reply.startswith(prompt):
            reply = reply[len(prompt):].strip()
        if reply:
            return {"text": reply, "by": "claw"}
    return {"text": _studio_reply(prompt), "by": "studio"}


def _studio_reply(prompt: str) -> str:
    """The same question, answered by the studio model, using only names already on the page."""
    from . import model
    if not model.available():
        raise ClawError("Claw did not take the question, and this studio has no model key. "
                        "Put ASCEND_API_KEY in ~/.deck-studio/.env and restart.")
    snap = snapshot()
    skills = ", ".join(s["name"] for s in (snap.get("skills") or [])[:12])
    channels = ", ".join(c["name"] for c in (snap.get("channels") or []) if c.get("enabled"))
    system = ("You are the helper inside this studio. Short sentences. "
              "Do not invent numbers. Do not ask for a key in the chat. "
              f"Skills on this computer: {skills or 'none'}. "
              f"Channels that are on: {channels or 'none'}. "
              f"Model name already selected: {snap.get('model') or 'not set'}.")
    try:
        text, _usage = model.ask(system, prompt, max_tokens=2000)
    except model.ModelError as e:
        raise ClawError(str(e)) from None
    reply = (text or "").strip()[:4000]
    if not reply:
        raise ClawError("the studio model returned no text")
    return reply


def start() -> dict:
    """Open the local Claw program if it is installed and not already answering."""
    if snapshot().get("reachable"):
        return {"started": False, "already": True}
    exe = Path(os.environ.get("GDECLAW_EXE") or r"D:\Program Files\GDEClaw\gdeclaw.exe")
    if exe.name.lower() != "gdeclaw.exe" or not exe.is_file():
        raise ClawError("Claw is not installed on this computer. Install it, then press Start again.")
    subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True)
    return {"started": True, "already": False}


def local_skills() -> list[dict]:
    root = home() / "workspaces" / "default" / "skills"
    out = []
    if not root.is_dir():
        return out
    for p in sorted(root.iterdir()):
        if not p.is_dir() or not (p / "SKILL.md").is_file():
            continue
        title = _heading(p / "SKILL.md") or p.name
        out.append({"name": p.name[:80], "about": title[:120], "from": "this computer"})
        if len(out) >= 80:
            break
    return out


def local_agents() -> list[dict]:
    out = []
    ws = home() / "workspaces" / "default"
    for name in ("AGENTS.md", "SOUL.md", "PROFILE.md"):
        p = ws / name
        if p.is_file():
            out.append({"name": p.stem[:80], "about": (_heading(p) or "")[:120], "enabled": True, "from": "this computer"})
    root = home() / "agents"
    if root.is_dir():
        for p in sorted(root.glob("*.md")):
            out.append({"name": p.stem[:80], "about": (_heading(p) or "")[:120], "enabled": True, "from": "this computer"})
            if len(out) >= 40:
                break
    return out[:40]


def local_channels() -> list[dict]:
    channels = _agent_json().get("channels")
    if not isinstance(channels, dict):
        return []
    return _channels({"_status": 200, **channels})


def local_mcp() -> list[dict]:
    data = _agent_json()
    clients = ((data.get("mcp") or {}).get("clients") if isinstance(data.get("mcp"), dict) else None)
    if not isinstance(clients, dict):
        return []
    out = []
    for key, cfg in clients.items():
        if not isinstance(cfg, dict):
            continue
        name = str(cfg.get("name") or key)[:80]
        out.append({"name": name, "about": str(cfg.get("description") or "")[:120],
                    "enabled": bool(cfg.get("enabled"))})
    return out[:40]


def local_model() -> str:
    data = _agent_json()
    active = data.get("active_model")
    if isinstance(active, dict):
        return str(active.get("model") or "")[:80]
    return ""


def local_memory() -> dict | None:
    root = home() / "workspaces" / "default" / "memory"
    if not root.is_dir():
        return None
    daily = sum(1 for f in root.rglob("*") if f.is_file() and f.suffix.lower() in {".md", ".txt"})
    buckets = {"preference": 0, "process": 0, "common": 0}
    for name in buckets:
        folder = root / name
        if folder.is_dir():
            buckets[name] = sum(1 for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in {".md", ".txt"})
    return {"daily_count": daily, "preference_count": buckets["preference"], "process_count": buckets["process"],
            "common_count": buckets["common"], "total_count": daily}


def _agent_json() -> dict:
    path = home() / "workspaces" / "default" / "agent.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# Top-level agent.json keys Claw already owns. Anything else short and public
# is an extra field its save would drop, so the studio copy keeps it.
_OWNED = {
    "id", "name", "description", "workspace_dir", "project_dir", "backend", "backend_settings",
    "template_id", "channels", "mcp", "heartbeat", "last_dispatch", "running", "llm_routing",
    "active_model", "fallback_models", "fallback_policy", "subagent_model", "thinking_level",
    "language", "approval_level", "system_prompt_files", "tools", "security", "acp", "plan",
    "coding_mode", "mail",
}
_ASSIGN = re.compile(r"(?i)\b(sk|ak|token|secret|password|api[_-]?key)\b\s*[:=]\s*\S+")
_PROMPT = re.compile(r"^[\w .()-]{1,40}$")


def _store_dir() -> Path:
    raw = os.environ.get("DECK_STUDIO_STORE")
    return Path(raw).expanduser() if raw else Path.home() / ".deck-studio"


def _keep_path() -> Path:
    return _store_dir() / "claw-keep.json"


def _load_keep() -> dict:
    try:
        data = json.loads(_keep_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_keep(data: dict) -> None:
    path = _keep_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _scalar(value) -> str | None:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return str(value)[:40]
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > 200 or _SECRET.search(text):
            return None
        return text[:200]
    if isinstance(value, list) and value and all(isinstance(x, str) and len(x) <= 60 for x in value[:8]):
        joined = ", ".join(x.strip() for x in value[:8] if x.strip())
        if joined and not _SECRET.search(joined) and len(joined) <= 200:
            return joined
    return None


def local_profile() -> dict:
    """Public lines from agent.json. Nested channel and tool blocks stay out."""
    data = _agent_json()
    active = data.get("active_model") if isinstance(data.get("active_model"), dict) else {}
    provider = active.get("provider_id") if isinstance(active.get("provider_id"), str) else ""
    if _SECRET.search(provider):
        provider = ""
    prompts = []
    for item in data.get("system_prompt_files") or []:
        if isinstance(item, str) and _PROMPT.match(item) and ".." not in item:
            prompts.append(item)
    extras = []
    for key, val in data.items():
        if not isinstance(key, str) or key in _OWNED or key.startswith("_") or _SECRET.search(key):
            continue
        shown = _scalar(val)
        if shown is None:
            continue
        extras.append({"name": key[:40], "value": shown})
        if len(extras) >= 20:
            break
    return {
        "name": (data.get("name") or "")[:80] if isinstance(data.get("name"), str) else "",
        "language": (data.get("language") or "")[:20] if isinstance(data.get("language"), str) else "",
        "thinking": (data.get("thinking_level") or "")[:20] if isinstance(data.get("thinking_level"), str) else "",
        "approval": (data.get("approval_level") or "")[:20] if isinstance(data.get("approval_level"), str) else "",
        "model": (active.get("model") or "")[:80] if isinstance(active.get("model"), str) else "",
        "provider": provider[:40],
        "prompts": prompts[:8],
        "extras": extras,
    }


def _rows_of(src) -> list:
    out = []
    for row in src or []:
        if not isinstance(row, dict) or not row.get("name"):
            continue
        item = {"name": str(row["name"])[:80]}
        if isinstance(row.get("about"), str) and row["about"]:
            item["about"] = row["about"][:120]
        if "enabled" in row:
            item["enabled"] = bool(row["enabled"])
        if isinstance(row.get("from"), str) and row["from"] in ("claw", "this computer"):
            item["from"] = row["from"]
        out.append(item)
        if len(out) >= 80:
            break
    return out


def _union(old, new) -> list:
    """Live rows win. A name the live read no longer has stays, marked kept."""
    fresh = _rows_of(new)
    previous = _rows_of(old)
    if not fresh:
        return [{**row, "kept": True} for row in previous]
    names = {row["name"] for row in fresh}
    extra = [{**row, "kept": True} for row in previous if row["name"] not in names]
    return (fresh + extra)[:80]


def _merge_profile(old, new) -> dict:
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    out = {}
    filled = []
    for key in ("name", "language", "thinking", "approval", "model", "provider"):
        cur = str(new.get(key) or "")[:80]
        prev = str(old.get(key) or "")[:80]
        if cur:
            out[key] = cur
        elif prev:
            out[key] = prev
            filled.append(key)
        else:
            out[key] = ""
    fresh_prompts = [str(x)[:40] for x in (new.get("prompts") or []) if isinstance(x, str)][:8]
    old_prompts = [str(x)[:40] for x in (old.get("prompts") or []) if isinstance(x, str)][:8]
    if fresh_prompts:
        out["prompts"] = fresh_prompts
    elif old_prompts:
        out["prompts"] = old_prompts
        filled.append("prompts")
    else:
        out["prompts"] = []
    fresh = {}
    for row in new.get("extras") or []:
        if isinstance(row, dict) and row.get("name") and row.get("value"):
            fresh[str(row["name"])[:40]] = str(row["value"])[:200]
    extras = [{"name": name, "value": value} for name, value in list(fresh.items())[:20]]
    for row in old.get("extras") or []:
        if not isinstance(row, dict) or not row.get("name") or row["name"] in fresh:
            continue
        extras.append({"name": str(row["name"])[:40], "value": str(row.get("value") or "")[:200], "kept": True})
        if len(extras) >= 20:
            break
    out["extras"] = extras
    out["from_keep"] = filled
    return out


def _retain(snap: dict) -> dict:
    """Merge this read with the studio copy and write the copy back."""
    old = _load_keep()
    profile = _merge_profile(old.get("profile"), local_profile())
    memory = snap.get("memory") if isinstance(snap.get("memory"), dict) else None
    if memory is None and isinstance(old.get("memory"), dict):
        memory = old["memory"]
    merged = {
        "skills": _union(old.get("skills"), snap.get("skills")),
        "channels": _union(old.get("channels"), snap.get("channels")),
        "agents": _union(old.get("agents"), snap.get("agents")),
        "mcp": _union(old.get("mcp"), snap.get("mcp")),
        "memory": memory,
        "profile": profile,
        "note": str(old.get("note") or "")[:2000],
    }
    try:
        _save_keep(merged)
    except OSError:
        pass
    out = dict(snap)
    out.update({k: merged[k] for k in ("skills", "channels", "agents", "mcp", "memory")},
               profile=profile, note=merged["note"])
    return out


def save_note(text: str) -> dict:
    """Store a short note in the studio copy. A labelled secret is blanked."""
    note = _ASSIGN.sub(lambda m: m.group(1) + "=[kept out]", (text or "").strip())[:2000]
    data = _load_keep()
    data["note"] = note
    try:
        _save_keep(data)
    except OSError:
        raise ClawError("the studio could not store that note") from None
    return {"note": note} 


def _try(path: str):
    try:
        status, data = _get(path)
    except ClawError:
        return None
    if isinstance(data, dict):
        return {"_status": status, **data}
    if isinstance(data, list):
        return {"_status": status, "_list": data}
    return {"_status": status}


def _version(data) -> str:
    if not isinstance(data, dict) or data.get("_status") != 200:
        return ""
    return str(data.get("version") or "")[:40]


def _skills(data) -> list[dict]:
    rows = _rows(data)
    out = []
    for row in rows:
        if isinstance(row, str):
            out.append({"name": row[:80], "about": "", "from": "claw"})
            continue
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or row.get("skill_name") or "")[:80]
        if not name:
            continue
        about = str(row.get("description") or row.get("about") or "")[:120]
        out.append({"name": name, "about": about, "from": "claw"})
    return out[:80]


def _agents(data) -> list[dict]:
    rows = _rows(data)
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        rows = data["items"]
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")[:80]
        if not name:
            continue
        out.append({"name": name, "about": str(row.get("description") or "")[:120],
                    "enabled": row.get("enabled") is not False, "from": "claw"})
    return out[:40]


def _mcp(data) -> list[dict]:
    out = []
    for row in _rows(data):
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or row.get("key") or row.get("display_name") or "")[:80]
        if not name:
            continue
        out.append({"name": name, "about": str(row.get("description") or "")[:120],
                    "enabled": bool(row.get("enabled", True))})
    return out[:40]


def _channels(data) -> list[dict]:
    if not isinstance(data, dict) or data.get("_status") not in (None, 200):
        return []
    out = []
    for name, cfg in data.items():
        if name.startswith("_") or not isinstance(cfg, dict):
            continue
        out.append({"name": str(name)[:40], "enabled": bool(cfg.get("enabled"))})
    out.sort(key=lambda c: (not c["enabled"], c["name"]))
    return out


def _memory(data) -> dict | None:
    if not isinstance(data, dict) or data.get("_status") != 200:
        return None
    keep = ("daily_count", "preference_count", "process_count", "common_count", "total_count")
    return {k: int(data.get(k) or 0) for k in keep}


def _rows(data) -> list:
    if isinstance(data, dict) and isinstance(data.get("_list"), list):
        return data["_list"][:80]
    if isinstance(data, list):
        return data[:80]
    return []


def _texts(obj, out: list, depth: int = 0) -> None:
    if depth > 8 or len(out) > 30:
        return
    if isinstance(obj, dict):
        if isinstance(obj.get("text"), str) and obj.get("type") in (None, "text", "output_text"):
            out.append(obj["text"][:2000])
        elif isinstance(obj.get("content"), str):
            out.append(obj["content"][:2000])
        for k, v in obj.items():
            if _SECRET.search(str(k)):
                continue
            _texts(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj[:40]:
            _texts(v, out, depth + 1)


def _heading(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:12]:
            line = line.strip().lstrip("#").strip()
            if line and not line.startswith("---"):
                return line[:120]
    except OSError:
        return ""
    return ""
