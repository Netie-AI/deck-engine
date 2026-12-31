"""Install Deck Studio into this PC's GDE Claw. No deck_engine import.

Run with GDE Claw's own Python:

    "%ProgramFiles%\\GDEClaw\\python.exe" install_claw.py

DeckStudio.exe beside this file, or in Downloads, is recorded and copied next
to the plugin. An old NetieDeck.exe is still found. A different exe name is ignored.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE_NAMES = ("deckstudio.exe", "netiedeck.exe")


def find_exe() -> Path | None:
    names = [HERE / "DeckStudio.exe", HERE / "NetieDeck.exe",
             Path.home() / "Downloads" / "DeckStudio.exe", Path.home() / "Downloads" / "NetieDeck.exe"]
    for path in names:
        if path.name.lower() in EXE_NAMES and path.is_file():
            return path
    return None


def main() -> int:
    sys.path.insert(0, str(HERE))
    import plugin

    dest = plugin.install()
    exe = find_exe()
    copied = False
    if exe is not None:
        target = dest / "DeckStudio.exe"
        if exe.resolve() != target.resolve():
            shutil.copy2(exe, target)
            copied = True
        cfg_path = dest / "engine.json"
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        cfg["exe"] = str(target)
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(json.dumps({
        "plugin": str(dest),
        "version": plugin.VERSION,
        "exe": str(dest / "DeckStudio.exe") if (dest / "DeckStudio.exe").is_file() else str(dest / "NetieDeck.exe") if (dest / "NetieDeck.exe").is_file() else "",
        "exe_copied": copied,
        "styles": list(plugin.DECK_STYLES),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
