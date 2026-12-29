# Next level: template hub, intake lane, gates lane (research, 2026-12-07)

Scope: where deck-engine stands against AI deck and doc products, what to build next for an
internal Huawei tool, which OCR stack to use for intake, and how to automate and measure gate
reviews. Labels: [V] = verified, read on a page or in a repo file I opened today. [NV] = not
verified (my inference, a vendor claim I could not check, or a page I could not open). Vendor
benchmark numbers are [V] as claims only; nobody here re-ran them. Package versions come from the
PyPI JSON API on 2026-12-07.

## 1. Where deck-engine already beats the market, and where it does not

Beats (or is rare):
- Every number traced to a cell. `studio/trace.py` checks every figure on a slide against a pool
  of cells and plain derivations; an untraced figure is a fail [V, code]. None of the product
  pages I opened describe number checking: Copilot's branding page makes no accuracy claim [V];
  Kimi's guide describes source notes but no data check, and its own sample prompt says
  "数据可以编但要合理" [V]; 小艺 Work's review names no data check [V]. Honest limit: short
  figures can trace by coincidence (a wrong "77" can pass) [V, docs/RESEARCH-STUDIO.md s7].
- A ship gate. Headless-Chrome governance (overflow, min font 14px, title lines, contrast,
  coverage) decides ship or not; `fails > 0` is refused in strict mode [V, CLAUDE.md, critic.py].
  Copilot by contrast does not change font or placeholder sizes and may add design elements
  when text does not fit [V]. No product page I read publishes a ship/no-ship rule [NV for all].
- Native, editable PPTX. Charts and tables are rebuilt natively, pictures listed [V, CLAUDE.md,
  docs/history/STATUS-2026-12-03.md says PowerPoint export matched; I did not re-run it]. Gamma exports tables as editable
  but Sheets charts as static images, slide masters blank, gradients flattened [V]; a Gamma idea
  board post says each slide exported as one flat image [V, one user, 1 vote].
- Local and keyless by default. Studio refuses to bind anything but 127.0.0.1 [V, studio/app.py];
  works with no key by rules [V, STUDIO.md]. Competitors: AiPPT.cn claims private deployment (a
  promo page) [V as claim]; 小艺 Work offers a local-device mode for sensitive data [V as claim];
  Copilot, Gamma, Kimi are cloud services [NV for on-prem options].
- Structure-only skills from a reference deck. `learn.check_skill` refuses any JSON string that is
  not a short known key, and any picture [V, code]. Copilot now has brand kits with templates,
  colours, fonts, logos, voice and uploadable skills (.md or .zip) run by brand owners [V], so
  "share the house style" is no longer unique; "share structure without any content" still is [NV].

Does not beat (be honest):
- Breadth and polish: Beautiful.ai lists 300+ smart layouts, Gamma has an agent per slide and
  version history [V, docs/RESEARCH-STUDIO.md]. deck-engine has 9 deck packs and one user.
- Collaboration: no co-editing, comments, sharing or mobile; single user on one laptop [V, STUDIO.md].
- Chinese office ecosystem: WPS AI and 小艺 are inside the office suite and the OS (Huawei and WPS
  signed a deal on 2026-02-02 for HarmonyOS WPS) [V]. deck-engine is a separate app.
- Privacy masking is Malaysia-shaped: MyKad, +60 phones, EPF, SOCSO [V, studio/privacy.py]. No
  Singapore NRIC/FIN, +65 phones, China 18-digit ID or mobile, Indonesia NIK [V, absent in code].
- No local OCR: pictures and scanned pages go to the model's vision [V, studio/notes.py, STUDIO.md].
- `check_skill` checks SKILL.md only by length (8000 chars), not content [V, learn.py]. A hand-
  edited SKILL.md could carry words to the hub.
- The Ascend Model Plaza provider is now in `studio/provider.py` (ASCEND_API_KEY, deepseek-v4.1-
  flash default) [V, code]; the vision model is not yet wired as an OCR fallback tier [NV].

Market status notes: Tome closed its slides product on 2025-04-30 and became Lightfield, a CRM
[V]. Pitch, Beautiful.ai, Gamma still active [V, from 2026-12-01 research]. Public Huawei offering
found: 小艺 Work (beta, writes Word/PPT/Excel, cloud or local-device mode) [V]; HarmonyOS WPS AI
"one sentence to a PPT" [V]. Nothing public about an internal Huawei deck tool [NV].

