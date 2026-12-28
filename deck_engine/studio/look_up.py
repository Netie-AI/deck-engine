"""New content from links and the internet, kept as papers of the project with their address and date.

gather(store, pid, said, ask) reads every public link in the words of the person and, when asked to search, looks the matter up.
Only what the person typed leaves this computer: never a paper, a file name, a fact or a rewritten request (a rewritten request can
hold words of a paper). Pages are read through connectors.fetch_public: public https only, private addresses refused.
A page is a paper like any other: its figures count only with the line they stand in, and the report lists every address."""
from __future__ import annotations

import concurrent.futures as cf
import contextvars
import html
import json
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from . import connectors, places

LINK = re.compile(r"https://[^\s<>\"'，。；、）)】》]+", re.I)
WANT = re.compile(
    r"上网|网上|互联网|网络上|联网|查一下|查查|查找|搜一下|搜索|搜搜|"
    r"最新(?:的)?(?:消息|资料|数据|信息|新闻|政策|行情|价格)|"
    r"\b(?:internet|online|web ?search|google|look (?:it |this )?up|"
    r"search(?:\s+the)?(?:\s+web)?(?:\s+for)?|"
    r"latest (?:news|data|figures|information|prices?))\b", re.I)
MAKE = re.compile(
    r"(?i)(?:\b(?:and|then)\s+)?(?:please\s+)?(?:make|write|create|build|prepare)\s+"
    r"(?:me\s+)?(?:a |an |the )?(?:short |long |quick |brief )?"
    r"(?:deck|pptx?|presentation|slides?|document|report|doc)\b|"
    r"(?:请|麻烦|帮我|给我)?(?:做|写)(?:一)?[份个张]?(?:短|简短)?(?:的)?"
    r"(?:PPT|ppt|演示文稿?|汇报|材料|稿|文档)")
CODE = re.compile(r"\b(?:ISO|IEC|IEEE|GB/T?)\s*[-/]?\s*\d+(?:[:：]\d+)?\b", re.I)
FEED = "https://www.bing.com/search?format=rss&q={q}"
WIKI = "https://LANG.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=5&srsearch={q}"
DDG = "https://html.duckduckgo.com/html/?q={q}"
DDG_LITE = "https://lite.duckduckgo.com/lite/?q={q}"
DDG_API = "https://api.duckduckgo.com/?q={q}&format=json&no_html=1&skip_disambig=1"
OPEN = "https://LANG.wikipedia.org/w/api.php?action=opensearch&format=json&limit=5&search={q}"
WIKIDATA = "https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=LANG&limit=5&search={q}"
PARSE = ("https://LANG.wikipedia.org/w/api.php?action=parse&page={page}"
         "&prop=externallinks&redirects=1&format=json")
ENTITY = "https://www.wikidata.org/w/api.php?action=wbgetentities&ids={id}&props=claims&format=json"
OPENALEX = "https://api.openalex.org/works?search={q}&per_page=8"
CROSSREF = "https://api.crossref.org/works?query={q}&rows=8"
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?query={q}&mode=ArtList&format=json&maxrecords=8"
GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEEPSEEK_MSG = "https://api.deepseek.com/anthropic/v1/messages"
SYN = re.compile(r"official or external reference|proposed official site|Wikidata official website for", re.I)
CHALLENGE = re.compile(r"bots use duckduckgo|enable javascript|access denied|captcha|unusual traffic", re.I)
WIKI_HOST = re.compile(r"(?:^|\.)(?:wikipedia|wikimedia|wikidata)\.org$", re.I)
DDG_HOST = re.compile(r"(?:^|\.)duckduckgo\.com$", re.I)
NEWS_HOST = re.compile(r"(?:^|\.)news\.google\.com$", re.I)
THIN_HOST = re.compile(r"(?:^api\.|\.api\.)", re.I)
THIN_PATH = re.compile(r"\.xml(?:$|\?)|/content/article/|/records/\d+|/registration/", re.I)
PAPER_HOST = re.compile(
    r"(?:^|\.)(?:doi\.org|dx\.doi\.org|springer\.com|wiley\.com|sciencedirect\.com|"
    r"jstor\.org|nih\.gov|pubmed\.ncbi\.nlm\.nih\.gov|google\.com|googleapis\.com|"
    r"archive\.org|hdl\.handle\.net|researchgate\.net|youtube\.com|worldcat\.org|"
    r"semanticscholar\.org|proquest\.com|webcitation\.org|gutenberg\.org|"
    r"merriam-webster\.com|britannica\.com)$", re.I)
DSH_WEB_MARK = re.compile(
    r"dsh-web-search-deepseek|web-search-deepseek|@deepseek-ai/dsh-web-search", re.I)
QID = re.compile(r"\bQ\d+\b")
WARN_WIKI = {
    "zh": "搜索引擎被拦或答非所问，结果只有维基百科。把网址贴进要求，或设置 DECK_STUDIO_SEARCH_URL。",
    "en": "Search engines were blocked or off-topic; only Wikipedia remains. Paste URLs into the request, or set DECK_STUDIO_SEARCH_URL.",
}
WARN_NONE = {
    "zh": "上网查了，没有找到合适的内容。把网址贴在要求里，就会直接读那几页",
    "en": "No relevant pages were found. Paste URLs into the request.",
}
WARN_DROP = {
    "zh": "模型认为这些网页都不合适，没有保存。",
    "en": "The model kept none of the pages, so nothing was saved.",
}
STOP = set("the and for with from that this what how are was into about new latest best".split())
MAX_LINKS, MAX_PAGES, MAX_CHARS = 8, 6, 9000
BUDGET, FIND_SEC, ASK_SEC, WORKERS, NEED_PAGES = 45.0, 12.0, 12.0, 6, 8
FLOOR, PLACE_BONUS, LEN_BONUS, LEN_REF, WIN = 0.5, 0.2, 0.15, 600, 1200

