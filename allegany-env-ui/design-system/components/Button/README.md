# Button

Buttons start an action on the page: Export CSV, Run analysis, Save, Reject. Links that only navigate are `<a>` elements, not buttons.

**Markup.** `<button class="ae-btn ae-btn--primary">Export CSV</button>`. Variants: `ae-btn--primary` (one per view: the main action), `ae-btn--secondary` (other actions, Cancel), `ae-btn--danger` (Reject, Run restore never exists), `ae-btn--link` (low-emphasis actions inline with text). Size `ae-btn--sm` (32 px) only in dense toolbars. An `<a class="ae-btn …">` may look like a button when it navigates.

**States.** Hover darkens (`accent-hover`, `danger-hover`) or tints (`accent-tint`). Focus is the 3 px `focus` ring at a 2 px offset. Disabled uses `disabled-bg` and `disabled-ink`; prefer hiding actions the role can't take over disabling them, and when a button is disabled say why in text next to it.

**Do.** Label with a verb and the object ("Validate 12 observations"). Put Cancel to the left of the primary action in dialogs and to the right of Save in Django change forms (Django's order). Give a busy button the text "Saving…" and `aria-disabled="true"`.

**Don't.** Use pill shapes, gradients, or icons without text (except the icon buttons in MapFrame, Modal and SiteHeader, which carry `aria-label`).
