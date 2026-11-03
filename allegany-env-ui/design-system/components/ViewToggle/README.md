# ViewToggle

The Map/Table and Chart/Table switch (and other two-way view switches such as Raw counts / Per km²).

**Markup.** `div.ae-seg[role=group][aria-label]` > two `button[aria-pressed]`, each with icon and word. The pressed button is filled `brand` with `on-brand` text. The focus ring is drawn inset so the group's clipping never hides it.

**Rule.** Every map and every chart has one, and the Table view shows the same data — that table is the text alternative (NFR-A2). The choice is kept in the URL (`?view=table`).
