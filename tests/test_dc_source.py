"""Optional DropConvert adapter. DropConvert itself is not changed. Fictional payloads."""
import httpx
import pytest

from deck_engine import dc_source, sources


def test_probe_is_localhost():
    st = dc_source.probe(timeout=0.3)
    assert "up" in st and ("127.0.0.1" in st["url"] or "localhost" in st["url"])


def test_fetch_needs_token(monkeypatch):
    monkeypatch.delenv("DROPCONVERT_TOKEN", raising=False)
    monkeypatch.delenv("DROPCONVERT_KEY", raising=False)
    monkeypatch.delenv("DROPCONVERT_TOKEN_FILE", raising=False)
    monkeypatch.setattr(dc_source, "probe", lambda timeout=1.5: {"up": True, "url": dc_source.DEFAULT_URL})
    with pytest.raises(sources.DataError) as e:
        dc_source.fetch("kb", {"from": "dropconvert", "query": "fictional topic"})
    assert "DROPCONVERT_TOKEN" in e.value.errors[0]


def test_token_from_local_file(tmp_path, monkeypatch):
    monkeypatch.delenv("DROPCONVERT_TOKEN", raising=False)
    monkeypatch.delenv("DROPCONVERT_KEY", raising=False)
    tok = tmp_path / "api-token.txt"
    tok.write_text("file-token\n", encoding="utf-8")
    monkeypatch.setenv("DROPCONVERT_TOKEN_FILE", str(tok))
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    assert dc_source._token() == "file-token"


def test_fetch_search_and_doc(monkeypatch):
    calls = []

    def fake_get(url, headers=None, timeout=8.0):
        calls.append((url, headers.get("X-DropConvert-Token") if headers else None))
        if "/api/search" in url:
            return httpx.Response(200, json={"results": [{"title": "Fictional note", "folder": "demo"}]})
        return httpx.Response(200, json={"name": "demo", "pages": 1, "markdown": "Example."})

    monkeypatch.setenv("DROPCONVERT_TOKEN", "test-token")
    monkeypatch.setattr(dc_source, "probe", lambda timeout=1.5: {"up": True, "url": dc_source.DEFAULT_URL})
    monkeypatch.setattr(httpx, "get", fake_get)

    got = dc_source.fetch("kb", {"from": "dropconvert", "query": "fictional topic"})
    assert got["origin"] == "dropconvert:search" and got["rows"][0]["title"] == "Fictional note"
    assert calls[0][1] == "test-token"
    got = dc_source.fetch("doc", {"from": "dropconvert", "doc": "demo"})
    assert got["origin"].startswith("dropconvert:doc:") and "Example" in got["rows"][0]["markdown"]


def test_sources_load_dropconvert(monkeypatch):
    monkeypatch.setenv("DROPCONVERT_TOKEN", "test-token")
    monkeypatch.setattr(dc_source, "probe", lambda timeout=1.5: {"up": True, "url": dc_source.DEFAULT_URL})
    monkeypatch.setattr(dc_source, "fetch", lambda name, d: {
        "rows": [{"title": "Fictional"}], "total": 1, "origin": "dropconvert:search"})
    sets, prov = sources.load({"kb": {"from": "dropconvert", "query": "fictional topic"}})
    assert sets["kb"][0]["title"] == "Fictional" and prov[0]["origin"] == "dropconvert:search"


def test_doc_path_refused(monkeypatch):
    monkeypatch.setenv("DROPCONVERT_TOKEN", "test-token")
    monkeypatch.setattr(dc_source, "probe", lambda timeout=1.5: {"up": True, "url": dc_source.DEFAULT_URL})
    with pytest.raises(sources.DataError):
        dc_source.fetch("doc", {"from": "dropconvert", "doc": "../secret"})
