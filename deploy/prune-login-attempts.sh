#!/usr/bin/env bash
# Run every minute via alleganyenv-login-retention@.timer. A healthy timer bounds
# physical retention to the 15-minute cool-off plus one minute and job latency.
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose -f compose.production.yml --env-file "${1:?env file required}" \
  run --rm --no-deps -T tools python manage.py prune_login_attempts
