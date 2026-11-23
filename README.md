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
PostgreSQL 18 + PostGIS (row-level security, triggers and audit log in SQL) · Django 6.1 (server-rendered) · Leaflet maps and Chart.js charts (planned) · Docker Compose for the database. All open source.

## Status
Phase 5 (implementation) is in progress: the database, security layer, reference data, town boundaries and the USGS importer (streamflow, groundwater depth, gage height since 2016) are built and tested. No Water Quality Portal or DEC importers, no analysis views and no pages yet. See `docs/session-5-progress.md` (latest), the earlier session notes in `docs/`, and `allegany-env-ui/docs/project-record.md` (phases and decisions).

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
```
`USGS_API_KEY` in `.env` is optional; without it USGS rate-limits requests (free key: https://api.waterdata.usgs.gov/signup/).

## Run the tests
```bash
.venv/bin/python manage.py test tests core
```
Tests run in a separate database (`envdb_test`) and never touch real data. If the volume predates it, create it once with `bash db/bootstrap/test-database.sh`. Details in `docs/security.md`, section 7.

## Layout
| Path | What |
|---|---|
| `core/` | Django app: 22 models, hand-written SQL migrations (`core/sql/`), identity middleware, `add_locality` and `import_usgs` commands, importers (`core/importers/`) |
| `config/` | Django settings, URLs, test runner |
| `db/` | Docker init scripts (`db/init`), bootstrap scripts for existing volumes (`db/bootstrap`), role checks (`db/tests`) |
| `tests/security/` | Role, RLS, trigger and audit tests |
| `docs/` | Security design and per-session progress notes |
| `allegany-env-ui/` | High-fidelity UI mockups, design system and project documents (requirements, design, decisions) |

## Data sources and attribution
Town boundaries: U.S. Census Bureau, TIGER/Line Shapefiles (2025), public domain. Streamflow, groundwater levels and stream stage: U.S. Geological Survey, Water Data APIs (https://api.waterdata.usgs.gov), public domain; provisional values are subject to revision. Every source is registered in the database with its terms and the attribution text shown beside its data.
