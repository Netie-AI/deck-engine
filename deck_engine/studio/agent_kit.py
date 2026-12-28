"""One tool bag for Deck Studio's write loop. Other branches import this after merge.

    from deck_engine.studio.agent_kit import Kit
    kit = Kit(research, workspace=folder)
    text, err = kit.run("web_search", {"query": "public solar price 2024"})

Combines evidence tools, cited web facts (web_facts.Session) and workspace
file/image tools. No shell. Web tools are absent on the Ascend lane.
"""
from __future__ import annotations

from pathlib import Path

from . import agent_tools, web_facts


class Kit:
    def __init__(self, research=None, workspace: str | Path | None = None, http_get=None):
        self.research = research
        self.web = web_facts.Session(http_get=http_get)
        self.workspace = Path(workspace) if workspace else None
        self.files = agent_tools.Workspace(workspace, write=False) if workspace else None

    def tools(self) -> list[dict]:
        names = []
        out = []
        groups = [self.research.tools() if self.research is not None else [], self.web.tools()]
        if self.files is not None:
            groups.append(self.files.tools())
        for group in groups:
            for t in group:
                if t["name"] in names:
                    continue
                names.append(t["name"])
                out.append(t)
        return out

    def run(self, name: str, inp) -> tuple[str, bool]:
        web_names = {t["name"] for t in web_facts.TOOLS}
        file_names = {t["name"] for t in agent_tools.TOOLS}
        if name in web_names:
            return self.web.run(name, inp)
        if name in file_names:
            if self.files is None:
                return "no workspace", True
            return self.files.run(name, inp)
        if self.research is not None:
            return self.research.run(name, inp)
        return f"unknown tool '{name}'", True

    def absorb_sets(self, sets: list[dict]) -> list[dict]:
        return self.web.absorb(sets)
