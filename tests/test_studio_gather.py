"""Harness resource notes and the icon / photo tools. No network."""
from deck_engine.studio import gather
from deck_engine.studio import photos
from deck_engine.studio.evidence import Research

ASK = "把第1、2页改成4个卖点\n1. 全球交付经验，亚太已验证\n2. E2E工具和AI能力\n3. 本地能力：专家、分包、供应和物流\n4. 本地项目经验，授权即可工勘"


def test_selling_points_match_one_icon_per_cue():
    names = gather.icon_names(ASK)
    assert names[:6] == ["globe", "chip", "users", "truck", "map-pin", "flag"]
    text = gather.note(ASK)
    assert "globe" in text and "chip" in text and "truck" in text
    assert "native chart" in text and "search_photos" in text
    assert gather.note("") == ""
    assert gather.icon_names("nothing-in-the-cues") == []


def test_list_icons_and_photo_tool_do_not_need_files(monkeypatch):
    r = Research(None, [])
    out, err = r.run("list_icons", {"query": ASK, "n": 4})
    assert not err and out.startswith("icons: globe, chip, users, truck")
    assert r.run("list_icons", {"query": ""})[1] is True

    def fake_search(query, n=8):
        assert "port" in query
        return [{"id": "wm-1", "title": "Container port", "licence": "CC0", "credit": "Photo: A, CC0"}]

    monkeypatch.setattr("deck_engine.studio.photos.search", fake_search)
    out, err = r.run("search_photos", {"query": "container port at dusk"})
    assert not err and "wm-1" in out and "CC0" in out and "URL" in out
    assert r.trace[-1]["tool"] == "search_photos"

    def offline(query, n=8):
        raise photos.PhotoError("photo search is offline (URLError)")

    monkeypatch.setattr("deck_engine.studio.photos.search", offline)
    out, err = r.run("search_photos", {"query": "port"})
    assert err and "offline" in out
    assert r.run("search_photos", {"query": ""})[1] is True
