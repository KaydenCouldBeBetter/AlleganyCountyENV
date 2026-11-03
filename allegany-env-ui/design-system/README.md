Civic and trustworthy. This system dresses the Allegany County Environmental Data System: a public map of towns, monitoring sites and pressures; analysis tools for signed-in Analysts; and the restyled Django admin site for Stewards and Admins. Data comes first. Nothing on a page is decorative unless it carries information.

## How to use this system

- **It is CSS, not a component library.** The front end is Django server-rendered templates. Load `tokens.css` (generated from `tokens.json`) and then `components/bundle.css` in `base.html` and in `admin/base_site.html`. Every component is a set of `ae-` classes on plain HTML; each component card shows the exact markup. There is no JavaScript bundle.
- **On a Design canvas**, link `tokens.css` first, then `components/bundle.css`, after the `support.js` line, and wrap each artboard's root in `class="ae"` (public and analyst screens) or `class="ae-admin"` (staff screens). Load Public Sans from Google Fonts (`family=Public+Sans:wght@400;600;700`).
- **Every color is a token.** Never write a hex value in a template or stylesheet. To switch to Alfred State colors, change `brand`, `brand-strong`, `on-brand`, `on-brand-muted`, `accent`, `accent-hover`, `accent-tint` and `focus-on-brand` in `tokens.json`; no layout changes.

## Design decisions

- **D44 · Spotlight search is the one picker for towns and sites.** Chosen from four options on 2026-11-02. Use the Spotlight component wherever someone finds or picks a town or site: home page, Towns page filter, Analyst tool pickers, watchlist, staff locality pickers (staff pages use the same field in the admin chrome). The active result is highlighted with `accent-tint` plus a 3 px inset `focus` outline.
- **D45 · Town and site lists use the rich table**, styled to match Spotlight rows (DataTable, rich variant), with a Spotlight filter field above them.

## Content fundamentals

- **Plain language on public pages.** Say "stream flow", "oil and gas wells", "cleanup sites", "meets the standard". Technical terms (comparator, averaging period, qualifier, FIPS) are fine on staff pages.
- **Always show units**, right after the number, with a thin space in tables: `7.4 mg/L`, `1.84 per km²`, `412 ft³/s`. Never a bare number.
- **Cite regulations by name**: "6 NYCRR Part 703 (Class C stream)", "NAAQS, 40 CFR Part 50". Every standard shown on a page carries its citation.
- **Never claim cause.** Every town, analysis and exceedance page carries the disclaimer, worded exactly: "Indicative only: shows proximity and screening comparisons, not cause." It links to Methods. Exceedances are "screening comparisons", never "violations".
- **Real place names**: Town of Alfred, Town of Wellsville, Town of Scio, Town of Almond; USGS 04221000 Genesee River at Wellsville; USGS 0422151208 Genesee River below Vandermark Creek at Scio; USGS groundwater well Ag-261 at Alfred.
- **Dates**: `2026-10-27` in tables and source lines; "Oct 27, 2026" in prose. Times in America/New_York, labelled "ET".
- **Voice**: second person ("your watchlist"), active, short. Buttons say exactly what happens ("Export CSV", "Reject 3 observations"). Errors name the cause and the fix, without apology: "This site is in the Town of Almond, which isn't one of your assigned towns. Ask an Admin to assign it, or choose a location in your towns."
- **Sentence case** for every heading, button and label. No emoji, ever.
- **Mockups only**: every number in a mockup is sample data; label each canvas "Sample data — not real measurements" with `ae-sample-label`.

## Visual foundations

