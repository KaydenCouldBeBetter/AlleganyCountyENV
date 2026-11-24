# Session 6 plan, part 2: water quality (R3) and water classes and standards (R4)

**Branch:** `feature/water-quality`, from `feature/dec-wells` (it needs `core/importers/wqp.py` and migration 0020) · **Written:** Nov 24, 2026 · **Status:** steps 0–8 and 10 built Nov 24, 2026 (`docs/session-6-progress.md`); step 9, the real import on Fedora, is Kayden's.

Goal (R3, R4, US-03, US-08, US-13, US-16, US-20): `manage.py import_wqp 36003` loads the county's water-quality results since 2016 through `envdb_import`, safe to re-run, and every result with a NY numeric standard is compared with the standard for its site's water class, with the citation shown. Umbrella plan and earlier answers (W-1, W-2, W-3): `docs/session-6-importers-plan.md` sections 6, 7 and 9. Pattern to copy: `docs/session-5-usgs-importer-plan.md`, `core/importers/usgs_loader.py`, `core/importers/dec_spills_loader.py`.

## 0. Where the repo stands (`feature/dec-wells`, 8d005c2)
- **Built for R3:** `core/importers/wqp.py`, the client: stations and results as CSV. It refuses a download shorter than the row count the portal announced, keeps detection limits and the USGS parameter code, and has 16 tests on saved real CSV. Migration `0020_seed_wqp_reference`: the data source, 9 units and the 13 parameters with plausible ranges.
- **Not built for R3:** `core/importers/wqp_loader.py` (the client's docstring already names it), `import_wqp`, loader tests.
- **Built for R4:** only the schema. `core_waterclass`, `core_standard` (with the `standard_no_overlap` exclusion), `Site.water_class` plus `water_class_citation` (CHECK: a class needs a citation), `analysis.obs_vs_standard`, `exceedance` and `town_latest_status` (D34, D49). No class and no standard rows exist.
- **Gaps found while planning:**
  - `analysis` compares a value stored with the `<` flag as if it were measured, so a detection limit above a standard would count as an exceedance. W-1 forbids this (section 4).
  - The pages show `1`, not `< 1`, for such a value.
  - `Site.source_site_id` is 60 characters; two Chesapeake Monitoring Cooperative ids are 71.
- Migrations end at 0020; decisions at D68. This plan uses **0021–0023** and **D69–D77**. Run `git fetch` first: the Mac may have used some.

## 1. Research (live, Nov 24, 2026)

### Water Quality Portal: what the download holds
`Station/search` and `Result/search` with `countycode=US:36:003&startDateLo=01-01-2016` return 52 stations and **5,695 results** (380 visits, 2.7 MB), as in the umbrella plan. Checked beyond it:

| Finding | Consequence |
|---|---|
| USGS writes dissolved oxygen as **"Oxygen"** (00300 electrode or luminescence, 62971 gas chromatography, 00301 % saturation), not "Dissolved oxygen (DO)" | Mapped by parameter code (section 2) |
| USGS nitrate + nitrite is **00631** "Inorganic nitrogen (nitrate and nitrite)", mg/l as N, 13 visits; the umbrella plan listed only DEC | Added to `nitrate_nitrite_n` |
| On non-detects the result unit is **empty** and only the limit carries one (e.g. DEC turbidity, USGS nitrate) | The mapping reads the result unit, else the limit unit |
| DEC measured turbidity twice on 7 visits in July 2024: a field probe (`Field Msr/Obs`) and the lab (`Sample-Routine`, EPA 180.1), same site and minute, different activity ids | One reading per site, parameter and instant: the lab value wins (D69) |
| 3 USGS visits have lab pH (00403) but no field pH (00400) | Fallback rule (D69, Kayden Nov 24) |
| `MeasureQualifierCode` on the 13 measurements: `CON` 304 (WQX: "Value confirmed"), `J` 26 and `J+` 3 (estimated), `U` 6 (not detected), `ISAC` 2 ("Internal standard acceptance criteria not met") | `J`, `J+` and value type `Estimated` become `e`; `CON` adds nothing; `ISAC` and unknown codes are warned about (D71) |
| `ResultDetectionConditionText`: 1 USGS TDS with **"Systematic Contamination"** (blank contamination) | Rejected and reported (D70) |
| Status: Accepted (USGS, DEC), Final (CMC, CENAB, NALMS); the 24 USGS `Preliminary` rows are chromium and radioactivity, none of the 13 | Mapping as D55 |
| Activity types: only `Sample-Routine` and `Field Msr/Obs`; media all water; no quality-control samples in this county | QC and non-water rows are skipped anyway, and counted |
| Time zones as written: USGS `EST` all year, CMC `EDT` even in January, NALMS `EST` in summer | Stored as the instant written (client, already tested). CMC's winter values may be an hour off; noted on Methods, harmless for per-sample standards |
| `CENAB-ALM3` and `CENAB-1ALM3` share one coordinate (different years) | Two sites, as published; they overlap on the map |
| Station ids up to **71** characters | Migration 0021 widens `source_site_id` to 120 |
| NALMS (Cuba Lake, Rushford Lake): Secchi depth only | Nothing to load, so no site is created (D72) |

**Expected first load (prototype of section 2 run over this download):**
- **890 observations at 50 sites** (38 surface, 12 wells), 23 of them non-detects stored with `<`. By parameter: specific conductance 126, dissolved oxygen 105, water temperature 102, pH 101, alkalinity 56, nitrate + nitrite 56, iron 55, arsenic 54, chloride 53, TDS 53, nitrate 46, turbidity 43, phosphorus 40.
- 42 second measurements of a visit are left out (lab conductance 13, calculated TDS 12, lab pH 8, field turbidity 7, gas-chromatograph DO 2).
- 2 are rejected: the systematic-contamination TDS, and the CENAB DO of 30.7 mg/L outside the plausible range (as 0020 expects).
- 4,566 results are other measurements (pesticides, VOCs, metals without a standard here), counted, not loaded.

### Standards: the regulation text (6 NYCRR, read Nov 24, 2026 from the official text as published by Cornell LII)
- **703.3** (pH, DO, dissolved solids, turbidity):
  - pH 6.5–8.5 for AA, A, B, C and GA; 6.0–9.5 for D.
  - DO for AA, A, B and C depends on the trout designation:
    - **TS:** not less than 7.0 mg/L.
    - **T:** daily average ≥ 6.0 and never below 5.0.
    - **Non-trout:** daily average ≥ 5.0 and never below 4.0.
    - **D:** ≥ 3.0. GA has none.
  - Dissolved solids ≤ 500 mg/L for AA, A, B, C and GA.
  - Turbidity ≤ 5 NTU for **GA only** (surface turbidity is narrative, 703.2).
- **703.5 Table 1** (µg/L unless noted; "where more than one Type is listed for a water class, the most stringent applies", 703.5(b)):
  - Chloride 250,000 (A, AA, GA).
  - Nitrate as N 10,000 (A, AA, GA).
  - Nitrate and nitrite as N 10,000 (A, AA, GA).
  - Iron 300 (A, AA, GA).
  - Arsenic: 50 for A and AA (H(WS)); 25 for GA; 150 for A, AA, B and C (A(C), *dissolved form*); 340 for A–D (A(A), dissolved). Most stringent: A/AA 50, B/C 150, D 340, GA 25.
- **701.25(b):** in TS waters, standards for trout waters also apply.
- **701.15:** all fresh groundwater is class GA (DEC: "All fresh groundwater in New York State is Class GA").
- **No numeric standard:** water temperature, specific conductance, alkalinity, phosphorus. Phosphorus has DEC *guidance values* only (TOGS 1.1.1: 20 µg/L for most lakes; stream values issued Dec 2024). Kayden, Nov 24: no comparison for now.
- **Effective dates:**
  - DEC dates its current Parts 700–706 text to amendments effective **June 12, 2008**.
  - Every later amendment touches saline waters or bacteria only: 2019 BEACH Act (700, 703.4, 890); 2020 701.13–14; 2021 703.4; 2023 saline rule (701.26, 703.4; its Express Terms were read); 2025 saline reclassification.
  - So the freshwater values above have applied unchanged since at least 2008-06-12, which covers all data (2016+).

### Water classes of the sampling sites
- **Source:** DEC's *Water Quality Classifications* feature service (ArcGIS Online, NYSDEC Division of Water, data edited Oct 30, 2025). Each line segment carries `CLASSIFICA`, `STANDARD` and `PARTITEM` (Part and item number).
- **Matching:** each surface station was matched to its nearest classified segment within 300 m.
- **Every match was then checked against the regulation's own table:** Parts 801.4 (Olean Creek), 802.4 (Allegheny River), 811.6 (Chemung River) and 821.6 (Upper Genesee River).
- **Result:** 37 of 38 agree letter for letter.
- **Classes in the county's layer:** A, A(T), AA(T), B, B(T), C, C(T), C(TS) and D.
- **Close calls:**
  - `24832` (Genesee at Wellsville, 04-UGNS-137.8) is on item 5, C(T), "dam at Belmont to the mouth of Dyke Creek" (0 m). Item 6, **A(T)** (drinking-water class), starts 29 m away at the Dyke Creek mouth. **Item 5, C(T)** (Kayden, Nov 24): the geometry puts the site on item 5; a Steward can change it if the sampling spot proves to be above the Dyke Creek mouth.
  - `48100` (04-SPMI-3.3, Spring Mills Creek): DEC's layer says item 821-481 with no class, and **Part 821 has no item 481** (480, then 482). **Left unclassified** (Kayden, Nov 24): no comparison, and it is listed among the unclassified sites until a Steward finds the citation. Its tributaries (item 482, C) are not used as a stand-in, because their citation does not cover this stream.
  - `48086` (Genesee, 04-UGNS-115.7) is 93 m from item 4 (C): a wide river; no other segment nearby.

## 2. R3 design: `core/importers/wqp_loader.py` + `import_wqp`

### Mapping (D69)
Matched on (characteristic, fraction, unit as written) and, for USGS, the parameter code. A missing fraction matches any. Priority 1 wins within a visit; 2 is the fallback.

| Our code | Accepted (priority) | Left out, counted |
|---|---|---|
| `ph` | pH, unit "None" (DEC, CMC, CENAB) · USGS 00400 field (1), 00403 lab (2) | |
| `dissolved_oxygen` | "Dissolved oxygen (DO)" mg/L · USGS "Oxygen" 00300 (1), 62971 (2) | DO saturation % (DEC), 00301 % |
| `water_temperature` | "Temperature" (DEC), "Temperature, water", deg C (USGS 00010) | "Temperature, air" 00020 |
| `specific_conductance` | uS/cm; USGS uS/cm @25C 00095 (1), 90095 (2) | |
| `chloride` | DEC Total ug/L ÷ 1000 · USGS Dissolved mg/l 00940 | |
| `nitrate_n` | DEC Total ug/L ÷ 1000 (as N, umbrella plan) · USGS 00618 mg/l as N | USGS 71851 as NO3 (same sample) · CENAB (basis unknown) |
| `nitrate_nitrite_n` | DEC "Nitrate + Nitrite" ug/L ÷ 1000 · USGS 00631 mg/l as N | |
| `total_dissolved_solids` | mg/L (DEC, CMC) · USGS 70300 measured (1), 70301 calculated (2) | 70303 tons/ac ft |
| `iron` | DEC Total ug/L · USGS Recoverable 01045 | USGS Dissolved 01046 (a different measure) |
| `turbidity` | NTU, lab `Sample-Routine` (1), field `Field Msr/Obs` (2) | |
| `alkalinity` | DEC Total ug/L ÷ 1000 (as CaCO3) · USGS Total 90410 | USGS Dissolved 29801 · CENAB "Alkalinity, carbonate" |
| `phosphorus` | DEC Total mg/L (as P) | |
| `arsenic` | Total ug/L (DEC); USGS 01002 | |

- The table lives in the loader as data: one tuple per rule, so a new spelling is one line and a test.
- **Conversion:** `Decimal` × `Decimal('0.001')`, exact. Then the parameter's plausible range is checked in Python, so the database trigger never aborts a run.
- **One reading per (site, parameter, instant):** the best-priority rule wins; on a tie, `Sample-Routine` beats `Field Msr/Obs`. Two results that still tie are reported and neither is loaded (never guessed).

### Values, status, flags (D70, D71)
- **Non-detect** (`Not Detected`, value empty): store the detection or quantitation limit, converted like the value, with flag `<` (W-1).
  - Skip and report if there is no limit (0 such rows among the 13 today).
  - `Systematic Contamination`, `Detected Not Quantified` and any other detection condition: rejected and reported.
- **Status:** `Accepted`, `Final` or `Validated` → `validated`; `Preliminary` → `provisional`.
  - Anything else (e.g. `Rejected`) is not loaded and is reported.
  - The provider's acceptance is a published review, as D55. The 0014 policies already allow this.
- **Flags:** `e` for `J`, `J+` or value type `Estimated`; `<` for non-detects. `CON` adds nothing.
  - Unknown codes (and `ISAC`): the value is loaded without a flag, plus one `Warning:` line naming the codes (as D57).
  - No new qualifier rows are needed (`<` and `e` exist since 0013).
- **Record id:** `<ActivityIdentifier>:<our code>`, e.g. `nwisny.01.01603683:ph`. Unique because one reading per parameter per visit is kept; at most 50 + 25 characters.
- `observed_at` = the activity start instant from the client (aware; no time → local midnight).

### Sites (D72, D73)
- `source_site_id` = `MonitoringLocationIdentifier`, upsert on `(data_source, source_site_id)`.
- **Site type:** `Well` → `groundwater_well`, every other type → `water_quality_site`.
- **Name:** the station name, as published.
- **Placement:** a site must lie inside one of the county's towns (D60), checked in Python against prepared town outlines; otherwise skipped and reported.
- **Only sites with at least one loadable result are created** (the NALMS lakes are not).
- **Water class (W-2, revised by Kayden Nov 24):** a reviewed table `core/importers/water_classes.py` (`source_site_id → (class code, citation)`, section 6), plus one rule: every `groundwater_well` from WQP is `GA`, citation "6 NYCRR 701.15".
  - The importer sets the class **only when the site has none** (new site, or one a Steward has not classified). It never changes a class that is already set, so a Steward's correction (US-16) survives every re-run.
  - Sites not in the table keep no class and are listed in the run's notes.
  - Why not a migration: migrations run before the importer creates the sites, so on a fresh database (and in `envdb_test`) there would be nothing to classify.
- **USGS ids:** none of the 12 USGS wells is one of the 4 sites `import_usgs` loaded. If one ever is, the loader reports it rather than creating a second site at the same well (follow-up decision then).

### Re-runs and window
- **Window:** every run fetches everything since 2016-01-01 (D18). It is one request each for stations and results, about 2.7 MB, so there's no incremental window to get wrong. `--start` exists for tests and dry runs only.
- **Counting:** as the USGS loader.
  - New → added.
  - Owned by the importer and changed (value, status or flags) → updated. Flags are added or removed as the source changes (0014 DELETE grant).
  - Reviewed by a person (`reviewed_by` set) → skipped (D54).
  - Unusable → rejected.
- **Results that disappear from WQP** are kept and reported, never deleted (session 3).
- **The run record** follows D61: committed first, data in one transaction, checksum over both downloads (the client already computes it).

### Command
`manage.py import_wqp <county FIPS> [--start YYYY-MM-DD] [--dry-run] [--database import]`, built like `import_dec_wells`. Its report prints:
- the counts per parameter;
- the left-out measures and the rejected values, with their reasons;
- the sites added and the sites left unclassified.

## 3. R4 design: classes and standards seed (migration 0022)

### Classes (`core_waterclass`): the 9 in the county layer plus GA
| Code | Description | Citation |
|---|---|---|
| AA(T) | Class AA fresh surface water, trout waters | 6 NYCRR 701.5; 701.25(a) |
| A | Class A fresh surface water: drinking water source, recreation, fishing | 6 NYCRR 701.6 |
| A(T) | Class A, trout waters | 6 NYCRR 701.6; 701.25(a) |
| B | Class B: primary and secondary contact recreation, fishing | 6 NYCRR 701.7 |
| B(T) | Class B, trout waters | 6 NYCRR 701.7; 701.25(a) |
| C | Class C: fishing; fish, shellfish and wildlife propagation | 6 NYCRR 701.8 |
| C(T) | Class C, trout waters | 6 NYCRR 701.8; 701.25(a) |
| C(TS) | Class C, trout spawning waters | 6 NYCRR 701.8; 701.25(b) |
| D | Class D: fishing; not suitable for propagation | 6 NYCRR 701.9 |
| GA | Fresh groundwater: source of potable water | 6 NYCRR 701.15 |

(701.5 for AA is to be read in the step itself; only AA(T) appears, on no sampled stream.)

### Standards (`core_standard`), 73 rows, all class-specific (D74)
`compare_statistic = 'value'` and `averaging_period = 'single_sample'` unless marked "daily".

| Parameter | Classes | Rows | Citation |
|---|---|---|---|
| pH | AA(T), A, A(T), B, B(T), C, C(T), C(TS), GA | min 6.5, max 8.5 | 703.3 |
| pH | D | min 6.0, max 9.5 | 703.3 |
| DO | A, B, C | daily min 5.0; min 4.0 | 703.3 |
| DO | AA(T), A(T), B(T), C(T) | daily min 6.0; min 5.0 | 703.3 |
| DO | C(TS) | min 7.0; daily min 6.0 | 703.3; 701.25(b) |
| DO | D | min 3.0 | 703.3 |
| TDS | all but D | max 500 mg/L | 703.3 |
| Turbidity | GA | max 5 NTU | 703.3 |
| Chloride | AA(T), A, A(T), GA | max 250 mg/L | 703.5 Table 1 |
| Nitrate as N | AA(T), A, A(T), GA | max 10 mg/L as N | 703.5 Table 1 |
| Nitrate + nitrite as N | AA(T), A, A(T), GA | max 10 mg/L as N | 703.5 Table 1 |
| Iron | AA(T), A, A(T), GA | max 300 µg/L | 703.5 Table 1 |
| Arsenic | AA(T), A, A(T) | max 50 µg/L (H(WS), most stringent) | 703.5 Table 1 |
| Arsenic | B, B(T), C, C(T), C(TS) | max 150 µg/L (A(C), dissolved form) | 703.5 Table 1 |
| Arsenic | D | max 340 µg/L (A(A), dissolved form) | 703.5 Table 1 |
| Arsenic | GA | max 25 µg/L | 703.5 Table 1 |

- `effective_from = 2008-06-12`, `effective_to` empty. Limits are in the parameter's canonical unit (mg/L values converted from 703.5's µg/L).
- **Built from a compact spec** in the migration (parameter, base classes, limits), expanded to the class codes. Rows are made with `get_or_create`, the migration is reversible, and it uses `SET LOCAL ROLE NONE` like 0020.
- **Class-specific rows only** (no "all classes" rows): an unclassified site gets no comparison, which is the honest answer. Whenever an Admin adds a class later, its standards must be added too (US-20; noted in the admin help).
- **Screening choices (D75), stated on the Methods page:**
  - Grab samples are compared one by one with "at any time" limits. The "daily average" DO limits use the mean of that day's samples, which is the single sample on a sampling day.
  - Total arsenic is compared with B, C and D standards written for the dissolved form. Total is never less than dissolved, so this can only over-flag; Allegany's maximum is 4.1 µg/L against 150.
  - GA's "Iron and Manganese" 500 µg/L sum standard is not compared (manganese is not loaded).

