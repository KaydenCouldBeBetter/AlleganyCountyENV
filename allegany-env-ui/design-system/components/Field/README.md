# Field

A labelled input: text, select, date, or number with a unit suffix, with optional help text and error text.

**Markup.** `div.ae-field` > `label.ae-label` (always visible; `span.ae-req` marks required, `span.ae-opt` "(optional)") > `span.ae-help` (instructions, BEFORE the input) > `p.ae-error-text` (only when invalid, with the alert icon) > the control. Controls: `input.ae-input`, `div.ae-select-wrap` > `select.ae-select` + chevron icon, `input.ae-input[type=date]`, and `div.ae-input-group` > `input.ae-input` + `span.ae-suffix` for numbers with units (right-aligned, tabular).

**Errors.** Add `is-invalid` and `aria-invalid="true"`, point `aria-describedby` at the error text, and say what is wrong and how to fix it. Forms with more than three fields show `div.ae-error-summary` at the top, linking to each field. Never clear what the person typed.

**Django.** Render with a custom form template so labels, help and errors land in this order; staff pages use Django admin's own `form-row` markup (AdminChrome).

**Don't.** Use placeholder-only labels, put help text after the input, or hide units.
