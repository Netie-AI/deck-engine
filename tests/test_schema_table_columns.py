"""A model-written table with plain header strings is a spec error, never a crash."""
from deck_engine import schema


def test_string_columns_are_a_spec_error():
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"},
            "slides": [{"layout": "table", "title": "t", "blocks": [{"type": "table", "columns": ["a", "b"], "rows": []}]}]}
    errs = schema.validate(spec)
    assert any("columns[0]" in e and "object" in e for e in errs)
