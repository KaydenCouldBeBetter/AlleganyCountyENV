# Session 5 plan: USGS daily-values importer

**Branch:** `feature/usgs-importer` · **Written:** Nov 23, 2026 · **Status:** built and loaded the same day; see `docs/session-5-progress.md`. One change from section 5: the loader went into `core/importers/usgs_loader.py` (not `usgs.py`) so the client stays free of database code. **Renumbered when merged with the Mac's analysis work:** decisions D49–D56 became **D54–D61** and migrations 0011/0012 became **0013/0014** (the Mac had already used D49–D53 and 0011/0012); this file uses the new numbers.

Goal (US-13, UC-3, R2): `manage.py import_usgs 36003` finds every USGS monitoring location in the county that still
reports daily values, loads them as sites and observations through the `envdb_import` role, and can be re-run any
number of times without duplicates. A failed run changes nothing except leaving a `failed` import record.

## 1. Research (live API checked Nov 23, 2026)

### API
| | |
|---|---|
| Base URL | `https://api.waterdata.usgs.gov/ogcapi/v1` (OGC API – Features, build 1.19.0). `v0` still answers, but its `next` links already point at `v1`. |
| Discovery | `GET /collections/combined-metadata/items?state_code=36&county_code=003&statistic_id=00003&limit=500`: one row per time series with site name, site type, parameter, unit, `begin`/`end`, point geometry. Filters by FIPS, not by name (D20). |
| Values | `GET /collections/daily/items?monitoring_location_id=…&parameter_code=…&statistic_id=00003&time=<start>/<end>&limit=50000&skipGeometry=true&properties=time,value,unit_of_measure,approval_status,qualifier,last_modified` |
| Value fields | `time` = local date (`2026-11-19`); `value` = decimal **string**; `unit_of_measure` = `ft^3/s` or `ft`; `approval_status` = `Provisional` or `Approved`; `qualifier` = `null` or a **list of words** (`["ESTIMATED"]`); `last_modified`. |
| Paging | `limit` max 50,000. Results come in record-UUID order, not date order. Continue with the `links[rel=next]` URL (cursor) until none. A full 2016-to-today backfill of one series is one page (~4,000 rows, ~0.8 MB). |
| Record id | Each record has a UUID `id`. We do not rely on it; our key is deterministic (section 3). |
| API key | Optional. Without one, requests are rate limited (HTTP 429). Sent as the `X-Api-Key` header (not the query string, so it never lands in logs). Free sign-up: https://api.waterdata.usgs.gov/signup/ |

### What exists in Allegany County
15 daily-mean series exist in the county; only 4 still report (all end Nov 21–22, 2026). These are the "live" series:

| Site | Name | USGS type → our type | Parameter | 2016–today | Values |
|---|---|---|---|---|---|
| USGS-04221000 | Genesee River at Wellsville | ST → `stream_gage` | 00060 discharge, ft³/s | 3,979 rows | 16.2 to 7,560 |
| USGS-421512077472801 | Ag-261 at Alfred | GW → `groundwater_well` | 72019 depth to water below land surface, ft | 3,969 | 2.69 to 7.31 |
| USGS-421544078021301 | Ag-262 near Belmont | GW → `groundwater_well` | 72019, ft | 3,861 | **−1.75** to 1.01 (water above land surface) |
| USGS-03010674 | Root Creek at Davis St, Bolivar | ST → `stream_gage` | 00065 gage height, ft | 2,913 | 0.05 to 1.63 |

