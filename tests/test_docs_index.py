"""docs/README.md is the one place that lists every document: a new file that nobody can find, or a dead link, fails here."""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
TEXT = (DOCS / "README.md").read_text("utf-8")


def test_every_document_is_listed_and_every_link_is_there():
    links = set(re.findall(r"\]\(([^)#]+)\)", TEXT))
    assert not [x for x in links if not (DOCS / x).exists()]
    assert not [f.name for f in DOCS.glob("*.md") if f.name != "README.md" and f.name not in links]


def test_the_paths_it_names_are_there():
    root = DOCS.parent
    for p in re.findall(r"`((?:deck_engine|media_engine|packaging|doc_studio|app_studio)/[\w./-]+)`", TEXT):
        assert (root / p).exists(), p
