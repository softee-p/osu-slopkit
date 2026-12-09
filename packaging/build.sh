#!/usr/bin/env bash
# One-file build of osu-toolkit (CLI + desktop window). Run from the repo root inside the venv:
#   pip install -e ".[desktop,build,cards,discord]" && bash packaging/build.sh
# The binary predicts with the shipped models (pure Python). Training (`osutk ml train`) needs numpy: pip install ".[ml]".
set -euo pipefail
pyinstaller --noconfirm --clean --onefile --name osutk \
  --add-data "src/osutk/web:osutk/web" \
  --add-data "src/osutk/models:osutk/models" \
  --hidden-import pypresence \
  --collect-submodules osutk \
  --hidden-import rosu_pp_py --collect-binaries rosu_pp_py --copy-metadata rosu-pp-py \
  --exclude-module tkinter --exclude-module pytest --exclude-module numpy \
  packaging/osutk_entry.py
echo "built: dist/osutk"
