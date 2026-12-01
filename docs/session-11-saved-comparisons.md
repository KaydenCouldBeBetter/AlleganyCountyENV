# Session 11: A-06 Saved comparisons (`feature/saved-comparisons`)

**Screen:** A-06 `/saved/`, with the Save dialog on A-05 · **Roles:** Analyst and above, own rows only · **Story:** US-12 · **Spec:** `docs/session-10-analyst-plan.md`, section 1 and step 3.

## What it does
Save an A-05 comparison under a name; list, open, rename and delete your own. In the account menu and on the Analyze hub ("N saved comparisons"). No migration: the tables and their owner-only row-level security exist since 0009.

## Access
`web/saved_views.py` does not filter by user: row-level security does, for Admins too, so another person's comparison is a 404. Only a POST saves, renames or deletes.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D131 | A saved exceedance period keeps only the dates that differ from the defaults (2016-01-01 and today), so reopening later still runs up to that day. Other measures save no dates. The provisional switch is never saved (D46) |
| D132 | Save, rename and delete each have a page that works without JavaScript; with it, Save and Delete are dialogs. A refused name is explained on the page |

## Not done
My account (G-08) has no link yet: its template is outside this session's files. The account menu has one.

## Checked (Dec 1)
- All tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught: who may open and save, the town order (saving and reading), default dates left open, filters that can't be compared, a GET deleting, blank, long and duplicate names, the provisional switch not carried. One break survived because the condition it removed did nothing; the condition is gone.
- Headless Chrome at 1440 and 390 px, with and without JavaScript, on pages rendered by a rolled-back test: list, empty, rename, delete, refused name, A-05 and the hub; both dialogs open by keyboard and Escape returns focus. Fixed from this: the list scrolled sideways on a phone, and the Save dialog focused its close button.
- Not checked: saving or deleting through a live server in a browser (tests post the forms); Firefox, Edge, Safari; a screen reader.

## Noticed, not changed
The Analyze tabs can show a tiny vertical scrollbar with classic scrollbars (the design system's `.ae-tabs`).
