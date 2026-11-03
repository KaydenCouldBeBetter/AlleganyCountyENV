<task>
Design the complete user interface for a web application before it is coded. Produce high-fidelity mockups in Claude Design of every screen that any of its four roles (Public, Analyst, Steward, Admin) can see, at desktop and phone widths, so a later coding session can build each screen directly from them.

The front end will be Django server-rendered templates (HTML and CSS, with light JavaScript: Leaflet for maps, Chart.js for charts). Stewards and Admins use Django's built-in admin site, restyled to match. Everything you draw must be buildable with those tools, because the mockups are the reference the coding session will copy.
</task>

<context>
Project: "Allegany County Environmental Data System", a database course project (CISY 8503 Applied Database Management, Alfred State College). It stores public environmental data for Allegany County, NY (FIPS 36003), analyzed by town. Impact is framed as pressures (oil and gas wells, spills, cleanup sites) versus measured conditions (stream flow and water quality first; air and climate later). Results are indicative screening comparisons, never claims that one thing caused another.

Read these documents in this project before designing. They are the source of truth; this prompt only summarizes them:
- claude/project-record.md: status and decisions D1–D43
- claude/requirements.md: roles, user stories US-01 to US-25 with acceptance criteria, non-functional requirements (including WCAG 2.2 AA), MoSCoW priorities, the role-permission matrix, use cases
- claude/design.md: data model, analysis views, architecture, security design, and the low-fidelity wireframes you are elevating

If anything in this prompt conflicts with those documents, follow the documents and tell me about the conflict.
</context>

<roles>
- **Public:** no account; sees validated data only.
- **Analyst:** self-registered. Adds provisional data (always flagged), the analysis tools, CSV export (logged), saved comparisons, and a watchlist with in-app alerts.
- **Steward:** staff, working in the restyled Django admin. Imports data, enters observations by hand, validates or rejects them (a reason is required to reject), corrects values (history is kept), and manages sites. All of this only in their assigned towns or county.
- **Admin:** everything a Steward can do, in every locality, plus users and roles, reference data, the audit log, the export log, and backups. Signs in with two-factor authentication.

Signed-in Analysts, Stewards and Admins also see every Public screen, with their extra controls added.
</roles>

<deliverables>
1. **A Design System artifact named "Allegany Env — Civic".** It holds the tokens: light-theme colors, typography, spacing, radius, elevation, and the focus ring. It also holds the components listed in <components>. Every color on every screen must come from these tokens, because the branding may later switch to Alfred State colors by swapping tokens only.
2. **Three Design artifacts built on that design system:**
   - "Allegany Env — Public & Account" (G- and P- screens)
   - "Allegany Env — Analyst" (A- screens)
   - "Allegany Env — Staff" (S- screens)

   Each screen appears as a desktop artboard (1440 px wide) and a phone artboard (390 px wide), side by side.
3. **A screen index** saved to this project as `claude/screen-index.md`. It maps each artboard to its route, Django template, roles and user stories, and includes the heuristic table described in <verification>. If you can't write project files, put the index at the end of your final message.
</deliverables>

<components>
Design these as reusable components in the design system:
- buttons (primary, secondary, danger, link) with every state: default, hover, focus, disabled
- form fields (text, select, date, number with unit suffix) with label, help text and error text
- checkbox, radio, toggle
- tabs, breadcrumbs, pagination
- alert and message banners (info, success, warning, error)
- status badges, each pairing an icon with text:
  - data status: Validated, Provisional, Rejected
  - against a standard: Meets standard, Exceeds standard, No standard
- data table (sortable header, numbers aligned right in tabular figures, row selection for bulk actions)
- filter bar and active-filter chips
- the Map/Table and Chart/Table view toggle
- map frame (zoom buttons, layer legend, attribution)
- chart frame (axes, units, legend, standard line, p10–p90 band)
- empty state, modal dialog
- site header for each role (signed out; Analyst with alert bell; Steward/Admin with a "Staff" link), site footer (data sources, attribution, Methods link), and the "skip to content" link
- the Django admin chrome (header, breadcrumbs, navigation sidebar, filter sidebar, actions bar, messages), restyled
</components>

