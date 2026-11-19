---
id: st-c2bf
title: Limit the offsets map to WA with a mask and points for small sites
type: feature
epic: st-7690
priority: P1
depends_on: [st-fa90, st-48a2]
touches: [site/**, tests/test_offsets_site.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 5 of the offsets page v2 epic. Findings F3 (WA only) and F5 (most sites smaller than a pixel at the opening view). Design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 3, first three bullets. Uses the `offset-points` and `wa-boundary` export files from story 3 and the multi-layer hit test from story 4.

In `site/offsets.js`:
- Read `offset-points` and `wa-boundary` from the manifest (extend `OFFSET_FILES`, offsets.js:17-21, and the manifest check).
- Points layer: a GeoJSONLayer from `offset-points`, drawn above the polygons, 8 px markers coloured by `trend_class` with the same renderer colours, visible only below zoom 11 (`maxScale` for about 1:288,000). Clicking a point selects its offset (story 4's `select`), and the highlight shows on both layers.
- WA only: `view.constraints` with `geometry` set to the WA extent (from the boundary's extent) and `minZoom` the zoom that fits WA; the opening view fits WA.
- Mask: a polygon built in the page from `wa-boundary`, an outer ring around the constraint extent with the WA rings as holes, in a graphics or feature layer above the base map and below the offsets: fill #F5F5F5 at 90% opacity, no outline. WA border: 1 px line in rgb(90, 90, 90).
- If `offset-points` or `wa-boundary` is missing from the manifest, the page still draws the polygons and opens on today's `WA_CENTER`/`WA_ZOOM`, without a mask.

Update the tests that pin one layer and four SDK modules (`test_page_adds_the_offsets_layer_without_a_key`, `test_offsets_page_loads_the_pinned_sdk_then_config_then_offsets_js`, the fake SDK's module allowlist). Check in a browser with story 1's preview.

## Acceptance Criteria

- [ ] A node test asserts the map holds, bottom to top, the mask, the WA border, the polygons and the points, and the points layer's `maxScale` corresponds to zoom 11
- [ ] A node test asserts `view.constraints.geometry` equals the WA boundary extent and `minZoom` is set
- [ ] A node test asserts the mask geometry has one outer ring plus one hole per WA ring, fill rgba(245, 245, 245, 0.9), and no outline
- [ ] A node test clicks a point hit and asserts the offset is selected and highlighted on both layers
- [ ] A node test with a manifest lacking `offset-points` and `wa-boundary` asserts one offsets layer, no mask, and no thrown error
- [ ] Story notes record a browser check that the map cannot pan off WA and that small sites show as points at the opening view
- [ ] pytest -q passes
