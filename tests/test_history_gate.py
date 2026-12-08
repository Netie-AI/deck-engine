"""The history gate and the pre-push hook must fail on a private path, and pass otherwise.

Each test builds a throwaway repository, so it needs git and nothing else. Nothing here
skips: without git the gate cannot run, and git always brings the sh that runs its hooks.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
GATE = HERE / "history_gate.py"
HOOK = HERE / "pre-push"


def _sh():
    """The sh git runs hooks with: on PATH, or Git for Windows' own (not on PATH in PowerShell)."""
    found = shutil.which("sh")
    if found:
        return found
    exec_path = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()
    for up in Path(exec_path).parents:                     # .../Git/mingw64/libexec/git-core
        for cand in (up / "bin" / "sh.exe", up / "usr" / "bin" / "sh.exe"):
            if cand.exists():
                return str(cand)
    pytest.fail("no sh found to run the pre-push hook (git runs hooks with sh)")


def _git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return subprocess.run(["git", "-C", str(repo), *args], check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def _commit(repo, path, text="x", remove=False):
    f = repo / path
    if remove:
        _git(repo, "rm", "-q", path)
    else:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        _git(repo, "add", path)
    _git(repo, "commit", "-q", "-m", ("remove " if remove else "add ") + path)
    return _git(repo, "rev-parse", "HEAD")


def _repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "README.md", "fictional")
    return repo


def _gate(repo, *args):
    return subprocess.run([sys.executable, str(GATE), *args], cwd=repo,
                          capture_output=True, text=True)


def _hook(repo, sha):
    line = "refs/heads/main %s refs/heads/main %s\n" % (sha, "0" * 40)
    return subprocess.run([_sh(), str(HOOK)], cwd=repo, input=line,
                          capture_output=True, text=True)


def test_clean_history_passes(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "assets/huawei-refs/README.md", "marks are not stored")   # the one allowed file
    _commit(repo, "assets/photos/parachute-sky.jpg", "cc0")
    r = _gate(repo, "--all")
    assert r.returncode == 0, r.stdout


def test_a_private_file_removed_later_still_fails(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "assets/Probation/minutes.docx", "private")
    _commit(repo, "assets/Probation/minutes.docx", remove=True)
    assert not (repo / "assets/Probation").exists()       # the tree is clean, the history is not
    r = _gate(repo)
    assert r.returncode == 1
    assert "assets/Probation" in r.stdout
    assert "minutes.docx" not in r.stdout     # CI logs are public: name the folder, not the file


def test_every_private_path_is_caught(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("history_gate", GATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for path in mod.PRIVATE:
        repo = _repo(tmp_path / path.replace("/", "_"))
        target = path if "." in path.rsplit("/", 1)[-1] else path + "/f.bin"
        _commit(repo, target)
        assert _gate(repo).returncode == 1, path


def test_shallow_clone_fails_loud(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "a.txt")
    shallow = tmp_path / "s"
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow)],
                   check=True, capture_output=True)
    r = _gate(shallow)
    assert r.returncode == 1 and "shallow" in r.stdout


def test_pre_push_hook_refuses_old_history_and_allows_clean(tmp_path):
    repo = _repo(tmp_path)
    clean = _git(repo, "rev-parse", "HEAD")
    assert _hook(repo, clean).returncode == 0
    _commit(repo, "assets/project-review-refs/deck.pptx", "private")
    dirty = _commit(repo, "assets/project-review-refs/deck.pptx", remove=True)
    r = _hook(repo, dirty)
    assert r.returncode == 1
    assert "private path" in r.stderr
