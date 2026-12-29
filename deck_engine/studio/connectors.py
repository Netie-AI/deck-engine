"""Connectors: places the person points the studio at, to read a file and add it to a project as a paper.

folder  a folder on this computer, read on demand, never outside it
web     a public https page or file (pages become Markdown)
http    a JSON or CSV address of an internal system, with an optional header
mcp     an MCP server over streamable HTTP; only reading tools are called

STORE/connectors.json (owner only) holds the settings. A header value (the secret) goes to the private
env file through connections.set_env and is never returned or logged. See docs/SKILLS-CONNECTORS.md.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import ssl
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import getproxies, proxy_bypass

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import connections, model

KINDS = ("folder", "mcp", "web", "http")
MAX_FETCH = 30_000_000
MAX_MCP = 10_000_000
TAKEN_SECONDS = 3600
TIMEOUT = 30.0
CID = re.compile(r"^[0-9a-f]{10}$")
TOKEN = re.compile(r"^[0-9a-f]{32}$")
HEADER = re.compile(r"^[A-Za-z0-9\-]{1,60}$")
NOT_HEADERS = {"host", "content-length", "content-type", "connection", "transfer-encoding", "accept", "mcp-session-id"}
READ_NAME = re.compile(r"^(?i:get|list|search|read|find|query)($|[_\-.]|[A-Z0-9])")
SECRET_PARAM = re.compile(r"(?i)^(api[_-]?key|key|token|access[_-]?token|secret|password|passwd|pwd|auth|sig|signature)$")
_LOCK = threading.RLock()


class ConnectorError(ValueError):
    def __init__(self, message="", status_code=None):
        super().__init__(message)
        self.status_code = status_code


# ------------------------------------------------------------------ addresses
def _resolve(host: str, port: int) -> list[str]:
    try:
        return list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        raise ConnectorError(f"找不到这个地址：{host}") from None


def _ip(text: str):
    ip = ipaddress.ip_address(text.split("%")[0])
    if ip.version == 6:
        ip = ip.ipv4_mapped or ip.sixtofour or ip
    return ip


def _proxied(host: str) -> bool:
    return bool(getproxies().get("https")) and not proxy_bypass(host)


def parse_url(url: str, https_only: bool = False):
    url = (url or "").strip()
    try:
        u = urlsplit(url)
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise ConnectorError("地址格式不对") from None
    if u.scheme not in (("https",) if https_only else ("http", "https")):
        raise ConnectorError("地址要以 https:// 开头" if https_only else "地址要以 http:// 或 https:// 开头")
    if not u.hostname or len(url) > 2000 or any(c <= " " or c == "\\" for c in url):
        raise ConnectorError("地址格式不对")
    if u.username is not None or u.password is not None:
        raise ConnectorError("地址里不要带用户名或密码，请用请求头")
    return u, u.hostname, port


def _origin(url: str) -> tuple:
    u, host, port = parse_url(url)
    return u.scheme, host, port


def _client(trust_env: bool) -> httpx.Client:
    # the system certificate store, so a company CA installed on this computer works
    return httpx.Client(timeout=TIMEOUT, trust_env=trust_env, follow_redirects=False, verify=ssl.create_default_context())


def _read(r: httpx.Response, cap: int, deadline: float):
    size = 0
    for chunk in r.iter_bytes():
        size += len(chunk)
        if size > cap:
            raise ConnectorError(f"内容太大（超过 {cap // 1_000_000} MB）")
        if time.monotonic() > deadline:
            raise ConnectorError("对方回得太慢，已停止")
        yield chunk


def fetch_public(url: str, cap: int = MAX_FETCH) -> tuple[str, str, bytes]:
    """GET a public https address: (final url, content type, bytes). Every hop is checked, private
    addresses are refused, and without a proxy the connection goes to the address that was checked."""
    deadline = time.monotonic() + 120
    for _ in range(6):
        u, host, port = parse_url(url, https_only=True)
        ips = _resolve(host, port)
        if not ips or any(not _ip(i).is_global or _ip(i).is_multicast for i in ips):
            raise ConnectorError(f"{host} 是本机或内网地址，这里只能读公开网页")
        headers = {"User-Agent": "deck-studio", "Accept-Encoding": "identity"}
        proxied = _proxied(host)
        target, ext = url, {}
        if not proxied:
            ip = f"[{ips[0]}]" if ":" in ips[0] else ips[0]
            target = urlunsplit((u.scheme, f"{ip}:{port}", u.path or "/", u.query, ""))
            headers["Host"] = u.netloc
            ext = {"sni_hostname": host}
        try:
            with _client(proxied) as c, c.stream("GET", target, headers=headers, extensions=ext) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise ConnectorError(f"对方返回 {r.status_code}", status_code=r.status_code)
                return url, r.headers.get("content-type", ""), b"".join(_read(r, cap, deadline))
        except httpx.HTTPError as e:
            raise ConnectorError(f"连不上 {host}（{type(e).__name__}）") from None
    raise ConnectorError("跳转次数太多")


def _own_address(url: str, secret: bool) -> bool:
    """An address the person typed for mcp or http: this computer and the intranet are fine.
    Returns whether the system proxy applies."""
    u, host, port = parse_url(url)
    ips = [_ip(i) for i in _resolve(host, port)]
    if any(i.is_link_local or i.is_multicast or i.is_unspecified for i in ips):
        raise ConnectorError(f"{host} 这类地址不允许")
    public = any(i.is_global for i in ips)
    if secret and public and u.scheme != "https":
        raise ConnectorError("公网地址带密钥时必须用 https")
    return public


def _send(c: httpx.Client, method: str, url: str, headers: dict, body: bytes | None = None):
    """One request with redirects followed only within the same scheme, host and port, so the
    secret header never reaches another server. The caller closes the response."""
    start = _origin(url)
    for _ in range(4):
        r = c.send(c.build_request(method, url, headers=headers, content=body), stream=True)
        if r.status_code not in (301, 302, 303, 307, 308) or not r.headers.get("location"):
            return r
        nxt = urljoin(url, r.headers["location"])
        r.close()
        if _origin(nxt) != start:
            raise ConnectorError("对方要跳转到另一个地址，为了保护密钥没有跟过去。请直接填最终地址")
        url = nxt
    raise ConnectorError("跳转次数太多")


# ------------------------------------------------------------------ storage
def _file(store: Path) -> Path:
    return store / "connectors.json"


def _load(store: Path) -> dict:
    try:
        got = json.loads(_file(store).read_text("utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    tmp.replace(path)


def _dump(store: Path, all_: dict) -> None:
    _write_private(_file(store), json.dumps(all_, ensure_ascii=False, indent=1).encode("utf-8"))


def _env_name(cid: str) -> str:
    return f"DECK_STUDIO_CONNECTOR_{cid.upper()}_SECRET"


def _secret(cid: str) -> str:
    try:
        lines = model.ENV_FILE.read_text("utf-8-sig").splitlines()
    except OSError:
        return ""
    pre = _env_name(cid) + "="
    return next((ln[len(pre):] for ln in reversed(lines) if ln.startswith(pre)), "")


def _set_secret(cid: str, value: str) -> None:
    name = _env_name(cid)
    if value and not all(" " <= ch <= "~" for ch in value):
        raise ConnectorError("密钥里只能是普通英文字符，不能换行")
    if not value and not _secret(cid):
        return
    if name not in model.ENV_NAMES:          # set_env writes only names the studio knows
        model.ENV_NAMES = (*model.ENV_NAMES, name)
    try:
        connections.set_env(model.ENV_FILE, name, value)
    except connections.ConfigError:
        raise ConnectorError("密钥太长或格式不对") from None
    os.environ.pop(name, None)               # read from the file when needed, not handed to child processes


def _public_view(c: dict) -> dict:
    return {**c, "has_secret": bool(_secret(c["id"]))}


def _get(store: Path, cid: str) -> dict:
    c = _load(store).get(cid) if CID.match(cid or "") else None
    if not c:
        raise ConnectorError("没有这个连接")
    return c


def _check_folder(path: str) -> str:
    p = Path((path or "").strip()).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise ConnectorError("请填一个本机上存在的文件夹的完整路径")
    p = p.resolve()
    private = model.ENV_FILE.parent.resolve()
    if p == Path(p.anchor):
        raise ConnectorError("不能连接整个磁盘，请选一个具体的文件夹")
    if p == private or private in p.parents:
        raise ConnectorError("这个文件夹里有密钥，不能连接")
    return str(p)


def _check_url(kind: str, url: str) -> str:
    u, _, _ = parse_url(url, https_only=kind == "web")
    if any(SECRET_PARAM.match(k) for k, _ in parse_qsl(u.query)):
        raise ConnectorError("地址里带了密钥参数，请改用请求头和密钥框")
    return url.strip()


def _clean(kind: str, name: str, url: str, path: str, header: str) -> dict:
    name = (name or "").strip()
    if not 1 <= len(name) <= 80:
        raise ConnectorError("请给连接起个名字（80 字以内）")
    out = {"kind": kind, "name": name}
    if kind == "folder":
        out["path"] = _check_folder(path)
        return out
    out["url"] = _check_url(kind, url)
    if kind != "web":
        header = (header or "").strip() or "Authorization"
        if not HEADER.match(header) or header.lower() in NOT_HEADERS:
            raise ConnectorError("这个请求头名字不能用")
        out["header"] = header
    return out


def listing(store: Path) -> list[dict]:
    return [_public_view(c) for c in _load(store).values()]


def add(store: Path, kind: str, name: str, url: str = "", path: str = "", header: str = "", secret: str = "") -> dict:
    if kind not in KINDS:
        raise ConnectorError("类型只能是 folder、mcp、web、http")
    if secret and kind not in ("mcp", "http"):
        raise ConnectorError("只有 mcp 和 http 连接可以带密钥")
    with _LOCK:
        all_ = _load(store)
        if len(all_) >= 50:
            raise ConnectorError("连接太多了（最多 50 个）")
        c = {"id": secrets.token_hex(5), **_clean(kind, name, url, path, header)}
        _set_secret(c["id"], (secret or "").strip())
        all_[c["id"]] = c
        _dump(store, all_)
    return _public_view(c)


def change(store: Path, cid: str, name: str | None = None, url: str | None = None, path: str | None = None,
           header: str | None = None, secret: str | None = None) -> dict:
    with _LOCK:
        all_, old = _load(store), _get(store, cid)
        pick = lambda new, key: old.get(key, "") if new is None else new
        c = {"id": cid, **_clean(old["kind"], pick(name, "name"), pick(url, "url"), pick(path, "path"), pick(header, "header"))}
        if secret is not None and secret and old["kind"] not in ("mcp", "http"):
            raise ConnectorError("只有 mcp 和 http 连接可以带密钥")
        if "url" in c and _origin(c["url"]) != _origin(old["url"]) and secret is None:
            secret = ""                       # a new server never gets the old server's key
        if secret is not None:
            _set_secret(cid, secret.strip())
        all_[cid] = c
        _dump(store, all_)
    return _public_view(c)


def delete(store: Path, cid: str) -> None:
    with _LOCK:
        _get(store, cid)
        all_ = _load(store)
        _set_secret(cid, "")
        del all_[cid]
        _dump(store, all_)


def _headers(c: dict) -> tuple[dict, str]:
    value = _secret(c["id"])
    h = {"User-Agent": "deck-studio", "Accept-Encoding": "identity"}
    if value:
        name = c.get("header") or "Authorization"
        h[name] = value if " " in value or name.lower() != "authorization" else f"Bearer {value}"
    return h, value


def _redact(text: str, secret: str) -> str:
    for part in [secret, *secret.split()]:
        if len(part) >= 6:
            text = connections._redact(text, part)
    return text


def _safe_name(name: str, default: str = "file") -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', "_", name).strip(" ._")
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:110] + dot + ext[:8]) if dot else name[:120]
    return name or default


# ------------------------------------------------------------------ folder
def _inside(root: Path, p: Path) -> bool:
    """p, with every link followed, is a visible thing below root."""
    try:
        real = p.resolve()
        rel = real.relative_to(root)
        if real == model.ENV_FILE.resolve():     # the key file, wherever the person put it
            return False
    except (ValueError, OSError, RuntimeError):
        return False
    return not any(part.startswith(".") for part in rel.parts)


def _folder_search(c: dict, q: str) -> list[dict]:
    root = Path(c["path"]).resolve()
    q = (q or "").strip().lower()
    out, seen = [], 0
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in sorted(files):
            seen += 1
            p = Path(base) / f
            rel = p.relative_to(root).as_posix()
            if f.startswith(".") or q not in rel.lower() or not _inside(root, p) or not p.is_file():
                continue
            out.append({"what": rel, "name": f, "size": p.stat().st_size, "about": rel})
            if len(out) >= 100:
                return out
        if seen > 20000:
            break
    return out


def _folder_take(c: dict, what: str) -> tuple[str, bytes]:
    root = Path(c["path"]).resolve()
    rel = Path(what or "")
    if not what or rel.is_absolute() or rel.drive or ".." in rel.parts or not _inside(root, root / rel):
        raise ConnectorError("只能读这个文件夹里面的文件")
    p = (root / rel).resolve()
    if not p.is_file():
        raise ConnectorError("没有这个文件")
    fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as f:
        data = f.read(MAX_FETCH + 1)
    if len(data) > MAX_FETCH:
        raise ConnectorError(f"文件太大（超过 {MAX_FETCH // 1_000_000} MB）")
    return _safe_name(p.name), data


# ------------------------------------------------------------------ web and http
class _Md(HTMLParser):
    """Enough of a page to read it: headings, paragraphs, lists, table rows."""
    SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "template"}
    BLOCK = {"p", "div", "br", "tr", "table", "ul", "ol", "section", "article", "pre", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK or re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))


def html_to_md(text: str) -> str:
    p = _Md()
    p.feed(text)
    lines = [ln.strip() for ln in "".join(p.out).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def _named(url: str, ctype: str) -> str:
    name = _safe_name(unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]), "page")
    ctype = ctype.split(";")[0].strip().lower()
    ext = {"application/json": ".json", "text/csv": ".csv", "text/plain": ".txt", "text/markdown": ".md"}.get(ctype) or mimetypes.guess_extension(ctype) or ""
    return name if not ext or name.lower().endswith(ext) else name + ext


def _web_take(c: dict, what: str) -> tuple[str, bytes]:
    url = urljoin(c["url"], what) if what else c["url"]
    if parse_url(url, https_only=True)[1] != parse_url(c["url"])[1]:
        raise ConnectorError("只能读这个网站上的地址")
    final, ctype, data = fetch_public(url)
    if "html" in ctype.lower():
        m = re.search(r"charset=([\w\-]+)", ctype, re.I)
        try:
            text = data.decode(m.group(1) if m else "utf-8", "replace")
        except LookupError:
            text = data.decode("utf-8", "replace")
        stem = _safe_name(unquote(urlsplit(final).path.rstrip("/").rsplit("/", 1)[-1]).rsplit(".", 1)[0], "page")
        return stem + ".md", html_to_md(text).encode("utf-8")
    return _named(final, ctype), data


def _http_take(c: dict, args: dict) -> tuple[str, bytes]:
    u = urlsplit(c["url"])
    extra = [(str(k), str(v)) for k, v in (args or {}).items()]
    url = urlunsplit((u.scheme, u.netloc, u.path, urlencode([*parse_qsl(u.query, keep_blank_values=True), *extra]), ""))
    headers, secret = _headers(c)
    public = _own_address(url, bool(secret))
    try:
        with _client(public) as client:
            r = _send(client, "GET", url, headers)
            try:
                if r.status_code != 200:
                    raise ConnectorError(f"对方返回 {r.status_code}")
                data = b"".join(_read(r, MAX_FETCH, time.monotonic() + 120))
                ctype = r.headers.get("content-type", "")
            finally:
                r.close()
    except httpx.HTTPError as e:
        raise ConnectorError(f"连不上（{type(e).__name__}）") from None
    name = _named(url, ctype)
    if not name.lower().endswith((".json", ".csv", ".tsv", ".txt")):
        name += ".json" if data.lstrip()[:1] in (b"{", b"[") else ".csv"
    return name, data


# ------------------------------------------------------------------ mcp
class _Mcp:
    """One short session with an MCP server over streamable HTTP."""

    def __init__(self, c: dict):
        self.url = c["url"]
        self.headers, self.secret = _headers(c)
        self.headers |= {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        self.client = None
        self.n = 0

    def __enter__(self):
        self.client = _client(_own_address(self.url, bool(self.secret)))
        try:
            got = self.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "deck-studio", "version": "1"}})
            self.headers["MCP-Protocol-Version"] = str(got.get("protocolVersion") or "2025-06-18")[:20]
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
        except BaseException:
            self.client.close()
            raise
        return self

    def __exit__(self, *a):
        try:
            if "Mcp-Session-Id" in self.headers:
                self.client.delete(self.url, headers=self.headers, timeout=5)
        except httpx.HTTPError:
            pass
        self.client.close()

    def call(self, method: str, params: dict) -> dict:
        self.n += 1
        msg = self._post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}, self.n)
        if "error" in msg:
            raise ConnectorError(_redact("MCP 报错：" + str((msg["error"] or {}).get("message"))[:300], self.secret))
        return msg.get("result") or {}

    def _post(self, body: dict, want: int | None) -> dict:
        try:
            r = _send(self.client, "POST", self.url, self.headers, json.dumps(body).encode())
            try:
                if r.status_code >= 300:
                    hint = "（密钥不对或没有权限）" if r.status_code in (401, 403) else ""
                    raise ConnectorError(f"MCP 服务返回 {r.status_code}{hint}")
                sid = r.headers.get("mcp-session-id")
                if sid and len(sid) < 500 and all(" " < ch <= "~" for ch in sid):
                    self.headers["Mcp-Session-Id"] = sid
                if want is None:
                    return {}
                return self._answer(r, want)
            finally:
                r.close()
        except httpx.HTTPError as e:
            raise ConnectorError(f"连不上 MCP 服务（{type(e).__name__}）") from None

    def _answer(self, r: httpx.Response, want: int) -> dict:
        chunks = _read(r, MAX_MCP, time.monotonic() + 60)
        try:
            if "text/event-stream" not in r.headers.get("content-type", ""):
                return self._mine(json.loads(b"".join(chunks)), want) or self._bad()
            buf = b""
            for chunk in chunks:              # stop at our answer: the server may keep the stream open
                buf = (buf + chunk).replace(b"\r\n", b"\n")
                while b"\n\n" in buf:
                    event, buf = buf.split(b"\n\n", 1)
                    data = b"\n".join(ln[5:].lstrip() for ln in event.split(b"\n") if ln.startswith(b"data:"))
                    if data and (got := self._mine(json.loads(data), want)):
                        return got
        except (ValueError, UnicodeDecodeError):
            pass
        return self._bad()

    @staticmethod
    def _mine(msg, want: int) -> dict | None:
        for m in msg if isinstance(msg, list) else [msg]:
            if isinstance(m, dict) and m.get("id") == want and ("result" in m or "error" in m):
                return m

    @staticmethod
    def _bad():
        raise ConnectorError("MCP 服务没有按协议回答")

    def tools(self) -> list[dict]:
        out, cursor = [], None
        for _ in range(10):
            got = self.call("tools/list", {"cursor": cursor} if cursor else {})
            for t in got.get("tools") or []:
                if not isinstance(t, dict) or not isinstance(t.get("name"), str):
                    continue
                out.append({"name": t["name"][:120], "description": str(t.get("description") or "")[:600],
                            "args": t.get("inputSchema") or {}, "reads": is_reading(t)})
            cursor = got.get("nextCursor")
            if not cursor:
                break
        return out


def is_reading(tool: dict) -> bool:
    a = tool.get("annotations") or {}
    if a.get("readOnlyHint") is True:
        return True
    if a.get("readOnlyHint") is False or a.get("destructiveHint") is True:
        return False
    return bool(READ_NAME.match(str(tool.get("name") or "")))


def _mcp_file(tool: str, got: dict) -> tuple[str, bytes]:
    texts, files = [], []
    for b in got.get("content") or []:
        if not isinstance(b, dict):
            continue
        res = b.get("resource") if b.get("type") == "resource" else b
        if not isinstance(res, dict):
            continue
        if isinstance(res.get("text"), str):
            texts.append(res["text"])
            continue
        blob = res.get("blob") or res.get("data")
        if isinstance(blob, str):
            try:
                data = base64.b64decode(blob, validate=True)
            except ValueError:
                continue
            ext = mimetypes.guess_extension(str(res.get("mimeType") or "")) or ".bin"
            files.append((_safe_name(tool) + ext, data))
    if got.get("isError"):
        raise ConnectorError("这个工具报错了：" + " ".join(texts)[:300])
    if texts:
        text = "\n\n".join(texts)
    elif files:
        return files[0]
    elif got.get("structuredContent") is not None:
        text = json.dumps(got["structuredContent"], ensure_ascii=False, indent=1)
    else:
        raise ConnectorError("这个工具没有返回内容")
    ext = ".json" if text.lstrip()[:1] in ("{", "[") else ".md"
    return _safe_name(tool) + ext, text.encode("utf-8")


def _mcp_take(c: dict, tool: str, args: dict, allow_write: bool) -> tuple[str, bytes]:
    with _Mcp(c) as m:
        t = next((t for t in m.tools() if t["name"] == tool), None)
        if not t:
            raise ConnectorError("没有这个工具")
        if not t["reads"] and not allow_write:
            raise ConnectorError(f"{tool} 可能会改动对方系统，这里只调用只读工具")
        name, data = _mcp_file(tool, m.call("tools/call", {"name": tool, "arguments": args or {}}))
        if m.secret and name.endswith((".md", ".json")):
            data = _redact(data.decode("utf-8", "replace"), m.secret).encode("utf-8")
    return name, data


def _mcp_search(c: dict, q: str) -> list[dict]:
    """Run the server's own search tool when it has one with a text argument; else list reading tools."""
    q = (q or "").strip()
    with _Mcp(c) as m:
        reading = [t for t in m.tools() if t["reads"]]
        for t in reading if q else []:
            props = (t["args"] or {}).get("properties") or {}
            need = (t["args"] or {}).get("required") or []
            arg = next((a for a in ("query", "q", "keyword", "keywords", "search", "text") if a in props), None)
            if re.match(r"(?i)(search|find|query)", t["name"]) and arg and set(need) <= {arg}:
                _, data = _mcp_file(t["name"], m.call("tools/call", {"name": t["name"], "arguments": {arg: q}}))
                text = _redact(data.decode("utf-8", "replace"), m.secret)
                return [{"what": t["name"], "args": {arg: q}, "name": f"{t['name']}: {q}", "size": len(data), "about": text[:600]}]
    low = q.lower()
    return [{"what": t["name"], "args": {}, "name": t["name"], "about": t["description"]}
            for t in reading if low in (t["name"] + " " + t["description"]).lower()]


