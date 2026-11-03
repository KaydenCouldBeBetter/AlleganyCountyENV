# FilterBar

Filters for a result list, with the active filters echoed as removable chips.

**Markup.** `form.ae-filterbar[method=get]` holding `div.ae-field`s and an Apply button — a GET form, so every filter lives in a shareable URL. Below it, `div.ae-chips`: a label, one `span.ae-chip` per active filter ("Town: **Alfred**") with `button.ae-chip-x[aria-label="Remove filter Town: Alfred"]`, and a "Clear all" link button. Removing a chip is a link to the same URL without that parameter.

**Phone.** Fields stack full width; chips wrap; chip remove targets grow to 40 px.
