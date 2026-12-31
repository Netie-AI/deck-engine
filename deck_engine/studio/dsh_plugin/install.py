"""Additive, reversible DeepSeek Harness registration.

Picks the MCP client overlay (cordis.patch.yml). DSH 0.2.2-rc.5 applies
user overlays as Cordis patches: a new plugin id must use the insert form
(plain `- id:` is an override of an existing entry and is skipped).

dsh-mcp-client Config (stdio): transport, serverName, command, args, env, cwd,
failOnStartupError, plus optional timeouts/reconnect.

dsh-skill-filesystem reads, in rank order: <project>/.dsh/skills,
<project>/.agents/skills, customSkillDirs, <dshHome>/skills, ~/.agents/skills.
This install writes <dshHome>/skills/deck-engine/SKILL.md (user-dsh).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PLUGIN_ID = "mcp-deck-engine"
SERVER_NAME = "deck-engine"
BEGIN = "# deck-engine mcp-deck-engine begin"
END = "# deck-engine mcp-deck-engine end"
SKILL_MARK = ".deck-engine"
HERE = Path(__file__).resolve().parent
SKILL_SRC = HERE / "skills" / "deck-engine" / "SKILL.md"
CMD_SRC = HERE / "install-dsh.cmd"
EMPTY_OVERLAY = re.compile(r"^(?:\[\]|null|~)?$", re.I)


def dsh_home(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home)
    raw = (os.environ.get("DSH_HOME") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".dsh"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def engine_root() -> Path:
    """Checkout root, or the frozen unpack dir (sys._MEIPASS)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return repo_root()


def python_cmd() -> str:
    return str(Path(sys.executable))


def mcp_args() -> list[str]:
    if getattr(sys, "frozen", False):
        return ["--dsh-mcp"]
    return ["-m", "deck_engine.studio.dsh_plugin.mcp"]


def _venv_python(base: Path) -> Path | None:
    for p in (base / ".venv" / "Scripts" / "python.exe", base / ".venv" / "bin" / "python"):
        if p.is_file():
            return p
    return None


PROBE = (
    "import pypdfium2, pptx, fastapi; "
    "from deck_engine.studio.work import desk; "
    "from deck_engine.studio.dsh_plugin import mcp; "
    "mcp.handle({'jsonrpc':'2.0','id':1,'method':'initialize','params':{}})"
)


