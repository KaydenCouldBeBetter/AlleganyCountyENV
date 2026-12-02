# Session 11 plan: two sessions side by side

**Started:** Nov 30, 2026 (Fedora) · **From:** `main` after the prep below. One Claude session runs Opus 5.5, the other Sonnet. Opus takes permissions, database rules and background jobs. Sonnet takes screens with a clear spec and a pattern to copy. Must stories come first (Kayden, Nov 30).

## Who does what, in order
| Session | Work | Priority |
|---|---|---|
| Opus | S-12 users and roles (`feature/staff-users`) | Must |
| Opus | S-02 to S-06 review, enter and correct readings | Must |
| Opus | S-09 imports | Must |
| On hold | S-18 backups, with the backup and restore scripts (below) | Must |
| Opus | A-09 alerts | Should |
| Opus | Deployment | Phase 7 |
| Opus | A-10 submit a reading | Could |
| Sonnet | G-12 data sources (`feature/data-sources`), with the small Trends caption | Supports US-20 |
| Sonnet | S-07/S-08 sites | Must |
| Sonnet | A-05 compare towns, then A-06 saved comparisons (`docs/session-10-analyst-plan.md`) | Should |
| Sonnet | S-01/S-11 staff homes, once S-02 is merged (no backup panel while S-18 is on hold) | Supports Must |
| Sonnet | A-08 watchlist (its last-alert column needs A-09) | Should |
| Sonnet | R9 climate import, after Opus adds its site type and any other migration | Should |

Opus reviews each Sonnet branch before Kayden merges it.

## Keeping apart
| | Opus | Sonnet |
|---|---|---|
| Folder | `AlleganyCountyENV` | `AlleganyCountyENV-sonnet` |
| Test database | `envdb_test` | `envdb_sonnet_test` (in its `.env`) |
| Dev server port | 8000 | 8001 |
| Files | `accounts/`, `core/models.py`, migrations and SQL, `config/`, `core/staff_access.py`, `core/refusals.py`, other staff modules | `web/`, its templates, styles and scripts; `core/admin_sites.py`; then the staff home templates |
| Migrations | the next free number (0031 onward) | none |
| Decisions | D106–D119, then D140 onward (the prep used D103–D105) | D120–D139 |

- **Branches:** one per feature, from an up-to-date `main`. Each session pushes its branch and opens a PR; Kayden merges.
- **Commits:** short, with no co-author line; none in PR descriptions either.
- **Staff screens:** one module per area (`core/admin_<area>.py`), imported on one line at the end of `core/admin.py`. A module imports from `core/staff_access.py`, never from `core/admin.py`.
- **Someone else's file:** if a feature needs a change in the other session's files, stop and tell Kayden.
- **Shared docs** (README, project record, `docs/security.md`) change when a branch is merged. Until then, each feature keeps its own `docs/session-11-<feature>.md`: plan, decisions, checks.
- **`envdb` is shared:** it only gets migrations already on `main`, and only Opus applies them. Nobody runs `docker compose` or changes database roles from a worktree.
- **Each feature:** research → written plan → Kayden answers any new question → build → all tests → break the important parts on purpose and check that a test fails → check pages at 1440 and 390 px → PR.

## Prep (on `main`)
- Merged `feature/staff-screens` (its decisions are D99–D102) and the session 10 plan.
- D103: a new password cancels a waiting email change. `purge_unconfirmed` and `reset_2fa` are now tested as `envdb_migrator`.
- `POSTGRES_TEST_DB`, so each checkout has its own test database.
- D104: the Manual entry source (0030).
- D105: database refusals shown as form errors in the staff site.
- Fedora's `envdb` was backed up, then migrated through 0030. The unused Alpha, Beta and Zulu sources were removed (audited).
- Both checkouts passed all 1,047 tests while running at the same time, twice.
- `feature/analyst-trends` (tip `28bac17`) is not merged, because `main` has its own Trends page. The one thing worth keeping, its caption, is in Sonnet's brief.

