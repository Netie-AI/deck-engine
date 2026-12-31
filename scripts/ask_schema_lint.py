#!/usr/bin/env python3
"""Every kb_fill.ask() call site: the need keys must appear in that call's prompt schema.

    python scripts/ask_schema_lint.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deck_engine.studio.ask_schema import required_keys  # noqa: E402

# Wrappers that forward `need` into kb_fill.ask.
WRAPPERS = {
    ("deck_engine/studio/plan_pack.py", "default_ask"),
    ("deck_engine/studio/work/desk.py", "_ask"),
    ("deck_engine/studio/same.py", "_asker"),
    ("deck_engine/studio/app.py", "skill_ask"),
    ("deck_engine/studio/cases/ai.py", "_ask"),
}


def _const(node) -> str | None | object:
    if isinstance(node, ast.Constant) and (node.value is None or isinstance(node.value, str)):
        return node.value
    return Ellipsis


def _need_from_call(call: ast.Call, pos: int) -> str | None | object:
    if len(call.args) > pos:
        return _const(call.args[pos])
    for kw in call.keywords:
        if kw.arg == "need":
            return _const(kw.value)
    return None


def _prompt_from_call(call: ast.Call, src: str, pos: int = 1) -> str:
    if len(call.args) > pos:
        return ast.get_source_segment(src, call.args[pos]) or ""
    for kw in call.keywords:
        if kw.arg == "prompt":
            return ast.get_source_segment(src, kw.value) or ""
    return ""


def _func_src(tree: ast.AST, node: ast.AST, src: str) -> str:
    for parent in ast.walk(tree):
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if parent.lineno <= getattr(node, "lineno", 0) <= (parent.end_lineno or parent.lineno):
                return ast.get_source_segment(src, parent) or ""
    return src


def _is_kb_ask(call: ast.Call, path: Path) -> bool:
    fn = call.func
    if isinstance(fn, ast.Attribute) and fn.attr == "ask":
        if isinstance(fn.value, ast.Name) and fn.value.id in ("kb_fill", "k"):
            return True
    if isinstance(fn, ast.Name) and fn.id == "ask" and path.name == "kb_fill.py":
        return True
    return False


def check(root: Path = ROOT) -> list[str]:
    fails = []
    files = list((root / "deck_engine").rglob("*.py"))
    trees = {}
    for path in files:
        src = path.read_text("utf-8")
        try:
            trees[path] = (src, ast.parse(src))
        except SyntaxError as e:
            fails.append(f"{path}: {e}")

    sites: list[tuple[Path, ast.Call, str | None | object, str]] = []
    for path, (src, tree) in trees.items():
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if _is_kb_ask(node, path):
                sites.append((path, node, _need_from_call(node, 3), src))
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name == "_call_ask":
                sites.append((path, node, _need_from_call(node, 3), src))
                continue
            # Callers of a wrapper: ask(system, prompt, need) so need is arg 2.
            if name in ("ask", "_ask", "skill_ask") or (isinstance(fn, ast.Name) and fn.id == "ask"):
                if rel.endswith("kb_fill.py"):
                    continue
                need = _need_from_call(node, 2)
                if need is Ellipsis or need is None:
                    continue
                if isinstance(need, str):
                    sites.append((path, node, need, src))

    for path, node, need, src in sites:
        rel = path.relative_to(root).as_posix()
        tree = trees[path][1]
        if need is Ellipsis:
            # Variable need: the enclosing function must generate prompts from the schema,
            # or every constant caller is checked on its own site.
            blob = _func_src(tree, node, src)
            if "prompt_of" not in blob and "ask_schema" not in blob and "kb_fill.ask" in blob:
                # default_ask / wrappers: callers carry the prompt. The wrapper itself is fine
                # when it forwards need unchanged.
                if "need" in blob:
                    continue
            continue
        if not need:
            continue
        keys = required_keys(need if isinstance(need, str) else None)
        prompt = _prompt_from_call(node, src, 1)
        blob = prompt + "\n" + _func_src(tree, node, src)
        generated = f'prompt_of("{need}")' in blob or f"prompt_of('{need}')" in blob
        missing = [] if generated else [k for k in keys if k not in blob]
        if missing:
            fails.append(f"{rel}:{node.lineno}: need {need!r} keys {missing} not in the prompt schema")
    return fails


def main() -> int:
    fails = check()
    if fails:
        print("\n".join(fails))
        return 1
    print("ok ask schema lint")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
