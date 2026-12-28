#!/usr/bin/env python3
"""Stop the mistake classes agents keep repeating in this repo.

    python scripts/pstack_lint.py check              # live tree vs baseline (CI)
    python scripts/pstack_lint.py prove              # each rule fails on scripts/lint_past
    python scripts/pstack_lint.py dump-baseline      # reprint the live sets (shrink only)

Existing cases are listed in pstack_baseline.json. A new one fails; a gone one must
be dropped from the baseline (the set can only shrink). Files that exist only on
other draft branches stay in the baseline and are ignored until that file appears.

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
FRONT_PY = (
    ROOT / "deck_engine" / "studio" / "work",
    ROOT / "deck_engine" / "studio" / "pagewise.py",
)
PACKS = ROOT / "deck_engine" / "packs"
SKILLS = ROOT / "deck_engine" / "studio" / "skills_builtin"
PAGEWISE = ROOT / "deck_engine" / "studio" / "pagewise.py"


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
    for f in sorted((repo / "deck_engine" / "packs").glob("*.json")):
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
    packs = _deck_packs(repo)
    hits = []
    for name, path in packs.items():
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


def _call_name(c: ast.Call) -> str:
    if isinstance(c.func, ast.Name):
        return c.func.id
    if isinstance(c.func, ast.Attribute):
        return c.func.attr
    return ""


ALT_NAMES = {"alts", "alternatives", "picks", "variants", "choices"}


def _silent_fallback(tree: ast.AST, path: str) -> list[str]:
    """arrange() result stored as own, or appended to an alternatives list, is a fixed layout sold as a model design."""
    hits = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            if not isinstance(n.value, ast.Call) or _call_name(n.value) != "arrange":
                continue
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id in ALT_NAMES | {"own"}:
                    hits.append(
                        f"{path}:{n.lineno}: arrange() is stored as {t.id}. "
                        f"That is the fixed engine layout, not a model design. Drop it from alternatives, "
                        f"or mark it fallback=True and do not offer it as a designed canvas."
                    )
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "own":
                    hits.append(
                        f"{path}:{n.lineno}: arrange() is written to ['own']. "
                        f"own is a model canvas. Keep arrange() for pages without own, never as own."
                    )
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "append":
            if n.args and isinstance(n.args[0], ast.Call) and _call_name(n.args[0]) == "arrange":
                hits.append(
                    f"{path}:{n.lineno}: arrange() is appended to a list. "
                    f"If that list is alternatives, the person is picking a fallback. "
                    f"Do not offer arrange() as a model-designed alternative (pagewise.write)."
                )
            recv = n.func.value
            if isinstance(recv, ast.Name) and recv.id in ALT_NAMES and n.args:
                arg = n.args[0]
                if isinstance(arg, ast.Call) and _call_name(arg) == "arrange":
                    hits.append(
                        f"{path}:{n.lineno}: arrange() appended to {recv.id}. "
                        f"Do not offer the fixed fallback as a designed alternative."
                    )
    return hits


def check_silent_fallback(repo: Path, files: list[Path] | None = None) -> list[str]:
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
        hits.extend(_silent_fallback(tree, rel))
    return hits


def _writes_pptx(n: ast.AST) -> bool:
    for c in ast.walk(n):
        if not isinstance(c, ast.Call):
            continue
        if isinstance(c.func, ast.Attribute) and c.func.attr in ("write_bytes", "write_text"):
            recv = c.func.value
            src = ast.dump(recv)
            if "pptx" in src or "out." in src:
                return True
            if isinstance(recv, ast.BinOp):
                return True
        if isinstance(c, ast.Call) and any(
            isinstance(a, ast.Constant) and isinstance(a.value, str) and "out.pptx" in a.value
            for a in list(c.args) + [k.value for k in c.keywords]
        ):
            return True
    text = ast.dump(n)
    return "out.pptx" in text and ("write_bytes" in text or "write_text" in text)


def _calls_keep_best(n: ast.AST) -> bool:
    for c in ast.walk(n):
        if isinstance(c, ast.Call) and _call_name(c) in {"pick", "keep_best"}:
            return True
        if isinstance(c, ast.Attribute) and c.attr in {"pick"}:
            return True
    return "keep_best" in ast.dump(n)


def _repair_worse(tree: ast.AST, path: str, src: str) -> list[str]:
    """A loop that writes out.pptx and never calls keep_best.pick keeps the last (maybe worse) round."""
    hits = []
    for n in ast.walk(tree):
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        fn_src = ast.get_source_segment(src, n) or ""
        if "out.pptx" not in fn_src:
            continue
        if not any(isinstance(x, (ast.For, ast.While)) for x in ast.walk(n)):
            continue
        if "keep_best" in fn_src:
            continue
        hits.append(
            f"{path}:{n.lineno}: {n.name}() writes out.pptx inside a loop and never calls keep_best.pick. "
            f"Keep the highest-scoring round (deck_engine.keep_best.pick); a later worse round must not be the download."
        )
    return hits


def check_repair_worse(repo: Path, files: list[Path] | None = None) -> list[str]:
    hits = []
    for f in files or _py_files(repo, under="deck_engine"):
        try:
            src = f.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(f))
        except (OSError, SyntaxError):
            continue
        try:
            rel = _posix(f, repo)
        except ValueError:
            rel = str(f)
        hits.extend(_repair_worse(tree, rel, src))
    return hits


SEE_NAMES = {"see", "page", "charts_of", "regions", "bar_groups", "native_chart", "chart_from_crop", "connectors"}


def _fixture_tuned(tree: ast.AST, path: str, src: str) -> list[str]:
    """A test of a local vision/see helper that only names the author's fixture files."""
    posix = path.replace("\\", "/")
    if "test_" not in Path(path).name:
        return []
    if not (posix.startswith("tests/") or "/lint_past/" in posix):
        return []
    if "same_see" not in src:
        return []
    tests = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    if not tests:
        return []
    pngs = set(re.findall(r"""['"]([A-Za-z0-9_.-]+\.(?:png|jpg|jpeg))['"]""", src))
    holdout = "holdout" in src or "generated" in src or "new/" in src or "synth" in src
    if pngs and not holdout and len(pngs) <= 8:
        return [
            f"{path}: tests of see/detect only name {sorted(pngs)[:6]} and have no holdout. "
            f"Add a case under tests/.../holdout/ or a generated slide the author did not tune on."
        ]
    return []


