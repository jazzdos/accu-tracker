# Offsets map review and refinement plan

Written 2026-11-19 at Jarrod's request, for a new session to execute. It covers how the WA offsets page (`site/offsets.html`, design `docs/plans/2026-11-18-offsets-page-design.md`) is reviewed, refined and checked. It is a process plan. The design document comes out of step 4 and the stories out of step 5.

## How to use this plan

- Read this file and nothing else at the start. It carries the facts the steps need, with file and line references where a step needs more.
- Steps 1 and 2 need nothing from Jarrod. Step 3 is Jarrod's own work in QGIS. Step 4 needs Jarrod's answers to the decision sheet.
- Work state list in claude-mem: `offsets-map-review`.
- The metered-connection rule was lifted on 2026-11-19 (lux is on the home network, no data limit). Web research and browser page loads need no say-so. The `--yes` flag on the download commands is unchanged; story st-83f3 rewords its message.

## State at the start

| Fact | Evidence |
| --- | --- |
| 557 offsets at `as_of` 2026-11-15. Trend classes: flat 240, rising 168, falling 103, none 46 (41 too few years, 4 fund only, 1 no valid pixels). | `offsets-2026-11-15.gpkg`, layer `offsets` |
| Site areas in ha: p10 0.8, p25 2.5, median 8.9, p75 45, p90 359, largest 1,717,013. | same layer, `computed_area_ha` |
| The map opens at zoom 4, where one pixel covers about 7,800 ha. 550 of 557 offsets are smaller than one pixel there, 467 at zoom 7 and 261 at zoom 9. | `site/offsets.js:42-43`; Web Mercator resolution at 25.5 S |
| A map click is handled: `hitTest` then `page.select`. Popups are off. The result is written to the "Selected offset" section under the map, not next to the click. The ACCU page uses a popup instead. | `site/offsets.js:723`, `:743`; `site/offsets.html`; `site/README.md` |
| The view starts at a WA centre, then zooms to the extent of all offsets. Nothing limits panning or zoom, and other states are drawn the same as WA. | `site/offsets.js:735-736`, `:757` |
| Basemap `arcgis/light-gray`. Fill colours at 0.55 opacity: rising 0,158,115; flat 240,228,66; falling 204,121,167; none 94,114,128. The ACCU page shares them and a test keeps the CSS swatches equal. | `site/offsets.js:24-41`, `:195-201`; `site/README.md` |
| Trend: Theil-Sen slope of the annual median NDVI (1 August to 31 October, 2017 to 2026, from the decision year on), at least 3 clear observations a year, class cut-off 0.005 per year. No significance test and no comparison with surrounding land. | gpkg layer `about`; grep of `src/` and `dbt/models/` |
| The class depends on the cut-off. Of 511 measured sites, 346 are rising or falling at 0.003, 271 at 0.005, 214 at 0.0075 and 170 at 0.01. | `slope_per_year` in the gpkg |
| QGIS 3.44.10 is installed on lux. The local GeoPackage `~/data/accu-tracker/reports/offsets/offsets-2026-11-15.gpkg` has layers `offsets` (EPSG:7844, with the trend fields), `offset_accu_overlap` and `about`. | checked 2026-11-19 |
| That GeoPackage holds unpublished fields (`proponent`, `project_name`, `project_number`). Nothing that shows them goes into git, a screenshot for sharing, or the site. | published-field allowlist in the 2026-11-18 design |
| The local site preview shows "not published" on the offsets page, because the fixture export has no offsets. | `site/README.md`, Local preview |
| The live site is private behind basic auth; the address and login are in the 1Password item for the site. | session of 2026-11-19 |

## Feedback log

One row per item. Jarrod adds items in chat in any wording; the session appends them here and fills in the story id when one is filed.

| Id | Date | Item | Kind | Goes to |
| --- | --- | --- | --- | --- |
| F1 | 2026-11-19 | Clicking a site on the map brings up no information. | Bug check, then design | Step 1, D6, D7. Step 1 outcome: not a code bug, see "Step 1 result". |
| F2 | 2026-11-19 | Change the colours of the site trends. | Design | D5 |
| F3 | 2026-11-19 | Show WA only; the map currently shows all of Australia. | Design | D2 |
| F4 | 2026-11-19 | Change the base layer to show terrain, geography and type of land (agriculture, mining, city or town, population density). | Design, new datasets | D3, D4 |
| F5 | 2026-11-19 | Almost every site is smaller than one pixel at the opening view (found while writing this plan). | Design | D6 |
| F6 | 2026-11-19 | The measure has no significance test, no surroundings comparison, and a class that moves with the cut-off (found while writing this plan). | Validity | D9, step 7 |