ASK = """Somebody wants a file made and needs facts from the internet for it.
Name the subject they want facts about, not the instruction to search and not the file to make.
"Search the web for ISO 9001 and make a short deck" -> queries about ISO 9001, never "the web" or "a short deck".
Write 1 to 4 short search queries for that subject. Give the same topic in English and in Chinese when both help.
Leave out names of private persons, phone numbers, and account or order numbers.
JSON only: {"queries": [""], "places": [""]}"""
RANK = """Keep pages about the query for a deck. Drop homonyms and country-only pages. Prefer a full article.
JSON only: {"keep": [0]}  empty keep means save nothing."""
OFFICIAL = """Name 2 to 6 official public https homepages for this subject: the standards body, the agency, the documentation site.
Not Wikipedia, not a search engine, not a news article, not a paper paywall.
JSON only: {"urls": ["https://..."]}"""
CACHE_TTL = 600.0
_CACHE: dict[str, tuple[float, bytes]] = {}
_CACHE_LOCK = threading.Lock()
_wait = time.sleep
_extra_places: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar("places", default=())


def links(said: str) -> list[str]:
    return list(dict.fromkeys(x.rstrip(".,;:!?") for x in LINK.findall(said or "")))[:MAX_LINKS]


def wants(said: str) -> bool:
    return bool(WANT.search(LINK.sub(" ", said or "")))


def _safe(t: str) -> str:
    """What may stand in a search: the words typed, without mail, long numbers, URLs or local paths.
    No company-name list: an explicit web search sends the same cleaned words to every source."""
    t = LINK.sub(" ", t)
    t = re.sub(r"(?i)\b(?:file|https?)://\S+", " ", t)
    t = re.sub(r"\S+@\S+|\d[\d\s-]{6,}\d", " ", t)
    t = re.sub(r"[A-Za-z]:\\[^\s]+|\\\\[^\s]+|(?:/(?:home|Users|users)/)[^\s]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _topic(said: str) -> str:
    """The matter they want facts about: not 'search the web' and not 'make a deck'."""
    t = _safe(said)
    quoted = re.findall(r"[\"“](.{2,80}?)[\"”]", t)
    if quoted:
        return quoted[0].strip()
    stripped = MAKE.sub(" ", WANT.sub(" ", t))
    stripped = re.sub(r"(?i)\b(?:please|帮我|给我|请|麻烦)\b", " ", stripped)
    stripped = re.sub(r"\s+", " ", stripped).strip(" ，,。.")
    codes = CODE.findall(stripped) or CODE.findall(t)
    leftover = re.sub(r"\s+", " ", CODE.sub(" ", stripped)).strip(" ，,。.")
    if codes and not _words(leftover):
        return re.sub(r"\s+", " ", codes[0]).strip()
    return stripped[:80]


def queries(said: str, ask=None, get=None) -> list[str]:
    """1 to 4 search queries. Model when ready; otherwise the original topic, unsplit."""
    t = _safe(said)[:1500]
    got = []
    extra: list[str] = []
    if ask:
        try:
            blob = _call_ask(ask, ASK, f"Their words:\n{t}", "queries", sec=8.0)
            raw = blob.get("queries") or []
            extra = [str(p).strip() for p in (blob.get("places") or []) if str(p).strip()]
            for q in raw:
                s = _topic(str(q)) or _safe(str(q))[:120]
                if s and s not in got:
                    got.append(s[:120])
        except Exception:                               # no answer: the topic of the words
            pass
    _extra_places.set(tuple(extra))
    if not got:
        t = _topic(said)
        if t:
            got.append(t)
    return got[:4]


def _parts(q: str) -> list[str]:
    """Topic pieces as written. cjk-half-split: a Chinese run stays whole."""
    out, seen = [], set()
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}|\d{3,}[A-Za-z]?|[\u3400-\u9fff]{2,}", q or ""):
        w = tok.lower() if re.match(r"[A-Za-z]", tok) else tok
        if w in STOP:
            continue
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


def _places(q: str) -> list[str]:
    """Known place names in the query, plus any the model named. No first-token heuristic."""
    found = list(_extra_places.get())
    found.extend(places.in_query(q or ""))
    out, seen = [], set()
    for p in found:
        k = (p or "").lower()
        if k and k not in seen:
            seen.add(k)
            out.append(p)
    return out


def _words(q: str) -> set[str]:
    return set(_parts(q))


def _more_queries(q: str) -> list[str]:
    """Same topic, other catalog strings: space after a known place, English alias, long subject token."""
    out = []
    named = _places(q)
    cjk = re.findall(r"[\u3400-\u9fff]{2,}", q or "")
    if len(cjk) == 1:
        run = cjk[0]
        for p in named:
            if run.startswith(p) and len(run) > len(p):
                rest = run[len(p):]
                out.append(p + " " + rest)
                for f in places.forms(p):
                    if re.match(r"[A-Za-z]", f):
                        out.append(f + " " + rest)
                        break
                if len(rest) >= 4:
                    out.append(rest)
                break
    for tok in _parts(q):
        if tok.lower() in {p.lower() for p in named}:
            continue
        if re.search(r"[\u3400-\u9fff]", tok) and len(tok) >= 4:
            out.append(tok)
    seen, uniq = set(), []
    for x in out:
        if x and x != q and x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq[:3]


def _terms(q: str) -> list[str]:
    """English words plus adjacent pairs; Chinese as tokens and character bigrams. Spaces do not split a match."""
    parts, out, seen = _parts(q), [], set()
    skip = {p.lower() for p in _places(q)}

    def add(x: str) -> None:
        s = (x or "").strip()
        if s and s.lower() not in seen and s.lower() not in skip:
            seen.add(s.lower())
            out.append(s)

    for p in parts:
        if p.lower() in skip:
            continue
        if re.search(r"[\u3400-\u9fff]", p) and len(p) >= 2:
            rest = p
            for pl in _places(q):
                if rest.startswith(pl) and len(rest) > len(pl):
                    rest = rest[len(pl):]
                    break
            if len(rest) >= 2:
                if len(rest) == 2:
                    add(rest)
                else:
                    for i in range(len(rest) - 1):
                        add(rest[i:i + 2])
        else:
            add(p.lower())
    for i in range(len(parts) - 1):
        a, b = parts[i], parts[i + 1]
        if a.lower() in skip or b.lower() in skip:
            continue
        if not re.search(r"[\u3400-\u9fff]", a + b):
            add(f"{a.lower()} {b.lower()}")
    return out


