"""The one place App Studio calls a model: the Cursor Cloud Agents API, v1.

Documented at docs.grok.com/build/agents-window/cloud-agent/api/endpoints.md (cursor.com/docs redirects
there; read 2026-12-01). Base https://api.cursor.com/v1, auth "Authorization: Bearer <key>" (Basic with the
key as user name behaves the same). Used here:

    POST /v1/agents                       {"prompt": {"text": ...}}  -> {"agent": {"id", ...}, "run": {"id", "status"}}
                                          no "repos" and no "env": a no-repo agent (must be enabled for the account)
    GET  /v1/agents/{id}/runs/{runId}     -> {"status", "result", ...}; status CREATING, RUNNING or
                                          WAITING_FOR_BACKGROUND_WORK while active, then FINISHED, ERROR, CANCELLED
                                          or EXPIRED; "result" is the final assistant reply text
    POST /v1/agents/{id}/runs             {"prompt": {"text": ...}} -> {"run": {...}}; 409 agent_busy while a run is active
    GET  /v1/agents/{id}/artifacts        -> {"items": [{"path", "sizeBytes", "updatedAt"}]}
    GET  /v1/agents/{id}/artifacts/download?path=...  -> {"url", "expiresAt"} (a 15-minute presigned S3 URL)

Errors come as {"error": {"code", "message"}}; 429 carries Retry-After (seconds). The key is CURSOR_API_KEY,
read by deck_engine/studio/model.load_env (environment, ~/.deck-studio/.env, the checkout .env or the saved
Windows variables). It is sent to api.cursor.com only, never logged, stored or returned to the browser.
"""
from __future__ import annotations

import os
import re
import time
from urllib.parse import urlparse

from deck_engine.studio import model as _model   # loads the allowed key names from the private .env files

BASE = os.environ.get("APP_STUDIO_CURSOR_BASE", "https://api.cursor.com/v1").rstrip("/")
ACTIVE = {"CREATING", "RUNNING", "WAITING_FOR_BACKGROUND_WORK"}
DONE = {"FINISHED", "ERROR", "CANCELLED", "EXPIRED"}
TIMEOUT = int(os.environ.get("APP_STUDIO_TIMEOUT", "1200"))     # seconds a run may take
POLL = float(os.environ.get("APP_STUDIO_POLL", "3"))
ARTIFACT_HOSTS = (".amazonaws.com",)


class CursorError(Exception):
    """A call that did not produce a usable answer. The message is safe to show (it never holds the key)."""

    def __init__(self, msg: str, code: str = ""):
        super().__init__(msg)
        self.code = code


def available() -> bool:
    return bool(os.environ.get("CURSOR_API_KEY"))


def credential() -> dict:
    s = _model._SOURCE.get("CURSOR_API_KEY")
    src = None if not available() else "windows" if s == "windows" else "file" if s else "environment"
    return {"found": available(), "from": src, "file": s if src == "file" else str(_model.ENV_FILE)}


def model_id() -> str | None:
    """An explicit model id from GET /v1/models, or none: Cursor then uses the user's, team's or system default."""
    m = (os.environ.get("APP_STUDIO_CURSOR_MODEL") or "").strip()
    return m if re.fullmatch(r"[A-Za-z0-9._\-]{2,80}", m) else None


def _client():
    import httpx
    return httpx.Client(base_url=BASE, timeout=httpx.Timeout(60.0, connect=15.0),
                        headers={"Authorization": f"Bearer {os.environ.get('CURSOR_API_KEY', '')}",
                                 "Content-Type": "application/json", "User-Agent": "app-studio"})


def _message(r) -> tuple[str, str]:
    try:
        j = r.json()
    except ValueError:
        return "", ""
    e = j.get("error") if isinstance(j, dict) else None
    if isinstance(e, dict):
        return str(e.get("code") or ""), str(e.get("message") or "")[:200]
    return "", str(j.get("message") or e or "")[:200] if isinstance(j, dict) else ""


def request(method: str, path: str, body: dict | None = None, params: dict | None = None, tries: int = 4) -> dict:
    if not available():
        raise CursorError("no Cursor key: set CURSOR_API_KEY in the environment that starts the studio", "no_key")
    import httpx
    for attempt in range(tries):
        try:
            with _client() as c:
                r = c.request(method, path, json=body, params=params)
        except httpx.HTTPError:
            if attempt + 1 < tries:
                time.sleep(2 * (attempt + 1))
                continue
            raise CursorError("cannot reach the Cursor API (network or proxy)", "network") from None
        if r.status_code < 300:
            try:
                return r.json()
            except ValueError:
                raise CursorError("the Cursor API returned something that is not JSON", "bad_reply") from None
        code, msg = _message(r)
        if r.status_code == 429 and attempt + 1 < tries:
            try:
                wait = min(60.0, float(r.headers.get("Retry-After") or 5))
            except ValueError:
                wait = 5.0
            time.sleep(wait)
            continue
        if r.status_code >= 500 and attempt + 1 < tries:
            time.sleep(2 * (attempt + 1))
            continue
        raise CursorError(_explain(r.status_code, code, msg), code or str(r.status_code))
    raise CursorError("the Cursor API kept refusing; try again later", "retry")


