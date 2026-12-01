# Session 11: A-08 Watchlist (`feature/watchlist`)

**Screen:** A-08 `/watchlist/`, with Follow buttons on the town and monitoring-site pages · **Roles:** Analyst and above, own rows only · **Story:** US-25 · **Spec:** `docs/session-10-analyst-plan.md`, section 1 and step 5, with Kayden's answers at its top.

## What it does
- **Follow** a town or a monitoring site from one picker (grouped Towns and Monitoring sites), or with the button on its page. **Unfollow** from the list or the same button. Only a POST changes anything.
- **Each row:** what is followed; its latest status in the words P-06 uses (`status_phrase`), from validated readings; the last alert (see the question); Unfollow.
- **A town without a monitoring site** says so, and offers to follow its nearest site (Kayden, Nov 30).
- Linked from the account menu. Breadcrumb Home › My account › Watchlist.

## Access
`core_watch` has owner-only row-level security (0009), as saved comparisons do. No migration. A watch is exactly one of town or site (database check); only towns of the county and monitoring sites are offered, and the view refuses others.

## Left out
The mockup's "Recent:" towns (nothing records them), RSS (Could), and the bell, which is A-09 (Opus).

## Kayden's answer (Dec 1)
Keep the "Last alert" column, reading the real table, and say that alerts aren't switched on yet. A-09 removes that sentence (`templates/alerts/watchlist.html`).

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D133 | Until A-09 creates alerts, the watchlist keeps its "Last alert" column and says alerts aren't switched on. The empty state doesn't promise alerts |
| D134 | Only the county's towns and monitoring sites can be followed, by a POST. A follow button on P-03, P-04 and P-05 returns to its page; a return address off this site is ignored |
| D135 | A row's status is the latest validated readings in P-06's words; a town's covers all its monitoring sites |

## Checked (Dec 1)
- All 1,190 tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught: who may see and follow, a GET following or unfollowing, pressure sites and counties followable, an off-site return address, following twice, the last alert, the nearest-site offer, the button for signed-out visitors, provisional readings in a status.
- Real data, read only: all 29 towns' rows in 0.41 s.
- Headless Chrome at 1440 and 390 px, with and without JavaScript, on pages rendered by a rolled-back test: empty and filled list, town page before and after following, site page; the picker fills the form. No script errors.
- Not checked: following through a live server in a browser (tests post the forms); Firefox, Edge, Safari; a screen reader.

## Found, not changed
The monitoring site page is 639 px wide on a 390 px screen **without JavaScript**. It is the same with the Follow button removed, so it predates this branch.
