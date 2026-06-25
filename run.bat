@echo off
REM Album Studio launcher (Windows)
cd /d "%~dp0"
if not exist ".venv" (
  echo First run: creating virtual environment...
  python -m venv .venv
  .venv\Scripts\pip install --upgrade pip
  .venv\Scripts\pip install -r requirements.txt
)
echo Starting Album Studio at http://127.0.0.1:8000
.venv\Scripts\python -m app.main
