"""Invented owner-walkthrough papers: a public repo must not ship a real company file."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "examples" / "walkthrough"


def test_walkthrough_pack_is_invented_and_complete():
    exp = json.loads((PACK / "expected.json").read_text("utf-8"))
    assert "虚构" in (PACK / "README.md").read_text("utf-8") or "invented" in (PACK / "README.md").read_text("utf-8").lower()
    assert exp["company"] == "蓝湾港机服务"
    assert (PACK / "蓝湾港机-流程手册.html").is_file()
    assert (PACK / "交付进度.xlsx").is_file()
    assert (PACK / "滨海示例-周报.md").is_file()
    html = (PACK / "蓝湾港机-流程手册.html").read_text("utf-8")
    assert "勘察报告" in html and "备件到货清单" in html and "吊装许可" in html
    assert not any(w in html.lower() for w in ("huawei", "华为", "jpmorgan"))
    assert all(f in json.dumps(exp["deck"]) for f in ("1,001", "696", "47", "25.4"))


def test_the_sample_deck_has_no_leftover_marks_or_empty_blocks():
    from deck_engine.critic import empty_block, leftover_mark, _strings
    spec = json.loads((ROOT / "deck_engine/studio/work/demos/a-analysis/golden.json").read_text("utf-8"))
    for s in spec["slides"]:
        raw = " ".join(x for x in _strings(s) if isinstance(x, str))
        assert not leftover_mark(raw), (s.get("title"), leftover_mark(raw))
        for b in s.get("blocks") or []:
            assert not (isinstance(b, dict) and empty_block(b)), b.get("type")