Format for later rounds, one line per item: where on the page, what was seen, what was expected. A screenshot path is optional. One batch per review round.

## Where each decision is made

GIS first for the look and for validity. The website is the only place to judge interaction.

| Decision | Decide in | Reason |
| --- | --- | --- |
| Basemap, context layers, trend colours, opacity, how small sites are drawn, WA extent | QGIS | A change takes seconds, costs no tokens and no deploy, and Jarrod judges it by eye against real data. |
| Whether a trend class matches what imagery shows | QGIS | It is a labelling task over imagery, done by a person. |
| Click and selection behaviour, where the detail appears, layout on a phone, load time | Local web preview | QGIS cannot show them. |
| The exact Esri basemap style | Local web preview | QGIS does not render the Esri styles the same way; choose the family in QGIS and confirm the style in the browser. |

The QGIS choices are written into the decision sheet as values (hex colours, opacity, layer names, zoom thresholds) so the site change is built once from a fixed specification.

## Steps

### Step 1: reproduce the click report

Use `kit:debugging`. One browser session on the live page.

1. Zoom to one large offset, click it, and read the "Selected offset" section with page text or a script, not a screenshot.
2. Repeat at the opening view on a small offset.
3. Read the console for "Map selection failed".

Hypotheses in order: the sites are too small to hit at the opening view (F5); the click works but the result appears under the map and is missed; `hitTest` fails. Only the third is a code bug and gets its own story. Record the outcome in the feedback log.

#### Step 1 result (2026-11-19)

Run on a local copy, not the live page: `site/` at `84fd9f8` (offsets.js last changed in `cbce5f0`) served from 127.0.0.1 with the luminosity export (`/mnt/data/accu-tracker/reports/export`, parquet left out) in `data/`, Chrome at a 1070 by 907 viewport, no basemap key. The live page needs the 1Password login, which the session cannot enter.

| Check | Result |
| --- | --- |
| Click the largest offset (7070, 1,717,013 ha) at the opening view | Selected. The "Selected offset" section fills with the fields and the NDVI table. |
| Click a 20.7 ha offset (4250) at the opening view | Selected. A small site can be hit when its 1 to 3 pixel mark is clicked exactly. |
| Click empty map | Nothing changes; the previous selection stays. |
| Console | No "Map selection failed"; only the expected "Basemap unavailable: no-key" warning. |
| What the reader sees after a click | Nothing in view changes. The map draws no highlight (`site/offsets.js` has no highlight or scroll code), and the "Selected offset" heading sits at 872 px of a 907 px viewport, so the filled detail is entirely below the fold. |

Root cause of F1: the second hypothesis. The click works, but the result is written off screen with no on-map cue, so it reads as "no information". The first hypothesis adds to it: most sites are targets of a few pixels at the opening view. `hitTest` does not fail, so no bug story is filed; the fix is the design in D6 and D7.

### Step 2: comparable projects

Already surveyed on 2026-11-19; the tables are at the end of this file. Do not repeat the survey. If a design question in step 4 needs a closer look, send one sonnet subagent per project, at most four, each returning under 150 words.

### Step 3: QGIS prototype

The session prepares, Jarrod decides.

Session, one cheap-tier task:
- Write `outputs/qgis/offsets-trend.qml`, a categorised style on `trend_class` with the site's four colours.
- Write `outputs/qgis/layers.md` listing the candidate context layers from the table at the end of this file with their service URLs.
- Try once to build `outputs/qgis/offsets-review.qgz` with PyQGIS (`/Applications/QGIS.app/Contents/MacOS/python`; the `MacOS/bin/python3` path first written here does not exist in QGIS 3.44.10): the `offsets` layer as polygons and as centroids, plus the context layers. If the script fails, stop and leave the two files above. Do not debug QGIS scripting.
- `outputs/` is gitignored; none of this is committed.

Jarrod, in QGIS, then fills in the decision sheet.

### Decision sheet

Reply with the ids that differ from the default, for example "defaults, except D3 terrain".

