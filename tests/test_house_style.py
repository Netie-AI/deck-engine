"""house_style: agenda pages are not kpi boards, and no source words reach the skill."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from deck_engine.studio import house_style as hs

SECRET = "Fictional Project Zephyr review"


def bundle(root: Path, agenda_texts: dict) -> Path:
    db = sqlite3.connect(root / "kb.sqlite")
    db.execute("create table pages(ref text, kb_set text, item text, n int, kind text, archetype text, purpose text,"
               " style text, quality int, slots int, page_jpg text, blank_jpg text, spec text, text_json text,"
               " editable_deck text, editable_slide int, layout_fp text, counts text, labels text)")
    for n, arch in ((1, "kpi-board"), (2, "chart-page")):
        slots = [{"id": "S1", "role": "title", "box": [0.05, 0.08, 0.9, 0.15], "chars": 20, "size_pt": 24, "color": "#1a1a1c"},
                 {"id": "S2", "role": "kpi", "box": [0.1, 0.3, 0.2, 0.4], "chars": 2, "size_pt": 20, "color": "#B5333B"},
                 {"id": "S3", "role": "kpi", "box": [0.3, 0.3, 0.4, 0.4], "chars": 2, "size_pt": 20, "color": "#B5333B"},
                 {"id": "S4", "role": "body", "box": [0.1, 0.5, 0.9, 0.6], "chars": 30, "size_pt": 12, "color": "#585860"}]
        (root / f"p{n}.json").write_text(json.dumps({"slots": slots}), "utf-8")
        texts = agenda_texts if n == 1 else {"S1": SECRET + " 2026", "S2": "42", "S3": "17", "S4": "Cost: down 8% on plan"}
        (root / f"p{n}.text.json").write_text(json.dumps(texts), "utf-8")
        db.execute("insert into pages(ref,item,n,archetype,style,quality,spec,text_json) values(?,?,?,?,?,?,?,?)",
                   (f"r{n}", "deck1", n, arch, "dense", 80, f"p{n}.json", f"p{n}.text.json"))
    db.commit()
    return root


class HouseStyleTests(unittest.TestCase):
    def test_numbered_agenda_is_agenda(self):
        with tempfile.TemporaryDirectory() as d:
            s = hs.mine(bundle(Path(d), {"S1": "Agenda", "S2": "01", "S3": "02", "S4": "x"}), 0)
            self.assertEqual(s["archetypes"].get("agenda"), 1)
            self.assertEqual(s["archetype_fixes"], 1)
            self.assertEqual(s["archetype_by_position"]["first"], {"agenda": 1})

    def test_real_kpis_stay_kpi(self):
        with tempfile.TemporaryDirectory() as d:
            s = hs.mine(bundle(Path(d), {"S1": "Results", "S2": "42", "S3": "17", "S4": "x"}), 0)
            self.assertEqual(s["archetypes"].get("kpi-board"), 1)
            self.assertEqual(s["archetype_fixes"], 0)

    def test_no_source_words_in_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            s = hs.mine(bundle(Path(d), {"S1": "Agenda", "S2": "01", "S3": "02", "S4": "x"}), 0)
            out = json.dumps(s) + hs.skill_md(s)
            for word in ("Zephyr", "Agenda", "Cost", "Results"):
                self.assertNotIn(word, out)
            self.assertEqual(s["title"]["pt"]["median"], 24.0)
            self.assertEqual(s["palette"][0]["color"], "#B5333B")
            self.assertTrue(out.isascii())


if __name__ == "__main__":
    unittest.main()
