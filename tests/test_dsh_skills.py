"""Import DSH skills into the studio skillbook in a temp store. Not the repo."""
from pathlib import Path

from deck_engine.studio import dsh_skills, skillbook

SKILL = """---
name: fictional-brief
description: Turn a public brief into a three-slide outline.
triggers: brief, outline
---

# Pages
- Cover
- Evidence
- Ask
"""


def test_import_into_store(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    home = tmp_path / "dsh"
    extra = tmp_path / "extra" / "my-skill"
    extra.mkdir(parents=True)
    (extra / "SKILL.md").write_text(SKILL, encoding="utf-8")
    (home / "skills" / "harness-one").mkdir(parents=True)
    (home / "skills" / "harness-one" / "SKILL.md").write_text(SKILL, encoding="utf-8")
    store = tmp_path / "store"
    rec = dsh_skills.import_into(store, home=home, extra=[extra.parent])
    assert rec["n"] >= 1
    assert any(s.startswith("dsh-") for s in rec["slugs"])
    again = dsh_skills.import_into(store, home=home, extra=[extra.parent])
    assert again["n"] == 0
    got = skillbook.get(store, rec["slugs"][0])
    assert got["name"]
    assert not (Path(__file__).resolve().parents[1] / "deck_engine" / "studio" / "skillbook" / rec["slugs"][0]).exists()


def test_adapt_dsh_frontmatter(tmp_path):
    raw = "---\nname: x\ndescription: y\n---\n\nBody only.\n"
    text = dsh_skills._adapt(raw, "x")
    skillbook._validate(text)
