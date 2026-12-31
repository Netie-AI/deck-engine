"""The name the owner sees. Internal module files (packaging/netiedeck.py, netiedeck.json) stay as they are."""
from __future__ import annotations

APP = "Deck Studio"
EXE = "DeckStudio"          # DeckStudio.exe on Windows; DeckStudio on Linux
EXE_WIN = "DeckStudio.exe"
EXE_LEGACY = "NetieDeck.exe"  # still found on disk so an old install starts; never shown
KIT = "DeckStudio-Kit.zip"
KIT_DIR = "DeckStudio"
OK = "OK Deck Studio"


def exe_file(win: bool) -> str:
    return EXE_WIN if win else EXE


def is_app_exe(name: str) -> bool:
    """The Windows program, new name or the old file still on a colleague's disk."""
    n = (name or "").lower()
    return n in (EXE_WIN.lower(), EXE_LEGACY.lower())
