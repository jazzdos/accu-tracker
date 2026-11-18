---
id: st-60a1
title: Build the offsets page on the exported offsets files
type: feature
epic: st-94ef
priority: P1
complexity: hard
depends_on: [st-0d50]
touches: [site/**, src/accu_tracker/preflip.py, tests/test_offsets_site.py, tests/test_site*.py, tests/test_preflip.py, .github/workflows/site.yml]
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
