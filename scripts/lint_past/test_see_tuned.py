"""Past mistake: same_see tests passed on the author's slides and failed on new ones (PR 145)."""
from deck_engine.studio import same_see


def test_column_fixture():
    got = same_see.charts_of("column.png")
    assert got


def test_cards_fixture():
    got = same_see.page("cards.png")
    assert got
