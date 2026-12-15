"""kb_caption: pictures stay inside, labels are stored and found, bad replies never stop a run."""
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from deck_engine.studio import kb_caption as kc


def bundle(root: Path) -> Path:
    (root / "_assets").mkdir()
    db = sqlite3.connect(root / "kb.sqlite")
    db.execute("create table assets(id text primary key, file text, kind text, w int, h int, bytes int, palette text, reusable int)")
    rows = [("a1", "a1.png", "photo", 800, 600, 1, "[]", 1), ("a2", "a2.png", "photo", 400, 400, 1, "[]", 1),
            ("ic", "ic.png", "icon", 60, 60, 1, "[]", 1), ("lg", "lg.png", "photo", 500, 200, 1, "[]", 0)]
    db.executemany("insert into assets values(?,?,?,?,?,?,?,?)", rows)
    db.commit()
    for aid, f, _, w, h, *_ in rows:
        Image.new("RGB", (w, h), "navy").save(root / "_assets" / f)
    return root


def fake(url, model, image):
    if image.name == "a2.png":
        raise ValueError("no JSON in reply")
    return kc.parse_label('ok {"what": "\u673a\u623f\u673a\u67dc", "what_en": "server racks in a data hall", "kind": "device",'
                          ' "subjects": ["rack", "server"], "has_text": false, "good_for": ["cover background"]}')


class CaptionTests(unittest.TestCase):
    def test_outside_endpoint_refused(self):
        for url in ("https://api.openai.com/v1", "http://8.8.8.8:11434/v1", "https://example.com/v1"):
            self.assertFalse(kc.endpoint_allowed(url), url)
        for url in ("http://127.0.0.1:11434/v1", "http://netie-ollama:11434/v1", "http://192.168.1.5/v1",
                    "https://modelplaza.huawei.com/v1"):
            self.assertTrue(kc.endpoint_allowed(url), url)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                kc.run(bundle(Path(d)), "https://api.openai.com/v1", "m", ask_fn=fake)

    def test_run_labels_skips_icons_and_logos_and_retries_errors(self):
        with tempfile.TemporaryDirectory() as d:
            b = bundle(Path(d))
            r = kc.run(b, "http://127.0.0.1:11434/v1", "m", ask_fn=fake)
            self.assertEqual((r["labelled_now"], r["errors_now"], r["left"]), (1, 1, 1))
            hits = kc.find(b, "rack")
            self.assertEqual([h["id"] for h in hits], ["a1"])
            self.assertEqual(kc.find(b, "\u673a\u67dc")[0]["kind"], "device")
            r2 = kc.run(b, "http://127.0.0.1:11434/v1", "m", ask_fn=fake)   # a1 not sent again, a2 retried
            self.assertEqual((r2["labelled_now"], r2["errors_now"]), (0, 1))

    def test_labels_survive_kb_sqlite_rebuild(self):
        """kb_extract swaps in a new kb.sqlite; labels live in labels.sqlite and must survive it."""
        import os
        with tempfile.TemporaryDirectory() as d:
            b = bundle(Path(d))
            kc.run(b, "http://127.0.0.1:11434/v1", "m", ask_fn=fake)
            rows = sqlite3.connect(b / "kb.sqlite").execute("select * from assets").fetchall()
            new = sqlite3.connect(b / "kb.new")      # a fresh index, as kb_extract writes it
            new.execute("create table assets(id text primary key, file text, kind text, w int, h int, bytes int,"
                        " palette text, reusable int)")
            new.executemany("insert into assets values(?,?,?,?,?,?,?,?)", rows)
            new.commit()
            new.close()
            os.replace(b / "kb.new", b / "kb.sqlite")
            self.assertEqual([h["id"] for h in kc.find(b, "rack")], ["a1"])
            r = kc.run(b, "http://127.0.0.1:11434/v1", "m", ask_fn=fake)
            self.assertEqual(r["labelled_now"], 0)

    def test_parse_label_cleans_fields(self):
        lab = kc.parse_label('{"what": "x", "kind": "Spaceship", "subjects": [1,2,3,4,5,6,7]}')
        self.assertEqual(lab["kind"], "other")
        self.assertEqual(len(lab["subjects"]), 5)
        with self.assertRaises(ValueError):
            kc.parse_label("no")

    def test_plain_caption_becomes_label(self):
        lab = kc.parse_label("The image shows a row of server racks in a data center with blue cables.")
        self.assertEqual(lab["kind"], "device")
        self.assertIn("server", lab["subjects"])
        self.assertTrue(lab["what_en"].startswith("The image shows"))


if __name__ == "__main__":
    unittest.main()
