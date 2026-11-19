---
id: st-c2bf
title: Limit the offsets map to WA with a mask and points for small sites
type: feature
epic: st-7690
priority: P1
depends_on: [st-fa90, st-48a2]
touches: [docs/research/framework-findings.md, site/README.md, site/offsets.js, tests/test_offsets_site.py]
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

## Implementation Plan

## Verified facts (worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-c2bf, HEAD 7cf0499)

- Story 3 is merged: `src/accu_tracker/export.py` writes `offset-points-<sha8>.geojson` (Point per offset, properties `offset_id`, `trend_class` only, EPSG:4326, same order as `offsets`) and `wa-boundary-<sha8>.geojson` (one feature, WA polygon/multipolygon, EPSG:4326, generalised). Both are optional manifest entries (`OFFSET_MAP_LOGICALS`); the boundary is skipped on its own when its source row or raw snapshot is missing. They are NOT in `OFFSET_LOGICALS`, so the page's data-file links stay as they are.
- Story 4 is merged: `site/offsets.js` already has `createHighlighter(view, layers)` (queries and highlights every layer in a list, remembers the first geometry for zoom), `offsetWhere`, and in `initMap` a `selectable` list (currently `[layer]`, with a "Story 5 adds the points layer" comment) used for the hit test `include`, the highlighter and the click handler. So story 5 only adds layers to that list.
- Current `initMap` (offsets.js ~1255): imports 4 SDK modules (`SDK_MODULES`), builds one GeoJSONLayer from a blob of `layerCollection(data.offsets)`, a Map with `layers: [layer]`, a MapView with `center: WA_CENTER, zoom: WA_ZOOM, spatialReference {wkid 3857}`, then `layer.when().then(() => view.goTo(layer.fullExtent))`.
- `loadOffsets` (offsets.js ~162) treats every entry of `OFFSET_FILES` as required (all-or-nothing) and fetches them all; `REQUIRED_UNFETCHED` holds `offset-trend-sensitivity`.
- Constraints that bite: `tests/test_offsets_site.py` bans `.remove(`, `.removeAll(`, `.removeMany(` in `site/offsets.js` (regex) and asserts the fake map's `mutations == []`, so all layers must be passed to the `Map` constructor in order, never added or removed afterwards. No `innerHTML` etc. `offsets.js` is a classic script with a UMD wrapper; new helpers must be added to the returned `Object.freeze({...})` list to be testable from node.
- Test fakes live in `tests/test_offsets_site.py`: `PAGE_HARNESS` (`newRecord`, `fakeSdk` with FakeLayer/FakeMap/FakeView whose `import` throws on an unknown module, `runPage`), `write_stub_export` (stub manifest and files), `stub_export` fixture, `offsets_export` fixture (real pipeline export; it has `offset-points` but no `wa-boundary` because no ABS row or snapshot is set up).
- Layer order decision: Map `layers: [mask, border, polygons, points]` (bottom to top). Mask and border are `GraphicsLayer`s holding one `Graphic` each (new modules `@arcgis/core/Graphic.js`, `@arcgis/core/layers/GraphicsLayer.js`; `SDK_MODULES` goes from 4 to 6). Polygons and points stay GeoJSONLayers, so `record.layers[0]` in existing tests remains the polygon layer and `record.layers[1]` is the points layer. `selectable = [polygons, points]` (polygons first so zoom-to-site fits the polygon, not the point).
- ArcGIS semantics: a layer is visible between `minScale` (zoomed-out limit) and `maxScale` (zoomed-in limit). Points visible only zoomed out of zoom 11 means `maxScale = 288000` (zoom 11 in Web Mercator is 591657527.59 / 2048 = 288895), `minScale` left 0.
- Web Mercator fit zoom: resolution at zoom z is 156543.03392804097 / 2^z metres per pixel (256 px tiles), so fit zoom for an extent of W by H metres in a P_w by P_h pixel view is `log2(156543.03392804097 / max(W / P_w, H / P_h))`. Use `constraints.snapToZoom = false` so the fractional fit zoom is honoured.
- Ring winding for ArcGIS polygons: outer rings clockwise, holes counter-clockwise (GeoJSON is the opposite), so the page re-orients rings. Clockwise test used everywhere: `sum over edges of (x2 - x1) * (y2 + y1) > 0`.

