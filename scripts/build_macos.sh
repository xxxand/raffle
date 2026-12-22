#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -r requirements.txt pyinstaller
mkdir -p assets
python3 -m PyInstaller --noconfirm --clean --windowed --name "抽签助手" \
  --hidden-import PySide6.QtMultimedia \
  --add-data "assets:assets" \
  run.py
echo "构建完成：dist/抽签助手.app"
