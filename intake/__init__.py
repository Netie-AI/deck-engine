"""Intake: a colleague drops any file and says nothing; the system files it.

to_text (per type, reusing the studio readers) -> OCR tiers (native, local RapidOCR, intranet vision
model for weak pages, numbers flagged for the uploader) -> mask personal data -> classify (rules from
doc_types.json plus what people taught it, then the model, then one short question) -> org and task
from the uploader's profile -> catalog record and log line (docs/LANES.md).

Part of the studio family: it imports deck_engine.studio (model, privacy, notes, data). The engine
imports none of it. Company content goes to a model only through model.ask / model.see, and only
when the provider is on the intranet list (INTAKE_PROVIDERS, default ascend). See docs/INTAKE.md.
"""
VERSION = "0.1.0"