## 4. Censored values in the analysis layer (migration 0023, D76)
A value with flag `<` means "below this number"; `>` means "above it" (USGS `GREATERTHAN`).

| Value | Max limit L | Min limit L |
|---|---|---|
| `< v` | v ≤ L: **meets** · v > L: **not determinable** | v ≤ L: **exceeds** (certainly below the minimum) · v > L: not determinable |
| `> v` | v ≥ L: **exceeds** · v < L: not determinable | v ≥ L: **meets** · v < L: not determinable |
| plain | as today | as today |

- This keeps W-1 ("a non-detect never counts as exceeding a maximum") and is exact in every case.
- The `<`-with-a-minimum case counts as an exceedance only when certain, that is when the detection limit is at or below the minimum (Kayden, Nov 24). W-1 was about maximum limits; read literally, it would hide a reading certainly below a minimum such as dissolved oxygen. The case cannot occur in today's data: DO non-detects are only at GA wells, which have no DO standard.
- A daily or annual mean that includes censored readings is treated as `<` if all of them are `<`, as `>` if all are `>`, and as not determinable if they're mixed.

**SQL changes (built Nov 24, 2026).** The three views are changed with `CREATE OR REPLACE`, new columns last, so grants and dependants stay. The reverse drops the three views and recreates the 0011 definitions verbatim; checked identical to the earlier state (definitions, options, owners, grants).
- New view `analysis.censored_observation` (`observation_id`, `censored`): one row per reading flagged `<`, `>` or both (`<>`, never decidable). It is read under the caller's row-level security, which shows flags with their reading, so every role gets the same verdict.
- `analysis.obs_vs_standard`: adds `censored` and `verdict` (`exceeds`, `meets` or `not_determinable`). `exceeds` is true only when the verdict is `exceeds`, so A-02 totals and `exceedance` keep their meaning. `difference` and `ratio` are empty for censored rows: a distance from a bound is not a distance from the value.
- `analysis.exceedance`: adds `censored`, so A-02 can show "> 7,560".
- `analysis.town_latest_status`: adds `censored`. `condition` gains `not_determinable`; a certain exceedance of any applicable standard still wins.
- **Changed from the first version of this plan:** `analysis.usable_observation` is untouched. It feeds the summaries, trends and flow views, which would all have had to be dropped and recreated to reverse a new column.
- `web/queries.py` and `web/display.py`:
  - show `< 1` and `> 7,560` with the sign;
  - new neutral badge "Can't compare", whose caption gives the reason ("Not detected; the detection limit is above the standard").
