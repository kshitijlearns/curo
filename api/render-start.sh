#!/bin/sh
# Start command for Render (render.yaml). Render runs dockerCommand without a shell, so the
# migrate-then-serve chain lives here instead of in a quoted "sh -c" string.
set -e
python -m curo.db.migrate --no-shim
exec uvicorn curo.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*'
