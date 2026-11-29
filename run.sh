#!/usr/bin/env bash
# Start ModelDeck on macOS or Linux. The first run creates a virtual environment and installs dependencies.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
  echo "Setting up ModelDeck (first run)…"
  "$PY" -m venv .venv
  .venv/bin/pip install --upgrade pip >/dev/null
  .venv/bin/pip install -r requirements.txt
fi
exec .venv/bin/python -m modeldeck "$@"
