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
