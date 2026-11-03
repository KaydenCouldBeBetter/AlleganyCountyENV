# DataTable

The one table pattern for every list and result, and the table alternative to every map and chart.

**Markup.** `div.ae-table-wrap` (scrolls sideways inside itself; the page never does) > `table.ae-table` with a `caption` (visible or `ae-visually-hidden`), `th[scope=col]`. Sortable headers hold `button.ae-sort` and the `th` carries `aria-sort`. Numbers: `td.ae-num` / `th.ae-num` — right-aligned tabular figures, unit in the header ("Area (km²)"). Codes (FIPS, USGS numbers) in `td.ae-code`. Row selection: first column `td.ae-select-cell` with a checkbox labelled "Select <row name>"; selected rows get `tr.is-selected`. Totals go in `tfoot`.

**Behavior.** The first column is sticky so rows keep their names while scrolling sideways. Sorting and paging are server-side links that keep filters in the URL. Above the table, `div.ae-table-meta` says how many rows and offers Export CSV.

**Rich variant (decision D45).** Lists whose rows are towns or sites (the home Table view, the Towns page, sites lists in Analyst tools) use `table.ae-table.ae-table--rich`, styled like Spotlight results: uppercase 12 px header labels, 56 px rows, the first cell `div.ae-cell-main` with the Spotlight icon tile (`span.ae-spot-ico`), the name as a 16 px link and a caption line (FIPS · area), numbers at 15 px semibold with muted units (`span.ae-unit`), and a row hover tint. Above it, `div.ae-table-tools` holds a Spotlight field in filter mode ("Filter towns", `/` shortcut) that narrows the rows live and writes `?q=` to the URL. At phone width the icon tile hides and the table scrolls sideways with the town column fixed. Data-entry and staff tables keep the plain variant.