- **Grounds.** Pages sit on `surface` (white). Recessed areas use `surface-alt`: table headers, filter bars, the footer, admin breadcrumbs and sidebars. `surface-tint` marks the current item in a list. No cream or off-white page grounds, no gradients, no glass or blur.
- **One brand color.** `brand` (hemlock green) appears in exactly three places: the site header, the admin header, and pressed or current states (segmented toggle, current page). Do not use it for body links or decoration.
- **One accent.** `accent` is for links and actions: links, primary buttons, checked controls, the selected tab underline and the focus ring. `accent-tint` grounds info banners and selected rows.
- **Status colors carry meaning, never alone.** Each status pairs a color with an icon and a word (see StatusBadge). `success` = Validated / Meets standard; `warning` = Provisional (always with a dashed border); `danger` = Exceeds standard (solid fill) and errors; `ink-muted` on `surface-alt` = Rejected and No standard.
- **Type.** One family: Public Sans (`--font-sans`). Use the type styles by role: `page-title` once per page, `section-title` for h2, `subsection-title` for h3 and dialog titles, `body` for running text, `body-sm` for tables and admin, `label` for form labels and table headers, `caption` for help, chart captions and attribution, `stat` for key figures. Numbers that line up use tabular figures (`ae-num` right-aligns them in tables, `ae-tnum` elsewhere). `code` (monospace) only for real identifiers inside tables and detail lists: FIPS codes, USGS site numbers, checksums. No italic accent words in headlines, no second display face.
- **Spacing.** Lay sibling groups out with flex or grid `gap` on the `space-*` steps: `space-2` label-to-input, `space-4` between fields, `space-5` panel padding, `space-6` between page sections. Page gutter: `space-6` at 1440 px, `space-4` at 390 px.
- **Radii.** `radius-sm` badges, chips, checkboxes; `radius-md` buttons and inputs; `radius-lg` panels, tables, map and chart frames, dialogs. Buttons are never pill-shaped. Cards never nest inside cards.
- **Borders and shadows.** `border` for decorative dividers and panel outlines; `border-strong` for anything a person operates (inputs, checkboxes, chips, segmented toggles). `shadow-1` only for floating things (dropdowns, map legend, map popups); `shadow-2` only for dialogs.
- **Focus.** Every interactive element shows a 3 px solid `focus` outline at a 2 px offset (`focus-width`, `focus-offset`). Inside the brand-colored headers the ring switches to `focus-on-brand`. Segmented toggles draw the ring inset so it is never clipped. Sticky elements leave room so a focused item is never hidden (`scroll-padding-top` equal to the sticky header height).
- **Targets.** Controls are `control-h` (40 px) tall on desktop and `control-h-touch` (44 px) at phone width; nothing interactive is smaller than 24 × 24 px.
- **Layout.** Public pages use a 1200 px content column (`content-max`) under a full-width header. The home map page uses the full 1440 px width: a 360 px side panel and the map. Staff pages keep Django admin's structure: header, breadcrumbs, a `admin-sidebar` (248 px) navigation sidebar, content, and a `admin-filter` (240 px) filter sidebar on change lists. Wide tables scroll inside `ae-table-wrap` with the first column sticky; the page body never scrolls sideways (reflow at 320 px).
- **Maps** (Leaflet in the build): OpenStreetMap tiles, town outlines in `map-boundary` (dashed), the selected town outlined 3 px in `accent`. Markers differ by shape and color: water-quality site = circle (`marker-monitor`), stream gage = triangle (`marker-gage`), groundwater well = hollow circle with a dot (`marker-groundwater`), oil and gas well = diamond (`marker-well`), spill = inverted triangle (`marker-spill`), cleanup site = square (`marker-remediation`). Every map has zoom buttons, a legend, the "© OpenStreetMap contributors" attribution, and a Map/Table toggle to an equivalent table.
- **Charts** (Chart.js in the build): series differ by line style and point shape, not only color (`chart-series-1` solid with circles, `chart-series-2` dashed with squares, `chart-series-3` dotted with triangles). The standard is a dashed `chart-standard` line labelled at its end with the value and citation. Normal flow is a `chart-band` fill between dotted `chart-band-edge` lines labelled "p10" and "p90". Provisional points are hollow, ringed in `warning-mark`. Every chart has axis titles with units, a legend, a source caption, and a Chart/Table toggle.
- **Motion.** None beyond instant state changes. Respect `prefers-reduced-motion`.

## Iconography

- Stroke icons on a 24 px grid, 1.75 px stroke, round caps and joins, drawn inline as SVG with `class="ae-icon"` so they take the text color. In the build, use Lucide (ISC license) icons of the same names: `circle-check` (Validated, Meets), `clock` (Provisional), `circle-x` (Rejected), `triangle-alert` (Exceeds, warnings), `circle-minus` (No standard), `info`, `bell`, `search`, `map`, `table`, `chart-line`, `download`, `rss`, `menu`, `x`, `chevron-down`, `arrow-up-down`, `shield` (Staff), `eye` (watch), `map-pin`.
- Icons never stand alone for status: always beside the word. Icon-only buttons (zoom, close, bell, remove chip) carry an `aria-label`.
- No logo exists yet: the header sets the site name in Public Sans 700 ("Allegany Env Data") over "Allegany County, NY" in `on-brand-muted`. No emoji, illustrations or stock photos.

## Accessibility

WCAG 2.2 AA throughout. The "Contrast" section lists every token pair in use with its ratio; all pass. Forms have visible labels above inputs, instructions before the input, errors in text with the fix, and an error summary at the top of long forms. Sign-in and two-factor fields allow paste and password managers (`autocomplete="current-password"`, `autocomplete="one-time-code"`). Every map and chart has an equivalent table.
