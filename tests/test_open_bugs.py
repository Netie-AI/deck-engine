"""Guards for bugs that were still marked open after the code had already moved."""
from pathlib import Path

from deck_engine.studio.skillbook import questions

ROOT = Path(__file__).resolve().parents[1]


def test_every_builtin_skill_asks_in_english():
    root = ROOT / "deck_engine" / "studio" / "skills_builtin"
    missing = []
    for skill in sorted(root.glob("*/SKILL.md")):
        en = questions(skill.read_text(encoding="utf-8"), "en")
        if not en or any(any("\u3400" <= ch <= "\u9fff" for ch in str(q.get("q") or "")) for q in en):
            missing.append(skill.parent.name)
    assert missing == [], missing


def test_the_front_page_asks_photos_search():
    text = (ROOT / "deck_engine" / "studio" / "work" / "front.py").read_text(encoding="utf-8")
    assert "photos.search" in text


def test_studio_env_is_restored_after_each_test():
    import os
    import tests.conftest as C

    class Item:
        nodeid = "tests/test_open_bugs.py::test_studio_env_is_restored_after_each_test.fake"

    before = {n: os.environ.get(n) for n in ("DECK_STUDIO_PROVIDER", "DEEPSEEK_API_KEY")}
    C.pytest_runtest_setup(Item)
    os.environ["DECK_STUDIO_PROVIDER"] = "deepseek"
    os.environ["DEEPSEEK_API_KEY"] = "test-not-a-real-key"
    C.pytest_runtest_teardown(Item, None)
    assert os.environ.get("DECK_STUDIO_PROVIDER") == before["DECK_STUDIO_PROVIDER"]
    assert os.environ.get("DEEPSEEK_API_KEY") == before["DEEPSEEK_API_KEY"]
