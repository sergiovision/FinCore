@echo off
rem Builds the fincorepy sidecar (price prediction models): creates/updates fincorepy\venv,
rem installs the requirements, byte-compiles the code and runs its tests.
rem   --ml        also install the optional ML engines (statsforecast, mlforecast, torch, chronos, ...)
rem   --no-tests  skip pytest
setlocal
cd /d "%~dp0..\fincorepy"

set REQS=requirements.txt
set RUN_TESTS=1
:args
if "%~1"=="" goto run
if /i "%~1"=="--ml" (set REQS=requirements-ml.txt) else if /i "%~1"=="--no-tests" (set RUN_TESTS=0) else (echo Unknown option: %~1 & exit /b 2)
shift
goto args

:run
if not exist venv\Scripts\python.exe (
  python -m venv venv || exit /b 1
)
venv\Scripts\python -m pip install --upgrade pip || exit /b 1
venv\Scripts\python -m pip install -r %REQS% || exit /b 1
venv\Scripts\python -m compileall -q app || exit /b 1
if "%RUN_TESTS%"=="1" (
  venv\Scripts\python -m pytest -q || exit /b 1
)
echo fincorepy built in %CD%\venv