## 2. Gaps and the top 10 improvements (value for an internal Huawei tool vs effort)

Effort: S under 2 days, M up to 2 weeks, L more. Value: how much it moves correct, safe, reused work.

| # | Improvement | Why (evidence) | Value | Effort |
|---|-------------|----------------|-------|--------|
| 1 | Intake tier 1: local OCR with per-line confidence (rapidocr), route only low-score pages to the vision model | rapidocr returns `boxes`, `txts`, `scores` per line [V]; today every picture goes to the model [V] | High | S |
| 2 | Masking for SG, CN, ID identifiers (NRIC/FIN with checksum, +65, 18-digit 身份证 with checksum, 1[3-9] mobiles, 16-digit NIK, 工号) and a test set per country | privacy.py is Malaysia-only [V]; work is SG and Indonesia [memory] | High | S |
| 3 | Hub safety: regenerate SKILL.md from JSON instead of shipping it, default-deny keys, hash and sign each skill, per-client Cloudflare Access service tokens | SKILL.md not content-checked [V]; service tokens send two headers, can be rotated with a grace period, disabled or deleted [V] | High | S |
| 4 | Gates lane rules first: one ontology, deterministic checks before any model | rule scanners plus LLM beat LLM alone on GB/T standards review [V] | High | M |
| 5 | Reviewer agent in shadow mode with per-check precision, kappa and a promotion rule (section 4) | AutoCommenter per-rule thresholds and a useful-ratio target [V] | High | M |
| 6 | Recurring comments become rules: cluster comments, draft a check plus test cases, human approves | AutoCommenter learned from comments that cite a best practice [V]; EvalGen picks checks that match human grades [V] | High | M |
| 7 | Structural fingerprint and dedupe for the hub (MinHash over layout tokens) | MinHash LSH at Jaccard 0.8 gave about 0.83 precision, 0.93 recall on titles [V] | Med | S |
| 8 | Key-number confirm: an OCR'd figure that reaches a slide or a gate check needs two-engine agreement or a human tick | figure guard already traces to cells [V]; OCR digits are the weak spot [NV] | High | M |
| 9 | Export packs and learned styles as DTCG 2025.10 design tokens | first stable spec 2025-10-28; Figma, Penpot, Sketch named as supporting [V] | Med | S |
| 10 | Meeting audio to minutes for DTRB and PMO reviews (funasr or docling[asr]) | docling has an `asr` extra and reads WAV/MP3 [V]; funasr 1.4.29 MIT [V] | Med | M |

Raise before building the hub [NV, policy not checked]: a personal NAS reached through Cloudflare
holds files derived from Huawei work. Even structure-only skills may need infosec sign-off; a hub
on an approved internal server (same API) is the safe default. Ask before the first colleague joins.

Hub page classification (archetype, quality, Huawei-style, density): reuse `learn.archetype` and
`learn.measure` [V, functions exist]; quality high/mid/low from governance score plus content score
(`content.py`) rather than a model opinion [NV, proposal]; "Huawei-style" as distance to the
hw-report and huawei-review pack tokens (palette, title band, density) [NV, proposal].

## 3. OCR and intake recommendation

Tier 0, native text (already in requirements.txt [V]): python-pptx 1.0.2, python-docx 1.2.0,
openpyxl 3.1.5, pypdfium2 5.15.2 (BSD-3/Apache [V]). Do not add PyMuPDF 2.2 or pymupdf4llm: AGPL
or commercial dual licence [V, PyPI].

Tier 1, local CPU OCR (recommended): `rapidocr==3.10.0` (Apache-2.0, 2026-10-08) with
`onnxruntime==1.32.0` (MIT, Python >= 3.11) [V, PyPI].
- Since 3.9.0 the default det/rec models are PP-OCRv6 small; PP-OCRv5 selectable per stage via
  `Det.ocr_version` and `Det.model_type` [V]. PaddleOCR says PP-OCRv6 medium runs 1.40 s vs 7.30 s
  for PP-OCRv5_server on a Xeon with OpenVINO, with +5.1% recognition [V as vendor claim].
