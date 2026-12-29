"""Doc Studio: the Doc Engine tab of the local studio. Files and words in, a governed Word and PDF document out.

Same flow as Deck Studio (deck_engine/studio/): one composer takes every file, the studio model (any key: OpenVault, the
Ascend Model Plaza with ASCEND_API_KEY, DeepSeek, Qwen, a custom endpoint) reads them once and
asks a few questions, the document is written to a doc spec and rendered by the engine's document path
(docs.build_html, Chrome PDF, docx_out.build), changes are asked for in words, and a review panel scores
it. Without a model key the files are laid out by rules (compose.py). Formats: learning summary report,
weekly report, meeting minutes, probation self-review, product catalog; Chinese or English.
Product catalogs (`doc_studio/catalog/`) map tables and notes into print pages: no-key by rules,
or the studio model when a key is set. Specs stay cells from the source.

Only the studio apps (deck_engine/studio/, doc_studio/, app_studio/) call a model; nothing in the engine
imports this package.
"""
VERSION = "0.1.0"
