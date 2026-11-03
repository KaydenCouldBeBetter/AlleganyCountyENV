# Screen annotations

The developer notes from the yellow sticky beside each screen row on the three canvases, copied verbatim. Each block gives the screen ID and name, route, template, roles, user stories, the states drawn, and implementation notes.

## Public & Account

Shared parts. Edit once, every screen updates.
• SiteHeader — props: role (public | analyst | steward | admin), current (Map | Towns | Analyze | Methods | none), unread (count). Django: templates/includes/header.html.
• SiteFooter — templates/includes/footer.html.
• CountyMap — Leaflet placeholder. Props: height, layers on/off, legend, focus town (outline), zoom town (viewBox).
• Spotlight — props: mode (rest | open | filter), query, label.

### G-01 Header and footer

Template base.html (+ includes/header.html, includes/footer.html) · all pages · roles: all
Stories: US-04 (Methods link everywhere), US-25 (alert bell)
Shows: signed out, Analyst with 3 unread, Analyst with none unread (count hidden, label still says “none unread”), Steward and Admin with Staff link, skip link on focus, phone menu open, footer.
Dev: nav order is fixed (Map, Towns, Analyze, Methods) on every page (WCAG 3.2.3). Bell label “Notifications, 3 unread”. Phone ≤ 900 px collapses nav behind Menu (aria-expanded). Focus ring in the header is amber (focus-on-brand).

### G-02 Sign in

Route /accounts/login/ · accounts/login.html · roles: all
Stories: US-05, NFR-S4
States: wrong password (attempts left), locked out after 5 failed attempts in 15 min.
Dev: autocomplete="username" / "current-password"; paste allowed; Show toggles type. Error wording never says which of email or password was wrong. Lockout message comes from the throttling backend; time shown in ET. Keep the email the person typed (3.3.7).

### G-03 Register

Route /accounts/register/ · accounts/register.html · roles: Public
Stories: US-05 (always Analyst; any submitted role ignored)
States: field errors (summary at top + inline), password rules shown while typing.
Dev: rules list is aria-live and reflects Django’s validators (MinimumLength 12, CommonPassword, UserAttributeSimilarity, NumericPassword). Don’t reveal whether an email is already registered: send the “already have an account” notice by email instead.

### G-04 Check your email (verification sent)

Route /accounts/verify/sent/ · accounts/verify_sent.html · new user
Stories: US-05b (Should)
States: resend confirmation (button cools down 60 s).
Dev: console email backend in development (D23). Newest link invalidates older ones.

### G-05 Email verified / link expired

Route /accounts/verify/<token>/ · accounts/verify_result.html · new user
Stories: US-05b (Should)
States: success, expired link (24 h).

### G-06 Password reset: request, email sent, set new password, done

Routes /accounts/password-reset/, …/done/, /accounts/reset/<uidb64>/<token>/, /accounts/reset/done/ · registration/password_reset_*.html (Django built-ins)
Roles: all · NFR-S1
States: invalid or expired link.
Dev: “sent” page is the same whether or not the email exists (no account enumeration). Reset signs out other sessions.

### G-07 Two-factor (Admins)

Routes /accounts/2fa/setup/, /accounts/2fa/verify/ · accounts/2fa_setup.html, accounts/2fa_verify.html · Admin
Stories: NFR-S10 (Should, D23)
States: wrong code.
Dev: TOTP (django-otp, version and license confirmed in Phase 5). Code field: autocomplete="one-time-code", inputmode numeric, paste allowed, spaces ignored. QR shown is a placeholder.

### G-08 My account

Route /account/ · accounts/profile.html · Analyst and above
Stories: US-05, US-12, US-25
Shows: “Profile saved” feedback, role badge with what it allows, change password, links to saved comparisons, watchlist, notifications and exports.
Dev: role is read-only here; only Admins change roles (staff site).

### G-09 Session expired notice

Route /accounts/login/?expired=1 · variant of accounts/login.html · Steward, Admin
Stories: NFR-S3 (30-minute idle timeout for staff)
Dev: email prefilled; after sign-in, return to ?next= (the page they were on). Info banner, not an error.

### G-10 Error pages 403, 404, 500