<screen_inventory>
Every row is a required screen at both widths. "States" are extra artboards; draw them at desktop width, plus phone width wherever the layout changes. Routes and templates are proposals for the coding session; keep them unless you have a reason, and note any change.

**Shared and account (artifact: Public & Account)**

| ID | Screen | Route | Template | Roles | Stories | States |
|---|---|---|---|---|---|---|
| G-01 | Header and footer, all role variants | all pages | base.html | all | US-04, US-25 | — |
| G-02 | Sign in | /accounts/login/ | accounts/login.html | all | US-05, NFR-S4 | wrong password; locked out after 5 failed attempts |
| G-03 | Register | /accounts/register/ | accounts/register.html | Public | US-05 | field errors; password rules shown |
| G-04 | Check your email (verification sent) | /accounts/verify/sent/ | accounts/verify_sent.html | new user | US-05b | resend confirmation |
| G-05 | Email verified / link expired | /accounts/verify/&lt;token&gt;/ | accounts/verify_result.html | new user | US-05b | success; expired link |
| G-06 | Password reset: request, email sent, set new password, done | /accounts/password-reset/… | registration/password_reset_*.html | all | NFR-S1 | invalid or expired link |
| G-07 | Two-factor setup (QR code and manual key) and two-factor code at sign-in | /accounts/2fa/setup/, /accounts/2fa/verify/ | accounts/2fa_setup.html, accounts/2fa_verify.html | Admin | NFR-S10 | wrong code |
| G-08 | My account: profile, change password, role shown, links to saved items and watchlist | /account/ | accounts/profile.html | Analyst and above | US-05, US-12, US-25 | — |
| G-09 | Session expired notice (staff, 30-minute idle) | /accounts/login/?expired=1 | variant of login | Steward, Admin | NFR-S3 | — |
| G-10 | Error pages 403, 404, 500 | — | 403.html, 404.html, 500.html | all | heuristic 9 | — |
| G-11 | Methods and disclaimer | /methods/ | pages/methods.html | all | US-04 | — |
| G-12 | Data sources and attribution | /sources/ | pages/sources.html | all | US-20, NFR-U2 | — |

**Public (artifact: Public & Account)**

| ID | Screen | Route | Template | Roles | Stories | States |
|---|---|---|---|---|---|---|
| P-01 | Home with map: layer toggles, town picker, Map/Table toggle | / | pages/home.html | all | US-01, NFR-U1 | table view; a layer switched off |
| P-02 | Towns list (sortable table) | /towns/ | towns/list.html | all | US-02 | — |
| P-03 | Town summary: pressures with density, latest status against standards with citations, mini map, disclaimer, RSS subscribe link | /towns/&lt;fips&gt;/ | towns/detail.html | all | US-02, US-04, US-25b | town with no monitoring site (shows nearest site and distance) |
| P-04 | Site detail, water-quality site: chart with standard line, Chart/Table toggle, source and retrieval date, water class with citation | /sites/&lt;id&gt;/ | sites/detail.html | all | US-03, US-10 | Analyst view with provisional toggle and flagged points; no data for the chosen period |
| P-05 | Site detail, stream gage: flow chart with low/normal/high band from percentiles | /sites/&lt;id&gt;/ | sites/detail.html | all | US-03, US-07 | — |
| P-06 | Pressure site detail (a well: type, status, dates, nearest monitoring sites) | /sites/&lt;id&gt;/ | sites/pressure_detail.html | all | US-01, US-09 | — |

**Analyst (artifact: Analyst)**

