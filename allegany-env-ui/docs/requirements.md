# Requirements — Allegany County Environmental Data System

*Phases 2–3, approved. PostgreSQL approved by Prof. Enke.*

## 1. Roles
| Role | Who | Access | Sees | Does |
|---|---|---|---|---|
| Public | Residents | No account | Map, town, site, methods, sources pages; validated data only | Browse; RSS (Could) |
| Analyst | Officials, researchers, students | Self-registration (email verification Should) | Everything Public sees + provisional data, flagged | Exceedance, proximity, trend, compare tools; CSV export (logged); saved comparisons; watchlist + in-app alerts; submit observations (Could) |
| Steward | Data staff | Granted by Admin; limited to assigned localities (a county assignment covers its towns) | Analyst view + rejected data in assigned localities | Import, manual entry, validate/reject (reason required), correct values (history kept), manage sites and water classes — via restyled Django admin |
| Admin | System owner | Granted by Admin; first Admin via CLI; TOTP 2FA (Should) | Everything, incl. audit log and export log | Users, roles, locality assignments, reference data (parameters, units, standards, water classes, sources, site types, qualifiers), backups |

Roles are cumulative for reading. Restore and deleting audit rows or validated observations are available to nobody on the web.

## 2. Environmental impact analysis
- **Framework:** pressures (oil & gas wells, spills, remediation sites, permitted facilities) vs conditions (measured water, air, climate). Show where pressures concentrate, where conditions break thresholds, and where the two coincide — never claim cause.
- **Unit:** towns from Census TIGER county subdivisions; hierarchy state → county → town.
- **Window:** observations 2016–present; full history for wells and sites.
- **Analyses:** threshold exceedances (Must), pressure density per town (Must), proximity within X km (Must), trends (Must), town/county comparison (Should), composite index (Could), upstream (Won't).
- **Thresholds:** NAAQS (40 CFR 50) for air; 6 NYCRR Part 703 for water, by stream class (Part 701; classes in Parts 800–941) assigned per site by a Steward with citation; history percentiles (p10/p50/p90) where no standard exists (streamflow, climate). Exceedances are screening comparisons, not regulatory compliance determinations.

## 3. Data sources (verified Oct 27, 2026)
| # | Source | Provides | Priority |
|---|---|---|---|
| R1 | Census TIGER/Line NY county subdivisions 2025 (CC0) | Town boundaries | Must |
| R2 | USGS Water Data APIs (OGC) — county sites incl. 04221000 Genesee R. at Wellsville, 0422151208 Genesee R. below Vandermark Cr. at Scio, groundwater well Ag-261 at Alfred | Daily/continuous streamflow, site metadata | Must |
| R3 | Water Quality Portal (county filter `US:36:003`) | Discrete water-quality samples | Must |
| R4 | 6 NYCRR Parts 701, 703, 800–941 | Water classes and standards | Must |
| R5 | NYS DEC Oil, Gas & Other Regulated Wells (data.ny.gov, daily) | Well locations, type, status | Must |
| R6 | EPA AQS Data Mart API (free key; monitor in county unconfirmed → regional sites, labeled) | Historical air quality | Should → not loaded (D78: no monitor in the county) |
| R7 | NYS DEC Air Monitoring Stations (data.ny.gov) | Station locations | Should → not loaded (D78) |
| R8 | EPA NAAQS (40 CFR 50) | Air standards | Should → not loaded (D78) |
| R9 | NOAA NCEI CDO API v2, GHCN-Daily (free token; `FIPS:36003`) | Daily temperature/precipitation | Should |
| R10 | NYS DEC Environmental Remediation Sites (data.ny.gov; boundary shapefiles not redistributable, credit DEC) | Cleanup sites | Should |
| R11 | NYS DEC Spill Incidents | Spills | Should |
| R12 | EPA TRI via Envirofacts REST | Toxic releases | Could |
| R13 | EPA ECHO web services | Facility compliance | Could |

Rule: filter by FIPS or geometry, never by name. Every source is registered with its terms and attribution text, shown wherever its data appears.

## 4. User stories (MoSCoW: M/S/C)
| ID | Pri | Role | Story | Key acceptance criteria |
|---|---|---|---|---|
| US-01 | M | Public | Map of towns, sites, pressures | Boundaries, site markers by type, toggle per pressure layer; validated only; no login |
| US-02 | M | Public | Town summary | Pressure counts + density/km²; latest status per parameter vs standard with citation; nearest site + distance if none in town |
| US-03 | M | Public | Site detail | Time-series chart with threshold line; water class + citation; source and retrieval date |
| US-04 | M | Public | Methods & disclaimer | Methods page linked from every analysis page; "indicative, not causal" disclaimer visible |
| US-05 | M (05b S) | Visitor | Register & sign in | Unique email; always Analyst; submitted role ignored; email verification (S) |
| US-06 | S | Analyst | Compare 2–5 towns | Side-by-side table + chart; raw vs per km² toggle |
| US-07 | M | Analyst | Trends | Monthly/annual aggregates; change between periods; slope per decade; streamflow percentile classes |
| US-08 | M | Analyst | Exceedance report | Value, standard, magnitude; totals match hand-run SQL |
| US-09 | M | Analyst | Proximity | Sorted list + map; distances within 1% of PostGIS |
| US-10 | M | Analyst | Provisional data | Flagged + toggle; never in Public views |
| US-11 | M | Analyst | CSV export | Attribution + provenance columns; every export logged |
| US-12 | S | Analyst | Saved comparisons | Save, name, reopen, delete; owner-only |
| US-13 | M | Steward | Import | Re-runs never duplicate; reports added/updated/rejected; records source + retrieval date; failed run changes nothing |
| US-14 | M | Steward | Manual entry | Unit + plausible-range validation; saved provisional with manual provenance |
| US-15 | M | Steward | Quality review | Validate/reject (reason required); rejected excluded from analyses; audited |
| US-16 | M | Steward | Manage sites | Location must fall in an assigned locality (DB-enforced); water class needs citation |
| US-17 | M | Steward | Corrections | Old/new value, who, when in audit log; validated data can't be deleted, only rejected |
| US-18 | M | System | Locality boundary | Public reads validated; Analyst/Steward validated+provisional everywhere; rejected only for that locality's Stewards + Admins; Steward writes only in assigned localities; forced RLS |
| US-19 | M | Admin | Users & roles | Promote/demote, assign localities, deactivate; last Admin can't be removed; audited |
| US-20 | M | Admin | Reference data | Standards with value, comparator, compare statistic, averaging period, class, citation, effective dates (no overlaps); sources with terms + attribution |
| US-21 | M (21b S) | Admin | Add locality by FIPS | Management command loads towns from TIGER; appears in all pickers |
| US-22 | M | Admin | Audit log | Filter by user/action/table/date; append-only |
| US-23 | M | Admin | Backups | File + checksum + history entry; restore by CLI only |
| US-24 | C | Analyst | Submit observation (citizen science) | Saved provisional; Steward reviews; submitter recorded |
| US-25 | S/C | Analyst/Public | Watchlist & alerts | DB-trigger in-app alerts on exceedance (S); RSS per town (C); email alerts Won't |

Won't (this build): email alerts, upstream analysis, real-time streaming, mobile apps, prediction, street-address search.

## 5. Non-functional requirements
| ID | Requirement |
|---|---|
| S1 | Argon2 password hashing; min 12 chars + Django validators |
| S2 | HTTPS only; HSTS; Secure, HttpOnly cookies |
| S3 | CSRF on all forms; 30-min idle timeout for Steward/Admin |
| S4 | Lockout after 5 failed sign-ins in 15 min |
| S5 | Least-privilege DB roles (owner NOLOGIN, migrator, web, import, readonly, backup); none superuser |
| S6 | RLS on locality-scoped and owner-scoped tables |
| S7 | Parameterized queries only |
| S8 | Secrets in environment variables only |
| S9 | Append-only audit log (revoked privileges + trigger) |
| S10 | TOTP 2FA for Admins (Should) |
| P1 | Pages < 2 s; analyses < 3 s on 10 years of data |
| P2 | GiST indexes on geometry; composite (site, parameter, time) index |
| P3 | ~25 concurrent users (Should: load test) |
| U1 | Town status within 3 clicks of home |
| U2 | Units always shown; plain-language labels; methods link everywhere |
| A1 | WCAG 2.2 AA on Public/Analyst pages (Must) and staff pages (Should) |
| A2 | Table alternative for every map and chart |
| D1 | PK/FK, NOT NULL, range checks, controlled units, unique source-record key |
| D2 | UTC storage, America/New_York display |
| D3 | Geography type for distances |
| D4 | Provenance on every observation; reject, never delete |
| R1 | Nightly pg_dump, 7 daily + 4 weekly; RPO 24 h, RTO 1 h; restore tested before demo |
| M1 | Rebuildable via Docker Compose; versioned migrations; README |
| C1 | Current Chrome, Firefox, Edge, Safari; usable at phone width |

## 6. Role-permission matrix
✓ allowed · — no · Assigned = Steward's localities · Own = rows the user created

| # | Capability | Public | Analyst | Steward | Admin | Enforced by |
|---|---|---|---|---|---|---|
| 1 | Browse map/town/site/methods (validated) | ✓ | ✓ | ✓ | ✓ | DB RLS |
| 2 | Register (always Analyst) | ✓ | — | — | — | App |
| 3 | See provisional (flagged), all localities | — | ✓ | ✓ | ✓ | DB RLS |
| 4 | See rejected | — | — | Assigned | ✓ | DB RLS |
| 5 | Trend/exceedance/proximity/compare tools | — | ✓ | ✓ | ✓ | App |
| 6 | CSV export (logged) | — | ✓ | ✓ | ✓ | App + export log |
| 7 | Saved comparisons, watchlist, alerts | — | Own | Own | Own | DB RLS (owner) |
| 8 | Submit observation (Could) | — | ✓ provisional | ✓ | ✓ | DB RLS |
| 9 | Import data | — | — | Assigned | ✓ | App + DB RLS |
| 10 | Enter/validate/reject/correct observations | — | — | Assigned | ✓ | DB RLS + audit trigger |
| 11 | Create/edit sites; water class | — | — | Assigned | ✓ | DB RLS + spatial trigger |
| 12 | Users, roles, assignments | — | — | — | ✓ | App + DB |
| 13 | Parameters, units, standards, sources | — | — | — | ✓ | DB |
| 14 | Add locality | — | — | — | ✓ | Management command |
| 15 | View audit log | — | — | — | ✓ | DB |
| 16 | Edit/delete audit entries | — | — | — | — | DB |
| 17 | Delete validated observation | — | — | — | — | DB |
| 18 | Run backup | — | — | — | ✓ | App → script |
| 19 | Restore | — | — | — | — | Server CLI only |

## 7. Use cases (summary)
- **UC-1 View town status** (Public): home → pick town (map or list) → town page → site chart. Alternates: no site in town → nearest site; keyboard/screen reader → table view.
- **UC-2 Analyze & export** (Analyst): choose analysis → filters → optional provisional → table + chart/map → CSV (logged). Alternates: empty state; validation messages.
- **UC-3 Import** (Steward): source + locality → fetch + checksum → filter by FIPS/geometry → upsert on (source, record id) → counts. Alternates: source down → failed run, no changes; unassigned locality → DB refusal.
- **UC-4 Review** (Steward): queue (assigned localities) → validate or reject with reason; correct instead → audit keeps old value; other locality → DB refusal.
- **UC-5 Manage roles** (Admin): find user → change group → assign localities; last Admin protected.
- **UC-6 Backup** (Admin): run or scheduled → dump + checksum → history; failure shown; restore via documented CLI only.

## 8. Constraints, assumptions
Constraints: 40 hours, one developer, open source at $0, public data only, API keys/rate limits, two hand-ins per week, sparse rural monitoring. Assumptions: sources stable until demo; server reachable on demo day; English only; classroom-scale traffic.

## Source URLs
TIGER: https://catalog.data.gov/dataset/tiger-line-shapefile-current-state-new-york-county-subdivision · USGS APIs: https://api.waterdata.usgs.gov · WQP: https://www.waterqualitydata.us/webservices_documentation/ · NYS water standards: https://www.dec.ny.gov/chemical/125879.html · DEC wells: https://www.dec.ny.gov/energy/1524.html · NAAQS: https://www.epa.gov/criteria-air-pollutants/naaqs-table · ECHO: https://echo.epa.gov/tools/web-services · DEC remediation boundaries terms: https://www.dec.ny.gov/chemical/102009.html