def _explain(status: int, code: str, msg: str) -> str:
    if status == 401:
        return "the Cursor API refused the key (401); check CURSOR_API_KEY or make a new key"
    if code in ("feature_unavailable", "plan_required") or status == 403:
        return ("the Cursor key may not start a cloud agent without a repository (403"
                + (f" {code}" if code else "") + "): no-repo agents must be enabled for the account or team")
    if status == 404:
        return f"the Cursor API did not find it (404{' ' + code if code else ''})"
    if status == 409:
        return f"the Cursor agent is busy or archived (409 {code})"
    if status == 429:
        return "the Cursor API is rate limiting this key (429); try again in a minute"
    return f"the Cursor API failed ({status}{' ' + code if code else ''}){': ' + msg if msg else ''}"


def launch(text: str, name: str = "App Studio") -> tuple[str, str]:
    """A no-repo agent with one prompt. Returns (agent id, run id)."""
    body: dict = {"prompt": {"text": text}, "name": name[:60]}
    if model_id():
        body["model"] = {"id": model_id()}
    j = request("POST", "/agents", body)
    a, r = j.get("agent") or {}, j.get("run") or {}
    if not a.get("id") or not r.get("id"):
        raise CursorError("the Cursor API did not return an agent and a run", "bad_reply")
    return a["id"], r["id"]


def follow_up(agent_id: str, text: str, wait_busy: float = 120) -> str:
    """A new run on an existing agent. Waits while the agent is busy (409 agent_busy). Returns the run id."""
    t0 = time.time()
    while True:
        try:
            j = request("POST", f"/agents/{agent_id}/runs", {"prompt": {"text": text}})
        except CursorError as e:
            if e.code == "agent_busy" and time.time() - t0 < wait_busy:
                time.sleep(POLL * 2)
                continue
            raise
        r = j.get("run") or {}
        if not r.get("id"):
            raise CursorError("the Cursor API did not return a run", "bad_reply")
        return r["id"]


def wait(agent_id: str, run_id: str, progress=None, timeout: float | None = None) -> dict:
    """Poll the run until it ends. FINISHED returns the run; any other end raises."""
    t0 = time.time()
    limit = timeout or TIMEOUT
    while True:
        run = request("GET", f"/agents/{agent_id}/runs/{run_id}")
        st = run.get("status") or ""
        if progress:
            progress(st, round(time.time() - t0))
        if st == "FINISHED":
            return run
        if st in DONE:
            raise CursorError(f"the Cursor agent run ended {st.lower()}", st.lower())
        if time.time() - t0 > limit:
            raise CursorError(f"the Cursor agent did not finish in {limit // 60} minutes", "timeout")
        time.sleep(POLL)


def ask(text: str, agent_id: str | None = None, progress=None, fresh: str | None = None) -> tuple[str, str]:
    """One prompt, as a follow-up on the agent when there is one, else to a new agent. A new agent has not seen
    the earlier runs, so it gets `fresh` (the prompt with its context) when given. Returns (agent id, reply)."""
    if agent_id:
        try:
            run_id = follow_up(agent_id, text)
        except CursorError as e:
            if e.code not in ("404", "not_found", "agent_not_found", "agent_archived", "run_not_found"):
                raise
            agent_id = None
    if not agent_id:
        agent_id, run_id = launch(fresh or text)
    run = wait(agent_id, run_id, progress)
    return agent_id, str(run.get("result") or "")


def artifacts(agent_id: str) -> list[dict]:
    return [i for i in (request("GET", f"/agents/{agent_id}/artifacts").get("items") or []) if isinstance(i, dict)]


def download(agent_id: str, path: str, max_bytes: int = 2_000_000) -> bytes:
    """One artifact: the API gives a presigned URL; only an https URL on the documented storage host is fetched."""
    import httpx
    j = request("GET", f"/agents/{agent_id}/artifacts/download", params={"path": path})
    url = str(j.get("url") or "")
    u = urlparse(url)
    if u.scheme != "https" or not any((u.hostname or "").endswith(h) for h in ARTIFACT_HOSTS):
        raise CursorError("the artifact link is not on the documented storage host; not fetched", "bad_url")
    with httpx.Client(timeout=60, follow_redirects=False) as c:
        r = c.get(url)
    if r.status_code != 200 or len(r.content) > max_bytes:
        raise CursorError(f"could not fetch the artifact {path} ({r.status_code})", "artifact")
    return r.content
