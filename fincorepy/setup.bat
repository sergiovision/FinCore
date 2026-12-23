@echo off
rem Creates fincorepy\venv. Pass --ml to also install the optional ML engines (torch, chronos, ...).
cd /d "%~dp0"
python -m venv venv || exit /b 1
venv\Scripts\python -m pip install --upgrade pip
if "%1"=="--ml" (
  venv\Scripts\python -m pip install -r requirements-ml.txt
) else (
  venv\Scripts\python -m pip install -r requirements.txt
)
