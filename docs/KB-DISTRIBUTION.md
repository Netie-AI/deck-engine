# KB distribution: one shared, de-identified KB for every user

How the template KB reaches every colleague's Deck Studio from the company server, stays up to date, and never
shows a name, a customer or a page of the original content. Code: `deck_engine/studio/kb_pack.py`. Server kit:
`deploy/kb-server/`. Tests: `tests/test_kb_pack.py`.

## The picture

```
owner laptop (MSI)                         company server (intranet only)          every user (NetieDeck.exe)
originals + full KB                        static files, nginx                     ~/.deck-studio/kb/shared
  kb_extract  -> ~/.deck-studio/kb    -->   latest.json                       -->   on start, then daily:
  kb_pack build (scrub, gate, sign)         releases/<version>/manifest+sig         read latest.json
  kb_pack publish -> copy to server         objects/<sha256>.<ext> (immutable)      fetch only new objects
                                            app/NetieDeck.exe + signed app.json     check signature + sha256
originals never leave this machine          NetieDeck.exe, netiedeck.json           switch in one rename
```

Three things move, all signed by one key that only the owner holds:

1. **KB pack**: blank page pictures, editable blank slides, slot specs. Optional `templates.sqlite`
   (structure-only or polished native slides; leak-gated). Versioned `YYYY.MM.DD-N`.
   Structure-only conversion (two steps; covers quality 1+ cards, editable canvas pages, and kb_polish
   weak rows with `--retry-weak`):
   (a) on the NAS / owner machine, no model: `python -m deck_engine.studio.kb_structure export --kb /kb --out structure.json [--min-quality 1] [--retry-weak STATE]`
   writes a leak-gated JSON file (no pictures, no words).
   (b) on a connected machine: `python -m deck_engine.studio.kb_structure redraw --in structure.json --out /state --via gemini`
   refuses any file that was not produced and gated by (a). Gemini uses Authorization: Bearer and
   `gemini-flash-latest` (override with DECK_STUDIO_LLM_MODEL). One-machine: `... run --kb /kb --out /state --via auto`
   (ascend on the plaza, otherwise text-only; never Gemini from ascend).
2. **Delta**: a release lists every object by sha256; a client downloads only the objects it lacks. The same is
   available as a zip (`kb-pack-<old>-to-<new>.zip`) for machines with no network to the server.
3. **The app**: a new `NetieDeck.exe` with a signed `app.json`; the running exe swaps it in for the next start.

## What a shared page keeps and loses

| Kept | Never shared |
|------|--------------|
| blank picture (`.blank.jpg`, words removed) | the page picture, any text (masked or not) |
| editable blank slide, slots named `S3 header` | file names, folders, item ids (ids are a keyed hash) |
| slot specs: role, box, char budget, size, colour | notes, comments, alt text, hyperlinks, embedded files |
| archetype, counts, quality score, function label | document properties (author, title, company, dates) |
| icons and line art | photos and screenshots (the page is left out), logos |

**Leak gate.** Before a page ships, everything a person could read from it is checked: slide text runs, shape
names and descriptions, chart XML (categories, series names, cached values), the chart's embedded workbook,
SmartArt data. Terms checked:

- every word in the owner's file names and folder paths (people, customers, projects), from `inventory.csv`;
- built-in sensitive words: 转正, 答辩, 试用期, 绩效, 考核, 薪酬, 职级, 晋升, 机密, probation, salary, confidential ... (`SENSITIVE`);
- `--deny terms.txt`: one term per line, for names that are not in any file name (colleagues, customers, sites);
- emails, phone numbers, staff ids (`w00123456`, 8-digit numbers).

A hit drops the page and is counted in `reports/<version>.json` (kept on the owner laptop, never published: it
names the terms that cost pages). Hits on masters and layouts (footers such as 汇报人)
are emptied in place. The gate fails closed: nothing ships on a warning. Photos stay out unless `--allow-photos`
(only after looking at every page, since the blank picture shows the photo).

## Company server setup (once)

Needs: any Linux box on the intranet with Docker (or plain nginx), about 2 GB disk per 5 releases.

1. Folders:
   ```
   sudo mkdir -p /srv/netie/kb /opt/netie
   sudo git clone <repo> /opt/netie/deck-engine        # only for the health check script
   ```
2. Serve it, bound to the intranet address only:
   ```
   cd /opt/netie/deck-engine/deploy/kb-server
   cp .env.example .env        # set BIND_IP to the server's 192.168.x.x / 10.x address, PORT, SITE
   docker compose up -d
   curl http://<BIND_IP>:8080/healthz        # ok
   ```
   No Docker: point any web server at `/srv/netie/kb` with the rules in `nginx.conf` (GET and HEAD only, no
   listing, `latest.json` not cached, `objects/` cached forever).
