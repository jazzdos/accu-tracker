---
id: st-00cd
title: Curate CEA zips into an EPSG:7844 GeoParquet table
type: feature
epic: st-674b
priority: P1
depends_on: [st-ea98]
touches: [dbt/models/staging/sources.yml, docs/research/framework-findings.md, src/accu_tracker/cea.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/load.py, tests/fixtures/README.md, tests/test_cea.py, tests/test_load.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: curate reads the CEA zips with pyogrio, stores EPSG:7844, validates geometry, and loads them into DuckDB for dbt. Source CRS comes from the spike note `docs/research/2026-10-30-cea-zip-format.md`; assert it with `geoframe.crs.expect_epsg` and reproject to EPSG:7844 when it differs, recording source CRS, operation CRS and units with the output (AGENTS.md). Repair invalid geometries the way `boundaries.repair_geometries` does and count repairs.

Output: `curated/cea.parquet` (GeoParquet: `project_id`, CEA identifier if the source has one, geometry in EPSG:7844, `area_ha_3577`, `as_of`), loaded into DuckDB as a source table that a later dbt model reads. Add a `curate cea` CLI subcommand and include the table in `accu-tracker load`.

Pointers: `boundaries.py` (`read_boundaries`, `repair_geometries`, `area_ha_3577`, `curate`), `load.py` (`load_boundaries`, `load_all`), `cli.py` (`_curate`), fixture zip in `tests/fixtures/cea/`.

## Acceptance Criteria

- [ ] `accu-tracker curate cea` on the fixture data root writes `curated/cea.parquet` whose CRS is EPSG:7844 (pytest reads it with geopandas).
- [ ] A fixture CEA with a self-intersection is repaired, valid in the output, and counted in the printed summary (pytest).
- [ ] `area_ha_3577` matches a hand-computed area for a fixture square within 0.01 ha (pytest).
- [ ] Input whose CRS is missing or differs from the spike note without a defined transform raises (pytest).
- [ ] `accu-tracker load` creates the CEA table in DuckDB with one row per CEA polygon (pytest).

## Implementation Notes

- 2026-11-03T04:01:12.616Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no CER, data.gov.au, DEA or other network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

## Verified state (worktree /home/user/accu-tracker/.worktrees/st-00cd, branch story/st-00cd)

- st-ea98 is merged: `src/accu_tracker/cea.py` already holds the CEA *ingest* (raw zips at `raw/cea/<as_of>/<project_id>.zip`, `Paths.cea_dir`, `Paths.cea_snapshots(project_id)`). It has no curate step yet.
- `docs/research/2026-10-30-cea-zip-format.md` is the spike note. Facts that drive the design: one layer `<project_id>_CEA`; one field `PROJ_ID` and no other CEA identifier; the `.prj` is `GCS_GDA2020` with no EPSG authority, so `expect_epsg(raw_crs, 7844)` raises on the raw frame; `crs.equals(CRS.from_epsg(7844), ignore_axis_order=True)` is True; features may be multi-part; read via `zip://`.
- Fixture `tests/fixtures/cea/EOP100754_CEA.zip` is synthetic: 2 features, both `PROJ_ID=EOP100754`, 0.002 degree squares of about 4 ha, one inside the project area and one outside. `build_fixture_root` does NOT place it in a data root, and it must not be changed because the shared `warehouse` fixture must stay as it is. Tests copy the zip into `raw/cea/<as_of>/` themselves.
- `boundaries.py` offers `repair_geometries`, `area_ha_3577`, `STORAGE_EPSG`, `AREA_EPSG`. `load.py` has `load_boundaries`, `load_vegetation_trend` (empty-table DDL when the parquet is missing) and `load_all`. `cli.py` has `_curate`, which is boundaries-only, and `_load`.
- `tests/test_load.py` asserts the exact `load_all` count dict, so it must gain `"cea"`. Nothing else asserts it.
- Decision on the CRS rule: accept only a source CRS that is datum-equivalent to EPSG:7844 (`ignore_axis_order=True`) and set EPSG:7844 explicitly. A missing CRS, or any other CRS (4283, 3577, 4326, a projected CRS), raises. Reason: this environment has `pyproj.network.is_network_enabled()` True, so a `to_crs` from GDA94 or WGS84 could silently pick a grid-based operation and fetch grids on a metered connection. "Reproject when it differs" is therefore met by "raise, naming that no transform is defined". Record this in framework-findings.
- Decision on identifiers: the source has no CEA identifier (only `PROJ_ID`), so the output carries a synthetic `feature_index` (0-based feature order within the zip). Features are kept as rows with no dissolve, so there is one DuckDB row per CEA polygon feature.

## Steps

### Batch 1: curate (sequential foundation)
1. `src/accu_tracker/config.py`: add `Paths.cea_parquet` = `curated/cea.parquet`, and a helper listing the project ids that have a raw CEA zip (`raw/cea/*/*.zip` stems).
2. `src/accu_tracker/cea.py`: add `read_cea(zip_path, project_id)`, `curate_cea(paths, out_path=None)` returning a small result dataclass (frame, repaired count, project count), and a `summary()` line.
   - `read_cea`: pyogrio `zip://` read. Require exactly one layer. Require the field set to be exactly `{PROJ_ID}`. Raise if `gdf.crs is None` ("no CRS"). Raise if the CRS is not datum-equivalent to EPSG:7844 (message says it differs from the spike note and no transform is defined). Then `set_crs(7844, allow_override=True)` and `expect_epsg(..., 7844)`. Strip `PROJ_ID`, rename it to `project_id`, and require it to equal the zip stem. Raise on null or empty geometry. Promote Polygon to MultiPolygon.
   - `curate_cea`: use the latest snapshot per project. Run `boundaries.repair_geometries` (reused, not reimplemented). After `make_valid`, keep only the polygonal parts, and raise if nothing polygonal is left. Add `area_ha_3577` through `boundaries.area_ha_3577`, plus `as_of`, `feature_index`, `geometry_repaired`, `source_crs` (the `.prj` CRS name, e.g. GCS_GDA2020), `storage_crs` ("EPSG:7844"), `area_crs` ("EPSG:3577"), `area_units` ("ha") and `source_file`. Sort by project_id and feature_index. Assert EPSG:7844 on the output. Write GeoParquet to `curated/cea.parquet`. Raise FileNotFoundError ("run `accu-tracker ingest cea`") when there are no snapshots.
3. `src/accu_tracker/cli.py`: add the `curate cea` subparser. Rename the existing `_curate` to `_curate_boundaries` and dispatch on `args.dataset`. Print `cea: <n> polygons from <p> projects, <r> repaired -> <path>`. Errors go through the existing ValueError/FileNotFoundError handler (exit 1).
4. `tests/test_cea.py` (append; the zip-writing helper lives here). Each test proves one acceptance criterion:
   - CLI on a fixture data root (fixture zip copied to `raw/cea/2026-11-01/EOP100754.zip`) writes `curated/cea.parquet`; geopandas reads it with `crs.to_epsg(min_confidence=100) == 7844`; 2 rows; columns present; summary printed with "0 repaired".
   - A zip with a bow-tie and a square (project ERF9) gives `geometry_repaired == [True, False]`, all valid, repaired area > 0, and the summary says "1 repaired".
   - `area_ha_3577` of a known 0.002 degree square matches an independent `pyproj.Geod(ellps="GRS80").geometry_area_perimeter` area / 1e4 within 0.01 ha (Albers is equal-area, so the two agree). The fixture inside square is about 4 ha.
   - Raises (ValueError): zip with no `.prj` (match "no CRS"); `.prj` of EPSG:3577; `.prj` of EPSG:4326 (match "no transform"); PROJ_ID that differs from the zip stem; an extra field.
   - The latest `as_of` snapshot wins when two exist for a project, and no snapshots gives exit 1 with a clear message.

### Batch 2: load and docs (after batch 1; the two tasks are independent)
5. `src/accu_tracker/load.py`: add `CEA_DDL` and `load_cea(con, paths)`. The DDL has no geometry column (DuckDB spatial is not loaded): project_id varchar, feature_index integer, area_ha_3577 double, as_of date, geometry_repaired boolean, source_crs, storage_crs, area_crs, area_units, source_file varchar. Insert `by name` from `curated/cea.parquet` with `as_of::date`, excluding geometry, and leave the table empty when the parquet is absent (as vegetation_trend does). Add `"cea"` to `load_all` inside the same transaction. `cli._load` already prints every key.
6. `dbt/models/staging/sources.yml`: add the `cea` table under source `raw`, described as "Curated CEA polygons without geometry, one row per CEA feature; no model reads it yet". Keep the description honest about the licence: CEA-derived outputs are local only (`redistribute_public` false).
7. `tests/test_load.py`: the existing exact-count assertion becomes `{..., "cea": 0}` and the rollback loop gains `"cea"`. New test: copy the fixture zip into the raw CEA tree, run `curate_cea`, run `load_all`, and prove that `raw.cea` has 2 rows (one per polygon), `as_of` is DATE, there is no geometry column, `(project_id, feature_index)` is unique and the areas are positive. A second test runs `main(["--data-root", ..., "load"])` and checks `cea: 2` in stdout.
8. `docs/research/framework-findings.md`: append rows in the existing 7-column format for the st-00cd touchpoints (`expect_epsg` cannot assert an authority-less datum-equivalent CRS, so the curate step uses `equals(ignore_axis_order=True)` then `set_crs`; pyproj networking is enabled by default so the transform policy is raise; `repair_geometries` reused; `make_valid` can return GeometryCollections, which need polygon filtering; the source has no CEA identifier). Add one sentence in `tests/fixtures/README.md` that the CEA fixture feeds curate and load tests via copy into a tmp data root. `data/SOURCES.md` needs no change, because the CEA row exists and curate adds no new dataset.

## Verification (offline, from the worktree)
`conda run -n accu-tracker ruff check src tests notebooks`, then `ruff format --check src tests notebooks`, then `mypy src`, then `pytest -q`. Each runs as its own command. Nothing touches the network, and nothing is downloaded or installed.
