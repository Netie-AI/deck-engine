#!/bin/sh
# Turns finished uploads into KB pages, rebuilds them as editable pages, labels pictures with the local model and files every page by
# business moment. Time-boxed rounds that carry on where the last one stopped; started by start.sh, the third argument names it for pgrep.
HOME_DIR=$1; P=$2
cd "$HOME_DIR/app/deck-engine"
while true; do
  "$P" -m deck_engine.studio.kb_extract run "$HOME_DIR/data/store" --out "$HOME_DIR/data/extract" --budget 900
  "$P" -m deck_engine.studio.kb_editable run --bundle "$HOME_DIR/data/extract" --src-root "$HOME_DIR/data/store" --images off --budget 900
  "$P" -m deck_engine.studio.kb_caption run --bundle "$HOME_DIR/data/extract" --url "${DECK_STUDIO_LLM_BASE_URL:-http://127.0.0.1:8001/v1}" --model local --budget 600
  "$P" -m deck_engine.studio.kb_fill dissect --kb "$HOME_DIR/data/extract" --state "$HOME_DIR/data/state" --workers 2
  "$P" -m deck_engine.studio.kb_polish run --kb "$HOME_DIR/data/extract" --state "$HOME_DIR/data/state" --mask "$HOME_DIR/data/mask-terms.txt" --workers 2 --budget 900
  sleep 600
done
