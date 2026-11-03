# Design — Allegany County Environmental Data System

*Phase 4 (complete, awaiting approval). Parts A–D.*

## A. Conceptual ERD
```mermaid
erDiagram
  LOCALITY ||--o{ LOCALITY : contains
  LOCALITY ||--o{ SITE : locates
  SITE_TYPE ||--o{ SITE : classifies
  DATA_SOURCE ||--o{ SITE : publishes
  WATER_CLASS |o--o{ SITE : "applies to"
  SITE ||--o| WELL_DETAIL : "well facts"
  SITE ||--o| SPILL_DETAIL : "spill facts"
  SITE ||--o| REMEDIATION_DETAIL : "cleanup facts"
  SITE ||--o{ OBSERVATION : records
  PARAMETER ||--o{ OBSERVATION : measures
  UNIT ||--o{ PARAMETER : "canonical unit"
  PARAMETER ||--o{ STANDARD : "limited by"
  WATER_CLASS |o--o{ STANDARD : scopes
  DATA_SOURCE ||--o{ OBSERVATION : provides
  DATA_SOURCE ||--o{ IMPORT_RUN : "fetched from"
  IMPORT_RUN |o--o{ OBSERVATION : loaded
  OBSERVATION ||--o{ OBSERVATION_QUALIFIER : flagged
  QUALIFIER ||--o{ OBSERVATION_QUALIFIER : defines
  USER_ACCOUNT ||--o{ STEWARD_ASSIGNMENT : "assigned to"
  LOCALITY ||--o{ STEWARD_ASSIGNMENT : "stewarded by"
  USER_ACCOUNT |o--o{ OBSERVATION : entered
  USER_ACCOUNT ||--o{ SAVED_COMPARISON : owns
  SAVED_COMPARISON ||--|{ SAVED_COMPARISON_LOCALITY : includes
  LOCALITY ||--o{ SAVED_COMPARISON_LOCALITY : "compared in"
  USER_ACCOUNT ||--o{ WATCH : watches
  LOCALITY |o--o{ WATCH : "watched as town"
  SITE |o--o{ WATCH : "watched as site"
  USER_ACCOUNT ||--o{ NOTIFICATION : receives
  OBSERVATION ||--o{ NOTIFICATION : triggers
  USER_ACCOUNT ||--o{ EXPORT_LOG : exports
  USER_ACCOUNT |o--o{ AUDIT_LOG : "acted in"
```

### 3NF notes
- 1NF: qualifiers in a junction table (not "P, e" text); saved-comparison towns in a junction table; a PostGIS point is one atomic value.
- 2NF: site and parameter attributes live in their own tables, not on observation.
- 3NF: site_type lookup holds kind (subtype → kind); county found via locality.parent; values stored in the parameter's canonical unit (no unit column on observation/standard); **exceedance is derived in a view, never stored** (would go stale when standards change).
- Not redundant: observation.data_source (a WQP or manual reading can occur at a USGS site).
- Deliberate denormalization: site.locality_id (for RLS speed), kept correct by a trigger that sets it from the geometry.
- Subtype tables for pressure details (no sparse columns, no JSON blobs). Audit/export logs store JSON snapshots by design.
- Our field names, not the sources'; importers map documented source columns in Phase 5.

## Logical tables (22)
locality · data_source · unit · parameter · water_class · standard · site_type · site · well_detail · spill_detail (S) · remediation_detail (S) · import_run · observation · qualifier · observation_qualifier · steward_assignment · saved_comparison · saved_comparison_locality · watch · notification · export_log · audit.audit_log · backup_log — plus Django auth tables (groups Analyst, Steward, Admin).

