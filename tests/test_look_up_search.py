"""Web search must keep a matching non-Wikipedia hit. Wikipedia-only live results were a real miss."""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine.studio import look_up


def test_relevant_bing_hit_is_kept():
    rss = (
        b'<?xml version="1.0"?><rss><channel>'
        b"<item><title>Bluefin Ferry Q3 passengers</title>"
        b"<link>https://example.org/ferry-q3</link>"
        b"<description>Bluefin Ferry carried passengers in Q3</description></item>"
        b"</channel></rss>"
    )
    wiki = json.dumps({
        "query": {"search": [{"title": "Ferry", "snippet": "A ferry is a boat that carries people"}]}
    }).encode()

    def get(url, limit=0):
        if "wikipedia.org" in url:
            return url, "application/json", wiki
        return url, "application/rss+xml", rss

    got = look_up.search("Bluefin Ferry passengers", get=get)
    urls = [x["url"] for x in got]
    assert any("example.org/ferry-q3" in u for u in urls), got


def test_search_source_list_is_not_wikipedia_only():
    src = (look_up.search.__doc__ or "") + Path(look_up.__file__).read_text(encoding="utf-8")
    assert "wikipedia.org" in src
    assert "bing.com" in src or "DECK_STUDIO_SEARCH_URL" in src
