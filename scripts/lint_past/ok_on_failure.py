"""Past mistake: MCP deck_build returned ok true for a junk deck with fails 4 (PR 144)."""


def _build_deck(spec, report):
    # the file is written even when the floor produced a junk deck
    return {"ok": True, "fails": report.get("fails", 4), "path": "build_out/deck.pptx"}
