# Tabs

Switches between sibling views of the same subject: the four analysis tools, or Chart / Details on a site page.

**Markup.** For views that are separate URLs (the Analyze hub), use links: `nav.ae-tabs` > `a.ae-tab` with `aria-current="page"` on the current one, so filters stay in shareable URLs. For in-page panels use the ARIA tabs pattern (`role="tablist"`, `button.ae-tab[role=tab][aria-selected]`) with arrow-key movement.

**Look.** Current tab: `ink` text with a 3 px `accent` underline. Others: `ink-muted`, underlined in `border-strong` on hover. At phone width the row scrolls inside itself.
