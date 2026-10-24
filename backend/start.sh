#!/bin/sh
# Container entry point. Required secret: JWT_SECRET (32+ characters).
# Optional: OFFICER_PASSWORD creates a district officer account (OFFICER_USERNAME / OFFICER_DISTRICT, default officer_pune / Pune).
set -e
cd "$(dirname "$0")"
if [ -n "$OFFICER_PASSWORD" ]; then
  ADMIN_PASSWORD="$OFFICER_PASSWORD" python -m app.cli create-admin \
    --username "${OFFICER_USERNAME:-officer_pune}" --name "${OFFICER_DISTRICT:-Pune} Agriculture Officer" \
    --phone 9000000001 --district "${OFFICER_DISTRICT:-Pune}" --state "${OFFICER_STATE:-Maharashtra}" || true
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}"