# ------------------------------------------------------------------ the four verbs
def test(store: Path, cid: str) -> dict:
    c = _get(store, cid)
    try:
        if c["kind"] == "folder":
            _check_folder(c["path"])
            n = len(_folder_search(c, ""))
            return {"ok": True, "say": f"可以读，{'至少 ' if n >= 100 else ''}{n} 个文件", "tools": []}
        if c["kind"] == "mcp":
            with _Mcp(c) as m:
                tools = m.tools()
            n = sum(t["reads"] for t in tools)
            return {"ok": True, "say": f"连上了，{len(tools)} 个工具，其中 {n} 个只读", "tools": tools}
        name, data = take(store, cid, "")
        return {"ok": True, "say": f"读到了 {name}，{len(data)} 字节", "tools": []}
    except (ConnectorError, OSError) as e:
        return {"ok": False, "say": str(e) if isinstance(e, ConnectorError) else "读不到这个位置", "tools": []}


def search(store: Path, cid: str, q: str) -> list[dict]:
    c = _get(store, cid)
    if c["kind"] == "folder":
        _check_folder(c["path"])
        return _folder_search(c, q)
    if c["kind"] == "mcp":
        return _mcp_search(c, q)
    return [{"what": "", "args": {}, "name": c["name"], "about": c["url"]}]


