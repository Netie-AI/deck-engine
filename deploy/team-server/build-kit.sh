#!/bin/sh
# Builds the offline kit on a machine with internet (run from the deck-engine repo): code, Python 3.12, wheels for x86_64 and aarch64, llama.cpp.
#   sh deploy/team-server/build-kit.sh OUT_DIR DROPCONVERT_REPO
# Models come separately: run get-models.ps1 in OUT_DIR on a Windows laptop (or the same curl lines on Linux).
set -e
OUT=$1; DC=$2; HERE=$(cd "$(dirname "$0")" && pwd); DE=$(cd "$HERE/../.." && pwd)
mkdir -p "$OUT/app" "$OUT/wheels" "$OUT/runtime" "$OUT/bin" "$OUT/models"
cp "$HERE"/probe.sh "$HERE"/install.sh "$HERE"/kb-worker.sh "$HERE"/team-deck.service "$HERE"/get-models.ps1 "$HERE"/README.md "$OUT/"
cp "$HERE/requirements-server.txt" "$OUT/app/"
rm -rf "$OUT/app/deck-engine" "$OUT/app/dropconvert"
git -C "$DE" archive --format=tar HEAD deck_engine examples app_studio doc_studio intake gates requirements.txt | (mkdir -p "$OUT/app/deck-engine" && tar -x -C "$OUT/app/deck-engine")
git -C "$DC" archive --format=tar HEAD | (mkdir -p "$OUT/app/dropconvert" && tar -x -C "$OUT/app/dropconvert")
( git -C "$DE" log -1 --format='deck-engine %h %cd %s' --date=short; git -C "$DC" log -1 --format='dropconvert %h %cd %s' --date=short ) > "$OUT/app/VERSION.txt"
PBS=20251217
for a in x86_64 aarch64; do
  f="cpython-3.12.12+$PBS-$a-unknown-linux-gnu-install_only_stripped.tar.gz"
  [ -f "$OUT/runtime/$f" ] || curl -sfL -o "$OUT/runtime/$f" "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS/$f" || echo "WARN: no Python runtime $a ($f)"
  for v in 312 311 310; do
    d="$OUT/wheels/$a-cp$v"; mkdir -p "$d"
    pip download -q -d "$d" --only-binary=:all: --platform manylinux2014_$a --platform manylinux_2_28_$a --platform manylinux_2_17_$a \
      --python-version ${v%??}.${v#?} --implementation cp -r "$HERE/requirements-server.txt" 2>"$d.err" || echo "WARN: some wheels missing for $a cp$v (see $d.err)"
  done
done
mkdir -p "$OUT/wheels/any"
pip download -q -d /tmp/sdist --no-binary=:all: --no-deps opencc-python-reimplemented 2>/dev/null && pip wheel -q -w "$OUT/wheels/any" --no-deps /tmp/sdist/* || true
LL=$(curl -sf https://api.github.com/repos/ggml-org/llama.cpp/releases/latest | python3 -c "import sys,json; print(json.load(sys.stdin)['tag_name'])")
for pair in "x86_64 ubuntu-x64" "aarch64 ubuntu-arm64"; do
  set -- $pair
  f="llama-$LL-bin-$2.zip"
  if [ ! -d "$OUT/bin/llama-$1" ]; then
    curl -sfL -o "/tmp/$f" "https://github.com/ggml-org/llama.cpp/releases/download/$LL/$f" && mkdir -p "/tmp/ll-$1" && python3 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "/tmp/$f" "/tmp/ll-$1" \
      && d=$(dirname "$(find /tmp/ll-$1 -name llama-server | head -1)") && mkdir -p "$OUT/bin/llama-$1" && cp -r "$d"/* "$OUT/bin/llama-$1/" && chmod +x "$OUT/bin/llama-$1"/* || echo "WARN: llama.cpp $LL $2 not found"
  fi
done
echo "llama.cpp $LL" >> "$OUT/app/VERSION.txt"
du -sh "$OUT"/* 2>/dev/null