| ID | Screen | Route | Template | Roles | Stories | States |
|---|---|---|---|---|---|---|
| A-01 | Analyze hub (tabs: Exceedances, Proximity, Trends, Compare) | /analyze/ | analyze/index.html | Analyst and above | US-06 to US-09 | — |
| A-02 | Exceedance report: filters, results with value, standard and magnitude, totals, export | /analyze/exceedances/ | analyze/exceedances.html | Analyst and above | US-08, US-10, US-11 | no results; including provisional |
| A-03 | Proximity: site or town, radius, map with radius ring, distance table | /analyze/proximity/ | analyze/proximity.html | Analyst and above | US-09, US-11 | invalid radius |
| A-04 | Trends: site, parameter, two periods, monthly or annual, slope per decade, flow classes | /analyze/trends/ | analyze/trends.html | Analyst and above | US-07 | — |
| A-05 | Compare towns: 2–5 towns, metric, period, raw vs per-km² toggle | /analyze/compare/ | analyze/compare.html | Analyst and above | US-06 | fewer than 2 towns chosen |
| A-06 | Save-comparison dialog and Saved comparisons list | /saved/ | analyze/saved_list.html | Analyst and above | US-12 | empty list |
| A-07 | Export confirmation: what's included, notice that exports are logged | dialog | analyze/_export_dialog.html | Analyst and above | US-11 | — |
| A-08 | Watchlist (follow towns and sites) | /watchlist/ | alerts/watchlist.html | Analyst and above | US-25 | empty |
| A-09 | Notifications: bell dropdown and full page | /notifications/ | alerts/notifications.html | Analyst and above | US-25 | nothing unread |
| A-10 | Submit an observation (citizen science), with confirmation | /submit/ | observations/submit.html | Analyst and above | US-24 | validation error |

**Staff, the restyled Django admin (artifact: Staff)**

| ID | Screen | Route | Template | Roles | Stories | States |
|---|---|---|---|---|---|---|
| S-01 | Staff home, Steward version: only permitted models, my localities, review-queue count | /staff/ | admin/index.html | Steward | US-15 | — |
| S-02 | Observations list as the review queue: filters (status, locality, parameter, date), search, bulk Validate and Reject actions, status badges | /staff/core/observation/ | admin/change_list.html | Steward, Admin | US-15 | empty queue; success message after a bulk validate |
| S-03 | Reject with reason (intermediate action page) | admin action | admin/observation_reject.html | Steward, Admin | US-15 | reason missing |
| S-04 | Add observation (manual entry), unit shown beside the value | /staff/core/observation/add/ | admin/change_form.html | Steward, Admin | US-14 | value outside the plausible range |
| S-05 | Change observation (correction) with history link; no Delete button | /staff/core/observation/&lt;id&gt;/change/ | admin/change_form.html | Steward, Admin | US-17 | refused because the site isn't in an assigned locality |
| S-06 | Object history: who changed what, old → new | …/&lt;id&gt;/history/ | admin/object_history.html | Steward, Admin | US-17, US-22 | — |
| S-07 | Sites list | /staff/core/site/ | admin/change_list.html | Steward, Admin | US-16 | — |
| S-08 | Add or change a site: map widget plus latitude and longitude fields, water class with citation | /staff/core/site/add/ | admin/change_form.html | Steward, Admin | US-16 | location outside assigned towns (refused) |
| S-09 | Run import (choose source and locality) and the import result (added / updated / rejected) | /staff/imports/run/ | admin/import_run.html | Steward, Admin | US-13 | source unreachable (run failed, nothing changed) |
| S-10 | Import runs list | /staff/core/importrun/ | admin/change_list.html | Steward, Admin | US-13 | — |
| S-11 | Staff home, Admin version: all models, last backup status, pending reviews, recent audit entries | /staff/ | admin/index.html | Admin | US-19 to US-23 | last backup failed |
| S-12 | Users list, and user form (role group, active flag, assigned localities inline) | /staff/auth/user/… | admin/change_list.html, change_form.html | Admin | US-19 | blocked: removing the last Admin |
| S-13 | Standards list and form (comparator, limit, compare statistic, averaging period, water class, citation, effective dates) | /staff/core/standard/… | admin/change_list.html, change_form.html | Admin | US-20 | overlapping effective dates refused |
| S-14 | Other reference data: parameters (plausible range), units, water classes, data sources (terms, attribution), site types, qualifiers. One list and one form per model; they can share a pattern. | /staff/core/&lt;model&gt;/ | admin/change_list.html, change_form.html | Admin | US-20 | — |
| S-15 | Localities list with a read-only map preview, and a note that counties are added at the command line | /staff/core/locality/ | admin/change_list.html | Admin | US-21 | — |
| S-16 | Audit log: filters by user, action, table and date; read-only; old vs new values side by side | /staff/audit/auditlog/ | admin/change_list.html | Admin | US-22 | — |
| S-17 | Export log | /staff/core/exportlog/ | admin/change_list.html | Admin | US-11 | — |
| S-18 | Backups: history with checksum and status, "Run backup now", and a panel explaining that restore is command-line only | /staff/backups/ | admin/backups.html | Admin | US-23 | backup running; backup failed |
</screen_inventory>

