# SkipLink

"Skip to main content" — the first focusable element on every page (WCAG 2.4.1). Hidden off-screen until focused, then shown over the header's top-left corner. Targets `<main id="main" tabindex="-1">`. Admin pages use Django's own `#content` target with the same styling.