| Id | Decision | Default |
| --- | --- | --- |
| D1 | Who the page is for and the one question it answers. Two candidates pull the design apart: a demonstration of method for WA GIS employers (the stage 2 handoff of 2026-10-30 records that aim), or a transparency tool for people who follow offsets. | None. Jarrod writes one sentence for each. Answered 2026-11-19: for education and as a proof of concept for Jarrod; the aim is a verifiable data visualisation at a professional standard. |
| D2 | WA only. | Limit panning and minimum zoom to WA, and grey out other states with a state boundary layer. |
| D3 | Basemap. | Keep a muted basemap at load so the trend colours carry the message (`arcgis/light-gray`, or `arcgis/hillshade/light` for relief without colour); add a basemap switch with `arcgis/terrain` and `arcgis/imagery`. |
| D4 | Context layers: land use, mining, conservation estate, bioregions, towns and population. | Switchable and off at load: land use, mining tenements, conservation estate. Towns from basemap labels. Population density only if D1 needs it. |
| D5 | Trend colours. | Keep a colour-blind-safe pair for rising and falling, change flat from yellow to a light neutral, draw "no trend" as an outline. Decide whether the ACCU page changes with it. |
| D6 | Small sites when zoomed out. | One point per offset coloured by class at low zoom, polygons from about zoom 11, where the median site is about four pixels wide. |
| D7 | Where the selected site's detail appears. | A panel beside the map on a wide screen and under it on a narrow one, with the selected site highlighted and a zoom-to control. |
| D8 | What the detail shows. | A small chart of NDVI by year with the fitted slope and the decision year marked; the table stays under it. |
| D9 | Which validity checks must pass before the page is called good. | V1, V2, V3 and V5 from step 7; V4 after its download estimate. |

Answered 2026-11-19 ("approve all", after the QGIS review): D2 to D9 at their defaults, with these values. D2: an outside-WA mask of #F5F5F5 covering 90% of the base map plus a grey WA border, from the ABS ASGS 2021 states service (`https://geo.abs.gov.au/arcgis/rest/services/ASGS2021/STE/MapServer/1`, generalised; its copyright text states CC BY 4.0). D5: fill opacity 90%; the ACCU page keeps its colours this round. Display CRS EPSG:3857, as the site uses. D9: V4 subject to its `accu-tracker s2 estimate`. The step 4 design then replaced the 0.005 slope cut-off with a significance class rule (option A), on the V3 quick check below.

V3 quick check (2026-11-19, scratch, nothing committed): Theil-Sen recomputed from the published export matches `slope_per_year` for all 461 sites with at least 3 fitted years. Mann-Kendall p < 0.10 holds for 54 of 155 rising sites, 9 of 76 falling and 16 of 230 flat. The plan's 511 measured sites are the 461 plus 50 with only 2 fitted years. Design: `docs/plans/2026-11-19-offsets-map-v2-design.md`.

### Step 4: design

Use `kit:brainstorming` with the feedback log, the filled decision sheet and the survey tables as input. Ask only about what the sheet leaves open, and present the design for approval in one pass where the skill allows. Output: `docs/plans/<date>-offsets-map-v2-design.md`.

### Step 5: stories and build

Use `stories:plan`, then `stories:work`. Nearly every change touches `site/offsets.js`, `site/offsets.html`, `site/style.css` and `tests/test_offsets_site.py`, so file a few stories in sequence, not many in parallel:

1. Local preview of the offsets page with real data (prerequisite for step 6).
2. Export changes, if D6 or D8 need new fields or a centroid file.
3. Selection, highlight and detail panel (D7, D8).
4. Small-site rendering and WA extent (D2, D6).
5. Colours, basemap switch and context layers (D3, D4, D5). Each new dataset gets its `data/SOURCES.md` row and credit in the same story, and `accu-tracker preflip` checks the credit.

### Step 6: review loop

Jarrod reviews on the local preview, gives one batch of feedback per round, and the session fixes it in one story. One deploy at the end, with the ops-log entry the earlier deploys used.

### Step 7: validity checks

A separate epic; it can run beside steps 4 to 6. Notebooks follow the framework skeleton, and any framework touchpoint goes in `docs/research/framework-findings.md`.

| Id | Check | Needs |
| --- | --- | --- |
| V1 | Source reconciliation: counts and ids against the register, and a hand check of 20 random offsets against the register's own viewer. | Browser |
| V2 | Cut-off sensitivity: publish the class counts at several cut-offs (figures above) and say on the page that the class depends on the cut-off. | Nothing new |
| V3 | Significance: a Mann-Kendall test per site on the annual medians. With at most 10 points its power is low; report how many classed sites pass at 0.1. | Existing data |
| V4 | Surroundings: the same slope in a ring around each site, so a run of wet or dry years is not read as change at the site. | A Sentinel-2 run on luminosity; `accu-tracker s2 estimate` first, Jarrod decides |
| V5 | Sample check: a stratified random sample by class (about 25 per class), labelled by Jarrod in QGIS against imagery without seeing the class. Use `geospatial:accuracy-and-area` for the estimator and intervals. | Jarrod's time |
| V6 | Reader test: two or three people outside the project find a named offset, say its trend, and say what the page does not claim. | People |

