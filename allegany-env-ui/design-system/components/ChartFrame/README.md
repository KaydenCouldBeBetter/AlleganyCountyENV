# ChartFrame

The frame around every Chart.js chart: title + Chart/Table toggle, a text legend, the plot, a source caption.

**Markup.** `figure.ae-chart` > `div.ae-chart-head` (h3 + ViewToggle) > `ul.ae-chart-legend` > `div.ae-chart-plot` (the `<canvas>`; scrolls sideways under 320 px) > `figcaption` (source, retrieval date).

**Chart.js settings.** Fonts `--font-sans` 12 px, tick color `chart-axis`, grid `chart-grid`. Series: `chart-series-1` solid with circle points; `-2` dashed `[7,4]` with squares; `-3` dotted `[2,3]` with triangles; `-4` dash-dot with diamonds; `-5` long dash with crosses — line style and point shape always vary with color. Standard: annotation line `chart-standard`, dash `[6,4]`, label at the right end with comparator and value ("Min 5.0"); its citation is in the legend. Percentile band: fill between p10 and p90 datasets in `chart-band`, edges dotted `chart-band-edge`, labelled "p10"/"p90". Provisional points: hollow, 2 px `warning-mark` ring. Points beyond the standard: filled `danger`, 5 px.

**Accessibility.** Axis titles always include units. The canvas has an `aria-label` summarizing the finding; the Table view is the full alternative.
