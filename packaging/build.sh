#!/bin/sh
# Build NetieDeck (one file). Windows CI runs the same arguments (packaging/netiedeck.yml step); ';' vs ':' is the data separator.
# app_studio/runtime/server.py is copied into every app as a file; --collect-data leaves .py files out, so it is named here.
set -e
SEP=${SEP:-:}
# Windows: no console window (an icon next to the clock instead, tray.py) and a picture while the one file unpacks.
[ "$SEP" = ";" ] && LOOKS="--windowed --splash packaging/splash.png --hidden-import pystray._win32" || LOOKS="--console"
# the version the exe reports and compares for self-update: UTC build time (sorts as text), plus the commit
printf '{"version": "%s", "commit": "%s"}\n' "$(date -u +%Y.%m.%d.%H%M)" "$(git rev-parse --short HEAD 2>/dev/null || echo none)" > deck_engine/build_info.json
python -m PyInstaller --noconfirm --clean --onefile $LOOKS --name NetieDeck \
  --collect-submodules deck_engine --collect-submodules app_studio --collect-submodules doc_studio --collect-submodules media_engine --collect-submodules vid_engine \
  --collect-submodules intake --collect-submodules gates --collect-submodules uvicorn --collect-submodules numpy \
  --collect-data deck_engine --collect-data app_studio --collect-data doc_studio --collect-data media_engine --collect-data vid_engine --collect-data intake --collect-data gates \
  --collect-all rapidocr --collect-all pillow_heif --hidden-import xlrd --hidden-import olefile \
  --add-data "assets${SEP}assets" --add-data "examples${SEP}examples" --add-data "app_studio/runtime/server.py${SEP}app_studio/runtime" \
  --add-data "deck_engine/studio/dsh_plugin/skills${SEP}deck_engine/studio/dsh_plugin/skills" \
  --add-data "deck_engine/studio/dsh_plugin/install-dsh.cmd${SEP}deck_engine/studio/dsh_plugin" \
  --exclude-module pytest --exclude-module tkinter --exclude-module pkg_resources --exclude-module setuptools \
  packaging/netiedeck.py
