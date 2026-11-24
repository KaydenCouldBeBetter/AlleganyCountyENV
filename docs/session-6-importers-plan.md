# Session 6 plan: the remaining importers

**Status (Nov 23, 2026):** plan only; nothing in this document is built yet. Sources were checked live on Nov 23, 2026 (counts below are for Allegany, county FIPS 36003). Built so far: TIGER towns (R1, `add_locality`), USGS daily values (R2, `import_usgs`, 4 sites, 14,722 values), DEC oil and gas wells (R5, `import_dec_wells`, 2,690 Active and Inactive wells, D63–D65).

Requirements: `allegany-env-ui/docs/requirements.md` section 3 (R1–R13). Pattern to copy: `docs/session-5-usgs-importer-plan.md` and the DEC wells importer.

## 1. What is left

| # | Source | Priority | Allegany data (Nov 23, 2026) | Location | Ready in the schema? | Size of the job |
|---|---|---|---|---|---|---|
| R10 | DEC Environmental Remediation Sites (data.ny.gov `c6ci-rzpg`) | Should | **18 sites** (1,225 rows: one per site × control × contaminant) | Latitude/longitude on every site | Yes: `remediation_site` type, `core_remediationdetail`, import grants | Small |
| R11 | DEC Spill Incidents (data.ny.gov `u44d-k5fk`) | Should | **1,667 spills** since 1984 (524 since 2016, 23 still open; 1,813 rows: one per spill × material) | **None.** Street address, postal locality and a 4-digit SWIS town code only | Mostly: `spill` type, `core_spilldetail`; needs a "location is approximate" flag (decision S-1) | Medium |
| R3 | Water Quality Portal + USGS samples | **Must** | **52 sites, 5,695 results** since 2016 (USGS 3,930 to Sep 2021, DEC 1,430 to Oct 2025, three small programs) | Site coordinates | Partly: `water_quality_site` type exists; needs ~12 parameters, units, unit conversion | Large |
| R4 | 6 NYCRR water classes (Parts 701, 800–941) and standards (Part 703) | **Must** | No data to download: a curated seed from the regulation text | n/a | Yes: `core_waterclass`, `core_standard`, `analysis.exceedance` | Medium (reading regulations) |
| R9 | NOAA NCEI CDO v2, GHCN-Daily | Should | Unknown until a token is issued | Station coordinates | No: needs a `weather_station` type and climate parameters | Medium |
| R6–R8 | EPA AQS, DEC air stations, NAAQS | Should | **No DEC air station in Allegany**; the nearest is Pinnacle, Steuben County (42.091, −77.210) | Station coordinates, outside the county | No: every site must fall inside one of the county's towns (trigger `site_set_locality`) | Large (schema decision A-1) |
| R12–R13 | EPA TRI, ECHO | Could | Not checked | | | Not planned |

Also pending, not an importer: the wells map layer (D65: canvas dots from a cached `/map/wells.json`). Wells are kept off the maps until then; the town tables and pressures panel count them.

## 2. Order, and why

1. **R10 Remediation sites.** Smallest, has coordinates, detail table and grants already exist. A good first run for a shared data.ny.gov client.
2. **R11 Spills.** Same client; the only real question is placement (S-1).
3. **R3 Water quality.** The only remaining **Must** with data, and the one that makes the site's main promise work: comparing measured conditions with standards.
4. **R4 Standards and water classes.** After R3, because none of today's parameters (streamflow, gage height, depth to groundwater) has a Part 703 standard. Every reading on the site shows "No standard" or a typical range until R3 and R4 are both in.
5. **R9 Climate**, then **R6–R8 Air**, if time allows. Both need a new site type, and air needs the out-of-county decision.

R3 and R4 are the Musts; if time is short, do them before R10/R11. The order above puts the two small pressure importers first because they are quick, share one client, and fill the map's empty pressure layers.

## 3. Shared pattern (every importer)

