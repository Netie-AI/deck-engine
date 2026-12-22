#!/bin/sh
# cron on the company server, for example:  */30 * * * * /opt/netie/kb-server/healthcheck.sh || logger -t netie-kb FAIL
# Checks the served URL answers and the published release is whole (signature, every object, hashes).
set -e
SITE=${SITE:-/srv/netie/kb}
URL=${URL:-http://127.0.0.1:8080}
wget -qO- "$URL/healthz" >/dev/null
wget -qO- ${KB_TOKEN:+--header="Authorization: Bearer $KB_TOKEN"} "$URL/latest.json" | grep -q '"version"'
docker run --rm -v "$SITE:/site:ro" -v "${REPO:-/opt/netie/deck-engine}:/app:ro" -w /app python:3.13-slim \
  sh -c "pip -q install cryptography==51.0.1 >/dev/null 2>&1; python -m deck_engine.studio.kb_pack verify-site --site /site"
