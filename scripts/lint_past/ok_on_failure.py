"""Past mistake: d0c02a9 deck_engine/studio/dsh_plugin/mcp.py _build_deck and _edit_deck (PR 144).

Copied from that commit: ok is the constant True next to a fails count, so a junk deck
is labelled success. The fix is ok: (fails == 0).
"""


def _build_deck(got, pptx, dest):
    return {"ok": True, "path": str(pptx), "spec": str(dest / "spec.json"),
            "fails": (got.get("report") or {}).get("fails", 0), "notes": got.get("notes") or []}


def _edit_deck(got, pptx, dest):
    return {"ok": True, "path": str(pptx), "spec": str(dest / "spec.json"),
            "fails": (got.get("report") or {}).get("fails", 0), "notes": got.get("notes") or []}
