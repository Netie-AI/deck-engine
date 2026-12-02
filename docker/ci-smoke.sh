#!/bin/sh
# Run the image and wait until Docker reports the HEALTHCHECK healthy.
# Also checks the process user, /health, Noto CJK, and that Chromium starts.
set -eu
image=${1:?image ref}
name=deck-engine-smoke
port=${DECK_ENGINE_PORT:-8790}
docker rm -f "$name" >/dev/null 2>&1 || true
docker run -d --name "$name" --shm-size=1g -p "${port}:${port}" \
  -e "DECK_ENGINE_PORT=${port}" "$image" >/dev/null
cleanup() {
  rc=$?
  if [ "$rc" -ne 0 ]; then
    docker logs "$name" || true
  fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  exit "$rc"
}
trap cleanup EXIT
st=none
i=0
while [ "$i" -lt 40 ]; do
  alive=$(docker inspect --format '{{.State.Status}}' "$name")
  st=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$name")
  echo "status=$alive health=$st"
  if [ "$alive" != "running" ]; then
    echo "container left running state"
    exit 1
  fi
  if [ "$st" = "healthy" ]; then
    break
  fi
  if [ "$st" = "unhealthy" ]; then
    echo "healthcheck failed"
    exit 1
  fi
  i=$((i + 1))
  sleep 3
done
if [ "$st" != "healthy" ]; then
  echo "timed out waiting for healthy"
  exit 1
fi
uid=$(docker exec "$name" id -u)
gid=$(docker exec "$name" id -g)
echo "uid=$uid gid=$gid"
[ "$uid" = "1200" ]
[ "$gid" = "1200" ]
docker exec "$name" python -c "import json,os,urllib.request; port=os.environ.get('DECK_ENGINE_PORT','8790'); body=json.load(urllib.request.urlopen('http://127.0.0.1:%s/health'%port, timeout=3)); assert body.get('ok') is True, body; print(body)"
docker exec "$name" sh -c 'test ! -e /app/.env && test ! -d /app/.git'
docker exec "$name" sh -c 'fc-list :lang=zh | grep -iq noto'
echo "noto-cjk ok"
docker exec "$name" python -c "import os; from playwright.sync_api import sync_playwright; args=os.environ.get('DECK_ENGINE_CHROMIUM_ARGS','').split(); p=sync_playwright().start(); b=p.chromium.launch(args=args); page=b.new_page(); page.set_content('<p>ok</p>'); b.close(); p.stop(); print('chromium-ok')"
echo "smoke ok"
