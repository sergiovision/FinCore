#!/usr/bin/env bash
# Builds the fincorepy sidecar (price prediction models): creates/updates fincorepy/venv,
# installs the requirements, byte-compiles the code and runs its tests.
#   --ml        also install the optional ML engines (statsforecast, mlforecast, torch, chronos, ...)
#   --no-tests  skip pytest
# Python 3.11+ required; override the interpreter with PYTHON=/path/to/python3.
set -euo pipefail
cd "$(dirname "$0")/../fincorepy"

REQS=requirements.txt
RUN_TESTS=1
for arg in "$@"; do
  case "$arg" in
    --ml) REQS=requirements-ml.txt ;;
    --no-tests) RUN_TESTS=0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ ! -x venv/bin/python ]; then
  "${PYTHON:-python3}" -m venv venv
fi
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install -r "$REQS"
venv/bin/python -m compileall -q app
if [ "$RUN_TESTS" = 1 ]; then
  venv/bin/python -m pytest -q
fi
echo "fincorepy built in $(pwd)/venv"