def _hit(term: str, t: str, compact: str) -> bool:
    s = (term or "").lower()
    return s in t or s in compact or s.replace(" ", "") in compact


def _keys(q: str) -> list[str]:
    """Short Chinese subject words that must all appear together (not scattered on a long page)."""
    skip = {p.lower() for p in _places(q)}
    out = []
    for p in _parts(q):
        if p.lower() in skip or not re.search(r"[\u3400-\u9fff]", p):
            continue
        rest = p
        for pl in _places(q):
            if rest.startswith(pl) and len(rest) > len(pl):
                rest = rest[len(pl):]
                break
        if 2 <= len(rest) <= 4:
            out.append(rest)
    return out


def _hits_in(chunk: str, q: str, terms: list[str], forms: list[str], keys: list[str]) -> int:
    t = (chunk or "").lower()
    compact = re.sub(r"\s+", "", t)
    if forms and not any(_hit(f, t, compact) for f in forms):
        return 0
    if keys and not all(_hit(k, t, compact) for k in keys):
        return 0
    return sum(1 for x in terms if _hit(x, t, compact))


def score(text: str, q: str) -> float:
    """Subject-term share, a place bonus, and a little for length. Known place is required. Most terms must hit in one window."""
    named = _places(q)
    forms = [f for p in named for f in places.forms(p)] if named else []
    terms = _terms(q)
    if not terms:
        return 0.0
    keys = _keys(q)
    raw = text or ""
    if len(raw) <= WIN:
        hits = _hits_in(raw, q, terms, forms, keys)
    else:
        hits, step = 0, WIN // 2
        for i in range(0, len(raw), step):
            hits = max(hits, _hits_in(raw[i:i + WIN], q, terms, forms, keys))
            if hits == len(terms) or i + WIN >= len(raw):
                break
    if hits * 2 <= len(terms) and len(terms) >= 2:
        return 0.0
    if hits == 0:
        return 0.0
    subj = hits / len(terms)
    bonus = PLACE_BONUS if named else 0.0
    length = LEN_BONUS * min(1.0, len(raw.strip()) / LEN_REF)
    return subj + bonus + length


def fits(text: str, q: str, share: float = .4) -> bool:
    """True when score() is at least FLOOR. share is ignored (kept for callers)."""
    return score(text, q) >= FLOOR


def _off_code(title: str, q: str) -> bool:
    """Title is a different numbered standard than the query (ISO 13485 vs ISO 9001)."""
    q_codes = {re.sub(r"\s+", "", c).upper() for c in CODE.findall(q)}
    t_codes = {re.sub(r"\s+", "", c).upper() for c in CODE.findall(title or "")}
    if not q_codes or not t_codes or t_codes & q_codes:
        return False
    if any(re.fullmatch(r"ISO900\d", c) for c in q_codes) and "ISO9000" in t_codes:
        return False
    return True


def _wiki(url: str) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return bool(WIKI_HOST.search(host))


def _ddg_host(url: str) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return bool(host) and bool(DDG_HOST.search(host))


def is_source(url: str) -> bool:
    """A page that can be a source: https, not a search stub, API, XML, or a bare repository record."""
    u = _https(url or "")
    parts = urlsplit(u)
    host = (parts.hostname or "").lower()
    path = parts.path or ""
    if not u.startswith("https://") or _ddg_host(u) or NEWS_HOST.search(host):
        return False
    if THIN_HOST.search(host) or THIN_PATH.search(path + ("?" + (parts.query or ""))):
        return False
    return True


def _env_off() -> bool:
    return (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off"


def _bing_url(q: str) -> str:
    """Bing RSS with a language market. Without mkt, Bing answers from the laptop's
    region (horse racing, local shops) instead of the query."""
    zh = bool(re.search(r"[\u3400-\u9fff]", q))
    mkt, sl = ("zh-CN", "zh-Hans") if zh else ("en-US", "en")
    qq = (q or "").strip()
    if CODE.search(qq) and len(_words(qq)) <= 2:
        qq = f'"{qq}"'
    return f"https://www.bing.com/search?format=rss&q={quote(qq)}&mkt={mkt}&setlang={sl}"


def _is_429(e: BaseException) -> bool:
    """HTTP 429 from the status, not from a number that happens to appear in the message."""
    if getattr(e, "status_code", None) == 429:
        return True
    resp = getattr(e, "response", None)
    if resp is not None and getattr(resp, "status_code", None) == 429:
        return True
    return bool(re.search(r"(?:对方返回 |HTTP/[\d.]+ )\s*429\b", str(e)))


def _cached_get(get, url: str, cap: int = 3_000_000) -> bytes:
    """GET with a short cache (real fetcher only) and 429 backoff. One rate limit must not drop the whole search."""
    key = (id(get), url)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]
    last: BaseException | None = None
    for i in range(3):
        try:
            blob = get(url, cap)[2]
            with _CACHE_LOCK:
                _CACHE[key] = (time.monotonic(), blob)
            return blob
        except (connectors.ConnectorError, httpx.HTTPError, OSError) as e:
            last = e
            if _is_429(e) and i < 2:
                _wait(1.0 * (2 ** i))
                continue
            raise
    raise last or connectors.ConnectorError("对方返回 429")


def _paper(url: str) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return bool(host) and bool(PAPER_HOST.search(host))


def _as_https(url: str) -> str:
    """Official refs often list http://iso.org/...; try https. Wiki-family still uses _https."""
    u = (url or "").strip()
    if u.startswith("http://"):
        return "https://" + u[7:]
    return _https(u)


def _blob(x: dict) -> str:
    return f"{x.get('title') or ''} {x.get('about') or ''} {x.get('snippet') or ''}"


