"""New content from links and the internet, kept as papers of the project with their address and date.

gather(store, pid, said, ask) reads every public link in the words of the person and, when asked to search, looks the matter up.
Only what the person typed leaves this computer: never a paper, a file name, a fact or a rewritten request (a rewritten request can
hold words of a paper). Pages are read through connectors.fetch_public: public https only, private addresses refused.
A page is a paper like any other: its figures count only with the line they stand in, and the report lists every address."""
from __future__ import annotations

import html
import json
import os
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from . import connectors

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
CHALLENGE = re.compile(r"bots use duckduckgo|enable javascript|access denied|captcha|unusual traffic", re.I)
WIKI_HOST = re.compile(r"(?:^|\.)(?:wikipedia|wikimedia|wikidata)\.org$", re.I)
DDG_HOST = re.compile(r"(?:^|\.)duckduckgo\.com$", re.I)
WARN_WIKI = {
    "zh": "搜索引擎被拦或答非所问，结果只有维基百科。把网址贴进要求，或设置 DECK_STUDIO_SEARCH_URL。",
    "en": "Search engines were blocked or off-topic; only Wikipedia remains. Paste URLs into the request, or set DECK_STUDIO_SEARCH_URL.",
}
STOP = set("the and for with from that this what how are was into about new latest best".split())
MAX_LINKS, MAX_PAGES, MAX_CHARS = 8, 6, 9000

ASK = """Somebody wants a file made and needs facts from the internet for it.
Name the subject they want facts about, not the instruction to search and not the file to make.
"Search the web for ISO 9001 and make a short deck" -> queries about ISO 9001, never "the web" or "a short deck".
Write 1 to 4 short search queries for that subject. Give the same topic in English and in Chinese when both help.
Leave out names of private persons, phone numbers, and account or order numbers.
JSON only: {"queries": [""]}"""
RANK = """These are web search hits for one query. Keep the rows that are about the query; drop off-topic or empty ones.
JSON only: {"keep": [0]}  (0-based indexes, at least one if any row fits)"""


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
    if codes and len(_words(leftover)) <= 1:
        return re.sub(r"\s+", " ", codes[0]).strip()
    return stripped[:80]


def queries(said: str, ask=None) -> list[str]:
    """1 to 4 search queries for the topic of the request. Model when available, else the topic itself."""
    t = _safe(said)[:1500]
    if ask:
        try:
            raw = ask(ASK, f"Their words:\n{t}", "queries").get("queries") or []
            got = []
            for q in raw:
                s = _topic(str(q)) or _safe(str(q))[:120]
                if s and s not in got:
                    got.append(s[:120])
            if got:
                return got[:4]
        except Exception:                               # no answer: the topic of the words
            pass
    t = _topic(said)
    return [t] if t else []


def _words(q: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}|\d{3,}[A-Za-z]?", q)} - STOP | {r[i:i + 2] for r in re.findall(r"[\u3400-\u9fff]{2,}", q) for i in range(len(r) - 1)}


def fits(text: str, q: str, share: float = .4) -> bool:
    """Does a page speak about the query? A free feed often answers a program with pages about something else."""
    w, t = _words(q), text.lower()
    hit = sum(x in t for x in w)
    return bool(w) and hit >= max(min(2, len(w)), share * len(w))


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
    """A page that can be a source: https, not a DuckDuckGo instant-answer link."""
    u = _https(url or "")
    return u.startswith("https://") and not _ddg_host(u)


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
    if isinstance(o, dict):
        got = [{"title": str(x.get("title") or ""), "url": str(x.get("url") or ""), "about": str(x.get("content") or "")}
               for x in o.get("results") or [] if isinstance(x, dict)]
        if got:
            return got
        return [{"title": x["title"],
                 "url": f"https://{lang}.wikipedia.org/wiki/{quote(x['title'].replace(' ', '_'))}",
                 "about": x.get("snippet") or ""} for x in (o.get("query") or {}).get("search") or []]
    return []


def _rank(rows: list[dict], q: str, ask) -> list[dict]:
    """Keep hits about the query. Off-topic rows never become sources. Model picks among the ones that fit."""
    rows = [x for x in rows if is_source(x.get("url") or "") and not _off_code(x.get("title") or "", q)]
    fitted = [x for x in rows if fits((x.get("title") or "") + " " + (x.get("about") or ""), q, .34)]
    if not ask or len(fitted) < 2:
        fitted.sort(key=lambda x: (q.lower() in (x.get("title") or "").lower(),
                                   sum(w in (x.get("title") or "").lower() for w in _words(q))), reverse=True)
        return fitted
    try:
        listed = "\n".join(f"{i}. {x.get('title') or ''} | {(x.get('about') or '')[:140]} | {x.get('url') or ''}"
                           for i, x in enumerate(fitted))
        got = ask(RANK, f"Query: {q}\n\nResults:\n{listed}", "keep")
        keep = [int(i) for i in (got.get("keep") or []) if str(i).isdigit() and 0 <= int(i) < len(fitted)]
        picked = [fitted[i] for i in dict.fromkeys(keep)]
        return picked or fitted
    except Exception:
        return fitted


