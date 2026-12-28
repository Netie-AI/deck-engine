#!/usr/bin/env python3
"""Stop the mistake classes agents keep repeating in this repo.

    python scripts/pstack_lint.py check              # live tree vs baseline (CI)
    python scripts/pstack_lint.py prove              # each kept rule fails on real past code
    python scripts/pstack_lint.py dump-baseline      # reprint the live sets (shrink only)

Existing cases are listed in pstack_baseline.json. A new one fails. A gone one fails
until it is dropped from the baseline (the set can only shrink).

Each finding names the file or function to use instead.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(__file__).with_name("pstack_baseline.json")
PAST = ROOT / "scripts" / "lint_past"
CJK = re.compile(r"[\u3400-\u9fff]")


def _posix(p: Path, repo: Path) -> str:
    return p.resolve().relative_to(repo.resolve()).as_posix()


def _load_looks(repo: Path) -> set[str]:
    p = repo / "deck_engine" / "studio" / "pagewise.py"
    if not p.is_file():
        return set()
    tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
    for n in tree.body:
        if not isinstance(n, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "HOW" for t in n.targets):
            continue
        if isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return set()


def _deck_packs(repo: Path) -> dict[str, Path]:
    out = {}
    root = repo / "deck_engine" / "packs"
    if not root.is_dir():
        return out
    for f in sorted(root.glob("*.json")):
        try:
            kind = json.loads(f.read_text(encoding="utf-8")).get("kind")
        except (OSError, ValueError):
            continue
        if kind == "deck":
            out[f.stem] = f
    return out


def _imported_from_front(repo: Path, mod: str) -> bool:
    """True when work/*.py or pagewise.py imports that module (not a word in JS or a prompt)."""
    files = []
    work = repo / "deck_engine" / "studio" / "work"
    if work.is_dir():
        files.extend(sorted(work.glob("*.py")))
    pw = repo / "deck_engine" / "studio" / "pagewise.py"
    if pw.is_file():
        files.append(pw)
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        except (OSError, SyntaxError):
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                names = [a.name.split(".", 1)[0] for a in n.names]
                tail = (n.module or "").split(".")[-1]
                if mod in names or tail == mod:
                    return True
            if isinstance(n, ast.Import):
                if any(a.name.split(".")[-1] == mod for a in n.names):
                    return True
    return False


def check_orphan_pack(repo: Path) -> list[str]:
    """A new deck pack must be in pagewise.HOW so the front page can use it."""
    looks = _load_looks(repo)
    hits = []
    for name, path in _deck_packs(repo).items():
        if name not in looks:
            hits.append(
                f"{_posix(path, repo)}: deck pack {name} is not in pagewise.HOW / pagewise.LOOKS. "
                f"Add it there, or the front page cannot offer it (another look only cycles LOOKS)."
            )
    return hits


def _skill_zh_only(text: str) -> bool:
    """True when the skill's questions are Chinese-majority and have no English asks block."""
    if re.search(r"(?im)^##\s*(english questions|questions \(en\)|asks \(en\))", text):
        return False
    body = text
    m = re.search(r"(?im)^##\s*(问题|questions)\s*$", text)
    if m:
        nxt = re.search(r"(?m)^##\s+", text[m.end():])
        body = text[m.end(): m.end() + (nxt.start() if nxt else len(text))]
    qs = [ln for ln in body.splitlines() if ln.strip().startswith("- ") and ("?" in ln or "？" in ln or CJK.search(ln))]
    if not qs:
        qs = [ln for ln in body.splitlines() if ln.strip().startswith("- ")]
    if not qs:
        return bool(CJK.search(text)) and not re.search(r"[A-Za-z]{8,}", text)
    cjk_n = sum(1 for ln in qs if len(CJK.findall(ln)) >= max(2, len(re.findall(r"[A-Za-z]+", ln))))
    return cjk_n >= max(1, int(0.7 * len(qs)))


def check_zh_only_skill(repo: Path) -> list[str]:
    """A new built-in skill must have English questions, or an English user gets Chinese asks."""
    hits = []
    root = repo / "deck_engine" / "studio" / "skills_builtin"
    if not root.is_dir():
        return hits
    for skill in sorted(root.glob("*/SKILL.md")):
        text = skill.read_text(encoding="utf-8")
        if _skill_zh_only(text):
            hits.append(
                f"{_posix(skill, repo)}: skill questions are Chinese only. "
                f"Add an English ## Questions (or ## English questions) block so lang=en users see English asks."
            )
    return hits


def _preview_skips_craft(tree: ast.AST, path: str) -> list[str]:
    hits = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.FunctionDef) or n.name != "preview":
            continue
        calls = [c for c in ast.walk(n) if isinstance(c, ast.Call)]
        reviews = [
            c for c in calls
            if (isinstance(c.func, ast.Attribute) and c.func.attr == "review")
            or (isinstance(c.func, ast.Name) and c.func.id == "review")
        ]
        if not reviews:
            continue
        for c in reviews:
            keys = {k.arg for k in c.keywords if k.arg}
            if "craft_doms" not in keys:
                hits.append(
                    f"{path}:{n.lineno}: preview() calls critic.review without craft_doms. "
                    f"Pass craft_doms=CC.measure_page(...) like engine.render, or the front page skips the craft critic."
                )
    return hits


