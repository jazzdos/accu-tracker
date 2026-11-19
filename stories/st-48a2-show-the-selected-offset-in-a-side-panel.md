---
id: st-48a2
title: Show the selected offset in a side panel with highlight and NDVI chart
type: feature
epic: st-7690
priority: P1
complexity: hard
depends_on: [st-26c2]
touches: [site/**, tests/test_offsets_site.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 4 of the offsets page v2 epic. Fixes finding F1 ("clicking a site brings up no information"): on 2026-11-19 the click selected the offset, but the detail was written below the fold and the map showed no highlight. Design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 4 (D7, D8).

In `site/offsets.html`, `site/offsets.js` and `site/style.css`:
- Layout: on a wide screen the map and a detail panel share a row (map about two thirds), the panel at the map's height (`.map` is `clamp(320px, 60vh, 640px)`, style.css:86-90) and scrolling on its own; on a narrow screen the panel sits under the map and `scrollIntoView` brings it into view on selection.
- Selection: a click on a polygon (or a point, once story 5 adds them; keep the hit test over a list of layers), or on an id in the offsets table, calls `select`. Highlight the selected feature with the SDK's `layerView.highlight` and clear the previous handle. A "Zoom to site" button calls `view.goTo` on the selected feature's geometry. A click on empty map keeps the selection.
- Panel: the existing detail fields (`renderDetail`, offsets.js:522-551) plus `mk_p_value` and `fitted_years` from story 2, then an inline SVG chart of NDVI median by year built from the `offset-trend` rows: fitted years filled, excluded years (before the decision year or under 3 observations; the rule in the dbt `in_window` CTE) hollow grey, the Theil-Sen line over fitted years with intercept = median(y - slope * x) computed in the page, and a dashed vertical line at the decision year. Caption: slope per year, p-value, number of fitted years. The SVG has `<title>` and `<desc>`; the NDVI table stays under it. No chart library; build nodes with `createElementNS`, not `innerHTML` (the existing test bans `innerHTML`).
- Trust cues: as-of date and the imagery window (1 August to 31 October, 2017 to 2026) in the header; links to the published data files from the manifest in the data section; a plain statement that NDVI shows greenness, not species, condition or cause, and that a trend flags change, not why.

The JS tests run under node with a fake document and fake SDK (`tests/test_offsets_site.py:655-770`); extend the fakes for `highlight`, `goTo` with a geometry and `createElementNS`. Check the page in a browser with real data via story 1's preview and record what was checked in the story notes. Follow the dataviz skill for the chart.

## Acceptance Criteria

- [ ] A node test clicks a polygon hit and asserts the panel fills, `highlight` is called once with that feature, and a second selection removes the first highlight handle
- [ ] A node test clicks an id in the offsets table and asserts the same selection and highlight
- [ ] A node test clicks "Zoom to site" and asserts `view.goTo` is called with the selected feature's geometry
- [ ] A node test renders the chart for a fixture offset and asserts the count of filled points equals `fitted_years`, hollow points equal the remaining rows, one fit line and one decision-year line exist, and the caption text contains the slope, the p-value and the year count
- [ ] A test recomputes the fit-line intercept in Python from the fixture rows and matches the page's value within 1e-9
- [ ] `site/offsets.html` contains the as-of element, the imagery window text, the NDVI limits statement and a data-files list; `OFFSET_PAGE_IDS` and its test are updated
- [ ] `grep -n innerHTML site/offsets.js` returns nothing
- [ ] Story notes record a browser check at 1280 px and 390 px widths against real data
- [ ] pytest -q passes
