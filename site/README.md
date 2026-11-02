# Dashboard site

## What the page shows

A map of the Western Australian ACCU Scheme project areas, coloured by whether the project changed in this month's register, with a popup per project (change, ACCU issuance and Sentinel-2 NDVI trend). Below the map: a summary, this month's register changes, ACCUs issued by financial year, the coordinate systems used and the download links for the data files.

## Files

- `index.html`: the page. It loads the ArcGIS Maps SDK, then `config.js`, `dashboard.js` and `app.js`.
- `style.css`: layout and colours. The default SDK attribution widget is not styled or hidden.
- `config.js`: runtime settings, committed without a key.
- `dashboard.js`: the page logic (data loading, tables, popup, renderer, notices). Tested under node.
- `app.js`: the SDK glue (map, project layer, basemap).

Not committed (both are in `.gitignore`): `config.local.js` and `data/`.

## Data contract

`data/manifest.json` is fetched first (`no-cache`), then the five files it names: `summary.json`, `trend-by-project.json`, `changes.json`, `issuance.json` and `project-areas.geojson`. They are served same-origin from `/data/*` and are written by `accu-tracker export` then `accu-tracker upload`, so monthly data needs no rebuild of the site.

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

## Browser check before the first deploy

Cloud sessions cannot reach `js.arcgis.com`, so confirm in a browser:

- the 5.1.27 module entry and `main.css` load;
- `$arcgis.import` accepts the `@arcgis/core/...js` specifiers;
- the polygons draw coloured, with popups;
- the attribution widget shows;
- a wrong key shows the basemap notice with no sign-in prompt.

## Tests

`pytest -q tests/test_site.py`. The node checks skip when node is missing.
