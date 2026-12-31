"""ffmpeg, fetched once in the background after the studio has opened. Films and moving posters need it, nothing else does.

It is not inside DeckStudio.exe: 88 MB unpacked at every start for something many people never use, and it is GPL, so it
comes from its own publisher (the imageio-ffmpeg package) and is run as a separate program. The file is pinned by size and
sha256: any mirror may serve it, and a file that is not exactly that one is thrown away. It lands in <store>/tools, needs no
admin rights, and is fetched again only when it is gone. Offline: put the .whl next to DeckStudio.exe or in Downloads.
"""
from __future__ import annotations

import hashlib
import io
import os
import platform
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

# imageio-ffmpeg 0.6.0 (ffmpeg 7.1): (path at every PyPI mirror, size, sha256)
FILES = {
    ("windows", "x64"): ("2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl", 31246824,
                         "02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a"),
    ("linux", "x64"): ("a0/2d/43c8522a2038e9d0e7dbdf3a61195ecc31ca576fb1527a528c877e87d973/imageio_ffmpeg-0.6.0-py3-none-manylinux2014_x86_64.whl", 29498237,
                       "c7e46fcec401dd990405049d2e2f475e2b397779df2519b544b8aab515195282"),
}
MIRRORS = ("https://repo.huaweicloud.com/repository/pypi/packages/", "https://files.pythonhosted.org/packages/",
           "https://pypi.tuna.tsinghua.edu.cn/packages/", "https://mirrors.aliyun.com/pypi/packages/")
STATE = {"state": "", "got": 0, "of": 0, "why": ""}         # state: "" | getting | here | failed
LOCK = threading.Lock()


class GetError(RuntimeError):
    pass


def _what():
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "x64" if os.name == "nt" else "arm64"}.get(platform.machine().lower(), "")     # Windows on Arm runs x64 programs
    return FILES.get((platform.system().lower(), arch))


def home() -> Path:
    from deck_engine.studio import harness
    return harness.store() / "tools"


def path() -> Path | None:
    p = home() / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    return p if p.is_file() else None


def _sources(name: str) -> list:
    """A file somebody put on this computer first, then the company's own server, then the mirrors."""
    base = name.rsplit("/", 1)[1]
    near = [Path(sys.executable).parent / base, Path.home() / "Downloads" / base]
    own = (os.environ.get("DECK_STUDIO_KB_PACK_URL") or "").rstrip("/")
    return [*[p for p in near if p.is_file()], *([f"{own}/tools/{base}"] if own else []), *[m + name for m in MIRRORS]]


def _read(src, size: int, tell) -> bytes:
    if isinstance(src, Path):
        return src.read_bytes()
    out = io.BytesIO()
    with urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "deck-studio"}), timeout=20) as r:
        while chunk := r.read(1 << 18):
            out.write(chunk)
            if out.tell() > size:
                raise GetError("the file is larger than it should be")
            tell(out.tell())
    return out.getvalue()


def fetch(tell=lambda got, of: None) -> Path:
    """The ffmpeg of this computer, fetched when it is not there yet. Raises GetError with the reason of every source."""
    if p := path():
        STATE.update(state="here", why="")
        return p
    what = _what()
    if not what:
        STATE.update(state="failed", why="no ready-made ffmpeg for this kind of computer")
        raise GetError(STATE["why"])
    name, size, digest = what
    with LOCK:                                      # two films asked at once: one download, the second finds the file
        if p := path():
            return p
        STATE.update(state="getting", got=0, of=size, why="")

        def on(got):
            STATE["got"] = got
            tell(got, size)
        why = []
        for src in _sources(name):
            who = str(src).split("/")[2] if str(src).startswith("http") else Path(src).name
            try:
                blob = _read(src, size, on)
                if len(blob) != size or hashlib.sha256(blob).hexdigest() != digest:
                    raise GetError("not the expected file")
                with zipfile.ZipFile(io.BytesIO(blob)) as z:
                    exe = next(n for n in z.namelist() if n.startswith("imageio_ffmpeg/binaries/ffmpeg-"))
                    data = z.read(exe)
                to = home() / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
                to.parent.mkdir(parents=True, exist_ok=True)
                tmp = to.with_name(f"{to.stem}.new{to.suffix}")
                tmp.write_bytes(data)
                tmp.chmod(0o755)
                subprocess.run([str(tmp), "-version"], capture_output=True, timeout=60, check=True)      # it starts here, or it is no use
                os.replace(tmp, to)
                STATE.update(state="here", got=size)
                return to
            except (OSError, GetError, StopIteration, zipfile.BadZipFile, subprocess.SubprocessError) as e:
                why.append(f"{who}: {type(e).__name__} {str(e)[:80]}".strip())
        STATE.update(state="failed", why="; ".join(why)[:600])
        raise GetError(STATE["why"])


def job(deck) -> dict | None:
    """The download as a job of the studio, so that every page shows how far it is. None when there is nothing to do."""
    from . import film
    if film.ffmpeg() or not _what():
        return None
    with deck.LOCK:
        now = next((j for j in deck.JOBS.values() if j.get("engine") == "setup" and j["status"] == "running"), None)
        if now:
            return now
        j = {"id": deck._new_id(), "kind": "ffmpeg", "engine": "setup", "project": "", "label": "", "status": "running", "created": deck._now(), "result": None, "error": None,
             "stages": [{"key": "get", "label": "Get the film tool (ffmpeg)", "state": "running", "detail": "", "ms": None}]}
        deck.JOBS[j["id"]] = j

    def run():
        t0, s = time.time(), j["stages"][0]
        try:
            fetch(lambda got, of: s.update(detail=f"{got >> 20} of {of >> 20} MB"))
            s.update(state="done", ms=round((time.time() - t0) * 1000))
            j.update(status="done", result={"ffmpeg": True})
        except Exception as e:                      # films wait for the next try; the rest of the studio does not need it
            s.update(state="error", detail=str(e)[:300])
            j.update(status="error", error=str(e)[:300])
    threading.Thread(target=run, daemon=True, name="ffmpeg").start()
    return j
