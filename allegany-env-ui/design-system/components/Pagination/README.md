# Pagination

Pages through long result tables (25 or 50 rows). Always says what range is shown ("Showing 26–50 of 288 exceedances"). Page links keep every filter in the query string. Current page: `brand` fill with `aria-current="page"`. Staff change lists use Django's own `.paginator` (AdminChrome).