The methods table at the end of this file gives the published techniques behind V3 and V4.

## Token rules for the executing session

- The orchestrator reads this plan and the line ranges it names. It does not re-read the design documents, `site/offsets.js` in full, or the story files of finished stories.
- Model tiers follow the global policy: browser checks, surveys and file preparation on sonnet or haiku subagents; judgement stages on opus 5.5 at xhigh; `kit:build-flow` pins its own.
- In the browser, read page text and the console. Take a screenshot only when layout is the question, at most six in step 1.
- Do not repeat the survey of step 2.
- One design document, one approval round on the decision sheet, one build per story, one deploy.
- Decisions Jarrod can make in QGIS or on the local preview cost no tokens; move as many there as possible.
- Subagents return tables under a stated word limit, never file dumps.

## Out of scope

- The public flip (st-cc44).
- The ACCU page, except where D5 changes the shared colours.

## Comparable projects: offset and credit registers with maps

Survey by a sonnet subagent on 2026-11-19. The last column says what the agent fetched; rows were not re-checked. Where a map is JavaScript-only its design was not observed.

| Project | URL | Why look | Fetched |
| --- | --- | --- | --- |
| CER ACCU project and contract register, Map view | https://cer.gov.au/markets/reports-and-data/accu-project-and-contract-register?view=Map | The official map of the ACCU data this repo tracks. One dataset behind a Projects, Contracts and Map switch, with method, location and status filters. | operator page |
| EPBC Offsets Register and offsets heatmap | https://epbcpublicportal.environment.gov.au/offsets-register/ | Commonwealth register. No map in the register; a static heatmap image with no legend. It states that sensitive sites are withheld. | page |
| NSW Biodiversity Stewardship Agreement map | https://www.environment.nsw.gov.au/topics/animals-and-plants/biodiversity-offsets-scheme/biodiversity-stewardship-agreement/map | State offset sites with search; the detail lists ecosystems, species and management actions. | operator page |
| NSW Biodiversity Credits Demand and Supply Dashboard | https://www.environment.nsw.gov.au/sites/default/files/biodiversity-credits-demand-supply-dashboard-user-guide-230350.pdf | Maps by IBRA subregion linked to bar charts; a click cross-filters, with a reset button and a data-updated date. | user guide |
| ACT Offsets Register | https://www.planning.act.gov.au/professionals/sustainable-development/offsets-register | A list with a shapefile download beside some records. | operator page |
| BeZero geospatial tools | https://bezerocarbon.com/geo | Commercial. Project boundaries paired with charts of forest cover, loss and fire by year. | operator page |
| OffsetMap | https://offsetmap.com | About 10,000 registry projects with boundaries and satellite comparison; links each record to its registry entry. Sign-in wall. | sign-in page, product listing |
| Bidwells BNG map | https://www.bidwells.co.uk/news/bidwells-launches-most-advanced-bng-map-available-to-transform-effective-biodiversity-unit-search-and-acquisition/ | England habitat banks. A registered-only toggle and a registration number on each listing. | operator page |
| Wildlife Trusts BNG map | https://www.wildlifetrusts.org/node/5743575 | All off-site locations on the national gain sites register, updated daily and saying so. | operator page |
| Natural England Biodiversity Gain Sites Register | https://www.gov.uk/guidance/search-the-biodiversity-gain-sites-register | Search only; boundaries are per-site PDFs. An example to avoid. | operator page |
| MitigationBankSearch service areas | https://mitigationbankinginc.com/bank-service-areas/ | Overlapping service areas presented as a comparison, close to the ACCU overlap table. | operator page |
| Wisconsin DNR mitigation bank registry | https://dnr.wisconsin.gov/topic/Wetlands/mitigation/bankingRegistry.html | A static map beside a grouped table of available credits. | page |

Not found: public maps of Queensland or Victorian offset sites, or of Verra or Gold Standard projects.

Patterns the agent drew from these:
- Many official registers publish a list, not a map. Where a map exists, the register sits beside it as the detail view.
- Geography is often a filter or an aggregate (bioregion, planning authority), not only site polygons.
- Trust cues recur: a registration id, a source link per record, a data-updated date.
- Geometry is paired with change evidence or a linked chart.

