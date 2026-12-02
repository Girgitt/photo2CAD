#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-.venv/bin/python}
"$PYTHON" -m pytest -q tests/test_calibration.py tests/test_api.py tests/test_readme.py
npm test
node --check frontend/app.js
if [[ "${1:-}" != '--unit-only' ]]; then
  [[ -f frontend/vendor/react.js && -f frontend/vendor/react-dom.js ]] || { echo 'Run npm install first.' >&2; exit 1; }
  "$PYTHON" -m pytest -q tests/test_browser.py
fi
