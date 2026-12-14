# KB run on the MSI laptop: extract the whole Huawei-KB into the toolbox

Run this in Claude Code on the MSI laptop, where the NAS (Tailscale) and the Huawei-KB folder are
reachable. It finishes what docs/KB-ORCHESTRATION.md plans: every file in the KB becomes page
pictures, empty templates (words lifted off, slots labelled) and reusable pictures, and the deck
engine uses them first (reuse > adapt > generate).

Security line (docs/LANES.md): company content stays on the NAS and the laptop. Only structure,
code and rules go to GitHub. Models for company content: the Ascend provider only. No Cursor or other
external AI on originals.

## Prompt to paste into Claude Code (MSI)

```
Repo Netie-AI/deck-engine, branch integrate/kb-studio (PR into main). Also open Netie-AI/DropConvert
(the KB hub, dc_hub.py) and the Huawei-KB folder on the NAS.

Goal: every file in Huawei-KB is extracted and usable by Deck Studio, and nothing is wasted.

1. Inventory. List every file in Huawei-KB (pptx, pdf, docx, xlsx, images). Hash each, drop exact
   duplicates, and write inventory.csv (path, hash, type, pages, size, owner) next to the KB, never
   in a repo. Report: files, unique files, pages, already processed by the hub, not yet processed.
2. Backfill. Send every unprocessed file through the hub pipeline (mask -> Markdown + figures ->
   profile -> page pictures -> one empty template per page with a slot spec -> pictures pulled out
   and labelled). Batches of 100, resumable, a log line per file. Originals stay where they are.
3. Pictures as assets. Every picture pulled out of a file is kept at full resolution with: source
   file and page, owner, kind (photo, icon, device, chart, logo), palette, size. Logos and wordmarks
   are tagged logo and never offered as a reusable picture.
4. Sync. On the laptop run: python -m deck_engine.studio.kb sync  then  ... kb search "" and check
   the count equals the hub's template count.
5. Use audit. For each template: how many times a render picked it (reuse or adapt). List templates
   never picked, grouped by archetype and style, with the reason (slot fit too low, style filter,
   low score). Fix ranking or slot specs so good templates get picked; never lower a gate.
6. Battle test. Run battletest/run.py (12 cases) with the Ascend provider. Hard gates in
   battletest/gates.json must hold. Report cases, not percentages (fewer than 300 cases).
7. Pictures check. Render 3 decks that use KB pictures. Look at contact.png: no white bars round
   pictures (smart fit is the default now), no picture cut through a face or a title.
8. Commit code and docs only (never KB content), push the branch, update the PR. Report what is
   verified and what is not.
```

## Done means

- inventory.csv exists and its totals match the hub.
- Every page of every unique file has a template or a logged reason it has none.
- kb sync count equals the hub count.
- The use audit lists zero good templates (score >= 80) that were never picked, or names why.
- Battle test hard gates hold.
