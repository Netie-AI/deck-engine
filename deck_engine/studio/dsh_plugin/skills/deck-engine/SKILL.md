---
name: deck-engine
description: Build and edit governed decks with the local Deck Engine (Deck Studio) MCP tools.
triggers: deck, slides, pptx, presentation, netiedeck
output: deck
---

# Deck Engine

Deck Engine (Deck Studio) is installed as an MCP server named `deck-engine` on this computer.
It listens for the studio at `http://127.0.0.1:8795` when the studio is running.

1. Use `deck_create` to start a deck from a spec, title or request (no model needed). Use `deck_add_page` to add one page. Use `deck_many` for N decks (mode `reseed` keeps the style and changes the seed; mode `styles` changes the pack). Use `deck_build` with the person's request and any files they named to write a PPTX (it returns the file path). Use `deck_edit` to change one. `deck_catalog`, `deck_compose` and `deck_check` help inspect packs and specs.
2. Customer and company files stay on this computer. Do not send them to a public model.
3. Default Chinese review pack is `hw-report`.
4. A pass is 0 governance fails, 0 untraced figures, score at least 80, no leftover `{{`.
5. Numbers come from rows the user supplied or from cited public web facts, never invented.
