#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm install
if [[ "${CHROMIUM_PATH:-}" == "" ]]; then .venv/bin/python -m playwright install chromium; fi
