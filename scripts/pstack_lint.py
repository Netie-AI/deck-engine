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
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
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


_ITEM = re.compile(r"^(\s*)(?:[-*+•]|\d{1,2}[.、)）])\s*(.+)$")
_HEAD = re.compile(r"\s{0,3}(#{1,3})(?!#)\s*(.*)$")
_FRONT = re.compile(r"\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)(.*)\Z", re.S)


def _pack_cycle_names(repo: Path) -> list[str] | None:
    """The names pagewise.pack_cycle() returns, or None when that function is missing."""
    pw = repo / "deck_engine" / "studio" / "pagewise.py"
    if not pw.is_file():
        return None
    try:
        src = pw.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(pw))
    except (OSError, SyntaxError):
        return None
    bits: list[ast.stmt] = []
    cycle = None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {"HOW", "LOOKS"} for t in n.targets
        ):
            bits.append(copy.deepcopy(n))
        elif isinstance(n, ast.FunctionDef) and n.name == "pack_cycle":
            cycle = copy.deepcopy(n)
    if cycle is None:
        return None
    cycle.body = [s for s in cycle.body if not isinstance(s, (ast.Import, ast.ImportFrom))]
    cycle.decorator_list = []
    if not cycle.body:
        return None
    mod = ast.Module(body=[*bits, cycle], type_ignores=[])
    ast.fix_missing_locations(mod)
    packs = _deck_packs(repo)
    ns: dict = {
        "list_packs": lambda kind=None: [{"name": n} for n in packs],
        "__name__": "pack_cycle_stub",
    }
    try:
        exec(compile(mod, str(pw), "exec"), ns, ns)
        got = ns["pack_cycle"]()
    except Exception:
        return None
    if not isinstance(got, (list, tuple, set)):
        return None
    return [str(x) for x in got]


def check_orphan_pack(repo: Path) -> list[str]:
    """A deck pack must be in LOOKS or in the list pack_cycle() actually returns."""
    looks = _load_looks(repo)
    reached = set(looks)
    cycle = _pack_cycle_names(repo)
    if cycle is not None:
        reached.update(cycle)
    hits = []
    for name, path in _deck_packs(repo).items():
        if name not in reached:
            hits.append(
                f"{_posix(path, repo)}: deck pack {name} is not in pagewise.HOW / pagewise.LOOKS "
                f"and pack_cycle() does not return it. Add it to LOOKS or yield it from pack_cycle, "
                f"or the front page cannot offer it."
            )
    return hits


def _questions_fn():
    from deck_engine.studio.skillbook import questions
    return questions


def _skill_body(text: str) -> str:
    m = _FRONT.match(text.lstrip("\ufeff").replace("\r\n", "\n"))
    return m.group(2) if m else text


def _latin_question_lines(body: str) -> list[str]:
    """Lines under a heading that contains 'question' and a Latin letter (## Questions, not ## 问题)."""
    out, on = [], False
    for ln in body.split("\n"):
        h = _HEAD.match(ln)
        if h:
            title = h.group(2)
            on = "question" in title.lower() and re.search(r"[A-Za-z]", title) is not None
        elif on and ln.strip():
            out.append(ln.rstrip())
    return out


def _parse_question_items(lines: list[str]) -> list[dict]:
    out: list[dict] = []
    for ln in lines:
        m = _ITEM.match(ln)
        indent = len(ln) - len(ln.lstrip())
        text = (m.group(2) if m else ln).strip()
        if out and indent >= 2:
            out[-1]["options"].append(re.sub(r"^(选项|options?)\s*[:：]\s*", "", text))
            continue
        opts = []
        tail = re.search(
            r"\s*(?:[（(]([^（()）]*[/|｜][^（()）]*)[)）]|(?:选项|options?)\s*[:：](.+))\s*$",
            text, re.I,
        )
        if tail:
            opts = [o.strip() for o in re.split(r"[/|｜]", tail.group(1) or tail.group(2)) if o.strip()]
            text = text[:tail.start()].strip()
        out.append({"q": text, "options": opts})
    return out


def _english_questions(text: str, fn=None) -> list:
    """What English users get: questions(skill, 'en'), or the ## Questions block when lang is missing."""
    fn = fn or _questions_fn()
    try:
        return fn(text, "en")
    except TypeError:
        return _parse_question_items(_latin_question_lines(_skill_body(text)))


def _qs_mostly_cjk(qs: list) -> bool:
    if not qs:
        return False
    n = sum(1 for q in qs if isinstance(q, dict) and CJK.search(str(q.get("q") or "")))
    return n >= max(1, int(0.7 * len(qs)))


def _skill_zh_only(text: str, fn=None) -> bool:
    """True when English questions (engine or ## Questions) are empty or Chinese-majority."""
    fn = fn or _questions_fn()
    en = _english_questions(text, fn)
    if en and not _qs_mostly_cjk(en):
        return False
    try:
        zh = fn(text, "zh")
    except TypeError:
        zh = fn(text)
    if zh and _qs_mostly_cjk(zh):
        return True
    if en and _qs_mostly_cjk(en):
        return True
    return not en


def check_zh_only_skill(repo: Path) -> list[str]:
    """A new built-in skill must return English from questions(..., 'en') or a ## Questions block."""
    hits = []
    root = repo / "deck_engine" / "studio" / "skills_builtin"
    if not root.is_dir():
        return hits
    fn = _questions_fn()
    for skill in sorted(root.glob("*/SKILL.md")):
        text = skill.read_text(encoding="utf-8")
        if _skill_zh_only(text, fn):
            hits.append(
                f"{_posix(skill, repo)}: English questions are empty or Chinese. "
                f"Add a ## Questions block that questions(skill, 'en') returns, so lang=en users see English asks."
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
    packs = sorted({
        m.split("deck pack ", 1)[-1].split(" ", 1)[0]
        for m in check_orphan_pack(repo)
    })
    skills = sorted({
        m.split("skills_builtin/", 1)[-1].split("/", 1)[0]
        for m in check_zh_only_skill(repo)
    })
    preview = sorted({m.split(":", 1)[0] for m in check_preview_skips_craft(repo)})
    return {
        "orphan-pack": packs,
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

    mini_pack = past / "orphan-pack"
    if mini_pack.is_dir():
        hits = check_orphan_pack(mini_pack)
        if not any("newpack" in m for m in hits):
            bad.append("prove: orphan-pack did not fail on scripts/lint_past/orphan-pack (newpack)")
    cycle = past / "pack-cycle"
    if cycle.is_dir():
        hits = check_orphan_pack(cycle)
        if hits:
            bad.append(
                "prove: orphan-pack flags packs that pack_cycle() returns "
                f"(#143 267b4bd / 7482d3d): {hits}"
            )
    looks_only = past / "pack-cycle-looks"
    if looks_only.is_dir():
        hits = check_orphan_pack(looks_only)
        if not any("newpack" in m for m in hits):
            bad.append(
                "prove: orphan-pack did not fail when pack_cycle() only returns LOOKS "
                "(it calls list_packs but does not yield every pack)"
            )

    mini_skill = past / "zh-only-skill"
    if mini_skill.is_dir():
        hits = check_zh_only_skill(mini_skill)
        if not hits:
            bad.append("prove: zh-only-skill did not fail on scripts/lint_past/zh-only-skill (e80ba7a shape)")
    en_skill = past / "zh-en-skill"
    if en_skill.is_dir():
        hits = check_zh_only_skill(en_skill)
        if hits:
            bad.append(
                "prove: zh-only-skill flags a skill with ## Questions that questions(..., 'en') returns "
                f"(#143 267b4bd shape): {hits}"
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