def search(q: str, get=connectors.fetch_public, *, report: bool = False, lang: str | None = None):
    """[{title, url, about}] that fit the query. Owner search URL if set, else Bing RSS, Wikipedia,
    DuckDuckGo (HTML, lite, instant answer) and Wikidata. No extra key. The same cleaned query goes
    to every source. Extra sources run only on the real fetcher so tests that inject `get` stay isolated.
    DuckDuckGo instant-answer links are not sources. report=True -> (hits, warn). warn is in `lang`
    when engines were blocked or junk and only wiki-family remains."""
    own = os.environ.get("DECK_STUDIO_SEARCH_URL") or ""
    wiki_lang = "zh" if re.search(r"[\u3400-\u9fff]", q) else "en"
    last, out, seen = None, [], set()
    blocked = junk = False
    extra = get is connectors.fetch_public and "{q}" not in own
    urls = [own] if "{q}" in own else [FEED, WIKI.replace("LANG", wiki_lang)]
    if extra:
        urls += [DDG, DDG_LITE, DDG_API, OPEN.replace("LANG", wiki_lang), WIKIDATA.replace("LANG", wiki_lang)]

    def add(rows: list[dict], loose: bool) -> int:
        n = 0
        for x in rows:
            x = {**x, "url": _https(x.get("url") or ""),
                 "about": html.unescape(re.sub(r"<[^>]+>", "", x.get("about") or "")).strip()}
            u = x["url"]
            blob = (x.get("title") or "") + " " + x["about"]
            if (is_source(u) and u not in seen and not _off_code(x.get("title") or "", q)
                    and (loose or fits(blob, q, .34))):
                seen.add(u)
                out.append(x)
                n += 1
        return n

    for u in urls:
        try:
            blob = _mine(u.replace("{q}", quote(q))) if u == own else get(u.replace("{q}", quote(q)), 3_000_000)[2]
            if _challenge(blob):
                blocked = True
                continue
            rows = _parse_hits(blob, wiki_lang)
            kept = add(rows, loose=(u == own))
            raw_web = [r for r in rows if is_source(r.get("url") or "") and not _wiki(_https(r["url"]))]
            if raw_web and not kept:
                junk = True
        except (connectors.ConnectorError, ET.ParseError, OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as e:
            last = e
            blocked = True
    if not out and last:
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
    from . import web_research as W
    if W.can_search()[0] and get is connectors.fetch_public:
        log("模型上网查")
        try:
            r = W.research(_safe(said), lang, 12)
            by: dict = {}
            for f in r["facts"]:
                by.setdefault((f["source_url"], f["source_title"]), []).append(f["claim"] + (f"（{f['as_of']}）" if f["as_of"] and f["as_of"] not in f["claim"] else ""))
            for t in r["tables"]:
                by.setdefault((t["source_url"], t["name"]), []).extend([" | ".join(t["columns"]), *(" | ".join(map(str, q)) for q in t["rows"])])
            for (url, title), lines in by.items():
                name = connectors._safe_name(title[:70], urlsplit(url).netloc) + ".md"
                keep(name, _stamp(name, "\n".join(lines).encode(), url, day), url)
            if r["facts"] or r["tables"]:
                out["queries"].append(_safe(said)[:200])
                return out
        except Exception as e:                          # the plain search is still there
            log(f"模型没查成：{str(e)[:100]}")
    found: dict[str, dict] = {}
    qs = queries(said, ask)
    if find and get is connectors.fetch_public:
        from . import web_facts as WF
        ok, _ = WF.allow_web()
        if ok:
            sess = WF.Session()
            for q in qs[:2]:
                log(f"上网查：{q}")
                text, err = sess.run("web_search", {"query": q})
                if err:
                    out["failed"].append(f"上网查「{q}」没查成：{text[:120]}")
                    continue
                for h in sess.hits:
                    blob = (h.get("title") or "") + " " + (h.get("snippet") or "")
                    if is_source(h["url"]) and fits(blob, q, .34):
                        found.setdefault(h["url"], {"title": h.get("title") or "", "url": h["url"],
                                                   "about": h.get("snippet") or "", "q": q})
    for q in qs:
        log(f"上网查：{q}")
        out["queries"].append(q)
        try:
            hits, warn = search(q, get, report=True, lang=lang)
            if warn and warn not in out["failed"]:
                out["failed"].append(warn)
            ranked = _rank(hits[:8], q, ask)
            for x in ranked[:5]:
                found.setdefault(x["url"], {**x, "q": q})
        except connectors.ConnectorError as e:
            out["failed"].append(f"上网查「{q}」没查成：{e}")
    found = {u: x for u, x in found.items()
             if is_source(u) and not _off_code(x.get("title") or "", x["q"])
             and fits((x.get("title") or "") + " " + (x.get("about") or ""), x["q"], .34)}
    words = {w for q in out["queries"] for w in _words(q)}
    # one page of each query in turn, and no site twice in a row of luck
    by_q: dict[str, list] = {}
    for x in found.values():
        by_q.setdefault(x["q"], []).append(x)
    turn = [x for row in zip(*(v + [None] * (5 - len(v)) for v in by_q.values())) for x in row if x] if by_q else []
    n = 0
    for x in turn:
        if n >= MAX_PAGES:
            break
        log(f"读网页 {urlsplit(x['url']).netloc}")
        try:
            name, blob = page(x["url"], get)
            text = _best(blob.decode("utf-8", "replace"), words) if name.endswith(".md") else None
            if text is not None and (len(text) < 200 or not fits(text, x["q"])):
                continue
            n += keep(name, _stamp(name, blob if text is None else text.encode(), x["url"], day), x["url"])
        except (connectors.ConnectorError, OSError):
            about = x.get("about") or ""
            if about and fits((x.get("title") or "") + " " + about, x["q"], .34):
                name = connectors._safe_name(x["title"][:70], "result") + ".md"
                n += keep(name, _stamp(name, about.encode(), x["url"], day), x["url"])
    if not n and not out["failed"]:
        out["failed"].append("上网查了，没有找到合适的内容。把网址贴在要求里，就会直接读那几页")
    return out


def _stamp(name: str, blob: bytes, url: str, day: str) -> bytes:
    return f"来源：{url}（{day} 读取）\n".encode() + blob if name.endswith((".md", ".txt")) else blob
