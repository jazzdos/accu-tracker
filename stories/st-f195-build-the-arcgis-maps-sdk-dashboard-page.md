---
id: st-f195
title: Build the ArcGIS Maps SDK dashboard page in site/
type: feature
epic: st-b8dc
priority: P1
complexity: hard
depends_on: [st-9b9f, st-2968]
touches: [.gitignore, docs/research/framework-findings.md, site/README.md, site/app.js, site/config.js, site/dashboard.js, site/index.html, site/style.css, tests/test_site.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-02
---
## Description

Design section 4: one static page in `site/` built on the ArcGIS Maps SDK for JavaScript, loaded from Esri's CDN at an exact pinned version (no npm install). The page fetches `data/manifest.json` first, then the files it names, so monthly data needs no rebuild.

Content:
- Map of WA project areas from the export's GeoJSON (S3-hosted layer), coloured by the change flag, with each project's NDVI trend (from the per-project trend JSON) in the popup.
- A table of this month's register changes and an issuance table from the export JSON.
- Default attribution widget kept: "Powered by Esri" and data providers; the page also credits the Clean Energy Regulator and Digital Earth Australia with their licences.
- Basemap-blocked notice: if the basemap fails to load (allowance exceeded or key refused), show a notice and keep rendering the project layer.
- API key: read from a `config.js` that the deploy workflow writes from a GitHub secret; locally from a gitignored `site/config.local.js`. No key in the repo.
- Local preview: a documented `python -m http.server` command over `site/` with a fixture `data/` copied from the fixture export.

Tests (pytest, offline) check the HTML and JS statically; `node --check` runs on the JS files when node is available.

## Acceptance Criteria

- [ ] `site/index.html` loads the ArcGIS Maps SDK from `js.arcgis.com` at an exact version (pytest regex rejects floating versions).
- [ ] The page script requests `data/manifest.json` before any other data file (pytest on the script source order or a small JS unit under node).
- [ ] The bundle contains "Clean Energy Regulator", "Digital Earth Australia" and does not disable the attribution widget (pytest).
- [ ] A basemap-error handler shows a visible notice element and leaves the project layer added (pytest finds the handler and element id).
- [ ] No file under `site/` matches an ArcGIS API key pattern, and `site/config.local.js` is gitignored (pytest and `git check-ignore`).
- [ ] `node --check` passes on every `site/*.js` file.
- [ ] `site/README.md` gives the local preview command; story notes include a screenshot of the preview with fixture data.

## Implementation Plan

# Plan: st-f195, the ArcGIS Maps SDK dashboard page in site/

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-f195, branch story/st-f195, HEAD 1fcd4b3)

- Both prerequisites have merged. st-9b9f: `src/accu_tracker/export.py` `run_export(paths, sources_md, *, now=None)` writes `<stem>-<sha8>.<ext>` files and then `manifest.json` (`format_version` 1, `generated_at`, `as_of`, `files: {logical: {file, sha256, rows, as_of, generated_at, ...}}`). st-2968: `project-areas-<sha8>.geojson` is listed with `source_crs` EPSG:7844, `target_crs` EPSG:4326, `transformation`, `simplify_tolerance` 0.0001, `simplify_unit` degree, `simplify_crs` and `boundaries_as_of`. Feature properties are exactly `project_id, name, method_family, changed` (bool). `upload.py` already accepts `.geojson`.
- There are 9 logical names: four parquet files, plus summary.json, trend-by-project.json, changes.json, issuance.json and project-areas.geojson. The trend entries carry `crs` ["EPSG:3577"], `resolution_m` [10.0] and `resolution_unit` metre.
- I built a fixture export in the scratchpad: about 35 s from scratch, offline. Results:
  - `as_of` is 2026-11-20.
  - There are 4 changes: EOP100702 proponent, EOP100974 method, ERF101339 is_revoked, and ERF101385 new.
  - issuance.json has 630 rows. KACCU totals 1,815,342 and NKACCU 0.
  - There are 5 WA features. Only ERF101339 has `changed` true.
  - All 5 projects have a trend series.
  - The transformation string is "GDA2020 to WGS 84 (2) (with axis order normalized for visualization)".
