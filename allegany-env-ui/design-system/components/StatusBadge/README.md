# StatusBadge

One badge pattern for every status, always icon + word + color.

**Markup.** `<span class="ae-badge ae-badge--provisional"><svg class="ae-icon">…clock…</svg>Provisional</span>`.

| Badge | Class | Icon | Meaning |
|---|---|---|---|
| Validated | `ae-badge--validated` | circle-check | Reviewed by a Steward; shown to the public |
| Provisional | `ae-badge--provisional` (dashed border) | clock | Not yet reviewed; Analysts and above only |
| Rejected | `ae-badge--rejected` | circle-x | Excluded from analyses; Stewards of that locality and Admins only |
| Meets standard | `ae-badge--meets` | circle-check | Latest value within the limit |
| Exceeds standard | `ae-badge--exceeds` (solid) | triangle-alert | Screening comparison above (or below, for minimums) the limit |
| No standard | `ae-badge--nostd` | circle-minus | No standard applies; percentiles shown instead |

Exceeds is the only solid badge, so it stands out by lightness as well as hue (safe for red–green color blindness). Meets and Validated share a look on purpose: both are "fine".
