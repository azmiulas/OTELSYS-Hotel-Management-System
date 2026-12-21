#!/usr/bin/env bash
set -euo pipefail

# Render preserves XDG_CACHE_HOME between builds. Keep pip's download/wheel
# cache there so unchanged dependencies do not need to be downloaded again.
PIP_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/pip"
mkdir -p "$PIP_CACHE_DIR"

python -m pip install --cache-dir "$PIP_CACHE_DIR" --prefer-binary -r requirements.txt
python manage.py collectstatic --no-input
