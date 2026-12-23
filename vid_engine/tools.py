"""What the film pipeline needs from the computer it runs on, asked in one place.

ffmpeg comes from `media_engine.film.ffmpeg()` (MEDIA_FFMPEG, the PATH, or the imageio-ffmpeg package), so the whole
Media class uses one copy. Everything else (Kokoro, faster-whisper, tesseract, HyperFrames, node) is optional: the
studio starts without it, and `missing()` says in plain words what is not there and what still works.

`fetch()` is the only way a page named in a brief is read: public addresses only, every redirect checked again, and
the connection goes to the address that was checked.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

NO_FFMPEG = "ffmpeg is not on this computer, so no MP4 can be made. It is fetched by itself when this computer is online; or set MEDIA_FFMPEG to its path"


class ToolError(ValueError):
    pass


def ffmpeg() -> str | None:
    from media_engine import film
    return film.ffmpeg()


def ff() -> str:
    """The ffmpeg to put at the head of a command. A plain sentence, not a traceback, when there is none."""
    p = ffmpeg()
    if not p:
        raise ToolError(NO_FFMPEG)
    return p


def tmp(name: str) -> Path:
    """A path under this computer's temp folder (there is no /tmp on Windows)."""
    return Path(tempfile.gettempdir()) / name


def inside(base: Path, rel: str) -> Path | None:
    """`base/rel` when it is an existing file inside `base`, else None."""
    try:
        p, b = (Path(base) / str(rel)).resolve(), Path(base).resolve()
        return p if p.is_relative_to(b) and p.is_file() else None
    except (OSError, ValueError):
        return None


def probe(path: Path) -> dict:
    """The ffprobe JSON of a file. Without ffprobe (imageio-ffmpeg ships only ffmpeg) the same fields are read from
    what ffmpeg prints about the file."""
    fp = shutil.which("ffprobe")
    if not fp:
        near = Path(ff())
        cand = near.with_name("ffprobe" + near.suffix)
        fp = str(cand) if cand.is_file() else None
    if fp:
        return json.loads(subprocess.run([fp, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                                         capture_output=True, text=True, check=True).stdout)
    said = subprocess.run([ff(), "-hide_banner", "-i", str(path), "-map", "0:v:0?", "-f", "null", "-"],
                          capture_output=True, text=True, errors="replace").stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", said)
    if not m:
        raise ToolError("ffmpeg cannot read this file")
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    streams = []
    head = said.split("Output #0")[0]
    for line in head.splitlines():
        if re.search(r"Stream #\S+.*Video:", line):
            wh, fps = re.search(r"\b(\d{2,5})x(\d{2,5})\b", line), re.search(r"([\d.]+)\s*fps", line)
            n = re.findall(r"frame=\s*(\d+)", said)
            if wh:
                streams.append({"codec_type": "video", "width": int(wh[1]), "height": int(wh[2]), "duration": str(dur),
                                "r_frame_rate": f"{fps[1]}/1" if fps else "30/1", "nb_frames": n[-1] if n else None})
        elif re.search(r"Stream #\S+.*Audio:", line):
            streams.append({"codec_type": "audio"})
    return {"streams": streams, "format": {"duration": str(dur)}}


def real_video(data: bytes) -> bool:
    """An MP4, MOV or WebM by its first bytes. A playlist or a text file renamed .mp4 would make ffmpeg open other
    files or addresses, so the name alone is not believed."""
    return data[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip") or data[:4] == b"\x1a\x45\xdf\xa3"


# ---------------------------------------------------------------- a public web page, and nothing else

def _public(host: str, port: int) -> str:
    """The address to connect to. Refused when any address of the host is private, local or reserved."""
    try:
        got = {i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except OSError:
        raise ToolError(f"cannot find {host}") from None
    for a in got:
        ip = ipaddress.ip_address(a.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise ToolError(f"{host} is not a public address")
    if not got:
        raise ToolError(f"cannot find {host}")
    return sorted(got, key=lambda a: ":" in a)[0]


def fetch(url: str, limit: int = 250_000, timeout: float = 8, hops: int = 3) -> bytes:
    for _ in range(hops + 1):
        u = urllib.parse.urlsplit(url)
        try:
            port = u.port or (443 if u.scheme == "https" else 80)
        except ValueError:
            raise ToolError("not a web address") from None
        if u.scheme not in ("http", "https") or not u.hostname or u.username or port not in (80, 443):
            raise ToolError("only plain http and https pages can be read")
        ip = _public(u.hostname, port)
        sock = socket.create_connection((ip, port), timeout=timeout)
        try:
            if u.scheme == "https":
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
            c = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
            c.sock = sock
            c.request("GET", urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._") + (f"?{u.query}" if u.query else ""),
                      headers={"User-Agent": "Mozilla/5.0 (film page reader)", "Accept": "text/html"})
            r = c.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                continue
            if r.status != 200:
                raise ToolError(f"the page answered {r.status}")
            return r.read(limit)
        except (OSError, http.client.HTTPException) as e:
            raise ToolError(f"the page did not answer ({type(e).__name__})") from None
        finally:
            sock.close()
    raise ToolError("the page keeps sending the reader elsewhere")


# ---------------------------------------------------------------- what is here

def missing() -> list[dict]:
    """[{id, on, en, zh}]: each optional part, with what works without it."""
    from . import audio, render, voices
    v = voices.state()
    mp4 = bool(ffmpeg())
    return [
        {"id": "mp4", "on": mp4,
         "en": "MP4 files can be made" if mp4 else "No ffmpeg on this computer: storyboard, timeline and the moving preview work, MP4 files, uploaded clips and voice in the film do not. It is fetched with the first film (31 MB)",
         "zh": "可以导出 MP4" if mp4 else "这台电脑没有 ffmpeg：分镜、时间线和动态预览可用；导出 MP4、上传片段和配音不可用。第一次导出时会自动取来（31 MB）"},
        {"id": "voice", "on": bool(v["ready"]), "en": v["en"], "zh": v["zh"]},
        {"id": "reader", "on": bool(shutil.which("tesseract")),
         "en": "Finished films are read back letter by letter" if shutil.which("tesseract") else "No tesseract: the words in the finished film are not read back. Look at the frames yourself",
         "zh": "成片文字会回读核对" if shutil.which("tesseract") else "没有 tesseract：成片里的字不会回读核对，请自己看一遍画面"},
        {"id": "align", "on": bool((audio.cache_root() / "whisper").is_dir()),
         "en": "Captions follow the voice word by word" if (audio.cache_root() / "whisper").is_dir() else "No faster-whisper: caption times are estimated from the sound",
         "zh": "字幕逐词对齐配音" if (audio.cache_root() / "whisper").is_dir() else "没有 faster-whisper：字幕时间按声音估算"},
        {"id": "renderer", "on": True,
         "en": "Frames by HyperFrames" if render.hyperframes_bin() else "Frames by Chrome or Edge, one by one: a 20 s film takes a few minutes",
         "zh": "用 HyperFrames 出帧" if render.hyperframes_bin() else "用 Chrome 或 Edge 逐帧出图：20 秒的片子要几分钟"},
    ]
