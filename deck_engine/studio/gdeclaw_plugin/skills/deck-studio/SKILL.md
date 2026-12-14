---
name: deck-studio
description: Deck Studio is the pane inside this GDE Claw window. Use when the user wants a deck, a Word document, or an app.
user-invocable: true
---

# Deck Studio

Deck Studio is already inside this GDE Claw window. It listens on this computer at `http://127.0.0.1:8795`.

1. Tell the user to press Deck in this window. Do not open a second browser.
2. If the pane says it is starting, wait. Claw launches `python -m deck_engine studio` from the deck-engine folder.
3. Decks, documents, and apps are made in that pane.
