#!/usr/bin/env bash
set -euo pipefail

frontend="${1:-http://localhost:3000}"
backend="${2:-http://127.0.0.1:8010}"
for address in "$frontend" "$frontend/workspace" "$frontend/api/config" "$frontend/api-docs" "$backend/health" "$backend/ready" "$backend/docs" "$backend/openapi.json"; do
  curl --fail --silent --show-error --max-time 20 --output /dev/null "$address"
  printf 'OK %s\n' "$address"
done
