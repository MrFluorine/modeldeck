@echo off
rem Start ModelDeck on Windows. The first run creates a virtual environment and installs dependencies.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up ModelDeck ^(first run^)...
  py -3 -m venv .venv || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
".venv\Scripts\python.exe" -m modeldeck %*
