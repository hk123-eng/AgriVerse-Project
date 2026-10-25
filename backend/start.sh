#!/bin/sh
# Container entry point. Required secret: JWT_SECRET (32+ characters).
# Optional: OFFICER_PASSWORD creates a district officer account (OFFICER_USERNAME / OFFICER_DISTRICT, default officer_pune / Pune).
set -e
cd "$(dirname "$0")"
if [ "${#JWT_SECRET}" -lt 32 ]; then   # no secret configured: use a random one for this run
  JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export JWT_SECRET
fi
if [ -n "$OFFICER_PASSWORD" ]; then
  ADMIN_PASSWORD="$OFFICER_PASSWORD" python -m app.cli create-admin \
    --username "${OFFICER_USERNAME:-officer_pune}" --name "${OFFICER_DISTRICT:-Pune} Agriculture Officer" \
    --phone 9000000001 --district "${OFFICER_DISTRICT:-Pune}" --state "${OFFICER_STATE:-Maharashtra}" || true
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}"