- **Timing** (`db/tests/analysis-timing.sql`, Mac, Nov 24):
  - The 2-town exceedance list goes from 62 to 76 ms; every other analysis is unchanged within noise. NFR P1 is < 3 s.
  - Two slower designs were measured and dropped: a per-reading function (456 ms) and an inlined `EXISTS` version (over 1 s). Flagged readings are few, so one joined view is cheap.
- **Out of scope:** `monthly_summary`, `annual_summary` and `trend` still average a `<` value as its limit. Listed on Methods; follow-up: count censored readings in summaries.

## 5. Decisions (D69–D77; add to `allegany-env-ui/docs/project-record.md` when built)
| # | Decision |
|---|---|
| D69 | WQP mapping by (characteristic, fraction, unit) and USGS parameter code (section 2). One reading per site, parameter and instant: the preferred method, else the fallback (Kayden, Nov 24); lab turbidity over field. Every left-out measure is counted and reported. |
| D70 | Non-detects are stored as their detection or quantitation limit with `<` (W-1); the unit comes from the limit when the result has none. No limit, systematic contamination, or any other detection condition: not loaded, reported. |
| D71 | WQP Accepted/Final/Validated → validated, Preliminary → provisional (as D55). `J`, `J+` and Estimated → `e`; `CON` adds nothing; other codes are loaded without a flag and warned about (as D57). |
| D72 | WQP `Well` stations → `groundwater_well`, others → `water_quality_site` (Kayden, Nov 24). Only stations with a loadable result become sites. `source_site_id` widened to 120 characters (0021). |
| D73 | Site water classes (W-2, revised): a reviewed table in `core/importers/water_classes.py`, built from DEC's Water Quality Classifications layer and checked item by item against Parts 801.4, 802.4, 811.6 and 821.6. WQP wells are GA (701.15). The importer sets a class only on a site without one, never overwriting a Steward's. `24832` is item 5, C(T); `48100` (DEC item 821-481, not in the regulation) stays unclassified (Kayden, Nov 24). |
| D74 | Standards seed: the 10 classes in use and 73 class-specific rows from 703.3 and 703.5 Table 1. The most stringent type applies (703.5(b)); trout-spawning waters also get trout standards (701.25(b)). `effective_from` 2008-06-12, the latest amendment affecting fresh waters. |
| D75 | Screening choices: grab samples against "at any time" limits; daily-average DO against the day's mean; total arsenic against dissolved-form limits (conservative); GA iron + manganese not compared. |
| D76 | Censored comparisons (section 4): verdict exceeds / meets / not determinable; a `<` value never exceeds a maximum, and exceeds a minimum only when its limit is at or below it (Kayden, Nov 24). |
| D77 | No comparison for water temperature, specific conductance, alkalinity, and phosphorus (DEC guidance values only, Kayden Nov 24), nor for surface-water turbidity (narrative standard). These show "No standard". |

