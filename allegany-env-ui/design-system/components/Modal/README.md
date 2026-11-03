# Modal

A dialog for a short, focused task that must be finished or cancelled: save a comparison, confirm an export.

**Markup.** Use the native `<dialog>` element (`showModal()`), styled as `div.ae-modal` inside `div.ae-scrim`: head (`h2` + close `button.ae-icon-btn[aria-label="Close"]`), body, foot (Cancel then primary). `aria-labelledby` points at the title.

**Behavior.** Focus moves to the first field (or the title), is trapped inside, and returns to the opener on close. Esc and Cancel close without saving. The scrim is a flat `scrim` color: no blur. At phone width the foot stacks full-width buttons with the primary on top.

**Don't.** Open a dialog from a dialog, or use one for long forms (use a page).
