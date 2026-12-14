# drop/ - files for the battle test (never committed)

Everything in this folder except this README is git-ignored. Put real or sample files here:

| Folder | What | Used by cases |
|--------|------|---------------|
| drop/sheets/ | weekly.xlsx, progress.xlsx, boq.xlsx (tables the deck binds) | zh-weekly, zh-kb-look, en-*, zh-dense |
| drop/decks/ | dtrb-sample.pptx and any reference decks | zh-dtrb |
| drop/docs/ | training-notes.docx, minutes, plans | zh-training |
| drop/kb-pack/ | NetieClawPack.zip unzipped (claw/, kb/, skills-zip/) | install step, KB looks |
| drop/originals/ | owner export from the NAS library (originals.zip unzipped) | extra cases you add |

A case whose file is missing is reported as MISSING (a fail), never skipped.
