"""Cited web facts for a deck. Other lanes import this after merge.

    from deck_engine.studio import web_facts as W
    ok, why = W.allow_web()
    facts = W.lookup(["public solar module price 2024"])
    rows = W.as_rows(facts)
    passages = W.as_passages(facts)

The agent looks up supporting facts, context and sources, then binds them as
the `web_facts` dataset and evidence passages with a source URL on every row.
Web access is off on the Ascend/company lane. Search queries are sanitized so
company content, paths and identifiers never leave this computer. Offline or
VPN failure returns an empty result with a reason, never an exception for the
caller that just wants facts.
"""
from __future__ import annotations

import html as htmlmod
import http.client
import ipaddress
import os
import re
import socket
import ssl
from typing import Callable
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from . import provider

MAX_QUERY = 160
MAX_HITS = 6
MAX_PAGES = 4
MAX_PAGE = 40_000
MAX_FACTS = 20
TIMEOUT = 8.0
SEARCH_URL = "https://html.duckduckgo.com/html/"
UA = "deck-studio-web-facts/1"

# Company / internal markers that must never go out in a search query.
_INTERNAL = re.compile(
    r"(?i)(\bhuawei\b|\bascend\b|models\.ascend|welink|we\.link|\.corp\b|intranet|"
    r"\\\\|file://|[a-z]:\\|/home/|/users/|"
    r"\bconfidential\b|\binternal only\b|"
    r"[\w.+-]+@[\w-]+\.[\w.-]+|"
    r"(?<!\d)\d{6}-\d{2}-\d{4}(?!\d))"
)
_PATHY = re.compile(r"(?i)(\.pptx|\.xlsx|\.docx|\.pdf)\b")
_WS = re.compile(r"\s+")
_HREF = re.compile(r'(?i)<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_SNIP = re.compile(r'(?i)<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>|'
                   r'<td[^>]+class="[^"]*result-snippet[^"]*"[^>]*>(.*?)</td>', re.S)
_UDDG = re.compile(r"[?&]uddg=([^&]+)")
_TAG = re.compile(r"<[^>]+>")
_SENT = re.compile(r"(?<=[.!?。！？])\s+")
_NUM = re.compile(r"(?<!\w)(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?:\s*%|\s*(?:bn|m|k|million|billion))?(?!\w)", re.I)
_PRIVATE = re.compile(
    r"(?i)^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|"
    r"100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.|::1|0\.0\.0\.0)"
)


class QueryRefused(ValueError):
    """The query would send company or private content off this computer."""


def allow_web(dest: str | None = None) -> tuple[bool, str]:
    """(ok, why not). Off on ascend. Off unless DECK_STUDIO_WEB=1. Public providers still sanitize queries."""
    d = dest if dest is not None else provider.destination()
    if d == "ascend":
        return False, "web is off on the Ascend/company lane; facts stay on this computer"
    if os.environ.get("DECK_STUDIO_WEB") != "1":
        return False, "web is off (set DECK_STUDIO_WEB=1 for a public provider that may search)"
    return True, ""


def sanitize_query(q: str) -> str:
    """The same cleaning as look_up.search: typed words without mail, long numbers, URLs or local paths.
    No company-name list. Empty after that is refused."""
    from . import look_up
    s = look_up._safe(str(q or ""))
    if not s:
        raise QueryRefused("empty query")
    if len(s) > MAX_QUERY:
        raise QueryRefused("query too long to send off this computer")
    return s


def _public_ip(ip) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return bool(ip.is_global)


def public_url(url: str) -> bool:
    """http(s) URL that is not a private, shared, loopback or other non-global address."""
    try:
        u = urlparse(str(url or ""))
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    host = u.hostname.lower().strip("[]")
    if _PRIVATE.match(host) or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return _public_ip(ip)


def _public_addrs(url: str) -> list[str]:
    """Resolved IPs for url, all of which must be global. Empty means refuse."""
    if not public_url(url):
        return []
    host = urlparse(url).hostname
    if not host:
        return []
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return []
    addrs: list[str] = []
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except (ValueError, IndexError):
            return []
        if not _public_ip(ip):
            return []
        addrs.append(str(ip))
    return addrs


def resolved_public(url: str) -> bool:
    """public_url plus DNS: a hostname that resolves to a non-global address is refused."""
    return bool(_public_addrs(url))


