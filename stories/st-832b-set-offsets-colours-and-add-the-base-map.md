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
parked_complexity: routine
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

## Implementation Plan

## Verified state of the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-832b)

- `TREND_COLOURS` (site/offsets.js:32-37) already has rising [0,158,115] and falling [204,121,167]. Remaining colour work: fill alpha 0.55 -> 0.9 (`fill()` offsets.js:259, `marker()` :281), pick two neutrals (no_clear_trend currently yellow 240,228,66; not_tested grey 94,114,128), not_tested becomes outline only. CSS `.swatch-offset-*` is at style.css:~118-132. `test_offsets_trend_colours_and_labels_in_source` (tests/test_offsets_site.py:635) pins the old yellow/grey and the `Object.freeze([r, g, b])` regex; `css_rgb` (tests/test_site.py:1683) reads `background: rgb(r g b)`. ACCU test `test_swatch_css_matches_the_trend_colours` reads dashboard.js and `.swatch-<cls>` (not `swatch-offset-*`) and must not change.
- Legend (offsets.js `legendItems`/`renderLegend`, ~447-490) already has four classes with counts and the Mann-Kendall wording per item, but no single rule line. Test `test_legend_names_four_classes_with_counts` (tests/test_offsets_site.py:1475).
- The sensitivity file `offset-trend-sensitivity` (rows `{method, parameter, trend_class, offset_count}`; methods `mann_kendall` at alphas 0.05/0.10/0.20 with classes rising/falling/no_clear_trend/not_tested, and `slope_cutoff` at 0.003/0.005/0.0075/0.01 with classes rising/falling/flat/none; from `fct_offset_trend_sensitivity.sql`, export.py:253) is required in the manifest by offsets.js (`REQUIRED_UNFETCHED`, :29) but NOT fetched. Story 6 must fetch and render it. The test stub export (tests/test_offsets_site.py:325) writes `[]` for it, so tests need real rows.
- Base map: `BASEMAP = "arcgis/light-gray"` used only when a key exists (`initMap`, :1494); no switch exists. `watchBasemap` (:1362) reports a blocked basemap once. SDK_MODULES has 6 entries and tests assert `len(imports) == 6`, `mutations == []` (nothing added or removed after construction), and `record.maps[0].layers[2] === layer` (mask, border, polygons, points order). offsets.js source tests ban `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, any `.remove(`/`.removeAll(`/`.removeMany(` call, and the regex `\bui\s*[.:]`.
- Fake DOM in tests/test_site.py `FakeElement` supports append/replaceChildren/setAttribute/addEventListener/hidden/textContent; `fire(el, name)` invokes listeners. New element ids must be added to `OFFSET_PAGE_IDS` (tests/test_offsets_site.py:43).
- preflip: `OFFSETS_ATTRIBUTIONS` at src/accu_tracker/preflip.py:41; `check_attributions` requires each string in the rendered text of offsets.html. tests/test_preflip.py (`test_offsets_attributions_constants`, parametrised `test_offsets_page_missing_a_credit_fails`, `make_offsets_page` helper) must be extended.
- data/SOURCES.md has the ABS row (live-service style, "n/a (no fetch yet...)") as the model for the new rows. `tests/test_sources_notes.py` reads rows by `sources.read_rows`.
- Service facts checked on 2026-11-19 (planner): SLIP `Industry_and_Mining/MapServer/3` is "Mining Tenements (DMIRS-003)", polygons, copyrightText "SLIP / DMIRS", no licence text on the service; SLIP `Property_and_Planning/MapServer/15` is "DBCA - Legislated Lands and Waters (DBCA-011)", copyrightText "Department of Biodiversity, Conservation and Attractions", no licence text on the service; DEA WMS `https://ows.dea.ga.gov.au/` lists layer `ga_ls_landcover_c3` (DEA Land Cover Collection 3 Calendar Year, Landsat). Licences are therefore NOT yet confirmed on the services; the catalogue records (data.wa.gov.au for DMIRS-003 and DBCA-011, the DEA product page for land cover) must be read. If any licence differs from the design (CC BY 4.0, CC BY-NC 4.0, CC BY 4.0) the story is parked.

## Steps

1. Gate (batch 1): confirm the three licences from the catalogue records, run the dataviz colour validator for candidate neutrals against light-gray, hillshade/light and imagery, and write both results into the story file `stories/st-832b-set-offsets-colours-and-add-the-base-map.md` under a `## Notes` heading. Park (stop, report) if a licence differs. Proves: AC "validator output in notes"; licence precondition.
2. Colours (batch 2): in site/offsets.js add `TREND_FILL_ALPHA = 0.9`, set `TREND_COLOURS.no_clear_trend` to the chosen light neutral and `not_tested` to the chosen dark outline neutral, add `TREND_OUTLINES` (darker outline per class; rising/falling outline equals their colour), render not_tested as outline only (fill alpha 0), apply to both polygon `fill()` and point `marker()`. Update `.swatch-offset-*` in style.css (no_clear_trend: light fill plus darker border; not_tested: transparent background plus coloured border) with dark-mode review. Update `test_offsets_trend_colours_and_labels_in_source`, `test_layer_collection_and_renderer` (alpha 0.55 -> 0.9, not_tested alpha 0) and `test_point_renderer_uses_the_trend_colours`. Proves: JS constants and CSS stay in step, rising rgb(0,158,115), falling rgb(204,121,167), alpha 0.9; ACCU swatch test untouched.
3. Legend rule line and sensitivity table (batch 3): add `sensitivity: "offset-trend-sensitivity"` to `OFFSET_FILES` and remove it from `REQUIRED_UNFETCHED` (still required, now fetched; a failed fetch is a data error). Add `sensitivityTable` pure builder and `renderSensitivity(doc, rows)`; add `<p id="legend-rule">` after the legend and a "Method" section with `<table id="sensitivity-table">` (and short explanatory text) to offsets.html. Update stub-export-dependent tests (call counts, fetched-file lists, data with real sensitivity rows). Proves: legend rule line text (Mann-Kendall, p < 0.10, at least 4 fitted years) and a table whose cells equal the fixture sensitivity rows.
4. Base map switch and context layers (batch 4): in initMap, add `BASEMAP_STYLES` (exactly `arcgis/light-gray`, `arcgis/hillshade/light`, `arcgis/terrain`, `arcgis/imagery`, with visible labels), a native `<select id="basemap-select">` inside a container `#basemap-control` that is `hidden` in HTML and shown only when a key exists; on `change` set `map.basemap = id` and re-run `watchBasemap`. Add context layers via two new SDK modules appended to `SDK_MODULES` (`@arcgis/core/layers/MapImageLayer.js` for the two SLIP services, `@arcgis/core/layers/WMSLayer.js` for DEA Land Cover), constructed with `visible: false`, placed at the bottom of the `layers` array (under the mask), toggled by native checkboxes with `<label>` in `<fieldset id="context-layers">` that set `layer.visible`. Update the fake SDK, import-count assertions, layer index assertions and `OFFSET_PAGE_IDS`. Proves: with key basemapId is `arcgis/light-gray` and the switch offers exactly the four styles; without key the control is hidden and `basemapId` is null; three context layers exist, are not visible at load and become visible when toggles are checked; attribution widget untouched.
5. Sources, credits, docs (batch 5): three rows in data/SOURCES.md (live service, no fetch, licence evidence, service CRS); three entries in `OFFSETS_ATTRIBUTIONS` and matching footer paragraphs in offsets.html; extend tests/test_preflip.py; row tests in tests/test_sources_notes.py; update site/README.md (colours, legend, base map, context layers, sensitivity fetch) and add the framework-findings entry if a framework touchpoint occurred. Proves: preflip fails when a credit is dropped and passes on the repo site; SOURCES rows exist with the right licences.
6. Run the full gate: ruff check/format, mypy, `pytest -q`.

## Implementation Notes

- 2026-11-19T17:12:07.864Z: 
## Notes

Checked 2026-11-19. Result: all three licences match the design. The story does not need parking.

### Part A, licences

| Layer | Licence read | Where read |
| --- | --- | --- |
| Mining Tenements DMIRS-003 | "Creative Commons Attribution 4.0" (licence_id `cc-by`, licence_url https://creativecommons.org/licenses/by/4.0/) | https://catalogue.data.wa.gov.au/dataset/mining-tenements-dmirs-003 (page text and CKAN `package_show?id=mining-tenements-dmirs-003`, metadata_modified 2026-11-16, organisation "Department of Energy, Mines, Industry Regulation and Safety") |
| DBCA Legislated Lands and Waters DBCA-011 | "Creative Commons Attribution Non-Commercial 4.0" (licence_id `cc-nc`, licence_url https://creativecommons.org/licenses/by-nc/4.0/) | https://catalogue.data.wa.gov.au/dataset/dbca-legislated-lands-and-waters (page text and CKAN `package_show?id=dbca-legislated-lands-and-waters`, metadata_modified 2026-11-16) |
| DEA Land Cover (Landsat, Collection 3) | "Creative Commons Attribution 4.0 International Licence"; credit "© Commonwealth of Australia (Geoscience Australia)." | https://knowledge.dea.ga.gov.au/data/product/dea-land-cover-landsat/ (WebFetch) |

Both catalogue records list the ArcGIS map service used on the page as a resource: DMIRS-003 `.../Industry_and_Mining/MapServer/3`, DBCA-011 `.../Property_and_Planning/MapServer/15` (DBCA-011 also lists a WMS). The DEA product page names the service as `https://ows.dea.ga.gov.au/` and gives layer menu labels only, not WMS identifiers. The DEA WMS capabilities carry no AccessConstraints and no Fees text (both read "none"), so the product page is the licence source.

Layer names, native spatial reference and facts from the service JSON (`?f=json`):

- SLIP Mining Tenements (DMIRS-003), `Industry_and_Mining/MapServer/3`: name "Mining Tenements (DMIRS-003)", polygons, copyrightText "SLIP / DMIRS", native (sourceSpatialReference and extent) wkid 7844 (GDA2020 geographic), minScale 0 and maxScale 0 (no scale limit), capabilities Map,Query,Data. A `/export` request with `bboxSR=3857&imageSR=3857` returned HTTP 200 image/png, so the service reprojects to Web Mercator on the fly.
- SLIP DBCA Legislated Lands and Waters (DBCA-011), `Property_and_Planning/MapServer/15`: name "DBCA - Legislated Lands and Waters (DBCA-011)", polygons, copyrightText "Department of Biodiversity, Conservation and Attractions", native wkid 7844, minScale 0 and maxScale 0, same `/export` 3857 request returned HTTP 200 image/png. Both parent MapServers also report spatialReference wkid 7844.
- DEA WMS `https://ows.dea.ga.gov.au/` (WMS 1.3.0): exact layer name `ga_ls_landcover_c3`, title "DEA Land Cover Collection 3 Calendar Year (Landsat)". The capabilities list EPSG:3857 (service-level CRS list: 3857, 4326, 3577, 4283, 3111, 32756, 3832) and a BoundingBox in EPSG:3857 for the layer. A GetMap with `crs=EPSG:3857&time=2025-01-01&layers=ga_ls_landcover_c3` returned HTTP 200 image/png (37,367 bytes). Time dimension: yearly 1988-01-01 onward, default 2025-01-01. Styles `level3` and `level4`. The capabilities do not state a native grid (not recorded here). Related layers: `ga_ls_landcover`, `ga_ls_landcover_descriptors`, `ga_ls_landcover_c3_descriptors`; `ga_ls_landcover` is not the Collection 3 layer.

### Part B, colours

Tool: `scripts/validate_palette.js` of the dataviz skill (node, ran without error). Files in the scratchpad: `gate/run_validator.py` (runner), `gate/validator_out.txt` (raw output), `gate/contrast_grid.py` (exploratory WCAG grid for grey levels). The validator is built for categorical palettes, so its lightness band (OKLCH L 0.43 to 0.77) and chroma floor (C >= 0.10) FAIL for any neutral by design. Those FAILs are expected and are not a defect of the choice. The checks that apply are the normal-vision floor (all pairs, hard gate at deltaE 15), CVD separation and contrast against the surface.

Method. Palette order per run: rising, falling, no_clear fill, no_clear outline, not_tested outline, `--pairs all`. Fills are composited at 0.9 opacity over the background hex (the page's fill opacity); outlines are passed unblended. `--surface` is the background hex. Mode `light` for light-gray and hillshade, `dark` for imagery (mode only moves the lightness band).

Background hex values used, all approximations of the base map styles (not sampled from tiles):

- `arcgis/light-gray`: #F2F2F2 and #E6E6E6 (the land range stated in the task), #D1D1D1 as a darker feature grey (water and built-up shading).
- `arcgis/hillshade/light`: #F0EFEC off-white flat ground, #B4B4B4 mid slope, #8A8A8A shaded slope.
- `arcgis/imagery`: #2F4030 dark green bush, #6B6A3C olive scrub, #7A5A3A brown soil, #B5653A red-orange desert soil, #14232E dark water, #A09A6A pale dry paddock (wheatbelt plantings sit among paddocks).

Chosen values: no_clear_trend fill rgb(220,220,220), no_clear_trend outline rgb(90,90,90), not_tested outline rgb(40,40,40). A first trial with not_tested outline rgb(60,60,60) failed the normal-vision floor on every background (worst pair #3C3C3C to #5A5A5A deltaE 11.1, below 15), so the two outlines were separated to rgb(40,40,40) and rgb(90,90,90); the worst pair is then 19.1. rgb(90,90,90) is also the WA border colour in the design; the not_tested outline differs from it by deltaE 19.1.

Summary of the final runs (raw output below):

- Normal-vision floor PASSES on all 12 backgrounds (worst pair deltaE 16.9 to 19.1). The four classes stay distinguishable by colour: rising, falling, light-grey fill and the dark outlines each pass the floor against each other.
- CVD separation WARNs on every background: rising to falling deltaE 6.8 to 7.8 (deutan), tritan 11 to 19. This is the fixed Okabe-Ito pair at 0.9 opacity, inside the validator's 6 to 8 floor band, which is legal only with secondary encoding. The page already has a legend and a table; the swatch legend must stay visible.
- Contrast vs surface WARNs: rising and falling fall under 3:1 on mid and dark backgrounds (1.0 to 2.9; rising on the shaded hillshade slope is 1.01, falling on the pale paddock is 1.07). Fill colour is fixed by the design, so labels, the legend and the detail panel carry identity.
- Light-gray and hillshade flat: nc outline rgb(90,90,90) is 5.5 to 6.2 against #E6E6E6 to #F2F2F2 and 4.5 against #D1D1D1; nt outline rgb(40,40,40) is 9.7 to 13.2. The outlines are visible there; the light fill is nearly invisible (1.1 to 1.2) and the outline carries the class.
- Imagery: the nc fill rgb(220,220,220) reads (no WARN on the fill against dark green, brown, olive or dark water; 1.95 to 2.83 on pale paddock and red-orange soil), but the nc outline rgb(90,90,90) is weak (1.1 to 2.3). The not_tested outline rgb(40,40,40) is visible on olive scrub 2.63, brown soil 2.35 and red-orange soil 2.57, but NOT on dark green bush (1.33) or dark water (1.09). On imagery a thin dark outline cannot reach 3:1 over the whole base map with any single grey: the grey grid shows rgb(128,128,128) fixes dark green and water (2.8 and 4.1) but fails olive, brown and soil (1.1 to 1.6). Limit to carry into the build: not_tested sites on dark imagery may be hard to see; if that matters, the page can add a light halo under the outline on the imagery base map only. This is a decision for the orchestrator, not made here.
- Hillshade shaded slope (#8A8A8A): nc outline 2.0, nt outline 4.3; flat and mid slope fine.

Final choice: no_clear_trend fill rgb(220,220,220), no_clear_trend outline rgb(90,90,90), not_tested outline rgb(40,40,40).

#### Raw validator output (the `scope:` footer line, identical each run, and blank lines removed)

```text
##### arcgis/light-gray (validator mode light)
--- background land #F2F2F2; node validate_palette.js "#18A680,#D085AE,#DEDEDE,#5A5A5A,#282828" --mode light --surface #F2F2F2 --pairs all
Palette (light, surface #F2F2F2, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#DEDEDE",0.901],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#DEDEDE",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #D085AE↔#18A680 ΔE 7.2 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#18A680",2.76],["#D085AE",2.45],["#DEDEDE",1.2]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background land #E6E6E6; node validate_palette.js "#17A57E,#CF84AD,#DDDDDD,#5A5A5A,#282828" --mode light --surface #E6E6E6 --pairs all
Palette (light, surface #E6E6E6, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#DDDDDD",0.898],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#DDDDDD",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #CF84AD↔#17A57E ΔE 7.2 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#17A57E",2.5],["#CF84AD",2.23],["#DDDDDD",1.09]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background darker feature grey #D1D1D1; node validate_palette.js "#15A37C,#CC82AB,#DBDBDB,#5A5A5A,#282828" --mode light --surface #D1D1D1 --pairs all
Palette (light, surface #D1D1D1, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#DBDBDB",0.891],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#DBDBDB",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #CC82AB↔#15A37C ΔE 7.2 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#15A37C",2.1],["#CC82AB",1.87],["#DBDBDB",1.1]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
##### arcgis/hillshade/light (validator mode light)
--- background flat off-white #F0EFEC; node validate_palette.js "#18A67F,#D085AE,#DEDEDE,#5A5A5A,#282828" --mode light --surface #F0EFEC --pairs all
Palette (light, surface #F0EFEC, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#DEDEDE",0.901],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#DEDEDE",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #D085AE↔#18A67F ΔE 7.2 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#18A67F",2.69],["#D085AE",2.39],["#DEDEDE",1.17]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background mid slope #B4B4B4; node validate_palette.js "#12A07A,#CA7FA8,#D8D8D8,#5A5A5A,#282828" --mode light --surface #B4B4B4 --pairs all
Palette (light, surface #B4B4B4, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#D8D8D8",0.882],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D8D8D8",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #CA7FA8↔#12A07A ΔE 7.1 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#12A07A",1.6],["#CA7FA8",1.42],["#D8D8D8",1.45]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background shadow slope #8A8A8A; node validate_palette.js "#0E9C75,#C57BA4,#D4D4D4,#5A5A5A,#282828" --mode light --surface #8A8A8A --pairs all
Palette (light, surface #8A8A8A, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#D4D4D4",0.87],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D4D4D4",0],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #C57BA4↔#0E9C75 ΔE 7.1 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#0E9C75",1.01],["#C57BA4",1.11],["#D4D4D4",2.33],["#5A5A5A",2]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
##### arcgis/imagery (validator mode dark)
--- background dark green bush #2F4030; node validate_palette.js "#05956C,#BC739B,#CBCCCB,#5A5A5A,#282828" --mode dark --surface #2F4030 --pairs all
Palette (dark, surface #2F4030, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#CBCCCB",0.844],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#CBCCCB",0.002],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #BC739B↔#05956C ΔE 6.8 (deutan) · tritan 17.2
  [PASS] Normal-vision floor    worst all-pairs #5A5A5A↔#05956C ΔE 17.7 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#05956C",2.91],["#5A5A5A",1.61],["#282828",1.33]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background olive scrub #6B6A3C; node validate_palette.js "#0B996E,#C2789C,#D1D1CC,#5A5A5A,#282828" --mode dark --surface #6B6A3C --pairs all
Palette (dark, surface #6B6A3C, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#D1D1CC",0.859],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D1D1CC",0.007],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #C2789C↔#0B996E ΔE 7.0 (deutan) · tritan 18.3
  [PASS] Normal-vision floor    worst all-pairs #5A5A5A↔#0B996E ΔE 18.7 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#0B996E",1.54],["#C2789C",1.72],["#5A5A5A",1.23],["#282828",2.63]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background brown soil #7A5A3A; node validate_palette.js "#0C976D,#C4769C,#D2CFCC,#5A5A5A,#282828" --mode dark --surface #7A5A3A --pairs all
Palette (dark, surface #7A5A3A, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#D2CFCC",0.856],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D2CFCC",0.005],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #C4769C↔#0C976D ΔE 7.3 (deutan) · tritan 17.7
  [PASS] Normal-vision floor    worst all-pairs #5A5A5A↔#0C976D ΔE 18.2 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#0C976D",1.69],["#C4769C",1.92],["#5A5A5A",1.1],["#282828",2.35]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background red-orange desert soil #B5653A; node validate_palette.js "#12986D,#CA779C,#D8D0CC,#5A5A5A,#282828" --mode dark --surface #B5653A --pairs all
Palette (dark, surface #B5653A, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#CA779C",0.67],["#D8D0CC",0.863],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D8D0CC",0.01],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #CA779C↔#12986D ΔE 7.8 (deutan) · tritan 18.0
  [PASS] Normal-vision floor    worst all-pairs #5A5A5A↔#12986D ΔE 18.4 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#12986D",1.17],["#CA779C",1.36],["#D8D0CC",2.83],["#5A5A5A",1.61]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background dark water #14232E; node validate_palette.js "#02926C,#BA709B,#C8CACB,#5A5A5A,#282828" --mode dark --surface #14232E --pairs all
Palette (dark, surface #14232E, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#C8CACB",0.838],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#C8CACB",0.003],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #BA709B↔#02926C ΔE 6.9 (deutan) · tritan 16.5
  [PASS] Normal-vision floor    worst all-pairs #5A5A5A↔#02926C ΔE 16.9 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#5A5A5A",2.32],["#282828",1.09]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
--- background pale paddock #A09A6A; node validate_palette.js "#109E72,#C87CA1,#D6D5D1,#5A5A5A,#282828" --mode dark --surface #A09A6A --pairs all
Palette (dark, surface #A09A6A, categorical): 5 slots
  [FAIL] Lightness band         outside band: [["#C87CA1",0.678],["#D6D5D1",0.873],["#5A5A5A",0.468],["#282828",0.277]]
  [FAIL] Chroma floor           below floor (reads gray): [["#D6D5D1",0.006],["#5A5A5A",0],["#282828",0]]
  [WARN] CVD separation         worst all-pairs #C87CA1↔#109E72 ΔE 7.0 (deutan) · tritan 19.1
  [PASS] Normal-vision floor    worst all-pairs #282828↔#5A5A5A ΔE 19.1 (normal)
  [WARN] Contrast vs surface    below 3:1 — relief required (visible labels or table view): [["#109E72",1.19],["#C87CA1",1.07],["#D6D5D1",1.95],["#5A5A5A",2.41]]
  → FAILED — fix the marked checks  (CVD in the 6–8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
(exit 1)
```

### Decision for Jarrod: DBCA-011 redistribute_public

The design sets no `redistribute_public` value for a live-displayed layer. `data/SOURCES.md` holds DBCA-011 at false (CC BY-NC 4.0), while DMIRS-003 and DEA Land Cover are true and DWER-078 (same CC BY-NC terms) is true by your ruling of 2026-11-18. The offsets page displays DBCA-011 live from the custodian, with no copy kept, no export table and no manifest entry, so the AGENTS rule "never export or publish a dataset whose redistribute_public is not true" has nothing to block; `accu-tracker preflip` only checks tables in the export manifest. Until you decide, the SOURCES row and `site/README.md` give one reason: false is a held value pending your decision. Options: (a) set true, as for DWER-078, with the CC BY-NC credit already on the footer; (b) keep false and have the rule read as covering copies and exports only, with a sentence in AGENTS.md; (c) keep false and drop the DBCA layer from the public page. `tests/test_context_sources.py` pins the current false value.

### Correction applied after review

The DMIRS-003 organisation name is now "Department of Energy, Mines, Industry Regulation and Safety" everywhere (the catalogue record's name), and the DEA Land Cover credit carries "(c) Commonwealth of Australia (Geoscience Australia)".
- 2026-11-19T17:12:07.938Z: build-flow done: ruff, mypy clean; pytest 1604 passed, 1 skipped. Committed on story branch; not closed pending the DBCA-011 redistribute_public decision.

## Questions

- 2026-11-19T17:12:12.128Z: DBCA Legislated Lands and Waters (DBCA-011, CC BY-NC 4.0) is a live context layer on the public offsets page, but data/SOURCES.md holds its redistribute_public at false, and AGENTS.md says never publish a dataset whose redistribute_public is not true. Work is committed on story/st-832b (f02770c, all gates green locally). Which do you want? (a) set it true, as you ruled for DWER-078 on 2026-11-18 (same CC BY-NC terms, credit already in the footer); (b) keep false and add a sentence to AGENTS.md that the rule covers stored copies and exports only, not layers drawn live from the custodian; (c) keep false and drop the DBCA layer from the page.
