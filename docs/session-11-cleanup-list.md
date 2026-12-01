# Session 11: a list of cleanup sites (`feature/cleanup-site-list`)

**Why:** Phase 6 F5: Public could reach a cleanup site only through its map marker (NFR A2). Kayden approved a list on Dec 1.

## What it does
A "Cleanup sites in this town" section on the town page (P-03), for everyone, without JavaScript: each site's name linked to its page, DEC site number, program and site class in DEC's own words, then the source's exact attribution and last retrieval date. The home table view already counts cleanup sites by town and links to each town. The section appears once the county has any cleanup site; a town without one says so. No coordinates are listed, and a site known only to its town says that instead of looking like a place (D67).

## Checked (Dec 1)
- All 1,344 tests pass on this branch.
- Broken on purpose, each caught: every town getting every site, a section with no data, raw codes, no town-only note, no date, no attribution, the order, an unescaped name.
- Real data, read only, as Public: all 18 cleanup sites appear across the town pages; a town without one says so. All 18 are exact points, so the town-only note is covered by a test only.
- Headless Chrome on a town with five: 1440 and 390 px, and 390 without JavaScript, nothing over the screen width; the links are reached by Tab with a visible outline; axe found only two overlapping map markers (allowed for map positions).
- Not checked: Firefox, Edge, Safari; a screen reader.

After this is on `main`: retest and update F5 and the A2 rows in `docs/phase-6-testing.md`.