- Hosting is same-origin. CloudFront sends `/data/manifest.json` (60 s TTL) and `/data/*` to the data bucket, and `/` to the site bucket. Upload uses the `data/` prefix. So the page can fetch the relative URL `data/manifest.json`. Story st-5fe4 will write `site/config.js` from `secrets.ARCGIS_API_KEY` and sync `site/`, excluding `data/*`, `config.local.js` and README. Story st-2960 (preflip) will scan the site bundle for the CER, DEA and Esri credit strings and for home paths and emails.
- `.gitignore` currently re-includes every `data/` directory (`!data/`), so `site/data/manifest.json` is not ignored today. Only `*.geojson` is. `site/config.local.js` is not ignored either. I tested two appended rules in a scratch repo: `site/config.local.js` and `site/data/`. They ignore exactly those paths and leave `site/config.js`, `site/index.html` and the root `data/SOURCES.md` behaviour unchanged.
- Tools and environment:
  - node v22.23.4 and git are on PATH, including under `conda run -n accu-tracker`. GitHub ubuntu runners also have node, so the node tests run in CI.
  - `google-chrome` is installed. A headless screenshot of a local page works with `--no-sandbox --virtual-time-budget`, about 3.5 s.
  - Use `conda run -n accu-tracker <cmd>` (micromamba shim). The env's `accu_tracker` resolves to the main checkout, so worktree scripts need `PYTHONPATH=src`.
- Network from this session:
  - Blocked (proxy 403 or DNS): js.arcgis.com, developers.arcgis.com, community.esri.com, jsdelivr and unpkg.
  - Reachable: the npm registry metadata. `npm view @arcgis/core dist-tags` gives latest **5.1.27**, published 2026-10-07. 5.0.0 to 5.0.19 and 5.1.0 to 5.1.27 exist.
  - Esri's 5.0 release notes (seen through web search) say the 5.x CDN serves exact `MAJOR.MINOR.PATCH` paths such as `https://js.arcgis.com/5.0.0/`. `MAJOR.MINOR` (e.g. `5.1`) floats to the latest patch.
  - The 5.x main entry is one module script that also provides the global `$arcgis.import()`.
- `data/SOURCES.md` has no DEA row yet (st-236f is open). The preview builder therefore writes its own fixture SOURCES.md with all three sources set to true. The repo file is never touched.
- CLAUDE.md requires a row in `docs/research/framework-findings.md` for every framework touchpoint. That file is outside the story's declared touches. Every prior story added its row, and st-2968's scope note records Jarrod asking for it. So step 9 adds one row.

## Design

The page is static and has no build step. Only Esri's CDN is external.

- `site/index.html` loads, in this order:
  1. `https://js.arcgis.com/5.1.27/esri/themes/light/main.css` and `style.css`.
  2. `<script type="module" src="https://js.arcgis.com/5.1.27/">`.
  3. The deferred classic scripts `config.js`, `dashboard.js` and `app.js`.
- `site/dashboard.js` holds all the page logic and needs no SDK. It is a UMD classic script, so the browser gets `window.AccuDashboard` and node gets it through `require`. It covers:
  - `loadData(fetchFn)`: fetches the manifest first with `cache: "no-cache"`, validates the bare file name of every needed entry before fetching anything else, then fetches the 5 page files in parallel.
  - Change flag and renderer: adds a string `change_flag` property, because GeoJSONLayer has no boolean field type.
  - Popup HTML: the NDVI series with an OLS slope, this month's change and the ACCUs issued, all escaped.
  - Tables: issuance totals by financial year (not 57k raw rows on real data), the changes table and the summary.
  - A CRS note built from the manifest, covering EPSG:7844, EPSG:4326 with the transformation, EPSG:3857 (display only, P-174), and the EPSG:3577 10 m grid (P-313).
  - Download links.
  - `watchBasemap`: reports `no-key` or `load-failed` once and never touches the map's layers.
  - `showBasemapNotice` and DOM rendering through `textContent` only.
- `site/app.js` is the thin SDK glue, run in order:
  1. Load `config.local.js` only on localhost or 127.0.0.1.
  2. Run `loadData`, then render the tables.
  3. Wait for `$arcgis`, counting polls (a 20 s budget).
  4. Run `$arcgis.import` with the `@arcgis/core/...js` modules.
  5. Build a GeoJSONLayer from a Blob URL of the flagged collection. It has a CER `copyright`, so CER shows in the attribution widget.
  6. Create `Map({ basemap: key ? "arcgis/light-gray" : null, layers: [projectLayer] })` and `MapView` with a fixed `spatialReference` 3857, so the layer draws without a basemap.
  7. Wire the basemap watch to the notice.

  The default view UI, including the attribution widget, is left alone. app.js exposes `window.AccuApp.ready`, which resolves to "map", "no-sdk", "no-data" or "map-error".
- `site/config.js` is committed without a key: `window.ACCU_TRACKER_CONFIG = { arcgisApiKey: "" };`. Deploy overwrites it. `site/config.local.js` is gitignored.
- `site/data/` is gitignored. It is filled for the preview by `python -m tests.test_site site/data`, which builds the fixture warehouse and export offline and copies the manifest and the files it names.
- Footer credits:
  - CER: "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 International licence (CC BY 4.0)", the same wording as data/SOURCES.md.
  - DEA: "Digital Earth Australia ... © Commonwealth of Australia (Geoscience Australia), CC BY 4.0; contains modified Copernicus Sentinel data".
  - Esri: "Powered by Esri".
  - A no-endorsement line.

