# Phase 6: testing the finished pages

**Branch:** `test/phase-6` · **Started:** Dec 1, 2026 · **Source:** `allegany-env-ui/docs/requirements.md` (user stories, role matrix, NFRs).

## Scope
In: the public pages, accounts, the Analyst pages, the staff Users, Sites and reference pages, the audit, export and import-run lists, and the command-line importers.

Out of this pass: S-01 to S-06, S-09, S-11 and S-18 (not built or on hold). Stories that depend only on them are listed as out of scope, not as passed.

## How a result is recorded
| Result | Means |
|---|---|
| **Passed** | A named test asserts the criterion and passed in this pass, or a check made in this pass is described with what was seen |
| **Failed** | The criterion is not met, with how to reproduce it |
| **Not checked** | Nothing proves it either way, with why |

A page existing proves nothing. A criterion with several parts gets a row per part. A test is cited only after reading that it asserts the part, not from its name.

## Work
1. **User stories** US-01 to US-25: each acceptance criterion, against the tests. Write a test where a criterion has none and can have one.
2. **Role matrix** rows 1 to 19: each cell that a role may or may not do.
3. **Non-functional** S1–S10, P1–P3, U1–U2, A1–A2, D1–D4, R1, M1, C1.
4. **Accessibility** (WCAG 2.2 AA) on every page in scope: names and labels, contrast, keyboard use and visible focus, heading and landmark structure, table alternatives for every map and chart, 1440 and 390 px, without JavaScript.
5. **Page times** (P1: pages under 2 s, analyses under 3 s) on real data, read only.
6. **Fix** what fails in this session's files, each on a small branch with a test. Report the rest with steps to reproduce.

## Needs a person
Firefox, Safari, Edge, a screen reader, a real phone, and the demo machine under HTTPS. These stay "Not checked".

## Rules
Tests run only on `envdb_sonnet_test`. `envdb` is read, never written. No load test against port 8000. No migrations.