def check_fixture_tuned(repo: Path, files: list[Path] | None = None) -> list[str]:
    hits = []
    for f in files or list((repo / "tests").glob("test_*.py")):
        try:
            src = f.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(f))
        except (OSError, SyntaxError):
            continue
        try:
            rel = _posix(f, repo)
        except ValueError:
            rel = str(f)
        hits.extend(_fixture_tuned(tree, rel, src))
    return hits


def check_wiki_only_search(repo: Path, files: list[Path] | None = None) -> list[str]:
    """look_up.search (or a copy) must keep a non-Wikipedia source, or live search is wiki-only."""
    hits = []
    targets = files or [repo / "deck_engine" / "studio" / "look_up.py"]
    for f in targets:
        if not f.is_file():
            continue
        src = f.read_text(encoding="utf-8")
        if "def search" not in src:
            continue
        if "wikipedia.org" in src and "bing.com" not in src and "SEARCH_URL" not in src and "DECK_STUDIO_SEARCH_URL" not in src:
            try:
                rel = _posix(f, repo)
            except ValueError:
                rel = str(f)
            hits.append(
                f"{rel}: search() only calls Wikipedia. Keep a second source "
                f"(Bing feed, DECK_STUDIO_SEARCH_URL, or another engine) so a matching non-wiki hit is used."
            )
    return hits


