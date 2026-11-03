# Breadcrumbs

Shows where a page sits — Home › Towns › Town › Site — and gives a one-click way back to the town.

**Markup.** `nav.ae-crumbs[aria-label="Breadcrumb"] > ol > li`; the last item is a `span[aria-current="page"]`. Separators come from CSS. Public site and town pages always show them; staff pages use Django admin's own `.breadcrumbs` bar (AdminChrome).