## Steps

1. Batch 1 (loader and pure helpers, no SDK glue): in `site/offsets.js` extend `OFFSET_FILES` with `points: "offset-points"` and `boundary: "wa-boundary"`, add `OPTIONAL_OFFSET_FILES = ["points", "boundary"]`; `loadOffsets` skips an absent optional entry, validates a present one's file name (unsafe name is a data error), fetches it, and on an HTTP failure of an optional file warns and leaves `data[key]` unset. Add exported pure helpers: constants (`POINTS_MAX_SCALE`, `POINT_SIZE`, `WA_MASK_FILL`, `WA_BORDER_COLOUR`, `WA_BORDER_WIDTH`, `MAP_FALLBACK_PX`, `FIT_RESOLUTION_0`), `pointRenderer`, `boundaryRings`, `ringBounds`, `mercator`, `waExtent`, `fitZoom`, `maskPolygon`, `maskSymbol`, `borderGeometry`, `borderSymbol`, `isClockwise`. In `tests/test_offsets_site.py` make `write_stub_export` write `offset-points` and `wa-boundary` files by default (`map_files=True` keyword), update the loader tests, and add node tests for each helper. Proves: optional files are fetched only when listed, unsafe names refused, 404 degrades; extent, fit zoom, mask ring counts, winding, fill and no outline are correct independent of the SDK.
2. Batch 2 (map integration and the five AC node tests): change `SDK_MODULES` (6 entries), rewrite `initMap` to build the four layers in order, the WA view (extent, constraints, snapToZoom false) or the fallback view (`WA_CENTER`/`WA_ZOOM`, no constraints, no mask), extend `selectable`, skip the polygon `goTo` when the WA extent is the opening view. Extend `fakeSdk` (Graphic, GraphicsLayer, handle layer field, `record.graphicsLayers`, view size option) and update the tests that pin one layer and four modules. Proves AC 1 to 5 (see tasks).
3. Batch 3 (docs, browser check, notes, gate): update `site/README.md`; browser-check with story 1's preview; record the check in story notes; run the full gate; commit.

## Tests and what they prove

- `test_load_offsets_reads_the_manifest_then_the_three_offsets_files` (updated): 6 fetches with the map files, 4 without.
- New loader tests: manifest without the two entries gives published true, 4 calls, no `points`/`boundary` keys; unsafe `offset-points` name raises mentioning `offset-points`; a listed but 404 `wa-boundary` leaves `data.boundary` undefined and does not throw.
- New helper tests: `waExtent` equals the Web Mercator bounds of the boundary's lon/lat bounds; `fitZoom` equals the formula; `maskPolygon` has 1 + N rings, first clockwise and strictly larger than the extent, the rest counter-clockwise; `maskSymbol` colour `[245,245,245,0.9]` and no outline; `borderSymbol` rgb 90,90,90 width 1; `pointRenderer` uses TREND_COLOURS per class, size 8 px.
- AC1 `test_map_layer_order_and_points_scale`: `record.maps[0].layers` titles bottom to top are mask, border, polygons, points; points `maxScale` is within 1 percent of the zoom 11 scale and is below the zoom 10 scale and above the zoom 12 scale; points renderer field `trend_class`; mask and border are GraphicsLayers.
- AC2 `test_view_constraints_fit_wa`: `view.constraints.geometry` deep-equals the expected extent computed in the test from the stub boundary, `minZoom` equals the formula for the fake container size, `snapToZoom` false, view `extent` equals the same extent, no `center`/`zoom`, no polygon `goTo`.
- AC3 `test_mask_geometry_and_symbol`: one outer ring plus one hole per WA exterior ring (stub boundary is a MultiPolygon of two parts, so 3 rings), fill `[245,245,245,0.9]`, outline null.
- AC4 `test_point_click_selects_and_highlights_both_layers`: a hit result on the points layer selects offset "12" (panel text) and `record.highlights` has two live handles, one per layer, both targeting `graphicFor("12")`.
- AC5 `test_page_without_map_files_draws_polygons_only`: stub export with `map_files=False`: status `map`, one GeoJSON layer, zero GraphicsLayers, `maps[0].layers.length == 1`, view `center` `[122.5,-25.5]` and `zoom` 4, no `constraints`, `goTo` 1, no map-notice, no thrown error. Also variants with only one of the two files present.
- Updated: `test_page_adds_the_offsets_layer_without_a_key`, `test_offsets_page_loads_the_pinned_sdk_then_config_then_offsets_js` (the static test needs no change unless it pins module count; verify), `test_map_click_selects_and_highlights_the_offset`, `test_two_quick_selections_leave_one_live_highlight`, `test_selection_made_before_the_map_is_highlighted_once_it_loads`, `test_page_reads_the_real_offsets_export` (call count now includes `offset-points`), `test_map_click_selects_the_offset`.
- AC6 is a browser check recorded in story notes (batch 3). AC7 is the full gate.

