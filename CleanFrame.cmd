@echo off
rem Starts CleanFrame. The first run installs what it needs into this folder only (.venv).
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto run
where uv >nul 2>nul
if errorlevel 1 (
  echo CleanFrame needs "uv" to set itself up. Install it from https://docs.astral.sh/uv/ and start this again.
  pause
  exit /b 1
)
echo Setting up CleanFrame. This downloads several GB once...
uv sync --extra rocm --no-dev
if errorlevel 1 (
  echo Setup did not finish. The message above says why.
  pause
  exit /b 1
)
:run
start "" ".venv\Scripts\pythonw.exe" -m cleanframe %*
