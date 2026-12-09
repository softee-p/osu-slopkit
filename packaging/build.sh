#!/usr/bin/env bash
# One-file build of osu-toolkit (CLI + desktop window). Run from the repo root inside the venv:
#   pip install -e ".[desktop,build,cards]" && bash packaging/build.sh
set -euo pipefail
pyinstaller --noconfirm --clean --onefile --name osutk \
  --add-data "src/osutk/web:osutk/web" \
  --collect-submodules osutk \
  --hidden-import rosu_pp_py --collect-binaries rosu_pp_py --copy-metadata rosu-pp-py \
  --exclude-module tkinter --exclude-module pytest \
  packaging/osutk_entry.py
echo "built: dist/osutk"