def check_front_capability(repo: Path, mod: str, label: str, flag: str) -> list[str]:
    """A known studio capability must be imported from work/ or pagewise, or stay on the baseline."""
    if _imported_from_front(repo, mod):
        return []
    return [
        f"{mod}: {label} is not imported from studio/work/ or pagewise.py, so the front page cannot reach it. "
        f"Import and call it from desk.py / pagewise.py (not only CLI or the older /deck editor)."
    ]


def _py_files(repo: Path, under: str = "") -> list[Path]:
    root = repo / under if under else repo
    skip = {"/scripts/lint_past/", "/tests/lint_past/", "/.venv/", "/__pycache__/", "/build/", "/dist/"}
    out = []
    for f in root.rglob("*.py"):
        posix = f.as_posix().replace("\\", "/")
        if any(s in posix.replace("\\", "/") for s in skip):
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
    preview = []
    for msg in check_preview_skips_craft(repo):
        preview.append(msg.split(":", 1)[0])
    preview = sorted(set(preview))
    return {
        "orphan-pack": sorted(packs),
        "zh-only-skill": skills,
        "preview-skips-craft": preview,
        "photos-not-front": not _imported_from_front(repo, "photos"),
        "lessons-not-front": not _imported_from_front(repo, "lessons"),
        "library-not-front": not _imported_from_front(repo, "library"),
        "variation-not-front": not _imported_from_front(repo, "variation"),
        "repair-worse-files": sorted(
            {m.split(":", 1)[0] for m in check_repair_worse(repo)}
        ),
        "fixture-tuned-files": sorted(
            {m.split(":", 1)[0] for m in check_fixture_tuned(repo)}
        ),
    }


def _new_in(now: list, old: list, file_may_be_missing: bool = False, repo: Path | None = None) -> list:
    extra = [x for x in now if x not in old]
    return extra


def _gone(now: list, old: list, repo: Path) -> list:
    """Baseline entries whose file exists on this tree but the finding is gone."""
    out = []
    for x in old:
        if x in now:
            continue
        if "/" in str(x):
            if not (repo / x).exists():
                continue
            out.append(x)
            continue
        pack = repo / "deck_engine" / "packs" / f"{x}.json"
        skill = repo / "deck_engine" / "studio" / "skills_builtin" / x
        if pack.exists() or skill.exists():
            out.append(x)
    return out


