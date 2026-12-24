"""New content from links and the internet, kept as papers of the project with their address and date.

gather(store, pid, said, ask) reads every public link in the words of the person and, when asked to search, looks the matter up.
Only what the person typed leaves this computer: never a paper, a file name, a fact or a rewritten request (a rewritten request can
hold words of a paper). Pages are read through connectors.fetch_public: public https only, private addresses refused.
A page is a paper like any other: its figures count only with the line they stand in, and the report lists every address."""
from __future__ import annotations

import re
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import connectors

LINK = re.compile(r"https://[^\s<>\"'，。；、）)】》]+", re.I)
WANT = re.compile(r"上网|网上|互联网|网络上|联网|查一下|查查|查找|搜一下|搜索|搜搜|最新(?:的)?(?:消息|资料|数据|信息|新闻|政策|行情|价格)|\b(?:internet|online|web ?search|google|look (?:it |this )?up|search (?:for|the)|latest (?:news|data|figures|information|prices?))\b", re.I)
FEEDS = ("https://www.bing.com/search?format=rss&q=", "https://cn.bing.com/search?format=rss&q=")
MAX_LINKS, MAX_PAGES, MAX_CHARS = 8, 6, 9000

ASK = """Somebody wants a file made and needs facts from the internet for it. From their words alone write 1 to 4 short search queries that find the content (the matter itself, never the file format or the layout). Use the language in which good sources are likely; mix two languages when that helps. Leave out names of private persons, phone numbers, and account or order numbers.
JSON only: {"queries": [""]}"""


def links(said: str) -> list[str]:
    return list(dict.fromkeys(x.rstrip(".,;:!?") for x in LINK.findall(said or "")))[:MAX_LINKS]


def wants(said: str) -> bool:
    return bool(WANT.search(LINK.sub(" ", said or "")))


def _safe(t: str) -> str:
    """What may stand in a search: the words typed, without mail addresses and long numbers."""
    t = LINK.sub(" ", t)
    t = re.sub(r"\S+@\S+|\d[\d\s-]{6,}\d", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def queries(said: str, ask=None) -> list[str]:
    t = _safe(said)[:1500]
    if ask:
        try:
            got = [_safe(str(q))[:120] for q in ask(ASK, f"Their words:\n{t}", "queries").get("queries") or [] if str(q).strip()]
            if got:
                return got[:4]
        except Exception:                               # no answer: the words themselves are the query
            pass
    t = re.sub(r"请|麻烦|帮我|给我|照着(?:这个|这份)?|(?:的)?(?:格式|模板|样子)|做(?:一)?[份个张]|写(?:一)?[份个张]|上网(?:查|找|搜)?(?:一下)?|查一下|搜一下|\b(?:please|make|write|create|using|use|this|format|template|search|online|internet)\b", " ", t, flags=re.I)
    return [re.sub(r"\s+", " ", t).strip(" ，,。.")[:80]] if t.strip(" ，,。.") else []


def search(q: str, get=connectors.fetch_public) -> list[dict]:
    """[{title, url, about}] from a search feed that needs no key."""
    last = None
    for f in FEEDS:
        try:
            _, _, blob = get(f + quote(q), 3_000_000)
            root = ET.fromstring(blob)
            out = [{"title": (i.findtext("title") or "").strip(), "url": (i.findtext("link") or "").strip(), "about": re.sub(r"<[^>]+>", "", i.findtext("description") or "").strip()} for i in root.iter("item")]
            if out:
                return [x for x in out if x["url"].startswith("https://")]
        except (connectors.ConnectorError, ET.ParseError, OSError) as e:
            last = e
    if last:
        raise connectors.ConnectorError(str(last)[:160])
    return []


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
    import html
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
    for q in queries(said, ask):
        log(f"上网查：{q}")
        out["queries"].append(q)
        try:
            for x in search(q, get)[:5]:
                found.setdefault(x["url"], {**x, "q": q})
        except connectors.ConnectorError as e:
            out["failed"].append(f"上网查「{q}」没查成：{e}")
    words = {w.lower() for q in out["queries"] for w in re.findall(r"[A-Za-z]{3,}|\d{4}", q)} | {r[i:i + 2] for q in out["queries"] for r in re.findall(r"[\u3400-\u9fff]{2,}", q) for i in range(len(r) - 1)}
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
            if text is not None and (len(text) < 200 or not any(w in text.lower() for w in words)):
                continue
            n += keep(name, _stamp(name, blob if text is None else text.encode(), x["url"], day), x["url"])
        except (connectors.ConnectorError, OSError):
            if x["about"]:                              # the page is closed: what the search says about it, marked as that
                name = connectors._safe_name(x["title"][:70], "result") + ".md"
                n += keep(name, _stamp(name, x["about"].encode(), x["url"], day), x["url"])
    if not n and not out["failed"]:
        out["failed"].append("上网查了，没有找到合适的内容")
    return out


def _stamp(name: str, blob: bytes, url: str, day: str) -> bytes:
    return f"来源：{url}（{day} 读取）\n".encode() + blob if name.endswith((".md", ".txt")) else blob
