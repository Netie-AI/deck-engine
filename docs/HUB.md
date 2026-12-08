# Template hub

Colleagues contribute PowerPoint decks. Every page is classified and de-identified on their own laptop;
only structure skills (page geometry, counts, colours, fonts, page-type names and label enums) go to a
hub on the NAS. Every Deck Studio install pulls the hub once a day, and the pulled packs become house
style: the deck call reads the high-quality pages that match the requested style first.

Code: `deck_engine/studio/classify.py` (labels), `studio/hub.py` (contribute, upload, pull),
`studio/hub_server.py` (the hub), `studio/learn.py` (`check_skill`, the gate). Tests:
`tests/test_classify.py`, `tests/test_hub.py`.

## Security line (read this first)

- Only structure leaves a laptop. A shared pack is three files: `SKILL.md`, `patterns.json`,
  `style.json`. `learn.check_skill` refuses any key it does not know, any text that is not a known enum
  (page type, element kind, chart kind, label), a colour or a font name, any number past 100000, any
  picture, and any `SKILL.md` that is not exactly the one its JSON generates. Keys are checked by place
  (a font list only in `style.json`, a pack only there, never inside a slide or its labels), a pack is a
  pack shipped with the engine, a font name is at most 48 characters and 6 words with no run of 5 digits,
  and lists are capped (80 slides, 300 elements, 12 fonts, 8 values). It runs three times: on
  the laptop after export, on the laptop right before upload, and on the hub. Pull runs it a fourth time.
- What stays on the laptop: the deck, the slide pictures (deleted after measuring), and
  `STORE/contrib/<id>/report.json` (the file name and the measured signals).
- Font names and colours do leave. A font name is a name; if a team uses a custom font named after a
  project, that name goes too. Check before contributing such a deck.
- Check with company information security before inviting colleagues. Structure without words is still
  a derivative of company documents; they decide whether it may sit on a personal NAS.
- Company laptops may block personal domains (for example `templates.netie.ai`) or the Cloudflare
  Access login. Not verified. Try one laptop before inviting a team.

## Labels (calibrate before trusting them)

Per slide: `archetype` (from `learn.archetype`), `quality` high|mid|low, `style` huawei|other,
`density` low|mid|high, and `score` 0 to 100. All thresholds and weights sit in three dicts at the top of
`classify.py`: `QUALITY` (weights for font, fit, contrast, align, space; cut-offs 0.80 and 0.55),
`STYLE` (distance to the hw-report, huawei-red and huawei-review palettes and fonts; threshold 0.35),
`DENSITY` (40 and 120 words; CJK counted by character, latin by word). They are first guesses. Before
the hub ranks on them, label about 200 real pages by hand, compare with the classifier and move the
numbers.

## Commands

```
python -m deck_engine contribute deck.pptx                         label + export to STORE/contrib/<id>/
python -m deck_engine contribute deck.pptx --upload --hub https://templates.netie.ai --token-file tok.txt
python -m deck_engine hub serve --root /data/hub --port 8797        the hub (127.0.0.1 only)
python -m deck_engine hub token add --root /data/hub --alias kim    prints the token once
python -m deck_engine hub token revoke --root /data/hub --alias kim
python -m deck_engine hub pull --url https://templates.netie.ai     install packs into STORE/skills/hub-<id>/
```

In Deck Studio: Settings (the model button) > Template hub. "Contribute a template (.pptx)" shows every
slide's labels before anything leaves; "Upload to hub" sends the checked skill; "Pull now" pulls. The
studio pulls at start at most once a day when `DECK_STUDIO_HUB_URL` is set. A failed pull is shown in
that box and never stops the studio.

Client settings (environment):

| Variable | What |
|----------|------|
| `DECK_STUDIO_HUB_URL` | the hub, e.g. `https://templates.netie.ai` |
| `DECK_STUDIO_HUB_TOKEN` | the Bearer token (or put it in `STORE/hub/token`, or `--token-file`) |
| `DECK_STUDIO_HUB_PUBKEY` | pin the hub's signing key (hex); otherwise pinned on first pull in `STORE/hub/pubkey` |
| `DECK_STUDIO_HUB_CF_ID`, `DECK_STUDIO_HUB_CF_SECRET` | a Cloudflare Access service token, when Access protects the hub |

## Signing

When the hub has the `cryptography` package it makes an ed25519 key (`ROOT/signing.key`, mode 0600) and
signs every manifest. Clients pin the key on first pull and refuse a manifest whose key changed, whose
signature does not verify, or that comes unsigned from a hub that signed before. Every file is checked
against its sha256 in the manifest. Without `cryptography` the manifest says `"signing": "unsigned"`,
the response carries an `UNSIGNED` note, and the client prints and shows `UNSIGNED`. It is never silent.
To reset a pin after a planned key change, delete `STORE/hub/pubkey` on each client.

## Hub API

| Call | Auth | What |
|------|------|------|
| `GET /v1/manifest` | token (unless `--public-read`) | packs, labels, sha256 per file, contributor alias, created, version, signature |
| `GET /v1/packs/{id}` | token (unless `--public-read`) | `{"id", "files": {...}}` |
| `POST /v1/packs` | token | `{"files": {...}}`; 201 stored, 409 duplicate structure, 413 over 1 MB, 422 refused |
| `DELETE /v1/packs/{id}` | token of the contributor | withdraw; clients remove it on their next pull |
| `GET /healthz` | none | up, and whether it signs |

