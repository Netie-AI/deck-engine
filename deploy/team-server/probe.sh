#!/bin/sh
# What this server has, so the installer can choose the AI lane, the model size, the threads and a free port.
# Prints a short report and writes probe.env next to itself. Reads only; changes nothing.
cd "$(dirname "$0")"
arch=$(uname -m); os=$( (. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME") ); [ -n "$os" ] || os=$(uname -s)
cores=$(getconf _NPROCESSORS_ONLN 2>/dev/null || nproc 2>/dev/null || echo 2)
ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null); [ -n "$ram_gb" ] || ram_gb=4
avail_gb=$(awk '/MemAvailable/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null); [ -n "$avail_gb" ] || avail_gb=$ram_gb
disk_gb=$(df -Pk "$(pwd)" | awk 'NR==2 {printf "%d", $4/1048576}')
npu=""; npu_n=0
if command -v npu-smi >/dev/null 2>&1; then
  npu=$(npu-smi info 2>/dev/null | grep -Eo '(910[A-Z0-9]*|310[A-Z0-9]*|950[A-Z0-9]*)' | sort | uniq -c | sort -rn | head -1 | awk '{print $2}')
  npu_n=$(npu-smi info -l 2>/dev/null | grep -ci 'NPU ID' || true)
fi
gpu=""; command -v nvidia-smi >/dev/null 2>&1 && gpu=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1)
cann=""; [ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ] && cann=yes
py=""; for p in python3.12 python3.11 python3.10 python3; do
  if command -v $p >/dev/null 2>&1 && $p -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then py=$(command -v $p); break; fi
done
docker=""; command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 && docker=yes
browser=""; for b in chromium chromium-browser google-chrome google-chrome-stable; do command -v $b >/dev/null 2>&1 && { browser=$(command -v $b); break; }; done
office=""; for b in soffice libreoffice; do command -v $b >/dev/null 2>&1 && { office=$(command -v $b); break; }; done
free_port() {   # the first port nothing listens on
  for p in "$@"; do
    if command -v ss >/dev/null 2>&1; then ss -ltnH 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$p\$" || { echo $p; return; }
    else (echo > /dev/tcp/127.0.0.1/$p) 2>/dev/null || { echo $p; return; }; fi
  done; echo 0; }
port=$(free_port 8080 8088 8090 8181 8443 9080 18080 28080)
admin=$(free_port 8766 8767 18766 28766)
ai_port=$(free_port 8001 8011 18001 28001)
plaza=""; command -v curl >/dev/null 2>&1 && curl -s -m 4 -o /dev/null -w '%{http_code}' http://models.ascend.huawei.com/v1/models 2>/dev/null | grep -Eq '^(200|401|403)$' && plaza=yes
ips=$(hostname -I 2>/dev/null || ip -4 -o addr show 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | tr '\n' ' ')
# The model the RAM allows, keeping room for everything else (docs: Qwen3.5 4B Q4 needs about 4 GB, 9B about 7.5 GB at 8K context)
if [ "$avail_gb" -ge 48 ]; then size=9b; slots=6; elif [ "$avail_gb" -ge 20 ]; then size=9b; slots=3; elif [ "$avail_gb" -ge 8 ]; then size=4b; slots=2; else size=2b; slots=1; fi
threads=$(( cores > 4 ? cores - 2 : cores ))
lane=cpu; [ -n "$gpu" ] && lane=gpu; [ -n "$npu" ] && lane=npu; [ -n "$plaza" ] && lane="plaza (falls back to $lane)"
cat > probe.env <<EOT
ARCH=$arch
CORES=$cores
RAM_GB=$ram_gb
FREE_RAM_GB=$avail_gb
DISK_FREE_GB=$disk_gb
NPU=$npu
NPU_COUNT=$npu_n
CANN=$cann
GPU="$gpu"
PYTHON=$py
DOCKER=$docker
BROWSER=$browser
OFFICE=$office
PLAZA=$plaza
PORT=$port
ADMIN_PORT=$admin
AI_PORT=$ai_port
MODEL_SIZE=$size
AI_SLOTS=$slots
THREADS=$threads
IPS="$ips"
EOT
cat <<EOT
== Server check ($(date '+%Y-%m-%d %H:%M'))
System      $os, $arch, $cores cores, ${ram_gb} GB RAM (${avail_gb} GB free), ${disk_gb} GB disk free here
Ascend NPU  ${npu:-none}${npu:+ x$npu_n}${cann:+, CANN toolkit found}
GPU         ${gpu:-none}
Python 3.10+ ${py:-MISSING (the kit carries its own in runtime/)}
Docker      ${docker:-no}
Chrome      ${browser:-none (decks render only with a Chrome or Chromium)}
LibreOffice ${office:-none (page pictures of uploads are skipped)}
Model Plaza ${plaza:-not reachable from here}
AI lane     $lane; local model $MODEL_SIZE_HINT${size}, ${slots} parallel, ${threads} threads
Free ports  colleagues $port, admin $admin (this machine only), local AI $ai_port
Addresses   $ips
EOT