- Approval: ~98.6 % `Approved`. Provisional data starts Oct 1, 2026 (Wellsville) and Oct 20, 2026 (others).
- Qualifiers seen from 2016 to today: `ESTIMATED` (415), `REVISED` (100), `GREATERTHAN` (13), `ICE` (2), `EQUIP` (1). No null values and no sentinel values.
- The other 11 series ended between 1960 and 1977 (outside D18's 2016+ window), so they are not imported.
- **Scio gauge `0422151208` (named in R2) has no time series at all.** It is a water-quality sampling site, so it belongs to the WQP importer (R3).
- Root Creek also has precipitation (00045), but only as continuous readings with no daily values. Climate comes from NOAA (R9), so it is not imported.

### Open items from migration 0010, checked
- `terms_url` (usgs.gov copyrights-and-credits) resolves (HTTP 200). **Still for you:** read the page and confirm the wording.
- 100,000 ft³/s ceiling: the Wellsville record peak is 38,500 ft³/s (instantaneous, June 23, 1972, Agnes). Daily means are lower, so the ceiling is safe and still catches sentinels.
- The provisional-data statement (`waterdata.usgs.gov/provisional-data-statement/`) refuses scripts (403). **Check it in a browser** before quoting it in the attribution.

## 2. Decisions (proposed D54–D61; add to `allegany-env-ui/docs/project-record.md` when built)
| # | Decision |
|---|---|
| D54 | **Human review wins.** A re-run never changes an observation a person has reviewed (a Steward or Admin validated or rejected it, so `reviewed_by` is set). It is skipped and counted in `rows_skipped`. |
| D55 | **USGS `Approved` is imported as `validated`; `Provisional` as `provisional`.** USGS approval is itself a published review, so no second human review is required. RLS change: `envdb_import` may insert `provisional` or `validated` (never `rejected`), and may update rows that are provisional, or that the importer itself validated (`import_run_id IS NOT NULL AND reviewed_by_id IS NULL`). Replaces the session-3 rule "import may only write provisional". |
| D56 | Approval status is **also** stored as a qualifier (`P`/`A`) so the UI can say *who* approved a value. USGS qualifier words map to short NWIS-style codes (the column is 10 characters): `ESTIMATED→e`, `ICE→Ice`, `REVISED→R`, `GREATERTHAN→>`, `LESSTHAN→<`, `EQUIP→Eqp`. When USGS drops a flag, the importer deletes our flag (new DELETE grant, limited by RLS to observations the importer may write). |
| D57 | **Unknown qualifier word:** the value is imported without that flag; the word is listed in the command output and in the run's `error_message` as a `Warning:` line, so an Admin can add the qualifier and re-run. |
| D58 | **Scope = live daily-mean series.** Statistic `00003` (daily mean) only. Parameters with a mapping: `00060→streamflow`, `72019→groundwater_depth`, `00065→gage_height`. A series is imported only if its `end` is within the import window. |
| D59 | **Window.** `--start`/`--end` override. Default per series: first load (no observations yet) from 2016-01-01 (D18); otherwise from the **earlier of** 30 days ago and the oldest observation of that series still marked `P`. That way later USGS approvals and revisions are always fetched again. |
| D60 | **Sites:** found by county FIPS at the API (D20), then the point must fall inside one of our towns. The importer checks first and **skips + reports** a site outside every town, for example the Oil Springs hole (D47), instead of letting the `site_set_locality` trigger abort the whole run. |
| D61 | **Run record.** The `ImportRun` row is committed first as `running`. All data goes in one transaction; on success the same transaction marks the run `succeeded` with counts. On any error the data rolls back and the run is marked `failed` with the message (US-13: "failed run changes nothing"). `file_sha256` = SHA-256 over every response body in fetch order; `file_size_bytes` = their total. |

## 3. How the data maps
| Ours | From |
|---|---|
| `Site.source_site_id` | `monitoring_location_id` (`USGS-04221000`) |
| `Site.name`, `location`, `site_type` | `monitoring_location_name` (as published), GeoJSON point (WGS84), `ST→stream_gage`, `GW→groundwater_well` (other types are skipped and reported) |
| `Observation.source_record_id` | `<site>:<parameter code>:<statistic>:<date>`, e.g. `USGS-04221000:00060:00003:2026-11-19`. Unique per `(data_source, source_record_id)`, so a re-run finds the same row. |
| `observed_at` | the date at 00:00 **America/New_York**, stored UTC (design B) |
| `value` | `Decimal(value)` in the canonical unit. The API unit must equal the expected unit (`ft^3/s` / `ft`), otherwise the row is rejected. |
| `status` | `Approved→validated`, `Provisional→provisional` (D55) |
| qualifiers | `P`/`A` + mapped words (D56) |
| `data_source` | `USGS Water Data APIs` (seeded in 0010); `import_run` = this run |

**Counting per value:**
- new → `rows_added`
- existing, writable, and value/status/flags changed → `rows_updated`
- existing and reviewed by a person → `rows_skipped`
- bad value (not a number, wrong unit, outside the plausible range) → `rows_rejected`, not written; checked in Python so the range trigger never aborts the run
- unchanged → printed only

Writes are batched: load the existing rows for the window into a dict, then `bulk_create` / `bulk_update`. The first load is about 14,700 observations plus their audit rows.

## 4. New reference data
| Kind | Rows | Note |
|---|---|---|
| Unit | `feet`, `ft` | |
| Parameter | `groundwater_depth`: "Depth to water below land surface", ft, **−100 to 1,000** | negative = water above land surface (Ag-262) · judgment call, check |
| Parameter | `gage_height`: "Gage height (stream stage)", ft, **−10 to 50** | local datum, no standard; percentile baselines only · judgment call |
| Qualifier | `P` Provisional (USGS, subject to revision) · `A` Approved by USGS · `e` Estimated · `Ice` Ice affected · `R` Revised · `>` Actual value greater than reported · `<` Actual value less than reported · `Eqp` Equipment malfunction | |

## 5. Build steps (one piece at a time; each piece explained, reviewed by you, then tested)
| Step | Piece | Files | Tests |
|---|---|---|---|
| 0 | Commit this plan and the `import` DB alias already in `config/settings.py` | `docs/…plan.md`, `config/settings.py` | — |
| 1 | Optional API key setting `USGS_API_KEY` (never required; header only) | `config/settings.py`, `.env.example` | — |
| 2 | Seed migration `0013_seed_usgs_reference` (section 4; `SET LOCAL ROLE NONE`; `get_or_create`; reversible) | `core/migrations/0013_…py` | extend `core/tests/test_seed_reference_data.py` |
| 3 | SQL migration `0014_import_policies` + reverse (D55, D56 DELETE grant) | `core/sql/0014_import_policies*.sql`, `core/migrations/0014_…py` | update `tests/security/test_writes.py` `ImportRoleTests` (below) |
| 4 | USGS client: HTTP GET with timeout, `X-Api-Key`, retry on 429/5xx (honours `Retry-After`, 3 tries), follows `next` links, hashes every body; parse discovery and daily rows into small dataclasses. No DB access. | `core/importers/__init__.py`, `core/importers/usgs.py` | `core/tests/test_usgs_client.py` with saved, trimmed responses in `core/tests/fixtures/usgs/` (fake transport, no network) |
| 5 | Run lifecycle (D61) + loader (sections 2–3) | `core/importers/runs.py`, `core/importers/usgs.py` | `core/tests/test_import_usgs.py` |
| 6 | Command `import_usgs <county FIPS> [--start] [--end] [--site ID …] [--dry-run] [--database import]` | `core/management/commands/import_usgs.py` | command tests (bad FIPS, unknown county, bad dates, dry run writes nothing) |
| 7 | First real load into `envdb`: **you run it** (commands in section 7) | — | spot-check SQL |
| 8 | Docs: `docs/security.md` matrix and section 2, D54–D61 in project record, README data sources + command, `docs/session-5-progress.md` | docs | — |

### Security test changes (step 3)
Existing `ImportRoleTests` keep the old rule in one test, which changes:
- `test_import_cannot_insert_validated_rows` → replaced by `test_import_inserts_validated_rows` and `test_import_cannot_insert_rejected_rows`.
- `test_import_cannot_touch_validated_rows` stays and still passes (the fixture row was entered by a person, `import_run_id` NULL). Added: `test_import_cannot_touch_steward_reviewed_rows` (imported row, `reviewed_by` set).
- New: import may update a row it validated itself; may not set `rejected`; may delete a qualifier only on rows it may write; still has no DELETE on `core_observation` (`test_structure` unchanged).

### Importer tests (steps 4–6)
All run in `envdb_test` on the `superuser` alias after `SET LOCAL ROLE envdb_import`. Fixtures are inserted as the superuser, and the importer is proven to need nothing more than the import role. Fixture sites sit in the fake county `99001` (D48 note); responses are real USGS JSON trimmed to a few days with coordinates moved there.
- first load adds sites + observations, statuses and qualifiers mapped, `observed_at` = local midnight
- re-run: 0 added, 0 updated, no duplicates
- USGS P→A: status becomes validated, `P` flag removed, `A` added
- value revised on an importer-validated row → updated
- Steward-validated / rejected row → skipped and counted, value untouched (D54)
- out-of-range value, wrong unit, non-number → rejected count, others still load
- unknown qualifier word → value loaded, warning recorded (D57)
- site outside every town / unknown site type → skipped and reported (D60)
- failure part-way (fake transport raises) → no sites or observations, run marked `failed` with the message (D61)
- default window: first load starts 2016-01-01; later runs start at the oldest `P` or 30 days back (D59)
- client: follows `next` links, retries 429 then succeeds, gives up with a clear error, checksum covers all pages

## 6. UI notes for later (pages are not built yet)
- **"Live" tag:** next to a value from a series that USGS still updates daily, show a small "Live" badge so users know it is a daily series. Derive it, don't store it: in `town_latest_status` / the site page, `is_live = latest observed_at for that site+parameter is within 3 days`. Add the badge to the StatusBadge component spec and to screens P-02/P-03.
- Show the qualifier codes with their meaning (`e` = Estimated) and "Approved by USGS" vs "Validated by <Steward>" on the site page (reviewed_by NULL + import run = USGS approval).
- Attribution beside every USGS value: the `attribution` text of the `USGS Water Data APIs` source.

## 7. Commands you will run (after steps 2–6 are merged into the branch)
```bash
.venv/bin/python manage.py test tests core                         # envdb_test only
.venv/bin/python manage.py migrate --database=migrator             # 0013, 0014 into envdb
.venv/bin/python manage.py import_usgs 36003 --dry-run             # fetch + report, writes nothing
.venv/bin/python manage.py import_usgs 36003                       # first load (2016 → today)
.venv/bin/python manage.py import_usgs 36003                       # re-run: expect 0 added
```

## 8. Risks and limits
- The API is new and its version is still moving (`v0`→`v1` during this project). The base URL is one constant, and the tests use saved responses, so a change shows up as one failing live run, not as silent bad data.
- A Steward-validated value that USGS later revises keeps the old number (D54, deliberate). The run output lists those rows.
- Validation by migrator/superuser SQL would also leave `reviewed_by` NULL and look like an importer validation. Only the web UI and the importer should change status.
- Continuous (15-minute) values are out of scope: the schema, standards and baselines are built on daily means.
- Scheduling (cron) and the Steward "Import" admin action are later work (Phase 7 / staff UI); this step is the CLI.
