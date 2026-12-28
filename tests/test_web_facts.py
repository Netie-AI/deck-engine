"""Cited web facts: public lookup, company queries refused, Ascend lane off. Fictional pages."""
import pytest

from deck_engine.studio import web_facts as W

DDG = """
<html><body>
<a class="result__a" href="https://example.com/solar-2024">Public solar module prices 2024</a>
<a class="result__snippet" href="https://example.com/solar-2024">Average module price was 0.11 USD per watt in 2024.</a>
<a class="result__a" href="http://127.0.0.1/secret">Private host</a>
</body></html>
"""
PAGE = """
<html><head><title>IEA solar note (fictional)</title></head>
<body><p>Average module price was 0.11 USD per watt in 2024. Capacity additions reached 450 GW.</p></body>
</html>
"""


def _http(url, *, params=None, timeout=8.0):
    if "duckduckgo" in url:
        return 200, url, DDG
    if url.startswith("https://example.com/"):
        return 200, url, PAGE
    return 404, url, ""


@pytest.fixture
def public_web(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_WEB", "1")
    monkeypatch.setattr(W.provider, "destination", lambda: "deepseek")
    yield


def test_web_off_by_default(monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_WEB", raising=False)
    monkeypatch.setattr(W.provider, "destination", lambda: "deepseek")
    ok, why = W.allow_web()
    assert ok is False and "off" in why


def test_web_off_on_ascend_even_when_flag_set(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_WEB", "1")
    monkeypatch.setattr(W.provider, "destination", lambda: "ascend")
    ok, why = W.allow_web()
    assert ok is False and "Ascend" in why
    found = W.search("public solar module price 2024")
    assert found["ok"] is False and found["hits"] == []


@pytest.mark.parametrize("q", [
    r"D:\Projects\secret.pptx",
    "file://intranet/share",
    "\\\\fileserver\\decks",
])
def test_path_queries_are_refused(q, public_web):
    with pytest.raises(W.QueryRefused):
        W.sanitize_query(q)


def test_sanitize_matches_look_up_no_company_word_list(public_web):
    from deck_engine.studio import look_up
    q = "huawei confidential quarterly"
    assert W.sanitize_query(q) == look_up._safe(q)
    assert "ISO 9001" in W.sanitize_query("Search the web for ISO 9001")


def test_web_search_uses_look_up_when_no_http_hook(public_web, monkeypatch):
    from deck_engine.studio import look_up

    def fake(q, get=None, **k):
        return [{"title": "ISO 9001", "url": "https://www.iso.org/iso-9001-quality-management.html",
                 "about": "ISO 9001 quality management systems"}]

    monkeypatch.setattr(look_up, "search", fake)
    found = W.search("ISO 9001")
    assert found["ok"] and found["hits"][0]["url"].startswith("https://www.iso.org/")


def test_web_search_drops_ddg_hosts_and_off_topic(public_web):
    html = """
    <html><body>
    <a class="result__a" href="https://example.com/solar-2024">Public solar module prices 2024</a>
    <a class="result__snippet" href="https://example.com/solar-2024">Average module price was 0.11 USD per watt in 2024.</a>
    <a class="result__a" href="https://duckduckgo.com/solar">Solar (instant)</a>
    <a class="result__snippet" href="https://duckduckgo.com/solar">DuckDuckGo instant answer</a>
    <a class="result__a" href="https://example.com/cochin">Cochin Shipyard ATR 42</a>
    <a class="result__snippet" href="https://example.com/cochin">Kollam port ATR 42</a>
    </body></html>
    """

    def http(url, *, params=None, timeout=8.0):
        if "duckduckgo" in url:
            return 200, url, html
        return 404, url, ""

    found = W.search("public solar module price 2024", http_get=http)
    assert found["ok"]
    urls = [h["url"] for h in found["hits"]]
    assert urls == ["https://example.com/solar-2024"]


def test_lookup_returns_cited_rows(public_web):
    got = W.lookup(["public solar module price 2024"], http_get=_http)
    assert got["ok"] and got["facts"]
    rows = W.as_rows(got["facts"])
    assert rows and all(r["source_url"].startswith("https://") for r in rows)
    assert all("0.11" in r["claim"] or r["source_url"] for r in rows)
    ds = W.as_dataset(got["facts"])
    assert ds["from"] == "rows" and ds["rows"][0]["id"] == "W1"
    passages = W.as_passages(got["facts"])
    assert passages[0]["id"] == "W1" and passages[0]["source"].startswith("https://")


def test_session_cites_into_sets(public_web):
    sess = W.Session(http_get=_http)
    text, err = sess.run("web_search", {"query": "public solar module price 2024"})
    assert not err and "example.com/solar-2024" in text
    text, err = sess.run("web_fetch", {"url": "https://example.com/solar-2024"})
    assert not err and "0.11" in text
    text, err = sess.run("cite_web_fact", {
        "claim": "Average module price was 0.11 USD per watt in 2024.",
        "source_url": "https://example.com/solar-2024",
        "source_title": "IEA solar note (fictional)",
        "value": "0.11",
    })
    assert not err and text.startswith("cited W")
    sets = []
    sess.absorb(sets)
    assert sets[0]["name"] == "web_facts" and sets[0]["rows"][0]["source_url"].startswith("https://")


def test_cgnat_and_docs_ranges_refused():
    assert W.public_url("http://100.64.0.1/") is False
    assert W.public_url("http://198.51.100.1/") is False
    assert W.public_url("http://192.0.2.1/") is False


def test_resolved_public_refuses_private_dns(monkeypatch):
    def gai(host, *a, **k):
        if host == "private.example":
            return [(2, 1, 6, "", ("10.0.0.1", 0))]
        return [(2, 1, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr(W.socket, "getaddrinfo", gai)
    assert W.resolved_public("https://private.example/x") is False
    assert W.resolved_public("https://example.com/x") is True


def test_redirect_dns_checked_before_connect(monkeypatch, public_web):
    class FakeResp:
        status = 302
        def getheader(self, name):
            return "http://private.example/secret" if name == "Location" else None
        def read(self, n):
            return b""

    class FakeConn:
        def __init__(self, *a, **k):
            pass
        def request(self, *a, **k):
            pass
        def getresponse(self):
            return FakeResp()
        def close(self):
            pass

    def gai(host, *a, **k):
        if "private" in str(host):
            return [(2, 1, 6, "", ("10.0.0.1", 0))]
        return [(2, 1, 6, "", ("93.184.216.34", 0))]

    seen = []

    def conn(addr, timeout=None):
        seen.append(addr[0])
        class Sock:
            def close(self):
                pass
        return Sock()

    monkeypatch.setattr(W.socket, "getaddrinfo", gai)
    monkeypatch.setattr(W.socket, "create_connection", conn)
    monkeypatch.setattr(W.http.client, "HTTPConnection", FakeConn)
    status, _, body = W._http_get("http://example.com/go")
    assert status == 0 and body == ""
    assert "10.0.0.1" not in seen


def test_http_get_connects_to_resolved_ip(monkeypatch, public_web):
    seen = {}

    def gai(host, *a, **k):
        return [(2, 1, 6, "", ("93.184.216.34", 0))]

    def conn(addr, timeout=None):
        seen["addr"] = addr
        raise OSError("stop")

    monkeypatch.setattr(W.socket, "getaddrinfo", gai)
    monkeypatch.setattr(W.socket, "create_connection", conn)
    status, _, body = W._http_get("http://example.com/")
    assert seen["addr"][0] == "93.184.216.34"
    assert status == 0 and body == ""


def test_session_refuses_private_url(public_web):
    sess = W.Session(http_get=_http)
    text, err = sess.run("web_fetch", {"url": "http://127.0.0.1/x"})
    assert err and "public" in text
    text, err = sess.run("cite_web_fact", {"claim": "a secret figure 12", "source_url": "http://10.0.0.1/x"})
    assert err
    assert W.public_url("http://127.0.0.1/x") is False
    assert W.resolved_public("http://127.0.0.1/secret") is False
    assert W.resolved_public("http://169.254.1.1/x") is False
    status, _, body = W._http_get("http://127.0.0.1/")
    assert status == 0 and body == ""


def test_build_web_absorbs_facts(public_web):
    from deck_engine.studio import build
    sets = []
    found = build.web({"web_topic": "public solar module price 2024", "_http_get": _http}, sets)
    assert found and found.get("web_facts")
    assert any(ds.get("name") == "web_facts" for ds in sets)


def test_kit_hides_web_on_ascend(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_WEB", "1")
    monkeypatch.setattr(W.provider, "destination", lambda: "ascend")
    from deck_engine.studio.agent_kit import Kit
    kit = Kit()
    names = {t["name"] for t in kit.tools()}
    assert "web_search" not in names
    text, err = kit.run("web_search", {"query": "public solar module price 2024"})
    assert err and "Ascend" in text
