# Lanes: templates, intake, gates

Three lanes sit on top of the studio. This file is the contract between them: shared names, file
places and record shapes. Change it only together with every lane that reads it.

Security line (all lanes): company content stays on the user's laptop or the company intranet.
Only structure (geometry, counts, colours, fonts, page-type names, label enums), code and rules may
leave. Company content goes only to an intranet model (provider `ascend`, the Ascend Model Plaza)
or the user's own laptop; public providers (DeepSeek, Qwen) are for public content and tests.

## Store

`STORE = DECK_STUDIO_STORE or ~/.deck-studio` (same as the studio).

| Lane | Folder | What |
|------|--------|------|
| templates | `STORE/skills/` | structure skills the deck call already reads (house style) |
| templates | `STORE/hub/` | pulled hub packs and the last manifest |
| templates | `STORE/contrib/` | skills this user exported, waiting to upload |
| intake | `STORE/intake/catalog.jsonl` | one record per received file (below) |
| intake | `STORE/intake/text/<id>.md` | masked text of the file |
| intake | `STORE/intake/log.jsonl` | one line per action (who, when, what, labels), for reports |
| gates | `STORE/gates/` | gate results, shadow-mode verdicts, human verdicts |

## Artifact keys (shared vocabulary)

Intake maps a document to one artifact key; gates name the artifacts each review point needs.

| key | zh | examples |
|-----|----|----------|
| `boq` | BOQ / 配置清单 | bill of quantities |
| `site_survey` | 工勘报告 | site survey report |
| `delivery_plan` | 交付计划 / 里程碑 | plan, milestones, Gantt |
| `risk_register` | 风险清单 | risks and mitigations |
| `sow` | 客户需求 / SOW | scope of work, requirements |
| `design` | 方案设计 (HLD / LLD) | solution design, network design |
| `meeting_minutes` | 会议纪要 | minutes, action items |
| `weekly_report` | 周报 / 日报 | weekly or daily report |
| `po_pack` | PO 材料 | purchase order pack |
| `dtrb_pack` | DTRB 材料 | delivery technical review deck |
| `acceptance` | 验收 (PAC / FAC) | acceptance certificate, test report |
| `work_log` | 作业记录 | work activity log (AI work replication kit) |
| `other` | 其他 | anything else |

## Catalog record (`STORE/intake/catalog.jsonl`, one JSON object per line)

```
{"id": "<first 16 hex of sha256(file bytes)>", "file": "<original name>", "received": "<ISO 8601>",
 "uploader": "<uploader id or null>", "region": null, "dept": null, "team": null, "role": null,
 "doc_type": "<doc type key>", "artifact": "<artifact key>", "confidence": 0.0,
 "project": "<project key or null>", "task": "<task id or null>",
 "text": "intake/text/<id>.md", "ocr": {"tier": 0, "pages": 0, "low_conf_pages": []},
 "masked": {"<kind>": 0}, "secrecy": "internal",
 "status": "filed | ask | confirmed", "ask": "<question when status is ask, else null>"}
```

`confidence` is 0 to 1. Below `INTAKE_ASK_BELOW` (default 0.6) the status is `ask`. A later record with
the same `id` replaces the earlier one (a confirmation is a new line).

## Huawei-KB connector (team library on the NAS)

`studio/kb.py`, read only. The KB is the DropConvert hub on the NAS (founder decision 8 Dec 2026:
full files stored there, library reachable on Tailscale only, upload page public behind Cloudflare
Access). The hub never serves an original: only masked text, profiles and scores.

- Settings: DECK_STUDIO_KB_URL and DECK_STUDIO_KB_TOKEN (environment or ~/.deck-studio/.env).
- Routes: GET /api/kb/status, GET /api/kb/search?q=, POST /api/projects/{pid}/refs/kb?item=ID.
- A KB deck becomes a reference with kind "kb" and source "Huawei-KB": per-slide title, kind and
  meaning, palette, fonts, aspect, tone, work type and score. No slide pictures. The understanding
  step reads it through refs.facts_text, so copy mode works unchanged.
- Local files and local reference decks are untouched. The studio shows KB decks with a red
  "Huawei-KB" tag so the two are never mixed up.
- Tests: tests/test_kb.py (stand-in hub with fictional data).
