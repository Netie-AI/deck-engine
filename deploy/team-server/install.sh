#!/bin/sh
# Team Deck server: colleagues upload decks with the papers behind them, the server sorts, links and learns, AI runs on this box.
#   sh install.sh            install or update, start, print the address to send to colleagues
#   sh install.sh --check    only the server check
# Everything comes from this folder: no internet is needed. Runs as a normal user; with root it also adds a system service.
set -e
KIT=$(cd "$(dirname "$0")" && pwd)
sh "$KIT/probe.sh"
[ "$1" = "--check" ] && exit 0
. "$KIT/probe.env"
HOME_DIR=${TEAM_DECK_HOME:-$HOME/team-deck}
mkdir -p "$HOME_DIR/data/state/polished" "$HOME_DIR/data/made" "$HOME_DIR/logs" "$HOME_DIR/app"
[ ! -d "$KIT/seed" ] && ls "$KIT"/TeamDeck-seed*.zip >/dev/null 2>&1 && (command -v python3 >/dev/null && python3 -m zipfile -e "$(ls "$KIT"/TeamDeck-seed*.zip | head -1)" "$KIT" || unzip -q "$(ls "$KIT"/TeamDeck-seed*.zip | head -1)" -d "$KIT") || true
[ -f "$HOME_DIR/data/state/templates.sqlite" ] || { [ -f "$KIT/seed/templates.sqlite" ] && cp "$KIT/seed/templates.sqlite" "$HOME_DIR/data/state/" && cp "$KIT"/seed/polished/*.jpg "$HOME_DIR/data/state/polished/" 2>/dev/null; } || true
case "$ARCH" in x86_64|amd64) A=x86_64 ;; aarch64|arm64) A=aarch64 ;; *) echo "STOP: $ARCH is not supported (x86_64 or aarch64)"; exit 1 ;; esac

# 1. Python: the system one when the kit has wheels for its version, else the kit's own Python 3.12
if [ -n "$PYTHON" ]; then
  SV=$("$PYTHON" -c 'import sys; print(f"{sys.version_info[0]}{sys.version_info[1]}")')
  [ -d "$KIT/wheels/$A-cp$SV" ] || PYTHON=""
fi
if [ -z "$PYTHON" ] && [ -x "$HOME_DIR/python/bin/python3" ]; then PYTHON="$HOME_DIR/python/bin/python3"; fi
if [ -z "$PYTHON" ]; then
  echo "== unpacking the kit's Python 3.12 for $A"
  tar -xzf "$KIT"/runtime/cpython-3.12*-"$A"-unknown-linux-gnu-install_only*.tar.gz -C "$HOME_DIR"
  PYTHON="$HOME_DIR/python/bin/python3"
fi
V=$("$PYTHON" -c 'import sys; print(f"{sys.version_info[0]}{sys.version_info[1]}")')
[ -d "$HOME_DIR/venv" ] || "$PYTHON" -m venv "$HOME_DIR/venv"
P="$HOME_DIR/venv/bin/python"
echo "== installing packages offline (wheels/$A-cp$V)"
"$P" -m pip install -q --no-index --find-links "$KIT/wheels/$A-cp$V" $( [ -d "$KIT/wheels/any" ] && echo --find-links "$KIT/wheels/any" ) -r "$KIT/app/requirements-server.txt"

# 2. Code: copy the two apps (an update keeps data/)
rm -rf "$HOME_DIR/app/dropconvert" "$HOME_DIR/app/deck-engine"
cp -r "$KIT/app/dropconvert" "$KIT/app/deck-engine" "$HOME_DIR/app/"

# 3. Settings, made once (team code and admin token are random; change them in team-deck.env)
ENVF="$HOME_DIR/team-deck.env"
if [ ! -f "$ENVF" ]; then
  umask 077
  rnd() { "$P" -c "import secrets; print(secrets.token_urlsafe($1))"; }
  cat > "$ENVF" <<EOT
# colleague page
TEAM_PORT=$PORT
HUB_TEAM_CODE=$(rnd 6)
HUB_EMAIL_DOMAINS=huawei.com
HUB_MAX_MB=500
HUB_DAILY_MB=5000
# owner page (this machine only; from your laptop: ssh -L $ADMIN_PORT:127.0.0.1:$ADMIN_PORT this-server)
ADMIN_PORT=$ADMIN_PORT
HUB_TOKEN=$(rnd 24)
# AI: the Ascend Model Plaza when a key is set here, else the local model below
ASCEND_API_KEY=
AI_PORT=$AI_PORT
AI_MODEL_SIZE=$MODEL_SIZE
AI_SLOTS=$AI_SLOTS
AI_THREADS=$THREADS
EOT
  umask 022
fi
. "$ENVF"

# 4. Local AI: llama.cpp server with the model the RAM allows (an Ascend NPU uses the CANN build when the kit has it)
MODEL=$(ls "$KIT"/models/*"${AI_MODEL_SIZE}"*Q4_K_M*.gguf 2>/dev/null | head -1)
[ -n "$MODEL" ] || MODEL=$(ls "$KIT"/models/*Q4_K_M*.gguf 2>/dev/null | grep -v mmproj | sort | head -1)   # the smallest one the kit has
MMPROJ=$(ls "$KIT"/models/*"${AI_MODEL_SIZE}"*mmproj*.gguf 2>/dev/null | head -1)
LL="$KIT/bin/llama-$A"; [ -n "$NPU" ] && [ -d "$KIT/bin/llama-$A-cann" ] && [ -n "$CANN" ] && LL="$KIT/bin/llama-$A-cann"
if [ -n "$MODEL" ] && [ -x "$LL/llama-server" ]; then
  echo "== local AI: $(basename "$MODEL") on $(basename "$LL"), $AI_SLOTS parallel, $AI_THREADS threads, port $AI_PORT"
else
  echo "== local AI: no model or no llama-server for $A in the kit; the hub works, AI steps wait (set ASCEND_API_KEY in $ENVF to use the Model Plaza)"
fi

# 5. Start script and service
cat > "$HOME_DIR/start.sh" <<EOT
#!/bin/sh
# starts what is not running yet: local AI, the hub (colleague page + owner page + workers), the KB worker
cd "$HOME_DIR"; . ./team-deck.env; export \$(grep -E '^[A-Z_]+=' team-deck.env | cut -d= -f1)
if [ -n "$MODEL" ] && [ -x "$LL/llama-server" ] && ! pgrep -f "llama-server.*--port \$AI_PORT" >/dev/null; then
  LD_LIBRARY_PATH="$LL:\$LD_LIBRARY_PATH" nohup "$LL/llama-server" -m "$MODEL" --host 127.0.0.1 --port \$AI_PORT -c \$((8192 * AI_SLOTS)) -np \$AI_SLOTS -t \$AI_THREADS --jinja --alias local \$( [ -f "$MMPROJ" ] && echo --mmproj "$MMPROJ" ) > logs/ai.log 2>&1 &
fi
if [ -n "\$ASCEND_API_KEY" ]; then export DECK_STUDIO_PROVIDER=ascend HUB_LLM=http://models.ascend.huawei.com/v1 HUB_LLM_KEY=\$ASCEND_API_KEY HUB_LLM_MODEL=deepseek-v4.1-flash
else export DECK_STUDIO_PROVIDER=custom DECK_STUDIO_LLM_BASE_URL=http://127.0.0.1:\$AI_PORT/v1 DECK_STUDIO_LLM_MODEL=local DECK_STUDIO_LLM_VISION_MODEL=local DECK_STUDIO_LLM_KEY=none DECK_STUDIO_LLM_MAX_TOKENS=8192 HUB_LLM=http://127.0.0.1:\$AI_PORT/v1 HUB_LLM_MODEL=local; fi
export HUB_KB_BUNDLE=$HOME_DIR/data/extract HUB_TEMPLATE_DB=$HOME_DIR/data/state/templates.sqlite HUB_MADE=$HOME_DIR/data/made KB_LOCAL_MODEL=1 PYTHONPATH=$HOME_DIR/app/deck-engine
pgrep -f "dc_hub.py --root $HOME_DIR/data" >/dev/null || (cd app/dropconvert && HUB_TEAM_CODE=\$HUB_TEAM_CODE nohup "$P" dc_hub.py --root "$HOME_DIR/data" --host 127.0.0.1 --port \$ADMIN_PORT --team-port \$TEAM_PORT > ../../logs/hub.log 2>&1 &)
pgrep -f "team-deck-kb-worker" >/dev/null || nohup sh "$KIT/kb-worker.sh" "$HOME_DIR" "$P" team-deck-kb-worker > logs/kb.log 2>&1 &
EOT
cat > "$HOME_DIR/stop.sh" <<EOT
#!/bin/sh
pkill -f "dc_hub.py --root $HOME_DIR/data"; pkill -f team-deck-kb-worker; pkill -f "llama-server.*--port $AI_PORT"; echo stopped
EOT
chmod +x "$HOME_DIR/start.sh" "$HOME_DIR/stop.sh"
if [ "$(id -u)" = 0 ] && [ -d /run/systemd/system ] && command -v systemctl >/dev/null 2>&1; then
  sed -e "s#@HOME@#$HOME_DIR#g" "$KIT/team-deck.service" > /etc/systemd/system/team-deck.service
  systemctl daemon-reload && systemctl enable --now team-deck.service >/dev/null || sh "$HOME_DIR/start.sh"
else
  sh "$HOME_DIR/start.sh"
  ( crontab -l 2>/dev/null | grep -v team-deck/start.sh; echo "@reboot sh $HOME_DIR/start.sh" ) | crontab - 2>/dev/null || echo "note: add 'sh $HOME_DIR/start.sh' to start after a reboot"
fi

# 6. Check it answers, then print what to send
sleep 5
code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$TEAM_PORT/api/mode" || true)
[ "$code" = 200 ] && echo "== colleague page answers (200)" || { echo "STOP: the colleague page did not answer ($code). See $HOME_DIR/logs/hub.log"; exit 1; }
echo
echo "Send to colleagues (same Wi-Fi or office network):"
for ip in $IPS; do case $ip in 127.*|172.17.*) ;; *) echo "   http://$ip:$TEAM_PORT/" ;; esac; done
echo "   team code: $HUB_TEAM_CODE   (each person also sets a 6 digit PIN the first time)"
echo "Owner page on this machine: http://127.0.0.1:$ADMIN_PORT/?t=$HUB_TOKEN"
echo "If colleagues cannot open it, the server firewall blocks port $TEAM_PORT: ask IT to open it, or run as root: firewall-cmd --add-port=$TEAM_PORT/tcp --permanent && firewall-cmd --reload"
