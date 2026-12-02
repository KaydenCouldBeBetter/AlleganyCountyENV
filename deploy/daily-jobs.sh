#!/usr/bin/env bash
# The production stack's daily jobs (Phase 7 step 5; Kayden's answer I1, docs/session-11-staff-imports.md): the five
# imports, each as a one-off worker container with the import login, then purge_unconfirmed with the migrator login.
# Each job is recorded on its own (an import as an import run), and one failure doesn't stop the others; the exit code
# is 1 if any failed, so systemd marks the run failed and `systemctl --user status` shows it.
#
#   deploy/daily-jobs.sh <env file>        Run from systemd by deploy/systemd/alleganyenv-daily@.service.
set -uo pipefail
cd "$(dirname "$0")/.."
env_file=${1:?usage: deploy/daily-jobs.sh <env file>}
county=$(sed -n 's/^HOME_COUNTY_FIPS=//p' "$env_file")
county=${county:-36003}
compose() { docker compose -f compose.production.yml --env-file "$env_file" "$@"; }

failed=()
for job in import_usgs import_wqp import_dec_wells import_dec_remediation import_dec_spills; do
  echo "== $job $county"
  compose run --rm --no-deps -T worker python manage.py "$job" "$county" || failed+=("$job")
done
echo "== purge_unconfirmed"
compose run --rm --no-deps -T tools python manage.py purge_unconfirmed --days 7 || failed+=(purge_unconfirmed)

if ((${#failed[@]})); then
  echo "Failed: ${failed[*]}"
  exit 1
fi
echo "All daily jobs succeeded."
