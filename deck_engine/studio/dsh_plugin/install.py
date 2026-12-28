"""Additive, reversible DeepSeek Harness registration.

Picks the MCP client overlay (cordis.patch.yml) because 0.2.2-rc.5 ships
`dsh-mcp-client` and documents multiple instances in the profile overlay.
A skill is copied to <home>/skills/deck-engine/. Uninstall removes only those.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PLUGIN_ID = "mcp-deck-engine"
SERVER_NAME = "deck-engine"
BEGIN = "# deck-engine mcp-deck-engine begin"
END = "# deck-engine mcp-deck-engine end"
SKILL_MARK = ".deck-engine"
HERE = Path(__file__).resolve().parent
SKILL_SRC = HERE / "skills" / "deck-engine" / "SKILL.md"


def dsh_home(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home)
    raw = (os.environ.get("DSH_HOME") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".dsh"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def python_cmd() -> str:
    return str(Path(sys.executable))


def _fragment(py: str, root: Path) -> str:
    py_q = json.dumps(py)
    root_q = json.dumps(str(root))
    return (
        f"{BEGIN}\n"
        f"- id: {PLUGIN_ID}\n"
        f"  name: \"@deepseek-ai/dsh-mcp-client\"\n"
        f"  config:\n"
        f"    transport: stdio\n"
        f"    serverName: {SERVER_NAME}\n"
        f"    command: {py_q}\n"
        f"    args:\n"
        f"      - -m\n"
        f"      - deck_engine.studio.dsh_plugin.mcp\n"
        f"    cwd: {root_q}\n"
        f"    env:\n"
        f"      PYTHONPATH: {root_q}\n"
        f"    failOnStartupError: false\n"
        f"{END}\n"
    )


def _strip_block(text: str) -> str:
    if BEGIN not in text:
        return text
    start = text.find(BEGIN)
    end = text.find(END, start)
    if end < 0:
        return text
    end += len(END)
    while end < len(text) and text[end] in "\r\n":
        end += 1
    return text[:start] + text[end:]


def patch_overlay(text: str, py: str, root: Path) -> str:
    body = _strip_block(text or "")
    if body and not body.endswith("\n"):
        body += "\n"
    if body and not body.endswith("\n\n"):
        body += "\n"
    return body + _fragment(py, root)


def install(home: Path | None = None, profile: str = "desktop",
            py: str | None = None, root: Path | None = None) -> dict:
    """Write the MCP overlay and the skill. Existing overlay entries stay."""
    h = dsh_home(home)
    prof = h / "profiles" / profile
    prof.mkdir(parents=True, exist_ok=True)
    overlay = prof / "cordis.patch.yml"
    try:
        old = overlay.read_text(encoding="utf-8")
    except OSError:
        old = (
            "# Your patch layer for this dsh profile, applied after every bundle layer:\n"
            "# a top-level YAML array of loader patch entries.\n"
        )
    py = py or python_cmd()
    root = Path(root) if root else repo_root()
    overlay.write_text(patch_overlay(old, py, root), encoding="utf-8", newline="\n")
    skill_dir = h / "skills" / "deck-engine"
    skill_dir.mkdir(parents=True, exist_ok=True)
    dest = skill_dir / "SKILL.md"
    dest.write_text(SKILL_SRC.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (skill_dir / SKILL_MARK).write_text("deck-engine\n", encoding="utf-8")
    return {"home": str(h), "overlay": str(overlay), "skill": str(dest),
            "id": PLUGIN_ID, "server": SERVER_NAME, "python": py, "root": str(root)}


def uninstall(home: Path | None = None, profile: str = "desktop") -> dict:
    """Remove only the deck-engine overlay block and the skill we installed."""
    h = dsh_home(home)
    overlay = h / "profiles" / profile / "cordis.patch.yml"
    removed = False
    if overlay.is_file():
        old = overlay.read_text(encoding="utf-8")
        new = _strip_block(old)
        if new != old:
            overlay.write_text(new, encoding="utf-8", newline="\n")
            removed = True
    skill_dir = h / "skills" / "deck-engine"
    skill_gone = False
    if (skill_dir / SKILL_MARK).is_file() or (skill_dir / "SKILL.md").is_file():
        for p in skill_dir.iterdir():
            if p.is_file():
                p.unlink()
        try:
            skill_dir.rmdir()
        except OSError:
            pass
        skill_gone = True
    return {"home": str(h), "overlay_removed": removed, "skill_removed": skill_gone}


def status(home: Path | None = None, profile: str = "desktop") -> dict:
    h = dsh_home(home)
    overlay = h / "profiles" / profile / "cordis.patch.yml"
    text = overlay.read_text(encoding="utf-8") if overlay.is_file() else ""
    skill = h / "skills" / "deck-engine" / "SKILL.md"
    return {
        "home": str(h), "installed": BEGIN in text and PLUGIN_ID in text,
        "skill": skill.is_file(), "overlay": str(overlay) if overlay.is_file() else "",
        "id": PLUGIN_ID, "server": SERVER_NAME,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Register Deck Engine with DeepSeek Harness (MCP, reversible)")
    ap.add_argument("action", choices=("install", "uninstall", "status"))
    ap.add_argument("--home", help="DSH home (default DSH_HOME or ~/.dsh)")
    ap.add_argument("--profile", default="desktop")
    a = ap.parse_args(argv)
    home = Path(a.home) if a.home else None
    if a.action == "install":
        rec = install(home, a.profile)
        print(json.dumps({k: rec[k] for k in ("home", "overlay", "skill", "id", "server", "root")}, indent=2))
        print("Restart DeepSeek Harness, then the deck-engine MCP tools are available.")
        return 0
    if a.action == "uninstall":
        print(json.dumps(uninstall(home, a.profile), indent=2))
        return 0
    print(json.dumps(status(home, a.profile), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
