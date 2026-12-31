"""The colleague kit: a page design with a mail address or a staff number stops it; the picture book, the labels and the rules are in it."""
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "packaging")]


def _templates(d: Path, text: str) -> Path:
    from deck_engine.studio import kb_polish
    (d / "polished").mkdir(parents=True)
    c = kb_polish.db(d)
    slide = {"title": text, "blocks": [{"type": "cards", "items": [{"title": "A", "text": "一"}, {"title": "B", "text": "二"}]}]}
    row = {"ref": "seed/abc/p001", "status": "done", "slide": json.dumps(slide, ensure_ascii=False), "moment": "process_flow", "doc_types": '["周报"]', "when_to_use": "讲一个流程", "needs": '["三到五步"]', "relation": "顺序", "keywords": "流程"}
    with c:
        c.execute(f"INSERT INTO polished VALUES({','.join('?' * len(kb_polish.COLS))})", [row.get(k) for k in kb_polish.COLS])
    c.close()
    Image.new("RGB", (640, 360), "white").save(d / "polished" / "seed_abc_p001.jpg")
    return d


@pytest.mark.parametrize("text,ok", [("三步完成交付", True), ("找 a.b@example.com", False), ("工号 a00123456", False)])
def test_kit(tmp_path, text, ok, capsys):
    import make_kit
    exe = tmp_path / "x.exe"
    exe.write_bytes(b"0" * 1_000_001)
    (tmp_path / "fin" / "周报").mkdir(parents=True)
    (tmp_path / "fin" / "周报" / "周报.docx").write_bytes(b"x")
    out = tmp_path / "kit.zip"
    code = make_kit.main(["--exe", str(exe), "--templates", str(_templates(tmp_path / "t", text)), "--finished", str(tmp_path / "fin"), "-o", str(out)])
    assert (code == 0) is ok and out.is_file() is ok
    if ok:
        n = set(zipfile.ZipFile(out).namelist())
        assert {"DeckStudio/DeckStudio.exe", "DeckStudio/版式图册.pdf", "DeckStudio/版式标签.xlsx", "DeckStudio/使用说明.txt", "DeckStudio/做法和规则/周报.md", "DeckStudio/示例资料（虚构）/3 周报/日报.xlsx", "DeckStudio/成品示例（虚构）/周报/周报.docx"} <= n
        assert '"designs": 1' in capsys.readouterr().out
