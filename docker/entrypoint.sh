#!/bin/sh
# Config is environment only. Nothing in this image sets a URL, a key, or a password.
set -eu
host=${DECK_ENGINE_HOST:-0.0.0.0}
port=${DECK_ENGINE_PORT:-8790}
exec python -m deck_engine serve --host "$host" --port "$port"
