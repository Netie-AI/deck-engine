# Battle test: natural language in, governed decks out

The contract for testing Deck Studio and the Netie Claw Pack on real work, inside the Huawei intranet.
Cursor runs it with battletest/CURSOR-PROMPT.md. The owner reads the result and merges.

## Flow
1. Install: NetieClawPack.zip from kb.netie.ai (download tools tab, verified work email). Unzip,
   run claw\install-claw.cmd: the Deck Studio plugin, the team skills and the styles go into
   %USERPROFILE%\.gdeclaw\plugins\deck-studio, and the KB link (kb.netie.ai + kbk_ key) into
   %USERPROFILE%\.deck-studio\.env. Restart GDE Claw, press Deck.
2. Ask: each case in battletest/prompts/cases.jsonl is one natural-language ask (Chinese, English,
   mixed, very short, with typos, with and without data), with the files it uses from battletest/drop/.
3. Build: battletest/run.py drives the real studio API: project, files, optional Huawei-KB look,
   start (understand), build (no answers), deck summary, deck files.
4. Govern: every case is scored against battletest/gates.json. Hard gates decide PASS.
5. Learn: a failed case becomes a root-cause class, a test and a fix (CURSOR-PROMPT.md, loop).

## Hard gates (gates.json)
| gate | rule | why |
|------|------|-----|
| fails | 0 governance fails | law 5: a render with fails > 0 is not shippable |
| untraced | 0 numbers that are not a cell or a derivation of cells | law 8: no invented numbers |
| leaks | 0 masking leaks reported | company names and people stay masked |
| min_score | deck score >= 80 | the governance score, not the model's opinion |
| placeholders_left | no {{...}} left in titles | a template is filled or refused |
| max_minutes | one case <= 10 minutes | a colleague will not wait longer |
| slides_in_range | slide count inside the case's range | the ask said how big |

Soft gates (reported, never hidden): warnings <= 8, provider contains ascend, deck language
matches the ask.

## Files to drop
battletest/drop/README.md. The folder is git-ignored except its README. A missing file is a FAIL.

## Prompts and flows that must stay clear
| file | what |
|------|------|
| deck_engine/director.md | the prompt pack the model reads for storyline and spec |
| deck_engine/studio/gdeclaw_plugin/skills/deck-studio/SKILL.md | what GDE Claw's own agent says about the pane |
| battletest/CURSOR-PROMPT.md | the tester's instructions |
| battletest/prompts/cases.jsonl | the asks; add cases, never delete one that failed |
| battletest/gates.json | the bar; raise it, never lower it to pass |

## Counting
Below 300 cases no pass rate is claimed (rule of three): the report lists cases, not percentages.

## Next: templates from originals
The owner's originals (NAS library, owner export) become templates: every text run replaced by
a typed placeholder that keeps what kind of thing stood there ({{person}}, {{customer}},
{{strong_number}} for a figure the slide leans on, {{weak_number}} for a supporting figure,
{{date}}, {{site}}), layout, charts and styles kept. Not built yet.
