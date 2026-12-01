# Session 11: A-05 Compare towns (`feature/compare-towns`)

**Screen:** A-05 `/analyze/compare/` · **Roles:** Analyst and above · **Story:** US-06 · **Spec:** `docs/session-10-analyst-plan.md`, section 1 and steps 1–2, with Kayden's answers at its top.

## What it does
2 to 5 towns side by side on one measure (oil and gas wells, spills, cleanup sites, monitoring sites, or exceedances), as a bar chart and a table, raw or per km² of land, with a County row. CSV export through A-07 (tool `compare`). No migration. **Save comparison** and the hub's "N saved comparisons" come with A-06.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D127 | Towns are compared in the order picked, kept in the URL. The picker moves each pick to the end of its list; without JavaScript, new ticks follow the list's order |
| D128 | The period is From and To dates, as on A-02, and applies to exceedances. For other measures the fields are hidden and ignored, and the table's Exceedances column covers 2016 to today |
| D129 | The basis (raw or per km²) chooses what the chart shows; the table always gives both. A value above zero that would round to 0.00 shows as "<0.01" |
| D130 | The export has a row per town and one for the county. Its figures are totals, so provenance is every source that contributes, with the date each was last retrieved |

## Differences from the mockup
- No "Recently viewed" towns in the too-few state: nothing records what was viewed.
- The basis is a pair of radio buttons in the form, not buttons on the chart, so it works without JavaScript and stays in the URL.

## Files
`web/analyze.py`, `web/analyze_views.py`, `web/urls.py`, `templates/analyze/compare.html`, the hub, `templates/includes/spotlight_pick.html` and `static/js/spotlight-pick.js` (ordered picking), `static/js/analyze-compare-chart.js`, `static/css/site.css`, `tests/pages/test_analyze_compare.py`.

## Checked (Dec 1)
- All 1,104 tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught: who may open it, the picked order (view and picker), the 2-town minimum, dates for other measures, the period reaching the counts, the provisional switch, the Census attribution, the chart's basis, and the County row counting only picked towns (two breaks first survived because every test picked all towns; a test was added).
- Real data, read only, as Public: 0.11 s for five towns; County 2,690 wells and 18 exceedances.
- Headless Chrome at 1440 and 390 px, with and without JavaScript, on pages rendered by a rolled-back test: no sideways page scroll or script errors; picking keeps the order; the period shows only for exceedances; Chart/Table switches. Fixed from this: date fields cut off at 1440 px, and half steps on a count axis.
- Not checked: the export dialog and download in a browser (tests post it); the chart with real county data; Firefox, Edge, Safari; a screen reader.