Templates 403.html, 404.html, 500.html · all roles · heuristic 9
Dev: 403 names the reason and who can help. 404 offers Spotlight search. 500 renders without request context (Django passes none), so it uses the signed-out header and static links; the reference is the request ID from the logs.

### G-11 Methods and disclaimer

Route /methods/ · pages/methods.html · all
Stories: US-04 (linked from every analysis page; disclaimer visible)
Dev: section anchors (#m0…) are the targets of “What does this mean?” links across the site. Plain language; regulations cited by name.

### G-12 Data sources and attribution

Route /sources/ · pages/sources.html · all
Stories: US-20 (sources with terms and attribution), NFR-U2
Dev: rows come from data_source; attribution text is the same string shown beside that source’s data. “Planned” = Should items not yet imported.

### P-01 Home with map

Route / · template pages/home.html
Roles: all (Public sees validated only)
Stories: US-01, NFR-U1 (town status ≤ 3 clicks)
States: default (town popup open), table view (desktop + phone, rich table D45), oil and gas wells layer off, Spotlight search open (desktop) and search sheet (phone).

Dev notes:
• Map has a table alternative: Map/Table toggle keeps ?view=table in the URL.
• Town search is the Spotlight component (D44): combobox over towns and sites, “/” shortcut, active result = tint + 3 px inset outline and outlined on the map; Enter opens /towns/<fips>/ or /sites/<id>/. On phone it opens full screen. Click town on map → popup → View town summary = 2 clicks.
• Table view swaps the map for the rich table (D45) with a Spotlight filter field (?q=).
• Layer checkboxes toggle Leaflet layers instantly and write ?layers= to the URL; legend lists only visible layers.
• Popup is Leaflet’s, restyled (ae-popup); also opens with Enter on a focused town.
• Spills and cleanup-site layers are Should items: hide their rows until those imports exist.
• Map art is schematic; build uses TIGER/Line towns over OSM tiles.

### P-02 Towns list

Route /towns/ · towns/list.html · all
Stories: US-02
Dev: rich table (D45) with Spotlight filter (?q=), server-side sort links (?sort=), Download CSV is public (validated data only; not logged — logging applies to Analyst exports). First column sticky on phone.

### P-03 Town summary

Route /towns/<fips>/ · towns/detail.html · all
Stories: US-02, US-04, US-25b (RSS, Could)
States: town with no monitoring site (Alma: nearest site and distance).
Dev: pressures from town_pressure_density; status from town_latest_status (screening only, citation per row); nearest from nearest_monitoring_site (geography distance). Signed-in Analysts also see Follow and Analyze this town. Limits shown are sample values.

### P-04 Site detail, water-quality site

Route /sites/<id>/ · sites/detail.html · all
Stories: US-03, US-10
States: Analyst view with provisional toggle and hollow flagged points; no data for the chosen period.
Dev: Chart.js line; standard as annotation line with its citation in the legend; Chart/Table toggle (table lists date, value, status). Provisional toggle hidden for Public (impossible action hidden); for Analysts it starts Off on every visit and isn’t saved (D46), only kept in the URL (?provisional=1). Measure and period in the URL.

### P-05 Site detail, stream gage

Route /sites/<id>/ · sites/detail.html (gage variant) · all
Stories: US-03, US-07
Dev: band from flow_baseline (materialized, validated only, p10/p90 ±7 days); classes from flow_condition: below p10 lower than usual, p10–p90 normal, above p90 higher than usual. No standard applies; badge says so.

### P-06 Pressure site detail (well)

Route /sites/<id>/ · sites/pressure_detail.html · all
Stories: US-01, US-09
Dev: facts from well_detail; nearest sites from pressures_near / nearest_monitoring_site using geography distance (within 1% of PostGIS). Operator name comes from DEC data.

## Analyst

### A-01 Analyze hub

Route /analyze/ · analyze/index.html · Analyst and above
Stories: US-06 to US-09
Dev: tabs are links (each tool has its own URL, filters in the query string). Recent exports come from export_log (own rows only, RLS).

### A-02 Exceedance report

Route /analyze/exceedances/ · analyze/exceedances.html · Analyst and above
Stories: US-08 (value, standard, magnitude; totals match hand-run SQL), US-10, US-11
States: no results; including provisional.
Dev: GET form → shareable URL; town picker is Spotlight (D44) with chips; results are the rich table (D45). “By how much” = value − limit (and ratio for max limits). Export opens A-07.
• “Include provisional data” starts Off on every visit (D46); kept only in the URL while you work.

### A-03 Proximity

Route /analyze/proximity/ · analyze/proximity.html · Analyst and above
Stories: US-09 (sorted list + map; distances within 1% of PostGIS), US-11
States: invalid radius (allowed 0.5–25 km; input also has min/max).
Dev: pressures_near(site, radius) / pressures_near_town; ring drawn with L.circle in metres; table alternative below the map.

### A-04 Trends

Route /analyze/trends/ · analyze/trends.html · Analyst and above
Stories: US-07 (monthly/annual aggregates, change between periods, slope per decade, flow classes)
Dev: analysis.trend (regr_slope), monthly_summary / annual_summary, flow_condition for the class shares.

### A-05 Compare towns

Route /analyze/compare/ · analyze/compare.html · Analyst and above
Stories: US-06 (2–5 towns; side-by-side table + chart; raw vs per km²)
States: fewer than 2 towns.
Dev: bars sorted as picked; Chart/Table toggle; per-km² uses land area from locality.

### A-06 Save dialog and Saved comparisons list

Route /saved/ · analyze/saved_list.html (dialog in analyze/_save_dialog.html) · Analyst and above
Stories: US-12 (save, name, reopen, delete; owner-only via RLS)
States: empty list.
Dev: <dialog> with focus trap; “Saved …” success message after redirect. Delete confirms in a dialog.

### A-07 Export confirmation

Dialog analyze/_export_dialog.html · Analyst and above
Stories: US-11 (attribution + provenance columns; every export logged)
Dev: Download is a POST that writes export_log in the same transaction, then streams the CSV built inside the request (identity set). Same dialog for every tool.

### A-08 Watchlist

Route /watchlist/ · alerts/watchlist.html · Analyst and above
Stories: US-25 (S: in-app alerts via DB trigger; C: RSS; email Won’t)
States: empty.
Dev: Spotlight (D44) adds a town or site; rows are the rich table (D45); watch rows owner-only (RLS).

### A-09 Notifications: bell dropdown and full page

Route /notifications/ · alerts/notifications.html · Analyst and above
Stories: US-25
States: nothing unread (bell count hidden; label says “none unread”).
Dev: unread rows tinted + bold + visually hidden “Unread:” text; opening one marks it read. Dropdown is a disclosure from the bell button (Esc closes, focus returns to the bell).

### A-10 Submit an observation (citizen science)

Route /submit/ · observations/submit.html · Analyst and above
Stories: US-24 (Could): saved provisional; Steward reviews; submitter recorded
States: validation error (range from parameter.plausible range; no future dates), confirmation.
Dev: same range check as the DB trigger observation_check_range, shown before submit.

## Staff

### S-01 Staff home, Steward

Route /staff/ · admin/index.html (override) · Steward
Stories: US-15
Dev: index shows only permitted models (has_module_permission), plus three dashboard modules: review-queue count (provisional, RLS-scoped to assigned localities), assigned towns, latest import. Recent actions = Django LogEntry.

### S-02 Observations change list = review queue

Route /staff/core/observation/?status=provisional · admin/change_list.html · Steward, Admin
Stories: US-15
States: empty queue; success message after bulk validate.
Dev: list_filter status / locality (assigned only for Stewards) / parameter / date; search; actions “Validate selected” and “Reject selected…” (intermediate page S-03). Status renders StatusBadge. No delete action (removed from actions).

### S-03 Reject with reason (intermediate action page)

Template admin/observation_reject.html · Steward, Admin
Stories: US-15 (reason required; audited)
States: reason missing.
Dev: action returns TemplateResponse; POST with reason sets status=rejected, reject_reason (DB CHECK requires it). Rejected can be validated again from S-05.

### S-04 Add observation

Route /staff/core/observation/add/ · admin/change_form.html · Steward, Admin
Stories: US-14 (unit + plausible-range validation; saved provisional with manual provenance)
States: value outside the plausible range (form clean() mirrors observation_check_range; the DB trigger is the backstop).
Dev: Site is autocomplete_fields styled as Spotlight (D44), limited to assigned towns.

### S-05 Change observation

Route /staff/core/observation/<id>/change/ · admin/change_form.html · Steward, Admin
Stories: US-17 (old/new, who, when in audit; no delete)
States: refused because the site isn’t in an assigned locality — message built from the RLS refusal (exact text on the artboard).
Dev: has_delete_permission → False; reason for correction required when value changes; Validate / Reject… buttons call the same actions.

### S-06 Object history

Route …/<id>/history/ · admin/object_history.html (override) · Steward, Admin
Stories: US-17, US-22
Dev: reads audit.audit_log for (table, row_pk) instead of LogEntry, so imports and DB-side changes show too. Old values struck through, new values bold — not color alone.

### S-07 Sites list

Route /staff/core/site/ · admin/change_list.html · Steward, Admin
Stories: US-16
Dev: queryset filtered to assigned localities for Stewards (convenience; RLS enforces).

### S-08 Add / change site

Route /staff/core/site/add/ · admin/change_form.html · Steward, Admin
Stories: US-16 (location must fall in an assigned locality, DB-enforced; water class needs citation)
States: location outside assigned towns (refused).
Dev: map widget (Leaflet, drag pin) + latitude/longitude fields as the non-drag alternative (WCAG 2.5.7); town set by trigger site_set_locality.

### S-09 Run import

Route /staff/imports/run/ · admin/import_run.html · Steward, Admin
Stories: US-13 (re-runs never duplicate; counts; source + retrieval date; failed run changes nothing)
States: result, source unreachable.
Dev: whole run in one transaction; upsert on (data_source, source_record_id); file checksum stored on import_run.

### S-10 Import runs

Route /staff/core/importrun/ · admin/change_list.html · Steward, Admin
Stories: US-13
Dev: read-only model admin; Stewards see their own runs and scheduled runs for their localities.

### S-11 Staff home, Admin

Route /staff/ · admin/index.html · Admin
Stories: US-19 to US-23
States: last backup failed.
Dev: dashboard modules from backup_log, observation (pending, all localities), audit.audit_log (latest 4).

### S-12 Users

Routes /staff/auth/user/, …/<id>/change/ · change_list.html, change_form.html · Admin
Stories: US-19 (promote/demote, assign localities, deactivate; last Admin protected; audited)
States: blocked: removing the last Admin.
Dev: Role is a radio over the three groups (D39 RLS on auth_user_groups); steward_assignment inline with a Spotlight-style locality picker (D44). No delete; deactivate instead.

### S-13 Standards

Routes /staff/core/standard/… · Admin
Stories: US-20 (value, comparator, compare statistic, averaging period, class, citation, effective dates; no overlaps)
States: overlapping effective dates refused (EXCLUDE constraint → plain message naming the other standard).
Dev: limits shown are sample values.

### S-14 Reference data — one shared list + form pattern

Routes /staff/core/<model>/ · Admin
Stories: US-20
Shown: Parameters (plausible range) and Data sources (terms, attribution). Same pattern for Units (name, symbol), Water classes (code, description, citation), Site types (code, kind: monitoring | pressure), Qualifiers (code, meaning).

### S-15 Localities

Route /staff/core/locality/ · admin/change_list.html · Admin
Stories: US-21 (add by FIPS via management command)
Dev: read-only admin with a map preview; add permission off; the CLI note names the exact command.

### S-16 Audit log

Route /staff/audit/auditlog/ · admin/change_list.html · Admin
Stories: US-22 (filter by user/action/table/date; append-only)
Dev: read-only admin over audit.audit_log; before/after from JSON snapshots, side by side; no add/change/delete permissions (also revoked in the DB).

### S-17 Export log

Route /staff/core/exportlog/ · admin/change_list.html · Admin
Stories: US-11
Dev: read-only; filters by tool and date.

### S-18 Backups

Route /staff/backups/ · admin/backups.html · Admin
Stories: US-23 (file + checksum + history; restore by CLI only)
States: backup running; backup failed.
Dev: Run backup now posts to a view that triggers the backup service script; progress polls backup_log. No restore button anywhere (D30).
