# Contrast

Every text/ground pair, control boundary, focus ring, chart line and map mark the system uses, with its WCAG 2.x contrast ratio. Thresholds: 4.5:1 for text (3:1 for text 24 px+ or 19 px bold), 3:1 for control boundaries, focus indicators, chart lines and map marks (WCAG 1.4.3, 1.4.11, 2.4.7). All pairs pass. Disabled controls are exempt (1.4.3) but kept legible.

| Kind | Pair | Ratio | Needs | Result |
|---|---|---|---|---|
| Text | `ink` on `surface` | 15.92:1 | 4.5:1 | Pass |
| Text | `ink` on `surface-alt` | 14.41:1 | 4.5:1 | Pass |
| Text | `ink` on `surface-tint` | 13.59:1 | 4.5:1 | Pass |
| Text | `ink` on `accent-tint` | 13.85:1 | 4.5:1 | Pass |
| Text | `ink` on `success-tint` | 13.96:1 | 4.5:1 | Pass |
| Text | `ink` on `warning-tint` | 14.43:1 | 4.5:1 | Pass |
| Text | `ink` on `danger-tint` | 13.87:1 | 4.5:1 | Pass |
| Text | `ink` on `map-land` | 13.87:1 | 4.5:1 | Pass |
| Text | `ink-muted` on `surface` | 7.52:1 | 4.5:1 | Pass |
| Text | `ink-muted` on `surface-alt` | 6.81:1 | 4.5:1 | Pass |
| Text | `ink-muted` on `surface-tint` | 6.42:1 | 4.5:1 | Pass |
| Text | `ink-muted` on `map-land` | 6.56:1 | 4.5:1 | Pass |
| Text | `ink-muted` on `chart-band` | 5.86:1 | 4.5:1 | Pass |
| Text | `accent` on `surface` | 6.44:1 | 4.5:1 | Pass |
| Text | `accent` on `surface-alt` | 5.83:1 | 4.5:1 | Pass |
| Text | `accent` on `surface-tint` | 5.49:1 | 4.5:1 | Pass |
| Text | `accent` on `accent-tint` | 5.60:1 | 4.5:1 | Pass |
| Text | `accent-hover` on `surface` | 8.93:1 | 4.5:1 | Pass |
| Text | `accent-hover` on `accent-tint` | 7.77:1 | 4.5:1 | Pass |
| Text | `on-accent` on `accent` | 6.44:1 | 4.5:1 | Pass |
| Text | `on-accent` on `accent-hover` | 8.93:1 | 4.5:1 | Pass |
| Text | `on-brand` on `brand` | 10.75:1 | 4.5:1 | Pass |
| Text | `on-brand-muted` on `brand` | 7.49:1 | 4.5:1 | Pass |
| Text | `on-brand` on `brand-strong` | 14.24:1 | 4.5:1 | Pass |
| Text | `on-danger` on `danger` | 6.57:1 | 4.5:1 | Pass |
| Text | `on-danger` on `danger-hover` | 8.96:1 | 4.5:1 | Pass |
| Text | `success` on `success-tint` | 5.73:1 | 4.5:1 | Pass |
| Text | `success` on `surface` | 6.53:1 | 4.5:1 | Pass |
| Text | `warning` on `warning-tint` | 6.72:1 | 4.5:1 | Pass |
| Text | `warning` on `surface` | 7.41:1 | 4.5:1 | Pass |
| Text | `danger` on `surface` | 6.57:1 | 4.5:1 | Pass |
| Text | `danger` on `danger-tint` | 5.73:1 | 4.5:1 | Pass |
| Text | `danger` on `surface-alt` | 5.95:1 | 4.5:1 | Pass |
| Text | `ink` on `focus-on-brand` (bell count) | 9.60:1 | 4.5:1 | Pass |
| Text (disabled, exempt) | `disabled-ink` on `disabled-bg` | 4.56:1 | — | n/a |
| Control boundary | `border-strong` on `surface` | 4.58:1 | 3:1 | Pass |
| Control boundary | `border-strong` on `surface-alt` | 4.15:1 | 3:1 | Pass |
| Control boundary | `accent` on `surface` (secondary button, checked box) | 6.44:1 | 3:1 | Pass |
| Control boundary | `danger` on `surface` (invalid field) | 6.57:1 | 3:1 | Pass |
| Badge border | `warning-mark` on `warning-tint` | 4.50:1 | 3:1 | Pass |
| Badge border | `success` on `success-tint` | 5.73:1 | 3:1 | Pass |
| Focus ring | `focus` on `surface` | 6.44:1 | 3:1 | Pass |
| Focus ring | `focus` on `surface-alt` | 5.83:1 | 3:1 | Pass |
| Focus ring | `focus` on `accent-tint` | 5.60:1 | 3:1 | Pass |
| Focus ring | `focus` on `surface-tint` | 5.49:1 | 3:1 | Pass |
| Focus ring | `focus-on-brand` on `brand` (headers) | 6.48:1 | 3:1 | Pass |
| Chart line | `chart-series-1` on `surface` | 6.44:1 | 3:1 | Pass |
| Chart line | `chart-series-2` on `surface` | 4.96:1 | 3:1 | Pass |
| Chart line | `chart-series-3` on `surface` | 10.75:1 | 3:1 | Pass |
| Chart line | `chart-series-4` on `surface` | 7.97:1 | 3:1 | Pass |
| Chart line | `chart-series-5` on `surface` | 15.92:1 | 3:1 | Pass |
| Chart line | `chart-standard` on `surface` | 6.57:1 | 3:1 | Pass |
| Chart line | `chart-band-edge` on `surface` | 4.40:1 | 3:1 | Pass |
| Chart mark | `warning-mark` provisional point on `surface` | 4.96:1 | 3:1 | Pass |
| Chart text | `chart-axis` ticks and titles on `surface` | 7.52:1 | 4.5:1 | Pass |
| Map mark | `map-boundary` on `map-land` | 5.21:1 | 3:1 | Pass |
| Map mark | `marker-monitor` on `map-land` | 5.61:1 | 3:1 | Pass |
| Map mark | `marker-gage` on `map-land` | 7.78:1 | 3:1 | Pass |
| Map mark | `marker-well` on `map-land` | 10.85:1 | 3:1 | Pass |
| Map mark | `marker-spill` on `map-land` | 5.73:1 | 3:1 | Pass |
| Map mark | `marker-remediation` on `map-land` | 6.95:1 | 3:1 | Pass |

Not allowed: `focus-on-brand` on `surface` (1.66:1) — the amber ring is for brand grounds only. `chart-band-edge` is never used for text (4.40:1); band labels use `ink-muted`.
