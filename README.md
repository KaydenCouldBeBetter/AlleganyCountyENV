# AlleganyCountyENV

AlleganyCountyENV is a web application for exploring environmental data across the 29 towns of Allegany County, New York (county FIPS `36003`). It brings water measurements, oil and gas wells, spill records, and cleanup sites together on a map and in town summaries. Residents can browse the records, analysts can compare places and trends, and staff can review and maintain the data.

## Screenshots

**County map**

![Allegany County map with town boundaries, monitoring sites, cleanup sites, and layer controls](docs/screenshots/county-map.png)

| Wellsville town summary | Genesee River streamgage |
| --- | --- |
| [![Wellsville town map, environmental pressures, and latest monitoring results](docs/screenshots/wellsville-town.png)](docs/screenshots/wellsville-town.png) | [![Genesee River at Wellsville streamgage showing the latest flow reading and a year of daily streamflow](docs/screenshots/genesee-river-gage.png)](docs/screenshots/genesee-river-gage.png) |

_Captured from the public test-data site. Select either detail screenshot to open it at full size._

## Features

**For residents**

- Explore the county map, browse towns and monitoring sites, and search for places and records.
- View the latest readings, charts, and local cleanup sites. See the Methods and Data Sources pages for coverage and attribution.

**For analysts**

- Check water-quality exceedances, explore proximity, view trends, and compare towns at `/analyze/`.
- Export results to CSV with an audit trail, save comparisons, follow items on a watchlist, and include provisional readings on site pages.

**For staff**

- Stewards can validate, reject, add, and correct readings in their assigned areas and see the history of each reading. County-wide Stewards can request imports.
- Admins manage accounts and roles, sites, localities, reference data, standards, and imports. Admin sign-in requires two-step verification.

Public and analyst pages cover Allegany County. The database can store other counties by FIPS code. Data coverage is focused on water and the listed environmental pressures. Air and climate datasets, watchlist notifications, and analyst-submitted readings remain unimplemented. Automated database backups are on hold.

## Tech stack

| Layer | Technology |
| --- | --- |
| Web application | Python 3.14 in production, Django 6.1, GeoDjango, server-rendered templates |
| Maps and charts | Leaflet and Chart.js, vendored in `static/vendor/` |
| Database | PostgreSQL 18 and PostGIS, with SQL migrations, row-level security, and audit triggers |
| Production | Gunicorn, Caddy, Compose, and a separate import worker |
| Tests | Django test runner with a dedicated PostGIS test database |

## Architecture

```mermaid
flowchart LR
    Browser --> Django["Django<br/>Public pages, Analyze, accounts, and staff"]
    Django -->|"Web database role"| DB[("PostgreSQL / PostGIS")]
    Django -->|"Queues staff import requests"| DB
    Worker["Import request worker"] -->|"Processes queued requests"| DB
    Jobs["Scheduled import commands"] -->|"Load source data"| DB
```

Visitors can browse without an account. Email confirmation grants Analyst access, and staff routes require a Steward or Admin role. PostgreSQL enforces row-level access and uses triggers to record changes. The web app, import worker, and migration commands use separate database logins. See the [database security notes](docs/security.md).

## Run it locally

You need Python 3.14, Docker with Compose, and the GDAL, GEOS, PROJ, and PostgreSQL client (libpq) system libraries. Compose runs the database and Django runs on your host.

From a clean checkout, copy the environment template and replace the `change-me` passwords before starting the database. Keep `DJANGO_DEBUG=1` for local development. The template includes an alternate PostGIS image for Apple Silicon and GIS library path overrides for macOS.

```bash
cp .env.example .env
```

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait
python manage.py migrate --database=migrator
python manage.py add_locality 36003 --name "Allegany County"
```

The locality command downloads Census boundaries. Load monitoring and environmental records from the upstream providers to populate the map and analysis pages.

```bash
python manage.py import_usgs 36003
python manage.py import_dec_wells 36003
python manage.py import_dec_remediation 36003
python manage.py import_dec_spills 36003
python manage.py import_wqp 36003
python manage.py runserver
```

Open [the local site](http://127.0.0.1:8000/). Each importer supports `--dry-run` and can be rerun. Import runs are recorded, and imports preserve readings reviewed by staff. Set `USGS_API_KEY` in `.env` for a higher USGS request limit.

### Try accounts and staff workflows

Register at `/accounts/register/` for an Analyst account. Django prints verification and password-reset emails in the development server console. Create the first Admin with the command below, then enroll an authenticator app at first sign-in.

```bash
python manage.py create_admin --email you@example.org --full-name "Your Name"
```

Import requests submitted at `/staff/imports/run/` wait for a separate worker. Start it in another terminal from the repo root, or pass `--once` to process queued requests and exit.

```bash
.venv/bin/python manage.py run_import_requests
```

## Tests

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py test tests core
```

