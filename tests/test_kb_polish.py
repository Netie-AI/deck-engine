"""Good old pages drawn again: only a clean, good-looking slide without names is kept, and the harness then offers it first."""
import json
import sqlite3

import pytest
from PIL import Image

from deck_engine.studio import kb_fill as K, kb_polish as P


@pytest.fixture
def kb(tmp_path):
    b = tmp_path / "kb"
    b.mkdir()
    c = sqlite3.connect(b / "cards.sqlite")
    c.execute("create table cards(id text primary key, level text, file text, kb_set text, kind text, what text, what_en text, nature text, intent text, use_for text, improve text, quality int)")
    for i, (level, kind, q) in enumerate((("page", "diagram", 4), ("page", "screenshot", 5), ("asset", "photo", 5), ("asset", "chart", 4), ("page", "table", 2))):
        Image.new("RGB", (640, 360), "white").save(b / f"{i}.jpg")
        c.execute("insert into cards values(?,?,?,?,?,?,?,?,?,?,?,?)", (f"local/demo/{i}", level, f"{i}.jpg", "demo", kind, "", "layers", "", "", "", "", q))
    c.commit()
    return b


def answer(name=""):
    sl = json.loads(json.dumps(K.patterns()[2]["native"]))
    sl["title"] = f"{name} Fictional title ==32%=="
    return json.dumps({"slide": sl, "moment": "architecture", "doc_types": ["proposal"], "when": "layers", "relation": "layers", "pattern": "bands", "keywords": "stack layers",
                       "needs": [{"name": "layers", "type": "list", "from": "ask the person"}]})


def shim(monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "shim")
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", "http://127.0.0.1:4310/v1")


def test_sources_are_good_structures_only(kb):
    assert {r["ref"] for r in P.sources(kb)} == {"demo/0", "demo/3"}


def test_names_are_sent_back_and_the_clean_page_is_offered_first(kb, tmp_path, monkeypatch):
    shim(monkeypatch)
    (tmp_path / "mask.txt").write_text("Acme Bank\n", "utf-8")
    seen = []
    monkeypatch.setattr(P.provider, "see", lambda text, pics, max_tokens=0: (seen.append(text), (answer("Acme Bank" if len(seen) == 1 else ""), {}))[1])
    monkeypatch.setattr(K, "render_one", lambda *a, **k: {"png": (kb / "0.jpg").read_bytes(), "fails": []})
    monkeypatch.setattr(K, "look_at", lambda *a: {"score": 4.0, "defects": []})
    got = P.run(kb, tmp_path / "state", K.Masker(str(tmp_path / "mask.txt")), workers=1, limit=1, log=lambda *a: None)
    assert got["done"] == 1 and len(seen) == 2 and "Acme Bank" in seen[1].split("names that must not appear")[1]
    page = K.polished(tmp_path / "state")
    assert len(page) == 1 and page[0]["ref"] == "kb+/demo/0" and K.lane(page[0]) == 0 and page[0]["moment"] == "architecture"
    assert P.run(kb, tmp_path / "state", K.Masker(None), workers=1, limit=1, log=lambda *a: None)["todo"] == 1      # the next one, not the same again


def test_a_page_that_looks_poor_is_kept_out(kb, tmp_path, monkeypatch):
    shim(monkeypatch)
    monkeypatch.setattr(P.provider, "see", lambda *a, **k: (answer(), {}))
    monkeypatch.setattr(K, "render_one", lambda *a, **k: {"png": (kb / "0.jpg").read_bytes(), "fails": []})
    monkeypatch.setattr(K, "look_at", lambda *a: {"score": 3.0, "defects": ["faint text"]})
    assert P.run(kb, tmp_path / "state", K.Masker(None), workers=1, limit=1, rounds=1, log=lambda *a: None)["weak"] == 1
    assert K.polished(tmp_path / "state") == []


def test_company_pages_do_not_go_to_an_unknown_address(kb, tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "shim")
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", "https://api.example.com/v1")
    with pytest.raises(SystemExit):
        P.run(kb, tmp_path / "state", K.Masker(None))


def test_pages_may_not_converge_on_one_frame():
    kp, tb, ca = {"type": "kpis", "items": []}, {"type": "table"}, {"type": "callout"}
    same = {"title": "a", "message": "m", "blocks": [kp, tb, ca]}
    assert len(P.frame(same)) == 3 and any("same frame" in x for x in P.problems(same, K.Masker(None), 0))
    drawn = P.Drawn()
    for _ in range(3):
        drawn.add(same)
    other = {"title": "b", "blocks": [tb, ca]}
    assert P.signature(other) == P.signature(same) and any("3 times already" in x for x in P.problems(other, K.Masker(None), 0, drawn))
    assert "table" not in drawn.rare("x").split(", ")


def test_export_leaves_names_and_old_ids_behind(tmp_path):
    d = P.db(tmp_path / "state")
    for ref, word in (("huawei-kb/f1/p001", "Neutral"), ("huawei-kb/f2/p002", "Acme Bank")):
        d.execute(f"INSERT INTO polished VALUES({','.join('?' * len(P.COLS))})", [{"ref": ref, "status": "done", "slide": json.dumps({"title": word}), "moment": "cover", "source": "huawei-kb"}.get(c) for c in P.COLS])
    d.commit()
    (tmp_path / "mask.txt").write_text("Acme Bank\n", "utf-8")
    assert P.export(tmp_path / "state", tmp_path / "seed", K.Masker(str(tmp_path / "mask.txt"))) == {"pages": 1, "left out": 1}
    raw = (tmp_path / "seed" / "templates.sqlite").read_bytes()
    assert b"Acme" not in raw and b"huawei-kb" not in raw