def _plain(s: str) -> str:
    t = htmlmod.unescape(_TAG.sub(" ", s or ""))
    return _WS.sub(" ", t).strip()


def _http_get(url: str, *, params: dict | None = None, timeout: float = TIMEOUT) -> tuple[int, str, str]:
    """(status, final_url, text). Connects to the DNS-checked address. Private hops are refused."""
    from urllib.parse import urlencode
    current = str(url or "")
    if params:
        current = current + ("&" if "?" in current else "?") + urlencode(params)
    for _ in range(5):
        addrs = _public_addrs(current)
        if not addrs:
            return 0, url, ""
        ip = addrs[0]
        u = urlparse(current)
        port = u.port or (443 if u.scheme == "https" else 80)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        try:
            if u.scheme == "https":
                ctx = ssl.create_default_context()
                conn = http.client.HTTPSConnection(u.hostname, port, timeout=timeout, context=ctx)
                sock = socket.create_connection((ip, port), timeout)
                conn.sock = ctx.wrap_socket(sock, server_hostname=u.hostname)
            elif u.scheme == "http":
                conn = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
                conn.sock = socket.create_connection((ip, port), timeout)
            else:
                return 0, url, ""
            conn.request("GET", path, headers={"User-Agent": UA, "Host": u.hostname})
            r = conn.getresponse()
            loc = r.getheader("Location")
            if r.status in (301, 302, 303, 307, 308) and loc:
                conn.close()
                nxt = urljoin(current, loc)
                if not resolved_public(nxt):
                    return 0, url, ""
                current = nxt
                continue
            body = r.read(MAX_PAGE * 2)
            status = r.status
            conn.close()
            text = body.decode("utf-8", errors="replace")[:MAX_PAGE]
            return status, current, text
        except OSError:
            return 0, url, ""
    return 0, url, ""


def _unwrap(href: str) -> str:
    m = _UDDG.search(href or "")
    if m:
        return unquote(m.group(1))
    if href.startswith("/l/?"):
        qs = parse_qs(urlparse(href).query)
        if qs.get("uddg"):
            return unquote(qs["uddg"][0])
    return href


def parse_search_html(body: str) -> list[dict]:
    """DuckDuckGo HTML results -> [{title, url, snippet}]."""
    out, seen = [], set()
    for m in _HREF.finditer(body or ""):
        url = _unwrap(htmlmod.unescape(m.group(1)))
        title = _plain(m.group(2))
        if not public_url(url) or url in seen or not title:
            continue
        seen.add(url)
        out.append({"title": title[:200], "url": url, "snippet": ""})
        if len(out) >= MAX_HITS:
            break
    snips = [_plain(a or b) for a, b in _SNIP.findall(body or "")]
    for i, row in enumerate(out):
        if i < len(snips):
            row["snippet"] = snips[i][:400]
    return out


def search(query: str, *, http_get: Callable | None = None) -> dict:
    """{ok, query, hits, reason}. Never raises for network; QueryRefused for a dirty query."""
    q = sanitize_query(query)
    ok, why = allow_web()
    if not ok:
        return {"ok": False, "query": q, "hits": [], "reason": why}
    from . import look_up
    if http_get is None:
        rows = look_up.search(q)
        hits = [{"title": r.get("title") or "", "url": r["url"], "snippet": r.get("about") or ""}
                for r in rows if look_up.is_source(r.get("url") or "")]
        return {"ok": True, "query": q, "hits": hits[:MAX_HITS],
                "reason": "" if hits else "no public results"}
    get = http_get
    status, _, body = get(SEARCH_URL, params={"q": q})
    if status == 0 or not body:
        return {"ok": False, "query": q, "hits": [], "reason": "web search unavailable (offline, VPN or blocked)"}
    if status >= 400:
        return {"ok": False, "query": q, "hits": [], "reason": f"web search answered {status}"}
    hits = []
    for h in parse_search_html(body):
        row = {"title": h.get("title") or "", "url": h["url"], "about": h.get("snippet") or ""}
        if look_up.is_source(h["url"]) and look_up.relevant(row, q):
            hits.append(h)
    return {"ok": True, "query": q, "hits": hits, "reason": "" if hits else "no public results"}