def check_preview_skips_craft(repo: Path, files: list[Path] | None = None) -> list[str]:
    hits = []
    for f in files or _py_files(repo, under="deck_engine"):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        except (OSError, SyntaxError):
            continue
        try:
            rel = _posix(f, repo)
        except ValueError:
            rel = str(f)
        hits.extend(_preview_skips_craft(tree, rel))
    return hits


def _ok_true_with_fails(tree: ast.AST, path: str) -> list[str]:
    """A dict literal with ok: True (the constant) and a fails key is a success label on a failure."""
    hits = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Dict):
            continue
        keys = []
        for k in n.keys:
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                keys.append(k.value)
        if "ok" not in keys or "fails" not in keys:
            continue
        for k, v in zip(n.keys, n.values):
            if isinstance(k, ast.Constant) and k.value == "ok" and isinstance(v, ast.Constant) and v.value is True:
                hits.append(
                    f"{path}:{n.lineno}: returns ok: True together with a fails count. "
                    f"Set ok to (fails == 0) (critic.review does this) so a junk deck is not reported as success."
                )
    return hits


def check_ok_on_failure(repo: Path, files: list[Path] | None = None) -> list[str]:
    hits = []
    for f in files or _py_files(repo, under="deck_engine"):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        except (OSError, SyntaxError):
            continue
        try:
            rel = _posix(f, repo)
        except ValueError:
            rel = str(f)
        hits.extend(_ok_true_with_fails(tree, rel))
    return hits


def _py_files(repo: Path, under: str = "") -> list[Path]:
    root = repo / under if under else repo
    skip = {"/scripts/lint_past/", "/tests/lint_past/", "/.venv/", "/__pycache__/", "/build/", "/dist/"}
    out = []
    for f in root.rglob("*.py"):
        posix = f.as_posix().replace("\\", "/")
        if any(s in posix for s in skip):
            continue
        out.append(f)
    return out


def live_sets(repo: Path) -> dict:
    """The sets the baseline stores: names and paths, not full messages."""
    looks = _load_looks(repo)
    packs = [n for n in _deck_packs(repo) if n not in looks]
    skills = []
    root = repo / "deck_engine" / "studio" / "skills_builtin"
    if root.is_dir():
        for skill in sorted(root.glob("*/SKILL.md")):
            if _skill_zh_only(skill.read_text(encoding="utf-8")):
                skills.append(skill.parent.name)
    preview = sorted({m.split(":", 1)[0] for m in check_preview_skips_craft(repo)})
    return {
        "orphan-pack": sorted(packs),
        "zh-only-skill": skills,
        "preview-skips-craft": preview,
        "photos-not-front": not _imported_from_front(repo, "photos"),
        "lessons-not-front": not _imported_from_front(repo, "lessons"),
        "library-not-front": not _imported_from_front(repo, "library"),
        "variation-not-front": not _imported_from_front(repo, "variation"),
    }


def _gone(now: list, old: list) -> list:
    return [x for x in old if x not in now]


def _shrink_msg(kind: str, name: str) -> str:
    return (
        f"pstack_baseline.json {kind} {name} is gone. Drop it from the baseline. "
        f"The set can only shrink."
    )


def gate(repo: Path, baseline: dict) -> list[str]:
    now = live_sets(repo)
    bad = []
    for name in [x for x in now["orphan-pack"] if x not in (baseline.get("orphan-pack") or [])]:
        bad.append(
            f"deck_engine/packs/{name}.json: new deck pack is not in pagewise.HOW / pagewise.LOOKS. "
            f"Add it to LOOKS so the front page can use it, or do not add a pack only the CLI can reach."
        )
    for name in _gone(now["orphan-pack"], baseline.get("orphan-pack") or []):
        bad.append(_shrink_msg("orphan-pack", name))
    for name in [x for x in now["zh-only-skill"] if x not in (baseline.get("zh-only-skill") or [])]:
        bad.append(
            f"deck_engine/studio/skills_builtin/{name}/SKILL.md: new skill is Chinese-only. "
            f"Add English questions so an English request does not get Chinese asks."
        )
    for name in _gone(now["zh-only-skill"], baseline.get("zh-only-skill") or []):
        bad.append(_shrink_msg("zh-only-skill", name))
    for path in [x for x in now["preview-skips-craft"] if x not in (baseline.get("preview-skips-craft") or [])]:
        bad.append(
            f"{path}: new preview() skips craft_doms. Pass craft_doms like engine.render, "
            f"or the front-page path never runs the craft critic."
        )
    for path in _gone(now["preview-skips-craft"], baseline.get("preview-skips-craft") or []):
        bad.append(_shrink_msg("preview-skips-craft", path))
    for flag, mod, label in (
        ("photos-not-front", "photos", "photos.search"),
        ("lessons-not-front", "lessons", "lessons learning"),
        ("library-not-front", "library", "library learning"),
        ("variation-not-front", "variation", "the variation engine"),
    ):
        was = bool(baseline.get(flag, True))
        is_off = bool(now[flag])
        if was and not is_off:
            bad.append(
                f"pstack_baseline.json {flag} is now reachable from the front page. "
                f"Set it to false. The baseline can only shrink."
            )
        if (not was) and is_off:
            bad.append(
                f"{mod}: {label} was reachable from the front page and is now only CLI/old-editor. "
                f"Do not take a capability off the front page."
            )
    bad.extend(check_ok_on_failure(repo))
    return bad


