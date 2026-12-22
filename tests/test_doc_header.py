"""Running header and memo kicker with empty meta fields (#51): no bare separators. No browser."""
import copy
import io

import pytest

from conftest import load
from deck_engine import docs, docx_out


@pytest.mark.parametrize("tpl,meta,want", [
    ("{org} | {title}", {"org": "Strategy", "title": "Margin"}, "Strategy | Margin"),
    ("{org} | {title}", {"title": "Margin"}, "Margin"),
    ("{org} | {title}", {"org": "Strategy"}, "Strategy"),
    ("{org} | {title}", {}, ""),
    ("{year} | {title}", {"year": "2025", "title": "报告", "short_title": "短"}, "2025 | 短"),
    ("{year} | {title}", {"year": "", "title": "报告"}, "报告"),
    ("{year} | {org} | {title}", {"org": "O"}, "O"),
    ("{year} | {org} | {title}", {"year": "2025", "title": "T"}, "2025 | T"),
    ("Annual {year}", {"year": "2025"}, "Annual 2025"),
])
def test_header_text_drops_empty_fields_with_their_separator(tpl, meta, want):
    assert docs.header_text(tpl, meta) == want


def _memo(**meta):
    spec = copy.deepcopy(load("doc-memo.json"))
    for k in ("org", "date"):
        spec["meta"].pop(k, None)
    spec["meta"].update(meta)
    return spec


def test_memo_html_header_and_kicker_without_org_or_date():
    html, _ = docs.build_html(_memo())
    assert 'class="memo-kick"' not in html and "&middot;" not in html
    assert 'content:"| ' not in html and 'content:" |' not in html
    html, _ = docs.build_html(_memo(date="30 November 2026"))
    assert '<div class="memo-kick">30 November 2026</div>' in html
    html, _ = docs.build_html(load("doc-memo.json"))
    assert '<div class="memo-kick">Strategy &amp; Analytics &middot; 30 November 2026</div>' in html


def test_memo_docx_without_org_has_no_bare_separators():
    from docx import Document
    spec = _memo()
    html, info = docs.build_html(spec)
    data, _ = docx_out.build(spec, info["pack"], info, {}, None)
    d = Document(io.BytesIO(data))
    texts = [p.text for p in d.paragraphs[:3]] + [p.text for s in d.sections for p in s.header.paragraphs]
    assert not any(t.strip().startswith(("|", "·")) or t.strip().endswith(("|", "·")) for t in texts), texts
