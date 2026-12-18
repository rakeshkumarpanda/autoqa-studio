#!/usr/bin/env bash
# Start AutoQA Studio on http://localhost:8000 (and the demo app on :8001 with --demo).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -r backend/requirements.txt pytest pytest-playwright selenium requests python-dotenv
python -m playwright install chromium

if [ ! -d frontend/dist ]; then
  (cd frontend && npm install && npm run build)
fi

if [ "${1:-}" = "--demo" ]; then
  (cd demo/acme_motor && uvicorn app:app --port 8001 > ../../demo-app.log 2>&1 &)
  echo "Demo insurance app: http://localhost:8001 (user demo, password demo-pass-123)"
fi

export SPECPILOT_ALLOW_LOCAL_REPOS="${SPECPILOT_ALLOW_LOCAL_REPOS:-1}"
cd backend
echo "AutoQA Studio: http://localhost:8000"
exec uvicorn specpilot.main:app --port 8000