## Merged so far
| PR | What | Notes |
|---|---|---|
| #13 | The 2FA QR code was cropped, so no app could scan it | Scanned with Microsoft Authenticator (Kayden) |
| #14 | G-12 Data sources and the Trends caption | `docs/session-11-data-sources.md` |
| #15 | S-07/S-08 Sites, and staff theme fixes | `docs/session-11-sites.md` |
| #16 | S-12 Users and migration 0031 | `docs/session-11-staff-users.md` |
| #17, #20, #21 | A-05 Compare towns, A-06 Saved comparisons, A-08 Watchlist | `docs/session-11-compare-towns.md`, `-saved-comparisons.md`, `-watchlist.md` |
| #22 to #24 | Server errors from NUL characters, the site page on a phone, accessibility fixes | |
| #25, #26 | Phase 6 results | `docs/phase-6-testing.md` |
| #27 | S-02 to S-06 Readings, migrations 0032 and 0033, staff accessibility fixes | `docs/session-11-staff-readings.md` |
| #28 | Shared docs through #27 | |
| #29 | S-01/S-11 Staff home pages | `docs/session-11-staff-home.md` |
| #30 | Cleanup sites listed on each town page (F5) | `docs/session-11-cleanup-list.md` |
| #31 | Phase 6 results: readings | `docs/phase-6-testing.md` |
| #32 | S-09 Run an import, its worker and migration 0034; F9, F10 and Log out on phones | `docs/session-11-staff-imports.md` |
| #33 to #38 | Shared docs; Phase 6 third pass; F11, F12; the Run an import link on the staff home | `docs/phase-6-testing.md` |
| #40 | The useful tests from #39 (closed) | `docs/session-11-staff-home.md` |
| #41 to #44 | Date tests in Eastern time; Phase 6 U2, A2 and the TIGER file; F13; `import_status` in Eastern days | `docs/phase-6-testing.md` |
| #45 | Phase 7 deployment, steps 1 to 5, and migration 0035 | `docs/session-11-deployment.md` |

Every feature in the agreed order is merged. The Phase 6 retests and the checks for S-01, S-09 and S-11 are done and merged (#34 to #37; F11 and F12 found and fixed, S-09 linked from the staff home page): see `docs/phase-6-testing.md`. Deployment (#45 to #47) is built and running on Kayden's server with stand-ins (`docs/session-11-deployment.md`, "The server"). **Next:** a domain on Cloudflare and the tunnel (step 6), the email account (step 7), going live, then the demo.

Port 8000 runs from a third worktree, `AlleganyCountyENV-preview`, which only ever has code from `main`: a branch's code may need a column `envdb` doesn't have yet. Update it after the migrations, not before.

## Found while planning
1. **A re-import can undo a correction.** The importer may change any provisional reading, and USGS-approved ones nobody has reviewed. Correcting a value doesn't count as a review, so S-05 needs a database rule.
2. **A correction reason has nowhere to go.** Readings only have `reject_reason`.
3. **Stewards can't read the audit log,** which S-06 shows them. They need a function limited to readings in their towns.
4. **Importers cover a whole county,** but Stewards may be assigned single towns. The import role is meant to be out of reach of web users.

## Answers from Kayden
**Answered Nov 30:** 10 is in `docs/session-11-staff-users.md` (U1–U3); Admins may reset each other's 2FA there, as A-4 says. 6: a correction needs a reason, which the database requires and saves; re-imports can't overwrite it; its status doesn't change, so a corrected validated reading stays public. 7 (Dec 1): a Steward sees a reading's full history, with staff names but no emails, for sites in their assigned towns only. 8 (Dec 1): Admins and Stewards assigned the whole county may run imports. 9 (Dec 1): a separate worker runs them, and the web app only saves a request, so web requests never use the import login.

**Order (Kayden, Dec 1):** S-02 to S-06, then S-09 (Opus). Until S-02 is merged, Sonnet fixes the phone layout of the monitoring site page and starts the Phase 6 checks; then it builds S-01/S-11. After that no more features: testing, deployment, demo. A-09, then climate data, only if there is time; A-10 and RSS will probably be skipped.

**Backups are on hold (Kayden, Dec 1):** S-18, the backup and restore scripts and the off-machine copy may be left out of the graded version, and come back only if there is time. US-23 and NFR R1 are in the approved requirements (US-23 is a Must), so if they are left out, the README and the cover page must say so.

**Phase 6 decisions (Kayden, Dec 1):** add a public list of cleanup sites (F5, Sonnet); one county is enough, and the README says so (F8); the footer's disclaimer is enough on the Towns list and Watchlist (US-04).

Also unanswered: the due date, and whether Prof. Enke approved Phase 4 and the 3 quiz answers.
