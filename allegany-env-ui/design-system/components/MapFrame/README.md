# MapFrame

The frame around every Leaflet map: zoom buttons top-left, legend top-right, scale bottom-left, attribution bottom-right.

**Markup.** `div.ae-map` (set its height) holding the Leaflet container, `div.ae-map-zoom` (Leaflet's zoom control restyled), `div.ae-map-legend` (one `div.ae-legend-item` per visible layer: symbol + name), `div.ae-map-scale`, `div.ae-map-attrib` with "© OpenStreetMap contributors" linked to the copyright page. Popups use `div.ae-popup`.

**Symbols.** Shape and color both differ: circle = water-quality site (`marker-monitor`), triangle = stream gage (`marker-gage`), hollow circle with dot = groundwater well, diamond = oil and gas well (`marker-well`), inverted triangle = spill, square = cleanup site; each with a 2 px `surface` ring. Town outlines dashed `map-boundary`; the selected town 3 px `accent`.

**Accessibility.** Zoom buttons are real buttons (no drag needed, WCAG 2.5.7). Markers are keyboard-focusable and open the same popup on Enter. Every map sits next to a ViewToggle whose Table view lists the same features (NFR-A2). The placeholder art here is schematic; the build uses TIGER/Line boundaries over OSM tiles.
