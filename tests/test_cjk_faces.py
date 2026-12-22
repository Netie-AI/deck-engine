"""A Chinese deck keeps the face its pack leads with, so digits and Latin do not change under a pack that starts with YaHei."""
from deck_engine import style


def _fonts(pack):
    st = style.resolve({"pack": pack})
    before = {k: list(v) for k, v in st.fonts.items() if isinstance(v, list)}
    style.sans_cjk(st)
    return before, st.fonts


def test_a_pack_that_leads_with_a_chinese_face_keeps_it_first():
    for pack in ("huawei-red", "huawei-review", "cn-dashboard", "hw-report"):
        before, after = _fonts(pack)
        assert after["body"][0] == before["body"][0] and after["display"][0] == before["display"][0], pack


def test_a_latin_pack_gets_a_chinese_sans_before_any_other_fallback():
    before, after = _fonts("consult")
    assert after["body"][0] == before["body"][0] == "Segoe UI" and "Noto Sans SC" in after["body"][:3]
    assert not set(after["display"]) & set(style.SERIF_FACES)
