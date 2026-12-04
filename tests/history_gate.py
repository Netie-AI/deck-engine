"""History gate: no commit reachable from the checked refs may touch a private path.

Private working files, official templates and marks once sat under the paths below.
They were cut out of this repository's history on 2026-12-03 (the paths are also in
.gitignore). A clone made before that date still holds them, so pushing any branch from
it would publish them again. This gate fails on such a branch; tests/pre-push is the
same check as a local hook that stops the push before it leaves the machine.

Usage:
  python tests/history_gate.py            check HEAD and its full history
  python tests/history_gate.py --all      check every ref in the clone
  python tests/history_gate.py REF ...    check the given refs
Exit 1 lists each offending ref with the first commit and path it hits.
A shallow clone fails too: it cannot see the history it is asked to check.
"""
import subprocess
import sys

PRIVATE = [
    "assets/Probation",
    "assets/huawei-refs",
    "assets/project-review-refs",
    "assets/launcher",
    "assets/project-review-deck.html",
    "assets/qualification-deck.html",
    "assets/tech-share-deck.html",
    "assets/training-deck.html",
    "assets/work-report-deck.html",
    "assets/photos/huawei-snow-paraglider.jpg",
]
# Main's history once held a note at this path; it has since been removed. The
# exemption keeps that history passing. It does not stop the note being added back.
ALLOWED = ["assets/huawei-refs/README.md"]
PATHSPEC = PRIVATE + [":(exclude)" + p for p in ALLOWED]


def git(*args):
    out = subprocess.run(["git", "-c", "core.quotepath=off", *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode:
        raise SystemExit("history gate: git %s failed: %s" % (" ".join(args), out.stderr.strip()))
    return out.stdout


def first_hit(ref):
    """(commit, private entry) of the newest commit in ref's history that touches one.

    Reports the entry from PRIVATE, never the file name under it: CI logs are public,
    and the names themselves were part of what was removed.
    """
    commit = git("rev-list", "--full-history", "-n1", ref, "--", *PATHSPEC).strip()
    if not commit:
        return None
    paths = [p for p in git("show", "--format=", "--name-only", commit, "--", *PATHSPEC).split("\n") if p]
    entry = next((e for e in PRIVATE for p in paths if p == e or p.startswith(e + "/")), "?")
    return commit, entry


def main(argv):
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        print("history gate: shallow clone; fetch the full history (fetch-depth: 0)")
        return 1
    if argv == ["--all"]:
        refs = git("for-each-ref", "--format=%(refname)").split()
    else:
        refs = argv or ["HEAD"]
    bad = []
    for ref in refs:
        hit = first_hit(ref)
        if hit:
            bad.append((ref, hit[0][:10], hit[1]))
    if not bad:
        print("history gate: %d ref(s) clean" % len(refs))
        return 0
    print("history gate: %d of %d ref(s) reach a private path" % (len(bad), len(refs)))
    for ref, commit, path in bad:
        print("  %s  commit %s  %s" % (ref, commit, path))
    print("A clone made before 2026-12-03 holds the old history. Re-clone, or rebase only")
    print("your own commits onto the new origin/main, and push nothing from the old one.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
