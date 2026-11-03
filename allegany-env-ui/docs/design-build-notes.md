# Design build notes — Claude Design mockups (Phase 4)

*Working notes for the mockup sessions. Status and decisions live in project-record.md; the full screen list is in screen-index.md.*

## Artifacts
- Design system "Allegany Env — Civic": https://claude.ai/artifact/PiFcKC2XHb1xXqkREYhMk3 — tokens.json, components/bundle.css (all `ae-` classes the Django templates will use), 21 component cards incl. Spotlight (D44) and DataTable rich variant (D45), Contrast section (all pairs pass AA).
- Canvas "Allegany Env — Public & Account": https://claude.ai/artifact/4nXwNBBWFVoTfJrTS3WyPr — P-01…P-06 and G-01…G-12, all states.
- Canvas "Allegany Env — Analyst": https://claude.ai/artifact/6R9DpREWzJgJ8fXWiSeJdv — A-01…A-10, all states.
- Canvas "Allegany Env — Staff": https://claude.ai/artifact/REx9iodp3bQdqNCJXacjMv — S-01…S-18, all states (restyled Django admin).
- Canvas "Allegany Env — Town search options": https://claude.ai/artifact/Q2beG8Zt7q7npBqVnXFDNu — four options; A (Spotlight) chosen, marked on canvas.

## How each canvas is built
- Each artboard loads `ae-tokens.css` (canvas copy of the tokens) and `ds/allegany-env/components/bundle.css` (server copy from the design system; refresh it when the system changes).
- Shared parts are child artboards imported with `<dc-import>`: SiteHeader (role, current, unread), SiteFooter, CountyMap (height, zoom, focus, layer flags, legend; Analyst copy adds a proximity ring), Spotlight (mode rest | open | filter, query, label).
- Desktop artboards are fluid pages at 1440 (`expand: fill`); phone artboards 390 wide. Each screen row has a yellow sticky annotation on its left (ID, route, template, roles, stories, states, dev notes).
- Every canvas carries the "Sample data — not real measurements" note; footers repeat it.

## Visual rules agreed
- Map and overall P-01 layout approved as drawn (Nov 2).
- D44 Spotlight search everywhere a town or site is found or picked; active result = accent tint + 3 px inset focus outline.
- D45 town and site lists = rich table with a Spotlight filter field above.

## Handoff export (Nov 2)
- Exported as one folder for the build session (Codex): `allegany-env-ui/` with README.md (how to wire tokens.css + bundle.css into base.html and the admin), index.html (all 151 screens with developer notes), design-system/, screens/ (static HTML per artboard), docs/ (these project docs + annotations.md) and source/canvas-files/.
- Fixed while exporting: the generic link rule `.ae a` outranked button classes, so primary buttons built as links showed no visible text (e.g. "Create account", "View town summary", A-01 "Open …"). Now `:where(.ae) a`, and `.ae .ae-tools a:not(.ae-btn)`. Republished to the design system and all three canvases; a contrast scan of every exported screen finds no text below 3:1.
