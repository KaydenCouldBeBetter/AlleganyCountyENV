# Project Record — Allegany County Environmental Data System

*As of Mon Nov 23, 2026. Source of truth for status and decisions; details live in requirements.md and design.md.*

## Project
- **Course:** CISY 8503 Applied Database Management, Alfred State College — Prof. Evan Enke
- **Assignment:** Open Source Database Lab 1 (100 points). Build an RDBMS that stores and manipulates environmental data for a locality, with location-based analysis of environmental impact, a web-hosted interface, and a variety of user and administrative roles. Demo and discuss with Enke, then submit via Blackboard with a cover page.
- **Student:** Kayden Streiff
- **Locality:** Allegany County, NY (FIPS 36003), analyzed by town; locality is modeled as data so more counties can be added by FIPS code.

## Status
| Phase | Status |
|---|---|
| 0 Kickoff | Approved |
| 1 Planning | Approved (Stack A) |
| 2 Requirements gathering | Approved |
| 3 Analysis & specification, Needs Assessment, approval packet | Approved |
| 4 Design | Complete; awaiting Enke's approval + 3 security quiz answers. High-fidelity mockups done in Claude Design (Nov 2): design system "Allegany Env — Civic" + three canvases (Public & Account, Analyst, Staff), all 46 screens at 1440 and 390 with their states; index in screen-index.md. Kayden accepted the mockups as the starting point for the build (Nov 2). |
| 5 Implementation | In progress (Nov 23). Done and tested (234 tests): PostgreSQL/PostGIS container with roles and schemas, 22 models + migrations, database security layer (RLS, audit log, triggers, identity middleware; `docs/security.md`), reference seed (TIGER and USGS sources, streamflow, groundwater depth, gage height, USGS qualifiers), `add_locality` (Allegany County + 29 towns loaded), separate test database, staff site at `/staff/` restyled with the design tokens, Admin audit log page (US-22, S-16), analysis layer (exceedance, density, proximity, trends, flow baseline, latest status; `docs/analysis.md`; every analysis < 0.3 s on 10 years of synthetic data), USGS importer `import_usgs` (14,722 daily values at 4 sites loaded on Fedora). Not started: WQP and DEC importers, pages, accounts, the other staff screens (`is_staff` question open). Details: `docs/session-3-progress.md`, `docs/session-4-progress.md`, `docs/session-5-progress.md` |
| 6–9 | Not started (6 Testing, 7 Deployment, 8 Security & recovery plan, 9 Demo & submission) |

