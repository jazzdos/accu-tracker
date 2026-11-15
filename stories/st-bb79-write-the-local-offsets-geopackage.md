---
id: st-bb79
title: Write the local offsets GeoPackage
type: feature
epic: st-64d0
priority: P2
depends_on: [st-0e4a, st-8c74, st-8abd]
touches: [src/accu_tracker/offsets_gpkg.py, src/accu_tracker/cli.py, tests/test_offsets_gpkg.py, tests/test_export.py, README.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add a command that writes one GeoPackage for viewing the offsets in a desktop GIS. Jarrod chose a GeoPackage as the local view on 2026-11-15. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 6.

Command: `accu-tracker offsets gpkg [--out PATH]`, in a new module `src/accu_tracker/offsets_gpkg.py`. The default path is `<data root>/reports/offsets/offsets-<as_of>.gpkg`. It must not be under `reports/export/`, which is the folder the upload reads. The environment's GDAL writes GeoPackage through pyogrio; install nothing. Write to a temporary file and rename, as `export.py` does.

Layers:

- `offsets`: one multipolygon per current offset, EPSG:7844, from the latest `curated/offsets/geometry/<as_of>.parquet`, with `offset_id`, `project_number`, `project_name`, `proponent`, `statutory_part`, `offset_type`, `condition_status`, `decision_date`, `stated_area_ha`, `computed_area_ha`, `polygon_count`, `offset_bioregions`, `slope_per_year`, `trend_class`, `n_years`, `mean_before`, `mean_after`, `pixel_count`, `is_small_site`, `no_trend_reason` and `as_of`. Sources: `marts.dim_offset` (current rows), `marts.fct_offset_area`, `marts.fct_offset_vegetation_summary`. Fund-only offsets are included, with their reason.
- `offset_accu_overlap`: an attribute table with the rows of `marts.fct_offset_accu_overlap`.
- `about`: an attribute table of key and value rows: source name and URL, licence as stated in `data/SOURCES.md`, the `redistribute_public` value, source CRS `EPSG:7844`, area CRS `EPSG:3577`, area units hectares, the NDVI window and years, the slope method (Theil-Sen) and thresholds, the snapshot `as_of`, and the time written.

The file is local. Nothing about offsets goes into the export in this stage, and a test holds that line: the export writes no offsets file while the offsets row in `data/SOURCES.md` is not redistributable (`export.TABLE_SOURCES`, `export.run_export`, `tests/test_export.py`).

Standing rules: tests use no network and install nothing; docs and messages are flat factual prose with no em dashes.

## Acceptance Criteria

- [ ] `accu-tracker offsets gpkg` on a fixture data root with the offsets pipeline built writes `reports/offsets/offsets-<as_of>.gpkg`, and `--out` writes elsewhere
- [ ] `pyogrio.list_layers` on the file shows exactly `offsets`, `offset_accu_overlap` and `about`
- [ ] The `offsets` layer reads back as EPSG:7844 (asserted with `geoframe.crs.expect_epsg`), has one feature per current offset in `marts.dim_offset`, and has exactly the columns listed in the Description
- [ ] The fund-only fixture offset is present with `trend_class` `none` and `no_trend_reason` `fund_only`
- [ ] The `offset_accu_overlap` table has the same row count as `marts.fct_offset_accu_overlap`
- [ ] The `about` table has the keys listed in the Description, and its `redistribute_public` value equals the value in the sources file given to the command
- [ ] Running the command twice leaves one file and no temporary file beside it
- [ ] A test in `tests/test_export.py` runs `run_export` on a fixture data root with the offsets pipeline built and asserts that no file in the export folder has `offset` in its name, that `manifest.json` has no offsets entry, and that no value of `export.TABLE_SOURCES` names the offsets source
- [ ] `README.md` has a section on the offsets outputs that says they are local only and names the command