- `core/importers/<name>.py`: HTTP client, no database. Retries 429/5xx, SHA-256 over every response body, generic User-Agent, row parsing into frozen dataclasses with "problems" for unreadable rows.
- `core/importers/<name>_loader.py`: writes through `envdb_import`; `start_run` / `execute_run` (D61) so a failure changes nothing and is recorded; a site must fall inside one of the county's towns (D60), checked in Python against prepared town outlines; never deletes (session 3); upsert on `(data_source, source_site_id)`.
- `manage.py import_<name> 36003 [--dry-run]`, built like `import_dec_wells`.
- A migration seeds the `DataSource` row (terms + attribution) and any new parameters, units and site types.
- Tests: client tests on saved real responses (`core/tests/fixtures/<name>/`), loader tests in `envdb_test` as `envdb_import` in fake county 99001, then deliberate breaks to prove the tests catch them.
- Decisions recorded in `allegany-env-ui/docs/project-record.md` (next free number: **D66**; check `git fetch` first, the Mac may have used some).
- Kayden runs migrations and real imports; nothing is loaded into `envdb` on their behalf.

**Shared data.ny.gov client.** The wells client (`core/importers/dec_wells.py`) already does Socrata paging, retries and checksums. Before R10, move the HTTP part into `core/importers/socrata.py` and keep only the dataset-specific parts (columns, parsing, code tables) per source.

**Filtering by code, never by name (D20).** data.ny.gov datasets use NY's **SWIS** codes, not FIPS. Allegany's SWIS county code is `02` (seen on every Allegany spill and remediation row). Keep a small FIPS → SWIS county table, and where a dataset has a point, filter by geometry instead (`within_box` on the county's extent, then the exact town check).

## 4. R10 Environmental Remediation Sites

- **Endpoint:** `https://data.ny.gov/resource/c6ci-rzpg.json`, filtered by `within_box(georeference, …)` on the county extent; also check `swis_code` starts with `02`.
- **One site per `program_number`** (e.g. `902003` Sinclair Refinery, Wellsville). Rows repeat per control, operable unit and contaminant: group them in the loader.
- **Mapping:** `Site(site_type='remediation_site', source_site_id=program_number, name=program_facility_name)`; `RemediationDetail(dec_site_number, program=program_type, classification=siteclass, status=…)`.
- **Allegany today:** HW (State Superfund) 16 sites, BCP 1, RCRA 1. Site classes 04, C, N, P.
- **To verify in step 1:** the program-type and site-class legend from DEC's own dataset attachment (as for wells, labels come from DEC's dictionary, never from memory); what `status` should hold, since the dataset has no status column (likely leave it blank and show the class).
- **Terms:** OPEN-NY. Requirements note DEC's site **boundary** shapefiles are not redistributable; we use points only, credited to DEC.
- **Decision to record:** which program types count as a "cleanup site" pressure (all of them is the simple answer).

## 5. R11 Spill Incidents

- **Endpoint:** `https://data.ny.gov/resource/u44d-k5fk.json`, filtered by `starts_with(swis_code, '02')` (a code, not the county name). All 1,813 Allegany rows have a 4-digit SWIS code; there are 30 distinct codes.
- **One spill per `spill_number`;** rows repeat per material. The loader joins materials (`material_spilled`), sums `quantity` only where the unit is Gallons (1,308 rows; 71 rows are Pounds, 434 have no unit), and keeps `spill_date`, `close_date`.
- **Window:** requirements say full history for pressures; 524 of the 1,667 spills are since 2016. Decision S-2.
- **Placement (decision S-1).** `Site.location` is required and decides the town. Options:
  - **(a) Town from the SWIS code, point = a point inside that town, flagged approximate.** Exact town counts; no false precision if the map draws spills only as town counts, never as dots. Needs a SWIS → town FIPS crosswalk (29 towns, from NYS civil boundaries data that carry both codes) and a `location_approximate` flag (migration).
  - **(b) Geocode street addresses** with the U.S. Census Geocoder (public domain, free batch service), falling back to (a) for addresses it cannot match. Rural route addresses ("COUNTY RD 48") will often fail; sends addresses (public records) to the Census Bureau.
  - Recommendation: **(a)**, with (b) as a later improvement.
- **30th SWIS code:** 29 towns but 30 codes; find out which code is not a town (possibly a county-level or retired code) and report its rows.

## 6. R3 Water quality (Water Quality Portal + USGS samples)

> **Detailed plan (Nov 24, 2026): `docs/session-6-water-quality-plan.md`**, which supersedes the mapping table below. It adds USGS DO ("Oxygen" 00300) and nitrate + nitrite (00631) and a preferred-else-fallback rule per visit, and finds that only 9 of the 13 parameters have a numeric NY standard.

