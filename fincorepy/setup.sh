#!/usr/bin/env bash
# Creates fincorepy/venv. Pass --ml to also install the optional ML engines (torch, chronos, ...).
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
"$PYTHON" -m venv venv
venv/bin/python -m pip install --upgrade pip
if [[ "${1:-}" == "--ml" ]]; then
  venv/bin/python -m pip install -r requirements-ml.txt
else
  venv/bin/python -m pip install -r requirements.txt
fi
