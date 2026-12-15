"""kb_cards: batches, saves cards and picture labels, retries errors, Opus check rewrites weak cards."""
import json
import os
import sqlite3
import stat
import sys
from pathlib import Path

from deck_engine.studio import kb_cards

FAKE = r'''#!/usr/bin/env python3
import json, re, sys, os
p = sys.argv[sys.argv.index("-p") + 1]
model = sys.argv[sys.argv.index("--model") + 1]
ids = re.findall(r"- id (\S+):", p)
if os.environ.get("FAKE_FAIL") == "1":
    print(json.dumps({"is_error": True, "result": "rate limited"})); sys.exit(0)
if p.startswith("Check"):
    out = [{"id": i, "score": 2 if i.endswith("a1") else 5, "note": "n",
            "card": {"what": "修正", "what_en": "fixed by " + model, "kind": "diagram", "quality": 4} if i.endswith("a1") else None} for i in ids]
else:
    out = [{"id": i, "pillar": "Huawei", "kind": "photo", "what": "机柜", "what_en": "server rack row", "nature": "product render",
            "intent": "show the cluster", "use_for": ["cover"], "how_to_use": "full bleed", "pairs_with": ["kpi page"],
            "improve": "crop tighter", "keywords": ["rack", "atlas"], "has_text": False, "quality": 4} for i in ids if i != "skip"]
print(json.dumps({"is_error": False, "result": "```json\n" + json.dumps(out) + "\n```"}))
'''


def bundle(tmp: Path) -> Path:
    k = sqlite3.connect(tmp / "kb.sqlite")
    k.execute("create table assets(id text primary key, file text, kind text, w int, h int, bytes int, palette text, reusable int)")
    k.execute("create table pages(ref text primary key, kb_set text, page_jpg text, archetype text)")
    k.executemany("insert into assets values(?,?,?,?,?,0,'',?)", [
        ("a1", "a1.png", "photo", 800, 600, 1), ("a2", "a2.png", "photo", 800, 600, 1),
        ("ic", "ic.png", "icon", 800, 600, 1), ("tiny", "t.png", "photo", 60, 60, 1), ("skip", "s.png", "photo", 500, 500, 1)])
    k.executemany("insert into pages values(?,?,?,?)", [("local/huawei-kb/x/p001", "huawei-kb", "huawei-kb/x/p001.page.jpg", "text-page")])
    k.commit()
    return tmp


def fake_cli(tmp: Path, monkeypatch):
    b = tmp / "bin"
    b.mkdir()
    f = b / "claude"
    f.write_text(FAKE)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{b}{os.pathsep}{os.environ['PATH']}")


def test_run_check_find(tmp_path, monkeypatch):
    fake_cli(tmp_path, monkeypatch)
    b = bundle(tmp_path)
    kb_cards.run(b, "both", "sonnet", 2, 2, 0)
    s = kb_cards.status_of(kb_cards.db(b))
    assert s["assets"] == 2 and s["pages"] == 1          # icon and tiny picture skipped
    assert s["errors"] == 1                               # "skip" missing from the reply: kept for a retry
    lab = sqlite3.connect(b / "labels.sqlite").execute("select what_en, model from asset_labels where id='a1'").fetchone()
    assert lab == ("server rack row", "claude-sonnet")    # kb_caption find still sees picture cards
    kb_cards.run(b, "both", "sonnet", 2, 2, 0)            # second run only retries the error
    assert kb_cards.status_of(kb_cards.db(b))["errors"] == 1
    kb_cards.check(b, "opus", 1.0)
    s = kb_cards.status_of(kb_cards.db(b))
    assert s["checked"] == 3 and s["redone"] == 1
    row = kb_cards.db(b).execute("select what_en, model, check_score from cards where id='a1'").fetchone()
    assert row == ("fixed by opus", "opus", 2)            # weak card rewritten by the checker
    hits = kb_cards.find(b, "rack")
    assert hits and hits[0]["id"] in ("a2", "local/huawei-kb/x/p001")


def test_cli_error_is_recorded_not_fatal(tmp_path, monkeypatch):
    fake_cli(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_FAIL", "1")
    b = bundle(tmp_path)
    kb_cards.run(b, "asset", "sonnet", 10, 1, 0)
    err = kb_cards.db(b).execute("select error from cards where id='a1'").fetchone()[0]
    assert "rate limited" in err