3. Access: the pack holds no names or content, so intranet-wide read is fine. To limit it to the team, set
   `KB_TOKEN` in `.env`; users then set `DECK_STUDIO_KB_PACK_TOKEN` (never put it in `netiedeck.json`).
4. Publishing rights: only the owner writes to `/srv/netie/kb` (an SMB share `\\server\netie-kb` or SSH).
5. Health: `crontab -e` -> `*/30 * * * * SITE=/srv/netie/kb /opt/netie/deck-engine/deploy/kb-server/healthcheck.sh || logger -t netie-kb FAIL`.
   It checks the URL answers and that the published release is whole: signature, every object, every hash.

## Publish a KB version (owner)

```
powershell -ExecutionPolicy Bypass -File deploy\kb-server\publish.ps1 -Server \\192.168.1.20\netie-kb
```

It runs, in order: `kb_pack build` (scrub, gate, sign; the key is made on first use at
`%USERPROFILE%\.deck-studio\kb-pack.key`), `publish` into a local `_site`, `verify-site`, then copies objects and
releases to the server and moves `latest.json` last. Read `reports/<version>.json` each time: pages seen, shared,
dropped and why, and `gate_hits` (terms that cost pages). A generic word wrongly caught goes in
`%USERPROFILE%\.deck-studio\kb-allow.txt` (`--allow`); a name the gate missed goes in `kb-deny.txt` (`--deny`).

By hand:
```
python -m deck_engine.studio.kb_pack build --kb %USERPROFILE%\.deck-studio\kb --out D:\kb-releases --key %USERPROFILE%\.deck-studio\kb-pack.key [--deny kb-deny.txt]
python -m deck_engine.studio.kb_pack publish --release D:\kb-releases\2026.12.15-1 --site \\192.168.1.20\netie-kb
python -m deck_engine.studio.kb_pack verify-site --site \\192.168.1.20\netie-kb
```

## Publish a new NetieDeck.exe

CI builds it (`.github/workflows/netiedeck.yml`, artifact `NetieDeck`), with its version stamped in
`deck_engine/build_info.json`. Then:
```
python -m deck_engine.studio.kb_pack publish-app --exe NetieDeck.exe --site \\192.168.1.20\netie-kb --key %USERPROFILE%\.deck-studio\kb-pack.key --version 2026.12.15.0930
```
Use the version from the exe's `build_info.json`. Running copies download it on their next start, check the
signature and sha256, and use it from the start after.

## Onboard a user

1. Put `netiedeck.json` next to `NetieDeck.exe` on the server (from `netiedeck.example.json`): the server URL and
   the public key (the `pub` value in any `releases/<version>/manifest.sig`). Pinning the key here means a pack
   signed by anyone else is refused, even on the first run.
2. The user downloads both files into one folder and opens `NetieDeck.exe`. On start it imports any
   `kb-pack-*.zip` it finds next to the exe, in Downloads or on the Desktop, then asks the server.
3. Offline machines: copy `kb-pack-<version>-full.zip` (and later the delta zips) next to the exe.
4. Check: `GET http://127.0.0.1:<port>/api/kb/pack` shows the version; the template picker lists `shared` pages.

## Updates, rollback, backup

- **Users** check at start and every 24 h (`kb_pack.loop`); `POST /api/kb/pack/update` checks now.
- **Roll back for everyone**: `kb_pack publish --release <older release folder> --site ...` moves `latest.json`
  back. Clients only update when the version differs, so they follow.
- **Roll back one machine**: `python -m deck_engine.studio.kb_pack rollback` (the previous pack is kept).
- **Prune**: `kb_pack prune --site /srv/netie/kb --keep 5` keeps the newest five releases and the objects they use.
- **Backup**: the signing key (`kb-pack.key`) in the password manager; it is the only thing that cannot be rebuilt.
  Lose it and every user has to take a new `netiedeck.json`. Releases can be rebuilt from the KB.

## Security summary

| Risk | Control |
|------|---------|
| Names, customers, content leak | text never shipped; leak gate on everything readable; photos out; build report |
| A fake pack or exe on the network | ed25519 signature, key pinned in `netiedeck.json` or on first use |
| A broken or half copied release | content-addressed objects, sha256 checked on download, `latest.json` moved last |
| Server exposed outside | bound to the intranet IP, GET only, optional token, no listing |
| Company content to outside AI | unchanged: law 3, only the `ascend` provider sees company content; the pack has none |
| Originals copied around | never: originals stay on the owner laptop and NAS; only `kb_extract` output feeds the build |

## Not done yet

- Real counts from the full KB are in `docs/LEARNING-LOG.md` (latest round), not here.
- The deny list from file names misses names that appear only inside pages; keep `kb-deny.txt` current.
- The `--allow-photos` route needs a page-by-page look; no tool for that review yet.
