"""The owner and the boss see Deck Studio, never NetieDeck, on every surface they open."""
from __future__ import annotations

import re
from pathlib import Path

from deck_engine.product import APP, EXE, EXE_WIN, KIT, KIT_DIR, OK

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "deck_engine" / "studio" / "static"

# Pages, kit papers and the window title an owner reads. Comments and Python module paths are not this list.
VISIBLE = [
    STATIC / "work.html",
    STATIC / "edit.html",
    STATIC / "knowledge.html",
    STATIC / "memory.html",
    STATIC / "work.js",
    STATIC / "shell.js",
    STATIC / "guide.json",
    STATIC / "guide.js",
    ROOT / "README.md",
    ROOT / "docs" / "README.md",
    ROOT / "packaging" / "kit" / "guide-zh.txt",
    ROOT / "packaging" / "kit" / "guide-en.txt",
]


def test_the_product_name_the_owner_sees_is_deck_studio():
    assert APP == "Deck Studio" and EXE == "DeckStudio" and EXE_WIN == "DeckStudio.exe"
    assert KIT == "DeckStudio-Kit.zip" and KIT_DIR == "DeckStudio" and OK.startswith("OK ")
    html = (STATIC / "work.html").read_text("utf-8")
    assert f"<title>{APP}</title>" in html
    brand = (STATIC / "work.js").read_text("utf-8")
    assert f'h("b", {{}}, "{APP}")' in brand or f'">Deck Studio</b>' in (STATIC / "knowledge.html").read_text("utf-8")
    sh = (ROOT / "packaging" / "build.sh").read_text("utf-8")
    assert f"--name {EXE}" in sh
    tray = (ROOT / "packaging" / "tray.py").read_text("utf-8")
    assert f'MessageBoxW(None, text, "{APP}"' in tray
    boot = (ROOT / "packaging" / "netiedeck.py").read_text("utf-8")
    assert f'print(f"{OK}:' in boot or f'print(f"{OK}: ' in boot or f'print(f"{OK}:' in boot.replace(" ", "")
    assert f'print(f"{OK}:' in boot or OK in boot
    yml = (ROOT / ".github" / "workflows" / "netiedeck.yml").read_text("utf-8")
    assert f"dist/{EXE_WIN}" in yml and f"grep -q \"^{OK}\"" in yml
    for f in VISIBLE:
        text = f.read_text("utf-8")
        assert "NetieDeck" not in text, f"{f.relative_to(ROOT)} still says NetieDeck"


def test_kit_folder_and_exe_inside_it_are_deck_studio():
    src = (ROOT / "packaging" / "make_kit.py").read_text("utf-8")
    assert f'"{KIT_DIR}/{EXE_WIN}"' in src or f'f"{KIT_DIR}/{EXE_WIN}"' in src or f"{KIT_DIR}/{EXE_WIN}" in src
    assert "NetieDeck/NetieDeck.exe" not in src
