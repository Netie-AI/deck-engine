"""Workspace file and image tools for Deck Studio's own agent.

Web search and fetch live in web_facts.py (cited facts for the deck). This
module is the rest: read/write/search inside one workspace folder, and view
an image's size. No shell. Paths that leave the workspace are refused.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

MAX_READ = 80_000
MAX_WRITE = 200_000
MAX_HITS = 40
TEXT_EXT = {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".xml", ".yaml", ".yml", ".py", ".js", ".css"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}

TOOLS = [
    {"name": "read_file",
     "description": "Read a text file inside the workspace. Paths are relative to the workspace root.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["path"],
                      "properties": {"path": {"type": "string"}}}},
    {"name": "write_file",
     "description": "Write a text file inside the workspace. Will not write outside it or overwrite a binary.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["path", "text"],
                      "properties": {"path": {"type": "string"}, "text": {"type": "string"}}}},
    {"name": "grep_search",
     "description": "Search workspace text files for a literal string (not a regex).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"],
                      "properties": {"query": {"type": "string"}, "glob": {"type": "string"}}}},
    {"name": "glob_search",
     "description": "List workspace files matching a glob (for example *.json).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["pattern"],
                      "properties": {"pattern": {"type": "string"}}}},
    {"name": "view_image",
     "description": "Image width, height and format inside the workspace. Does not send the pixels off this computer.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["path"],
                      "properties": {"path": {"type": "string"}}}},
]


def workspace_root(raw: str | Path | None = None) -> Path:
    """The folder file tools may touch. DECK_STUDIO_WORKSPACE, else the studio store."""
    s = str(raw or os.environ.get("DECK_STUDIO_WORKSPACE") or "").strip()
    if s:
        return Path(s).expanduser().resolve()
    store = os.environ.get("DECK_STUDIO_STORE") or str(Path.home() / ".deck-studio")
    return Path(store).expanduser().resolve()


class Workspace:
    def __init__(self, root: str | Path | None = None, write: bool = False):
        self.root = workspace_root(root)
        self.write = bool(write)

    def tools(self) -> list[dict]:
        if self.write:
            return list(TOOLS)
        return [t for t in TOOLS if t["name"] != "write_file"]

    def resolve(self, rel: str) -> Path:
        if not isinstance(rel, str) or not rel.strip():
            raise ValueError("path is required")
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts or p.as_posix().startswith("/") or re.match(r"^[a-zA-Z]:", rel):
            raise ValueError("path must stay inside the workspace")
        if any(part.startswith(".") for part in p.parts):
            raise ValueError("hidden paths are not readable")
        full = (self.root / p).resolve()
        try:
            full.relative_to(self.root)
        except ValueError:
            raise ValueError("path must stay inside the workspace") from None
        return full

    def run(self, name: str, inp) -> tuple[str, bool]:
        if not isinstance(inp, dict):
            return "input must be a JSON object", True
        try:
            if name == "read_file":
                return self._read(inp)
            if name == "write_file":
                if not self.write:
                    return "file tools are read-only", True
                return self._write(inp)
            if name == "grep_search":
                return self._grep(inp)
            if name == "glob_search":
                return self._glob(inp)
            if name == "view_image":
                return self._image(inp)
        except ValueError as e:
            return str(e), True
        return f"unknown tool '{name}'", True

    def _read(self, inp: dict) -> tuple[str, bool]:
        p = self.resolve(str(inp.get("path") or ""))
        if p.suffix.lower() not in TEXT_EXT:
            raise ValueError("only a text file in the workspace")
        if not p.is_file():
            raise ValueError("file not found")
        data = p.read_bytes()
        if len(data) > MAX_READ:
            raise ValueError("file too large")
        return data.decode("utf-8", errors="replace"), False

    def _write(self, inp: dict) -> tuple[str, bool]:
        p = self.resolve(str(inp.get("path") or ""))
        if p.suffix.lower() not in TEXT_EXT:
            raise ValueError("only a text file in the workspace")
        text = inp.get("text")
        if not isinstance(text, str):
            raise ValueError("text is required")
        if len(text) > MAX_WRITE:
            raise ValueError("text too large")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        return f"wrote {p.relative_to(self.root).as_posix()}", False

    def _grep(self, inp: dict) -> tuple[str, bool]:
        q = str(inp.get("query") or "")
        if not q or len(q) > 80:
            raise ValueError("query is a short literal string")
        pat = str(inp.get("glob") or "*.md")
        hits = []
        for f in self._iter(pat):
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for i, ln in enumerate(text.splitlines(), 1):
                if q in ln:
                    rel = f.relative_to(self.root).as_posix()
                    hits.append(f"{rel}:{i}:{ln.strip()[:160]}")
                    if len(hits) >= MAX_HITS:
                        return "\n".join(hits), False
        return "\n".join(hits) or "(no matches)", False

    def _glob(self, inp: dict) -> tuple[str, bool]:
        pat = str(inp.get("pattern") or "*")
        names = [f.relative_to(self.root).as_posix() for f in self._iter(pat)][:MAX_HITS]
        return "\n".join(names) or "(none)", False

    def _iter(self, pattern: str):
        pat = pattern.replace("\\", "/").lstrip("/")
        if ".." in Path(pat).parts:
            raise ValueError("pattern must stay inside the workspace")
        for f in sorted(self.root.glob(pat)):
            if not f.is_file() or any(p.startswith(".") for p in f.relative_to(self.root).parts):
                continue
            yield f

    def _image(self, inp: dict) -> tuple[str, bool]:
        p = self.resolve(str(inp.get("path") or ""))
        if p.suffix.lower() not in IMAGE_EXT:
            raise ValueError("not an image")
        if not p.is_file():
            raise ValueError("file not found")
        try:
            from PIL import Image
            with Image.open(p) as im:
                w, h = im.size
                fmt = im.format or p.suffix.lower().lstrip(".")
        except Exception:
            return f"{p.name}: unreadable image", True
        rel = p.relative_to(self.root).as_posix()
        return f"{rel}: {w}x{h} {fmt}", False