The suite uses a separate test database (`envdb_test` by default). If an older local database volume lacks it, initialize it with `bash db/bootstrap/test-database.sh`. See the [database security and testing notes](docs/security.md) and [Phase 6 test record](docs/phase-6-testing.md).

## Deployment

The production Compose stack runs Django via Gunicorn, Caddy as a reverse proxy, PostgreSQL/PostGIS, and the import request worker. The optional Cloudflare profile exposes Caddy through a tunnel. A systemd timer can run the daily jobs in `deploy/daily-jobs.sh`. Use [the production environment template](deploy/production.env.example) for the separate production configuration, including allowed hosts, database credentials, Django secret key, SMTP, and the tunnel token when using Cloudflare.

The test-data site at `allegany.streiffseas.com` is available through Cloudflare Tunnel. The December 2 checks recorded successful registration confirmation and password reset email delivery. Phase 6 testing and Phase 7 deployment remain open, including a restart check after a host reboot. The integrated audit baseline passed 1,547 tests in the recorded run. See the [December audit status](allegany-env-ui/docs/project-record.md#december-audit-status).

### Fresh production setup

Production uses its own Compose and env files. Each Django service gets its own database login. The following Bash commands are for a fresh setup. For an existing database, see the release checks in the [project record](allegany-env-ui/docs/project-record.md#december-audit-status) and the [deployment notes](docs/session-11-deployment.md).

```bash
install -d -m 700 ~/.config/alleganycountyenv
install -m 600 deploy/production.env.example ~/.config/alleganycountyenv/live.env
# Set the deployment values in live.env, replacing every change-me placeholder.
P=(docker compose -f compose.production.yml --env-file "$HOME/.config/alleganycountyenv/live.env")
"${P[@]}" --profile cloudflare build       # db, app, Caddy and cloudflared
"${P[@]}" up -d --wait db
"${P[@]}" run --rm tools python manage.py migrate --database=migrator
"${P[@]}" run --rm tools python manage.py add_locality 36003 --name "Allegany County"
"${P[@]}" run --rm tools python manage.py create_admin --email you@example.org --full-name "Your Name"
"${P[@]}" up -d --no-build                 # web, import worker and Caddy (defaults to 127.0.0.1:8080)
"${P[@]}" --profile cloudflare up -d --no-build  # also runs cloudflared (requires TUNNEL_TOKEN)
deploy/daily-jobs.sh ~/.config/alleganycountyenv/live.env      # the imports; daily from deploy/systemd/
```

## Data sources

| Source | Data used |
| --- | --- |
| U.S. Census Bureau TIGER/Line | County and town boundaries |
| USGS Water Data APIs | Daily streamflow, stream stage, and groundwater levels. Provisional values can change. |
| New York State DEC via Open NY | Active and inactive oil and gas wells, cleanup sites, and spills. Spill records are placed by town. |
| Water Quality Portal | Water-quality samples from DEC, USGS, and other providers |
| New York water regulations | Water classes and numeric standards from 6 NYCRR Parts 701 and 703, with basin classifications from Parts 800–941 |

The app records source terms and displays attribution alongside the data. See the [analysis documentation](docs/analysis.md) for how the analysis tools use these records.

## Repository guide

| Path | Contents |
| --- | --- |
| [`core/`](core/) | Data models, SQL migrations, importers, management commands, and staff tools. Database policies and triggers enforce row-level access and audit changes. |
| [`accounts/`](accounts/) | Registration, verification, password resets, sign-in, and staff access |
| [`web/`](web/), [`templates/`](templates/), [`static/`](static/) | Public and analyst views, server-rendered templates, and front-end assets |
| [`config/`](config/), [`db/`](db/) | Django settings, URL routing, test configuration, and database initialization |
| [`deploy/`](deploy/), [`compose.production.yml`](compose.production.yml) | Production services, proxy configuration, and scheduled jobs |
| [`tests/`](tests/), [`core/tests/`](core/tests/) | Application, database, analysis, and importer tests |
| [`docs/`](docs/), [`allegany-env-ui/`](allegany-env-ui/) | Engineering notes, design prototypes, and project records |

## Project background

Kayden Streiff built AlleganyCountyENV for Open Source Database Lab 1 in CISY 8503 Applied Database Management at Alfred State College, taught by Prof. Evan Enke. The [project record](allegany-env-ui/docs/project-record.md) documents the requirements and design decisions.
