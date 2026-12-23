#!/usr/bin/env bash
# Runs the sidecar by hand (FinCore starts it itself when FincorePyAutoStart is true).
cd "$(dirname "$0")"
exec venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port "${FINCOREPY_PORT:-8100}"