def _fn_source(path: Path, name: str) -> str:
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return ast.get_source_segment(src, n) or ""
    return ""


def prove(repo: Path) -> list[str]:
    """Each kept rule must fail on real past code and pass on the real fix shape."""
    bad = []
    past = repo / "scripts" / "lint_past"

    past_ok = past / "ok_on_failure.py"
    if not past_ok.is_file():
        bad.append("prove: missing fixture scripts/lint_past/ok_on_failure.py")
    else:
        hits = check_ok_on_failure(repo, [past_ok])
        if len(hits) < 2:
            bad.append(
                "prove: rule ok-on-failure did not fail on the d0c02a9 _build_deck/_edit_deck returns. "
                "The check is blind to the past mistake."
            )
        fix_src = (
            "def _build_deck(got, pptx, dest):\n"
            "    fails = (got.get('report') or {}).get('fails', 0)\n"
            "    return {'ok': fails == 0, 'path': str(pptx), 'fails': fails}\n"
        )
        fix = ast.parse(fix_src)
        if _ok_true_with_fails(fix, "fix.py"):
            bad.append("prove: ok-on-failure flags ok: (fails == 0), which is the fix")

    engine = repo / "deck_engine" / "engine.py"
    if engine.is_file():
        hits = check_preview_skips_craft(repo, [engine])
        body = _fn_source(engine, "preview")
        still_skips = "def preview" in body and "craft_doms" not in body
        if still_skips and not hits:
            bad.append(
                "prove: rule preview-skips-craft did not fail on deck_engine/engine.py preview(). "
                "The check is blind to the past mistake."
            )
        if (not still_skips) and hits:
            bad.append("prove: preview-skips-craft flags engine.preview after it gained craft_doms")
    mini_preview = past / "preview_skip.py"
    if mini_preview.is_file():
        hits = check_preview_skips_craft(repo, [mini_preview])
        if not hits:
            bad.append("prove: preview-skips-craft did not fail on scripts/lint_past/preview_skip.py")
        fix_src = (
            "def preview(spec):\n"
            "    from deck_engine import critic\n"
            "    return critic.review(spec, [], [], spec, craft_doms={})\n"
        )
        if _preview_skips_craft(ast.parse(fix_src), "fix.py"):
            bad.append("prove: preview-skips-craft flags a preview() that passes craft_doms")

    live_orphans = [n for n in _deck_packs(repo) if n not in _load_looks(repo)]
    hit_orphans = {m.split("deck pack ", 1)[-1].split(" ", 1)[0] for m in check_orphan_pack(repo)}
    if set(live_orphans) != hit_orphans:
        bad.append(
            "prove: check_orphan_pack does not match the live packs missing from LOOKS. "
            f"live={sorted(live_orphans)} hits={sorted(hit_orphans)}"
        )
    mini_pack = past / "orphan-pack"
    if mini_pack.is_dir():
        hits = check_orphan_pack(mini_pack)
        if not any("newpack" in m for m in hits):
            bad.append("prove: orphan-pack did not fail on scripts/lint_past/orphan-pack (newpack)")

    live_skills = []
    skills_root = repo / "deck_engine" / "studio" / "skills_builtin"
    if skills_root.is_dir():
        for skill in sorted(skills_root.glob("*/SKILL.md")):
            if _skill_zh_only(skill.read_text(encoding="utf-8")):
                live_skills.append(skill.parent.name)
    hit_skills = {m.split("skills_builtin/", 1)[-1].split("/", 1)[0] for m in check_zh_only_skill(repo)}
    if set(live_skills) != hit_skills:
        bad.append(
            "prove: check_zh_only_skill does not match the live Chinese-only skills. "
            f"live={live_skills} hits={sorted(hit_skills)}"
        )
    mini_skill = past / "zh-only-skill"
    if mini_skill.is_dir():
        hits = check_zh_only_skill(mini_skill)
        if not hits:
            bad.append("prove: zh-only-skill did not fail on scripts/lint_past/zh-only-skill")

    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, default=ROOT)
    ap.add_argument("cmd", choices=("check", "prove", "dump-baseline"))
    args = ap.parse_args(argv)
    repo = args.repo.resolve()
    if args.cmd == "dump-baseline":
        print(json.dumps(live_sets(repo), indent=2))
        return 0
    if args.cmd == "prove":
        bad = prove(repo)
        print("\n".join(bad) if bad else "ok prove")
        return 1 if bad else 0
    baseline = json.loads(BASE.read_text(encoding="utf-8"))
    bad = gate(repo, baseline)
    print("\n".join(bad) if bad else f"ok {len(live_sets(repo))} sets")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