## Steps

1. Part 1, tests first. Create `tests/test_site.py` with these helpers:
   - `write_fixture_sources`, `export_fixture(warehouse, work)`, `copy_export(export_dir, dest)`, `build_fixture_warehouse(root)` and `build_preview_data(dest)`.
   - A `__main__` entry for `python -m tests.test_site site/data`.
   - Session fixtures `fixture_export` (from conftest `warehouse`) and `node` (skips when node is missing).
   - A node harness `run_js` with a fake DOM and a fake fetch over an export directory.
   - The dashboard.js tests listed below. Run them and see them fail.
2. Part 1: implement `site/dashboard.js` to the contract in task T1. Green.
3. Part 2, tests first. Append static and vm tests to `tests/test_site.py` (listed below). Red.
4. Part 2: create `site/config.js`, `site/app.js`, `site/index.html` and `site/style.css`, and append the two `.gitignore` rules. Green.
5. Part 2: write `site/README.md`. It covers:
   - files, the data contract and config.js format;
   - the local preview commands;
   - how to bump the SDK pin;
   - the basemap behaviour and the attribution rules;
   - the browser check before deploy.
6. Part 3: append the st-f195 row to `docs/research/framework-findings.md`.
7. Part 3: run `PYTHONPATH=src conda run -n accu-tracker python -m tests.test_site site/data`, serve `site/` on 127.0.0.1:8000 and take a headless Chrome screenshot. Use `--no-proxy-server --host-resolver-rules="MAP js.arcgis.com ~NOTFOUND"`, so nothing is downloaded and the result is deterministic. Save it to `/tmp/claude-0/-home-user/b778e024-30e7-5971-9517-a7a2eea24009/scratchpad/st-f195/preview.png`. The orchestrator records the path in a story note.
8. Gate, one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, each run through `conda run -n accu-tracker`.

## What each test proves (tests/test_site.py)

Part 1 (node tests skip without node):

| Test | Proves |
| --- | --- |
| `test_copy_export_copies_the_manifest_and_every_named_file` | The preview data is exactly the manifest plus the files it names, byte for byte |
| `test_every_site_script_passes_node_check` | AC: `node --check` passes on every `site/*.js` |
| `test_dashboard_is_a_classic_script_without_html_injection` | It loads with a plain `<script>`, has no innerHTML or document.write, and no console output |
| `test_load_data_requests_the_manifest_before_any_other_file` | AC2 on the real fixture export: the first call is `data/manifest.json` with no-cache, no other request starts before the manifest arrives, then exactly the 5 manifest-named files |
| `test_load_data_reports_a_missing_manifest` | A 404 manifest gives an error naming the URL and status, and nothing else is fetched |
| `test_load_data_refuses_unsafe_or_incomplete_manifests` | A `../` file name, a missing entry or a wrong format_version is refused before any data fetch |
| `test_change_flag_and_renderer` | The change flag is "changed" only for ERF101339, the properties are exact, the input is not mutated, and the renderer is unique-value on change_flag |
| `test_issuance_by_year_matches_the_summary` | Issuance-table totals equal summary totals, one row per financial year, newest first |
| `test_ndvi_slope` | OLS slope is correct, ignores nulls, and is null with fewer than two years |
| `test_popup_shows_change_issuance_and_ndvi_and_escapes_html` | The popup has the NDVI years and slope, the change columns and ACCUs issued; it escapes HTML and handles a project without a trend |
| `test_crs_note_records_every_crs_and_the_transformation` | P-313 on the page: source, target, display and NDVI-grid CRS, the transformation, and the tolerance and unit |
| `test_watch_basemap_reports_a_blocked_basemap_once` | No key, load rejected, failed base layer, Collection-style layers, repeated layerview errors, a non-basemap layer, load() fallback, and the all-OK case |
| `test_basemap_notice_shows_and_leaves_the_project_layer` | AC4 behaviour: the notice becomes visible with "Project areas are still drawn", map layers are unchanged and no add or remove call is made |
| `test_render_page_fills_summary_tables_and_downloads` | Summary, changes table (4 rows) and issuance table are filled; download links point at `data/<file>` for all 9 entries |
| `test_render_table_shows_the_empty_text` | Empty tables show a message; an unknown id returns false |
| `test_data_file_url_accepts_bare_names_only` | Path traversal, subpaths and URLs are rejected |

Part 2:

