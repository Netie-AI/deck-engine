---
name: media-studio
description: Posters, notices, greeting cards, award sheets, schedules, banners, pictures, short clips and voice lines, made by Media Studio on this computer. Use when the user wants any of these, in Chinese or English.
user-invocable: true
---

# Media Studio

It runs on this computer at `http://127.0.0.1:8795` (the same program as Deck Studio). Never ask a picture model for a picture with words in it: words are set as real type by these tools and read back from the finished file.

1. `GET /api/media/tools` lists the tools and their arguments. `POST /api/media/tools/<name>` runs one with JSON arguments.
2. Poster, notice, card, award, schedule, banner: `media_poster`. Put every word that must be on it into `brief`, one per line, with labels: `Title:`, `Time:`, `Venue:`, `Speaker:`, `Link:` (or the Chinese ones). Use only what the user said. A missing time or place is a question to the user, not a guess.

```
curl -s http://127.0.0.1:8795/api/media/tools/media_poster -H "Content-Type: application/json" -d @brief.json
```

3. Read the answer. `ok: true` and an empty `not_passed` is a pass. Tell the user every line in `not_passed`, also those marked `skipped`: a check that did not run is not a pass. Give the user `page` and the paths in `files`.
4. Changes: `media_change` with `item` and `say`, for example `title: ...; make it blue; phone size`. Do not start a new poster for a change.
5. Money: without `spend_up_to` only free routes are used. Clips are billed per second and pictures each. Say what it will cost and set `spend_up_to` only after the user names an amount.
6. `status: running`: call `media_status` with the item. Do not order again: an order already placed is picked up.
7. No names, staff numbers, customer names or addresses in `scene`. Company content stays on this computer and the intranet.