def fetch(url: str, *, http_get: Callable | None = None) -> dict:
    """{ok, url, title, text, reason}. Refuses private URLs."""
    ok, why = allow_web()
    if not ok:
        return {"ok": False, "url": url, "title": "", "text": "", "reason": why}
    if not public_url(url):
        return {"ok": False, "url": url, "title": "", "text": "", "reason": "not a public http(s) URL"}
    get = http_get or _http_get
    status, final, body = get(url)
    if status == 0 or not body:
        return {"ok": False, "url": url, "title": "", "text": "", "reason": "page unavailable (offline, VPN or blocked)"}
    if not public_url(final):
        return {"ok": False, "url": url, "title": "", "text": "", "reason": "redirected off the public web"}
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
    title = _plain(title_m.group(1) if title_m else "")[:200]
    text = _plain(re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", body))[:MAX_PAGE]
    return {"ok": True, "url": final, "title": title or final, "text": text, "reason": ""}


def facts_from_page(page: dict, query: str) -> list[dict]:
    """Numbered sentences from a fetched page, each with its source URL. No invented figures."""
    if not page.get("ok"):
        return []
    url, title, text = page["url"], page["title"], page["text"]
    out = []
    for sent in _SENT.split(text) if text else []:
        s = sent.strip()
        if len(s) < 24 or not _NUM.search(s):
            continue
        m = _NUM.search(s)
        out.append({
            "claim": s[:300], "value": m.group(0) if m else None, "unit": "",
            "as_of": "", "source_title": title, "source_url": url, "query": query,
        })
        if len(out) >= 8:
            break
    if not out and text:
        out.append({"claim": (text[:240] + ("..." if len(text) > 240 else "")), "value": None, "unit": "",
                    "as_of": "", "source_title": title, "source_url": url, "query": query})
    return out


def lookup(queries: list[str], *, http_get: Callable | None = None, n_pages: int = 2) -> dict:
    """Search, fetch a few pages, return {ok, facts, hits, reason}. Facts always have source_url."""
    facts, hits, reasons = [], [], []
    for raw in (queries or [])[:8]:
        try:
            found = search(raw, http_get=http_get)
        except QueryRefused as e:
            reasons.append(str(e))
            continue
        if not found["ok"]:
            reasons.append(found["reason"])
            continue
        hits.extend(found["hits"])
        for hit in found["hits"][: max(1, min(n_pages, MAX_PAGES))]:
            page = fetch(hit["url"], http_get=http_get)
            if not page["ok"]:
                if hit.get("snippet"):
                    facts.append({"claim": hit["snippet"][:300], "value": None, "unit": "", "as_of": "",
                                  "source_title": hit["title"], "source_url": hit["url"], "query": found["query"]})
                continue
            facts.extend(facts_from_page(page, found["query"]))
            if len(facts) >= MAX_FACTS:
                break
        if len(facts) >= MAX_FACTS:
            break
    facts = [f for f in facts if public_url(f.get("source_url") or "")][:MAX_FACTS]
    ok = bool(facts)
    reason = "" if ok else (reasons[0] if reasons else "no cited facts")
    return {"ok": ok, "facts": facts, "hits": hits[:MAX_HITS], "reason": reason}


def as_rows(facts: list[dict]) -> list[dict]:
    """Dataset rows for sources.bind: one row per cited fact."""
    rows = []
    for i, f in enumerate(facts or [], 1):
        if not public_url(str(f.get("source_url") or "")):
            continue
        rows.append({
            "id": f"W{i}", "claim": str(f.get("claim") or "")[:300],
            "value": f.get("value"), "unit": str(f.get("unit") or ""),
            "as_of": str(f.get("as_of") or ""), "source_title": str(f.get("source_title") or "")[:200],
            "source_url": str(f["source_url"]),
        })
    return rows


def as_passages(facts: list[dict]) -> list[dict]:
    """Evidence passages the deck can cite (id W1..)."""
    rows = as_rows(facts)
    return [{"id": r["id"], "file": "web: " + r["source_title"], "text": r["claim"],
             "source": r["source_url"]} for r in rows]


def as_dataset(facts: list[dict]) -> dict:
    """A spec `data` entry the engine can bind. Empty facts -> empty rows, still well formed."""
    return {"from": "rows", "rows": as_rows(facts)}


TOOLS = [
    {"name": "web_search",
     "description": ("Search the public web for supporting facts. Query must be a short public topic, "
                     "never company files, names, paths or identifiers. Returns titles, URLs and snippets."),
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"],
                      "properties": {"query": {"type": "string"}}}},
    {"name": "web_fetch",
     "description": "Read one public http(s) page. Private and company hosts are refused.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["url"],
                      "properties": {"url": {"type": "string"}}}},
    {"name": "cite_web_fact",
     "description": ("Keep a fact for the deck. claim is a sentence copied from a page already fetched; "
                     "source_url must be that page. It becomes a web_facts row (id W1..) the slide cites."),
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["claim", "source_url"],
                      "properties": {"claim": {"type": "string"}, "source_url": {"type": "string"},
                                     "source_title": {"type": "string"}, "value": {"type": "string"}}}},
]


