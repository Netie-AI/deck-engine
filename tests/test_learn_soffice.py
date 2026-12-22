"""LibreOffice runs with its own profile folder (a container user otherwise exits 77 and nothing renders)."""
import subprocess
from pathlib import Path

from deck_engine import learn


def test_soffice_gets_own_profile(tmp_path, monkeypatch):
    seen = {}

    def fake_run(args, **kw):
        seen["args"] = args
        (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(learn, "_soffice", lambda: "/usr/bin/soffice")
    monkeypatch.setattr(learn.subprocess, "run", fake_run)
    pdf = learn._libreoffice_pdf(Path("/in/x.pptx"), tmp_path)
    assert pdf == tmp_path / "x.pdf"
    env = [a for a in seen["args"] if a.startswith("-env:UserInstallation=file://")]
    assert env and str(tmp_path) in env[0]
