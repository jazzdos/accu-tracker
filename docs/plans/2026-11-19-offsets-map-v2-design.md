# WA offsets page v2: design

Approved by Jarrod on 2026-11-19 (option A for trend classes, everything else as presented). Inputs: the feedback log, step 1 result and decision sheet in `docs/plans/2026-11-19-offsets-map-review-plan.md`, and the QGIS review of the same day. Earlier design: `docs/plans/2026-11-18-offsets-page-design.md`.

## Purpose (D1)

The page is for education and a proof of concept for Jarrod. The aim is a verifiable data visualisation at a professional standard: every figure on the page can be traced to a published file and recomputed, and the page says what its measure cannot show.

## Findings this design answers

| Id | Finding | Answer here |
| --- | --- | --- |
| F1 | A click "brings up no information". Step 1: the click selects, but the detail is written below the fold and the map shows no highlight. | Detail panel beside the map, highlight, zoom-to (section 4). |
| F2 | Change the trend colours. | Section 3, colours. |
| F3 | Show WA only. | Extent constraint and mask (section 3). |
| F4 | Base map with terrain and land type. | Base map switch and context layers (section 3). |
| F5 | Most sites are smaller than a pixel at the opening view. | Points below zoom 11 (section 3). |
| F6 | No significance test; the class moves with the cut-off. | Class by significance (section 2), V1 to V5 (section 6). |

## 1. Evidence behind the class rule

Recomputed on 2026-11-19 from the published export (`offsets-3e72071a.geojson`, `offset-trend-1ae45c05.json`, as_of 2026-11-15) in a scratch folder, nothing committed:

- The Theil-Sen slope over years from the decision year on (from 2017), with at least 3 observations a year, reproduces the published `slope_per_year` exactly for all 461 sites with at least 3 such years. 50 measured sites have only 2 years; 46 have no trend.
- Mann-Kendall (Kendall's tau of NDVI on year, exact two-sided p): of 155 sites classed rising, 54 have p < 0.10 (45 below 0.05); of 76 falling, 9 (3); of 230 flat, 16 (3).
- With n years the smallest possible two-sided p is 2/n!: 0.33 at 3 years, 0.083 at 4. A site needs at least 4 usable years to be called significant at 0.10.

## 2. Trend method and data

### Class rule (option A)

| Class | Rule | Count at 2026-11-15 |
| --- | --- | --- |
| Rising | At least 4 fitted years, Mann-Kendall p < 0.10, Theil-Sen slope > 0 | 59 |
| Falling | At least 4 fitted years, p < 0.10, slope < 0 | 20 |
| No clear trend | At least 4 fitted years, p >= 0.10 | 315 |
| Not tested | Fewer than 4 fitted years, or not measured | 163 |

"Fitted years" are the years the slope already uses (the `in_window` series of `dbt/models/marts/fct_offset_vegetation_summary.sql`). The class names avoid "flat" and "stable": a site with no clear trend is one whose change cannot be told from year-to-year noise, not one known to be unchanged. The fixed 0.005 cut-off no longer sets the class; the slope stays as a published value.

### Computation

- dbt owns it, in `fct_offset_vegetation_summary`: S as the sign sum over the existing pairwise CTE, the exact two-sided p-value from a seed of the exact null distribution of S for n = 4 to 10 (generated once by enumeration, the generator kept in the repo), and the tie-corrected normal approximation where the series has ties. The alpha (0.10) and the minimum years (4) are dbt vars, mirrored in `src/accu_tracker/offsets_gpkg.py` and `site/offsets.js` as the threshold is today.
- New published fields in `OFFSET_FEATURE_FIELDS` (`src/accu_tracker/export.py:139`): `mk_p_value` and `fitted_years`. Tests that assert the exact field tuple change with them.
- A test computes p-values for the fixture series with `scipy.stats.kendalltau` and compares them with the dbt output.
- V2: a small mart gives the class counts at alpha 0.05, 0.10 and 0.20, and the old slope classes at cut-offs 0.003, 0.005, 0.0075 and 0.01, exported for the page's method section.
- The GeoPackage `about` layer states the new rule.

### New export files

- `offset-points`: one point per offset from `point_on_surface` of the stored polygon (EPSG:7844), with `offset_id` and `trend_class`.
- `wa-boundary`: the WA polygon from ABS ASGS 2021 states, generalised layer (`https://geo.abs.gov.au/arcgis/rest/services/ASGS2021/STE/MapServer/1`, `state_code_2021 = '5'`). The service states "Creative Commons Attribution 4.0 International (CC BY 4.0)". It is ingested like the other sources: a raw snapshot, a manifest line, and a `data/SOURCES.md` row in the commit that first uses it.

## 3. Map

- Stay on the pinned ArcGIS Maps SDK and Web Mercator (EPSG:3857). MapLibre would remove the Esri key and metering but is a rewrite with no gain the findings need.
- WA only: `view.constraints` limit panning to the WA extent and set the minimum zoom to the zoom that fits WA. A mask polygon built in the page from `wa-boundary` (an outer ring around the extent with WA as holes) fills the rest at #F5F5F5, 90% opacity; the WA border is a 1 px line in rgb(90,90,90).
- Small sites: the polygon layer always draws; the points layer draws below zoom 11 (about 1:288,000), where the median site is under four pixels wide. Points sit above polygons and are 8 px.
- Colours, fill opacity 0.9: rising #009E73, falling #CC79A7 (Okabe-Ito, a colour-blind-safe pair), no clear trend a light neutral with a darker outline, not tested as an outline only. The two neutrals are fixed when the story is built, with the dataviz skill's colour validator against the light-gray, hillshade and imagery base maps.
- Base map: `arcgis/light-gray` at load, with a switch to `arcgis/hillshade/light`, `arcgis/terrain` and `arcgis/imagery`. The Esri free plan allows 2 million basemap tiles a month and blocks rather than charges past it (`docs/plans/2026-10-30-stage-2-design.md:95`); a private page is far below that.
- Context layers, switchable and off at load, loaded live from the custodians' services: Mining Tenements DMIRS-003 (CC BY 4.0), DBCA Legislated Lands and Waters DBCA-011 (CC BY-NC 4.0, the same terms as the offsets register), and DEA Land Cover (CC BY 4.0) in place of land use, because the ABARES land use dataset is download-only. Each gets a `data/SOURCES.md` row, a footer credit and an entry in `OFFSETS_ATTRIBUTIONS` (`src/accu_tracker/preflip.py:42`). Population density and towns as a layer are dropped; towns come from base map labels.

## 4. Selection and detail (D7, D8)

- Layout: on a wide screen the map and a detail panel share a row (map about two thirds), the panel the map's height and scrolling on its own; on a narrow screen the panel sits under the map and scrolls into view on selection.
- A click on a polygon or a point, or on an id in the table, selects the offset: both layers highlight it, the panel fills, and a "Zoom to site" button fits the view to it. A click on empty map keeps the selection.
- The panel shows the published fields, then an inline SVG chart of NDVI median by year: fitted years as filled points, excluded years (before the decision year, or under 3 observations) as hollow grey points, the Theil-Sen line over the fitted years with its intercept computed in the page as the median of y minus slope times x from the published rows, and a dashed line at the decision year. The caption gives the slope per year, the p-value and the number of fitted years. The chart has a title and description for screen readers; the NDVI table stays under it as the accessible form. No chart library.
- Trust cues: the as-of date and the imagery window (1 August to 31 October, 2017 to 2026) in the header; links to the published data files in the data section so a reader can recompute any figure; a plain statement that NDVI shows greenness, not species, condition or cause, and that a trend flags change, not why.

## 5. ACCU page

Unchanged in this round. Its classes still come from the slope cut-off, so it keeps its colours, and the offsets page gets its own swatch classes so the two meanings are not shared. A follow-up story moves the ACCU page to the same method.

## 6. Validity checks (D9)

The page is called good when V1, V2, V3 and V5 pass. V4 follows its estimate.

| Id | Check | Where |
| --- | --- | --- |
| V1 | Counts and ids against the latest register snapshot; Jarrod hand-checks 20 random offsets against the register's own viewer. | Notebook, browser |
| V2 | Class counts at several alphas and the old cut-offs, shown on the page. | dbt mart (section 2) |
| V3 | Mann-Kendall per site, now the class rule. | dbt (section 2) |
| V4 | The same measure in a ring around each site. Add the ring as a new measurement extent beside `EXTENT_OFFSET_SITE` (`src/accu_tracker/s2_trend.py:94`), extend `accu-tracker s2 estimate` to it (the estimate reads local data only), then Jarrod decides on the Sentinel-2 run on luminosity. Nothing about V4 shows on the page until it has run. | Code, then a decision |
| V5 | A stratified random sample of about 25 sites per tested class, exported without the class; Jarrod labels them in QGIS against imagery; accuracy with intervals by the `geospatial:accuracy-and-area` method. | Notebook, QGIS |

Notebooks follow the framework skeleton; framework touchpoints go in `docs/research/framework-findings.md`.

## 7. Stories, in order

1. Local preview of the offsets page with real data.
2. Trend method: Mann-Kendall and the class rule in dbt, the new fields, the sensitivity mart, the GeoPackage text.
3. Export: `offset-points`, the ABS boundary source and `wa-boundary`.
4. Selection, highlight, detail panel and chart.
5. Points layer, WA extent and mask.
6. Colours and legend, base map switch, context layers with their sources and credits.

Validity epic, beside them: V1 notebook, V5 sample notebook, V4 ring extent and estimate. Follow-up: the ACCU page on the same method.

Existing offsets tests pin the current map (four SDK modules, one layer, a fixed id list, `popupEnabled` false, props exactly `offset_id` and `trend_class`); each story updates the tests its change touches.

## Out of scope

The public flip (st-cc44). Population density. Rainfall adjustment (no verified public rainfall service was found).
