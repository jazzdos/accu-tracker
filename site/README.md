# Dashboard site

## What the page shows

A map of the Western Australian ACCU Scheme project areas, coloured by Sentinel-2 NDVI trend by default, with a Colour by switch to the earlier colouring (whether the project changed in this month's register), and a popup per project (change, ACCU issuance and Sentinel-2 NDVI trend). Below the map: a summary, this month's register changes, ACCUs issued by financial year, the coordinate systems used and the download links for the data files.

## Files

- `index.html`: the page. It loads the ArcGIS Maps SDK, then `config.js`, `dashboard.js` and `app.js`.
- `style.css`: layout and colours. The default SDK attribution widget is not styled or hidden.
- `config.js`: runtime settings, committed without a key.
- `dashboard.js`: the page logic (data loading, tables, popup, renderer, notices). Tested under node.
- `app.js`: the SDK glue (map, project layer, basemap).

Not committed (both are in `.gitignore`): `config.local.js` and `data/`.

## Data contract

`data/manifest.json` is fetched first (`no-cache`), then the five files it names: `summary.json`, `trend-by-project.json`, `changes.json`, `issuance.json` and `project-areas.geojson`. They are served same-origin from `/data/*` and are written by `accu-tracker export` then `accu-tracker upload`, so monthly data needs no rebuild of the site. Each point in `trend-by-project.json` carries an `extent` field: `cea` for a trend measured inside Carbon Estimation Area polygons, `project_area` otherwise.

## Colour by switch, trend classes and popup lines

The Colour by control beside the map has two options: NDVI trend (selected on load) and Register change (the earlier colouring: changed this month or not). Switching swaps the layer renderer and the legend in the browser and fetches no data. Each feature carries a `trend_class` attribute, added by `withChangeFlag` next to `change_flag`.

The slope is the least-squares slope of `ndvi_median` on year from `trend-by-project.json` (`ndviSlope`). Classes:

- rising: the slope is more than +0.005 per year;
- falling: the slope is less than -0.005 per year;
- flat (shown as Little change): any other slope;
- none: the project has no series or fewer than two years.

The thresholds are strict (exactly +0.005 or -0.005 is flat) and are compared with a 1e-9 tolerance so floating-point noise cannot tip a boundary slope.

The colours are constants in `dashboard.js`: rising rgb 0,158,115; falling 204,121,167; flat 240,228,66; none 94,114,128 (the same grey as Register change's unchanged). They are colour-blind safe and not a red and green pair. The swatches in `style.css` match them, and `tests/test_site.py` checks that. The legend states each threshold and the number of mapped projects in the class.

The popup adds two sentences:

- Under the NDVI median trend line, where it was measured: `Measured inside the project's Carbon Estimation Areas.` when the series' points carry extent `cea`; `Measured over the whole project area.` for `project_area` or no extent; `Measured over a mix of Carbon Estimation Areas and the whole project area.` when both occur.
- After `No NDVI trend for this project.`, the reason: `It was left out of the Sentinel-2 run.` for environmental plantings and plantation forestry; `NDVI is measured only for environmental plantings and plantation forestry projects.` for every other family, including a missing one.

## ArcGIS Maps SDK pin

The page loads `https://js.arcgis.com/5.1.27/` and the matching `esri/themes/light/main.css`.

- Why an exact patch: since 5.0 the CDN serves `MAJOR.MINOR.PATCH` paths, and `MAJOR.MINOR` alone floats to the newest patch.
- How to bump: `npm view @arcgis/core dist-tags` reads registry metadata only. Change both URLs in `index.html`, run `pytest -q tests/test_site.py`, then check in a browser.
- There is no npm install, no build step and no SRI hash (hashes cannot be computed offline).

## API key

- `config.js` has the form `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "" };`.
- The deploy workflow overwrites `config.js` from the `ARCGIS_API_KEY` secret.
- Locally, `config.local.js` (gitignored, loaded only on `localhost`, `127.0.0.1` and `[::1]`) can set `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "<your key>" };`, where the key is one that allows localhost referrers.
- The production key is limited to Basemap Styles and the CloudFront referrer.
- No key ever enters git; `tests/test_site.py` checks this.

## Local preview

From the repo root. Everything is offline except that the browser loads the SDK from `js.arcgis.com`, which is a download on a metered link.

```
conda activate accu-tracker
python -m tests.test_site site/data
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

Then open `http://127.0.0.1:8000/`. Without a key that allows localhost, the basemap notice shows and the project areas still draw.

## When the basemap is blocked

With no key, a refused key or the monthly allowance used up, the basemap notice shows and the project layer stays. If the SDK itself fails to load, a map notice shows and the tables still render.

## Attribution

The default attribution widget is kept (Powered by Esri and the data providers). The project layer's copyright adds the Clean Energy Regulator. The footer credits the CER and DEA (with licences) and Esri. Keep these in step with `data/SOURCES.md`; the DEA row is pending story st-236f. The preflip check (st-2960) looks for these strings.

## Pre-flip check

Before `var.public = true`, run `accu-tracker preflip --site site/ --export <export dir> [--sources data/SOURCES.md] [--deny TERM]`. It runs three checks: every source behind a table in the export manifest has `redistribute_public` true in `data/SOURCES.md`; `index.html` carries the CER, DEA and Esri attribution strings; and no site file or export JSON/GeoJSON holds a home path, an email address or a `--deny` term (owner user name or local hostname; repeatable, also read from the comma-separated env var `ACCU_TRACKER_PREFLIP_DENY`). The sources check also fails when `trend.parquet` or `trend-by-project.json` holds rows with `extent` `cea` while the CEA source row is not true; the failure names the file and the row count. Exit code 0 means every check passed, 1 means at least one failed (each failure is printed to stderr with its file) or an input directory or the manifest is missing. On real data check 1 fails for the trend table until the DEA row exists in `data/SOURCES.md` (story st-236f).

### CEA-masked trend rows

CEA-masked trend rows (`extent` `cea`) are withheld from `trend.parquet` and `trend-by-project.json` only while the CEA source row in `data/SOURCES.md` is false or missing. The row is currently true (Jarrod's decision of 2026-11-14, CER was not asked), so those rows are published. If the row is set to false or removed, the export prints the withheld count and records it as `withheld_cea_rows` in `manifest.json` (0 when nothing is withheld), and projects whose trend is CEA-masked show the no-trend message ('No NDVI trend for this project.'). The local analysis uses the CEA either way.

## Browser check before the first deploy

Cloud sessions cannot reach `js.arcgis.com`, so confirm in a browser:

- the 5.1.27 module entry and `main.css` load;
- `$arcgis.import` accepts the `@arcgis/core/...js` specifiers;
- the polygons draw coloured, with popups;
- the Colour by switch changes the polygon colours and the legend, with NDVI trend selected on load;
- the attribution widget shows;
- a wrong key shows the basemap notice with no sign-in prompt.

## Tests

`pytest -q tests/test_site.py`. The node checks skip when node is missing.