- **What exists since 2016:** 52 sites. By organization: USGS-NY 3,930 results (last sample Sep 15, 2021 in the legacy service), NYSDEC `21NYDECA_WQX` 1,430 (to Oct 14, 2025), Chesapeake Monitoring Cooperative 192, Army Corps CENAB 72, NALMS 71.
- **The catch:** WQP's legacy (WQX 2.2) service no longer receives new USGS data; USGS results after early 2024 are only in the **WQX 3.0** service (beta) or USGS's own Samples API. A WQX 3.0 request on Nov 23 returned only part of the data and an "INCOMPLETE DATA … PLEASE RETRY" row. **Step 1 is research:** pick the source per organization (likely legacy WQP for non-USGS organizations and USGS's Samples API for USGS), and make sure the same sample is never loaded twice.
- **Research result (Nov 24, 2026): one source, the legacy WQP service, is complete for Allegany.**
  - USGS has **no** Allegany samples after Sep 15, 2021 in any service: the Samples API and WQP (`providers=NWIS`) both return 0 results from Oct 1, 2021. The Samples API returned only 96 of USGS's 3,930 rows since 2016 (`basicphyschem` profile), so it is the *less* complete source here. No second client is needed.
  - USGS's 3,930 results are 19 sampling visits to **12 groundwater wells** (2016, 2018, 2020, 2021; mostly pesticide and VOC screens, 2,821 "Not Detected"). None is one of the 4 USGS sites already loaded.
  - **DEC** (`21NYDECA_WQX`) is the stream data: 28 sites, 90 visits, 1,430 results, Apr 2021 – Oct 2025, all "Accepted"; 351 "Not Detected". DEC also sampled PFAS (ng/L) — out of scope for now.
  - Chesapeake Monitoring Cooperative (8 sites, 2016–17, field measurements), Army Corps CENAB (2 sites, 8 samples, 2016–19), NALMS (2 lakes, Secchi depth only, no standard).
  - **Units differ by organization:** DEC reports alkalinity, nitrate + nitrite, magnesium, hardness in µg/L, others in mg/L; characteristic names differ too ("Temperature" vs "Temperature, water"). The importer maps (characteristic, fraction, unit) to our parameter and converts.
  - **Detection limits:** WQP's default result profile (not `narrowResult`) carries `DetectionQuantitationLimitMeasure`: 3,153 of the 3,172 "Not Detected" rows have one.
- **Parameters (Kayden, Nov 24: the core set with NY standards).** The 12 measurements come in 37 spellings across the five organizations. Mapping, by (characteristic, fraction, unit), and for USGS by parameter code, because one USGS visit can report the same measurement twice (field and lab pH 00400/00403, field and lab conductance 00095/90095, measured and calculated TDS 70300/70301):

  | Our code | Canonical unit | Accepted | Left out (reported) |
  |---|---|---|---|
  | `ph` | pH units | pH (DEC, CMC, CENAB); USGS field pH 00400 | USGS lab pH 00403 |
  | `dissolved_oxygen` | mg/L | Dissolved oxygen (DO), mg/L | DO saturation (%) |
  | `water_temperature` | °C | "Temperature" (DEC), "Temperature, water" | |
  | `specific_conductance` | µS/cm at 25 °C | µS/cm (all); USGS field 00095 | USGS lab 90095 |
  | `chloride` | mg/L | DEC Total µg/L ÷ 1000; USGS Dissolved mg/L | |
  | `nitrate_n` | mg/L as N | DEC Total µg/L as N ÷ 1000; USGS "mg/l as N" | USGS "mg/l asNO3" (same sample); CENAB (basis not given) |
  | `nitrate_nitrite_n` | mg/L as N | DEC "Nitrate + Nitrite" µg/L as N ÷ 1000 | |
  | `total_dissolved_solids` | mg/L | mg/L (all); USGS measured 70300 | USGS calculated 70301, "tons/ac ft" |
  | `iron` | µg/L | DEC Total; USGS Recoverable (unfiltered) | USGS Dissolved (filtered: a different measure) |
  | `turbidity` | NTU | Turbidity, NTU | |
  | `alkalinity` | mg/L as CaCO3 | DEC µg/L as CaCO3 ÷ 1000; USGS Total mg/l CaCO3 | USGS Dissolved (same sample); CENAB "Alkalinity, carbonate" (a different measure) |
  | `phosphorus` | mg/L as P | DEC Total mg/L as P | |
  | `arsenic` | µg/L | Total µg/L (DEC, USGS) | |

  The basis of DEC's nitrate ("as N"), alkalinity ("as CaCO3") and phosphorus ("as P") is not in the legacy profile; it was read from the same DEC results in the WQX 3.0 service (`Result_MethodSpeciation`) on Nov 24. Each USGS parameter code in the table is to be confirmed against the data when the mapping is built. NALMS Secchi depths have no standard and are not loaded.
- **Results below detection (W-1, Kayden, Nov 24): store the detection limit with the `<` qualifier** (seeded in 0013). Shown as "< 1 µg/L", never counted as exceeding a standard. The 19 "Not Detected" rows without a limit are skipped and reported.
- **Time:** every result has a start time with EST/EDT; stored as that instant (unlike USGS daily values, which are local days).
- **Status:** WQP `ResultStatusIdentifier` Accepted/Final → validated, Preliminary → provisional (like D55).
- **Record id:** WQP activity id + our parameter code (`nwisny.01.01603683:ph`). The mapping keeps at most one result per parameter per visit, so the id is unique and re-runs never duplicate (US-13); two results that still collide are reported, not guessed.
- **New:** parameters, units, the `water_quality_site` type is already seeded.

## 7. R4 Water classes and standards

> **Detailed plan (Nov 24, 2026): `docs/session-6-water-quality-plan.md`** sections 3, 4 and 6: the 10 classes, 73 standards, censored comparisons, and the class of each sampling site checked against Parts 801/802/811/821.

Not an importer: a curated **seed migration** whose every row cites the regulation, kept editable by Admins (US-20).
- **Classes (Part 701):** A, B, C, D, with the (T) trout and (TS) trout-spawning suffixes as used in the county.
- **Standards (Part 703):** fixed-value standards for the R3 parameters, per class, with comparator, statistic, averaging period and effective dates (e.g. pH range and dissolved oxygen in 703.3; chloride, nitrate, TDS, iron for class A in 703.5). **Every value is copied from the regulation text in the step itself, not from memory.**
- **Out of scope at first:** standards that depend on hardness, pH or temperature (most metals, ammonia). Listed on the Methods page as not compared.
- **Assigning a class to each water-quality site** (US-16) is Steward work with a Part 800–941 citation. Allegany drains to three basins (Genesee, Allegheny, Susquehanna), so the Part numbers come from DEC's classification maps. Decision W-2: seed the classes for the ~52 sites in a migration, or leave it to the Steward screens.

## 8. R9 Climate and R6–R8 Air (if time allows)

- **R9 NOAA:** needs a free token, which **Kayden requests** at NCEI (it is tied to their email) and puts in `.env` as `NOAA_TOKEN`. New site type `weather_station` (monitoring) and parameters for daily precipitation and max/min temperature; no standards, so the typical-range comparison (D33-style percentiles) applies.
- **R6–R8 Air:** no station in the county. **Decision A-1:** show regional stations outside the county (needs either the neighbouring towns loaded with `add_locality`, or a schema change so a site can sit outside the county's towns, labeled "regional"), or drop air for this project. EPA AQS also needs a key that Kayden requests.

## 9. Decisions

Answered by Kayden on Nov 23, 2026 unless marked open. Each becomes a numbered decision (D66 onward) when its importer is built.

| Id | Question | Answer |
|---|---|---|
| — | Order | **R10 → R11 → R3 → R4** |
| S-1 | How to place spills, which have no coordinates | **Town from the SWIS code**: a point inside the town, flagged approximate, never drawn as an exact dot |
| S-2 | Spill window: full history (1,667) or since 2016 (524) | **Full history**, like wells |
| W-2 | Who assigns water classes to the ~52 sites | **Seeded in a migration with citations**; Stewards can change them. **Revised Nov 24:** a migration cannot classify sites the importer has not created yet, so a reviewed table in code is applied by the WQP importer to sites without a class (D73) |
| W-1 | Water-quality results below the detection limit | **Store the detection limit with the `<` qualifier**; never counted as exceeding |
| W-3 | Which water-quality measurements | **The core set with NY standards** (13 parameters, section 6) |
| A-1 | Air data from outside the county | **Not loaded** (Kayden, Nov 24; D78): the nearest monitor, Pinnacle State Park, is 44 km beyond the county line. The Methods page names it and links to AirNow and EPA |