- Engines: onnxruntime (default, CPU), OpenVINO, Paddle, PyTorch, MNN, TensorRT [V]. Ascend:
  `onnxruntime-cann` (1.24.4, MIT [V]) with `EngineConfig.onnxruntime.use_cann: True`, or Paddle or
  torch_npu [V]. Note onnxruntime-cann lags the CPU build by 8 minor versions [V, PyPI].
- Install weight: two wheels plus small ONNX models; PP-OCRv6 tiers are 1.5M to 34.5M parameters
  [V]. Chinese and English by default [V].
- Tables and layout, same family: `rapid-table==3.0.2`, `rapid-layout==1.2.1` (Apache-2.0) [V,
  PyPI]; accuracy not checked [NV]. Try them before anything heavier.
- Route a page to tier 2 when: mean line score < 0.85, any digit-bearing line < 0.90, or the
  page is a table with merged cells [NV, starting values; tune on 50 of your own pages].

Tier 2, vision model only for low-confidence pages (recommended): the Ascend Model Plaza vision
model (qwen3.8-27b vision), named in CLAUDE.md as the only provider for company content [V]. It keeps
data inside Huawei and adds no install. Self-hosted fallback on Ascend: PaddleOCR-VL-1.6 (0.9B;
PaddleOCR links an Ascend NPU guide; 96.3 on OmniDocBench v1.6 claimed) [V as claim; weight
licence NV]. GPU fallback: dots.mocr (MIT, 3B, vLLM) [V].

Tier 3, human confirm: every number that ends up bound to a slide or a gate check and came from
tier 1 or 2. Show the crop, the OCR text and both engines' readings; auto-pass only when tier 1
and tier 2 read the same digits [NV, proposal]. Store the confirm as a cell with origin "ocr+human"
so the figure guard can still trace it.

Considered and not chosen:
- MinerU 4.3.0: strong and broad (PDF, Office, OFD, EPUB; CPU tiers from about 0.8 GB models,
  2 GB RAM) [V]. Licence changed from AGPL to the "MinerU Open Source License", Apache 2.0 plus
  conditions [V, PyPI]; a secondary source says firms above USD 20M monthly revenue need other
  terms [V as secondary; licence text NV]. Huawei is above that. Ask legal first.
- marker-pdf 2.2.1: code Apache-2.0, weights OpenRAIL-M free only under USD 5M funding/revenue
  [V]. Not usable at Huawei without a paid licence. Its benchmark (its own) puts PP-StructureV3 at
  58.4 vs marker fast 78.6 [V as vendor claim].
- docling 2.156.0 (MIT) [V]: good wrapper (PDF, DOCX, PPTX, XLSX, audio, `rapidocr` extra) [V];
  heavier than needed because tier 0 already reads Office files. Keep as a later option.
- PaddleOCR 3.8.0 with PP-StructureV3 (Apache-2.0, needs paddlepaddle 3.3.1) [V, PyPI]: strong
  Chinese tables per vendor; heavier install [NV]. Use if rapid-table falls short.
- olmocr 0.4.27: 7B VLM, NVIDIA GPU with 12 GB+ [V]. Not for laptops or Ascend.
- unstructured 0.27.39, surya-ocr 0.24.1: no advantage here for Chinese CPU use [NV].

Audio: `funasr==1.4.29` (MIT package; Chinese-first) or `faster-whisper==1.2.1` (MIT) [V, PyPI];
model weight licences [NV]. PII: `presidio-analyzer==2.2.366` (MIT [V]) supports regex recognizers
with context words and per-language engines [V]; or extend privacy.py with the same idea (smaller).

## 4. Gate automation method and how to measure the reviewer agent

Process ontology (one schema for ATI, ATB, DTRB, DR1, DR2, PMO, ISDP, maintenance). The gate
names and their contents come from Huawei internal rules, which I could not read [NV]; the public
ISDP page describes a field-service platform, not the review points [V].
- Gate: id, stage, entry criteria, required artefacts, checks, gatekeepers, outcome. Outcomes
  follow stage-gate practice: go, hold, recycle, kill [V, Asana].
