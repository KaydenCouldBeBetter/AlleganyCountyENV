# SiteHeader

The site header on every public and analyst page, in three role variants.

**Markup.** `header.ae-header` > `div.ae-header-inner` > `a.ae-brand` (site name + "Allegany County, NY") > `nav.ae-nav[aria-label="Main"]` (Map, Towns, Analyze for Analysts and above, Methods — always in this order and place, WCAG 3.2.3/3.2.6) > `div.ae-tools`.

- **Signed out:** Sign in link, Register button (`ae-btn--onbrand`).
- **Analyst:** bell (`button.ae-bell[aria-label="Notifications, N unread"]` + `span.ae-bell-count`, hidden when zero), account menu (name + role tag).
- **Steward / Admin:** a "Staff" link (shield icon) to `/staff/` before the bell.

**Phone (≤ 900 px).** Nav and account collapse behind `button.ae-menu-btn` ("Menu", `aria-expanded`); the bell stays visible. The opened menu is `nav.ae-mobile-nav`.

**Skip link.** `a.ae-skip href="#main"` ("Skip to main content") is the first element in `body`; it appears on focus over the header.

**Focus.** Inside the header the ring is `focus-on-brand` (amber), which reads on `brand`.
