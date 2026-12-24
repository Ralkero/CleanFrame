#!/usr/bin/env bash
# Starts CleanFrame. The first run installs what it needs into this folder only (.venv).
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [ ! -x "$here/.venv/bin/python" ]; then
  command -v uv >/dev/null || { echo 'CleanFrame needs "uv" to set itself up: https://docs.astral.sh/uv/'; exit 1; }
  (cd "$here" && uv sync --extra rocm --no-dev)
fi
exec "$here/.venv/bin/python" -m cleanframe "$@"
