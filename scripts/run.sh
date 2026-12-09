#!/usr/bin/env bash
# Usage: [GOVEASE_CREDENTIALS=/path/to/credentials] scripts/run.sh
# Credentials are read from the environment / AWS profile. The optional file may contain lines like
# `set AWS_ACCESS_KEY_ID=...` (hackathon format) and is only sourced into this process.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -n "${GOVEASE_CREDENTIALS:-}" ] && [ -f "$GOVEASE_CREDENTIALS" ]; then
  set -a; eval "$(grep -E '^set ' "$GOVEASE_CREDENTIALS" | sed 's/^set //')"; set +a
fi
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip -q install -r backend/requirements.txt
[ -d frontend/dist ] || (cd frontend && npm install --silent && npm run build)
cd backend
exec ../.venv/bin/python -m uvicorn app.main:get_app --factory --host 127.0.0.1 --port "${PORT:-8000}"
