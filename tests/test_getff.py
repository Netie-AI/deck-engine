"""ffmpeg is fetched once, from any mirror, and only when it is exactly the pinned file (media_engine/getff.py)."""
import hashlib
import io
import os
import zipfile

import pytest

from media_engine import film, getff


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("imageio_ffmpeg/binaries/ffmpeg-test", "#!/bin/sh\necho ffmpeg version test\n")
    blob = b.getvalue()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.delenv("DECK_STUDIO_KB_PACK_URL", raising=False)
    monkeypatch.setattr(getff, "_what", lambda: ("a/b/ff.whl", len(blob), hashlib.sha256(blob).hexdigest()))
    monkeypatch.setattr(getff.Path, "home", staticmethod(lambda: tmp_path / "nobody"))
    return blob, tmp_path


unix = pytest.mark.skipif(os.name == "nt", reason="the stand-in tool is a shell script; try_exe.py fetches the real one on Windows")


@unix
def test_the_next_mirror_is_asked_and_a_wrong_file_is_thrown_away(box, monkeypatch):
    blob, store = box
    asked = []

    def read(src, size, tell):
        asked.append(src)
        if len(asked) == 1:
            raise OSError("offline")
        tell(size)
        return blob[:-1] + b"x" if len(asked) == 2 else blob
    monkeypatch.setattr(getff, "_read", read)
    seen = []
    p = getff.fetch(lambda got, of: seen.append((got, of)))
    assert p == store / "tools" / "ffmpeg" and p.is_file() and len(asked) == 3 and seen[-1] == (len(blob), len(blob))
    assert getff.STATE["state"] == "here" and getff.fetch() == p and len(asked) == 3          # once is enough


def test_without_any_source_it_says_why_and_leaves_nothing(box, monkeypatch):
    monkeypatch.setattr(getff, "_read", lambda *a: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(getff.GetError, match="files.pythonhosted.org"):
        getff.fetch()
    assert getff.path() is None and getff.STATE["state"] == "failed"


def test_a_file_from_a_colleague_comes_first(box, monkeypatch, tmp_path):
    d = tmp_path / "nobody" / "Downloads"
    d.mkdir(parents=True)
    (d / "ff.whl").write_bytes(b"x")
    monkeypatch.setenv("DECK_STUDIO_KB_PACK_URL", "http://10.1.2.3/kb")
    src = getff._sources("a/b/ff.whl")
    assert src[0] == d / "ff.whl" and src[1] == "http://10.1.2.3/kb/tools/ff.whl" and src[2].startswith("https://repo.huaweicloud.com/")


def test_nothing_is_fetched_when_there_is_one(monkeypatch):
    monkeypatch.setattr(film, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    assert getff.job(None) is None
