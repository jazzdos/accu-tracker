---
id: st-60a1
title: Build the offsets page on the exported offsets files
type: feature
epic: st-94ef
priority: P1
complexity: hard
depends_on: [st-0d50]
touches: [.github/workflows/site.yml, README.md, docs/research/framework-findings.md, site/README.md, site/index.html, site/offsets.html, site/offsets.js, site/style.css, src/accu_tracker/preflip.py, tests/test_offsets_docs.py, tests/test_offsets_site.py, tests/test_preflip.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---
## Description

Build the offsets page, `site/offsets.html`, on the files the previous story exports (epic; design `docs/plans/2026-11-18-offsets-page-design.md`, section "Page"). The ACCU page must keep working unchanged.

The existing site (`site/README.md`): static HTML/JS, no build step, no npm. `site/index.html` loads the ArcGIS Maps SDK pinned at `https://js.arcgis.com/5.1.27/` (`:8,10`) and `config.js` (the ArcGIS key; the deploy workflow overwrites it from a secret). `site/dashboard.js:13-21,70-95` reads `data/manifest.json` with `no-cache`, checks `format_version`, validates each manifest file name, then fetches the files from `data/`; `site/app.js` draws a `GeoJSONLayer`. Reuse those patterns in a new `site/offsets.js`; do not edit `dashboard.js` or `app.js`. `site/style.css` is shared.

The export's offsets entries (logical names): `offsets` (GeoJSON in EPSG:4326, properties `offset_id`, `offset_type`, `statutory_part`, `offset_bioregions`, `stated_area_ha`, `computed_area_ha`, `decision_year`, `trend_class`, `slope_per_year`, `is_small_site`), `offset-trend` (`offset_id`, `year`, `ndvi_median`, `valid_fraction`, `observation_count`) and `offset-overlap` (`offset_id`, `project_id`, `project_name`, `overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea`, `is_sliver`). Each entry carries `licence` and `attribution`. Read the actual names and fields from `src/accu_tracker/export.py` as merged.

Page contents:

- A header naming the page and a link to `index.html`; `site/index.html` gains a link to `offsets.html` (the only change to the ACCU page).
- A map of the offsets coloured by `trend_class` (rising, falling, flat, none) with a legend. Use distinct colours that do not rely on red/green alone.
- Selecting an offset (map click or table row) shows its NDVI median by year, as a small inline SVG chart or table, plus its properties.
- A sortable table of all offsets (id, type, statutory part, stated and computed area, decision year, trend class, slope).
- The overlap list: offset id, ACCU project id and name, overlap ha and shares, with a link to `index.html`. The ACCU page has no deep link; do not add one.
- A footer: DWER credit "WA Offsets Register (DWER-078) © Government of Western Australia, Department of Water and Environmental Regulation, licensed under CC BY-NC 4.0" with a link to https://creativecommons.org/licenses/by-nc/4.0/ and a statement that the data was simplified and NDVI derived from it; plus the CER, DEA (with its Copernicus wording) and Esri credits as worded in `site/index.html:47-52`.
- When the manifest has no `offsets` entry (the export skipped them), the page shows a message saying the offsets data is not published yet and makes no further fetch, instead of throwing.

Also:

- `src/accu_tracker/preflip.py`: `check_attributions` (`ATTRIBUTIONS` at `:34-38` covers `index.html`) also checks `offsets.html` when it exists in the site folder, for "Department of Water and Environmental Regulation", "CC BY-NC 4.0" and the CER, DEA and Esri phrases. `check_leaks` must scan the new files (check it already globs them).
- `.github/workflows/site.yml:43` invalidation list adds `/offsets.html` and `/offsets.js`; `tests/test_site_workflow.py::test_invalidation_covers_every_deployed_file_and_never_uses_a_wildcard` enforces this.
- `site/README.md` documents the page and its files.
- Tests in a new `tests/test_offsets_site.py` in the style of `tests/test_site.py` (HTML parsing; node checks skipped when node is absent; the no-key check).

## Acceptance Criteria

- [ ] `site/offsets.html` and `site/offsets.js` exist; `site/index.html` links to `offsets.html` and `site/offsets.html` links to `index.html` (test).
- [ ] `site/offsets.html` loads the ArcGIS SDK at exactly `https://js.arcgis.com/5.1.27/` and contains no ArcGIS key (the no-key check passes on it) (test).
- [ ] `site/offsets.js` reads `data/manifest.json` and fetches the files named by its `offsets`, `offset-trend` and `offset-overlap` entries, rejecting unsafe file names as `dashboard.js` does (node test with a stub manifest, or source test where node is absent).
- [ ] With a manifest that has no `offsets` entry, the page code shows the not-published message and fetches nothing else (node test).
- [ ] The rendered footer text of `site/offsets.html` contains "Department of Water and Environmental Regulation", "CC BY-NC 4.0", "https://creativecommons.org/licenses/by-nc/4.0/", "Based on Clean Energy Regulator material", "Digital Earth Australia", "Contains modified Copernicus Sentinel data" and "Powered by Esri" (test).
- [ ] The legend names all four trend classes and the map renderer assigns each a distinct colour (test on the source).
- [ ] `accu-tracker preflip` fails when `offsets.html` lacks the DWER credit and passes when it has every credit (tests in `tests/test_preflip.py`).
- [ ] `.github/workflows/site.yml` invalidates `/offsets.html` and `/offsets.js`, and `tests/test_site_workflow.py` passes.
- [ ] `git diff main -- site/dashboard.js site/app.js` is empty, and `tests/test_site.py` passes.
- [ ] `ruff check`, `ruff format --check`, `mypy src` and `pytest -q` pass.

## Implementation Plan

# st-60a1 plan: WA offsets page (`site/offsets.html`)

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-60a1` (branch `story/st-60a1`). Environment: `conda activate accu-tracker`. node v26 is at `/opt/homebrew/bin/node`, so the node tests run here.

## Pointers checked against the code

- `site/index.html`: SDK pin on lines 8 and 10 (`https://js.arcgis.com/5.1.27/`). Footer credits on lines 47-52 (CER line 48, DEA line 49, Esri line 50). The scripts are `config.js`, `dashboard.js` and `app.js`.
- `site/dashboard.js`: `MANIFEST_URL`, `FORMAT_VERSION = 1` and `REQUIRED_FILES` on lines 13-22. `SAFE_FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]*$/` and `dataFileUrl` on lines 50 and 71-77. `loadData` on lines 79-112 (manifest fetched with `{ cache: "no-cache" }`). `TREND_COLOURS` on lines 35-40 (rising 0,158,115; falling 204,121,167; flat 240,228,66; none 94,114,128). `style.css` has `.swatch-rising`, `.swatch-flat`, `.swatch-falling` and `.swatch-none` with the same colours.
- The export is merged (st-0d50, bd98753). In `src/accu_tracker/export.py`, the manifest logical names are `offsets`, `offset-trend` and `offset-overlap` (`OFFSET_LOGICALS`), and the files are `offsets-<sha8>.geojson`, `offset-trend-<sha8>.json` and `offset-overlap-<sha8>.json`.
  - `OFFSET_FEATURE_FIELDS`, `OFFSET_TREND_FIELDS` and `OFFSET_OVERLAP_FIELDS` match the story.
  - Every entry carries `offsets_as_of`, `source_crs`, `target_crs`, `area_crs`, `area_unit`, `licence` (`OFFSETS_LICENCE = "CC BY-NC 4.0"`) and `attribution`.
  - `offsets` also carries `transformation`, `simplify_*` and `fund_only_offsets`. `offset-trend` carries `crs`, `resolution_m` and `resolution_unit`.
  - When the export skips the offsets, the manifest has no offsets entries and has `skipped.offsets`.
  - `share_of_*` are fractions from 0 to 1. `touches_cea` can be null.
  - `trend_class` and `slope_per_year` come from the mart as a Theil-Sen slope with threshold dbt var `offset_trend_threshold`, default 0.005. The page must not recompute them.
- `src/accu_tracker/preflip.py`: `ATTRIBUTIONS` is on lines 34-38 and `check_attributions` on lines 146-157 (index.html only). `check_leaks` walks the whole site folder with `os.walk` (`_scan_files`, lines 171-188), so it already scans `offsets.html` and `offsets.js` and needs no change.
- `.github/workflows/site.yml:43` holds the invalidation list. `tests/test_site_workflow.py::test_invalidation_covers_every_deployed_file_and_never_uses_a_wildcard` exists, and it fails as soon as `site/offsets.*` exist without the list being updated.

## Existing `tests/test_site.py` checks that also apply to new site files

- `test_every_site_script_passes_node_check`: every `site/*.js` must pass `node --check`.
- `test_page_hard_codes_no_data_file_but_the_manifest`: no `data/<name>` in any `site/*.js` other than `data/manifest.json`, comments included.
- `test_attribution_widget_is_not_disabled`: no `\bui\s*[.:]` (case-insensitive) and no `hide-?attribution`, `attribution-?mode`, `esri-attribution` or `attribution\s*[:=]\s*false` in any `site/*.js`.
- `test_basemap_notice_element_and_handler_are_wired`: no `.remove(`, `.removeAll(` or `.removeMany(` in any `site/*.js`. This rules out `classList.remove(` and `el.remove()`.
- `test_no_arcgis_api_key_in_committable_site_files` and `test_site_files_have_no_home_paths_or_email_addresses`: no key, no `/Users/`, no `/home/` and no email address in any committable site file.
- `test_readme_describes_the_colour_switch`: no em dash in `site/README.md`. Also, `accu-tracker preflip --deny` scans `site/README.md`, so no person's name may be added to any site file.

## Steps

1. **Preflip checks offsets.html (task T1).** Files: `src/accu_tracker/preflip.py` and `tests/test_preflip.py`.
   - Add `OFFSETS_PAGE = "offsets.html"` and `OFFSETS_ATTRIBUTIONS` (DWER: "Department of Water and Environmental Regulation"; DWER licence: "CC BY-NC 4.0"; plus the CER, DEA and Esri strings from `ATTRIBUTIONS`). `ATTRIBUTIONS` stays unchanged.
   - `check_attributions` checks `index.html` as before, and also `offsets.html` when that path exists. A failure's `file` is the page name.
   - Tests prove the following:
     - Dropping each offsets credit gives exactly one failure that names `offsets.html` and the label.
     - A complete offsets page passes, and a site with no offsets page checks index only.
     - An unreadable offsets page fails.
     - The CLI (`accu-tracker preflip`) exits 1 and names `offsets.html` and `DWER` when the DWER credit is missing, and exits 0 when every credit is present.
     - `check_leaks` reports leaks in `site/offsets.js` and `site/offsets.html`.
     - The existing `test_repo_site_has_attributions` covers the repo's real `offsets.html` once step 2 lands.
2. **The page (task T2).** Files:
   - new `site/offsets.html` and `site/offsets.js`;
   - `site/index.html`, which gains one `<p class="page-nav"><a href="offsets.html">...</a></p>` in the header and nothing else;
   - `site/style.css`, which gains page-nav, details, sort-button, link-button and selected-row rules;
   - `.github/workflows/site.yml:43`, which adds `"/offsets.html" "/offsets.js"`;
   - new `tests/test_offsets_site.py`.

   `offsets.js` is one self-contained classic script. It holds the page logic plus the SDK glue, in a UMD wrapper: under node `require` it exports the API, and in a browser or vm context it sets `AccuOffsets` and auto-starts `AccuOffsetsApp.ready`. It does not touch `dashboard.js` or `app.js`. What `offsets.js` does:
   - Reads `data/manifest.json` with `no-cache` and checks `format_version`.
   - With no `offsets` entry it reports not-published. The page then shows "The WA offsets data is not published yet." and fetches nothing else.
   - Otherwise it validates and fetches the three files.
   - Draws a `GeoJSONLayer` of `{offset_id, trend_class}`, coloured by `trend_class` with the ACCU palette, with a four-class legend and counts.
   - Map click (`view.hitTest`) or the id button in a table row selects an offset. That shows its properties and an NDVI-by-year table.
   - Shows a sortable offsets table (header buttons, `aria-sort`, missing values last), the overlap table with a link to `index.html` in the section text, and a CRS note from the manifest.
   - The footer carries the DWER CC BY-NC 4.0 credit with the licence URL as visible text and a statement that the data was modified, plus the CER, DEA and Esri paragraphs copied verbatim from `index.html`.

   What the `tests/test_offsets_site.py` tests prove:
   - Static: the pages link each other. `offsets.html` loads exactly `https://js.arcgis.com/5.1.27/` (the same URLs as `index.html`), then `config.js` and `offsets.js`. Neither file holds a key.
   - Static: the rendered footer contains the 7 required strings, and the CER, DEA and Esri paragraphs equal `index.html`'s.
   - Static: no data file name is hard-coded, and the script is classic with no HTML injection and none of the banned patterns.
   - Source tests: the manifest, logical names and `SAFE_FILE_NAME` are present. `TREND_COLOURS` has four distinct colours that match the CSS swatches, and `TREND_LABELS` names all four classes. `TREND_THRESHOLD` equals the dbt default.
   - Node, on a stub manifest: the manifest comes first, then exactly the three offsets files. Unsafe, missing and wrong-version manifests are refused after one fetch.
   - Node: with no offsets entry, the page shows the message and makes one fetch, no SDK import and no layer.
   - Node: renderer, legend, sorting, header-click sorting, id-click selection, the detail and NDVI table, overlap formatting and escaping, and the CRS note.
   - Node, vm with a fake SDK: the layer is added without a key, a map click selects, tables still render without the SDK, a missing manifest shows the data error, and `config.local.js` loads only on localhost.
   - Node, on the real fixture export from conftest `offsets_warehouse` plus `run_export`: the page reads the real names and fields.
3. **Docs (task T3).** Files:
   - `site/README.md`: Files list, a new "Offsets page" section, the pin bump covering both pages, local preview, attribution, the pre-flip check and the browser check.
   - `README.md`: one licence line.
   - `docs/research/framework-findings.md`: one `st-60a1` row.
   - `tests/test_offsets_docs.py`: two doc tests (the README needles with no em dash, and the findings row).
4. **Verification, after all tasks.** In the worktree, run these one per line:
   ```
   conda activate accu-tracker
   ruff check src tests notebooks
   ruff format --check src tests notebooks
   mypy src
   pytest -q
   ```
   Then confirm `git diff main -- site/dashboard.js site/app.js` prints nothing.

## Acceptance criteria and the tests that cover them

| Criterion | Tests |
| --- | --- |
| AC1: files exist and the pages link each other | T2 static test 1 |
| AC2: exact SDK pin and no key | T2 static tests 2 and 3, plus the existing repo-wide no-key test |
| AC3: manifest, the three files and unsafe names | T2 node tests 12-14, plus source test 8 |
| AC4: not-published | T2 node tests 15 and 16 |
| AC5: footer strings | T2 static test 4 |
| AC6: legend and distinct colours | T2 source test 9 and node tests 17-18 |
| AC7: preflip | T1 tests |
| AC8: workflow | T2 workflow edit, `tests/test_site_workflow.py` and T2 static test 11 |
| AC9: dashboard.js and app.js unchanged | the git diff in step 4, and `tests/test_site.py` |
| AC10: the gate | step 4 |

The three tasks touch disjoint files, so they form one batch.

## Implementation Notes

- 2026-11-18T16:11:13.046Z: build-flow wf_774c91f4-583 done: T1 preflip offsets.html credits, T2 site/offsets.html + offsets.js + tests/test_offsets_site.py, T3 docs. Verification: ruff clean, format clean (98 files), mypy clean, pytest 1417 passed 1 skipped. Deviations: renderTable takes an optional hooks argument; summary uses singular 'offset' for a count of 1; extra test_formatters test.
