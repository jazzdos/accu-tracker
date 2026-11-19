---
id: st-832b
title: Set offsets colours and add the base map switch and context layers
type: feature
epic: st-7690
priority: P2
depends_on: [st-c2bf]
touches: [site/**, data/SOURCES.md, src/accu_tracker/preflip.py, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 6 of the offsets page v2 epic. Findings F2 (colours) and F4 (base map with terrain and land type). Design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 3, last three bullets; section 5 for the ACCU page (unchanged).

Colours (offsets page only, its own swatch classes; the ACCU page and `site/dashboard.js` keep theirs):
- Fill opacity 0.9. Rising #009E73, falling #CC79A7. No clear trend: a light neutral fill with a darker outline. Not tested: outline only. Pick the two neutrals with the dataviz skill's colour validator against the `arcgis/light-gray`, `arcgis/hillshade/light` and `arcgis/imagery` base maps, and record the validator output in the story notes. JS constants (`TREND_COLOURS`, offsets.js:24-29) and CSS swatches (style.css:118-132) stay in step; `test_offsets_trend_colours_and_labels_in_source` checks that.
- The legend shows the four classes with counts and one line on the rule (Mann-Kendall p < 0.10, at least 4 fitted years) and shows the V2 sensitivity table from story 2's export in the method section.

Base map switch: `arcgis/light-gray` at load; a control switches to `arcgis/hillshade/light`, `arcgis/terrain` and `arcgis/imagery`. Without an API key the switch is hidden and today's no-basemap behaviour holds. Keep the default attribution widget. The Esri free plan allows 2 million basemap tiles a month and blocks past it (`docs/plans/2026-10-30-stage-2-design.md:95`).

Context layers, switchable, off at load, loaded live from the custodians' map services (the URLs are in the review plan's survey table, `docs/plans/2026-11-19-offsets-map-review-plan.md`, near "Conservation estate, WA"): Mining Tenements DMIRS-003 (CC BY 4.0), DBCA Legislated Lands and Waters DBCA-011 (CC BY-NC 4.0), DEA Land Cover (CC BY 4.0). Before adding each, confirm the licence on the service or its catalogue record and record it; stop and park the story if a licence differs from the design. Each gets a `data/SOURCES.md` row (live service, no fetch: say so in Notes), a footer credit, and an `OFFSETS_ATTRIBUTIONS` entry. The layer switch has keyboard access and visible labels.

## Acceptance Criteria

- [ ] `TREND_COLOURS` and the offsets `.swatch-*` CSS match for all four classes; rising is rgb(0, 158, 115) and falling rgb(204, 121, 167); fill alpha is 0.9; the ACCU swatch test `test_swatch_css_matches_the_trend_colours` passes unchanged
- [ ] Story notes contain the colour validator output for the chosen neutrals against the three base maps
- [ ] A node test with an API key set asserts the base map is `arcgis/light-gray` at load and the switch offers exactly the four styles; a node test without a key asserts no switch and `basemapId` null
- [ ] A node test asserts the three context layers exist, are not visible at load, and become visible when their toggles are checked
- [ ] `data/SOURCES.md` has rows for DMIRS-003, DBCA-011 and DEA Land Cover; `accu-tracker preflip` requires their credit strings in `offsets.html` and the page carries them
- [ ] The legend renders the rule line and the sensitivity table from the manifest's sensitivity file; a node test asserts both
- [ ] pytest -q passes
