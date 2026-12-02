#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f frontend/vendor/react.js && -f frontend/vendor/react-dom.js ]] || { echo 'Run npm install first.' >&2; exit 1; }
PYTHON=${PYTHON:-.venv/bin/python}
exec "$PYTHON" -m uvicorn backend.main:app --host 127.0.0.1 --port "${PORT:-8000}"