- Check: id, gate, kind (present, field, consistency, number, judgement), severity (must, should),
  origin (rulebook, comment cluster id), owner, version, test cases.
- Evidence: artefact, page or cell, extracted value, OCR origin. Verdict: check, result (pass,
  fail, n/a, unsure), by (rule, agent, human), confidence, reason, time.
- Events: gate entered, verdicts posted, comment raised or closed, gate decided.

Order of work per submission:
1. Rules first: artefact present, required fields filled, dates in order, signatures, numbers
   reconcile (reuse the figure guard and `sources.py` transforms). Deterministic, cheap, exact.
2. Agent second, per dimension, not one big prompt: GB/T-Bench found a multi-agent reviewer with
   rule scanners lifted average CMCS from 0.25 to 0.42 (closed models); removing scanners hurt
   recall [V]. Even the best single model reached recall 0.52 vs 0.83 for human experts [V].
3. Human decides. The agent's verdicts are logged, never shown to the project team, in shadow
   mode: only production responses return to the caller, the shadow's are logged [V, SageMaker].

Measure the reviewer agent (shadow phase, per check, against the human gatekeeper's verdict):
- Confusion matrix per check: agent fail vs human fail. Report precision of agent "fail" first:
  AutoCommenter chose precision over recall and set a threshold per rule [V].
- Recall of human-raised issues: share of human comments the agent also raised. AutoCommenter
  covered 68% of best-practice links that humans cited [V].
- Agreement beyond chance: Cohen's kappa between agent and human; GB/T-Bench used kappa (about
  0.95) to check its own labels [V]. LLM judges reach about 80% agreement with humans, close to
  human-human agreement, with position and verbosity biases [V, Zheng et al.].
- Useful ratio once advisory: thumbs up over all feedback. AutoCommenter moved 54% to 66% by
  suppressing noisy rules and aimed for 80% [V]. Google's ML edits ran at 50% target precision
  and 40 to 50% of previewed edits were applied [V].
- Split by time (train on older reviews, test on newer) to avoid leakage [V, AutoCommenter].
- Promotion rule [NV, proposal]: a check goes from shadow to advisory at precision >= 0.90 on
  >= 30 human-decided cases and kappa >= 0.6; only deterministic checks may ever block. Demote on
  two weeks below the bar. Version every check; criteria drift is expected because people refine
  criteria while grading outputs [V, Shankar et al.].

Recurring comments become rules: cluster closed comments by text (MinHash, then a model to name
the cluster); at 3+ occurrences across 2+ projects, draft a check with the comments as test cases;
pick the implementation (regex, field rule or prompt) that best matches past human verdicts, as
EvalGen does with user grades [V for EvalGen; thresholds NV].

Boss agent: compute "stuck" from events, not from a model: days in current gate vs the median for
that gate, open must-fix count, overdue owners. The model only writes the sentence; every number
in it goes through the figure guard [NV, proposal using existing code].

## 5. Template and skill sharing

- Brand as tokens: DTCG Format Module 2025.10 is the first stable design-token spec (theming,
  multi-brand, aliases, P3/Oklch colour); Style Dictionary, Tokens Studio, Terrazzo are reference
  tools [V]. Map pack JSON and learned style.json to it; keep layout patterns as a separate file.
- Copilot's model to copy: official brand kits run by brand managers, a strict adherence switch
  users cannot override, skills uploaded per kit [V]. Hub equivalent: a curator role, a "house"
  flag on approved skills, and a client that cannot override the house pack in strict mode [NV].
- Fingerprint for dedupe: per slide, tokens of archetype plus element kind and box quantised to a
  12x6 grid, plus chart kinds; MinHash 128 permutations, LSH at Jaccard 0.8 (`datasketch==2.0.0`,
  MIT [V]) [method V on titles; layout use NV]. Never ship thumbnails; perceptual hashes
  (`imagehash==4.3.2`, BSD [V]) only on the laptop.
- Transport: Cloudflare Tunnel with Access "Service Auth" policy; each client gets its own
  service token (Client ID and Secret headers, expiry default one year, rotate with grace period,
  disable or delete) [V]. Signed skill bundles with a content hash so a pulled skill can be checked
  by `check_skill` again on arrival [NV, proposal].

