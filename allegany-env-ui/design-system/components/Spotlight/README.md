# Spotlight

The one search-and-pick pattern for towns and monitoring sites (decision D44), used on the home page, the Towns page, every Analyst tool that picks a town or site, the watchlist, and the staff locality pickers.

**Anatomy.** `div.ae-spot` > `div.ae-spot-head` (visible label + "Press / to search" hint with `kbd.ae-kbd`) > `div.ae-spot-field` (search icon, `input.ae-input.ae-spot-input[role=combobox]` 48 px tall at 17 px, clear button `button.ae-spot-clear[aria-label="Clear search"]`) > `div.ae-spot-panel` (results) . At rest, `div.ae-spot-recent` shows up to 3 recently viewed towns (per-viewer browser storage).

**Results panel.** `ul.ae-spot-list[role=listbox]` with group labels `li.ae-spot-group[role=presentation]` ("Towns · 2", "Monitoring sites · 1"; later groups add `is-sep`), and rows `li.ae-spot-opt[role=option]`:
- `span.ae-spot-ico` — map-pin icon for towns; the site's map marker (triangle gage, circle water-quality, hollow circle groundwater) for sites.
- `span.ae-spot-text` — `span.ae-spot-name` with the matched letters wrapped in `span.ae-match` (bold + underline, never color alone), then a caption: towns "Town · 3 monitoring sites · 1.25 wells per km²"; sites "Stream gage · USGS 04221000".
- trailing status: StatusBadge for towns with monitoring ("1 exceeds", "Meets standards"), or "Nearest site 6.2 km" caption when the town has none.
- `div.ae-spot-foot` — keyboard hints (↑ ↓ move · Enter open · Esc close) and an "All 29 towns" link.

**Active option.** The option under the keyboard cursor (`aria-selected="true"`, referenced by the input's `aria-activedescendant`) gets `accent-tint` plus a 3 px inset `focus` outline, so the highlight reads without color. Hover gets the tint only.

**Behavior.**
- "/" anywhere on the page focuses the field (ignored while typing in another field). Matching starts at 1 character, prefix and word-start matches first, case- and accent-insensitive; up to 5 towns and 3 sites.
- Highlighting a town outlines it on the map (`m-town-sel`) before it is opened; Enter or click opens `/towns/<fips>/` or `/sites/<id>/`.
- No matches: `div.ae-spot-none` — "No town or site matches “xyz”. Check the spelling, or browse all 29 towns." with the link.
- Phone (≤ 480 px): tapping the field opens the same list full screen in `div.ae-sheet` with a back button; rows grow to 64 px.
- Filter mode (`ae-spot-panel` absent): on list pages the same field filters the table below it live (see DataTable, rich variant).

**Server.** One endpoint, `/search/?q=` returning JSON for the panel; the page also works without JavaScript as a GET form to `/towns/?q=`.