From the first session's list, not surveyed: the WA Offsets Register viewer, CarbonPlan forest offsets and OffsetsDB, Global Forest Watch, DEA Maps, NationalMap, Land Monitor (WA).

## Comparable projects: vegetation trend viewers

Survey by a sonnet subagent on 2026-11-19, from operator documentation or the page itself; rows were not re-checked.

| Project | URL | What the user sees | Borrow or avoid |
| --- | --- | --- | --- |
| Pastoral Remote Sensing (WA), DPIRD with Landgate | https://web-prd.dpird.wa.gov.au/online-tools/pastoral-remote-sensing/ | Per station: a land-system table, charts of cover, green biomass, NDVI and rainfall, and a 10 m NDVI map. | Borrow the plain statement of what NDVI cannot tell you, and rainfall beside NDVI. Avoid undocumented class thresholds. |
| Restor vegetation change reports | https://intercom.help/restor/en/articles/16095651-vegetation-change-reports | Per site: a long-term trend map and a short-term anomaly map, with an adjustable start year. | Borrow the trend and anomaly pair, and the warning that it flags change but not cause. It has no significance test. |
| Trends.Earth productivity trajectory | https://trendsearth.readthedocs.io/en/latest/for_users/datasets/output_data.html | An NDVI trend layer with a significance layer. | Borrow classing by direction and confidence level (no significant change, or change at 90, 95 or 99 per cent) in place of a fixed slope cut-off. |
| SourceMaterial, Unearthed and Guardian offsets investigation, 2021 | https://www.source-material.org/top-airlines-promises-to-offset-flights-rely-on-phantom-credits/ | A map of projects and a graphic comparing each project area with its reference region. | Borrow the comparison with a reference region. Avoid leaving the data source unnamed. |
| Unearthed and Climate Home on Verra projects, 2023 | https://unearthed.greenpeace.org/2023/10/05/verra-carbon-offsetting-cambodia/ | Figures in text, checked against a second dataset. | Borrow checking a result against a second dataset and saying where they differ. |

Design not observed: the Rangeland Analysis Platform (rangelands.app) and VegMachine. Both are worth one browser look in step 2.

## Methods for judging a per-site trend

Same survey. The last column says how far the agent read; check each paper before citing it on the page.

| Paper | Technique | What it means for the slope class | Read |
| --- | --- | --- | --- |
| Evans and Geerken 2004, J. Arid Environments 57(4), doi:10.1016/S0140-1963(03)00121-6 | Regress NDVI on accumulated rainfall and read the residual trend as non-climatic change (the origin of RESTREND). | A raw slope mixes rainfall and site effects. | DOI record only |
| Wessels, van den Bergh and Scholes 2012, Remote Sensing of Environment 125, doi:10.1016/j.rse.2012.06.022 | Simulated NDVI declines to test what trend tests can detect. | A fixed cut-off has unknown detection limits; the rainfall-residual method also fails under strong degradation. | Abstract |
| Meroni et al. 2017, Int. J. Appl. Earth Obs. Geoinf. 59, doi:10.1016/j.jag.2017.02.016 | Before-after control-impact on NDVI, with about 20 similar control areas drawn near each site. | Nearby controls absorb shared weather. About one third of 15 restoration sites showed a significant effect. | Full text |
| Zhu et al. 2025, Land Use Policy 157, doi:10.1016/j.landusepol.2025.107670 | Per-parcel greening significance compared with the greening rainfall predicts. | Of 36 parcels, 2 greened significantly and 1 beyond rainfall. | Abstract |
| Godwin et al. 2024, Front. Remote Sens. 5, doi:10.3389/frsen.2024.1280712 | Mann-Kendall with block bootstrap and Theil-Sen slopes, set against lagged rainfall and soil moisture. | Many positive slopes were not significant. | Part of the page |
| West et al. 2020, PNAS 117, doi:10.1073/pnas.2004334117 | Synthetic-control counterfactuals from matched non-project land. | The matching itself can be disputed. | DOI record only |

What the survey concludes:
- A per-site slope can show direction and size, not cause. Rainfall dominates short annual series.
- A fixed 0.005 cut-off has no stated error. A trend test shows whether a slope can be told from noise (V3).
- Saying an offset caused a change needs a reference or control comparison (V4). The page already says it makes no such claim; V4 is what would let it say more.
- Rainfall adjustment is an alternative to V4 that needs a rainfall dataset; the survey found no verified public rainfall service.

