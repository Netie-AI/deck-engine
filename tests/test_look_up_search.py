"""Web search must keep a matching non-Wikipedia hit.

Live results were Wikipedia-only because junk Bing RSS was filtered. That is still
open (source quality). This test guards the code path that must not drop a hit
that does fit the query.
"""
from __future__ import annotations

from deck_engine.studio import look_up


def test_relevant_bing_hit_is_kept():
    rss = (
        b'<?xml version="1.0"?><rss><channel>'
        b"<item><title>Bluefin Ferry Q3 passengers</title>"
        b"<link>https://example.org/ferry-q3</link>"
        b"<description>Bluefin Ferry carried passengers in Q3</description></item>"
        b"</channel></rss>"
    )
    wiki = (
        b'{"query": {"search": [{"title": "Ferry", "snippet": "A ferry is a boat that carries people"}]}}'
    )

    def get(url, limit=0):
        if "wikipedia.org" in url:
            return url, "application/json", wiki
        return url, "application/rss+xml", rss

    got = look_up.search("Bluefin Ferry passengers", get=get)
    urls = [x["url"] for x in got]
    assert any("example.org/ferry-q3" in u for u in urls), got
