---
id: st-bb79
title: Write the local offsets GeoPackage
type: feature
epic: st-64d0
priority: P2
depends_on: [st-0e4a, st-8c74, st-8abd]
touches: [AGENTS.md, README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/offsets_gpkg.py, tests/test_export.py, tests/test_offsets_docs.py, tests/test_offsets_gpkg.py]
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

## Implementation Plan

# Plan: st-bb79, local GeoPackage view of the offsets (`accu-tracker offsets gpkg`)

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-bb79`. Python env: `conda activate accu-tracker` (`/opt/miniconda3/envs/accu-tracker/bin/python`; the base python has no pyogrio). Gate, one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Nothing is installed or downloaded; pyogrio 0.13 (GDAL 3.13) is already in the env.

## Verified against the code

- Prerequisites are merged: `marts.dim_offset` (`is_current`), `marts.fct_offset_area` (one row per `as_of` and `offset_id`: `stated_area_ha`, `computed_area_ha`, `polygon_count`, `offset_bioregions`), `marts.fct_offset_vegetation_summary` (one row per current offset: `slope_per_year`, `trend_class`, `n_years`, `mean_before`, `mean_after`, `pixel_count`, `is_small_site`, `no_trend_reason`, `offset_type`, `statutory_part`, `offset_bioregions`), `marts.fct_offset_accu_overlap`.
- `dim_offset` carries `project_number`, `project_name`, `proponent`, `offset_type`, `condition_status`, `stated_area_ha`, `decision_date` (tracked columns), not `statutory_part` or `offset_bioregions`; those come from the summary mart.
- `Paths.offsets_geometry_parquet(as_of)` is `curated/offsets/geometry/<as_of>.parquet` (columns `offset_id, as_of, polygon_count, repaired_count, computed_area_ha, area_crs, geometry_fingerprint, geometry`, EPSG:7844, one dissolved geometry per offset). The latest `as_of` is the stem of the last sorted file in `paths.offsets_curated / "geometry"` (as `offsets.curate_offset_accu_overlap` does).
- `offsets.OFFSETS_SOURCE`, `OFFSETS_CRS`, `OFFSETS_EPSG`, `AREA_EPSG` (3577, also `boundaries.AREA_EPSG`) exist. The offsets row in `data/SOURCES.md` is keyed by `OFFSETS_SOURCE`, with `redistribute_public` false.
- `budget.WINDOW = ("08-01", "10-31")` and `budget.YEARS = range(2017, 2027)` are the NDVI window and years. The dbt vars in `dbt/dbt_project.yml` are `offset_trend_threshold` 0.005, `min_observations` 3, `offset_min_pixels` 20.
- Export atomic-write idiom: temp file in the target folder, `os.replace`, unlink in `finally` (`export.py`, `offsets._replace_atomically`).
- CLI: `cli.build_parser` has one subparser group per command group and `main` dispatches on `args.group`; `main` maps `DbtError, MonthlyError, ValueError, FileNotFoundError, FileExistsError` to exit 1 with `error: ...`. `--sources` defaults to `Path("data/SOURCES.md")` elsewhere.
- Test fixtures: `offsets_warehouse` (session scope, `tests/conftest.py`) is a fixture root with both offsets snapshots curated, loaded, built; 11 offsets in snapshot 1, 11 in snapshot 2 (900007 gone, 900011 new), so 11 current offsets; 900003 is fund-only (`no_trend_reason` `fund_only`, `trend_class` `none`); exactly one overlap row (900001 with ERF101365). `tests/test_export.py` has `write_sources(path, ...)` and a `paths` fixture that copies the boundaries parquet into a private root. `tests/test_offsets_docs.py` checks README and AGENTS text.
- Export code: `export.TABLE_SOURCES` has no offsets source and `run_export` never reads offsets, so the AC test passes on the current code and exists to hold the line.

## Design decisions

- New module `src/accu_tracker/offsets_gpkg.py` with `write_offsets_gpkg(paths, sources_md, *, out=None, now=None) -> OffsetsGpkg` (frozen dataclass: `path`, `as_of`, `offsets`, `overlaps`, with `summary()`), `default_path(paths, as_of)`, and constants for the about rows.
- `as_of` is the stem of the latest `curated/offsets/geometry/*.parquet`. The `offsets` layer has one feature per row of `marts.dim_offset where is_current`, left-joined to the area mart at that `as_of`, to the summary mart, and (in pandas, on `offset_id`) to the geometry. If `max(as_of)` of `marts.fct_offset_area` differs from the geometry `as_of`, raise `ValueError` saying to rerun `curate offsets`, `load` and `dbt build`. An offset with no geometry row keeps its row with a null geometry (the fixture has none).
- Exact `offsets` columns, in order: `offset_id, project_number, project_name, proponent, statutory_part, offset_type, condition_status, decision_date, stated_area_ha, computed_area_ha, polygon_count, offset_bioregions, slope_per_year, trend_class, n_years, mean_before, mean_after, pixel_count, is_small_site, no_trend_reason, as_of`, then `geometry`. `decision_date` becomes datetime64 and `as_of` a string. Geometry is made multipolygon (wrap a Polygon in `MultiPolygon`), asserted EPSG:7844 with `geoframe.crs.expect_epsg`, written with layer name `offsets`.
- `offset_accu_overlap` is `select * from marts.fct_offset_accu_overlap order by offset_id, project_id` as a non-spatial table. `about` is a two-column table `key`, `value` (strings).
- `about` keys, exactly: `source_name`, `source_url`, `licence`, `redistribute_public`, `source_crs` (`EPSG:7844`), `area_crs` (`EPSG:3577`), `area_units` (`hectares`), `ndvi_window` (`1 August to 31 October`, built from `budget.WINDOW`), `ndvi_years` (`2017 to 2026`, from `budget.YEARS`), `slope_method` (`Theil-Sen: median of pairwise slopes of annual median NDVI`), `trend_threshold_per_year` (0.005), `min_clear_observations_per_year` (3), `small_site_min_pixels` (20), `as_of`, `written_at` (UTC ISO seconds from `now`). `source_name`, `source_url`, `licence` and `redistribute_public` come from the `OFFSETS_SOURCE` row of the sources file given to the command, verbatim; a missing file or row raises `ValueError`. Threshold constants live in the module and a test compares them with `dbt/dbt_project.yml`.
- Default path `<data root>/reports/offsets/offsets-<as_of>.gpkg`. `--out` (or the default) resolving under `paths.export_dir` is refused with `ValueError`. Write to a hidden temp file in the target folder whose name ends `.gpkg`, with `driver="GPKG"`, `os.replace` into place, unlink the temp in `finally`. A second run overwrites and leaves one file.
- CLI: `accu-tracker offsets gpkg [--out PATH] [--sources PATH]` (new group `offsets` with subcommand `gpkg`; `--sources` default `data/SOURCES.md`). It prints `offsets gpkg <as_of>: N offsets, M overlap rows -> <path>` and exits 0. It makes no network call and needs no `--yes`.
- No export change: `export.py` is untouched.

## Steps

1. `src/accu_tracker/offsets_gpkg.py` and `tests/test_offsets_gpkg.py` (TDD, task `gpkg`). Tests, all on a copy of the `offsets_warehouse` root:
   - writes `reports/offsets/offsets-2026-11-15.gpkg` by default and `--out` writes elsewhere (proves the AC on paths).
   - `pyogrio.list_layers` names are exactly `{offsets, offset_accu_overlap, about}` and the two tables have geometry type None.
   - `offsets` reads back as EPSG:7844 (`expect_epsg`), has 11 features equal to `marts.dim_offset where is_current`, and `list(columns)` equals the Description list plus `geometry`; every geometry is a MultiPolygon.
   - Offset 900003 has `trend_class` `none` and `no_trend_reason` `fund_only`; values for 900001 equal the marts.
   - overlap row count equals `marts.fct_offset_accu_overlap`.
   - `about` keys equal the list above; `redistribute_public` equals the value in a sources file the test writes (parametrised `false` and `true`); `licence` equals that row's licence; `source_crs`, `area_crs`, `area_units` have the stated values.
   - Run twice: the folder holds exactly one file and no dotfile or `-wal`/`-shm` sibling.
   - `--out` under `reports/export` is refused with exit 1; a missing sources row exits 1; a stale warehouse (geometry `as_of` differs from the area mart) raises `ValueError`.
   - The constants equal the dbt vars in `dbt/dbt_project.yml`.
2. `src/accu_tracker/cli.py`: add the `offsets gpkg` parser and dispatch (part of task `gpkg`; CLI test in the same test file).
3. `tests/test_export.py` (task `export-guard`): new test `test_export_writes_no_offsets_file_while_offsets_row_is_false`. It builds a private root with `curated/boundaries` copied from `offsets_warehouse`, `Paths(root=tmp, duckdb_override=offsets_warehouse.duckdb)`, a sources file from `write_sources` plus an offsets row with `redistribute_public` `false`, then calls `run_export`. It asserts no file name in `paths.export_dir` contains `offset` (case-insensitive), `manifest.json` has no key or `file` value containing `offset` and the whole manifest text has none, and no value of `export.TABLE_SOURCES` equals `offsets.OFFSETS_SOURCE`. It proves the export carries nothing about offsets while the row is not redistributable.
4. Docs (task `docs`): `README.md` new section `## Offsets outputs` (local only, names `accu-tracker offsets gpkg`, default path, layers, the `about` table, that the upload never reads `reports/offsets/`, licence unsettled and `redistribute_public` false in `data/SOURCES.md`); add the command line to the README command list; `AGENTS.md` layout line gets `offsets_gpkg`; one `st-bb79` row in `docs/research/framework-findings.md`; a README check in `tests/test_offsets_docs.py`. No em dashes.
5. Gate: run the four commands; all green.

## Batches
One batch. The three tasks touch disjoint files (`offsets_gpkg.py`/`cli.py`/`test_offsets_gpkg.py`; `test_export.py`; docs files), so they can run in parallel.

## Implementation Notes

- 2026-11-15T17:36:57.433Z: build-flow wf_d5e871ee-62a done, 1 batch reviewed clean. gpkg: new src/accu_tracker/offsets_gpkg.py (write_offsets_gpkg, layers offsets, offset_accu_overlap, about; temp file plus os.replace; refuses paths under reports/export; ValueError when the warehouse and curated geometry snapshots differ) and CLI 'accu-tracker offsets gpkg [--out] [--sources]'; tests/test_offsets_gpkg.py has 15 tests. export-guard: tests/test_export.py test that the export carries nothing about offsets; shown to fail when an offsets entry is added to TABLE_SOURCES, export.py unchanged. docs: README 'Offsets outputs' section and Quick start line, AGENTS.md layout, framework-findings st-bb79 row, two doc tests. Verification: pytest 1302 passed, 1 skipped; ruff check clean; ruff format clean (95 files); mypy clean (21 files).