## B. Physical schema
- Schemas: `public` (Django-managed base tables), `analysis` (hand-written views/functions), `audit` (audit log + trigger fn). Extensions: postgis, btree_gist.
- Types: bigint identity PKs; geometry(MultiPolygon,4326) boundaries; geometry(Point,4326) sites; distances via ::geography; timestamptz (daily values at local midnight America/New_York); numeric values; text + CHECK for codes; FIPS stored as text.
- Key constraints: locality.fips UNIQUE digits; site UNIQUE(data_source, source_site_id); observation UNIQUE(data_source, source_record_id), status CHECK, reject_reason required when rejected, provenance CHECK (import run or entered_by); standard EXCLUDE overlapping effective date ranges per (parameter, class, averaging period); detail tables composite FK (site_id, site_type_code); watch CHECK num_nonnulls(locality_id, site_id)=1.
- standard columns: parameter, water_class (null = all), comparator (max/min), limit_value, compare_statistic, averaging_period, citation, effective_from, effective_to.
- Triggers: site_set_locality (ST_Covers; refuse if outside all towns); observation_check_range; audit.log_change; audit.block_modify; notify_exceedance (S); stamp reviewed_by/at on status change.
- Indexes: GiST boundary; GiST location + (location::geography); observation(site, parameter, observed_at); partial observation(site) WHERE status='provisional'; site(locality_id); notification(user) WHERE read_at IS NULL; audit(table_name,row_pk),(occurred_at).
- DB roles: envdb_owner (NOLOGIN owner) · envdb_migrator (deploy) · envdb_web (Django; not owner; under RLS) · envdb_import (CLI imports) · envdb_readonly (analysis schema) · envdb_backup (BYPASSRLS, pg_dump).

## C. Architecture & analysis
```mermaid
flowchart LR
  U[Browser: Leaflet + Chart.js] -->|HTTPS 443| C[Caddy: TLS, static]
  C --> G[Gunicorn]
  G --> D[Django 5.2: templates, admin site, middleware]
  D -->|envdb_web, sets app.user_id per request| P[(PostgreSQL 18 + PostGIS: RLS, triggers, analysis views)]
  I[Import management commands] -->|envdb_import| P
  S[USGS, WQP, DEC, TIGER] --> I
  B[Scheduled pg_dump] -->|envdb_backup| P
  B --> V[(Backups + off-machine copy)]
```
- Server-rendered Django templates + light JS; GeoJSON via ST_AsGeoJSON; simplified boundaries for display only; OpenStreetMap tiles with attribution; Steward imports run as an admin action (small data); bulk loads via CLI.
- Analysis objects (all `security_invoker = true`): obs_vs_standard · exceedance · town_pressure_density · pressures_near(site, radius) / pressures_near_town · nearest_monitoring_site · monthly_summary / annual_summary · trend (regr_slope, period change) · flow_baseline (materialized, validated data only, p10/p50/p90 ±7 days) · flow_condition · town_latest_status.
- Exceedances are screening comparisons, not regulatory determinations (methods page says so).

## D. Authentication & access control
- Argon2; 12+ char passwords; Secure/HttpOnly/SameSite=Lax cookies; HSTS; 30-min staff idle timeout; lockout 5/15 min; TOTP for Admins (S); no Django superusers (CHECK); first Admin via create_admin.
- Layers: UI hides → Django groups/permissions (Steward lists filtered for convenience) → PostgreSQL RLS + grants (enforcement) → audit trigger.
- Identity: ATOMIC_REQUESTS; middleware `set_config('app.user_id', id, true)` (transaction-local, safe with connection reuse); DB derives role from groups; missing identity = public (fail closed); exports built inside the request.
- Helper functions: app_user_id(), app_role() (admin > steward > analyst > public; inactive = public), app_localities() (county assignment includes its towns).
- Observation policies: read = validated OR (provisional AND role ≠ public) OR admin OR site in my localities; insert/update = admin OR (steward AND site in my localities); no delete; envdb_import permissive.
- Other tables: sites/details read all, write admin or steward-assigned (WITH CHECK after locality trigger); reference tables read all, write admin; owner-only for saved comparisons/watch/notification; export_log owner+admin; steward_assignment own+admin read, admin write; auth_user_groups: anyone may add Analyst membership, Steward/Admin grants and removals admin-only; audit log admin read, trigger-only write.
- Limitation: RLS protects against app bugs, not full compromise of the web role (parameterized queries still essential).

## Low-fidelity wireframes (to be elevated in Claude Design)
Home/map with layer toggles, town picker, Map/Table toggle, source + OSM attribution · Town page: pressures (counts, density) | latest monitoring status vs standard with citation; nearest site when none; disclaimer · Site page: parameter + period selectors, chart with standard line or p10/p90 band, Chart/Table toggle, provisional toggle (Analyst), source + retrieval date · Analyst analysis page: tabs Exceedances/Proximity/Trends/Compare; proximity map with radius ring + distance table; Export CSV (logged) · Steward review queue in Django admin: filter status/locality, bulk Validate, Reject needs reason.