## Candidate context layers and basemap styles

Survey by a sonnet subagent on 2026-11-19 from the custodians' pages; rows were not re-checked. Licence wording is quoted from the source. A layer goes on the site only after its licence is confirmed and it has a `data/SOURCES.md` row. Loading a layer in QGIS for the prototype needs neither.

SLIP below is `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services`. DCCEEW below is `https://gis.environment.gov.au/gispubmap/rest/services/ogc_services`.

| Theme | Dataset | Load from | Licence | Note |
| --- | --- | --- | --- | --- |
| Land use | Catchment Scale Land Use of Australia, December 2023 (ABARES) | Download only; DEA copy at `data.dea.ga.gov.au/?prefix=projects/abares_clum_2023/` | "Creative Commons Attribution 4.0 International Licence" | 50 m raster, large, no map service found. |
| Land cover | DEA Land Cover, Landsat, Collection 3 (Geoscience Australia) | `https://ows.dea.ga.gov.au/` (layer name not checked) | "Creative Commons Attribution 4.0 International Licence" | 30 m, 1988 to 2025. |
| Mining tenements | Mining Tenements DMIRS-003 | SLIP `/Industry_and_Mining/MapServer/3` | "Creative Commons Attribution 4.0" | Open service; file downloads need a login. |
| Mine sites | MINEDEX DMIRS-001 | SLIP `/Industry_and_Mining/MapServer/0` | "Creative Commons Attribution 4.0" | Points, not mine footprints. |
| Towns | ASGS Edition 3 Urban Centres and Localities, Significant Urban Areas (ABS) | `https://geo.abs.gov.au/arcgis/rest/services/ASGS2021/UCL/MapServer`, `/SUA/MapServer` | Licence not found | Confirm with ABS before public use. |
| Population density | SA2 Regional Population 2024 (ABS) | `https://geo.abs.gov.au/arcgis/rest/services/Hosted/SA2_RP_2024/FeatureServer/0`, field `pop_dens_yr` | Licence not found | SA2 areas are huge in remote WA, so density misleads there. |
| Terrain | 1 Second SRTM-derived DEM 2024 (Geoscience Australia) | `https://services.ga.gov.au/gis/rest/services/DEM_SRTM_1Second_2024/MapServer` | Metadata states CC BY 4.0 | Elevation only; apply hillshade in QGIS. |
| Conservation estate, WA | DBCA Legislated Lands and Waters DBCA-011 | SLIP `/Property_and_Planning/MapServer/15` | "Creative Commons Attribution Non-Commercial 4.0" | Non-commercial terms, as for the offsets register. |
| Conservation estate, national | CAPAD 2024 (DCCEEW) | DCCEEW `/CAPAD/MapServer` | Licence not found | Hidden below about 1:40M. |
| Bioregions | IBRA 7.1 subregions (DCCEEW) | DCCEEW `/IBRA7_Subregions/MapServer` | Licence not found | Confirm licence. |
| Native vegetation, national | NVIS 7.0 extant Major Vegetation Groups (DCCEEW) | DCCEEW `/NVIS_ext_mvg/MapServer` | Licence not found on the service | 100 m raster. |
| Native vegetation, WA | Native Vegetation Extent DPIRD-005 | SLIP `/Environment/MapServer/18` | "Creative Commons Attribution 4.0" | No further updates planned; Perth and Peel excised. |

Not found: a rainfall zone service. State boundary for D2: ABS ASGS 2021 states, `geo.abs.gov.au/arcgis/rest/services/ASGS2021/STE/MapServer` (sublayer 1 generalised), copyright text "Creative Commons Attribution 4.0 International (CC BY 4.0)", checked 2026-11-19.

Esri basemap styles for D3, from `developers.arcgis.com/rest/basemap-styles/`. All are named `arcgis/<name>`.

| Style | Shows |
| --- | --- |
| `light-gray`, `dark-gray` | Muted base for thematic colour; `light-gray` is the current one. |
| `hillshade/light`, `hillshade/dark` | Shaded relief with no competing colour. |
| `terrain` | Terrain with shaded relief. |
| `topographic`, `outdoor` | General topographic reference. |
| `human-geography`, `human-geography-dark` | Settlement and human geography. |
| `imagery`, `imagery/standard`, `imagery/labels` | Satellite imagery, with or without labels. |

Esri's page states 2 million basemap tiles free per month on ArcGIS Location Platform, then a charge per thousand. A basemap switch raises tile use; check the figure against the earlier free-plan check before adding one.