def relevant(x: dict, q: str, page: str = "") -> bool:
    """The same check on title+snippet or on the fetched page. Never uses a stuffed query string."""
    if _off_code(x.get("title") or "", q):
        return False
    return fits(page or _blob(x), q)


def _maybe_fetch(x: dict, q: str) -> bool:
    """Keep a hit long enough to read the page, even when the title is a short name."""
    if not is_source(x.get("url") or "") or _off_code(x.get("title") or "", q):
        return False
    if score(_blob(x), q) >= FLOOR * 0.5:
        return True
    blob = _blob(x).lower() + " " + (x.get("url") or "").lower()
    return any(w.lower() in blob for w in _terms(q) if len(w) >= 2)


def dsh_web_registered(overlay: str | None = None) -> bool:
    """True when DeepSeek Harness mounts its web search plugin (dsh-web-search-deepseek)."""
    text = overlay
    if text is None:
        if _env_off():
            return False
        try:
            from .dsh_plugin.install import dsh_home
            p = dsh_home() / "profiles" / "desktop" / "cordis.patch.yml"
            text = p.read_text(encoding="utf-8")
        except OSError:
            return False
    return bool(DSH_WEB_MARK.search(text or ""))


def _qid(url: str) -> str:
    m = re.search(r"/entity/(Q\d+)|/wiki/(Q\d+)", url or "", re.I)
    return (m.group(1) or m.group(2)) if m else ""