## 6. Sources (opened 2026-12-07 unless noted)

- Repo: CLAUDE.md, docs/STUDIO.md, docs/RESEARCH-STUDIO.md, docs/history/STATUS-2026-12-03.md, deck_engine/studio/{trace,learn,privacy,notes,app}.py, requirements.txt
- PyPI JSON for every package version and licence: https://pypi.org/pypi/<name>/json (rapidocr, onnxruntime, onnxruntime-cann, rapid-table, rapid-layout, paddleocr, paddlepaddle, mineru, docling, marker-pdf, olmocr, unstructured, surya-ocr, pymupdf, pymupdf4llm, pypdfium2, funasr, faster-whisper, presidio-analyzer, datasketch, imagehash)
- RapidOCR README: https://raw.githubusercontent.com/RapidAI/RapidOCR/main/README.md
- RapidOCR engines: https://rapidai.github.io/RapidOCRDocs/main/install_usage/rapidocr/how_to_use_infer_engine.md
- RapidOCR usage: https://rapidai.github.io/RapidOCRDocs/main/install_usage/rapidocr/usage.md
- PaddleOCR docs: https://www.paddleocr.ai/v3.7.0/en/index.html and https://www.paddleocr.ai/v3.7.0/index.html
- dots.mocr card: https://huggingface.co/rednote-hilab/dots.mocr/blob/main/README.md
- MinerU licence note (secondary): https://qiita.com/kai_kou/items/5895061d4aed6d7b2864
- Gamma export: https://help.gamma.app/en/articles/8022861-how-do-i-export-my-gamma
- Gamma export differences: https://help.gamma.app/en/articles/15939201-why-doesn-t-my-exported-pdf-or-powerpoint-match-what-i-see-in-gamma
- Gamma idea board: https://ideas.gamma.app/ideas/p/fully-editable-powerpoint-export-title-subtitle-all-text-graphics-speaker-notes
- Copilot branding: https://support.microsoft.com/office/use-your-organization-s-branding-with-copilot-in-powerpoint-c8bc6df5-37ed-4398-8b90-f78a8fdcf9bb
- Copilot brand skills: https://support.microsoft.com/powerpoint/copilot/brand-skill-support-copilot-powerpoint
- Copilot brand kits: https://adoption.microsoft.com/copilot/brand-kits/
- Kimi PPT guide: https://www.kimi.com/academy/slides-intro ; troubleshooting: https://www.kimi.com/zh-cn/help/ppt/ppt-troubleshooting
- Tome shutdown: https://www.chatslide.ai/articles/tome-ai-shut-down-what-happened
- AiPPT private deployment (promo): https://m.tech.china.com/mtz/touzi/2026/0513/233294.html
- AI PPT roundup (promo, low weight): https://www.bilibili.com/read/cv47602914
- 小艺 Work: https://tech.ifeng.com/c/8xFKTEehaKI ; Huawei x WPS: https://tech.ifeng.com/c/8qPeonfBrCy
- Huawei ISDP: https://e.huawei.com/en/solutions/services/software-service/isdp
- AutoCommenter: https://arxiv.org/html/2405.13565v1
- Google ML code review edits: https://research.google/blog/resolving-code-review-comments-with-ml/
- SageMaker shadow tests: https://aws.amazon.com/blogs/aws/new-for-amazon-sagemaker-perform-shadow-tests-to-compare-inference-performance-between-ml-model-variants
- Who Validates the Validators: https://arxiv.org/abs/2404.12272
- Judging LLM-as-a-Judge: https://arxiv.org/abs/2306.05685
- GB/T-Bench: https://arxiv.org/pdf/2608.06312
- Stage-gate: https://asana.com/resources/stage-gate-process
- DTCG stable: https://w3.org/community/design-tokens/2025/10/28/design-tokens-specification-reaches-first-stable-version/ ; https://www.designtokens.org/tr/2025.10/
- MinHash LSH: https://yorko.github.io/2023/practical-near-dup-detection
- Cloudflare service tokens: https://developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/
- Presidio custom recognizers: https://microsoft.github.io/presidio/samples/python/customizing_presidio_analyzer
- Not opened (fetch failed): Canva brand template locks, W3C format module full text, MinerU LICENSE.md.