**Budget:** ~13 of 40 hours used as of Nov 2 (not updated since; Phase 5 had ~15.5 hours). No due date (two-hand-ins-per-week rule still applies; this lab can't be submitted before the week of Nov 9).

## Stack
PostgreSQL 18 + PostGIS (DBMS approved by Enke; PostGIS and hand-written SQL accepted) · Django 6.1.2 (server-rendered templates; Django admin site restyled for Stewards/Admins) · Leaflet maps · Chart.js charts · Caddy (provisional, confirmed in Phase 7) · Gunicorn · Docker Compose · hosted on Kayden's own hardware (Oracle Always Free VM fallback). All open source.

## Decisions
| # | Decision |
|---|---|
| D1 | Locality modeled as data; Allegany County first |
| D2/D7 | PostgreSQL 18 + PostGIS; Django 6.1.2 (originally written as 5.2 LTS; the project skeleton was built on 6.1.2 and kept, Nov 4), Leaflet, Docker Compose — DBMS approved by Enke |
| D8 | Own hardware; Oracle Always Free VM fallback |
| D9 | Analysis logic in SQL views/functions; Django reads them |
| D10/D29 | Build a full vertical slice first; Should items only after Musts work end to end |
| D11 | Four roles: Public (no login), Analyst (self-registered), Steward (locality-scoped staff), Admin |
| D12 | Self-registration only ever creates Analysts; first Admin via `create_admin` command |
| D13 | Data from imports and manual entry; statuses provisional/validated/rejected; Public sees validated only |
| D14 | RLS reads: Public validated; Analyst & Steward validated+provisional everywhere; rejected only for that locality's Stewards and Admins. Steward writes limited to assigned localities. FORCE RLS; app role doesn't own tables |
| D15 | Impact framework: pressures vs conditions; indicative, never causal |
| D16 | Must data: USGS water, Water Quality Portal, DEC oil & gas wells. Should: air, climate, remediation sites, spills. Could: TRI, ECHO |
| D17 | Unit of analysis = towns (TIGER county subdivisions); villages excluded (overlap → double counting) |
| D18 | Observations 2016–present; full history for wells/sites |
| D19 | Standards per water class (assigned by Steward with citation); site percentile baselines where no standard |
| D20 | Filter imports by FIPS or geometry, never by name (Allegheny PA / Town of Allegany, Cattaraugus Co. collide) |
| D21 | Distances with PostGIS geography (county straddles UTM 17/18) |
| D22 | Alerts: in-app via DB trigger (Should), RSS (Could), email (Won't) |
| D23 | Email verification (Should, console backend); TOTP 2FA for Admins (Should) |
| D24 | WCAG 2.2 AA; RPO 24 h / RTO 1 h |
| D25 | Citizen-science submissions (Could) |
| D26 | RLS also scopes saved comparisons, watches, notifications to owner |
| D27 | Django admin site (restyled, role-restricted) is the Steward/Admin UI |
| D28 | MoSCoW as in requirements.md |
| D30 | Restore is command-line only; nobody can delete audit rows or validated observations |
| D31 | Caddy replaces Nginx (provisional until Phase 7) |
| D32 | Documentation lives in the repo as Markdown; README carries cover-page details |
| D33 | No due date; one county to start |
| D34 | `standard.compare_statistic` says which observation statistic a standard is checked against |
| D35 | All analysis views `security_invoker = true`; baseline built from validated data only (a plain view, not materialized: D51) |
| D36 | Server-rendered pages; four Docker Compose services (caddy, web, db, backup) |
| D37 | Identity passed as transaction-local `app.user_id`; DB derives role; no identity = Public (fail closed) |
| D38 | No Django superusers (CHECK `is_superuser = false`) |
| D39 | RLS on `auth_user_groups`: anyone may join Analyst; Steward/Admin grants Admin-only |
| D40 | Policies call helper functions wrapped in `(SELECT …)` |
| D41 | Migrator role has a permissive policy; owner has none → app misconfigured as owner fails closed |
| D42 | Documented limitation: RLS guards against app bugs, not full compromise of the web role |
| D43 | Visual direction: civic and trustworthy, fully tokenized so an Alfred State theme can be swapped in; desktop (1440) and phone (390) artboards for every screen |
| D44 | Town/site search = "Spotlight search" (chosen Nov 2 from four options): large search field with "/" shortcut; dropdown of rich result rows grouped Towns / Monitoring sites (icon tile, matched letters bold + underlined, counts caption, status badge); active row = accent tint + 3 px inset focus outline; full-screen sheet on phone. Used everywhere a town or site is found or picked. Spec: design system component "Spotlight" |
| D45 | Town and site lists (home Table view, Towns page, site lists) use the "rich table" styled like Spotlight rows, with a Spotlight filter field above. Spec: design system DataTable, rich variant |
| D46 | "Include provisional data" starts Off on every visit; the choice lasts only for the current page/URL (?provisional=1) and is never saved per user |
| D47 | A town is a TIGER county subdivision with `FUNCSTAT = 'A'` (active government): towns and cities, not reservations or fictitious areas. In Allegany County this excludes Oil Springs (1.5 km² reservation carved out of Cuba), so the town map has a small hole and a site placed there is refused as "outside every town". The county outline is the union of its towns. Loaded by `manage.py add_locality` |
| D48 | Tests run only in a separate database `<POSTGRES_DB>_test`, never in the working database: they assert exact row counts and write fixtures, which cannot share a database with real data. The test runner refuses to start on any non-`_test` database and migrates the test database on every run. No role has CREATEDB (NFR S5), so the superuser creates it (`db/init`, or `db/bootstrap/test-database.sh` for an existing volume) |
| D49 | When a class-specific standard and an all-classes standard cover the same parameter, comparator and averaging period on a date, only the class-specific one applies, so a reading is never counted twice. Annual means use the standard in force on the year's last reading |
| D50 | `envdb_readonly` (psql, QGIS, hand checks) sees exactly what Public sees: validated readings, places, sites, reference data; nothing about people or logs. Fixed in its own policies, not `app_role()`, because any session can set `app.user_id` |
| D51 | `analysis.flow_baseline` is a plain view computed on demand, not materialized: a materialized view refreshes as its owner, who sees no rows (D41). About 45 ms per gage |
| D52 | The "Include provisional data" toggle (D46) reaches the database as the transaction-local setting `app.include_provisional = 'on'`, set like `app.user_id`. Unset means validated only, so Analyst-toggle-off, Public and hand-run SQL agree. Rejected readings are never used in any analysis, even by Admins |
| D53 | JIT is off on the web connection (`-c jit=off` in `config/settings.py`): RLS makes the analysis plans look expensive, and compiling them cost 0.7–0.9 s per query for no gain at this data size |
| D54 | Human review wins: an import re-run never changes an observation a Steward or Admin validated or rejected (`reviewed_by` set); it is skipped, counted in `rows_skipped`, and a differing USGS value is reported |
| D55 | USGS `Approved` values import as `validated`, `Provisional` as `provisional` (USGS approval is a published review). `envdb_import` may insert provisional or validated rows with its run, never `rejected`, and may update only rows that are provisional or that it validated itself (`import_run_id` set, `reviewed_by_id` NULL). Migration 0014; replaces the session-3 rule "import writes provisional only" |
| D56 | USGS approval is also stored as a flag (`P`/`A`), and USGS qualifier words map to short codes (`ESTIMATED→e`, `ICE→Ice`, `REVISED→R`, `GREATERTHAN→>`, `LESSTHAN→<`, `EQUIP→Eqp`). Flags USGS drops are removed (DELETE grant for `envdb_import`, limited by RLS to rows it may update) |
| D57 | An unknown USGS qualifier word does not stop the import: the value is saved without it and the word is listed as a warning on the run, so an Admin can add the qualifier and re-run |
| D58 | USGS scope = live daily-mean series (statistic 00003) of mapped parameters: streamflow 00060, groundwater depth 72019, gage height 00065. In Allegany County that is 4 series at 4 sites (Nov 2026) |
| D59 | Import window: `--start`/`--end` override; otherwise 2016-01-01 on a series' first load (D18), then the earlier of 30 days ago and its oldest still-provisional value, so USGS approvals and revisions are picked up |
| D60 | A USGS site must fall inside one of the county's towns (checked before writing); otherwise it is skipped and reported instead of failing the run (e.g. a point in the Oil Springs hole, D47). Sites are found by FIPS at the API, placed by geometry |
| D61 | Import run lifecycle: the `ImportRun` is committed as `running` first; data and the `succeeded` mark go in one transaction; on any error the data rolls back and the run is marked `failed` with the message. `file_sha256` covers every response body in fetch order (it differs between runs because USGS stamps each response) |
| D62 | "Live" badge (P-03) = the series reported within 3 days (Eastern), whatever the reading's status. Public sees only validated readings and USGS approves weeks later, so `public.series_last_reported(site_ids)` (migration 0015; SECURITY DEFINER, owner `envdb_definer`, EXECUTE for `envdb_web` and `envdb_readonly` only) tells any caller the date a series last reported, never a value, status or qualifier. Rejected readings never count. The page then says newer provisional readings exist but are not shown |
| D63 | DEC wells (R5): only wells DEC lists as Active (AC) or Inactive (IN) are added, about 2,690 of Allegany's 16,700 rows (Nov 2026). Plugged, unknown-status and permit-only records are left out. Wells are found by `county_code` (the FIPS county number), placed by geometry like D60, and one DEC row is one well (unique 14-digit API number, stored as `31-003-xxxxx-xx-xx`). Codes are stored as DEC writes them; labels come from DEC's data dictionary (`core/importers/dec_wells.py`) |
| D64 | A DEC well already loaded is kept up to date whatever its status becomes, so a well DEC later plugs shows as plugged rather than staying "Active". The importer downloads every county row to see such changes. A well that disappears from DEC's data is kept and reported, never deleted (session 3) |
| D65 | Wells on the maps are small canvas dots fetched from a cached JSON endpoint only when the layer is shown, not SVG markers embedded in the page: ~2,700 markers would add about 0.3 MB to every home page and slow the map |
| D66 | DEC cleanup sites (R10): every program (State Superfund, Brownfield, Voluntary, Environmental Restoration, RCRA) and every site class is loaded, including Completed and No further action; the class is shown so a closed case is never mistaken for an open one. Sites are selected by geometry (the county's extent via `within_box`, then the exact town), one per DEC site code (`program_number`), whose repeated rows (per control, operable unit, contaminant) are grouped; a site whose rows disagree is reported, not guessed. Owner, operator and disposal names and addresses are never requested (they can name private individuals) |
| D67 | Sites known only to their town. DEC spills have no coordinates, only a SWIS municipal code, so a spill is placed in the town its 4-digit SWIS code names (`core/importers/swis.py`: SWIS joined to Census town FIPS on GNIS ids, never names) at a stand-in point inside that town, and marked `Site.location_precision = 'town'` (migration 0018; default `exact`). Such sites count in town tables and pressure density, are never drawn on a map, and are left out of distance results (`pressures_near`; `pressures_near_town` keeps them for their own town at 0 m). SWIS is DEC's own town assignment: 16 of 18 cleanup sites agree with their coordinates, the other two lie within 300 m of a town line. Spills with only the county code (`0200`, 56 rows, all 2005 or earlier) name no town and are skipped and reported |
| D68 | DEC spills (R11): full history (S-2; 1,667 Allegany spills since 1984, 1,616 placed in a town, 51 county-level). One spill per `spill_number`; its rows (one per material) are grouped, materials joined, and a spill whose rows disagree on town or dates is reported, not guessed. A spill is named from what was spilled and when ("Spill of gasoline and 2 other materials, 2002-02-27"), never from DEC's facility name or street, which for private dwellings can name the household; those columns are not requested. Gallons are stored only when DEC reports a positive amount in gallons: DEC writes 0 for unknown, pounds are not converted, and DEC notes an amount can include contaminated soil or water. Each spill sits at its town's `point_on_surface` (always inside the town, unlike a centroid) |

## Open items
- Read the USGS terms page and confirm the wording in migration `0010_seed_streamflow_reference` (the URL resolves; checked Nov 23), and read the provisional-data statement (https://waterdata.usgs.gov/provisional-data-statement/, refuses scripts) in a browser before quoting it. The 0 to 100,000 ft³/s range is confirmed safe (Wellsville record peak 38,500 ft³/s, 1972). The groundwater (−100 to 1,000 ft) and gage-height (−10 to 50 ft) ranges in `0013_seed_usgs_reference` are judgment calls.
- "Live" badge next to values from series USGS still updates daily (requested Nov 23; see `docs/session-5-progress.md`).
- Phase 4 approval + quiz answers (owner without FORCE; why backup role needs BYPASSRLS; views without security_invoker).
- Request AQS Data Mart key and NCEI CDO token (Should items only).
- Import-time checks: AQS monitor in county? Alfred GHCN station ID? County well count? Any TRI facilities?
- Confirm sign-in throttling and OTP packages (versions, licenses) in Phase 5; OTP most likely django-otp.
- Mockup question: request IDs in logging so the 500 page can show a reference.
- Small mockup gaps, optional: phone 500 page, the "rejected" confirmation message, 2FA recovery-code setup screen.