def gate(repo: Path, baseline: dict) -> list[str]:
    now = live_sets(repo)
    bad = []
    # packs
    for name in _new_in(now["orphan-pack"], baseline.get("orphan-pack") or []):
        bad.append(
            f"deck_engine/packs/{name}.json: new deck pack is not in pagewise.HOW / pagewise.LOOKS. "
            f"Add it to LOOKS so the front page can use it, or do not add a pack only the CLI can reach."
        )
    for name in _gone(now["orphan-pack"], baseline.get("orphan-pack") or [], repo):
        print(f"WARNING: pstack_baseline.json orphan-pack {name} is gone; drop it when you next shrink the baseline", file=sys.stderr)
    # skills
    for name in _new_in(now["zh-only-skill"], baseline.get("zh-only-skill") or []):
        bad.append(
            f"deck_engine/studio/skills_builtin/{name}/SKILL.md: new skill is Chinese-only. "
            f"Add English questions so an English request does not get Chinese asks."
        )
    for name in _gone(now["zh-only-skill"], baseline.get("zh-only-skill") or [], repo):
        print(f"WARNING: pstack_baseline.json zh-only-skill {name} is gone; drop it when you next shrink the baseline", file=sys.stderr)
    # preview
    for path in _new_in(now["preview-skips-craft"], baseline.get("preview-skips-craft") or []):
        bad.append(
            f"{path}: new preview() skips craft_doms. Pass craft_doms like engine.render, "
            f"or the front-page path never runs the craft critic."
        )
    for path in _gone(now["preview-skips-craft"], baseline.get("preview-skips-craft") or [], repo):
        print(f"WARNING: pstack_baseline.json preview-skips-craft {path} is gone; drop it when you next shrink the baseline", file=sys.stderr)
    # capabilities that were off and must not come back as "still off" if someone adds a twin
    for flag, mod, label in (
        ("photos-not-front", "photos", "photos.search"),
        ("lessons-not-front", "lessons", "lessons learning"),
        ("library-not-front", "library", "library learning"),
        ("variation-not-front", "variation", "the variation engine"),
    ):
        was = bool(baseline.get(flag, True))
        is_off = bool(now[flag])
        if was and not is_off:
            print(
                f"WARNING: pstack_baseline.json {flag} is now reachable from the front page; "
                f"set it to false when you next shrink the baseline",
                file=sys.stderr,
            )
        if (not was) and is_off:
            bad.append(
                f"{mod}: {label} was reachable from the front page and is now only CLI/old-editor. "
                f"Do not take a capability off the front page."
            )
    # repair-worse / fixture-tuned: new files fail; missing files stay grandfathered
    for path in _new_in(now["repair-worse-files"], baseline.get("repair-worse-files") or []):
        msgs = [m for m in check_repair_worse(repo) if m.startswith(path)]
        bad.extend(msgs or [
            f"{path}: writes out.pptx in a loop without keep_best.pick. "
            f"Use deck_engine.keep_best.pick so a worse later round is not the download."
        ])
    for path in _gone(now["repair-worse-files"], baseline.get("repair-worse-files") or [], repo):
        print(f"WARNING: pstack_baseline.json repair-worse-files {path} is gone; drop it when you next shrink the baseline", file=sys.stderr)
    for path in _new_in(now["fixture-tuned-files"], baseline.get("fixture-tuned-files") or []):
        msgs = [m for m in check_fixture_tuned(repo) if m.startswith(path)]
        bad.extend(msgs or [
            f"{path}: see/detect tests have no holdout. Add a holdout or generated slide."
        ])
    for path in _gone(now["fixture-tuned-files"], baseline.get("fixture-tuned-files") or [], repo):
        print(f"WARNING: pstack_baseline.json fixture-tuned-files {path} is gone; drop it when you next shrink the baseline", file=sys.stderr)
    # these two have no baseline of existing hits on main
    bad.extend(check_ok_on_failure(repo))
    bad.extend(check_silent_fallback(repo))
    bad.extend(check_wiki_only_search(repo))
    return bad


PAST_RULES = (
    ("ok-on-failure", check_ok_on_failure, "ok_on_failure.py"),
    ("silent-fallback", check_silent_fallback, "silent_fallback.py"),
    ("repair-worse", check_repair_worse, "repair_worse.py"),
    ("wiki-only-search", check_wiki_only_search, "wiki_only_search.py"),
    ("zh-only-skill", check_zh_only_skill, "SKILL.md"),
    ("orphan-pack", check_orphan_pack, "newpack.json"),
    ("preview-skips-craft", check_preview_skips_craft, "preview_skip.py"),
    ("fixture-tuned", check_fixture_tuned, "test_see_tuned.py"),
)


def prove(repo: Path) -> list[str]:
    """Each rule must fail on its past-mistake fixture. Blind checks are themselves a regression."""
    bad = []
    past = repo / "scripts" / "lint_past"
    for rule, fn, name in PAST_RULES:
        mini = past / rule
        target = past / name
        if rule in ("orphan-pack", "zh-only-skill"):
            if not mini.exists():
                bad.append(f"prove: missing mini tree scripts/lint_past/{rule}")
                continue
            hits = fn(mini)
        else:
            if not target.is_file():
                bad.append(f"prove: missing fixture scripts/lint_past/{name}")
                continue
            hits = fn(repo, [target])
        if not hits:
            bad.append(
                f"prove: rule {rule} did not fail on scripts/lint_past/{name}. "
                f"The check is blind to the past mistake."
            )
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
