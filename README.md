# AlleganyCountyENV
web app for environmental data in Allegany County, NY. Compares pressures (oil and gas wells, spills, cleanup sites) with measured water and air conditions, town by town

## Course project
| | |
|---|---|
| Course | CISY 8503 Applied Database Management, Alfred State College |
| Instructor | Prof. Evan Enke |
| Assignment | Open Source Database Lab 1 (100 points) |
| Student | Kayden Streiff |
| Locality | Allegany County, NY (FIPS 36003), analyzed by town; more counties can be added by FIPS code |

## Stack
PostgreSQL 18 + PostGIS (row-level security, triggers and audit log in SQL) · Django 6.1 (server-rendered) · Leaflet maps and Chart.js charts (both vendored in `static/vendor/`) · Docker Compose for the database. All open source.

## Status
Phases 5 (implementation) and 6 (testing) are done apart from the checks that need a person. Phase 7 (deployment) is in progress: the production setup is built and was tested in a practice run, and going live waits for a domain and an email account (`docs/session-11-deployment.md`). Built and tested (1,527 tests):
- the database, security layer and audit log;
- reference data, including New York's water classes and numeric water-quality standards;
- town boundaries;
- the analysis views;
- the public pages (home map, towns, town summary with its cleanup sites, a page for every site with its latest results, readings and chart, search, Methods, Data sources);
- the staff site at `/staff/`: a home page for Stewards and for Admins, the review queue (validate, reject, add and correct readings, and see their history), users and their roles and towns, sites, running an import, import runs, localities, reference data, standards, the audit log and the export log;
- importers for USGS daily values, DEC oil and gas wells, DEC cleanup sites, DEC spills and Water Quality Portal samples;
- accounts: register with email confirmation, sign in with a lockout, password reset, two-step sign-in for Admins, staff access by role with a 30-minute idle sign-out, and My account (signed-in Analysts can include provisional data on the site pages);
- Analyze, for signed-in Analysts, Stewards and Admins at `/analyze/`: exceedances, proximity, trends and compare towns, each with a logged CSV export, plus saved comparisons and a watchlist;
- production: Gunicorn and Caddy in Compose (`compose.production.yml`), hosted in a container on Kayden's Proxmox server and published through Cloudflare Tunnel for HTTPS, with daily imports from a systemd timer.

Not built: alerts, climate data and letting Analysts submit readings. The first two will be added only if there is time. **Backups (US-23) are on hold and not built.** The database is ready for more counties, but the public and Analyst pages show one county, Allegany. That was accepted for this submission (US-21b). Phase 6 test results so far are in `docs/phase-6-testing.md`. Air data is left out by decision (D78). See `docs/session-11-plan.md` (current work), the other `docs/session-11-*.md` files (one per feature), `docs/session-9-progress.md` and `docs/staff-session-progress.md`, the earlier session notes in `docs/`, and `allegany-env-ui/docs/project-record.md` (phases and decisions).

## Set up from a clean checkout
Needs Docker with Compose, Python 3, and the GDAL, GEOS and PROJ system libraries (required by `django.contrib.gis`).

```bash
cp .env.example .env                       # then replace every "change-me"
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

docker compose up -d --wait                # PostgreSQL/PostGIS: creates roles, `envdb` and `envdb_test`
.venv/bin/python manage.py migrate --database=migrator

# Load the county and its 29 towns from Census TIGER/Line (downloads about 4.7 MB)
.venv/bin/python manage.py add_locality 36003 --name "Allegany County"

# Load USGS daily values (first run: 2016 to today, about 3 MB; re-runs fetch only recent and provisional days)
.venv/bin/python manage.py import_usgs 36003 --dry-run     # report only, saves nothing
.venv/bin/python manage.py import_usgs 36003

# Load the DEC pressures from data.ny.gov (each is safe to re-run and has --dry-run)
.venv/bin/python manage.py import_dec_wells 36003          # Active and Inactive oil and gas wells
.venv/bin/python manage.py import_dec_remediation 36003    # cleanup sites
.venv/bin/python manage.py import_dec_spills 36003         # spill incidents, placed by town

# Load water-quality samples since 2016 (about 2.7 MB, the whole window every run; sets each site's water class)
.venv/bin/python manage.py import_wqp 36003 --dry-run
.venv/bin/python manage.py import_wqp 36003
```
Each import is recorded as an import run. A failed run changes nothing and is recorded as failed. Imports never delete, and never change a value a Steward or Admin has reviewed.