## 6. Site water class table (`core/importers/water_classes.py`)
Generated Nov 24, 2026 from DEC's layer (nearest classified segment), every row checked against the regulation's table text. NALMS lakes are omitted (no site is created). The 12 USGS wells get GA by rule.

| WQP site | Name | Class | Citation | Distance to segment |
|---|---|---|---|---|
| `21NYDECA_WQX-24230` | 02-GRIF-1.4 | C | 6 NYCRR 801.4 Table I, item 58 | 15 m |
| `21NYDECA_WQX-24239` | 02-HOYE_T9-0.3 | C(T) | 6 NYCRR 802.4 Table I, item 12 | 0 m |
| `21NYDECA_WQX-24255` | 02-LGEN-3.6 | C(T) | 6 NYCRR 802.4 Table I, item 20 | 9 m |
| `21NYDECA_WQX-24257` | 02-LGEN-6.2 | C(T) | 6 NYCRR 802.4 Table I, item 20 | 2 m |
| `21NYDECA_WQX-24258` | 02-LGEN-7.0 | C(T) | 6 NYCRR 802.4 Table I, item 21 | 8 m |
| `21NYDECA_WQX-24286` | 02-RAWS-0.8 | C | 6 NYCRR 801.4 Table I, item 54 | 20 m |
| `21NYDECA_WQX-24594` | 04-ANGL-1.1 | C | 6 NYCRR 821.6 Table I, item 412 | 0 m |
| `21NYDECA_WQX-24597` | 04-ANGL-12.9 | C | 6 NYCRR 821.6 Table I, item 412 | 24 m |
| `21NYDECA_WQX-24648` | 04-CNEA-0.1 | C | 6 NYCRR 821.6 Table I, item 387 | 1 m |
| `21NYDECA_WQX-24651` | 04-CNEA-6.5 | C | 6 NYCRR 821.6 Table I, item 388 | 7 m |
| `21NYDECA_WQX-24680` | 04-FORD-0.2 | C | 6 NYCRR 821.6 Table I, item 465 | 6 m |
| `21NYDECA_WQX-24726` | 04-KNIT-0.3 | C | 6 NYCRR 821.6 Table I, item 429 | 14 m |
| `21NYDECA_WQX-24783` | 04-PLBO-3.3 | C | 6 NYCRR 821.6 Table I, item 424 | 11 m |
| `21NYDECA_WQX-24794` | 04-RAGA_T40-0.2 | C(T) | 6 NYCRR 821.6 Table I, item 296 | 3 m |
| `21NYDECA_WQX-24799` | 04-RSHC-2.5 | C(TS) | 6 NYCRR 821.6 Table I, item 393 | 6 m |
| `21NYDECA_WQX-24807` | 04-SLAD-1.2 | C(T) | 6 NYCRR 821.6 Table I, item 292 | 16 m |
| `21NYDECA_WQX-24830` | 04-UGNS-132.0 | C(T) | 6 NYCRR 821.6 Table I, item 5 | 4 m |
| `21NYDECA_WQX-24832` | 04-UGNS-137.8 | C(T) | 6 NYCRR 821.6 Table I, item 5 (item 6, A(T), starts 29 m away; item 5 confirmed Nov 24) | 0 m |
| `21NYDECA_WQX-24834` | 04-UGNS-146.5 | C(T) | 6 NYCRR 821.6 Table I, item 7 | 8 m |
| `21NYDECA_WQX-24841` | 04-VANM-8.2 | C(TS) | 6 NYCRR 821.6 Table I, item 429.1 | 34 m |
| `21NYDECA_WQX-24865` | 04-WHIC-0.1 | C | 6 NYCRR 821.6 Table I, item 411 | 8 m |
| `21NYDECA_WQX-24915` | 05-CDEA-11.5 | C | 6 NYCRR 811.6 Table I, item 102 | 4 m |
| `21NYDECA_WQX-24916` | 05-CDEA-6.3 | C | 6 NYCRR 811.6 Table I, item 100 | 9 m |
| `21NYDECA_WQX-25041` | 05-STEO-55.4 | C | 6 NYCRR 811.6 Table I, item 137 | 9 m |
| `21NYDECA_WQX-48086` | 04-UGNS-115.7 | C | 6 NYCRR 821.6 Table I, item 4 | 93 m |
| `21NYDECA_WQX-48099` | 04-HOUG-1.3 | C | 6 NYCRR 821.6 Table I, item 384 | 4 m |
| `21NYDECA_WQX-48100` | 04-SPMI-3.3 | — (none) | DEC layer item 821-481 is not in 821.6 | 3 m |
| `21NYDECA_WQX-48101` | 04-RAGA-27.7 | C(T) | 6 NYCRR 821.6 Table I, item 205.2 | 4 m |
| `CENAB-1ALM3` | 1ALM3 | C | 6 NYCRR 811.6 Table I, item 100 | 43 m |
| `CENAB-ALM3` | ALM3 | C | 6 NYCRR 811.6 Table I, item 100 | 43 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.CSI.Canacadea Creek at Alfred Station Fire` | Canacadea Creek at Alfred Station Fire | C | 6 NYCRR 811.6 Table I, item 102 | 10 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.CSI.Karr Valley Creek at Marvin Ln` | Karr Valley Creek at Marvin Ln | C | 6 NYCRR 811.6 Table I, item 103 | 2 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.CSI.McHenry Valley Creek` | McHenry Valley Creek | C | 6 NYCRR 811.6 Table I, item 103 | 1 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.NYWS.CANCRE6.25` | CANCRE 6.25 | C | 6 NYCRR 811.6 Table I, item 100 | 5 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.NYWS.CANRIV55.88` | CANRIV 55.88 | C | 6 NYCRR 811.6 Table I, item 72 | 9 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.NYWS.KARVALCRE5.40` | KARVALCRE 5.40 | C | 6 NYCRR 811.6 Table I, item 103 | 0 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.NYWS.KARVALCRE8.92` | KARVALCRE 8.92 | C | 6 NYCRR 811.6 Table I, item 103 | 0 m |
| `CHESAPEAKEMONITORINGCOOP-CMC.NYWS.UNTCANRIV0.15` | UNTCANRIV 0.15 | C | 6 NYCRR 811.6 Table I, item 137 | 16 m |

Only 37 of 38 sites have a class, and all 37 are C, C(T) or C(TS). So the drinking-water standards (chloride, nitrate, iron, arsenic 50) apply today only at the 12 GA wells.

## 7. Build steps (one piece at a time; each explained, reviewed by Kayden, then tested)
| Step | Piece | Files | Tests |
|---|---|---|---|
| 0 | Branch `feature/water-quality` from `feature/dec-wells`; commit this plan | this file, pointer in the umbrella plan | — |
| 1 | Migration `0021_site_source_id_length` (60 → 120) | `core/models.py`, `core/migrations/0021_…py` | migrate + reverse in `envdb_test`; a 71-character id saves |
| 2 | Migration `0022_seed_water_classes_standards` (section 3; values typed from the regulation text in this step, each with its citation) | `core/migrations/0022_…py` | extend `core/tests/test_seed_reference_data.py`: 10 classes, 73 standards, citations non-empty, no overlap, every limit in its parameter's plausible range, reverse removes exactly these rows |
| 3 | Migration `0023_censored_comparisons` (section 4) | `core/sql/0023_*.sql` + reverse, `core/migrations/0023_…py` | `tests/analysis/test_standards.py`: each cell of the section 4 table, censored daily mean, `exceedance` excludes not determinable, A-02 hand SQL still matches; `test_catalog.py` still passes (security_invoker); reverse restores 0011/0018 exactly |
| 4 | Pages show `<`/`>` and "Can't compare" | `web/queries.py`, `web/display.py` | `tests/pages/test_display.py`, `test_town.py` |
| 5 | Mapping table + site class table | `core/importers/wqp_loader.py` (mapping data), `core/importers/water_classes.py` | one test per mapping rule and per left-out rule, on rows from the saved fixture; table rows are valid class codes with citations |
| 6 | Loader (section 2) | `core/importers/wqp_loader.py` | `core/tests/test_import_wqp.py` as `envdb_import` in fake county 99001, listed below |
| 7 | Command `import_wqp` | `core/management/commands/import_wqp.py` | bad FIPS, unknown county, dry run writes nothing, exit code 1 on failure |
| 8 | Deliberate breaks: switch off the review rule, the censoring rule, the fallback priority, the class "only if empty" rule; each must fail a test | — | — |
| 9 | Real runs: **Kayden** (section 8) | — | spot-check SQL |
| 10 | Docs: Methods page table and screening notes; `docs/analysis.md` (verdict, censored); `docs/security.md` (nothing new expected: import already has these rights); README data sources and command; D69–D77 in the project record; `docs/session-6-progress.md` | docs, `templates/pages/methods.html` | `tests/pages/test_methods.py` |

**Loader tests (step 6), fixtures in the saved CSV, extended by hand where the real data has no example:**
- **First load:** sites and observations; DEC µg/L converted; a non-detect stored as its limit with `<`; `J` → `e`; times as written.
- **Classes:** a class is set from the table on a new site; a well becomes GA; a site already classified by a "Steward" is left alone; a site not in the table stays unclassified and is noted.
- **Re-runs:** a second run adds and updates nothing. A provider's revised value updates an importer-owned row. A Steward-reviewed row is skipped and counted (D54).
- **One reading per visit:** preferred over fallback; fallback used when the preferred method is missing; lab turbidity over field; an unbreakable tie is reported and neither is loaded.
- **Rejections and skips:** out of range, systematic contamination, a non-detect without a limit, an unknown status, a QC activity, a station outside every town, a station with no loadable result.
- **Failure:** a fault part-way through leaves no sites or observations, and the run is marked `failed` (D61).

## 8. Commands Kayden runs (after steps 1–8 are merged into the branch)
```bash
.venv/bin/python manage.py test tests core                      # envdb_test only
.venv/bin/python manage.py migrate --database=migrator          # 0021, 0022, 0023 into envdb
.venv/bin/python manage.py import_wqp 36003 --dry-run           # expect ~890 added at 50 sites (section 1)
.venv/bin/python manage.py import_wqp 36003                     # first load
.venv/bin/python manage.py import_wqp 36003                     # re-run: expect 0 added, 0 updated
docker compose exec -T db psql -U postgres -d envdb_test -q < db/tests/analysis-timing.sql | grep -E '^\[|^====|Execution Time'
```

## 9. Risks and limits
- **WQP's legacy service could stop.** USGS has already moved new data to WQX 3.0; the umbrella plan found the legacy service complete for Allegany today. The client refuses short downloads, so a broken service shows up as a failed run, not as missing data.
- **DEC's classification layer is a convenience copy.** The regulation is the authority, which is why every row cites the Part table item and was checked against its text. Re-check the table when DEC reclassifies a stream (rare) or new stations appear (they're listed as unclassified).
- **Screening, not compliance:** grab samples, total versus dissolved arsenic, and time-zone labels as written. All are stated on Methods, consistent with requirements section 1.
- **Hand-set statuses:** a status changed in SQL by the migrator or superuser looks importer-owned (same limit as the USGS importer).
- **Summaries average non-detects at their limit** (section 4, out of scope).
- **To read by hand before step 2:** 701.5 (AA) and the 703.5 Table 1 rows once more on the official site, typing each value into the migration with its citation.