## Implementation Notes

- 2026-11-19T14:04:45.355Z: Browser check (Chrome, local preview of site/ on 127.0.0.1, 2026-11-19, no ArcGIS key so the basemap notice showed, as expected; the only console message was the 'Basemap unavailable: no-key' warning). DATA: the luminosity manifest (as_of 2026-10-20) has no offset-points, wa-boundary or offset-trend-sensitivity entry and holds pre-v2 flat/none classes, so I used THROWAWAY data built in the session scratchpad, not committed: the luminosity offsets, offset-trend and offset-overlap files; trend classes relabelled flat->no_clear_trend and none->not_tested; offset-points built as one point_on_surface per polygon (557 points) from that offsets file; wa-boundary from a fresh ABS snapshot (accu-tracker ingest abs-states --yes into a scratch data root) via accu_tracker.export._wa_boundary_collection; offset-trend-sensitivity entry faked as a copy of the offset-trend entry. No real export with the new files was used, and the local warehouse has no offsets marts. SEEN: (1) At the opening view WA fills the map, small sites show as 8 px points coloured by trend class (yellow, green, pink, grey), the area outside WA is greyed by the mask with a thin dark-grey WA border: yes. (2) Cannot pan or zoom off WA: FIRST RUN FAILED. With no basemap the view has no levels of detail (view.zoom is -1), so the SDK ignored constraints.minZoom and zoom-out (buttons, wheel) shrank WA to a speck. Fix in site/offsets.js: the same limit is also set as constraints.minScale (SCALE_0 / 2**fitZoom); test updated (tests/test_offsets_site.py). After the fix: repeated zoom-out clicks and 10-tick wheel zoom-out stay at the opening scale (21.55M, checked with view.goTo at 50x scale, which clamped back), and dragging far right, left, up and down (several drags each) never moves the WA extent past the map edge: yes. (3) Points swap for polygons: checked with view.goTo, the points layer is not suspended at 1:1.5M and 1:1M and is suspended at 1:250,000, polygons stay visible; layer order mask, border, polygons, points: yes. (4) Clicking a point (offset 255) selects it, fills the detail panel (type, part, bioregions, areas, trend, chart) and shows the cyan highlight on the point: yes. Highlight on a polygon was not exercised separately in the browser (covered by the node tests only). SDK accepted outline null on the mask, size 8px and width 1px: no console error and the symbols drew. NOT VERIFIED: behaviour with a basemap (no key available locally, so minZoom with real LODs was not exercised; minScale is set alongside it); a window resize after load; the mask at the real WA west/east edges beyond the padded frame (zoom-out is clamped so the frame edge is not reachable); narrow-screen layout. FRAMEWORK: the geospatial-framework P-313 (state CRS of web map) and crs-guard reasoning applied to the 4326 data / 3857 view / degree-padded mask; a dated st-c2bf row was added to docs/research/framework-findings.md (nothing to correct in the code from crs-guard).
- 2026-11-19T14:14:20.883Z: build-flow batches 1-2 reviewed clean (pytest 1581 passed, 1 skipped); batch 3 docs and browser check done, run returned blocked only on who commits. Orchestrator accepted the minScale constraint (minZoom is ignored without basemap LODs). story done gates are the final verification.