| Test | Proves |
| --- | --- |
| `test_index_loads_the_sdk_from_js_arcgis_com_at_an_exact_version` | AC1: every js.arcgis.com URL carries the same exact MAJOR.MINOR.PATCH and the SDK is a module script |
| `test_exact_version_check_rejects_floating_versions` (parametrized) | AC1: the regex rejects 5.1, 5, next, latest, 5.x, 5.1.x and 5.1.27-next.3, and accepts 5.1.27 |
| `test_index_loads_config_dashboard_and_app_after_the_sdk_in_order` | Script order and `defer`; no inline scripts; no other external hosts |
| `test_page_hard_codes_no_data_file_but_the_manifest` | AC2 statically: the only `data/...` literal in the page and scripts is `data/manifest.json` |
| `test_credits_name_cer_dea_and_esri_with_licences` | AC3: the CER and DEA paragraphs each carry CC BY 4.0, and "Powered by Esri" is present |
| `test_attribution_widget_is_not_disabled` | AC3: no `ui` access or option, hide-attribution, attribution-mode, `esri-attribution` selector or attribution:false |
| `test_basemap_notice_element_and_handler_are_wired` | AC4 statically: `#basemap-notice` is hidden with role status; app.js calls `watchBasemap` and `showBasemapNotice` and builds the Map with `layers: [projectLayer]`; no remove calls anywhere |
| `test_key_patterns_catch_a_synthetic_key` and `test_no_arcgis_api_key_in_committable_site_files` | AC5, first half, over `git ls-files --cached --others --exclude-standard site` |
| `test_local_config_and_preview_data_are_gitignored` | AC5, second half: `git check-ignore` matches config.local.js and site/data/ but no shipped file |
| `test_config_js_ships_without_a_key` | config.js has an empty key and the documented format for st-5fe4 |
| `test_readme_gives_the_local_preview_command` | AC7 (text) |
| `test_site_files_have_no_home_paths_or_email_addresses` | Anticipates the st-2960 preflip |
| `test_app_reads_the_manifest_first_and_adds_the_project_layer_without_a_key` | The real app.js in a node vm with a stub SDK: manifest first, Map built with the project layer and no basemap, no-key notice shown, view in 3857, popup wired |
| `test_app_keeps_the_project_layer_when_the_basemap_is_refused` | Key set, basemap refused: load-failed notice shown, layer kept, no remove calls; a healthy basemap shows no notice |
| `test_app_without_the_sdk_shows_the_map_notice_and_still_renders_tables` | No SDK: map notice shown, tables still rendered |
| `test_app_with_no_manifest_shows_the_data_error_and_skips_the_map` | Data error shown; the SDK is never imported |
| `test_app_loads_config_local_js_only_on_localhost` | The local key file is requested only on 127.0.0.1 and localhost |

## Risks and limits (report to Jarrod)

- js.arcgis.com and Esri's docs are unreachable from cloud sessions. The following were not run in a real browser here:
  - the exact 5.x CDN entry tag;
  - the 5.x `esri/themes/light/main.css` path;
  - the `@arcgis/core/...js` specifiers for `$arcgis.import`;
  - `Basemap.loadAll`;
  - whether a refused key triggers the IdentityManager sign-in prompt.

  These are confined to app.js. They are covered by the stub-SDK vm test and listed in site/README.md as a browser check on lux before the first deploy.
- The screenshot taken here shows the fixture data in the tables and summary, with the map area showing the SDK-unavailable notice. A screenshot with the rendered map needs one of two things: js.arcgis.com allowed in the session's network settings, or Jarrod running the preview on lux. Loading the SDK there is a download on the metered link, so it is his call.
- The DEA licence wording in the credits is CC BY 4.0 plus the Copernicus notice. st-236f will quote DEA's published terms into data/SOURCES.md. If they differ, the footer must follow, and the README says so.
- No SRI hashes on the CDN tags: they cannot be computed offline.

## Implementation Notes

- 2026-11-02T14:37:59.097Z: Preview screenshots with fixture data (cloud session scratchpad; the final report sends them to Jarrod): /tmp/claude-0/-home-user/b778e024-30e7-5971-9517-a7a2eea24009/scratchpad/st-f195/preview.png (top: header 'Register as of 2026-11-20', the map frame and legend, summary 21 projects, 21 WA, 1,815,342 ACCUs, 4 changes, 5 areas) and .../st-f195/preview-bottom.png (issuance by financial year, the CRS note: EPSG:7844 simplified 0.0001 degree, EPSG:4326 via 'GDA2020 to WGS 84 (2)', EPSG:3857 display only, EPSG:3577 10 m grid, the 9 download links and the credits footer for CER, DEA and Esri). Built with python -m tests.test_site site/data and served by python -m http.server from site/. Limit: js.arcgis.com is blocked from cloud sessions, so the SDK, live map, basemap and attribution widget were not rendered; the map frame is empty. A rendered-map screenshot needs js.arcgis.com allowed or a preview on lux (site/README.md lists the browser check). Cosmetic follow-ups seen in the preview, not fixed: '(1 rows)' wording in the download list, and narrow table columns wrapping mid-word.
