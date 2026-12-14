# deck-engine design-craft spec (v1, 13 Dec 2026, SGT)

Audience: the coding agent that implements this in Netie-AI/deck-engine on top of PR #106
(branch `cursor/visual-icons-images-presets-c9da`). Scope: presets `huawei-dense` and `pitch-light` first, then the
other 12 presets reuse the tokens, primitives and checks. Canvas is 1920x1080 px (1 px = 0.5 pt on a 13.333 in slide).
Everything below is a number, a formula or a runnable check. Source IDs like [S11] point to SOURCES.md.

**Hard constraints (unchanged):** the purchased template images in `style-library/` are private. This spec describes them in
our own words only, copies no artwork, text, watermark or brand mark, and nothing under `design-craft/` is to be committed to the
public repo except what section 13 lists. Netie figures stay the four approved ones (75 roles, 410 repeat tasks, 85% lower cost,
200 people's worth of work). Huawei is never named in slide content.

Files delivered with this spec (all under the private design-craft folder (contents inlined below where needed)):

| File | What it is |
|---|---|
| `SPEC.md` | this document |
| `SOURCES.md` | every URL used, what was taken from it, its licence |
| `reference/primitives.py` | 39 SVG primitives as pure functions (section 9). Rendered and XML-validated. Port 1:1 to `deck_engine/shapes.py` |
| `reference/gallery.py`, `gallery.png` | renders all 39 so you can compare your port pixel by pixel |
| `reference/qa_checks.py` | runnable reference code for the measurable checks (section 12) |
| `reference/font-specimen.png` | current vs proposed type, rendered in Chrome with the real fonts |
| `skills/` | external skill files downloaded under their licences (section 14) |

---

## 1. Top 10 fixes (ranked by how much ugliness each removes)

1. **Ship the fonts; never trust system names.** `pitch-light` asks for "Noto Serif SC, Source Serif 4, Liberation Serif". Chrome does exact-family matching, finds none of the first two, and lands on Liberation Serif, which is Times New Roman. That is the "bad font" on every pitch title (see `reference/font-specimen.png`, left column). The box only has Regular and Bold of Noto CJK, so CJK weight 800/900 is faked. Fix: vendor Inter, Noto Sans SC, Noto Serif SC and Barlow as woff2 (all SIL OFL), load them with `@font-face`, and add the `font_fallback` gate (section 12). Section 3.
2. **Make type about 1.4x larger.** Reference body text measures a line pitch of 37 to 40 px (about 26 to 29 px type); ours is 18 px. Reference titles measure about 49 px ink height (about 54 to 58 px type); ours is 42 px. Small text in big cards is the main reason the cards look "empty and sloppy". New scale: dense title 56 / body 26 / chip 22 / micro 18; pitch title 72 / body 30. Section 3.4.
3. **Fix the empty-highlight bug.** `pitch-light` slide 7 and `huawei-dense` slide 6 print titles with holes ("scope a [blank], or partner to scale across [blank]"; "Engineer-led delivery in [blank], backed by ..."). The highlighted words are rendered as empty or invisible spans (dark on dark). Block render when any span's text is empty or any title's rendered text differs from the spec text. Section 12, check C5.
4. **Stop distributing card content with space-between.** `huawei-dense` slides 3 and 6 spread 1 to 3 short rows over a 650 px card, leaving 40 to 60% of every card blank. Rows must be content-sized and top-packed; leftover height gets a viz band (ring, sparkline, KPI) or the card shrinks. Rule: content fills at least 80% of a card's inner height (check C9). Sections 10.0 and D1.
5. **Replace outline icons in plain circles with icon plates.** The references use filled, glossy, 2.5D glyphs on gradient plates with a soft shadow, at 64 to 96 px. Ours are 2 px Lucide outlines at 24 to 40 px. Spec: gradient squircle plate + inner highlight + e2 shadow + duotone glyph. Section 8.
6. **Build real depth: a 5-layer z-model, 5 elevation tokens and glass tokens.** Today every card sits on one flat layer with the same pale shadow. Spec: section 5 (shadows), section 4.3 (glass), section 7.2 (z-layers, overhanging badges, 12 to 24 px tucks).
7. **Use bleeding curves.** The references are full of circles cut by the slide edge, wave bands, wavy masks, swooshes and halo discs behind content. Ours has none: every box is a rectangle with the same 10 to 14 px radius. Rule: at least 2 bleed or curve devices per slide, and no "tangent" shapes that almost touch an edge. Section 7.
8. **Draw the structure instead of tiling cards.** The references show the idea as a drawn object: strategy house, 3D podium tiers, hub-and-spoke, chevron flow, rings, funnel, pyramid, stairs. Ours is a grid of text cards. Use the 39 primitives in section 9; each archetype recipe in section 10 names which ones.
9. **Impose the grid.** 12 columns, fixed margin/gutter, an 8 px baseline, one radius scale, one gap scale. Dense: margin 44, gutter 16, column 138. Pitch: margin 108, gutter 24, column 120. At most 14 distinct left edges per dense slide. Section 6.
10. **Fix the critic, because it is measuring the wrong thing.** `flat_area` uses RGB std under 3.5, so a faint dot-grid texture makes an empty card count as "full" (`huawei-dense` slide 3 scores 0.30 flat but reads about 50% blank). Replace with the ink-free-cell and largest-empty-rectangle checks, and add font fallback, empty span, text-over-image contrast, text collision, tangent bleed and card fill. Section 12.

---

## 3. Typography

### 3.1 Research digest (what the sources actually say)

| Rule | Source |
|---|---|
| One family or two; if two, make them clearly distinct; avoid the default AI-looking treatments: accent on one word only, tracked all-caps eyebrows everywhere, numbered markers where there is no sequence | [S1] |
| Title 36 pt+ against 14 to 16 pt body, captions 10 to 12 pt; left-align body, centre only titles; do not end titles with a period; do not drift title position between slides of one type | [S3] |
| Headline pattern "bold anchor + dim extension" (weight 500 plus weight 300 in a muted colour) is a clean alternative to one-word colour accents | [S8] |
| Hierarchy by size + weight + colour; de-emphasise instead of emphasising; muted greys should share the hue of the background; headlines tighter (down to -0.05em for general-purpose fonts), all-caps looser (+0.05em); popular fonts with many weights | [S11] |
| Noto Sans SC is a variable font with a weight axis 100 to 900, no italics, OFL, best as body/interface; headings in 600 to 700 pair with Noto Serif SC; Inter handles Latin in mixed text | [S20] [S21] |
| `font-variant-numeric: tabular-nums` for number columns; `text-wrap: balance` on headings; curly quotes; non-breaking spaces; handle empty strings | [S6] |
| Action titles: one idea per slide, a full-sentence takeaway; nothing in the title that is not in the body and vice versa | [S17] [S19] |
| Chart: "a chart is a sentence"; if you cover the data and read only the title you still get the point | [S16] |

### 3.2 Font families (all SIL Open Font License 1.1, from google/fonts)

| Role | Family | Axis / weights to ship | Why |
|---|---|---|---|
| Sans, Latin (default for both presets) | **Inter** (variable, wght 100-900, opsz 14-32) | 500, 600, 700, 800 | neutral, tall x-height (1118/2048 = 0.546 em), tabular figures; already installed on the box |
| Sans, CJK | **Noto Sans SC** (variable, wght 100-900) | 500, 700, 900 | the OFL equivalent of the black-weight CJK sans in the Huawei-style references; verified axis 100 to 900, cap height 0.733 em, x-height 0.543 em, upm 1000 |
| Numerals / KPI | **Barlow** (and Barlow Condensed for gold hero numbers) | 700, 800 (Condensed 600) | narrow, tall figures; matches the reference KPI look; already in the pack |
| Serif display (pitch only) | **Noto Serif SC** (variable, wght 200-900; Latin glyphs are Source Serif-like) | 700, 800 | verified: renders as a proper high-contrast serif, not Times. Use it for Latin too, so Latin and CJK titles match |

Alternatives (checked present in google/fonts under OFL, use only when a deck needs a distinct personality): Manrope or Plus Jakarta Sans
(geometric Latin sans, pair with Noto Sans SC), DM Sans, Space Grotesk (tech), Instrument Serif or Fraunces (editorial Latin display),
Source Serif 4 (text serif). **Never more than 3 families on a slide** (sans, numerals, and serif only on pitch titles) and no other CJK families.
Do not use MiSans, HarmonyOS Sans, Alibaba PuHuiTi or any Huawei font: their licences are not OFL.

### 3.3 Loading (the fix for fallback)

1. Put variable TTFs in `deck_engine/assets/fonts/` and subset to woff2 at build time (measured on this box with `pyftsubset`, keeping the full weight axis):

```bash
# GB2312 level 1+2 (7,473 incl. ASCII + common punctuation) -> NotoSansSC 2.0 MB, NotoSerifSC 2.7 MB as woff2
pyftsubset NotoSansSC[wght].ttf  --text-file=gb2312.txt --flavor=woff2 --layout-features='*' --output-file=NotoSansSC-gb2312.woff2
pyftsubset NotoSerifSC[wght].ttf --text-file=gb2312.txt --flavor=woff2 --layout-features='*' --output-file=NotoSerifSC-gb2312.woff2
# add U+00A0-017F (Latin-1 + Latin Extended-A) to gb2312.txt so names like Jose or Dr. Tan with diacritics render
# fallback for characters outside GB2312: keep the full TTFs as a second @font-face (unicode-range) and lazy load
```

2. Declare them with `@font-face` using distinct private family names so Chrome cannot fall through to a system font silently:

```css
@font-face{font-family:"DE Sans CJK";src:url(fonts/NotoSansSC-gb2312.woff2) format("woff2");font-weight:100 900;font-display:block}
@font-face{font-family:"DE Serif CJK";src:url(fonts/NotoSerifSC-gb2312.woff2) format("woff2");font-weight:200 900;font-display:block}
@font-face{font-family:"DE Sans";src:url(fonts/Inter-var.woff2) format("woff2");font-weight:100 900;font-display:block}
@font-face{font-family:"DE Num";src:url(fonts/Barlow-700.woff2) format("woff2");font-weight:700;font-display:block}
@font-face{font-family:"DE Num";src:url(fonts/Barlow-800.woff2) format("woff2");font-weight:800;font-display:block}
:root{--f-sans:"DE Sans","DE Sans CJK",sans-serif;--f-serif:"DE Serif CJK",serif;--f-num:"DE Num","DE Sans",sans-serif}
```

3. Before screenshots wait for `await document.fonts.ready` and assert `document.fonts.check('800 56px "DE Sans"')` for every family used.
4. CJK text uses `lang="zh-Hans"`, `line-break: strict`, `word-break: keep-all` is NOT used (it blocks CJK wrapping); use `text-wrap: balance` on titles.
5. PPTX: keep the fonts as names in the file (`DE Sans` is not installed on a viewer's machine, so write `Inter` / `Noto Sans SC` / `Noto Serif SC` / `Barlow` as the run typefaces and keep `office_latin` = Arial and `office_ea` = Microsoft YaHei as the theme fallbacks). Leave 6% extra width slack on every text frame: Inter is wider than Arial. Record the substitution in `pptx_fallbacks`.

### 3.4 Type scale (px on 1920x1080; pt = px / 2)

Ratio is not a single modular ratio: sizes are chosen to hit measured reference sizes, then snapped to the 8 px baseline (line boxes are multiples of 4). Every text node must use a size from its preset's table (check C3).

**huawei-dense**

| Role | Family | Weight | Size | Line-height | Tracking | Rules |
|---|---|---|---|---|---|---|
| display (cover) | sans | 900 | 104 | 1.05 | -0.02em | max 3 lines |
| title (action title) | sans | 800 Latin / 900 CJK | 56 (one line) / 48 (two lines) | 1.15 | -0.01em Latin, 0 CJK | max 2 lines, balanced (`text-wrap: balance`); highlight a phrase with colour and weight +100 (see 3.5) |
| kicker / section tag | sans | 700 | 20 | 1.0 | +0.04em (Latin caps only) | pill 40 px tall, one per slide |
| card header band | sans | 800 | 30 | 1.2 | 0 | white on red, 72 px band |
| card title (h3) | sans | 800 | 32 | 1.25 | -0.005em | max 2 lines |
| body | sans | 500 | 26 | 1.45 Latin / 1.55 CJK | 0 | min 2 lines per row to look intentional |
| chip / table cell | sans | 600 | 22 | 1.3 | 0 | |
| micro (tags, captions) | sans | 600 | 18 | 1.25 | +0.02em | hard floor for dense |
| source / footnote | sans | 500 | 16 | 1.2 | 0 | only the footer line, 60% ink |
| KPI hero | num | 800 | 96 | 1.0 | -0.01em | tabular-nums |
| KPI large / medium | num | 800 | 64 / 44 | 1.0 | 0 | |
| KPI unit | sans | 600 | 28 | 1.0 | 0 | baseline-aligned to the numeral |
| badge number | num | 800 | 28 | 1.0 | 0 | |

**pitch-light**

| Role | Family | Weight | Size | Line-height | Tracking | Rules |
|---|---|---|---|---|---|---|
| display (cover) | serif | 800 | 120 | 1.04 | -0.015em Latin; +0.04em CJK allowed | max 3 lines, colour #1E3557 or white on sky |
| title | serif | 800 | 72 | 1.12 | -0.01em | max 2 lines |
| gold hero numeral | num (Barlow Condensed) | 600 | 160 | 0.95 | 0 | gradient fill (section 4.1) |
| ghost numeral (watermark) | num | 900 | 320 | 0.9 | -0.02em | alpha 0.10 and behind everything, never behind text |
| h3 | sans | 700 | 40 | 1.2 | -0.005em | |
| body | sans | 500 | 30 | 1.5 | 0 | max 2 lines on a tile, max 4 in a panel |
| caption | sans | 500 | 24 | 1.4 | 0 | hard floor for pitch 22 |
| eyebrow | sans | 700 | 22 | 1.0 | +0.12em caps | only when it encodes a section number, per [S1] |
| source | sans | 500 | 18 | 1.2 | 0 | |

Ratios the critic checks (C18): title / body >= 1.8 on dense (two-line 48/26 = 1.85, one-line 2.15) and >= 2.3 on pitch (72/30 = 2.4); KPI hero / body >= 3.5. The brief-to-design skill gives the same direction: title >= 2.2x body, hero >= 2x title [S10].

### 3.5 Emphasis rules

1. Highlight a whole phrase (3 to 6 words) of the action title, not a single word [S1]. Colour = accent, weight +100.
2. Alternative for pitch: "anchor + dim" pattern, first clause weight 800 full ink, second clause weight 500 at ink alpha 0.62 [S8].
3. Highlight spans must contain text (check C5) and must reach contrast 4.5:1 on the real background, including on photos.
4. Latin titles: sentence case, no trailing period [S3]. CJK titles: no 。 at the end.
5. At most 4 weights and 7 distinct sizes per slide (check C4).

---

## 4. Colour, transparency, gradients

### 4.1 Palettes (CSS custom properties; keep the preset JSON in sync)

**huawei-dense (red system, optional blue variant for "platform" slides)**

| Token | Hex | Use |
|---|---|---|
| `--paper` | #FBF7F6 | slide background (optionally gradient #FFFFFF -> #FBEDEB top to bottom) |
| `--r-50` / `--r-100` / `--r-200` / `--r-300` | #FDF4F3 / #F9EEED / #F3D9D6 / #E7B9B7 | washes, row fills, borders, tracks |
| `--r-400` / `--r-500` | #D46A60 / #C0443A | secondary fills, chart series 2 |
| `--r-600` | #A83B33 | primary red (headers, hero numerals, rings). White on it = 6.29:1 |
| `--r-700` / `--r-800` / `--r-900` | #8F2F28 / #86241C / #5E1712 | band gradient end, 3D side faces, shadow colour |
| `--signal` | #C7000B | one accent per slide at most (delta arrows, "VS") |
| `--gold-300` / `--gold-500` / `--gold-700` | #F8D77B / #D8A44A / #9C6B19 | STEP labels on red, highlight chips, KPI deltas |
| `--ink` / `--ink-2` / `--muted` | #221E1F / #3A3536 / #595556 | text (never pure black) |
| `--line` | #E4BFBD | card borders when no shadow |
| Blue variant `--b-50` ... `--b-900` | #EAF1FB, #CFE0F6, #9FC1EA, #5E93D6, #2F66B8, #1F4C94, #153A73 | "platform/architecture" slides (the references switch to blue for these) |

Distribution per slide: 60-70% paper/white, 20-30% red ramp, at most 10% gold and signal combined [S3: dominance over equality]. One hue family per slide plus neutrals plus gold.

**pitch-light (sky + gold + night)**

| Token | Hex | Use |
|---|---|---|
| `--sky-50` / `--sky-100` / `--sky-300` | #EEF4FB / #DCE8F6 / #A9C8E8 | paper, washes, rings |
| `--sky-500` / `--sky-600` | #6FA2D8 / #4986C8 | gradient mid, primary fills |
| `--sky-800` / `--sky-900` | #375787 / #1E3557 | titles, dark fills (ink) |
| `--hero-sky` | linear-gradient(180deg,#3E78BA 0%,#6FA2D8 55%,#E6F0FA 100%) | cover and banner |
| `--gold-grad` | linear-gradient(180deg,#F8E8B8 0%,#D7B977 48%,#A98A45 100%) | numerals and headlines on dark (`background-clip:text`; PPTX falls back to solid #D7B977) |
| `--night-1` / `--night-2` / `--night-3` | #0B1424 / #0E1C34 / #13294A | cinematic slides |

### 4.2 Alpha ladder (use only these alpha values for translucent fills and strokes)

| Token | Value | Use |
|---|---|---|
| `--a-wash` | 0.04 | hover-like wash on a whole card to mark emphasis (cf. Material state layer 0.08 to 0.16 [S14]) |
| `--a-tint` | 0.08 | tinted row backgrounds, pill fills on white |
| `--a-track` | 0.14 | ring and progress tracks |
| `--a-soft` | 0.22 | deco circles in front of photos, faint fills |
| `--a-ghost` | 0.10 | giant ghost numerals, watermarks (always behind text) |
| `--a-deco` | 0.35 to 0.55 | bleeding circles, wave layers (first layer 0.50, step -0.14) |
| `--a-glass-hi` / `--a-glass-lo` | 0.42 / 0.16 | glass fill gradient, light |
| `--a-glass-stroke` | 0.55 | glass hairline |
| `--a-scrim` | up to 0.92 | text scrims |
| `--a-muted-text` | 0.62 | the "dim" half of an anchor+dim headline [S8]; never below 0.6 for text |

### 4.3 Glass (frosted translucent surface)

| Token | CSS |
|---|---|
| `--glass-light` | `background:linear-gradient(135deg,rgba(255,255,255,.42),rgba(255,255,255,.16));backdrop-filter:blur(24px) saturate(160%);border:1.5px solid rgba(255,255,255,.55);box-shadow:var(--e4),inset 0 1px 0 rgba(255,255,255,.70);border-radius:24px` |
| `--glass-dark` | `background:linear-gradient(135deg,rgba(14,28,52,.56),rgba(14,28,52,.32));backdrop-filter:blur(28px) saturate(140%);border:1.5px solid rgba(255,255,255,.18);box-shadow:var(--e4),inset 0 1px 0 rgba(255,255,255,.22)` |
| `--glass-panel` | `background:rgba(255,255,255,.86);backdrop-filter:blur(12px);border:1.5px solid rgba(255,255,255,.9);box-shadow:var(--e3);border-radius:40px` (content panel under a sky banner) |

Rules:
1. Glass needs something to blur: a photo, a gradient mesh or at least two shapes behind it. On flat colour use a solid tinted card instead.
2. blur 12 to 40 px only; below 12 it reads as noise, above 40 it costs render time. Saturate 140 to 160% keeps colour alive behind the blur.
3. One glass layer deep: no glass on glass. Separate neighbouring glass cards by >= 16 px, never edge to edge, or a visible seam appears [S26].
4. `backdrop-filter` does nothing when an ancestor has `opacity<1`, `filter`, `mask`, `clip-path` or `mix-blend-mode` (it becomes the backdrop root) [S15]. Never put glass inside such a parent; use rgba fills instead of `opacity`.
5. PPTX has no backdrop blur. Export recipe: render the slide background with the glass element hidden, crop the glass rectangle from that image, blur it with Pillow `GaussianBlur(radius=blur*0.5)`, place it as a picture under a native rounded rectangle whose fill is the glass gradient with alpha (`_alpha` already exists in `pptx_out.py`). List the blurred crop in `pptx_fallbacks`.
6. Text on glass must pass 4.5:1 against the worst-case (5th percentile) backdrop pixel (check C10). If not, add `--scrim-bottom` under it or use `--glass-dark`.

### 4.4 Gradients and scrims

| Token | Value |
|---|---|
| `--band-red` (card header, banners) | `linear-gradient(135deg,#6E1913 0%,#A83B33 56%,#D46A60 100%)` for hero fields; `linear-gradient(180deg,#B94A41,#8F2F28)` for 72 px header bands |
| `--plate-red` (icon plate) | `linear-gradient(145deg,#D46A60 0%,#A83B33 55%,#86241C 100%)` |
| `--scrim-bottom` | `linear-gradient(180deg,rgba(8,18,36,0) 0%,rgba(8,18,36,.72) 100%)` |
| `--scrim-left` | `linear-gradient(90deg,rgba(5,8,14,.92) 0%,rgba(5,8,14,.78) 38%,rgba(5,8,14,0) 72%)` |
| `--fade-sky` (feather at the bottom of a sky banner) | `linear-gradient(180deg,rgba(238,244,251,0) 0%,#EEF4FB 100%)` over the last 28% of the banner |
| `--carbon` (diagonal line texture on dark panels) | `repeating-linear-gradient(115deg,rgba(255,255,255,.05) 0 2px,transparent 2px 7px)` |
| gradient mesh | primitive 20: 4 radial blobs, blur 60 (alphas .55/.35/.30/.40), see `gradient_mesh()` |

Rules: gradients keep the same hue family (max 25 degrees of hue shift); two stops for UI fills, three for heroes; no rainbow, no purple-blue default [S1, S3]. Ensure no banding: add 2% noise (feTurbulence baseFrequency .8, opacity .03) only on full-bleed gradients.

### 4.5 Photo grade (one look across all images in a deck)

Overlay `linear-gradient(135deg,rgba(55,87,135,.35),rgba(215,185,119,.18))` with `mix-blend-mode:soft-light` (pitch) or `rgba(168,59,51,.30)` with `multiply` (dense), plus `filter:saturate(1.1) contrast(1.05)` [S11, S25]. Semi-transparent overlay, lowered contrast and colourising are the standard ways to make text on images legible and a set of photos consistent [S11].

---

## 5. Elevation (shadow) scale

Material 3 keeps resting surfaces on levels 0 to 3 and reserves levels 4 and 5 for interaction states [S13]; we mirror that by limiting e4 and e5 to floating glass and a single hero object. One light source, top-left: every shadow keeps offset ratio dx : dy = 1 : 2 [S12]. Shadows are colour-matched to the preset (S = rgb(94,23,18) for dense, rgb(15,39,71) for pitch), never pure black [S12]. Each level has a tight contact shadow plus a wide ambient shadow with negative spread (layered, [S12] [S11]); the tight layer fades as the element rises, the wide layer grows [S11].

| Token | Tight layer (dx dy blur spread alpha) | Wide layer (dx dy blur spread alpha) | Use |
|---|---|---|---|
| `--e0` | none | none | page, flat rows |
| `--e1` | 1 2 2 0 .14 | 2 4 8 -2 .10 | chips, pills, table rows |
| `--e2` | 2 4 4 0 .12 | 4 8 18 -4 .14 | cards at rest, icon plates |
| `--e3` | 3 6 8 0 .10 | 8 16 32 -8 .18 | raised cards, screenshots, podium plates, glass panel |
| `--e4` | 4 8 12 0 .08 | 14 28 56 -12 .22 | glass cards, photo circles, overhanging KPI tiles |
| `--e5` | 6 12 16 0 .06 | 24 48 96 -20 .26 | the single hero object overlapping a photo (max 1 per slide) |

CSS: `--e3: 3px 6px 8px 0 rgba(S,.10), 8px 16px 32px -8px rgba(S,.18);` and so on from the table.
Inset (3D pillar, pressed well): `inset 0 3px 8px rgba(S,.30), inset 0 -2px 4px rgba(255,255,255,.35)`.
Hairline instead of a border: `0 0 0 1px rgba(S,.08)` added as a third layer [S11: shadows over borders].
Rules: at most 3 distinct levels per slide; a higher z-layer never has a lower elevation than the surface below it; no shadow on elements that touch (tab header on its own card).
PPTX: native outer shadow takes one layer, so export the wide layer: blurRad = blur + max(spread,0), dist = sqrt(dx^2+dy^2), dir = atan2(dy,dx) = 63.4 degrees (3 805 800 in 60000ths), alpha as listed. Existing `_shadow()` in `pptx_out.py` already merges spread into blur.

Radius scale: 4, 8, 14, 24, 40, 999 (xs, sm, md, lg, xl, pill). Nested radius = outer radius minus padding (floor 4). Dense: card 14, chip 8, badge circle. Pitch: card/glass 24, panel 40, pill 999. Never one radius for everything [S1].
Spacing scale: 4, 8, 12, 16, 24, 32, 48, 64, 96. Allowed sibling gaps: 8, 12, 16, 24, 32, 48 (check C8).

---

## 6. Grid

All numbers in px on 1920x1080. Baseline unit 8 px (line boxes multiples of 4). Margins are the safe area for text; decorative shapes may bleed past them (section 7).

### 6.1 huawei-dense

| Item | Value |
|---|---|
| Margins | left/right 44, top 32, bottom 48 |
| Columns | 12, column 138, gutter 16 (12*138 + 11*16 = 1832 = 1920 - 88) |
| Column x (start) | 44, 198, 352, 506, 660, 814, 968, 1122, 1276, 1430, 1584, 1738 |
| Span width of k columns | 154k - 16: 138, 292, 446, 600, 754, 908, 1062, 1216, 1370, 1524, 1678, 1832 |
| Title band | y 32, h 112 (ends 144): kicker pill 40 px left, action title (1 line at 56 px or 2 lines at 48 px), pager chips right |
| Body | y 156 to 956 = 6 rows of 120 with gutter 16; row y = 156, 292, 428, 564, 700, 836 |
| Span height of k rows | 136k - 16: 120, 256, 392, 528, 664, 800 |
| Takeaway bar | y 972, h 60 (ends 1032); source text lives inside it at 16 px |
| Card padding | 24 (header-band cards: 0 on the header, 24 on the body) |

### 6.2 pitch-light

| Item | Value |
|---|---|
| Margins | left/right 108, top 72, bottom 72 |
| Columns | 12, column 120, gutter 24 (12*120 + 11*24 = 1704 = 1920 - 216) |
| Column x | 108, 252, 396, 540, 684, 828, 972, 1116, 1260, 1404, 1548, 1692 |
| Span width of k columns | 144k - 24: 120, 264, 408, 552, 696, 840, 984, 1128, 1272, 1416, 1560, 1704 |
| Title zone | y 72, h 168 (2 lines of 72 px at 1.12 = 162) |
| Body | y 264 to 936 = 4 rows of 150 with gutter 24; row y = 264, 438, 612, 786 |
| Span height of k rows | 174k - 24: 150, 324, 498, 672 |
| Footer | y 984 to 1008 |

### 6.3 Alignment rules

1. Every card, panel and text block starts on a column line (tolerance 2 px). At most **14 distinct left edges** per dense slide and **9** per pitch slide (check C7).
2. Equal-height rows in a card row; unequal card heights only when the content differs by a whole row (>= 1 grid row).
3. Left-align body and lists; centre only titles on cover/section slides and numerals inside rings [S3].
4. Optical alignment: text blocks start at the column line plus the card padding; icon plates start at the padding line; ring and KPI numerals are centred on their ring.
5. Baseline-align mixed sizes on one line (numeral + unit) with `align-items: baseline` [S11].
6. Group spacing: space around a group is larger than within it: within 8 to 12, between items 16 to 24, between groups 32 to 48 [S11].
7. Line length: Latin body 28 to 60 characters per line in dense cards, up to 72 in pitch panels; CJK 14 to 32 characters per line [S11: 45 to 75 for paragraphs].

---

## 7. Layering, overlap and bleed

### 7.1 Z-model (DOM order equals z-order)

| Layer | Content | Alpha / elevation | Limit |
|---|---|---|---|
| L0 background | paper, gradient, mesh or one photo | opaque | exactly 1 |
| L1 deco-back | bleeding circles, waves, blobs, dot grid, ghost numeral, ridge, skyline | alpha 0.10 to 0.55 | 3 total, <= 35% of slide area |
| L2 surfaces | cards, glass, panels, charts, framed photos | e1 to e4 | |
| L3 attachments | icon plates, number badges, chevrons, callouts, ribbons, rings that overhang a surface | e2 | 1 overhang per card |
| L4 text | all text and hero numerals | n/a | never covered by anything |

### 7.2 Bleed (shapes cut by the slide edge)

| Rule | Value |
|---|---|
| B1 no tangents | a shape within 0 to 24 px of an edge without crossing it by >= 6% of its own size is a defect (`bleed_state()` returns "tangent") |
| B2 bleeding circle | centre at k*r inside the edge with k from -0.2 to 0.5 (visible 40% to 80% of the disc). Fill: radial gradient alpha 0.55 to 0 (`bleeding_circle()`), optional 3 px ring at alpha 0.35 at r + 6 |
| B3 count and size | 1 to 3 bleeding devices; the largest has diameter >= 35% of slide height (>= 380 px) so it reads as intent |
| B4 corner swoosh | arc centre outside the corner (`swoosh_arc` defaults cx -0.05, cy 1.15, r1 0.95h, r2 0.80h, sweep -80 to -8 degrees), alpha 0.5 to 0 |
| B5 bleed vs text | bleeding shapes are L1 and must not overlap text rectangles; if unavoidable alpha <= 0.22 and contrast >= 4.5 after compositing |
| B6 framed photos | keep the margin; only the sky banner, the full-bleed photo and the slanted slices may touch the edge |

### 7.3 Overlap

| Rule | Value |
|---|---|
| O1 overhang | an icon plate or number badge straddles its card edge: centre exactly on the edge (50% out) or 35% out; one per card; e2 shadow |
| O2 tuck | a surface overlaps the band above it by 24 (dense) / 32 (pitch) to 48 px, with a higher elevation than the band |
| O3 interlock | slanted slices and tiles overlap neighbours by 16 to 32 px, later tile higher in z |
| O4 connector overlap | chevron or arrow connectors between cards overlap both cards by 12 to 16 px (gutter 16, connector width 44) |
| O5 circle cluster | 3 circles with diameter ratio 1 : 0.72 : 0.54, overlap depth 12 to 18% of the smaller diameter, ring 10 px white on each, e4 shadow, the largest bleeds off one edge |
| O6 text vs overlap | text never sits in an overlap area of two surfaces |
| O7 elevation order | higher z means equal or higher elevation token |
| O8 repeated elements | never 3+ identical overlapping shapes with equal offsets (reads as a stock effect); vary size or alpha |

### 7.4 Curve rules

1. Curved connectors: cubic Bezier with control-point stiffness 0.5 of the span, stroke 4, round caps, head 14 (`curved_connector`). No straight diagonals.
2. Wave bands: amplitude 2 to 4% of slide height (22 to 44 px), 1.2 to 2 periods across the width, 2 to 3 layers, alpha step -0.12 to -0.15, vertical offset 18 to 26 px per layer, phase shift 0.31 period per layer; the last layer is the exact colour of what follows [S22]. Cubic control points sit at 0.36 of the half period and 1.333 x amplitude so the peak equals the amplitude.
3. Rings and arcs: stroke = 9 to 12% of diameter; round caps; track alpha 0.14; value arcs use a 2-stop gradient (`shade(c,1.35)` to c).
4. Joins are tangent-continuous (control points collinear); no kinks.
5. One curve family per slide: circular geometry or sine geometry, not both, except on cover and section slides.
6. Blobs: 7 to 9 control points, radius jitter 0.18 to 0.22, Catmull-Rom to cubic (control = p +/- (next - prev)/6), alpha 0.5 to 0.1 gradient, seeded so renders are deterministic [S23].

---

## 8. Icons, plates and imagery

### 8.1 Icon plate (the reference look)

| Property | Value |
|---|---|
| Sizes | 56, 64, 72, 96 px (plate); glyph = 0.52 x plate |
| Shape | squircle (border-radius 28%), or circle for numbers, or hexagon (`clip-path:polygon(25% 5%,75% 5%,100% 50%,75% 95%,25% 95%,0 50%)`) for "object" icons in Set A |
| Fill | `--plate-red` (dense) or `linear-gradient(145deg,#6FA2D8,#375787)` (pitch); on glass: white alpha 0.22 with white glyph |
| Highlight | `inset 0 2px 0 rgba(255,255,255,.35), inset 0 -3px 6px rgba(S,.25)` |
| Shadow | `--e2` |
| Glyph | Lucide 0.460.0 (the PR's set), white; stroke 2 for glyph <= 48 px, 1.75 above; closed shapes get fill white alpha 0.22 (duotone) so it reads as a filled 2.5D glyph, not an outline |
| Halo | hero icons only: 2 px ring accent alpha 0.35 at plate + 12 px |
| Budget | dense: >= 16 icons per content slide, 4 to 8 of them at 72 to 96 px; pitch: >= 3 at 72+ |
| Banned | emoji as icons [S7], more than one icon set per deck, outline icons smaller than 40 px as the only visual |
| PPTX | plate = native rounded rectangle with gradient fill and shadow; glyph = PNG at 3x placed on top and listed in `pptx_fallbacks` |

### 8.2 Imagery

1. Real photos: Pexels / Wikimedia CC0 only, with the licence field the engine already requires; apply the photo grade (4.5); keep subject on the right or left third and the text on the opposite side behind a scrim.
2. Procedural stand-ins must be composed, not noisy. Replace the bokeh generator with: **sky** = gradient_mesh + 3 wave_band layers + bleeding sun disc; **city night** = skyline (lit windows alpha .45 to .95) over a night gradient + scrim-bottom; **mountains** = ridge_layers (4 layers, far #C9DCF2 to near #1F3A5F, haze, blur 3 px on far layers); **abstract tech** = gradient_mesh + dot_grid + orbit_rings. All are in `reference/primitives.py`.
3. Frames: circle (ring 10, e4), wavy bottom (`photo_wavy` amp 26), slanted slices (`photo_slices` skew 0.10, gap 10), rounded (r 24), device frame for screenshots (browser bar 40 px with three 10 px dots, e3).
4. Screenshots: crop to the relevant 60% instead of shrinking the full page [S11]; overlap the card edge by 24 px (O2); never below 55% of the card width.
5. Big numerals over photos: numerals are L4 text with a soft shadow `0 4px 24px rgba(0,0,0,.35)`; the photo below must have the scrim so contrast is >= 3:1 for >= 96 px text.

---

## 9. Primitive library (39 SVG shapes and structures)

Source of truth: `reference/primitives.py`. Each function returns a standalone `<svg viewBox="0 0 w h">` string, uses explicit geometry and exposes
colour, alpha and size as parameters. All 39 render (see `reference/gallery.png`, regenerate with `python gallery.py`) and parse as valid XML.
Port them to `deck_engine/shapes.py` unchanged first, then wire them into archetypes via `data-x="pic"` (decorative, listed in `pptx_fallbacks`) or
build the native PowerPoint equivalent where the PPTX column says N.

PPTX column: **N** = rebuild as native editable shapes (python-pptx autoshapes / freeforms), **P** = place as a 2x picture and list it as a fallback (law 4).
Defaults below are the function signature defaults (colours are the dense red; pass the pitch tokens for pitch).

| # | Function | Group | What it draws | Parameters (defaults) | PPTX | Used by |
|---|---|---|---|---|---|---|
| 1 | `arc_ring_kpi` | KPI | Ring gauge with centred value; round cap, gradient arc, 14% track | `(size=200, value=0.85, stroke=18, color=#A83B33, track=#A83B33, track_alpha=0.14, text=85%, ink=#221E1F, font=Barlow, font_px=None, cap=round)` | N: oval + BLOCK_ARC; text native | kpi-tile-band-rings, four-column-pillars header, vs-comparison deltas |
| 2 | `half_gauge` | KPI | Semi-circle gauge with value | `(w=300, value=0.72, stroke=26, color=#A83B33, text=72, ink=#221E1F, font=Barlow)` | N: BLOCK_ARC | kpi-tile-band-rings, central-hub-radial side panels |
| 3 | `donut_segments` | KPI | Segmented donut, gap 3 deg between slices, centre label | `(size=300, values=(40, 30, 20, 10), colors=('#A83B33', '#D46A60', '#E7B9B7', '#D8A44A'), stroke=44, gap_deg=3, center_text=, ink=#221E1F, font=Barlow)` | N: BLOCK_ARC per slice (or native doughnut chart if data-bound) | kpi-tile-band-rings, glass-card-agenda |
| 4 | `sparkline` | KPI | Area sparkline with end dot | `(w=220, h=70, vals=(3, 5, 4, 7, 6, 9, 12), color=#A83B33, fill_alpha=0.22)` | N: freeform | pillar viz bands, KPI tiles |
| 5 | `mini_bars` | KPI | 5-bar mini chart, one highlighted bar, others alpha .28 | `(w=220, h=90, vals=(0.4, 0.6, 0.5, 0.8, 1.0), color=#A83B33, hi=-1, gap=8, r=5, mute_alpha=0.28)` | N: rects | pillar viz bands, KPI tiles |
| 6 | `progress_pill` | KPI | Rounded progress bar | `(w=260, h=18, value=0.7, color=#A83B33, track_alpha=0.14)` | N: 2 rounded rects | rows with a percent |
| 7 | `chevron_flow` | Flow | Chain of chevrons that fills the width; first is flat-left | `(w=900, h=110, steps=('Map', 'Build', 'Prove', 'Run'), colors=None, notch=0.34, gap=8, ink=#fff, font_px=26, font=Inter)` | N: MSO CHEVRON / PENTAGON | path-roadmap, 3-step flows, pitch cover pills |
| 8 | `curved_connector` | Flow | S-curve connector with arrowhead | `(w=360, h=160, x1=10, y1=130, x2=350, y2=30, stiffness=0.5, color=#A83B33, width=4, dash=, head=14, horiz=True)` | N: curved connector (freeform fallback) | hub-radial, twin-tower, zukai diagrams |
| 9 | `cycle_arrows` | Flow | 3 to 5 arrow arcs forming a loop; labels <= 5 chars | `(size=360, k=3, stroke=30, gap_deg=14, colors=('#A83B33', '#D46A60', '#D8A44A'), head=30, labels=None, font=Inter, font_px=16)` | N: BLOCK_ARC + triangles | closed-loop process (plan-do-check) |
| 10 | `timeline_nodes` | Flow | Sine path with numbered nodes and alternating labels | `(w=900, h=200, nodes=5, amp=36, color=#A83B33, node_r=17, labels=None, ink=#221E1F, font_px=17, font=Inter, numbers=True, pad=40)` | N: freeform + ovals | path-roadmap-numbered-stations, pitch roadmap |
| 11 | `stairs` | Flow | Rising columns with labels (maturity, growth) | `(w=520, h=300, steps=5, color=#A83B33, gap=6, labels=None, ink=#fff, font_px=20, font=Inter)` | N: rounded rects | maturity ladders, problem-solution ladder |
| 12 | `rising_arrow` | Flow | Block arrow with gradient | `(w=300, h=300, color=#4986C8, shaft=0.34, head=0.42, tilt=0)` | N: UP_ARROW | rising-arrow-flank-panels |
| 13 | `curly_brace` | Flow | Right-facing brace for grouping | `(w=40, h=240, color=#A83B33, width=4)` | N: RIGHT_BRACE | grouping rows |
| 14 | `hub_spoke` | Structure | Hub with 3 to 8 orbit nodes joined by curved spokes | `(size=420, nodes=6, hub_r=62, node_r=34, orbit=0.36, bend=0.18, hub=#A83B33, node=#fff, line=#A83B33, line_alpha=0.45, start=-90, labels=None, ink=#221E1F, font_px=17, font=Inter)` | N: ovals + curves | central-hub-radial, ecosystem |
| 15 | `orbit_rings` | Structure | Concentric dashed rings with satellites around a core | `(size=400, rings=3, color=#4986C8, sats=(0.2, 1.1, 2.4, 3.9, 5.0), alpha=0.35, core_r=46)` | N: ovals | platform / ecosystem backdrops |
| 16 | `funnel` | Structure | Stacked trapezoids narrowing to a point, labels centred | `(w=520, h=360, stages=4, top=1.0, bottom=0.34, gap=8, color=#A83B33, curve=0.0, labels=None, ink=#fff, font_px=22, font=Inter)` | N: freeform | sales funnel, AIPL |
| 17 | `pyramid` | Structure | Stacked trapezoids (apex .22) with gaps | `(w=460, h=340, levels=4, gap=7, color=#A83B33, labels=None, ink=#fff, font_px=20, font=Inter, apex=0.22)` | N: freeform | strategy layers, priorities |
| 18 | `matrix_2x2` | Structure | Quadrant matrix with axis labels | `(w=420, h=320, gap=10, colors=('#F9EEED', '#F3D9D6', '#E7B9B7', '#A83B33'), labels=('', '', '', ''), axes=('Effort', 'Impact'), ink=#221E1F, font_px=18, font=Inter, dot=None)` | N: rounded rects | prioritisation, positioning |
| 19 | `venn` | Structure | 2 or 3 overlapping circles, multiply blend | `(size=380, k=3, r=0.3, colors=('#A83B33', '#D8A44A', '#4986C8'), alpha=0.5, overlap=0.62, labels=None, ink=#221E1F, font_px=20, font=Inter)` | N: ovals with alpha (blend baked as picture) | overlap of capabilities |
| 20 | `isometric_stack` | Structure | Layered isometric slabs (top/left/right faces shaded 1.08 / .78 / .62) | `(w=360, layers=4, depth=30, gap=16, base=#A83B33, alphas=None, ratio=0.5)` | N: 3 freeform faces per layer | architecture layers, platform stack |
| 21 | `ellipse_podium` | Structure | 3D podium tiers (cylinder side + lit top + white rim) | `(w=700, h=300, tiers=3, color=#A83B33, tier_h=34, squash=0.26, shrink=0.2, gap=6)` | N: CAN shape per tier | 3d-podium-platform-stack, products slide |
| 22 | `house_roof` | Structure | Trapezoid roof for the strategy house | `(w=900, h=110, inset=0.09, color=#A83B33, text=, ink=#fff, font_px=30, font=Inter)` | N: TRAPEZOID | strategy-house |
| 23 | `pillar` | Structure | Column with capital, base and 3 flutes | `(w=200, h=300, color=#A83B33, cap=22, base=26, fluting=3)` | N: rects | strategy-house, four-column-pillars decoration |
| 24 | `tab_header` | Chrome | 72 px card header with STEP label and tag pill | `(w=420, h=64, color=#A83B33, text=STEP 01, tag=Readiness, ink=#F8D77B, tag_fill=#fff, tag_ink=#A83B33, r=14, font=Barlow, font_px=26)` | N: round2SameRect + text | four-column-pillars, vs-comparison |
| 25 | `ribbon_banner` | Chrome | Folded-tail ribbon title | `(w=520, h=70, fold=26, color=#A83B33, text=Why now, ink=#fff, font_px=26, font=Inter)` | N: freeform | section tags, 'why now' |
| 26 | `callout` | Chrome | Speech-bubble callout with tail | `(w=300, h=120, r=18, tail=bl, color=#FFFFFF, stroke=#A83B33, text=, ink=#221E1F, font=Inter, font_px=19, shadow=True)` | N: wedgeRoundRectCallout | insight strips, annotations |
| 27 | `glass_card` | Chrome | Translucent card (SVG form for previews; real glass is CSS in 4.3) | `(w=360, h=200, r=24, fill=#FFFFFF, a_top=0.42, a_bot=0.16, stroke_a=0.65, shadow=(14, 36, 0.22), tint=#1E3557)` | N: rounded rect alpha + baked blur picture | all pitch archetypes |
| 28 | `wave_band` | Curve | 1 to 3 layered sine bands, alpha step -.14, optional flip | `(w=1920, h=240, layers=3, amp=34, periods=1.5, color=#4986C8, alpha0=0.5, alpha_step=-0.14, phase=0.0, dy=26, flip=False)` | P | sky-banner-cover, section dividers |
| 29 | `bleeding_circle` | Curve | Radial-gradient disc cut by the slide edge, optional ring | `(w=520, h=300, cx=0.92, cy=0.18, r=210, color=#4986C8, a_in=0.55, a_out=0.0, ring=0, ring_alpha=0.35)` | P | every slide: 1 to 3 per slide |
| 30 | `swoosh_arc` | Curve | Crescent arc anchored beyond a corner | `(w=640, h=360, cx=-0.05, cy=1.15, r1=0.95, r2=0.8, a0=-80, a1=-8, color=#4986C8, a_in=0.5, a_out=0.0)` | P | cover, closing |
| 31 | `blob` | Curve | Seeded organic blob, alpha gradient | `(size=360, seed=7, points=8, wobble=0.18, color=#4986C8, a_in=0.5, a_out=0.1, rotate=0)` | P | behind photos and icons |
| 32 | `gradient_mesh` | Curve | 4 blurred radial blobs on a base colour | `(w=640, h=360, base=#EEF4FB, blobs=((0.15, 0.2, 0.45, '#4986C8', 0.55), (0.85, 0.15, 0.4, '#D7B977', 0.35), (0.7, 0.95, 0.5, '#375787', 0.3), (0.1, 0.9, 0.35, '#6FA2D8', 0.4)), blur=60)` | P | backgrounds, glass backdrop |
| 33 | `sunburst` | Curve | Radial rays, gold alpha | `(size=400, rays=24, color=#D7B977, alpha=0.2, inner=0.12)` | P | cinematic hero, KPI highlight |
| 34 | `dot_grid` | Curve | Radial-fading dot pattern | `(w=480, h=240, step=18, r=2.2, color=#A83B33, alpha=0.22, fade=radial)` | P | texture on cards and corners (alpha <= .25) |
| 35 | `photo_circle` | Photo | Circle crop, 10 px ring, e4 shadow | `(size=300, href=, ring=10, ring_color=#FFFFFF, shadow=True, fallback=#6FA2D8)` | N: picture with ellipse geometry + white line | circular-photo-crops |
| 36 | `photo_wavy` | Photo | Photo mask with sine bottom edge | `(w=520, h=320, href=, amp=26, periods=1.2, fallback=#6FA2D8)` | P (mask baked) | wavy-photo-mask |
| 37 | `photo_slices` | Photo | Slanted strips with gap | `(w=640, h=320, k=4, skew=0.1, gap=10, hrefs=(), fallbacks=('#4986C8', '#375787', '#6FA2D8', '#D7B977'))` | N: parallelogram geometry + picture fill | sliced-photo-strips |
| 38 | `ridge_layers` | Photo | 4 layers of midpoint-displaced ridges with haze and depth blur | `(w=640, h=260, layers=4, seed=3, rough=0.55, far=#C9DCF2, near=#1F3A5F, base=0.55, iters=7, haze=0.28, blur_far=3.0)` | P | procedural landscape stand-in |
| 39 | `skyline` | Photo | City skyline with random lit windows | `(w=640, h=240, seed=5, color=#0E1C34, window=#F8D77B, lit=0.32, n_min=44, n_max=96, tall=0.82, cell=14)` | P | procedural city stand-in |

### 9.1 Geometry notes the port must preserve

1. **Angles**: `pt(cx,cy,r,deg)` with 0 at 3 o'clock, clockwise (SVG y down). Rings start at -90 (12 o'clock). Arc paths use SVG `A rx ry 0 large sweep x y` with sweep 1 for clockwise; large-arc flag is 1 when the span > 180 degrees [S24].
2. **Ring**: circle with `stroke-dasharray = value x C, C` where C = 2 pi r, rotated -90 degrees; radius = (size - stroke) / 2.
3. **Chevron chain**: notch = 0.34 x h; chevron width = (W + (k-1)(notch - gap)) / k; chevron i starts at i x (width - notch + gap); the first has a flat left edge.
4. **Hub spokes**: from hub edge (r_hub) to node edge (R - r_node) along the same angle, quadratic Bezier whose control point is the midpoint plus the normal x span x bend (bend 0.18).
5. **Isometric tile**: top face is a rhombus with width w and height w x 0.5; side depth d; shade left x0.78, right x0.62, top x1.08 (lighten); stack offset (d + gap) upward.
6. **Funnel / pyramid**: stage widths interpolate linearly between top and bottom ratios; gaps 6 to 8 px; lighter fills for the upper stages, the last stage x0.85.
7. **Podium**: each tier = side path (two elliptical arcs and two vertical lines) with a horizontal gradient, a top ellipse shade x1.18, and a white rim ellipse alpha 0.55 inset 6 px; tier width shrinks by 20% per tier; squash ry/rx = 0.26.
8. **Glass in SVG** is only for thumbnails; real glass is the CSS in 4.3.
9. **Cycle arrows**: label text <= 5 characters at 16 px, arc stroke 30 to 34; for longer labels place text outside the ring.
10. **Seeds**: `blob`, `ridge_layers` and `skyline` take a seed; derive it from a hash of the slide id so renders are deterministic.
11. Every function that needs gradients or filters takes a `uid` so several instances on one page do not collide; pass a unique uid per instance.

---

## 10. Layout recipes

Coordinates are px on 1920x1080 using the grids in section 6 (`cx` = column index 0 to 11; `rN` = grid row 0 to 5 dense, 0 to 3 pitch).
Z-layers L0 to L4 as in 7.1. "Visuals" = icon plates, rings/gauges/charts, minis, connectors, badges, photos, drawn structures; the preset floors are dense >= 16, pitch >= 6, and the targets below.

### 10.0 Card anatomy and the fill algorithm (fixes the "empty cards" defect)

Dense card: 24 px padding; header band 72 px (`tab_header`) on step/pillar cards; overhanging icon plate 80 px (O1); title block (32 px, up to 2 lines); content rows; viz band; footer chip row.

```
rows[i].h = max(plate_h, lines_i * line_height) + 2 * 14           # content-sized, never stretched
remaining = card_inner_h - sum(rows.h) - gaps(12 each) - fixed_blocks
if remaining >= 48:  add viz band of h = min(remaining - 12, 96)   # sparkline / mini_bars / progress / ring
elif remaining >= 12: add min(8, remaining/ (n+1)) to each row padding
elif remaining < 0:   drop body from 26 to 22 px (chip size) once; if still < 0 -> critic warning "split slide"
NEVER: justify-content: space-between / flex:1 on text rows; fixed row heights that exceed their content
```

Target: content bbox >= 80% of the card's inner height, largest vertical hole between children <= 1.5 x median row gap (check C9).

### 10.1 huawei-dense (Set A, 8 archetypes)

Global frame on every dense content slide: title band y 32 h 112 (kicker pill 40 px tall left, action title, 4 pager chips 48 px right); takeaway bar y 972 h 60 (`--band-red`, "TAKEAWAY" pill + 24 px sentence + 16 px source); L1: one bleeding circle (r 420, `--r-300` alpha 0.14) at top-right behind the title band and one `dot_grid` (alpha 0.18) bottom-left; no ghost numeral on dense. The 4 approved figures only.

**D1 four-column-pillars (STEP cards).** Cards: cx 0/3/6/9, x 44/506/968/1430, w 446, y 156, h 664 (r0 to r4). Anatomy (card-local y): header 0-72 (`tab_header`: "STEP 0n" Barlow 800 28 gold, tag pill right, `arc_ring_kpi` 40 px in the header corner); icon plate 80 centred on y 72 (spans 32-112); title 120-200 (32 px, 2 lines); 3 rows at 212, 342, 472 (h 118, gap 12: plate 64 + 2-line 26 px text + status chip); viz band 604-652 (`sparkline` 200x48 or `progress_pill`); padding 12. Connectors: `chevron_flow` single chevron 44x72 at x = card right edge - 14, y = 156 + 36 (centred on the header band), overlapping both cards (O4). Bottom strip r5 (y 836 h 120): 4 tiles same x/w, plate 72 + label 26 px 700 + number Barlow 44 + corner badge. Visuals: 4 headers + 4 rings + 4 plates + 12 row plates + 12 chips + 4 viz + 3 chevrons + 4 strip plates + 4 strip numbers = 51.

**D2 strategy-house.** Roof: `house_roof` x 44 y 156 w 1832 h 112 (inset 0.09, text 40 px 800 white). Four pillars at y 284 h 504 (to 788), x 44/506/968/1430, w 446: capital 56 px (pillar cap style, label 30 px), icon plate 72 overhanging the cap by 36, title 32 px (2 lines), 3 chips (22 px, 1-2 lines, h 64, gap 10, each with a 12 px dot), `mini_bars` 200x56. Foundation 1: y 804 h 72, full width, `--band-red` with 28 px label left and 5 icon+label chips (40 px plate + 22 px text). Foundation 2: y 892 h 64, `--r-100`, 6 tool chips. Inset shadow on pillars (section 5). Visuals about 36.

**D3 central-hub-radial.** Left rail x 44 w 446 and right rail x 1430 w 446: 3 cards each at r0, r2, r4 (y 156/428/700, h 256): plate 72 + title 32 + 2 body lines 26 + KPI pill (Barlow 44 + 22 px label) + `progress_pill`. Centre cx 3-8: `hub_spoke` size 800 at x 560 y 156 (centre 960, 556), hub_r 110 with a 96 px plate and 32 px title, 6 nodes node_r 64 with 72 px plates, orbit 0.36, bend 0.18; `bleeding_circle` r 440 behind the hub (alpha 0.12); six `curved_connector` (stiffness 0.5, stroke 4) from nodes to the nearest side card edge. Visuals about 37.

**D4 kpi-tile-band-rings.** Row r0-r1 (y 156 h 256): 4 KPI tiles (cx 0/3/6/9, w 446): `arc_ring_kpi` 168 at left (24, 44), numeral Barlow 96 right, label 26, `sparkline` 200x56 bottom right, delta chip (gold-300 text on r-800). Row r2-r4 (y 428 h 392): left card cx 0-5 (x 44 w 908) native bar chart (highlight bar `--r-600`, others `--r-200`, labels 22 px, CAGR callout `callout`); right card cx 6-11 (x 968 w 908) `donut_segments` 280 + 4 legend rows (plate 56 + 26 px label + Barlow 44 value). Row r5 (y 836 h 120): three `callout` strips at cx 0/4/8 (x 44/660/1276, w 600). Visuals >= 22.

**D5 path-roadmap-numbered-stations.** `timeline_nodes` w 1832 h 232 at x 44 y 156 with nodes = 4, node_r 24, pad = 223 so node centres land on the card centres (267, 729, 1191, 1653); labels 24 px; cards at cx 0/3/6/9, y 428 h 392 (r2-r4): number badge, plate 80, title 32, 3 bullet rows 26 px, KPI 64; `curved_connector` from each node down to its card (K1); strip r5: 4 deliverable chips with 56 px plates; `swoosh_arc` bleeding bottom-left at alpha 0.18. Visuals >= 24.

**D6 vs-comparison.** Panels cx 0-5 (x 44 w 908) and cx 6-11 (x 968 w 908), y 156 h 664. Header bands 80 px: left grey gradient (#8C8889 to #595556) "Today", right `--band-red` "With Netie" (30 px 800). Four compare rows (y 252 + 132 k, h 120): plate 72 + 26 px two-line text + status plate 48 (x or check). VS badge: circle 160 px centred at (960, 488) overlapping both panels, `--signal` gradient, "VS" Barlow 900 72, e5. Strip r5: 3 delta tiles (cx 0/4/8) with `arc_ring_kpi` 96 + Barlow 64 value + 24 px label. Visuals about 30.

**D7 twin-tower.** Outer annotation columns cx 0-1 (x 44 w 292) and cx 10-11 (x 1584 w 292): 3 `callout` bubbles each. Towers cx 2-5 (x 352 w 600) and cx 6-9 (x 968 w 600): finial = `ellipse_podium` 600x120 2 tiers at y 156; four floors at y 292 + 134 k (h 124): letter badge 96 (outlined Barlow 900 72 px, 3 px stroke r-600, fill r-50) + label 28 px 700 + description 22 px 2 lines; plinth `ellipse_podium` 600x136 3 tiers at y 820. Visuals >= 28.

**D8 3d-podium-platform-stack.** Rails as D3. Centre cx 3-8 (x 506 w 908): three raised pillar cards 280x400 (gap 34) at y 200, e4, plate 96 + title 32 + 2 lines 24; under them `ellipse_podium` 908x300 (3 tiers) at y 580 (to 880) with the cards overlapping the top tier by 20 px; labels on tier front faces 24 px 700 white; halo `bleeding_circle` r 440 behind; foundation strip y 916 h 40 `--r-100` with 3 chips. Visuals >= 30.

### 10.2 Blue variant for dense (platform/architecture slides)
Swap tokens `--r-*` to `--b-*` (section 4.1), use `isometric_stack` (w 360, 4 layers, depth 30, gap 16) as the hero beside a 6-column glass-dark spec table, and `orbit_rings` as the L1 backdrop. Same grid, same type.

### 10.3 pitch-light (Set B)

Global frame: no takeaway bar; page number and source 18 px at y 984; title zone y 72 h 168. Every content slide has at least one of: photo or procedural scene, glass surface, bleeding device, wave edge.

**P1 sky-banner-cover.** L0 `--hero-sky` + `gradient_mesh` overlay (alpha 0.6). L1: sun `bleeding_circle` (cx 1560, cy 220, r 380, #FFF4D6, a_in 0.75, ring 3); `skyline` silhouette (#1E3557, alpha 0.16) at y 640-800; 3 `wave_band` layers at y 760-1080 (white alpha 0.55 / 0.41 / 0.27, last layer solid #EEF4FB at y 980). L4: title `display` 120 px at x 108 y 260 w 1128 (cx 0-7, max 3 lines); subtitle 34 px y 660 w 984. L2: 3 `--glass-light` pills at y 840 h 96, x 108/684/1260 w 552: plate 56 + 26 px label. Visuals >= 8.

**P2 sky-banner-content-panel.** Banner y 0 h 280 (`--hero-sky`) with 2 `wave_band` layers on its lower edge (flip), eyebrow 22 px y 72, title 72 px y 100. Panel `--glass-panel` x 108 y 248 w 1704 h 700 (tucks 32 into the banner). Inside: 3 columns w 525 at x 148/697/1246: screenshot or photo 525x200 (r 24, e2), plate 96 overhanging its bottom edge by 48, h3 40, body 30 x 3 lines, KPI Barlow 64. Visuals >= 9.

**P3 full-bleed-photo-gold-numbers.** L0 photo or `ridge_layers`/`skyline` scene; `--scrim-left`; `--carbon` on x 0-730; title `--gold-grad` 96 px x 108 y 180 w 960 (2 lines); sub 28 px white alpha 0.78. Four KPIs at x 108/540/972/1404, y 640: Barlow Condensed 600 160 px `--gold-grad`, unit 40, label 24 px white alpha 0.78 at y 840; 1 px gold alpha 0.5 hairlines at x 524/956/1388 from y 640 to 900. `sunburst` gold alpha 0.12 behind the first numeral. Visuals >= 6.

**P4 sliced-numbered-tiles.** `photo_slices` full-bleed 1920x1080, k 4, skew 0.10, gap 10; overlap neighbours by 24 px (O3). Numerals 1 to 4 at 360 px Barlow 900 white alpha 0.94 at each slice's lower-left; caption plate `--glass-dark` at the bottom of each slice (h 140: 36 px label + 24 px sub); title top-left 72 px on `--scrim-bottom` flipped. Visuals >= 8.

**P5 glass-card-agenda.** L0 night-city (skyline + `--night-1` gradient or photo) blurred 8 px + scrim; heading "Agenda" 96 px `--gold-grad` at y 120; 4 `--glass-dark` cards at cx 0/3/6/9, y 420 h 420 (e4): ghost numeral 320 px alpha 0.10 behind, gold Barlow Condensed 120 numeral, h3 40, body 28, plate 72 top-right. Visuals >= 8.

**P6 circular-photo-crops.** Three `photo_circle`: A d 560 centre (230, 640) (bleeds 50 px off the left edge), B d 404 centre (626, 496), C d 303 centre (862, 694) (diameter ratio 1 : 0.72 : 0.54, overlap 12 to 18%), ring 10, e4. Right column x 1116 w 696: 3 `--glass-panel` list cards at y 264/438/612 h 150: plate 72 + h3 36 + body 28 (2 lines). `blob` behind in sky-100 alpha 0.5. Visuals >= 9.

**P7 sliced-photo-strips (captions variant).** Same slices as P4 but 3 strips, captions only, numerals 160 px; use when the story has 3 items.

**P8 wavy-photo-mask (new).** `photo_wavy` 1920x640 at y 0 (amp 36, periods 1.3), `--scrim-left` on it, title 72 px white bottom-left (x 108, y 400); below on paper: 3 KPI tiles (cx 0-3/4-7/8-11, y 560 h 300, tucked 80 px into the photo, e3, `arc_ring_kpi` 120 + Barlow 64) and a `chevron_flow` strip y 880 h 84. Visuals >= 8.

**P9 angled-photo-cards-callouts (new).** Three photo cards 480x320 (r 24, 8 px white border, e4) rotated -4 / 0 / +4 degrees, overlapping 32 px, centred at (480, 520), (960, 480), (1440, 520); `callout` bubbles (white, text 24 px) pointing at each; `curly_brace` or `curved_connector` to a 28 px takeaway line; `wave_band` bottom. Visuals >= 9.

**P10 section divider (new).** `--hero-sky` + `gradient_mesh`; ghost numeral 320 px alpha 0.10 on the right bleeding off the edge; title 72 px; 2 `wave_band` layers; one `chevron_flow` progress strip showing the current section.

---

## 11. Deck-level composition rules

1. **Rhythm.** Alternate light and dark deliberately: open, section breaks and close can be dark or hero; no two adjacent slides share an archetype; card-grid archetypes on at most half of the slides; one "signature" slide per deck that only this deck could have [S10].
2. **One first read per slide**: the largest element (title or hero numeral) is the first read, a chart or structure is the second, chrome (kicker, source, page) is quiet [S10]. Sizes follow section 3.4.
3. **Action titles**: a full-sentence takeaway, one idea per slide; nothing in the body that does not support the title [S17] [S19]. If you cover the data and read only the title you must still get the point [S16].
4. **Word budget** (excluding data labels): pitch <= 40 words, dense <= 140 Latin words (<= 260 CJK characters). More means split the slide.
5. **Charts** (native charts stay native): a chart is a sentence, so one message; highlight one bar or series in the accent and mute the rest at alpha 0.28; sort bars; direct labels instead of legends when <= 3 series; no 3D, no gridlines except a zero line; label size 22 px dense / 24 pitch; units in the subtitle; evidence slides give the chart >= 60% of the body area; source in the footer [S16] [S10]. Remove at least one element and see if the point survives [S16].
6. **Section dividers** every 4 to 6 slides on decks longer than 10 slides (P10).
7. **Never**: accent line under the title, edge stripes on cards, cream backgrounds as default, a single word coloured in a headline [S1] [S3].
8. **Netie facts**: only the four approved figures; Fortune 500 mention stays light (quote attribution only).

---

## 12. Aesthetic QA checks (what the critic must measure)

Implement in `deck_engine/critic.py` (DOM checks run in the same Playwright page that already measures the layout) and `deck_engine/aesthetic.py` (PNG checks, reference code in `reference/qa_checks.py`). Severity **block** fails CI and the render; **warn** is reported. Thresholds are "dense / pitch". Cover, section and full-bleed slides are exempt only where noted.

### 12.1 Check table

| ID | Name | How to measure | Threshold | Sev |
|---|---|---|---|---|
| C1 | font_fallback | CDP: `CSS.getPlatformFontsForNode` on every text node; collect `familyName`. Also `document.fonts.status === "loaded"` and `document.fonts.check()` for each declared face | every platform font is one of Inter, Noto Sans SC, Noto Serif SC, Barlow, Barlow Condensed; none is Liberation, DejaVu, Times or any system face | block |
| C2 | min_font_px | min of computed `font-size` over visible text; area-weighted median of body text | min >= 18 / 22 (16 / 18 only inside `.source`); body median >= 24 / 28 | block |
| C3 | size_in_scale | every size is in the preset scale (3.4) within 0.5 px | 100% | warn |
| C4 | type_variety | distinct sizes / weights / families per slide | <= 7 / <= 4 / <= 3 | warn |
| C5 | empty_span | every highlight/mark/strong/em span has non-empty text; the title's rendered text equals the spec title with markup stripped; highlight colour contrast against the real backdrop | no empty span; text equal; contrast >= 4.5 (3.0 if >= 56 px bold) | **block** |
| C6 | title_form | lines = height / line-height; trailing period; last line has >= 2 words (>= 3 CJK characters); title top and size equal across slides of one type (+/- 2 px) | <= 2 lines, no period, no orphan, no drift | warn |
| C7 | alignment_edges | cluster left edges of text blocks and surfaces with tolerance 3 px (`alignment_edges()`); share of surfaces whose left edge is on a column line +/- 2 px (`grid_snap_ratio()`) | <= 14 / <= 9 distinct left edges; snap >= 0.85 | warn |
| C8 | token_sets | sibling gaps, border-radius values and box-shadow strings are in the token sets (5); distinct gaps per slide; elevation levels per slide | gaps in {8,12,16,24,32,48} +/- 1, <= 5 distinct; radius in {4,8,14,24,40,999}; shadows = e1 to e5; <= 3 levels; shadow dx:dy = 1:2 +/- 0.05 | warn |
| C9 | card_fill | for every `[data-card]`: content bbox height / inner height (`card_fill()`); largest vertical hole between children | >= 0.80; hole <= max(48, 1.5 x median gap) | **block** (dense) / warn (pitch) |
| C10 | text_over_image_contrast | render the slide twice (second with `visibility:hidden` on text); for each text node whose backdrop is not a solid colour sample the hidden-text PNG under its rect; contrast of text colour vs the 5th-percentile worst pixel (`text_over_image_contrast()`); busy = luminance std > 28 | >= 4.5 (>= 3.0 for text >= 96 px or >= 56 px bold); a busy backdrop needs a scrim or dark glass behind it | **block** |
| C11 | collisions | pairwise rect intersection (`text_collisions()`): text vs text; text vs overhang badge; text vs L1 deco; anything outside the canvas without `[data-bleed]` | text-text 0 px² (descender tolerance 24 px²); text-badge 0; text-deco 0 unless deco alpha <= 0.22 and C10 passes | block |
| C12 | bleed_state | `bleed_state()` for every `[data-layer=L1]` shape; count and size of bleed devices | no "tangent"; 1 to 3 bleed devices on dense/pitch content slides; largest >= 380 px; deco area <= 35% of the slide | warn |
| C13 | safe_margin | text rects inside the margins of section 6 | within +/- 2 px | block |
| C14 | overflow | `scrollWidth > clientWidth + 1` or `scrollHeight > clientHeight + 1` on any text container; ellipsis in use | none | block |
| C15 | visual_density | existing `visual_target` (>= 16 dense, >= 6 pitch) plus visual types present: icon plate, ring/chart, drawn structure, photo/screenshot | >= 4 distinct types dense, >= 2 pitch | block |
| C16 | empty_area | replace `flat_area` with `empty_report()`: share of ink-free 20 px cells (luminance range < 30 at 640x360) and the largest empty rectangle | content slides: share <= 0.20 / 0.36, largest rectangle <= 0.060 / 0.10; cover and section: largest rectangle <= 0.18 | block |
| C17 | palette | convert chromatic pixels outside `[data-photo]` to Lab; share within dE76 <= 14 of a palette token; hue families | >= 90%; <= 1 family + neutrals + gold | warn |
| C18 | hierarchy | font-size ratios: title / body, hero numeral / body; count of elements at the maximum size | title/body >= 1.8 dense, >= 2.3 pitch; hero/body >= 3.5; exactly one hero | warn |
| C19 | line_length | characters per rendered line (Range rects) | Latin 28 to 60 dense cards, <= 72 pitch panels; CJK 14 to 32 | warn |
| C20 | text_alpha | effective alpha of text colour and ancestors' opacity | >= 0.60 unless `[data-ghost]`; no text on a ghost numeral | block |
| C21 | z_order | DOM order: L0, L1, L2, L3, L4; text after every deco | strict | warn |
| C22 | icon_consistency | one icon set, plate sizes in {40,48,56,64,72,96}; number of plates >= 72 px | one set; >= 4 on dense | warn |
| C23 | numerals | KPI numerals use `tabular-nums` and share a baseline within a row (+/- 1 px) | yes | warn |
| C24 | monotony | no 3 consecutive slides with the same archetype; clusters of identical-size surfaces | cluster <= 4 unless chart or table | warn |
| C25 | pptx_parity | after export, every text run's typeface is in the allowed list; every `P` primitive appears in `pptx_fallbacks`; render PPTX through LibreOffice and compare with the HTML PNG (SSIM) | typefaces ok; listed; SSIM >= 0.80 (warn only) | warn |
| C26 | private_gate | existing `check_repo_clean` and "no third-party mark" tests | unchanged | block |

### 12.2 DOM extraction snippet (run in the page; returns what C2, C7, C9, C11, C14, C20 need)

```js
() => {
  const R = e => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
  const text = [...document.querySelectorAll('[data-x="text"]')].map(e => {
    const cs = getComputedStyle(e); return { r: R(e), px: parseFloat(cs.fontSize), w: +cs.fontWeight, fam: cs.fontFamily,
      color: cs.color, lh: parseFloat(cs.lineHeight), clip: e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1,
      empty: !e.textContent.trim(), ghost: e.hasAttribute('data-ghost') };
  });
  const spans = [...document.querySelectorAll('.hl,mark,strong,em')].map(e => ({ r: R(e), empty: !e.textContent.trim(), color: getComputedStyle(e).color }));
  const cards = [...document.querySelectorAll('[data-card]')].map(c => ({ r: R(c), kids: [...c.querySelectorAll('[data-x]')].map(R) }));
  const deco = [...document.querySelectorAll('[data-layer="L1"]')].map(e => ({ r: R(e), a: +getComputedStyle(e).opacity }));
  return { text, spans, cards, deco };
}
```

Fonts: `cdp = await page.context.new_cdp_session(page); await cdp.send("DOM.enable"); await cdp.send("CSS.enable")`, then `CSS.getPlatformFontsForNode` per node id.

### 12.3 Calibration note (measured, 13 Dec 2026)

On 640x360 thumbnails with 20 px cells and luminance range < 30: references (28 dense, 10 pitch non-banner slides) give ink-free share 0.16 / 0.30 and largest empty rectangle mean 0.029 (max 0.056) / 0.069 (max 0.139); our current previews give 0.27 and 0.049 (max 0.087) dense, 0.48 and 0.085 (max 0.115) pitch. The old `flat_area` (RGB std < 3.5) gave 0.18 to 0.30 on dense slides, which hides the problem because the dot-grid texture on our cards has std above 3.5. The thresholds in C16 sit between the two groups. Our previews were thumbnails, so first thing the implementer does is run `empty_report()` on full-resolution renders of the 14 preview slides and tune C16 by at most +/- 0.03 if the numbers move. Do not tune by looking at the references' images (private).

### 12.4 Tests to add (pytest)

1. `test_fonts_loaded`: render a title with `font-family:"Noto Serif SC"` unloaded → C1 fails (this reproduces today's Times fallback).
2. `test_empty_highlight`: spec title with `{hl}{/hl}` empty → C5 fails; fixed title passes.
3. `test_bleed_tangent`: circle at x = W - 10 fails, x = W + 60 passes.
4. `test_card_fill`: card with 3 rows over 664 px fails; with viz band passes.
5. `test_text_over_photo`: white text over a bright sky without scrim fails C10, with `--scrim-bottom` passes.
6. `test_collision`: two text boxes overlapping by 30 px² fail.
7. `test_primitives_xml`: every function in `shapes.py` returns well-formed XML and the same bytes for the same seed.
8. `test_gallery_golden`: hash of each primitive's default SVG.

---

## 13. Implementation order and acceptance

| Step | Work | Done when |
|---|---|---|
| 1 | Vendor fonts (OFL), `@font-face`, wait for `fonts.ready`, gates C1, C2, C5, C13, C14 | the two broken titles fail before the fix and pass after; no Times anywhere |
| 2 | Tokens: colour, alpha, elevation, radius, spacing, grid, type scale as CSS variables in the pack JSON and `style.py` | preset JSON has the scale of 3.4 and grid of section 6; `type` values replaced |
| 3 | Port `primitives.py` to `shapes.py` with the golden hash test; wire `data-x="pic"` and native N versions | gallery matches `reference/gallery.png` |
| 4 | Icon plate component (8.1) | every icon on both presets is a plate; >= 4 at 72+ on dense |
| 5 | Re-layout archetypes: D1 to D8, then P1 to P10 with the fill algorithm (10.0) | each archetype renders with C9 and C16 passing |
| 6 | Critic: C3, C4, C6 to C12, C15 to C24 | the 14 preview slides produce a sensible report; thresholds calibrated (12.3) |
| 7 | PPTX parity: glass bake, shadow layer export, fonts and fallbacks list | C25 passes |
| 8 | Re-render the two preview sheets and attach them to the PR | block-severity checks green |

Acceptance for the PR: both preset contact sheets show (a) no fallback fonts, (b) no empty cards, (c) at least two curve/bleed devices per slide, (d) a drawn structure on each content slide, (e) every body size >= 26 px dense / 30 px pitch, (f) block checks green in CI.

**Public repo contents:** fonts plus their OFL licence text, `shapes.py`, token JSON, critic checks, tests, and a sanitised copy of this spec as `docs/DESIGN-CRAFT.md` with section 2 (comparison with the private references) and any file paths on the private workstation removed. Never commit anything from `style-library/`.

---

## 14. External skills found (see SOURCES.md for URLs and licences)

| Skill | Licence | What we adopt |
|---|---|---|
| anthropics/skills `frontend-design`, `canvas-design`, `theme-factory`, `brand-guidelines`, `pptx` | Apache-2.0 (folder LICENSE.txt and repo README) | non-default aesthetic choices and the "tells" list [S1]; craft-first, minimal-text, nothing-overlaps-the-edge rule [S2]; 10 token themes [S4]; dominance 60-70%, motif, size contrast, no accent lines [S3] |
| nextlevelbuilder/ui-ux-pro-max-skill | MIT | contrast 4.5:1, no emoji icons, searchable palettes/fonts/charts databases |
| ShivaPrasadNayak/brief-to-design-skill | MIT | hierarchy ratios, composition library, minimum slide sizes, `contrast.py` |
| vercel-labs/agent-skills `web-design-guidelines` | MIT (stated in the repo README; no LICENSE file) | tabular-nums, text-wrap balance, empty-state handling (the empty-span bug), curly quotes |
| noskillish/slides `deck-system` | MIT | "bold anchor + dim extension" headline pattern; storytelling formats |
| bmad-labs/skills `slide-maker` | MIT | downloaded for reference only; no rule was taken from it |

Suggested follow-up (not part of this PR): register a Netie "deck-craft" skill that points the deck-engine director at this spec's sections 3 to 8 and 11.
