# Banner

Page-level messages: info, success, warning, error — and the disclaimer strip.

**Markup.** `div.ae-banner.ae-banner--{info|success|warning|error}` > icon + `div` (`strong` title, then one or two sentences) + optional dismiss `button.ae-icon-btn[aria-label="Dismiss"]`. Use `role="status"` for info/success/warning, `role="alert"` for errors. Django messages map: `messages.info/success/warning/error`.

**Disclaimer.** `div.ae-disclaimer` carries the exact text "Indicative only: shows proximity and screening comparisons, not cause." and a link to Methods. It sits under the page title on every town, analysis and exceedance page.

**Writing.** Title says what happened; the sentence says why and what to do next. Errors never apologize and always name a fix.

**Don't.** Use a colored left border stripe, or rely on color: every banner has its icon and a bold title.