def take(store: Path, cid: str, what: str = "", args: dict | None = None, allow_write: bool = False) -> tuple[str, bytes]:
    """(filename, bytes) for the caller to add to a project as a paper."""
    c = _get(store, cid)
    if c["kind"] == "folder":
        _check_folder(c["path"])
        try:
            return _folder_take(c, what)
        except OSError:
            raise ConnectorError("读不到这个文件") from None
    if c["kind"] == "mcp":
        return _mcp_take(c, what, args or {}, allow_write)
    if c["kind"] == "web":
        return _web_take(c, what)
    return _http_take(c, args or {})


# ------------------------------------------------------------------ taken files, kept one hour
def _taken_dir(store: Path) -> Path:
    return store / "connectors" / "taken"


def _purge(store: Path) -> None:
    for f in _taken_dir(store).glob("*"):
        try:
            if time.time() - f.stat().st_mtime > TAKEN_SECONDS:
                f.unlink()
        except OSError:
            pass


def keep(store: Path, filename: str, data: bytes) -> dict:
    _purge(store)
    token = secrets.token_hex(16)
    d = _taken_dir(store)
    _write_private(d / f"{token}.bin", data)
    _write_private(d / f"{token}.name", filename.encode("utf-8"))
    head = "" if b"\0" in data[:4000] else data[:4000].decode("utf-8", "replace")[:600]
    return {"token": token, "filename": filename, "size": len(data), "head": head}


