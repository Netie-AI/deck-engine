---
name: deck-engine
description: Build and edit governed decks with the local Deck Engine (NetieDeck) MCP tools.
triggers: deck, slides, pptx, presentation, netiedeck
output: deck
---

# Deck Engine

Deck Engine (NetieDeck) is installed as an MCP server named `deck-engine` on this computer.
It listens for the studio at `http://127.0.0.1:8795` when the studio is running.

1. Use the `deck-engine` MCP tools to catalog packs, compose a layout from evidence, and check a spec.
2. Customer and company files stay on this computer. Do not send them to a public model.
3. Default Chinese review pack is `hw-report`.
4. A pass is 0 governance fails, 0 untraced figures, score at least 80, no leftover `{{`.
5. Numbers come from rows the user supplied or from cited public web facts, never invented.
