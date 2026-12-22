# Media Engine (Media Studio)

The fourth class of the studio: Deck, Doc, App and **Media**. Posters, notices, cards, award sheets, schedules,
banners, pictures, short clips and voice lines. Package `media_engine/`, page `/media/`, routes `/api/media/...`.

## The one rule

A picture model draws the scene. It never draws a word. Words, figures, the QR code and the logo are set on top as
real type by the browser, then read back from the finished file. The words of a poster are never sent to the
picture model, and a picture that arrives with letters of its own is refused.

## Flow

```
brief -> plan (rules, or a model behind the fact guard) -> picture (free first) -> type -> judge -> repair -> files -> open the files again
```

| Step | Module | What it decides |
|------|--------|-----------------|
| Plan | `plan.py` | occasion, layout, palette, fields. Labelled lines ("Time: ...") are taken as they are. Guard: a figure, date, link or e-mail not in the brief is refused; a model is sent back once, then the rules win |
| Scene | `prompts.py` | five elements scored 0-100, empty words and "no X" removed, quoted words handed to the type layer, one change per 3-4 s in a clip |
| Picture | `work.find_picture` | the ladder below, several candidates, best by measurement |
| Type | `poster.py` | eight layouts, six sizes, one fitting rule used by the live page and the printing browser |
| Judge | `check.py` | words letter for letter, inside, overlap, size, contrast on the real pixels, OCR read-back, stray letters, QR decoded, files reopened |
| Repair | `render.py` | stronger veil, other side, other layout. Never a changed or dropped word |
| Clip | `film.py` | type over a clip with ffmpeg, a moving poster with no model, frames checked |
| Voice | `work.make_voice` | one file per line, start and end times, .srt |

A check that could not run is `skipped` with the reason (no OCR package, no OpenCV, no ffmpeg). It is never a pass.

## Free first, and never paid twice

Picture ladder in `auto`: a picture already made for the same scene -> the FREE plaza key -> a free-licence photo ->
the engine's own drawing. A paid key is used only when the person ticks it for this job, up to the amount they typed.
The price is read from the plaza's own list; when it cannot be read the page says so and a limited job is refused.
Which key answered, and which were passed over and why, is in the item's log.

An order is written to the item before the wait begins, so a closed laptop picks it up. An order is sent again only
when the plaza certainly did not take it (connection refused, 429, 503). A timeout after sending, 502 or 504 stops
with a message: it may have been taken.

## Settings (environment, or ~/.deck-studio/.env for the keys)

| Name | For |
|------|-----|
| ASCEND_API_FREE, _DEF, _KEY, _MAX | the same keys the Deck tab uses, tried in this order |
| MEDIA_BASE_URL | another endpoint with the same task API |
| MEDIA_IMAGE_MODEL, MEDIA_VIDEO_MODEL, MEDIA_VOICE_MODEL | other model ids |
| MEDIA_PRICE_IMAGE, MEDIA_PRICE_VIDEO | price per picture and per second when the list cannot be read |
| MEDIA_FFMPEG | path of ffmpeg |
| PEXELS_API_KEY | more free photos |

## For an agent (GDE Claw)

`GET /api/media/tools` lists `media_poster`, `media_change`, `media_moving_poster`, `media_picture`, `media_clip`,
`media_voice`, `media_status`. `POST /api/media/tools/<name>` runs one and answers with `ok`, `not_passed` and the file
paths. The skill is `gdeclaw_plugin/skills/media-studio/SKILL.md`, installed with the plugin (0.3.0).
No `spend_up_to` in the call means free routes only.

## Command line

```
.venv\Scripts\python.exe -m media_engine poster brief.txt --size a4 --layout split --picture photo.jpg -o out\poster
.venv\Scripts\python.exe -m media_engine motion brief.txt --size phone -o out\film
```

## Shell

`static/shell.js` and `shell.css` are the navigation, activity panel, language and theme row of every tab. A new tab
is one line in `TABS`. Alt+1 to Alt+7 switch tabs. Under 900 px the tabs move to a bar at the bottom. The language
button changes the shell and the Media tab; the Deck, Doc and App pages keep their own language.

## Film

The Film button opens `/video/` (package `vid_engine/`, docs/VID-ENGINE.md): one line is one shot, then a storyboard, a timeline and an
MP4. It uses this package's plaza connector for the voice and this package's ffmpeg; clips made here can be put behind its shots.

## Known limits

- Not run against the live plaza yet: the connector is tested against `tests/fake_plaza.py`, a stand-in over real HTTP.
- Uploaded pictures are used as they are. Editing or animating an uploaded photo of a person is left out on purpose.
- The picture model redraws the whole frame on an edit, so there is no "fix the hand" button: ask for candidates.
- Fonts come from the computer. The PNG, JPG and PDF look the same everywhere; the PowerPoint file uses Microsoft
  YaHei and Arial, so its letter shapes differ a little.
- Personal data in a scene is refused for the patterns `studio/privacy.py` knows. It does not know every name.

## Tests

`pytest tests/test_media_engine.py -q` (Chrome needed; OCR and ffmpeg tests skip when missing). Every gate has a test
that makes it fail.