def _left(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _call_ask(ask, system: str, prompt: str, need: str, sec: float | None = None) -> dict:
    """One short model call. A stall does not block the 45 s search budget."""
    box: list = []
    err: list = []

    def run() -> None:
        try:
            box.append(ask(system, prompt, need))
        except Exception as e:
            err.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(ASK_SEC if sec is None else sec)
    if t.is_alive() or err or not box:
        raise TimeoutError("ask")
    got = box[0]
    return got if isinstance(got, dict) else {}


def _pool_get(get, urls: list[str], deadline: float) -> dict[str, bytes]:
    urls = [u for u in urls if u]
    if not urls or _left(deadline) <= 0:
        return {}
    got: dict[str, bytes] = {}

    def one(u: str):
        return u, _cached_get(get, u)

    ex = cf.ThreadPoolExecutor(max_workers=min(WORKERS, len(urls)))
    try:
        futs = [ex.submit(one, u) for u in urls]
        try:
            for fut in cf.as_completed(futs, timeout=_left(deadline)):
                try:
                    u, blob = fut.result()
                    got[u] = blob
                except (connectors.ConnectorError, OSError, httpx.HTTPError, ValueError, TypeError):
                    pass
        except TimeoutError:
            pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return got


def _wiki_official(q: str, get, lang: str, rows: list[dict], deadline: float | None = None) -> list[dict]:
    """Official website (Wikidata P856) and Wikipedia external refs of matching entries.
    Does not write the query into about. Drops refs that only mention the entity name."""
    deadline = deadline if deadline is not None else time.monotonic() + BUDGET
    titles, qids, out, seen = [], [], [], set()
    for x in rows:
        u = x.get("url") or ""
        if "wikidata.org" in u:
            i = _qid(u)
            if i and i not in qids:
                qids.append(i)
        elif _wiki(u):
            t = (x.get("title") or "").strip()
            if t and t not in titles:
                titles.append(t)
    for title in titles[:4]:
        if _left(deadline) <= 0:
            break
        wd = WIKIDATA.replace("LANG", lang).replace("{q}", quote(title))
        try:
            blob = _cached_get(get, wd)
            for row in json.loads(blob).get("search") or []:
                i = str((row or {}).get("id") or "")
                if QID.fullmatch(i) and i not in qids:
                    qids.append(i)
        except (connectors.ConnectorError, OSError, ValueError, TypeError, httpx.HTTPError, KeyError):
            pass
    for title in titles[:4]:
        if _left(deadline) <= 0:
            break
        url = PARSE.replace("LANG", lang).replace("{page}", quote(title))
        try:
            blob = _cached_get(get, url)
            links = (json.loads(blob).get("parse") or {}).get("externallinks") or []
        except (connectors.ConnectorError, OSError, ValueError, TypeError, httpx.HTTPError, KeyError):
            continue
        for href in links:
            u = _as_https(str(href or ""))
            if not is_source(u) or _wiki(u) or _paper(u) or u in seen:
                continue
            seen.add(u)
            host = urlsplit(u).hostname or u
            out.append({"title": str(host), "url": u,
                        "about": f"{title} official site ({host})"})
    for qid in qids[:4]:
        if _left(deadline) <= 0:
            break
        url = ENTITY.replace("{id}", quote(qid))
        try:
            blob = _cached_get(get, url)
            ent = (json.loads(blob).get("entities") or {}).get(qid) or {}
            claims = ent.get("claims") or {}
        except (connectors.ConnectorError, OSError, ValueError, TypeError, httpx.HTTPError, KeyError):
            continue
        for c in claims.get("P856") or []:
            val = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            u = _as_https(str(val or ""))
            if not is_source(u) or _wiki(u) or _paper(u) or u in seen:
                continue
            seen.add(u)
            host = urlsplit(u).hostname or u
            out.append({"title": str(host), "url": u,
                        "about": f"Wikidata P856 ({host})"})
    parts = _parts(q)
    longest = max(parts, key=len) if parts else ""
    rest = [p for p in parts if p != longest]
    scored = []
    for x in out:
        blob = (x["url"] + " " + (x.get("about") or "")).lower()
        if rest and not any(p.lower() in blob for p in rest):
            continue
        score = sum(p.lower() in blob for p in parts)
        host = (urlsplit(x["url"]).hostname or "").lower()
        if host.endswith((".gov", ".int", ".org", ".edu")):
            score += 1
        if score > 0:
            scored.append((score, x))
    scored.sort(key=lambda t: -t[0])
    return [x for _, x in scored[:8]]


def _parse_native(obj) -> list[dict]:
    """DeepSeek web_search_tool_result blocks, or a Gemini grounding chunk list."""
    rows = []
    if isinstance(obj, list):
        for x in obj:
            if isinstance(x, dict) and x.get("url"):
                rows.append({"title": str(x.get("title") or ""), "url": _as_https(str(x["url"])),
                             "about": str(x.get("about") or x.get("snippet") or "")})
        return rows
    if not isinstance(obj, dict):
        return []
    for block in obj.get("content") or []:
        if not isinstance(block, dict) or block.get("type") != "web_search_tool_result":
            continue
        for item in block.get("content") or []:
            if not isinstance(item, dict):
                continue
            kind = item.get("type") or "web_search_result"
            if kind != "web_search_result":
                continue
            u = _as_https(str(item.get("url") or ""))
            if is_source(u):
                rows.append({"title": str(item.get("title") or ""), "url": u,
                             "about": str(item.get("snippet") or "")})
    cand = obj.get("candidates") or []
    if cand and isinstance(cand, list) and isinstance(cand[0], dict):
        g = ((cand[0].get("groundingMetadata") or {}).get("groundingChunks") or [])
        for ch in g:
            web = (ch or {}).get("web") or {}
            u = _as_https(str(web.get("uri") or web.get("url") or ""))
            if is_source(u):
                rows.append({"title": str(web.get("title") or ""), "url": u, "about": ""})
    return rows


def _post_public(url: str, headers: dict, body: dict) -> dict:
    """POST to a public https address. Same private-address guard as fetch_public. Follows no redirect."""
    _, host, port = connectors.parse_url(url, https_only=True)
    ips = connectors._resolve(host, port)
    if not ips or any(not connectors._ip(i).is_global or connectors._ip(i).is_multicast for i in ips):
        raise connectors.ConnectorError(f"{host} 是本机或内网地址，这里只能读公开网页")
    with httpx.Client(timeout=30, trust_env=True, follow_redirects=False) as c:
        r = c.post(url, headers=headers, json=body)
        if r.status_code != 200:
            raise connectors.ConnectorError(f"对方返回 {r.status_code}", status_code=r.status_code)
        return r.json()


def _deepseek_ready() -> bool:
    if _env_off() or not (os.environ.get("DEEPSEEK_API_KEY") or "").strip():
        return False
    try:
        from . import provider
        if provider.destination() == "ascend":
            return False
        if provider.destination() == "deepseek" or dsh_web_registered():
            return True
    except Exception:
        return dsh_web_registered()
    return False


def _gemini_ready() -> bool:
    if _env_off():
        return False
    try:
        from . import provider
        if provider.destination() == "ascend":
            return False
        cfg = provider.direct_config() if provider.is_direct() else {}
    except Exception:
        cfg = {}
    blob = " ".join((os.environ.get("DECK_STUDIO_LLM_BASE_URL") or "",
                     os.environ.get("DECK_STUDIO_LLM_MODEL") or "",
                     str(cfg.get("base") or ""), str(cfg.get("model") or ""))).lower()
    return "gemini" in blob or "generativelanguage.googleapis.com" in blob


def backed_hits(q: str, *, native=None) -> list[dict]:
    """Hits from DSH/DeepSeek native web_search or Gemini grounding when that provider is already keyed.
    No new API key. native= is the test hook."""
    if native is not None:
        try:
            return [x for x in _parse_native(native(q)) if is_source(x.get("url") or "")]
        except Exception:
            return []
    if _deepseek_ready():
        key = (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
        headers = {"content-type": "application/json", "accept": "application/json",
                   "anthropic-version": "2023-06-01", "x-api-key": key,
                   "Authorization": f"Bearer {key}", "User-Agent": "deck-studio"}
        body = {"model": os.environ.get("DECK_STUDIO_LLM_MODEL") or "deepseek-v4-flash",
                "max_tokens": 1024,
                "messages": [{"role": "user",
                              "content": [{"type": "text", "text": f"Perform a web search for the query: {q}"}]}],
                "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}],
                "thinking": {"type": "disabled"}}
        try:
            return [x for x in _parse_native(_post_public(DEEPSEEK_MSG, headers, body))
                    if is_source(x.get("url") or "")]
        except (connectors.ConnectorError, OSError, ValueError, TypeError, httpx.HTTPError, KeyError):
            return []
    if _gemini_ready():
        from . import provider
        cfg = provider.direct_config() if provider.is_direct() else {}
        key_name = cfg.get("key_name") or "DECK_STUDIO_LLM_KEY"
        key = (os.environ.get(key_name) or os.environ.get("DECK_STUDIO_LLM_KEY") or "").strip()
        model = (os.environ.get("DECK_STUDIO_LLM_MODEL") or cfg.get("model") or "gemini-2.0-flash").split("/")[-1]
        if not key:
            return []
        url = GEMINI.format(model=model)
        headers = {"content-type": "application/json", "x-goog-api-key": key}
        body = {"contents": [{"role": "user", "parts": [{"text": f"Search the web for: {q}"}]}],
                "tools": [{"google_search": {}}]}
        try:
            return [x for x in _parse_native(_post_public(url, headers, body))
                    if is_source(x.get("url") or "")]
        except (connectors.ConnectorError, OSError, ValueError, TypeError, httpx.HTTPError, KeyError):
            return []
    return []


def _model_sites(q: str, ask) -> list[str]:
    """Likely official sites from the model; still fetched and checked before they become sources."""
    if not ask:
        return []
    try:
        raw = _call_ask(ask, OFFICIAL, f"Subject:\n{q}", "urls").get("urls") or []
    except Exception:
        return []
    out = []
    for u in raw:
        s = _as_https(str(u or "").strip())
        if is_source(s) and not _wiki(s) and not _paper(s) and s not in out:
            out.append(s)
    return out[:6]


def _ui_lang(lang: str | None, q: str) -> str:
    if (lang or "").lower().startswith("zh"):
        return "zh"
    if (lang or "").lower().startswith("en"):
        return "en"
    return "zh" if re.search(r"[\u3400-\u9fff]", q or "") else "en"


def _https(url: str) -> str:
    """Wikidata concepturi is http://www.wikidata.org/...; keep it as https. Other http links stay dropped."""
    u = (url or "").strip()
    if u.startswith("http://"):
        https = "https://" + u[7:]
        if _wiki(https):
            return https
    return u


def _challenge(blob: bytes) -> bool:
    if not blob:
        return False
    head = blob[:4000].decode("utf-8", "replace")
    return bool(CHALLENGE.search(head))


def _parse_hits(blob: bytes, lang: str) -> list[dict]:
    """RSS, SearXNG JSON, Wikipedia, OpenSearch, Wikidata, or DuckDuckGo HTML -> [{title, url, about}]."""
    raw = blob.lstrip() if blob else b""
    if not raw:
        return []
    if raw[:1] == b"<":
        if b"<item>" in raw[:12_000] or b"<rss" in raw[:400].lower():
            return [{"title": (i.findtext("title") or "").strip(), "url": (i.findtext("link") or "").strip(),
                     "about": i.findtext("description") or ""} for i in ET.fromstring(blob).iter("item")]
        from .web_facts import parse_search_html
        return [{"title": h["title"], "url": h["url"], "about": h.get("snippet") or ""}
                for h in parse_search_html(blob.decode("utf-8", "replace"))]
    o = json.loads(blob)
    if isinstance(o, list) and len(o) >= 4 and isinstance(o[1], list):
        titles, descs, urls = o[1], o[2] if len(o) > 2 and isinstance(o[2], list) else [], o[3]
        return [{"title": str(t or ""), "url": str(u or ""), "about": str(d or "")}
                for t, d, u in zip(titles, descs or [""] * len(titles), urls)]
    if isinstance(o, dict) and isinstance(o.get("search"), list) and "query" not in o:
        rows = []
        for x in o["search"]:
            if not isinstance(x, dict):
                continue
            rows.append({"title": str(x.get("label") or x.get("title") or ""),
                         "url": str(x.get("concepturi") or x.get("url") or ""),
                         "about": str(x.get("description") or "")})
        return rows
    if isinstance(o, dict) and (o.get("RelatedTopics") is not None or o.get("AbstractURL")):
        rows = []
        if o.get("AbstractURL"):
            rows.append({"title": str(o.get("Heading") or ""), "url": str(o["AbstractURL"]),
                         "about": str(o.get("AbstractText") or "")})

        def topics(items) -> None:
            for t in items or []:
                if not isinstance(t, dict):
                    continue
                if t.get("FirstURL"):
                    url = str(t["FirstURL"])
                    if not is_source(url):
                        continue
                    text = html.unescape(re.sub(r"<[^>]+>", "", str(t.get("Text") or "")))
                    rows.append({"title": text[:120], "url": url, "about": text})
                topics(t.get("Topics"))

        topics(o.get("RelatedTopics"))
        return rows
    if isinstance(o, dict) and isinstance(o.get("articles"), list):
        return [{"title": str(x.get("title") or ""), "url": _as_https(str(x.get("url") or "")),
                 "about": str(x.get("title") or "")} for x in o["articles"] if isinstance(x, dict)]
    msg = o.get("message") if isinstance(o, dict) else None
    if isinstance(msg, dict) and isinstance(msg.get("items"), list):
        rows = []
        for x in msg["items"]:
            if not isinstance(x, dict):
                continue
            titles = x.get("title") or []
            title = titles[0] if isinstance(titles, list) and titles else str(titles or "")
            links = x.get("link") or []
            u = ""
            if isinstance(links, list) and links and isinstance(links[0], dict):
                u = str(links[0].get("URL") or "")
            u = u or str(x.get("URL") or "")
            rows.append({"title": str(title), "url": _as_https(u), "about": str(title)})
        return rows
    if isinstance(o, dict):
        got = []
        for x in o.get("results") or []:
            if not isinstance(x, dict):
                continue
            if x.get("display_name") or x.get("doi"):
                loc = x.get("primary_location") or {}
                u = (loc.get("landing_page_url") if isinstance(loc, dict) else None) or x.get("doi") or x.get("id") or ""
                got.append({"title": str(x.get("display_name") or ""), "url": _as_https(str(u)),
                            "about": str(x.get("display_name") or "")})
            elif x.get("url"):
                got.append({"title": str(x.get("title") or ""), "url": str(x.get("url") or ""),
                            "about": str(x.get("content") or "")})
        if got:
            return got
        return [{"title": x["title"],
                 "url": f"https://{lang}.wikipedia.org/wiki/{quote(x['title'].replace(' ', '_'))}",
                 "about": x.get("snippet") or ""} for x in (o.get("query") or {}).get("search") or []]
    return []


def _rank(rows: list[dict], q: str, loose: bool = False) -> list[dict]:
    """Hits that can be fetched. Snippet score first so a named place is not crowded out by junk.
    A few passing snippets must not hide pages that only look weak in the title."""
    rows = [x for x in rows if is_source(x.get("url") or "") and not _off_code(x.get("title") or "", q)]
    if not loose:
        rows = [x for x in rows if relevant(x, q) or _maybe_fetch(x, q)]
    rows.sort(key=lambda x: (score(_blob(x), q),
                             not _wiki(x.get("url") or ""),
                             not _paper(x.get("url") or "")), reverse=True)
    return rows


def _by_score(fetched: list) -> list:
    ranked = sorted(fetched, key=lambda it: score(it[3], it[0]["q"]), reverse=True)
    return [it for it in ranked if score(it[3], it[0]["q"]) >= FLOOR]


def _excerpt(text: str, n: int = 280) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()[:n]


def _judge(fetched: list, said: str, ask) -> list[int] | None:
    """Batched rank. Empty keep is a reject. Timeout or error is None (caller falls back to score)."""
    if not fetched or not ask:
        return list(range(len(fetched)))
    listed = "\n".join(
        f"{i}. {(x.get('title') or '')[:60]} {x.get('url') or ''}\n{_excerpt(text)}"
        for i, (x, _n, _b, text) in enumerate(fetched))
    try:
        got = _call_ask(ask, RANK, f"Query:\n{_safe(said)[:200]}\n\n{listed}", "keep")
        if not isinstance(got, dict) or "keep" not in got:
            return None
        keep = [int(i) for i in (got.get("keep") or []) if str(i).isdigit() and 0 <= int(i) < len(fetched)]
        return list(dict.fromkeys(keep))
    except Exception:
        return None


def search(q: str, get=connectors.fetch_public, *, report: bool = False, lang: str | None = None,
           ask=None, native=None, deadline: float | None = None, loose: bool = False):
    """[{title, url, about}] that fit the query. Catalogs are fetched in parallel under the find window.
    Google News is not a source. Extra sources run only on the real fetcher. loose skips the word check."""
    own = os.environ.get("DECK_STUDIO_SEARCH_URL") or ""
    wiki_lang = "zh" if re.search(r"[\u3400-\u9fff]", q) else "en"
    deadline = deadline if deadline is not None else time.monotonic() + BUDGET
    last, out, seen = None, [], set()
    blocked = junk = got_any = False
    extra = get is connectors.fetch_public and "{q}" not in own
    variants = [q] + (_more_queries(q) if extra else [])
    urls = []
    seen_u: set[str] = set()
    for qq in variants[:3]:
        chunk = [own] if "{q}" in own else [_bing_url(qq),
                                            WIKI.replace("LANG", wiki_lang).replace("{q}", quote(qq))]
        if extra:
            chunk += [u.replace("{q}", quote(qq)).replace("LANG", wiki_lang)
                      for u in (DDG, DDG_LITE, DDG_API, OPEN, WIKIDATA)]
            chunk += [OPENALEX.replace("{q}", quote(qq)), CROSSREF.replace("{q}", quote(qq)),
                      GDELT.replace("{q}", quote(qq))]
        for u in chunk:
            if u and u not in seen_u:
                seen_u.add(u)
                urls.append(u)

    def add(rows: list[dict], *, fetch: bool = False) -> int:
        n = 0
        for x in rows:
            x = {**x, "url": _https(x.get("url") or ""),
                 "about": html.unescape(re.sub(r"<[^>]+>", "", x.get("about") or "")).strip()}
            u = x["url"]
            ok = fetch or loose or relevant(x, q) or _maybe_fetch(x, q)
            if is_source(u) and u not in seen and not _off_code(x.get("title") or "", q) and ok:
                seen.add(u)
                out.append(x)
                n += 1
        return n

    if extra or native is not None:
        add(backed_hits(q, native=native))

    resolved = []
    for u in urls:
        if not u:
            continue
        resolved.append(u.replace("{q}", quote(q)) if "{q}" in u else u)
    own_url = own.replace("{q}", quote(q)) if own and "{q}" in own else ""
    catalog = [u for u in resolved if u != own_url]
    blobs = _pool_get(get, catalog, deadline)
    if own_url and _left(deadline) > 0:
        try:
            blobs[own_url] = _mine(own_url)
        except (connectors.ConnectorError, OSError, httpx.HTTPError) as e:
            last = e
    for u in resolved:
        blob = blobs.get(u)
        if blob is None:
            if any(s in u for s in ("bing.com", "duckduckgo", "wikipedia")):
                blocked = True
            continue
        try:
            if _challenge(blob):
                blocked = True
                continue
            rows = _parse_hits(blob, wiki_lang)
            got_any = True
            kept = add(rows, fetch=(u == own_url))
            raw_web = [r for r in rows if is_source(_as_https(r.get("url") or ""))
                       and not _wiki(_https(r.get("url") or ""))]
            if raw_web and not kept:
                junk = True
        except (ET.ParseError, ValueError, KeyError, TypeError) as e:
            last = e
            if any(s in u for s in ("bing.com", "duckduckgo", "wikipedia")):
                blocked = True
    if extra and _left(deadline) > 3:
        add(_wiki_official(q, get, wiki_lang, out, deadline), fetch=True)
        if ask and _left(deadline) > ASK_SEC:
            for href in _model_sites(q, ask):
                add([{"title": urlsplit(href).hostname or href, "url": href,
                      "about": "proposed official site"}], fetch=True)
    if not out and last and not _is_429(last) and not got_any:
        raise connectors.ConnectorError(str(last)[:160])
    wiki_only = bool(out) and all(_wiki(x["url"]) for x in out)
    warn = WARN_WIKI[_ui_lang(lang, q)] if wiki_only and (blocked or junk) else ""
    return (out, warn) if report else out


def _mine(url: str) -> bytes:
    """The owner's own search service may stand in the intranet: only its address from the settings is called, nothing it links to."""
    r = httpx.get(url, timeout=20, follow_redirects=False)
    r.raise_for_status()
    return r.content[:3_000_000]


def page(url: str, get=connectors.fetch_public) -> tuple[str, bytes]:
    """A public page as (file name, content): web pages as text, files as they are."""
    final, ctype, blob = get(url)
    if "html" not in ctype.lower() and not re.match(rb"\s*<(?:!doctype html|html)", blob[:200], re.I):
        return connectors._named(final, ctype), blob
    m = re.search(r"charset=[\"']?([\w-]+)", ctype + " " + blob[:3000].decode("latin-1"), re.I)
    try:
        t = blob.decode(m[1] if m else "utf-8", "replace")
    except LookupError:
        t = blob.decode("utf-8", "replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", t, re.I | re.S)
    name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", title[1]))).strip() if title else urlsplit(final).netloc
    text = connectors.html_to_md(t)
    lines = [x for x in text.split("\n") if len(x.strip(" |-#")) > 1]
    return connectors._safe_name(name[:70], "page") + ".md", "\n".join(lines)[:120_000].encode()


def _synthetic(text: str) -> bool:
    """Generated about-lines and empty fetches are not papers."""
    t = (text or "").strip()
    if len(t) < 200:
        return True
    return bool(SYN.search(t)) and len(t) < 400


def _pool_pages(get, rows: list[dict], words: set[str], deadline: float, stop: int = NEED_PAGES) -> list:
    """Readable pages under the fetch window. Stops once `stop` pages are in."""
    if not rows or _left(deadline) <= 0:
        return []
    by_url: dict[str, tuple] = {}

    def one(x):
        name, blob = page(x["url"], get)
        raw = blob.decode("utf-8", "replace")
        return x, name, blob, raw

    n = min(len(rows), max(stop * 2, stop))
    ex = cf.ThreadPoolExecutor(max_workers=min(WORKERS, n))
    try:
        futs = [ex.submit(one, x) for x in rows[:n]]
        try:
            for fut in cf.as_completed(futs, timeout=_left(deadline)):
                try:
                    item = fut.result()
                    if not _synthetic(item[3]):
                        by_url[item[0]["url"]] = item
                        q = item[0].get("q") or ""
                        good = (sum(1 for it in by_url.values()
                                    if fits(it[3], it[0].get("q") or ""))
                                if q else len(by_url))
                        if good >= stop:
                            break
                except (connectors.ConnectorError, OSError, UnicodeError):
                    pass
        except TimeoutError:
            pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return [by_url[x["url"]] for x in rows if x["url"] in by_url]


def _best(text: str, words: set[str]) -> str:
    """The part of a long page that speaks about the matter."""
    if len(text) <= MAX_CHARS:
        return text
    lines = text.split("\n")
    score = [sum(w in x.lower() for w in words) + .2 * bool(re.search(r"\d", x)) for x in lines]
    order, used, size = sorted(range(len(lines)), key=lambda i: -score[i]), set(), 0
    for i in order:
        for j in (i, i + 1):
            if j < len(lines) and j not in used and size + len(lines[j]) < MAX_CHARS:
                used.add(j)
                size += len(lines[j])
    return "\n".join(lines[i] for i in sorted(used))


def gather(store: Path, pid: str, said: str, find: bool, lang: str = "zh", ask=None, log=lambda t: None, get=connectors.fetch_public) -> dict:
    """{"pages": [{title, url, at}], "failed": [..], "queries": [..]}. The pages stand in the project as papers afterwards."""
    from . import same
    out, day = {"pages": [], "failed": [], "queries": []}, time.strftime("%Y-%m-%d")

    def keep(name: str, blob: bytes, url: str) -> bool:
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(blob)
        try:
            got = same.add_file(store, pid, name, Path(f.name))
            same.mark(store, pid, [x["id"] for x in got["added"]], url=url, at=day)
        except same.SameError as e:
            if "已经在项目里" not in str(e):
                out["failed"].append(f"{url}：{e}")
                return False
        finally:
            Path(f.name).unlink(missing_ok=True)
        out["pages"].append({"title": Path(name).stem, "url": url, "at": day})
        return True

    for u in links(said):
        log(f"读网页 {urlsplit(u).netloc}")
        try:
            name, blob = page(u, get)
            keep(name, _stamp(name, blob, u, day), u)
        except (connectors.ConnectorError, OSError) as e:
            out["failed"].append(f"{u}：{e}")
    if not find:
        return out
    start = time.monotonic()
    deadline = start + BUDGET
    find_end = start + FIND_SEC
    fetch_end = deadline - (ASK_SEC if ask else 0)
    found: dict[str, dict] = {}
    _extra_places.set(())
    qs = queries(said, ask)
    ui = _ui_lang(lang, qs[0] if qs else said)
    for q in qs:
        if _left(find_end) <= 0:
            break
        log(f"上网查：{q}")
        out["queries"].append(q)
        try:
            hits, _warn = search(q, get, report=True, lang=lang, ask=None,
                                 deadline=find_end, loose=bool(ask))
            for x in _rank(hits, q, loose=bool(ask))[:16]:
                found.setdefault(x["url"], {**x, "q": q})
        except connectors.ConnectorError as e:
            out["failed"].append(f"上网查「{q}」没查成：{e}")
    found = {u: x for u, x in found.items()
             if is_source(u) and not _off_code(x.get("title") or "", x["q"])}
    words = {w for q in out["queries"] for w in _words(q)} | {w for q in out["queries"] for w in _terms(q)}
    by_q: dict[str, list] = {}
    for x in found.values():
        by_q.setdefault(x["q"], []).append(x)
    turn = [x for row in zip(*(v + [None] * (5 - len(v)) for v in by_q.values())) for x in row if x] if by_q else []
    fetched = _pool_pages(get, turn, words, fetch_end, stop=NEED_PAGES)
    if ask and fetched:
        idx = _judge(fetched, said, ask)
        if idx is None:
            chosen = _by_score(fetched)
        elif not idx:
            out["failed"] = [w for w in out["failed"] if w not in WARN_WIKI.values() and w not in WARN_NONE.values()]
            out["failed"].append(WARN_DROP[ui])
            return out
        else:
            chosen = [fetched[i] for i in idx]
    elif ask:
        chosen = []
    else:
        chosen = _by_score(fetched)
    n, hosts = 0, set()
    for x, name, blob, text in chosen:
        if n >= MAX_PAGES:
            break
        host = (urlsplit(x["url"]).hostname or "").lower()
        if host in hosts:
            continue
        log(f"读网页 {urlsplit(x['url']).netloc}")
        saved = _best(text, words) if name.endswith(".md") else text
        if keep(name, _stamp(name, saved.encode() if name.endswith(".md") else blob, x["url"], day), x["url"]):
            hosts.add(host)
            n += 1
    out["failed"] = [w for w in out["failed"] if w not in WARN_WIKI.values() and w not in WARN_NONE.values()]
    if not out["pages"]:
        out["failed"].append(WARN_NONE[ui])
    elif all(_wiki(p["url"]) for p in out["pages"]):
        out["failed"].append(WARN_WIKI[ui])
    return out


def _stamp(name: str, blob: bytes, url: str, day: str) -> bytes:
    return f"来源：{url}（{day} 读取）\n".encode() + blob if name.endswith((".md", ".txt")) else blob