def usable_python(root: Path) -> Path:
    """A Python that can run deck_build (pypdfium2, python-pptx, fastapi). Worktree prefers ../deck-engine/.venv."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    named = (os.environ.get("DECK_ENGINE_PYTHON") or "").strip()
    cands: list[Path] = []
    if named:
        cands.append(Path(named))
    for base in (root, root.parent / "deck-engine"):
        v = _venv_python(base)
        if v is not None:
            cands.append(v)
    cands.append(Path(sys.executable))
    seen: set[str] = set()
    errors = []
    for py in cands:
        key = str(py.resolve()) if py.exists() else str(py)
        if key in seen:
            continue
        seen.add(key)
        try:
            probe_mcp(str(py), root)
            return py
        except RuntimeError as e:
            errors.append(str(e)[:200])
    raise RuntimeError(
        "no Python that can run deck_build (needs pypdfium2, python-pptx, fastapi); "
        "use the .venv of the main checkout or set DECK_ENGINE_PYTHON. "
        + (errors[-1] if errors else "")
    )


def probe_mcp(py: str, root: Path) -> None:
    """Fail before writing the overlay if this command cannot run deck_build."""
    if getattr(sys, "frozen", False):
        import fastapi  # noqa: F401
        import pptx  # noqa: F401
        import pypdfium2  # noqa: F401
        from deck_engine.studio.work import desk  # noqa: F401
        from . import mcp as m
        m.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        return
    env = {**os.environ}
    old = env.get("PYTHONPATH") or ""
    env["PYTHONPATH"] = str(root) + (os.pathsep + old if old else "")
    try:
        r = subprocess.run(
            [py, "-c", PROBE],
            env=env, capture_output=True, timeout=45, text=True,
        )
    except OSError as e:
        raise RuntimeError(f"{py} cannot start: {e}") from e
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "import failed")[-400:]
        raise RuntimeError(f"{py} cannot run deck_build: {err}")


def bundled() -> dict:
    """Data files the DeckStudio.exe build must ship."""
    return {"skill": SKILL_SRC.is_file(), "cmd": CMD_SRC.is_file()}


def _yaml_list(items: list[str], indent: int) -> str:
    pad = " " * indent
    return "".join(f"{pad}- {json.dumps(x)}\n" for x in items)


def _fragment(py: str, root: Path) -> str:
    py_q = json.dumps(py)
    root_q = json.dumps(str(root))
    args = _yaml_list(mcp_args(), 10)
    env_block = "" if getattr(sys, "frozen", False) else (
        f"        env:\n"
        f"          PYTHONPATH: {root_q}\n"
    )
    return (
        f"{BEGIN}\n"
        f"- insert:\n"
        f"    - id: {PLUGIN_ID}\n"
        f"      name: \"@deepseek-ai/dsh-mcp-client\"\n"
        f"      config:\n"
        f"        transport: stdio\n"
        f"        serverName: {SERVER_NAME}\n"
        f"        command: {py_q}\n"
        f"        args:\n"
        f"{args}"
        f"        cwd: {root_q}\n"
        f"{env_block}"
        f"        failOnStartupError: true\n"
        f"        startupTimeoutMs: 45000\n"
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


def _comments_only_head(text: str) -> str:
    kept = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            kept.append(ln)
            continue
        if EMPTY_OVERLAY.match(s):
            continue
        break
    head = "\n".join(kept).rstrip()
    return head + ("\n\n" if head else "")


def patch_overlay(text: str, py: str, root: Path) -> str:
    body = _strip_block(text or "")
    code = re.sub(r"(?m)^\s*#.*$", "", body)
    code = re.sub(r"\s+", " ", code).strip()
    if EMPTY_OVERLAY.match(code):
        return _comments_only_head(body) + _fragment(py, root)
    if body and not body.endswith("\n"):
        body += "\n"
    if body and not body.endswith("\n\n"):
        body += "\n"
    return body + _fragment(py, root)


def _backup(overlay: Path) -> Path | None:
    if not overlay.is_file():
        return None
    bak = overlay.with_name(overlay.name + ".bak")
    shutil.copy2(overlay, bak)
    return bak


def install(home: Path | None = None, profile: str = "desktop",
            py: str | None = None, root: Path | None = None) -> dict:
    """Write the MCP overlay and the skill. Existing overlay entries stay."""
    root = Path(root) if root else engine_root()
    if py:
        probe_mcp(py, root)
    else:
        py = str(usable_python(root))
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
    bak = _backup(overlay)
    overlay.write_text(patch_overlay(old, py, root), encoding="utf-8", newline="\n")
    skill_dir = h / "skills" / "deck-engine"
    skill_dir.mkdir(parents=True, exist_ok=True)
    dest = skill_dir / "SKILL.md"
    dest.write_text(SKILL_SRC.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (skill_dir / SKILL_MARK).write_text("deck-engine\n", encoding="utf-8")
    return {"home": str(h), "overlay": str(overlay), "skill": str(dest),
            "backup": str(bak) if bak else "",
            "id": PLUGIN_ID, "server": SERVER_NAME, "python": py, "root": str(root),
            "frozen": bool(getattr(sys, "frozen", False))}


def uninstall(home: Path | None = None, profile: str = "desktop") -> dict:
    """Remove only the deck-engine overlay block and a skill we marked."""
    h = dsh_home(home)
    overlay = h / "profiles" / profile / "cordis.patch.yml"
    removed = False
    if overlay.is_file():
        old = overlay.read_text(encoding="utf-8")
        new = _strip_block(old)
        if new != old:
            _backup(overlay)
            overlay.write_text(new, encoding="utf-8", newline="\n")
            removed = True
    skill_dir = h / "skills" / "deck-engine"
    skill_gone = False
    if (skill_dir / SKILL_MARK).is_file():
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
    marked = (h / "skills" / "deck-engine" / SKILL_MARK).is_file()
    return {
        "home": str(h), "installed": BEGIN in text and PLUGIN_ID in text,
        "skill": skill.is_file(), "marked": marked,
        "overlay": str(overlay) if overlay.is_file() else "",
        "id": PLUGIN_ID, "server": SERVER_NAME, "bundled": bundled(),
        "insert": "insert:" in text and PLUGIN_ID in text,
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
        print(json.dumps({k: rec[k] for k in ("home", "overlay", "skill", "id", "server", "root", "backup")}, indent=2))
        print("Restart DeepSeek Harness, then the deck-engine MCP tools are available.")
        return 0
    if a.action == "uninstall":
        print(json.dumps(uninstall(home, a.profile), indent=2))
        return 0
    print(json.dumps(status(home, a.profile), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
