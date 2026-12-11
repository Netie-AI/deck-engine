"""Put Deck Studio inside the GDE Claw window.

Claw loads the copy under %USERPROFILE%\\.gdeclaw\\plugins\\deck-studio.
This process is Claw's Python. It does not import deck_engine. It only
starts the studio already installed on this computer, on 127.0.0.1.
"""
from __future__ import annotations

import json
import os
import re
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


def _engine_cfg() -> dict:
    try:
        return json.loads((HERE / "engine.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def engine_exe() -> Path | None:
    """NetieDeck.exe, for colleagues who have the program and no source checkout."""
    raw = (os.environ.get("NETIEDECK_EXE") or str(_engine_cfg().get("exe") or "")).strip()
    return Path(raw) if raw else None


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
    exe = engine_exe()
    if not py.is_file() and exe and exe.name.lower() == "netiedeck.exe" and exe.is_file():
        subprocess.Popen([str(exe), "--port", str(PORT), "--no-browser"], cwd=str(exe.parent), close_fds=True)
        return {"up": False, "started": True, "url": url, "via": "NetieDeck.exe"}
    if py.name.lower() != "python.exe" or not py.is_file():
        return {"up": False, "started": False, "url": url,
                "error": "Deck Studio is not installed: no deck-engine .venv and no NetieDeck.exe"}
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


SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def _write_kb(url: str, key: str, env_file: Path | None = None) -> Path:
    """The studio's KB link (DECK_STUDIO_KB_URL / _TOKEN) in ~/.deck-studio/.env. The key is never printed."""
    if not url.startswith(("https://", "http://")):
        raise ValueError("KB address must start with https://")
    env_file = env_file or Path.home() / ".deck-studio" / ".env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    keep = []
    if env_file.is_file():
        keep = [ln for ln in env_file.read_text(encoding="utf-8").splitlines()
                if not ln.startswith(("DECK_STUDIO_KB_URL=", "DECK_STUDIO_KB_TOKEN="))]
    keep += [f"DECK_STUDIO_KB_URL={url.rstrip('/')}", f"DECK_STUDIO_KB_TOKEN={key}"]
    env_file.write_text("\n".join(keep) + "\n", encoding="utf-8")
    try:
        os.chmod(env_file, 0o600)
    except OSError:
        pass
    return env_file


def install(home: Path | None = None, pack: Path | None = None, exe: Path | None = None,
            kb_url: str = "", kb_key: str = "", env_file: Path | None = None) -> Path:
    """Copy this plugin into the Claw home and, from an unzipped NetieClawPack (its claw/ folder), every skill
    and style. Writes engine.json (repo root or NetieDeck.exe) and, when given, the KB link for the studio."""
    root = repo_root_from(HERE / "plugin.py")
    dest = (home or Path.home() / ".gdeclaw") / "plugins" / "deck-studio"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / ".gdeclaw-plugin").mkdir(exist_ok=True)
    shutil.copy2(HERE / "plugin.py", dest / "plugin.py")
    shutil.copy2(HERE / "inject.js", dest / "inject.js")
    skill = dest / "skills" / "deck-studio"
    skill.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "skills" / "deck-studio" / "SKILL.md", skill / "SKILL.md")
    names = ["deck-studio"]
    if pack:
        for src in sorted((Path(pack) / "skills").glob("*/SKILL.md")):
            name = src.parent.name
            if not SKILL_NAME.match(name) or name in names:
                continue
            out = dest / "skills" / name
            if out.exists():
                shutil.rmtree(out)
            shutil.copytree(src.parent, out)
            names.append(name)
        styles = Path(pack) / "styles"
        if styles.is_dir():
            if (dest / "styles").exists():
                shutil.rmtree(dest / "styles")
            shutil.copytree(styles, dest / "styles")
    manifest = json.loads((HERE / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))
    manifest.setdefault("meta", {})["skills"] = names
    (dest / ".gdeclaw-plugin" / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    cfg = {"root": str(root)}
    if exe:
        cfg["exe"] = str(exe)
    (dest / "engine.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    if kb_url and kb_key:
        _write_kb(kb_url, kb_key, env_file)
    hook_console()
    return dest


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Install Deck Studio, the team skills and styles into GDE Claw")
    ap.add_argument("--pack", help="the claw folder of an unzipped NetieClawPack.zip")
    ap.add_argument("--exe", help="NetieDeck.exe, when there is no deck-engine checkout")
    ap.add_argument("--kb-url", default="", help="https://kb.netie.ai")
    ap.add_argument("--kb-key", default="", help="kbk_... from the kb.netie.ai account page")
    a = ap.parse_args(argv)
    dest = install(pack=Path(a.pack) if a.pack else None, exe=Path(a.exe) if a.exe else None,
                   kb_url=a.kb_url, kb_key=a.kb_key)
    skills = json.loads((dest / ".gdeclaw-plugin" / "plugin.json").read_text(encoding="utf-8"))["meta"]["skills"]
    print(f"installed to {dest}")
    print(f"skills: {', '.join(skills)}")
    print(f"Huawei-KB link: {'set' if a.kb_url and a.kb_key else 'not set'}")
    print("Restart GDE Claw, then press Deck in its window.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