The hub keeps `ROOT/tokens.json` (sha256 of each token -> alias), `ROOT/packs/<id>/` (the three files
and `meta.json`), `ROOT/state.json` (manifest version) and `ROOT/signing.key`. It never stores or logs a
token (uvicorn access log off). Dedupe is by structural fingerprint: quantized boxes, page types and
palette; the same structure from anyone is one pack. The hub rewrites `SKILL.md` with the name
`hub-<id>`, so no contributor-chosen name is published.

## NAS setup (Docker compose)

The hub and cloudflared run side by side; no port is published to the LAN. The hub binds 0.0.0.0 only
inside the compose network (`DECK_HUB_ALLOW_LAN=1`), and cloudflared reaches it there.

```
/volume1/docker/hub/
  docker-compose.yml
  cloudflared/config.yml
  cloudflared/<tunnel-id>.json      (credentials from `cloudflared tunnel create`)
  data/                             (ROOT: tokens, packs, signing key; back this up)
  deck-engine/                      (a checkout of this repo, read-only in the container)
```

`docker-compose.yml`:

```yaml
services:
  hub:
    image: python:3.13-slim
    working_dir: /app
    volumes:
      - ./deck-engine:/app:ro
      - ./data:/data
      - pipcache:/root/.cache/pip
    environment:
      DECK_HUB_ALLOW_LAN: "1"
      PYTHONDONTWRITEBYTECODE: "1"
    command: >
      sh -c "pip install -q -r requirements.txt cryptography &&
             python -m deck_engine hub serve --root /data --host 0.0.0.0 --port 8797"
    restart: unless-stopped
  cloudflared:
    image: cloudflare/cloudflared:latest
    command: tunnel --no-autoupdate --config /etc/cloudflared/config.yml run
    volumes:
      - ./cloudflared:/etc/cloudflared:ro
    depends_on: [hub]
    restart: unless-stopped
volumes:
  pipcache:
```

The hub imports playwright through the engine but never starts a browser, so no browser download is
needed. Tokens: `docker compose exec hub python -m deck_engine hub token add --root /data --alias kim`.

## Cloudflare Tunnel

1. Install cloudflared on any computer, `cloudflared tunnel login`, then
   `cloudflared tunnel create deck-hub`. Copy the `<tunnel-id>.json` it writes into `cloudflared/`.
2. `cloudflared tunnel route dns deck-hub templates.netie.ai` (needs the DNS on Cloudflare, below).
3. `cloudflared/config.yml`:

```yaml
tunnel: <tunnel-id>
credentials-file: /etc/cloudflared/<tunnel-id>.json
ingress:
  - hostname: templates.netie.ai
    service: http://hub:8797
  - service: http_status:404
```

## Move netie.ai DNS from Spaceship to Cloudflare

1. Cloudflare dashboard > Add a site > `netie.ai` > Free plan. Cloudflare scans the current records.
2. Compare the scanned records with Spaceship's DNS page (A, CNAME, MX, TXT for mail, SPF, DKIM,
   DMARC, any verification TXT). Add anything missing before the switch, or mail and sites break.
3. Cloudflare shows two nameservers (`xxx.ns.cloudflare.com`). In Spaceship: Domain > Nameservers >
   Custom, enter both, save. Turn DNSSEC off at Spaceship first if it is on; turn it on again in
   Cloudflare after the move and give Spaceship the new DS record.
4. Wait for Cloudflare to say the site is active (minutes to 24 h). Check with
   `nslookup -type=ns netie.ai`.

## Cloudflare Access

Zero Trust > Access > Applications > Add > Self-hosted, domain `templates.netie.ai`.

- Policy 1, Allow, Include: Emails (the allow list of colleagues), login method One-time PIN (email
  OTP). This covers anyone opening the hub in a browser.
- Policy 2, Service Auth, Include: Service Token. Make one service token per team (Access > Service
  auth) and give its id and secret to the clients as `DECK_STUDIO_HUB_CF_ID` and
  `DECK_STUDIO_HUB_CF_SECRET`; CLI and studio pulls send them as headers. Without this the CLI gets the
  OTP login page instead of the manifest.
- Session duration: 24 h. The hub's own Bearer tokens stay on: Access is the outer door, tokens decide
  who may upload and withdraw.

## Tokens

- Issue: `hub token add --root ROOT --alias NAME`. The token is printed once; send it privately. Only
  its sha256 is kept.
- Revoke: `hub token revoke --root ROOT --alias NAME` (all tokens of that alias). Packs they uploaded
  stay; withdraw one with `DELETE /v1/packs/{id}` using a token of that alias, or delete
  `ROOT/packs/<id>/` on the NAS (the next manifest drops it and clients remove it).
- Rotate: revoke, then add again.

## Backup

Back up `data/` (tokens, packs, signing key) with the NAS snapshot or Hyper Backup, daily. The signing
key matters: a new key makes every client refuse the hub until its pin is reset. Restoring an older
backup lowers the manifest version; clients accept it and remove packs the backup lacks.