<design_direction>
- **Civic and trustworthy.** Neutral surfaces, one restrained brand color, a clear accent for links and actions, and semantic colors for status. Data comes first; nothing decorative that doesn't carry information.
- **Typeface:** Public Sans (open source, on Google Fonts), with tabular figures for numbers. No second display typeface.
- **Theming:** every color and font is a token, so an Alfred State theme can replace them later without changing any layout.
- **Avoid these specific patterns:**
  - cream or off-white page backgrounds
  - gradients, glass or blur effects
  - italic accent words in headlines
  - numbered "01 / 02 / 03" section labels
  - monospace labels (except real codes such as FIPS and USGS site numbers inside tables)
  - pill-shaped buttons
  - large marketing-style hero sections
  - emoji, decorative illustrations, stock photos
  - cards nested inside cards
- **Status is never shown by color alone.** Every status color is paired with an icon and text.
- **Maps:** draw a static map placeholder in OpenStreetMap style, showing:
  - town outlines
  - markers by site type, with a legend
  - zoom + and − buttons
  - the "© OpenStreetMap contributors" attribution
- **Charts:** Chart.js-style line charts with labeled axes and units.
- **Staff screens:** keep Django admin's real structure:
  - header with site name and user tools
  - breadcrumbs
  - left navigation sidebar
  - changelist with search, filter sidebar, actions dropdown and pagination
  - change forms with fieldsets and inlines
  - the standard Save / Save and continue editing / Save and add another buttons
  - the messages bar

  Restyle it with the same tokens. Don't invent staff layouts that Django admin can't produce by overriding its templates and CSS. Observations never have a Delete button: deletes aren't allowed; Reject is the way out.
</design_direction>

<usability_heuristics>
Apply Nielsen's 10 usability heuristics through these concrete requirements:

1. **Visibility of system status:**
   - data freshness ("retrieved yyyy-mm-dd") on site pages
   - Provisional badges
   - import progress and result counts
   - the unread count on the alert bell
   - "saving…" and "saved" feedback on actions
2. **Match with the real world:**
   - plain-language labels on Public pages
   - units always shown
   - regulations cited by name (6 NYCRR Part 703; NAAQS, 40 CFR Part 50)
   - real place names
3. **User control and freedom:**
   - cancel on every form and dialog
   - clear-all on filters
   - a rejected observation can be validated again
   - breadcrumbs back to the town
4. **Consistency and standards:**
   - one badge, table and toggle pattern everywhere
   - Django admin conventions kept on staff screens
5. **Error prevention:**
   - the reason is required before rejecting
   - inline unit and range hints before submitting
   - radius limited to a valid range
   - impossible actions hidden for the role
6. **Recognition rather than recall:**
   - searchable town picker
   - active filters shown as chips
   - saved comparisons and recently viewed towns
7. **Flexibility and efficiency:**
   - bulk actions in the review queue
   - filters kept in shareable URLs
   - CSV export from every result
8. **Aesthetic and minimalist design:** only what serves the task on each screen.
9. **Help users recognize, diagnose and recover from errors.** Turn database refusals into plain messages that name the cause and the fix. For example: "This site is in the Town of Almond, which isn't one of your assigned towns. Ask an Admin to assign it, or choose a location in your towns."
10. **Help and documentation:**
    - the Methods page
    - short "What does this mean?" links next to technical terms
    - empty states that explain what to do next
</usability_heuristics>

<accessibility>
Meet WCAG 2.2 AA on every screen (NFR-A1, NFR-A2):
- **Contrast:** at least 4.5:1 for body text and 3:1 for large text. At least 3:1 for interface components, graphical objects, focus indicators and chart lines against their backgrounds.
- **Color alone:** never the only way to convey information (1.4.1). Use icon plus text for status, and line style or markers in addition to color for chart series.
- **Focus:**
  - a visible focus indicator on every interactive element (2.4.7)
  - focused items never hidden behind sticky headers or dialogs (2.4.11)
  - a "skip to content" link (2.4.1)
  - a logical heading order
