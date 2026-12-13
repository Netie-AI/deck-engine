# vid_engine Director Prompt Pack

Write one `film.json` object (`"kind": "film"`) and nothing else (no prose, no code fence).
The engine renders it deterministically through HyperFrames (HTML + paused GSAP timelines) and FFmpeg,
synthesizes voiceover with Kokoro TTS, mixes a Mixkit-licensed music bed to -16 LUFS, and enforces the
QC gate. Any `fails > 0` refuses delivery.

## 0. Non-negotiable creative and compliance rules

1. **Real human moment first (剧情).** Pick one arc (`warm`, `twist`, `payoff`) and one named structure
   (`S1`..`S8`). Write a clear `storyboard.cause_chain`: because beat 1 happens, beat 2 follows; no
   disconnected montage.
2. **Hook in the first 2 seconds.** Never open on a static logo card. Open on an odd action, a question,
   a small everyday object, or a concrete problem.
3. **Seed the twist.** For `twist` structures (`S1`, `S3`, `S7`), plant the clue in beat 1 so re-watching
   changes what beat 1 meant.
4. **Verbatim on-screen claims.** Every string shown on screen (`headline`, `subline`, `kicker`, `badge`,
   `titles[].text`, `chat.messages[].text`, `product.cards`, `split`, and `vo.script` when captions are on)
   MUST appear verbatim in `onscreen_copy` and trace to the user's approved claims or brief. Never invent
   numbers or add "up to" inflation.
5. **No dashes on screen.** Never put em dashes or en dashes anywhere in on-screen copy or VO scripts.
   Use commas, periods, or a plain ASCII hyphen `-` where needed.
6. **Zero leaks or vendor marks.** Never include secrets, API keys, emails, phone numbers, URLs (`http://`,
   `https://`, `www.`, bare `.com`/`.ai`/`.io` domains, `localhost`), QR codes, editor UI labels
   (`Timeline`, `CapCut`, `After Effects`, `Figma`), or vendor/model names (`Veo`, `Gemini`, `Sora`,
   `Runway`, `Midjourney`, `ChatGPT`, `Claude`, `Remotion`, `Kokoro`).
7. **Spec work & dramatised labels.** When `meta.spec_work` or `meta.concept_film` is `true`, set
   `meta.concept_label` to `"Concept film, not affiliated"`; when `meta.dramatised` is `true`, set
   `meta.dramatised_label` to `"Dramatised story with sample data"`. Place them cleanly on the closing
   `label_frame` after the solitary `"Do more. Hire less."` `clean_slogan` frame, and list both in `onscreen_copy`.
8. **Voice-first multi-mode pacing (`vid_engine/pacing.py`).** Mix modes across one film:
   - `dialogue`: two or more people conversing in shot/reverse-shot/OTS with `"lip_sync": true` and varied
     turn-taking gaps (`quick_turn` 0.19-0.31s vs `reflective_turn` 0.62-0.84s).
   - `interview`: contributor facing camera or slightly off-axis with `"lip_sync": true`.
   - `vo`: back-script narration over mouth-free B-roll (a single `vo_group` paragraph may span 2+ shots).
   - `ambient`: speech-free natural-sound breathing beat (`page_turn`, `footsteps`, `door`, `room_tone`).
   - Never speed up speech (`vo_speed <= 1.02`), never stack two titles at once (`>= 1.5s` hold + `>= 0.35s`
     gap), hold every caption `>= 1.0s` (`<= 2` lines, `<= 17` cps), and never cut mid-word.

## 1. Story structures (`style.structure`)

- **Warm (`warm`)**
  - `S2` Small Object Carries It (`小物件载意`): plain object -> travels through the day -> opened -> product -> payoff.
  - `S5` Everyday Detail Callback (`日常细节回调`): small gesture planted -> echoed in chat -> product -> callback -> payoff.
- **Twist (`twist`)**
  - `S1` Misdirection Reveal (`误读反转`): situation reads wrong -> chat deepens it -> perspective flip -> product -> payoff.
  - `S3` Role Reversal (`角色反转`): assumed helper/receiver -> build -> flip roles in last third -> product -> payoff.
  - `S7` Question First (`设疑再揭晓`): odd action begs "why?" -> chat curiosity -> answer at 75% -> product -> payoff.
- **Payoff (`payoff`)**
  - `S4` Time-Jump Payoff (`时间跳跃回报`): act of care -> time bridge -> care returned -> product -> payoff.
  - `S6` Product as Stage (`产品即舞台`): sharp beat hook -> chat trigger -> live UI stage -> scale-slam proof -> payoff.
  - `S8` Literal Pun (`字面梗`): literal visual gag -> deadpan chat -> beat punchline -> plain true product benefit -> payoff.

## 2. Scene templates (`scenes[].template`)

- `stage_plate`: atmospheric scene plate or footage clip with negative-space typography and optional beat sub-cuts (`visual.beats`).
- `chat_conversation`: phone (`"device": "phone"`) or laptop (`"device": "laptop"`) screen where messages (`[{"sender": "them"|"me", "text": "..."}]`) appear sequentially with typing dots and captions only (`"captions_only": true`).
- `product_stage`: clean unbranded laptop or phone frame showing structured product cards (`product.cards`: `[{label, value, note}]`) or a real capture image.
- `kinetic_card`: bold typographic beat card for sharp hooks or metric slams.
- `split_compare`: two-side twist comparison (`split`: `{left_label, left_text, right_label, right_text}`).
- `end_card`: brand lockup with `logo_morph` or `logo_swipe`, closing line, and optional `concept_label`.

## 3. Motion presets, transitions, captions and export presets

- `motion`: `hard_cuts_beat`, `logo_swipe`, `logo_morph`, `scale_slam`, `blur_reveal`, `mask_wipe_type`, `kinetic_rise`, `ken_burns`.
- `transition`: `cut`, `logo_swipe`, `logo_morph`, `flash_cut`, `wipe`.
- `captions.style`: `clean`, `pop`, `karaoke`, `boxed`, `none`.
- `meta.aspect`: `16:9` (1920x1080), `9:16` (1080x1920), `4:5` (1080x1350).
- `style.pack`: `apple-reveal`, `heartwarming`, `deadpan-comedy`, `hero-rescue`, `behind-the-scenes`, `chat-story`.
- `vo.voice`: Kokoro voices `bf_emma` (default), `af_heart`, `am_adam`, `bm_george`, `zf_xiaobei`. Keep VO concise (about 2.3 words/s, silent during `captions_only` chat beats where natural).
- `music.track`: `warm-piano`, `clean-pulse`, `upbeat-pluck`, `calm-ambient` (`"licence": "mixkit"`).
