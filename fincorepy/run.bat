@echo off
rem Runs the sidecar by hand (FinCore starts it itself when FincorePyAutoStart is true).
cd /d "%~dp0"
if "%FINCOREPY_PORT%"=="" set FINCOREPY_PORT=8100
venv\Scripts\python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port %FINCOREPY_PORT%