class Session:
    """One deck-write turn: searches, pages and cited facts. Other lanes can hold this beside their own tools."""

    def __init__(self, http_get: Callable | None = None):
        self.http_get = http_get
        self.hits: list[dict] = []
        self.pages: dict[str, dict] = {}
        self.facts: list[dict] = []
        self.trace: list[dict] = []

    def tools(self) -> list[dict]:
        ok, _ = allow_web()
        return list(TOOLS) if ok else []

    def run(self, name: str, inp) -> tuple[str, bool]:
        if not isinstance(inp, dict):
            return "input must be a JSON object", True
        ok, why = allow_web()
        if not ok:
            return why, True
        try:
            if name == "web_search":
                return self._search(inp)
            if name == "web_fetch":
                return self._fetch(inp)
            if name == "cite_web_fact":
                return self._cite(inp)
        except QueryRefused as e:
            self.trace.append({"tool": name, "ok": False, "reason": "refused"})
            return str(e), True
        return f"unknown tool '{name}'", True

    def _search(self, inp: dict) -> tuple[str, bool]:
        found = search(str(inp.get("query") or ""), http_get=self.http_get)
        self.trace.append({"tool": "web_search", "ok": found["ok"], "n": len(found["hits"])})
        if not found["ok"]:
            return found["reason"], True
        self.hits.extend(found["hits"])
        lines = [f"{h['title']}\n{h['url']}\n{h['snippet']}".strip() for h in found["hits"]]
        return "\n\n".join(lines) or found["reason"], False

    def _fetch(self, inp: dict) -> tuple[str, bool]:
        page = fetch(str(inp.get("url") or ""), http_get=self.http_get)
        self.trace.append({"tool": "web_fetch", "ok": page["ok"]})
        if not page["ok"]:
            return page["reason"], True
        self.pages[page["url"]] = page
        body = (page["title"] + "\n" + page["text"])[:8000]
        return body, False

    def _cite(self, inp: dict) -> tuple[str, bool]:
        url = str(inp.get("source_url") or "").strip()
        claim = _WS.sub(" ", str(inp.get("claim") or "")).strip()
        if not public_url(url):
            return "source_url must be a public http(s) page already in the hits", True
        if len(claim) < 12:
            return "claim is too short", True
        if _INTERNAL.search(claim):
            return "claim looks like company content; not cited", True
        title = str(inp.get("source_title") or "")[:200]
        if not title:
            title = next((h["title"] for h in self.hits if h["url"] == url), url)
        fact = {"claim": claim[:300], "value": inp.get("value"), "unit": "", "as_of": "",
                "source_title": title, "source_url": url, "query": ""}
        self.facts.append(fact)
        nid = f"W{len(as_rows(self.facts))}"
        self.trace.append({"tool": "cite_web_fact", "ok": True, "id": nid})
        return f"cited {nid} from {url}", False

    def absorb(self, sets: list[dict]) -> list[dict]:
        """Put cited facts into `sets` as dataset web_facts (in place). Returns the list."""
        rows = as_rows(self.facts)
        if not rows:
            return sets
        for ds in sets:
            if ds.get("name") == "web_facts":
                have = {(r.get("source_url"), r.get("claim")) for r in ds.get("rows") or []}
                ds["rows"] = list(ds.get("rows") or []) + [r for r in rows if (r["source_url"], r["claim"]) not in have]
                ds["origin"] = "web_facts"
                return sets
        sets.append({"name": "web_facts", "from": "rows", "rows": rows, "origin": "web_facts",
                     "label": "Cited web facts"})
        return sets
