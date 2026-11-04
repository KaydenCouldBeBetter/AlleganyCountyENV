# Allegany Env UI: handoff package

High-fidelity UI mockups for the **Allegany County Environmental Data System** (CISY 8503, Kayden Streiff), exported from Claude Design on 2026-11-02. These are the visual reference for building the Django 6.1 templates. Every number, count, limit and date in them is **sample data**.

**Start here:** open `index.html` in a browser. It lists every screen by ID, links each desktop page and phone state (phone states open in a 390 px frame via `phone.html`), and shows the developer notes for each screen.

## What's in the folder

```
allegany-env-ui/
├── README.md                 ← this file
├── index.html                ← browse all screens + developer notes
├── phone.html                ← 390 px preview frame (used by index.html)
├── design-system/
│   ├── tokens.json           ← source of truth for every color, font, space, radius, shadow, size
│   ├── tokens.css            ← the same tokens as CSS custom properties (:root)
│   ├── components/bundle.css ← every UI class (ae-*), public pages and restyled Django admin
│   ├── components/<Name>/    ← README.md (usage, states, accessibility) + preview.html per component (21)
│   ├── README.md             ← brand rules and design decisions D44/D45
│   └── Contrast.md           ← 62 token pairs with measured contrast ratios (all pass WCAG 2.2 AA)
├── screens/
│   ├── public-account/       ← G-01…G-12 (shared + account), P-01…P-06 (public)   — 60 pages
│   ├── analyst/              ← A-01…A-10                                         — 34 pages
│   └── staff/                ← S-01…S-18 (restyled Django admin)                  — 57 pages
├── docs/
│   ├── screen-index.md       ← ID → route → Django template → roles → stories → mockup files; heuristics, walkthroughs
│   ├── annotations.md        ← per-screen developer notes (routes, states, DB refusal messages, gotchas)
│   ├── requirements.md       ← roles, user stories US-01…US-25, NFRs, permission matrix
│   ├── design.md             ← data model, analysis views, architecture, security design
│   ├── project-record.md     ← status and decisions D1–D46
│   ├── design-session-prompt.md ← the brief the mockups were made from (screen inventory, rules)
│   └── design-build-notes.md ← how the Claude Design canvases were built
└── source/canvas-files/      ← original Claude Design source (.dc.html + canvas.json); reference only
```

Screen file names are `<ID>-<variant>.html`: `-desktop` (1440 px design width, fluid), `-phone` (390 px), anything else is a listed state (e.g. `G02-locked.html`, `S02-empty.html`, `A03-invalid.html`). `docs/screen-index.md` maps each file to its route and template.

## How to build from it

1. **Static files.** Copy `design-system/tokens.css` and `design-system/components/bundle.css` into the Django static folder (e.g. `static/css/`). Load them in that order, after Public Sans (Google Fonts link as in the mockups, or self-host weights 400/600/700/800).
2. **Public and Analyst pages.** In `base.html`, wrap the page in an element with `class="ae"` (the mockups use `<div class="ae">` directly inside `<body>`; putting it on `<body>` works too). The header, footer and skip link are in every screen; build them once as `includes/header.html` / `includes/footer.html` (G-01 shows every role variant: signed out, Analyst with alert bell, Steward/Admin with Staff link).
3. **Staff pages (Django admin).** The mockups keep Django admin's real DOM (`#header`, `#branding`, `#user-tools`, `.breadcrumbs`, `#nav-sidebar`, `#changelist`, `#result_list`, `#changelist-filter`, `.actions`, `.paginator`, `fieldset.module`, `.form-row`, `.submit-row`, `.messagelist`). The restyle is scoped under `.ae.ae-admin`, so add those two classes to the admin `<body>` (override `templates/admin/base.html`) and link both stylesheets in `{% block extrastyle %}` of `admin/base_site.html`. Django's own admin CSS still loads: where it wins, map Django's admin CSS variables (`--primary`, `--secondary`, `--header-bg`, `--link-fg`, `--body-bg`, `--hairline-color` …) to our tokens rather than adding new colors. Observations never get a Delete button (no delete permission; Reject is the way out).
4. **Responsive.** Desktop and phone mockups are the same template; bundle.css switches layout at `max-width: 900px`, `767px` and `480px` (touch targets grow to 44 px at 480). `.ae-hide-sm` hides an element on phones. Phone-only patterns: header Menu button, Spotlight as a full-screen sheet, filter sidebars collapsed behind a button.
5. **Map (Leaflet).** Mockups draw a static SVG stand-in. Build it with Leaflet + OpenStreetMap tiles, keep the frame/legend/zoom/attribution markup from `components/MapFrame`, and take marker colors from the `--marker-*` tokens and town outlines from `--map-boundary`. Every map has a Table view (Map/Table toggle) with the same data.
6. **Charts (Chart.js).** Mockups draw SVG stand-ins. Read colors from CSS custom properties at runtime (`getComputedStyle(document.documentElement).getPropertyValue('--chart-series-1')`), use `--chart-standard` for the dashed standard line and `--chart-band` for the p10–p90 band, and differ series by line style/markers as well as color. Every chart has a Table view (Chart/Table toggle). See `components/ChartFrame`.
7. **Spotlight search (D44).** The town/site picker everywhere. It's an ARIA combobox: `/` focuses it, ↑/↓ move, Enter opens, Esc closes; results grouped Towns / Monitoring sites; matched letters wrapped in `<span class="ae-match">`; the active option uses `aria-selected="true"` (accent tint + 3 px inset focus outline). Spec and markup: `design-system/components/Spotlight/`.
8. **Rich table (D45).** Town and site lists use `ae-table ae-table--rich` with a Spotlight filter field above. Spec: `components/DataTable/`.

## Rules to keep

- **Every color comes from a token.** No hex values in templates or page CSS; the theme may be swapped for Alfred State colors by editing tokens only.
- **WCAG 2.2 AA.** Status is never color alone (icon + text badges); visible focus on everything; skip link; labels on every field; error summary on long forms; tables for maps and charts; reflow at 320 px.
- **Disclaimer, exact text,** on town, analysis and exceedance screens, linking to Methods: “Indicative only: shows proximity and screening comparisons, not cause.”
- **Source line** on every screen that shows data; retrieval date on site pages.
- **Provisional toggle (D46):** “Include provisional data” starts Off on every visit and lives only in the URL (`?provisional=1`); never saved per user.
- The **“Sample data — not real measurements”** label is a mockup marker only; don't ship it.
- Links in the mockups are `#` placeholders; real routes are in `docs/screen-index.md`.

## Suggested build order

`base.html` + header/footer (G-01) → P-01 home map → P-02 towns → P-03 town → P-04/P-05/P-06 sites → G-02…G-12 accounts, errors, methods, sources → A-01…A-10 → staff admin restyle S-01…S-18.

## Known gaps (not drawn)

- G-10 500 page at phone width (the 403/404 phone layouts apply).
- The confirmation message after rejecting observations (use the S-02 success message pattern with the reject wording).
- Two-factor recovery-code setup screen (if the chosen package, most likely django-otp, needs one).
- Open question: add request IDs to logging so the 500 page can show a reference code.