def taken(store: Path, token: str) -> tuple[str, bytes]:
    _purge(store)
    d = _taken_dir(store)
    try:
        if not TOKEN.match(token or ""):
            raise OSError
        return (d / f"{token}.name").read_text("utf-8"), (d / f"{token}.bin").read_bytes()
    except OSError:
        raise ConnectorError("这份内容已过期，请重新读取") from None


# ------------------------------------------------------------------ http api
class New(BaseModel):
    kind: str = Field(max_length=10)
    name: str = Field(max_length=80)
    url: str = Field("", max_length=2000)
    path: str = Field("", max_length=1000)
    header: str = Field("", max_length=60)
    secret: str = Field("", max_length=4000)


class Patch(BaseModel):
    name: str | None = Field(None, max_length=80)
    url: str | None = Field(None, max_length=2000)
    path: str | None = Field(None, max_length=1000)
    header: str | None = Field(None, max_length=60)
    secret: str | None = Field(None, max_length=4000)


class Take(BaseModel):
    what: str = Field("", max_length=2000)
    args: dict = Field(default_factory=dict)


def build(store, ask=None) -> APIRouter:
    r = APIRouter()

    def run(fn, *a, **k):
        try:
            return fn(store(), *a, **k)
        except ConnectorError as e:
            raise HTTPException(422, {"error": str(e)}) from None
        except OSError:
            raise HTTPException(422, {"error": "读写本机文件出错"}) from None

    @r.get("/api/connectors")
    def home():
        return {"connectors": run(listing)}

    @r.post("/api/connectors")
    def new(x: New):
        return run(add, **x.model_dump())

    @r.patch("/api/connectors/{cid}")
    def patch(cid: str, x: Patch):
        return run(change, cid, **x.model_dump())

    @r.delete("/api/connectors/{cid}")
    def drop(cid: str):
        run(delete, cid)
        return {"ok": True}

    @r.post("/api/connectors/{cid}/test")
    def check(cid: str):
        return run(test, cid)

    @r.get("/api/connectors/{cid}/search")
    def find(cid: str, q: str = ""):
        return {"results": run(search, cid, q[:200])}

    @r.post("/api/connectors/{cid}/take")
    def fetch(cid: str, x: Take):
        name, data = run(take, cid, x.what, x.args)          # allow_write is never passed from outside
        return run(keep, name, data)

    return r