- **Target size:** at least 24 × 24 CSS px (2.5.8). Prefer 44 px on phone layouts.
- **Dragging:** every drag interaction has a non-drag alternative (2.5.7). The map has zoom buttons and a table view. The admin site-location map has latitude and longitude fields.
- **Text alternatives:** every map and chart has an equivalent table (NFR-A2), reachable by the Map/Table and Chart/Table toggles.
- **Forms:**
  - visible labels, with no placeholder-only fields
  - instructions before the input
  - errors identified in text, with how to fix them (3.3.1, 3.3.3)
  - an error summary at the top of long forms
  - no re-entering information already given (3.3.7)
  - sign-in and two-factor fields that allow paste and password managers, with no puzzles (3.3.8)
- **Reflow:** content reflows at 320 CSS px with no horizontal page scrolling (1.4.10). Wide data tables scroll inside their own container, with the first column fixed.
- **Consistency:** navigation and the help/Methods link sit in the same place on every page (3.2.3, 3.2.6).
</accessibility>

<content_rules>
- **Real names are fine** where they're known: the towns of Alfred, Wellsville, Scio and Almond; USGS 04221000 Genesee River at Wellsville; USGS 0422151208 Genesee River below Vandermark Creek at Scio; USGS groundwater well Ag-261 at Alfred.
- **Every measurement, count, limit and date is sample data.** Keep it plausible, put a "Sample data — not real measurements" label on each canvas, and show regulatory limits as sample values or placeholders, never as real figures.
- **Disclaimer** on the town, analysis and exceedance screens: "Indicative only: shows proximity and screening comparisons, not cause." It links to Methods.
- **Attribution:** a source line on every screen that shows data, and the retrieval date on site pages.
- **Language:** plain for Public screens; technical terms are fine on staff screens.
</content_rules>

<annotations>
Next to each artboard, add a short note giving:
- the screen ID and name
- route and template
- roles
- user stories
- the states shown
- anything a developer must not miss (for example: "map has a table alternative", or "this message comes from a database refusal; exact text: …")
</annotations>

<how_to_work>
1. Read the three project documents. Then make a task list with one item per screen ID, plus the design system and the final checks, and keep it updated as you go.
2. Build the design system first.
3. Design P-01 (Home) at both widths, then **stop and show me the design system and P-01** before continuing. I'll confirm the direction or redirect it. This is the only planned stop.
4. Continue in this order: shared and account screens, Public, Analyst, Staff. Give me a one-line progress note after each group.
5. When every screen exists, run the checks in <verification> and fix whatever fails before saying you're done.
6. Finish with: the screen index, a short list of assumptions and open questions, and any conflicts you found with the project documents.

If something is ambiguous and doesn't block other screens, make a reasonable choice, note it in that artboard's annotation, and keep going.
</how_to_work>

<verification>
- **Coverage:** every screen ID in the inventory has a desktop and a phone artboard, plus its listed states. List anything missing.
- **Contrast:** calculate the ratio for every text/background token pair and every component, focus-ring and chart-line pair you used. Record them in the design system, and fix any that fall below the thresholds in <accessibility>.
- **Task walkthroughs.** Walk each role's main task and confirm every screen on the path exists, including its error state:
  - Public: reach a town's status within 3 clicks of the home page.
  - Analyst: run a proximity analysis and export the result.
  - Steward: review the queue and reject an observation with a reason.
  - Admin: promote a user to Steward and assign them the Town of Alfred.
- **Heuristics:** add a table to the screen index naming, for each of Nielsen's 10 heuristics, which screens and elements address it.
- **Tokens and style:** confirm there are no hard-coded colors outside the tokens, and none of the patterns from the avoid list.
</verification>

<definition_of_done>
You're done when:
- the design system and all three design artifacts exist;
- every screen in the inventory (all G-, P-, A- and S- IDs) is drawn at 1440 px and 390 px, with its listed states;
- every artboard is annotated;
- the contrast table is recorded and every pair passes;
- the checks in <verification> are complete;
- the screen index is saved to the project, or included in your final message.
</definition_of_done>