Admins, and Stewards assigned the whole county, can also ask for an import at `/staff/imports/run/`. The web app only saves the request, and a separate worker runs it. **Requests wait until the worker is running:**
```bash
.venv/bin/python manage.py run_import_requests          # runs until stopped (Ctrl-C); only one can run at a time
.venv/bin/python manage.py run_import_requests --once   # runs what is waiting, then stops
```

```bash
# The first Admin (asks for the password twice; refused while an active Admin exists). Two-step sign-in is set up at
# their first sign-in, with an authenticator app. Everyone else registers at /accounts/register/ as an Analyst.
.venv/bin/python manage.py create_admin --email you@example.org --full-name "Your Name"
.venv/bin/python manage.py reset_2fa --email you@example.org          # an Admin who lost their device and codes
.venv/bin/python manage.py purge_unconfirmed --days 7 --dry-run        # registrations never confirmed
```
In development, emails (confirmation, reset and email-change links) are printed in the runserver console.
`USGS_API_KEY` in `.env` is optional; without it USGS rate-limits requests (free key: https://api.waterdata.usgs.gov/signup/).

## Run in production
Production uses its own Compose file and its own env file, never the development `.env`. Each process gets only its own database login. Details, the checks and what is still open: `docs/session-11-deployment.md`.
```bash
cp deploy/production.env.example ~/.config/alleganycountyenv/live.env    # chmod 600, then replace every change-me
P="docker compose -f compose.production.yml --env-file $HOME/.config/alleganycountyenv/live.env"
docker build --load --target app -t alleganyenv-live-app . && docker build --load --target caddy -t alleganyenv-live-caddy .
$P up -d db                                                     # then, as in development, with the tools service:
$P run --rm tools python manage.py migrate --database=migrator
$P run --rm tools python manage.py add_locality 36003 --name "Allegany County"
$P run --rm tools python manage.py create_admin --email you@example.org --full-name "Your Name"
$P up -d --no-build                                             # web, worker and Caddy (127.0.0.1:8080)
$P --profile cloudflare up -d --no-build                        # the same, plus cloudflared (TUNNEL_TOKEN), as on the server
deploy/daily-jobs.sh ~/.config/alleganycountyenv/live.env      # the imports; daily from deploy/systemd/
```
Update in this order: back up, migrate, then rebuild and restart.

## Run the tests
```bash
.venv/bin/python manage.py test tests core
```
Tests run in a separate database (`envdb_test`) and never touch real data. If the volume predates it, create it once with `bash db/bootstrap/test-database.sh`. Details in `docs/security.md`, section 7.

## Layout
| Path | What |
|---|---|
| `core/` | Django app: 25 models plus the audit log, hand-written SQL migrations (`core/sql/`), identity middleware, `add_locality` and the `import_*` commands, importers and the import worker (`core/importers/`) |
| `web/` | Public pages (home map, towns, town summary, site pages, search, Methods, Data sources) and Analyze (`analyze*.py`, `export.py`) |
| `config/` | Django settings, URLs, test runner, the proxy middleware and static file storage |
| `deploy/`, `Dockerfile`, `compose.production.yml` | Production: Gunicorn and Caddy settings, the daily jobs and their systemd timer, the env file template, and the practice-run overlay |
| `db/` | Docker init scripts (`db/init`), bootstrap scripts for existing volumes (`db/bootstrap`), role checks (`db/tests`) |
| `tests/` | Role, RLS, trigger and audit tests (`security/`), analysis tests (`analysis/`), page tests (`pages/`); importer tests live in `core/tests/` |
| `docs/` | Security design and per-session progress notes |
| `allegany-env-ui/` | High-fidelity UI mockups, design system and project documents (requirements, design, decisions) |

## Data sources and attribution
- **Town boundaries:** U.S. Census Bureau, TIGER/Line Shapefiles (2025), public domain.
- **Streamflow, groundwater levels and stream stage:** U.S. Geological Survey, Water Data APIs (https://api.waterdata.usgs.gov), public domain; provisional values are subject to revision.
- **Oil and gas wells, cleanup sites, spill incidents:** NYS Department of Environmental Conservation, via data.ny.gov (OPEN-NY terms).
- **Water-quality samples:** Water Quality Portal (National Water Quality Monitoring Council, USGS and EPA, https://doi.org/10.5066/P9QRKUVJ), with data from NYS DEC, USGS and other providers.
- **Water classes and standards:** 6 NYCRR Parts 701 and 703, and the basin classification tables in Parts 800–941.

Every source is registered in the database with its terms and the attribution text shown beside its data.
