---
id: st-0d50
title: Export the WA offsets files when the offsets row is redistributable
type: feature
epic: st-94ef
priority: P1
depends_on: [st-0a5f]
touches: [src/accu_tracker/export.py, src/accu_tracker/preflip.py, tests/test_export*.py, tests/test_preflip.py, README.md, system/README.md, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---
## Description

Make `accu-tracker export` write three WA offsets files beside the ACCU files, for the offsets page (epic; design `docs/plans/2026-11-18-offsets-page-design.md`, sections "Published fields" and "Export"). The previous story set the offsets row in `data/SOURCES.md` to `redistribute_public` true.

Follow the CEA pattern in `src/accu_tracker/export.py`: `TABLE_SOURCES` (`:69-79`), `REQUIRED_TABLE_SOURCES` (`:81-84`, CEA is optional), `cea_redistributable` / `cea_skip_reason` (`:175-190`), `_cea_collection` (`:375`), the `cea.geojson` manifest fields (`:536-545`) and `run_export` (`:437`). Files are written as `<stem>-<sha8>.<ext>` and `manifest.json` last; `FORMAT_VERSION` stays 1 (the ACCU page in `site/dashboard.js` looks up its own logical names and ignores extra entries).

Files (logical names `offsets`, `offset-trend`, `offset-overlap`):

- `offsets-<sha8>.geojson`: one feature per current offset at the latest offsets `as_of`. Geometry from `paths.offsets_geometry_parquet(as_of)` (`src/accu_tracker/config.py:121`, EPSG:7844, one dissolved geometry per offset), simplified in EPSG:7844 with `SIMPLIFY_TOLERANCE` and `preserve_topology`, transformed once to EPSG:4326, coordinates rounded with `COORDINATE_PRECISION`, as the ACCU project areas are. Assert both CRS with `geoframe.crs.expect_epsg`. Properties, exactly: `offset_id`, `offset_type`, `statutory_part`, `offset_bioregions`, `stated_area_ha`, `computed_area_ha` (from `marts.fct_offset_area` at that `as_of`), `decision_year`, `trend_class`, `slope_per_year`, `is_small_site` (from `marts.fct_offset_vegetation_summary`). The 4 fund-only offsets have no polygon: leave them out of the GeoJSON and record the count in the manifest.
- `offset-trend-<sha8>.json`: from `marts.fct_offset_vegetation_trend`: `offset_id`, `year`, `ndvi_median`, `valid_fraction`, `observation_count`, ordered by `offset_id`, `year`. The manifest entry records `crs`, `resolution_m`, `window_start` and `window_end` once.
- `offset-overlap-<sha8>.json`: from `marts.fct_offset_accu_overlap`: `offset_id`, `project_id`, `project_name`, `overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea`, `is_sliver`.

Define the published fields as allowlist constants. `proponent`, `delivery_agent`, `security_arrangements`, `governance_arrangements`, `rationale`, `offset_conditions`, `offset_location`, `project_location`, and the offset's own `project_name`, `project_number` and `decision_number` (columns of `marts.dim_offset`) must never be written.

Skips, each with a reason string in the manifest (like `cea_skip_reason`), never a refusal: the offsets row missing or not `redistribute_public` true; the offsets marts absent from the DuckDB file; the curated geometry parquet for the latest `as_of` absent. The monthly run exports before its offsets steps, so a data root that has never built offsets must still export the ACCU files.

`TABLE_SOURCES` entries: all three files name the offsets row; `offsets` and `offset-trend` also name the DEA row (NDVI); `offset-overlap` also names the register and areas rows. `src/accu_tracker/preflip.py` `check_sources` reads these; extend `TABLE_ALIASES` there only if a logical name needs it.

Each offsets manifest entry records: `offsets_as_of`, `source_crs`, `target_crs`, `area_crs`, area units `ha`, `simplify_tolerance` and unit (geojson only), `licence: "CC BY-NC 4.0"` and an `attribution` string naming the Department of Water and Environmental Regulation, the layer "WA Offsets Register (DWER-078)", the licence with its URL https://creativecommons.org/licenses/by-nc/4.0/, and that the data was modified.

Tests: `tests/test_export.py` (40 tests; `:767-797` already asserts no offsets output while a synthetic row is false and must keep passing). The fixture offsets data is in `tests/fixtures/offsets/` (2 snapshots, `offset_vegetation_trend.csv`); find how existing offsets dbt tests build the offsets marts on it. Update the README export section and `system/README.md` Publishing if they list the exported files. Add a `docs/research/framework-findings.md` row for this story (CRS assertions and simplification are framework touchpoints).

## Acceptance Criteria

- [ ] With the offsets row true and the fixture offsets marts built, `run_export` writes `offsets-<sha8>.geojson`, `offset-trend-<sha8>.json` and `offset-overlap-<sha8>.json`, and `manifest.json` has entries `offsets`, `offset-trend`, `offset-overlap` with matching hashes and row counts (test).
- [ ] Every feature's property keys in the offsets GeoJSON equal the ten-name allowlist exactly, and every record key set in the two JSON files equals its allowlist exactly (test).
- [ ] No fixture value of `proponent`, `delivery_agent`, `security_arrangements`, `governance_arrangements`, `rationale`, `offset_conditions`, `offset_location` or `project_location` appears as a substring of any byte of the three offsets files or `manifest.json` (test that reads the fixture values from the marts).
- [ ] The offsets GeoJSON coordinates are EPSG:4326 longitude/latitude within WA bounds, and the manifest entry records `source_crs` `EPSG:7844`, `target_crs` `EPSG:4326`, `area_crs` `EPSG:3577`, the tolerance and the fund-only count (test).
- [ ] With the offsets row false or missing, the export succeeds, writes no offsets file and the manifest records a skip reason (existing test at `tests/test_export.py:767` passes, plus a missing-row case).
- [ ] On a DuckDB file with the ACCU marts and no offsets marts, the export succeeds, writes the ACCU files and records an offsets skip reason (test).
- [ ] Each offsets manifest entry has `licence` `CC BY-NC 4.0` and an `attribution` containing "Department of Water and Environmental Regulation" and "https://creativecommons.org/licenses/by-nc/4.0/" (test).
- [ ] `accu-tracker preflip` `check_sources` passes on an export containing the offsets files when the rows named in `TABLE_SOURCES` are true, and fails naming the offsets row when it is false (test in `tests/test_preflip.py`).
- [ ] `FORMAT_VERSION` is still 1 and the existing `tests/test_site.py` dashboard tests pass unchanged.
- [ ] `docs/research/framework-findings.md` has a row naming this story's id.
- [ ] `ruff check`, `ruff format --check`, `mypy src` and `pytest -q` pass.
