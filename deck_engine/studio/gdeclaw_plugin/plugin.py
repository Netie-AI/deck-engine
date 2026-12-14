"""Put Deck Studio inside the GDE Claw window.

Claw loads the copy under %USERPROFILE%\\.gdeclaw\\plugins\\deck-studio.
This process is Claw's Python. It does not import deck_engine. It only
starts the studio already installed on this computer, on 127.0.0.1.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8795
MARKER = "data-deck-studio-pane"
SNIPPET = '<script src="/api/deck-studio/inject.js" data-deck-studio-pane></script>\n'


def studio_url() -> str:
    return f"http://{HOST}:{PORT}/"


def repo_root_from(plugin_file: Path) -> Path:
    """Source tree root when this file still sits in the deck-engine repo."""
    return Path(plugin_file).resolve().parents[3]


def engine_root() -> Path:
    raw = (os.environ.get("DECK_ENGINE_HOME") or "").strip()
    if raw:
        return Path(raw).expanduser()
    cfg = HERE / "engine.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    root = str(data.get("root") or "").strip()
    if root:
        return Path(root)
    return Path(r"D:\Projects\deck-engine")


def port_open() -> bool:
    sock = socket.socket()
    sock.settimeout(0.4)
    try:
        sock.connect((HOST, PORT))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def ensure_studio() -> dict:
    """Start the local studio if nothing is listening. Never leaves this PC."""
    url = studio_url()
    if port_open():
        return {"up": True, "started": False, "url": url}
    root = engine_root()
    py = root / ".venv" / "Scripts" / "python.exe"
    if py.name.lower() != "python.exe" or not py.is_file():
        return {"up": False, "started": False, "url": url,
                "error": "Deck Studio is not installed next to its .venv"}
    subprocess.Popen(
        [str(py), "-m", "deck_engine", "studio", "--port", str(PORT)],
        cwd=str(root),
        close_fds=True,
    )
    return {"up": False, "started": True, "url": url}


def console_index_paths() -> list[Path]:
    found: list[Path] = []
    try:
        import gdeclaw
        pkg = Path(gdeclaw.__file__).resolve().parent / "console" / "index.html"
        if pkg.is_file():
            found.append(pkg)
    except Exception:
        pass
    roots = []
    custom = (os.environ.get("GDECLAW_INSTALL_DIR") or "").strip()
    if custom:
        roots.append(Path(custom))
    roots.append(Path(r"D:\Program Files\GDEClaw"))
    for root in roots:
        for rel in ("Lib/site-packages/gdeclaw/console/index.html",
                    "resources/console/index.html"):
            path = root / rel
            if path.is_file() and path not in found:
                found.append(path)
    return found


def patch_index(path: Path) -> bool:
    """Insert the pane script once. Returns True when the file changed."""
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return False
    if "</body>" not in text:
        return False
    path.write_text(text.replace("</body>", SNIPPET + "</body>", 1), encoding="utf-8")
    return True


def hook_console() -> list[str]:
    done = []
    for path in console_index_paths():
        try:
            if patch_index(path):
                done.append(str(path))
        except OSError:
            continue
    return done


class DeckStudioPlugin:
    def register(self, api) -> None:
        from fastapi import APIRouter
        from fastapi.responses import FileResponse

        router = APIRouter()

        @router.get("/inject.js")
        def inject_js():
            return FileResponse(
                HERE / "inject.js",
                media_type="application/javascript",
                headers={"Cache-Control": "no-store"},
            )

        @router.get("/status")
        def status():
            return {"up": port_open(), "url": studio_url()}

        @router.post("/ensure")
        def ensure():
            return ensure_studio()

        api.register_http_router(router, prefix="/deck-studio")
        hook_console()
        threading.Thread(target=ensure_studio, daemon=True).start()


plugin = DeckStudioPlugin()


def install(home: Path | None = None) -> Path:
    """Copy this plugin into the Claw home. Writes engine.json with the repo root."""
    root = repo_root_from(HERE / "plugin.py")
    dest = (home or Path.home() / ".gdeclaw") / "plugins" / "deck-studio"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / ".gdeclaw-plugin").mkdir(exist_ok=True)
    shutil.copy2(HERE / "plugin.py", dest / "plugin.py")
    shutil.copy2(HERE / "inject.js", dest / "inject.js")
    shutil.copy2(HERE / ".gdeclaw-plugin" / "plugin.json", dest / ".gdeclaw-plugin" / "plugin.json")
    skill = dest / "skills" / "deck-studio"
    skill.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "skills" / "deck-studio" / "SKILL.md", skill / "SKILL.md")
    (dest / "engine.json").write_text(
        json.dumps({"root": str(root)}, indent=2),
        encoding="utf-8",
    )
    hook_console()
    return dest
