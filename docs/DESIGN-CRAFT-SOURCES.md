# SOURCES (fetched 13 Dec 2026, SGT)

IDs match the [S#] citations in SPEC.md. "Read" = the page or file text was fetched and read in full or in the cited part. "Snippet" = only a search-result excerpt was seen. Nothing is cited from a page that failed to load.

## A. Agent skills and design guides (downloaded to design-craft/skills/ where the licence allows)

| ID | Source | URL | Licence | Status / what was used |
|---|---|---|---|---|
| S1 | anthropics/skills frontend-design | https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md | Apache-2.0 (folder LICENSE.txt; repo README says "open source (Apache 2.0)") | Read in full. Non-default aesthetic choices; the list of "AI tells" (single-word accent, tracked caps eyebrow, numbered markers without sequence, one radius everywhere, same soft shadow, gradient washes); type-led design; restraint. Saved: skills/anthropic/frontend-design/ |
| S2 | anthropics/skills canvas-design | https://github.com/anthropics/skills/blob/main/skills/canvas-design/SKILL.md | Apache-2.0 | Read in full. Craft framing, minimal text, nothing falls off the page or overlaps, systematic marks. Saved: skills/anthropic/canvas-design/ |
| S3 | anthropics/skills pptx | https://github.com/anthropics/skills/blob/main/skills/pptx/SKILL.md | Apache-2.0 (LICENSE.txt in the folder is the Apache text; README groups pptx under "open source (Apache 2.0)") | Read the Design Ideas, Typography, Spacing, Avoid and QA sections. Dominance 60-70%, one motif, size table, 0.5 in margins, no accent lines or stripes, no cream default, PowerPoint font-safety. Saved: skills/anthropic/pptx/ (SKILL.md and LICENSE only; its scripts were not needed) |
| S4 | anthropics/skills theme-factory | https://github.com/anthropics/skills/tree/main/skills/theme-factory | Apache-2.0 | Read SKILL.md and 3 themes. Pattern: named theme = 4 hex colours + header/body fonts. Saved: skills/anthropic/theme-factory/ (10 theme .md files; theme-showcase.pdf not saved) |
| S5 | anthropics/skills brand-guidelines | https://github.com/anthropics/skills/tree/main/skills/brand-guidelines | Apache-2.0 | Read. Token-style brand skill (Poppins/Lora). Saved but not used for numbers. skills/anthropic/brand-guidelines/ |
| (S2b) | anthropics/skills algorithmic-art | https://github.com/anthropics/skills/tree/main/skills/algorithmic-art | Apache-2.0 | Saved for generative backgrounds (seeded randomness) but not read in depth. skills/anthropic/algorithmic-art/ |
| S6 | vercel-labs/agent-skills web-design-guidelines | https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/SKILL.md ; rules: https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/references/command.md | MIT per the repo README ("## License MIT"); no LICENSE file was found at the repo root (404), so confirm before redistributing | Read the rules file. Used: tabular-nums, text-wrap balance, curly quotes, empty-state handling. Saved: skills/vercel-web-design-guidelines/ |
| S7 | nextlevelbuilder/ui-ux-pro-max-skill | https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/.claude/skills/ui-ux-pro-max/SKILL.md | MIT (LICENSE fetched) | Read SKILL.md; its databases (styles, palettes, 74 font pairings, 25 chart types) were not downloaded. Used: contrast 4.5:1, no emoji icons, density sliders. Saved: skills/ui-ux-pro-max/ |
| S8 | noskillish/slides deck-system | https://github.com/noskillish/slides/blob/main/plugins/slides/skills/deck-system/SKILL.md | MIT (LICENSE fetched) | Read the first third (tokens, headline pattern, component list). Used: "bold anchor + dim extension" headline. Saved: skills/noskillish-deck-system/ |
| S9 | bmad-labs/skills slide-maker | https://github.com/bmad-labs/skills/blob/main/skills/slide-maker/SKILL.md | MIT (LICENSE fetched) | Downloaded only; no rule taken from it. Saved: skills/bmad-slide-maker/ |
| S10 | ShivaPrasadNayak/brief-to-design-skill | https://github.com/ShivaPrasadNayak/brief-to-design-skill ; https://github.com/ShivaPrasadNayak/brief-to-design-skill/blob/main/skills/brief-to-design/references/layout-type.md | MIT (LICENSE fetched) | Read SKILL.md header and references/layout-type.md. Used: hierarchy ratios, composition library, deck rhythm, min slide sizes (body 24 px, caption 18 px at 1920), type rules. Also saved references/quality-bar.md and scripts/contrast.py (not read in full). Saved: skills/brief-to-design/ |

## B. Design-craft references

| ID | Source | URL | Licence / note | Used for |
|---|---|---|---|---|
| S11 | Joel Sleppy, "Notes on Refactoring UI" (reader notes on the book by Adam Wathan and Steve Schoger) | https://www.joelsleppy.com/blog/notes-on-refactoring-ui/ | Third-party notes; facts and rules only, no text copied. Book: https://refactoringui.com/ | hierarchy, shadow system of 5 levels, tight shadow fades with elevation, overlay and colourise for text on images, letter-spacing ranges, line length, group spacing |
| S12 | Josh W. Comeau, "Designing Beautiful Shadows in CSS" | https://www.joshwcomeau.com/css/designing-shadows/ | Article; rules only | one light source, same offset ratio, offset/blur grow and opacity falls with elevation, layered shadows, colour-matched shadows |
| S13 | Material Design 3, Elevation | https://m3.material.io/styles/elevation/applying-elevation | Google docs; facts only | six levels 0 to +5, resting 0 to 3 and 4 to 5 for interaction, tone/shadow/scrim depiction |
| S14 | ExpressiveCSS, State layers (Material 3 tokens) | https://www.expressivecss.com/state-layers.html | third-party summary of M3 tokens | state-layer opacities 0.08 hover, 0.10 focus/pressed, 0.16 dragged |
| S15 | MDN, backdrop-filter | https://developer.mozilla.org/en-US/docs/Web/CSS/backdrop-filter | CC-BY-SA | blur/saturate syntax; backdrop-root rule (opacity, filter, mask, clip-path, mix-blend-mode ancestors) |
| S26 | Microsoft Learn, Acrylic material | https://learn.microsoft.com/en-us/windows/apps/design/style/acrylic | Microsoft docs; facts only | avoid layering several acrylic surfaces; no edge-to-edge acrylic (seam) |
| S16 | Umbrex, "Design Principles for McKinsey Quantitative Charts" | https://umbrex.com/resources/the-busy-consultants-guide-to-quantitative-charts/design-principles-for-mckinsey-quantitative-charts/ | third-party; paraphrased | "a chart is a sentence", cover-the-data test, remove-one-element test, chart decision tree |
| S17 | think-cell, "7 steps for creating great PowerPoint presentations" | https://www.thinkcell.com/en/blog/7-steps-to-building-a-compelling-powerpoint-presentation | vendor blog | one idea per slide, action titles, layout as columns and rows |
| S19 | Slideworks, "How McKinsey consultants make presentations" | https://slideworks.io/resources/how-mckinsey-consultants-make-presentations | third-party | action title anatomy; nothing in the title that is not in the body |
| S20 | Made Good Designs, "Noto Sans SC font pairings" (13 Nov 2026) | https://madegooddesigns.com/noto-sans-sc-font-pairings/ | third-party | variable axis 100-900, no italics, pairings with Noto Serif SC and Inter |
| S18 | Made Good Designs, "Chinese font pairings" | https://madegooddesigns.com/chinese-font-pairings/ | third-party | read for context; not cited |
| S21 | Google Fonts, Noto Sans Simplified Chinese; google/fonts OFL texts | https://fonts.google.com/noto/specimen/Noto+Sans+SC ; https://github.com/google/fonts/blob/main/ofl/notosanssc/OFL.txt | SIL OFL 1.1 (search snippet of the specimen page; OFL files returned HTTP 200) | licence of the font families |
| S22 | ProFigma, "SVG wave divider tutorial" | https://profigma.com/svg-wave-divider-tutorial/ | third-party | wave fill colour equals next section; preserveAspectRatio none; 2 to 3 layers each a little more transparent; flip with scaleY(-1) |
| S23 | Empire UI, "Organic shapes in CSS" | https://empire-ui.com/blog/organic-shapes-css | third-party | 8-value border-radius blobs; clip-path vs drop-shadow; restraint |
| S24 | MDN, SVG d attribute (path commands) | https://developer.mozilla.org/en-US/docs/Web/SVG/Reference/Attribute/d | CC-BY-SA | arc flags (large-arc, sweep), cubic and quadratic curves |
| S25 | MDN, mix-blend-mode | https://developer.mozilla.org/en-US/docs/Web/CSS/mix-blend-mode | CC-BY-SA | multiply and soft-light for Venn and photo grade |

## C. Fonts (all SIL Open Font License 1.1, checked at raw.githubusercontent.com/google/fonts/main/ofl/<family>/OFL.txt returned HTTP 200)

Inter (ofl/inter), Barlow and Barlow Condensed (ofl/barlow, ofl/barlowcondensed), Noto Sans SC (ofl/notosanssc), Noto Serif SC (ofl/notoserifsc), Source Serif 4 (ofl/sourceserif4), Manrope (ofl/manrope), DM Sans (ofl/dmsans), Plus Jakarta Sans (ofl/plusjakartasans), Space Grotesk (ofl/spacegrotesk), Instrument Serif (ofl/instrumentserif), Fraunces (ofl/fraunces), Noto Serif Display (ofl/notoserifdisplay).
Variable files were downloaded from https://github.com/google/fonts/raw/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf and https://github.com/google/fonts/raw/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf; axes read with fontTools: Noto Sans SC wght 100-900, Noto Serif SC wght 200-900. LXGW WenKai was tried and its OFL.txt path returned 404 under ofl/lxgwwenkai, so it is not recommended.

## D. Tried and not used

| Page | Result |
|---|---|
| Duarte Slide:ology page (https://www.duarte.com/resources/books/slide-ology/) | HTTP 404, nothing cited |
| Apple Human Interface Guidelines, Typography (https://developer.apple.com/design/human-interface-guidelines/typography) | page returned no text (script-rendered); nothing cited. Apple keynote-style typography is represented only through the generic rules in S1, S10, S11 |
| think-cell "PowerPoint Best Practices" PDF | redirected to a marketing page; replaced by S17 |
| M3 elevation dp values (0, 1, 3, 6, 8, 12 dp) | seen only in a third-party spec snippet (kyra-labs/m3exp-web FOUNDATIONS_SPEC.md); not used for any number in SPEC.md. Our shadow scale is our own design informed by S11, S12 and S13 |

## E. Internal inputs (private; not for publication)

Previews: (private path) preset-02-pitch-light.png. Reference library: (private path) (huawei-dense/, pitch-light/, catalogue.md, archetypes.md, styles.md, online-styles.md). PR #106 code read from https://github.com/Netie-AI/deck-engine (branch cursor/visual-icons-images-presets-c9da): deck_engine/packs/huawei-dense.json, pitch-light.json, archetypes.py, critic.py, pptx_out.py. Measurements were computed from these files with Pillow and numpy; no template image is copied into any file in design-craft/.
