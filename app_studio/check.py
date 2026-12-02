"""Governance for an app: decides ship or not, like critic.py for decks.

Static: index.html is there and loads data.js; no external URL, no network call (fetch, XMLHttpRequest,
WebSocket, EventSource, sendBeacon, import()); allowed file types; at most 40 files and 2 MB; no personal
identifier in any file; every figure typed into a page traces to the tables or the files; lang, title and
viewport present. Run: the app is opened in headless Chrome from disk with every network request blocked;
a script error, a blocked request or an empty page is a fail. A screenshot of the first screen is kept.
"""
from __future__ import annotations

import html as _html
import json
import re
from contextlib import nullcontext
from pathlib import Path

from deck_engine.studio import privacy, trace

EXT = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
       ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
       ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon",
       ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}
TEXT = {".html", ".css", ".js", ".json", ".svg", ".txt", ".md"}
MAX_FILES = 40
MAX_BYTES = 2_000_000
PATH = re.compile(r"^[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*\.[A-Za-z0-9]{1,5}$")
NET = re.compile(r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\s*\(|\bEventSource\s*\(|\bsendBeacon\s*\(|\bimport\s*\(|"
                 r"\bnew\s+Worker\s*\(\s*['\"]https?:")
EVAL = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(|set(?:Timeout|Interval)\s*\(\s*['\"]")
ANCHOR = re.compile(r"<a\b[^>]*\bhref\s*=\s*[\"'](?:https?:)?//[^\"']+[\"']", re.I)
URL = re.compile(r"(?:https?:)?//(?!www\.w3\.org/)(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?::\d+)?(?:/[^\s\"'<>)]*)?", re.I)
URL_CTX = re.compile(r"(?:https?:|[\"'(=]\s*)//", re.I)
LOCK = None   # the studio sets its render semaphore here: one headless browser at a time
DATA_JS = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"'](?:\./)?data\.js[\"']", re.I)


def safe_path(p: str) -> str | None:
    p = str(p or "").strip().replace("\\", "/").lstrip("/")
    while p.startswith("./"):
        p = p[2:]
    if p.startswith("app/") and p.count("/") >= 1:
        p = p[4:]
    if not PATH.match(p) or ".." in p.split("/") or Path(p).suffix.lower() not in EXT:
        return None
    return p


def visible_text(page: str) -> str:
    t = re.sub(r"<(script|style|template|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    t = re.sub(r"<!--.*?-->", " ", t, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", _html.unescape(t)).strip()


def _issue(rule, severity, msg, file=""):
    return {"rule": rule, "severity": severity, "msg": msg, "file": file}


def static(files: dict[str, bytes], *, private: list[dict], rows: dict[str, list[dict]], free_text: str) -> list[dict]:
    out = []
    if "index.html" not in files:
        return [_issue("entry", "fail", "there is no index.html")]
    if len(files) > MAX_FILES:
        out.append(_issue("size", "fail", f"{len(files)} files; at most {MAX_FILES}"))
    total = sum(len(b) for b in files.values())
    if total > MAX_BYTES:
        out.append(_issue("size", "fail", f"{total / 1e6:.1f} MB; at most {MAX_BYTES / 1e6:.0f} MB"))
    ids = [p for p in private or [] if p.get("kind") in privacy.IDS | {"email", "phone"} and len(p.get("value", "")) >= 4]
    for path, blob in sorted(files.items()):
        ext = Path(path).suffix.lower()
        if ext not in TEXT:
            continue
        s = blob.decode("utf-8", "replace")
        if path != "data.js":
            if NET.search(s):
                out.append(_issue("network", "fail", f"{path} calls the network ({NET.search(s).group(0).strip()}); the app must work from data.js alone", path))
            links = ANCHOR.findall(s)
            rest = ANCHOR.sub(" ", s)
            hosts = sorted({m.group(0)[:60] for m in URL.finditer(rest) if URL_CTX.search(rest[max(0, m.start() - 3):m.start() + 8])})
            if hosts:
                out.append(_issue("external", "fail", f"{path} points outside the app: {', '.join(hosts[:3])}", path))
            if links:
                out.append(_issue("link", "warn", f"{path} links to {len(links)} outside page(s); they will not open in the preview", path))
            if EVAL.search(s):
                out.append(_issue("eval", "warn", f"{path} runs code from a string ({EVAL.search(s).group(0).strip()})", path))
        for p in ids:
            if p["value"] in s:
                out.append(_issue("sensitive", "fail", f"a {p['kind']} is in {path} ({p['masked']})", path))
    page = files["index.html"].decode("utf-8", "replace")
    if not DATA_JS.search(page):
        out.append(_issue("data", "fail", "index.html does not load data.js, so the app does not show the studio's data", "index.html"))
    if not re.search(r"<html\b[^>]*\blang\s*=", page, re.I):
        out.append(_issue("lang", "warn", "<html> has no lang", "index.html"))
    if not re.search(r"<title>\s*\S", page, re.I):
        out.append(_issue("title", "warn", "the page has no <title>", "index.html"))
    if not re.search(r"<meta\b[^>]*name\s*=\s*[\"']viewport", page, re.I):
        out.append(_issue("viewport", "warn", "no viewport meta: the app will not fit a phone", "index.html"))
    for path, blob in files.items():
        if path.endswith(".html"):
            text = visible_text(blob.decode("utf-8", "replace"))
            for u in trace.check({"slides": [{"text": text}]}, rows, free_text)[:6]:
                out.append(_issue("untraced", "fail", f"{path} types the figure {u['figure']}, which traces to no table or file", path))
    return out


def run(site_dir: Path, shot: Path | None = None, timeout_ms: int = 8000) -> list[dict]:
    """Open the app from disk in headless Chrome, network blocked; click every tab. Script errors, blocked
    requests and an empty page are fails. Saves a 1280x800 screenshot of the first screen to `shot`."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [_issue("run", "warn", "the app was not run: Playwright is not installed")]
    errors, blocked = [], []
    out = []
    with (LOCK or nullcontext()), sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                break
            except Exception:
                continue
        if browser is None:
            return [_issue("run", "warn", "the app was not run: no Chrome, Edge or Playwright Chromium found")]
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
            root = site_dir.resolve().as_uri()

            def route(r):
                u = r.request.url
                if u.startswith("file:") and u.startswith(root):
                    return r.continue_()
                if u.startswith(("data:", "blob:", "about:")):
                    return r.continue_()
                blocked.append(u[:120])
                return r.abort()
            ctx.route("**/*", route)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)[:300]))
            page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
            page.goto((site_dir / "index.html").resolve().as_uri(), wait_until="load", timeout=timeout_ms)
            page.wait_for_timeout(400)
            words = page.evaluate("() => (document.body && document.body.innerText || '').trim().length")
            if shot:
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot))
            tabs = page.locator("[role=tab]")
            for i in range(min(tabs.count(), 8)):
                try:
                    tabs.nth(i).click(timeout=1500)
                    page.wait_for_timeout(150)
                except Exception:
                    pass
            if tabs.count():
                tabs.nth(0).click(timeout=1500)
        except Exception as e:
            out.append(_issue("run", "fail", f"the app did not open: {type(e).__name__}: {str(e)[:160]}"))
            words = 1
        finally:
            browser.close()
    for e in list(dict.fromkeys(errors))[:5]:
        out.append(_issue("script", "fail", f"script error: {e}"))
    for u in list(dict.fromkeys(blocked))[:5]:
        out.append(_issue("network", "fail", f"the app tried to load {u} (blocked)"))
    if not words:
        out.append(_issue("empty", "fail", "the first screen shows no text"))
    return out


def report(issues: list[dict], files: dict[str, bytes]) -> dict:
    fails = sum(1 for x in issues if x["severity"] == "fail")
    warns = sum(1 for x in issues if x["severity"] == "warn")
    return {"issues": issues, "fails": fails, "warns": warns, "ok": fails == 0,
            "score": max(0, 100 - 25 * fails - 6 * warns),
            "files": [{"path": k, "bytes": len(v)} for k, v in sorted(files.items())],
            "bytes": sum(len(v) for v in files.values())}


def summary_line(rep: dict) -> str:
    return f"score {rep.get('score', '-')}, {rep.get('fails', 0)} fail(s), {rep.get('warns', 0)} warning(s)"


def as_json(files: dict[str, bytes], skip: tuple[str, ...] = ("data.js",), cap: int = 120_000) -> str:
    """The app's text files for a prompt, data.js left out (the model gets its shape, not its rows)."""
    out, used = [], 0
    for path in sorted(files, key=lambda p: (p != "index.html", p)):
        if path in skip or Path(path).suffix.lower() not in TEXT:
            continue
        s = files[path].decode("utf-8", "replace")
        if used + len(s) > cap:
            s = s[:max(0, cap - used)] + "\n/* cut */"
        out.append({"path": path, "content": s})
        used += len(s)
        if used >= cap:
            break
    return json.dumps({"files": out}, ensure_ascii=False)
