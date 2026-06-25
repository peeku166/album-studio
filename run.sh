#!/usr/bin/env bash
# Album Studio launcher (macOS / Linux)
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
  echo "First run: creating virtual environment..."
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi
echo "Starting Album Studio at http://127.0.0.1:8000"
./.venv/bin/python -m app.main
