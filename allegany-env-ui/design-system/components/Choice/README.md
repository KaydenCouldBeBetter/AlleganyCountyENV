# Choice

Checkbox, radio and toggle (switch) controls.

**Markup.** Wrap each in `label.ae-check` with the input first: `<label class="ae-check"><input type="checkbox" class="ae-checkbox"> Oil and gas wells</label>`. Group related options in `fieldset.ae-fieldset` with a `legend`. The toggle is `<button class="ae-toggle" role="switch" aria-checked="true">` containing `span.ae-toggle-track`, the label, and `span.ae-toggle-state` ("On"/"Off") so state is never color alone.

**When.** Checkboxes for independent options (map layers, filter values). Radios for one-of-few (Monthly / Annual). Toggle only for a setting that applies immediately without a submit: "Include provisional data".

**Targets.** The label is part of the target; rows are 24 px minimum and 44 px at phone width. The toggle track is squared (`radius-sm`), not a pill.
