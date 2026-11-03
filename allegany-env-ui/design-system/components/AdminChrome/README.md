# AdminChrome

Django's admin site, restyled — not redesigned. Every part maps to a real admin template block, so the coding session overrides `admin/base_site.html` and adds this stylesheet; no custom layouts.

| Part | Django element | Notes |
|---|---|---|
| Header | `#header`, `#branding`, `#user-tools` | site_header "Allegany Env — Staff"; role shown next to it; Log out is Django 5's POST form button |
| Breadcrumbs | `.breadcrumbs` | `surface-alt` bar |
| Navigation sidebar | `#nav-sidebar` (`enable_nav_sidebar`) | only models the role may see; current model has a `brand` inset rule and `surface-tint` |
| Messages | `ul.messagelist > li.success/.warning/.error/.info` | icon added in the template override |
| Change list | `#changelist`, `#toolbar` (search), `.actions` (dropdown + Go + counter), `#result_list`, `.paginator` | status column renders StatusBadge |
| Filter sidebar | `#changelist-filter` | selected filter bold on `surface-tint`; "Clear all filters" link |
| Change form | `fieldset.module.aligned`, `.form-row`, `.errornote`, `.errorlist`, `.submit-row`, inline groups | Save (default) / Save and add another / Save and continue editing; Delete link hidden for observations |

**Django CSS variables.** Also set admin's own variables in `admin/base_site.html` so untouched widgets follow the tokens: `--primary: var(--brand)`, `--secondary: var(--brand-strong)`, `--accent: var(--focus-on-brand)`, `--primary-fg: var(--on-brand)`, `--body-fg: var(--ink)`, `--body-bg: var(--surface)`, `--body-quiet-color: var(--ink-muted)`, `--link-fg: var(--accent)`, `--link-hover-color: var(--accent-hover)`, `--header-bg: var(--brand)`, `--header-color: var(--on-brand-muted)`, `--header-link-color: var(--on-brand)`, `--breadcrumbs-bg: var(--surface-alt)`, `--breadcrumbs-fg: var(--ink-muted)`, `--breadcrumbs-link-fg: var(--accent)`, `--hairline-color: var(--border)`, `--border-color: var(--border-strong)`, `--error-fg: var(--danger)`, `--message-success-bg: var(--success-tint)`, `--message-warning-bg: var(--warning-tint)`, `--message-error-bg: var(--danger-tint)`, `--darkened-bg: var(--surface-alt)`, `--selected-bg: var(--surface-tint)`, `--selected-row: var(--accent-tint)`, `--button-bg: var(--accent)`, `--button-hover-bg: var(--accent-hover)`, `--default-button-bg: var(--accent)`, `--delete-button-bg: var(--danger)`, `--font-family-primary: var(--font-sans)`. Force the light theme (`color-scheme: light`; ship no dark overrides) until a dark theme exists in the tokens.

**Phone.** Django's responsive admin: the sidebar collapses behind its toggle, the filter sidebar moves above the results, form rows stack, Save buttons go full width.
