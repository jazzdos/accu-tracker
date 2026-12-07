# Dashboard site

## What the page shows

A map of the Western Australian ACCU Scheme project areas, coloured by Sentinel-2 NDVI trend by default, with a Colour by switch to the earlier colouring (whether the project changed in this month's register), and a popup per project (change, ACCU issuance and Sentinel-2 NDVI trend). Below the map: a summary, this month's register changes, ACCUs issued by financial year, the coordinate systems used and the download links for the data files.

## Files

- `index.html`: the ACCU page. It loads the ArcGIS Maps SDK, then `config.js`, `dashboard.js` and `app.js`. Its header links to `offsets.html`.
- `offsets.html`: the offsets page. It loads the ArcGIS Maps SDK, then `config.js` and `offsets.js`, and links back to `index.html`.
- `style.css`: layout and colours. The default SDK attribution widget is not styled or hidden.
- `config.js`: runtime settings, committed without a key.
- `dashboard.js`: the page logic (data loading, tables, popup, renderer, notices). Tested under node.
- `app.js`: the SDK glue (map, project layer, basemap).
- `offsets.js`: the page logic and SDK glue for the offsets page, in one classic script. Tested under node by `tests/test_offsets_site.py`.
- `docs/index.html`: the dbt model documentation page. It is built in the deploy and not committed.

Not committed (both are in `.gitignore`): `config.local.js` and `data/`.

## Data contract

`data/manifest.json` is fetched first (`no-cache`), then the five files it names: `summary.json`, `trend-by-project.json`, `changes.json`, `issuance.json` and `project-areas.geojson`. They are served same-origin from `/data/*` and are written by `accu-tracker export` then `accu-tracker upload`, so monthly data needs no rebuild of the site. Each point in `trend-by-project.json` carries an `extent` field: `cea` for a trend measured inside Carbon Estimation Area polygons, `project_area` otherwise.

## Colour by switch, trend classes and popup lines

The Colour by control beside the map has two options: NDVI trend (selected on load) and Register change (the earlier colouring: changed this month or not). Switching swaps the layer renderer and the legend in the browser and fetches no data. Each feature carries a `trend_class` attribute, added by `withChangeFlag` next to `change_flag`.

The class comes from the export and the page never recomputes it. The `project-areas.geojson` properties carry four trend fields on every feature: `trend_class`, `slope_per_year` (the Theil-Sen slope of the annual median NDVI, NDVI per year), `mk_p_value` (the two-sided Mann-Kendall p) and `fitted_years`. They are read from `marts.fct_vegetation_summary`, which uses the same rule as the offsets page: rising or falling when the Mann-Kendall p is below the dbt var `offset_trend_alpha` (0.10) on at least `offset_trend_min_years` (4) fitted years, with the sign of the Theil-Sen slope giving the direction. `withChangeFlag` passes `trend_class` (any other value becomes `not_tested`), `slope_per_year`, `mk_p_value` and `fitted_years` through to the layer so the popup can use them. Classes and labels:

- rising (Rising): p below 0.10 on at least 4 fitted years, slope above 0;
- falling (Falling): p below 0.10 on at least 4 fitted years, slope below 0;
- no_clear_trend (No clear trend): at least 4 fitted years and p 0.10 or above;
- not_tested (Not tested): fewer than 4 fitted years, or the project was not measured.

An export without `trend_class` (an older export) shows every project as Not tested. `TREND_ALPHA` and `TREND_MIN_YEARS` in `dashboard.js` are used for the legend and popup text only, and a test keeps them equal to the dbt defaults.

The colours are constants in `dashboard.js`, the same as `offsets.js` (a test compares them): rising rgb 0,158,115 and falling 204,121,167 (colour-blind safe, not a red and green pair); no_clear_trend a light grey fill rgb 220,220,220 with a rgb 90,90,90 outline; not_tested an unfilled shape with a rgb 40,40,40 outline. Filled trend shapes are drawn at opacity 0.9 (`TREND_FILL_ALPHA`); the Register change colouring keeps its 0.55. The swatches in `style.css` (`.swatch-rising`, `.swatch-falling`, `.swatch-no_clear_trend`, `.swatch-not_tested`) match them, and `tests/test_site.py` checks that. The legend names each class with the number of mapped projects in it and the rule behind it.

The popup adds these lines:

- The NDVI median trend line, for a project with a series: `NDVI median trend: Rising (Mann-Kendall p 0.003 over 9 fitted years; Theil-Sen slope +0.012 NDVI per year). NDVI series 2017 to 2026 (10 years)`, with the class label, the p-value (`below 0.001` under that, otherwise 3 decimals), the fitted years and the signed slope from the export. The series range and its year count cover every year in the project's trend series, so they can exceed the fitted years (post-registration years with enough observations). With fewer than 4 fitted years or no p-value it reads `NDVI median trend: Not tested (N fitted years; at least 4 needed)`, and `NDVI median trend: Not tested` when the attributes carry no `trend_class`.
- Under the NDVI median trend line, where it was measured: `Measured inside the project's Carbon Estimation Areas.` when the series' points carry extent `cea`; `Measured over the whole project area.` for `project_area` or no extent; `Measured over a mix of Carbon Estimation Areas and the whole project area.` when both occur.
- After `No NDVI trend for this project.`, the reason: `It was left out of the Sentinel-2 run.` for environmental plantings and plantation forestry; `NDVI is measured only for environmental plantings and plantation forestry projects.` for every other family, including a missing one. This follows the dashboard code, which names two families, while the Sentinel-2 run's subset (`s2_trend.FAMILIES`) also includes other vegetation; no WA project was in other vegetation at the 2026-10-20 register, and a project in it would get the `NDVI is measured only for ...` text until the popup is changed.

## Offsets page

`offsets.html` maps the Western Australian offset areas, coloured by NDVI trend, with a table of all offsets, a per-offset NDVI table and the list of overlaps with ACCU projects. It shares `style.css`, `config.js` and the SDK pin with the ACCU page; `dashboard.js` and `app.js` are separate files with the same trend classes, labels and colours.

Data contract: `offsets.js` fetches `data/manifest.json` (`no-cache`), checks `format_version` 1, then fetches the four required files named by the offsets manifest entries: `offsets` (`offsets-<sha8>.geojson`, EPSG:4326), `offset-trend` (`offset-trend-<sha8>.json`), `offset-overlap` (`offset-overlap-<sha8>.json`) and `offset-trend-sensitivity` (`offset-trend-sensitivity-<sha8>.json`, the offset counts per trend class at each Mann-Kendall significance level and slope cut-off, shown as the two tables in the Method section). Unsafe file names are rejected as `dashboard.js` rejects them. The export writes the four files all or nothing, and a pre-v2 export (flat/none trend classes) has no sensitivity entry, so it shows the data error instead of mislabelled classes. When the manifest has no `offsets` entry (the export skipped them), the page shows `The WA offsets data is not published yet.` and makes no further fetch. A missing `offset-trend`, `offset-overlap` or `offset-trend-sensitivity` entry next to `offsets`, or a failed download of any of the four, is a data error. The page also reads two OPTIONAL manifest entries, `offset-points` (`offset-points-<sha8>.geojson`) and `wa-boundary` (`wa-boundary-<sha8>.geojson`). An absent entry is not an error. An entry with an unsafe file name is a data error. A listed file that fails to download is skipped with a console warning and the page carries on without it. The data-file links are unchanged.

Colours and legend: offsets are coloured by `trend_class` (rising rgb 0,158,115 and falling 204,121,167, the ACCU page's colours; no_clear_trend a light grey fill rgb 220,220,220 with a rgb 90,90,90 outline; not_tested an unfilled shape with a rgb 40,40,40 outline), filled shapes at opacity 0.9 (`TREND_FILL_ALPHA`), drawn with the page's own `.swatch-offset-*` rules in `style.css`. The ACCU page has its own `.swatch-*` rules for the same classes. The legend names Rising, Falling, No clear trend and Not tested with each class's count, and says, in a rule sentence under it (`legendRule()`), that the classes use a Mann-Kendall p below 0.10 on at least 4 fitted years, with the Theil-Sen slope setting the direction.

Trend: the class and the slope come from the export (`marts.fct_offset_vegetation_summary`). The slope is the Theil-Sen slope of the annual median NDVI from the decision year on, and the class comes from a Mann-Kendall test: rising or falling when the two-sided p is below the dbt var `offset_trend_alpha` (0.10) and the slope is positive or negative, no_clear_trend otherwise, and not_tested with fewer fitted years than the dbt var `offset_trend_min_years` (4). The page never recomputes them, and the ACCU page uses the same rule. `TREND_ALPHA` and `TREND_MIN_YEARS` in `offsets.js` are used for the legend text only, and a test keeps them equal to the dbt defaults.

Selection: a click on an offset polygon or on its id button in the table selects it. Clicks on polygons and on points both select, and the highlight shows on both layers. The layer view highlights the selected offset and releases the previous highlight; a click on empty map keeps the selection. "Zoom to site" fits the view to the selected offset. From 900 px wide the panel sits beside the map (the map takes about two thirds, and the panel is the map's height and scrolls on its own). On narrower screens it sits under the map and selection scrolls it into view; `NARROW_QUERY` in `offsets.js` mirrors the CSS breakpoint. The panel lists type, statutory part, bioregions, stated and computed area (ha), decision year, trend class, slope, Mann-Kendall p-value, fitted years and the small-site flag, then the chart and the NDVI table.

WA only, mask and points: the map layers, bottom to top, are the WA mask, the WA border, the offset polygons and the offset points. The view is constrained to the WA extent taken from the `wa-boundary` file. The minimum zoom is the zoom that fits WA, computed once from the map container size at load (a later window resize does not recompute it), `snapToZoom` is false, and the opening view fits WA. The same limit is also set as `minScale`, because the SDK ignores `minZoom` when the view has no levels of detail (no basemap, as without a local key); with a basemap the two agree. The mask is one polygon built in the page: an outer ring padded around the WA extent, with the WA exterior rings as holes, filled #F5F5F5 at 90 percent with no outline. The border is a 1 px line, rgb(90, 90, 90). The points are 8 px, coloured like the polygons by `trend_class`, and shown only below zoom 11 (`maxScale` 288000, the constant `POINTS_MAX_SCALE`), so small sites are visible at the opening view and give way to their polygons when zoomed in. With either file absent from the manifest the page draws the polygons and opens on `WA_CENTER` and `WA_ZOOM`, with no mask, border or constraints. Coordinate systems: the view is EPSG:3857 (display only) and the source data are EPSG:4326 GeoJSON; the view constraint is computed in Web Mercator metres from the WA bounds, and the mask ring padding is computed in EPSG:4326 degrees (no area or distance is measured from either).

Base map switch and context layers (offsets page): with a key, a select offers the four Esri styles in `BASEMAP_STYLES` (light grey, hillshade, terrain, imagery; light grey is the default) and assigns `map.basemap`, then watches the new basemap for a load failure. Without a key the select stays hidden and the map keeps the light grey default. The free Esri allowance is 2 million basemap tiles a month; with pay-as-you-go off, using it up blocks the basemap until the next billing cycle rather than charging (`docs/plans/2026-10-30-stage-2-design.md`, Esri free-plan check), and the page then shows the basemap notice. Three context layers, off at load and drawn below the WA mask, are loaded live from the custodians: SLIP Mining Tenements DMIRS-003 (Department of Energy, Mines, Industry Regulation and Safety, CC BY 4.0), SLIP DBCA Legislated Lands and Waters DBCA-011 (Department of Biodiversity, Conservation and Attractions, CC BY-NC 4.0) and the DEA Land Cover WMS layer `ga_ls_landcover_c3` (Geoscience Australia, CC BY 4.0). Each checkbox only sets the layer's `visible`; no layer is added or removed after the map is built. The layers are created through the SDK constructors in `CONTEXT_LAYERS` and carry their custodian and licence in `copyright`, which the default attribution widget shows. Each has a row in `data/SOURCES.md` (live service, no fetch, no copy kept or published; DBCA-011 has `redistribute_public` true by the owner's ruling of 2026-11-20, the same as DWER-078; the layer is drawn live, with no copy kept, exported or listed in the manifest, and its CC BY-NC 4.0 credit stays in the footer), and the footer credits each one with its licence link, under "loaded live from the custodian's map service, not modified or stored". `accu-tracker preflip` requires those credit strings (below), and the not-endorsed paragraph names the Department of Energy, Mines, Industry Regulation and Safety and the Department of Biodiversity, Conservation and Attractions.

Chart: an inline SVG built with `createElementNS`, with no chart library. It plots the annual median NDVI by year from the `offset-trend` rows. Fitted years are filled points. Left-out years are hollow grey points: a year before the decision year, or one with fewer than 3 clear observations (`MIN_OBSERVATIONS` in `offsets.js` mirrors the dbt var `min_observations`, and a test checks they match). The Theil-Sen line runs over the fitted years using the exported slope and an intercept computed in the page as the median of NDVI minus slope times year. A dashed line marks the decision year when it falls inside the measured years. The caption gives the slope per year, the Mann-Kendall p and the number of fitted years, with a note when the page's fitted-year count differs from the export's. The SVG has a title and description for screen readers, and the NDVI table is the accessible form of the data. The colours are `--chart-fitted` and `--chart-excluded` in `style.css`, checked with the dataviz palette validator in light and dark. When the offset was compared with its surroundings, the chart also draws the 500 m ring's median NDVI as a 2px grey line (`--chart-ring`, `#7a7a7a` light and `#8c8c8c` dark; the validator's contrast and separation checks pass, its chroma floor does not apply to a neutral) with hollow square markers, under the site points on the same y scale, and the legend names "Offset site" and "Surroundings (500 m ring)". An offset with no ring values draws neither. The Method section has a "Compared with surroundings" paragraph and a list of offset counts per comparison class (`#surroundings-method`, `#surroundings-counts`), filled from the features file. For a greener or browner offset the detail panel's surroundings line adds which side moved, built by `sideClause` in `offsets.js` from the offset's own `trend_class` and the exported `surroundings_ring_class` (for example "Greener than its surroundings: the site rose and its surroundings fell"); a site class of not tested or a missing ring class gives the label alone, and no clear difference or not compared gives no clause. The Method section then says the clause gives the direction of each side over the compared years, not why a change happened, and lists the offsets per clause (`#surroundings-sides-method`, `#surroundings-sides`).

Trust cues: the header shows the offsets as-of date and the imagery window (1 August to 31 October each year, with the years taken from the manifest `offset-trend` window). It also states that NDVI shows greenness, not species, condition or cause, and that a trend flags change, not why. The data section links `manifest.json` and the four offsets files named in the manifest, so any figure can be recomputed.

Table and overlaps: the table of all offsets sorts when a column heading is selected; missing values sort last. The overlap list shows the offset id, the ACCU project id and name, the overlap (ha), its share of the offset and of the project, whether it touches a Carbon Estimation Area, and whether it is a sliver. The section links to `index.html`, because the ACCU page has no deep link.

Coordinate systems: a note read from the manifest states source EPSG:7844, simplified then transformed to EPSG:4326, areas and overlaps in EPSG:3577 in ha, EPSG:3857 for display only, and the EPSG:3577 NDVI grid.

Footer credit: "WA Offsets Register (DWER-078) (c) Government of Western Australia, Department of Water and Environmental Regulation, licensed under CC BY-NC 4.0", with the licence URL https://creativecommons.org/licenses/by-nc/4.0/ as visible text, then a statement that the data was modified (fields selected; areas dissolved, simplified and reprojected; areas, NDVI trends and ACCU overlaps derived), then the CER, DEA (with "Contains modified Copernicus Sentinel data 2015-present.") and Esri paragraphs exactly as on `index.html`. Three paragraphs for the context layers credit the Department of Energy, Mines, Industry Regulation and Safety (CC BY 4.0), the Department of Biodiversity, Conservation and Attractions (CC BY-NC 4.0) and Geoscience Australia for DEA Land Cover (CC BY 4.0), each with a link to its licence. A WA boundary paragraph credits the Australian Bureau of Statistics (ASGS Edition 3, 2021, States and Territories, generalised) with "Based on Australian Bureau of Statistics data (CC BY 4.0)" and a link to the CC BY 4.0 licence, and the not-endorsed paragraph names the Australian Bureau of Statistics. The layer copyright is "Department of Water and Environmental Regulation (CC BY-NC 4.0)".

## ArcGIS Maps SDK pin

The page loads `https://js.arcgis.com/5.1.27/` and the matching `esri/themes/light/main.css`.

- Why an exact patch: since 5.0 the CDN serves `MAJOR.MINOR.PATCH` paths, and `MAJOR.MINOR` alone floats to the newest patch.
- How to bump: `npm view @arcgis/core dist-tags` reads registry metadata only. The bump changes both URLs in `index.html` and in `offsets.html`; then run `pytest -q tests/test_site.py tests/test_offsets_site.py` and check in a browser.
- There is no npm install, no build step and no SRI hash (hashes cannot be computed offline).

## API key

- `config.js` has the form `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "" };`.
- The deploy workflow overwrites `config.js` from the `ARCGIS_API_KEY` secret.
- Locally, `config.local.js` (gitignored, loaded only on `localhost`, `127.0.0.1` and `[::1]`) can set `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "<your key>" };`, where the key is one that allows localhost referrers.
- The production key is limited to Basemap Styles and the CloudFront referrer.
- No key ever enters git; `tests/test_site.py` checks this.

## Local preview

From the repo root. Everything is offline except that the browser loads the SDK from `js.arcgis.com`.

```
conda activate accu-tracker
python -m tests.test_site site/data
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

To see the docs page locally, run `sh scripts/build_dbt_docs.sh site/docs/index.html` from the repository root. Then open `http://127.0.0.1:8000/`. Without a key that allows localhost, the basemap notice shows and the project areas still draw. Only the fixture preview shows the not-published message on `http://127.0.0.1:8000/offsets.html`, because the fixture export has no offsets row. The next subsection fills the offsets page with real data.

### Real data from luminosity

The latest export is in `/mnt/data/accu-tracker/reports/export/` on luminosity (`ssh luminosity`; `luminosity.local` is the LAN fallback when Tailscale is down). Do not list that folder: no `ls`, no glob, no `rsync` without `--files-from`. The reports tree holds hundreds of `*_bytes_*.csv` files and the export folder holds older versioned files too. Read the manifest and fetch only the files it names.

From the repo root with the conda env active:

```
EXPORT="$(mktemp -d)"
scp luminosity:/mnt/data/accu-tracker/reports/export/manifest.json "$EXPORT/manifest.json"
python -c "import json,sys; print(*[e['file'] for e in json.load(open(sys.argv[1]))['files'].values()], sep='\n')" "$EXPORT/manifest.json" \
  | rsync -av --files-from=- luminosity:/mnt/data/accu-tracker/reports/export/ "$EXPORT/"
accu-tracker site preview-data --from "$EXPORT" --to site/data
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

Then open `http://127.0.0.1:8000/offsets.html` (and `http://127.0.0.1:8000/` for the ACCU page).

`accu-tracker site preview-data` checks that `format_version` is 1 and that each file name matches the same safe pattern `site/offsets.js` uses. It copies the manifest and exactly the files it names, and exits 1 with a message otherwise. It does not delete older files already in `site/data/`; empty the folder first for an exact copy.

The export carries only published fields, so nothing withheld reaches the local copy. `site/data/` is gitignored and nothing under it is committed.

## When the basemap is blocked

With no key, a refused key or the monthly allowance used up, the basemap notice shows and the project layer stays. If the SDK itself fails to load, a map notice shows and the tables still render.

## Attribution

The default attribution widget is kept (Powered by Esri and the data providers). The project layer's copyright adds the Clean Energy Regulator. The footer credits the CER and DEA (with licences) and Esri. The offsets page adds the WA Offsets Register (DWER-078) credit to the Department of Water and Environmental Regulation under CC BY-NC 4.0, and its layer copyright is "Department of Water and Environmental Regulation (CC BY-NC 4.0)". It also credits the three context layers (DMIRS-003, DBCA-011 and DEA Land Cover), whose `copyright` strings in `offsets.js` carry the same custodian and licence. Keep these in step with `data/SOURCES.md`; the DEA row is pending story st-236f. The preflip check (st-2960) looks for these strings.

## Pre-flip check

Before `var.public = true`, run `accu-tracker preflip --site site/ --export <export dir> [--sources data/SOURCES.md] [--deny TERM]`. It runs three checks: every source behind a table in the export manifest has `redistribute_public` true in `data/SOURCES.md`; `index.html` carries the CER, DEA and Esri attribution strings, and `offsets.html` does too when it exists in the site folder, together with the "WA Offsets Register (DWER-078)", "licensed under CC BY-NC 4.0", "Based on Australian Bureau of Statistics data (CC BY 4.0)", "Mining Tenements (DMIRS-003), Department of Energy, Mines, Industry Regulation and Safety, CC BY 4.0", "Legislated Lands and Waters (DBCA-011), Department of Biodiversity, Conservation and Attractions, CC BY-NC 4.0" and "DEA Land Cover (Landsat, Collection 3), Geoscience Australia, CC BY 4.0" strings; and no site file or export JSON/GeoJSON holds a home path, an email address or a `--deny` term (owner user name or local hostname; repeatable, also read from the comma-separated env var `ACCU_TRACKER_PREFLIP_DENY`). The sources check also fails when `trend.parquet` or `trend-by-project.json` holds rows with `extent` `cea` while the CEA source row is not true; the failure names the file and the row count. Exit code 0 means every check passed, 1 means at least one failed (each failure is printed to stderr with its file) or an input directory or the manifest is missing. On real data check 1 fails for the trend table until the DEA row exists in `data/SOURCES.md` (story st-236f).

### CEA-masked trend rows

CEA-masked trend rows (`extent` `cea`) are withheld from `trend.parquet` and `trend-by-project.json` only while the CEA source row in `data/SOURCES.md` is false or missing. The row is currently true (the owner's decision of 2026-11-14, CER was not asked), so those rows are published. If the row is set to false or removed, the export prints the withheld count and records it as `withheld_cea_rows` in `manifest.json` (0 when nothing is withheld), and projects whose trend is CEA-masked show the no-trend message ('No NDVI trend for this project.'). The local analysis uses the CEA either way.

## Browser check before the first deploy

Cloud sessions cannot reach `js.arcgis.com`, so confirm in a browser:

- the 5.1.27 module entry and `main.css` load;
- `$arcgis.import` accepts the `@arcgis/core/...js` specifiers;
- the polygons draw coloured, with popups;
- the Colour by switch changes the polygon colours and the legend, with NDVI trend selected on load;
- the attribution widget shows;
- a wrong key shows the basemap notice with no sign-in prompt;
- on the offsets page, the offset polygons draw coloured by trend class with the legend;
- on the offsets page, a map click and a table id each select an offset and fill its NDVI table;
- on the offsets page at 1280 px, the panel sits beside the map and scrolls on its own; at 390 px it sits under the map, scrolls into view on selection, and the page has no horizontal scroll;
- on the offsets page, the selected offset is highlighted and the previous highlight clears;
- on the offsets page, "Zoom to site" zooms to the selected offset;
- on the offsets page, the chart shows filled and hollow points, the fit line, the dashed decision line and the caption;
- on the offsets page, the data-file links open;
- on the offsets page, the column headings sort the table;
- the link to the ACCU page works from the offsets page, and the link to the offsets page works from the ACCU page.

## Tests

`pytest -q tests/test_site.py tests/test_offsets_site.py`. The node checks skip when node is missing.
