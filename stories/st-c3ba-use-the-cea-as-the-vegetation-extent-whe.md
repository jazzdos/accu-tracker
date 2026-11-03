---
id: st-c3ba
title: Use the CEA as the vegetation extent where one exists
type: feature
epic: st-674b
priority: P1
depends_on: [st-f477, st-00cd]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, tests/conftest.py, tests/test_budget.py, tests/test_cli.py, tests/test_dbt_vegetation.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: vegetation uses the CEA where one exists and the project area otherwise, and the `extent` column records which (`cea` or `project_area`). The pooled per-unit path already writes `extent = project_area`.

Change: when building a project's geometry for Sentinel-2, use its CEA polygons from `curated/cea.parquet` if present, else its parcels; build load units from that geometry; set `extent` accordingly. The estimate uses the same geometry so cap checks stay consistent.

Pointers: the pooled path and `run` in `src/accu_tracker/s2_trend.py`, `_select_projects` in `cli.py`, the load-unit module, `budget.py`.

## Acceptance Criteria

- [ ] For a fixture project with a CEA, load units are built from the CEA polygons and the row has `extent = 'cea'` (pytest).
- [ ] For a fixture project without a CEA, units come from parcels and `extent = 'project_area'` (pytest).
- [ ] `s2 estimate` for the CEA fixture project uses the CEA geometry (pytest compares block counts).
- [ ] `fct_vegetation_trend` on the fixture has both `extent` values and passes the accepted-values test (pytest via dbt build).

## Implementation Notes

- 2026-11-03T07:33:29.220Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no STAC, DEA or other network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

# st-c3ba: use the CEA as the vegetation extent where one exists

Verified in `/home/user/accu-tracker/.worktrees/st-c3ba` (prerequisites st-f477 pooling and st-00cd CEA curate are merged: `pooled_project_year`, `TrendRow.extent`, `curate_cea` and `Paths.cea_parquet` all exist). The story is implementable as written.

## Findings that shape the plan

- `Project.geometry` is the single geometry that `project_load_units`, `pooled_project_year`, `project_year` and the CLI estimate (`cli._s2`) all consume. If `load_subset` puts the CEA there, the run and the estimate stay consistent with no further plumbing, provided the CLI uses the same unit builder as `run`. Today `cli._s2` duplicates the unit-building code (`explode_parcels`/`group_load_units`) instead of calling `s2_trend.project_load_units`. The duplicate is replaced.
- `src/accu_tracker/cea.py` imports `FAMILIES`/`STATES` from `s2_trend`, so `s2_trend` must NOT import `cea`. It reads `paths.cea_parquet` (columns `project_id`, `feature_index`, `geometry`, EPSG:7844) directly with geopandas.
- `tests/fixtures/cea/EOP100754_CEA.zip` has 2 CEA features (one inside the project, one outside). Measured on the fixture root: EOP100754 from parcels gives 6 load units and 11 blocks at 512 px. The CEA gives 2 units and far fewer blocks (CEA features are about 4 ha each and about 170 km apart), so block counts differ clearly. ERF101309, ERF101339, ERF101365 and ERF101373 have no CEA.
- `run` currently skips every (project, year) already present. When a project gains a CEA after earlier `project_area` rows, those rows would be kept, and appending new `cea` rows would break the dbt `unique(project_id, year)` test. Decision in this plan: rows of a project whose `extent` differs from the project's current extent are discarded and recomputed (project by project, just before that project is processed).
- The committed `tests/fixtures/vegetation_trend.csv` deliberately predates pooling, and `tests/test_load.py` and `tests/test_s2_trend.py` rely on that. It is NOT edited. Acceptance 4 (both `extent` values in `fct_vegetation_trend`) is met by an end-to-end test that runs `s2_trend.run` with fakes on a fixture root that has `cea.parquet`, then `load_all`, `snapshot_all`, `build` (which runs all dbt tests, including `accepted_values` on `extent`).
- All tests stay offline: fakes for `search`/`load`, no `--yes` outside tests, no network, no installs. Run commands as `conda run -n accu-tracker <cmd>` from the worktree. st-b09e and st-236f are not touched.

## Steps

1. `src/accu_tracker/s2_trend.py` (core).
   - Add `EXTENT_CEA = "cea"` next to `EXTENT_PROJECT_AREA`.
   - Add `extent: str = EXTENT_PROJECT_AREA` as the last field of `Project`. `geometry` becomes "the extent geometry"; `area_ha` stays the project-area hectares.
   - Add a helper that reads `paths.cea_parquet` if it is a file (else `{}`) and returns `{project_id: shapely.union_all(geometries ordered by feature_index)}`. It asserts EPSG:7844 with `expect_epsg`.
   - `load_subset` uses the CEA geometry and `extent=EXTENT_CEA` for projects present in that map, else the project-area geometry and `project_area`.
   - `project_year` and `pooled_project_year` pass `extent=project.extent` to `_trend_row` (including the empty-search branch). `project_load_units` is unchanged and builds units from `project.geometry`.
   - `run`: before processing a project, discard its existing rows whose `extent != project.extent` and recompute all its years. Rows of other projects and same-extent rows resume as before.
   - Refresh the docstrings that say `project_area` "until CEAs are used".
   - Proves (tests below): CEA fixture project gets `extent='cea'` with units from the CEA polygons, others get `project_area` from parcels, and an extent change replaces stale rows.
2. `tests/conftest.py`: add a session fixture `cea_paths` that copies `warehouse.root` with `shutil.copytree` to a new temp dir, copies `tests/fixtures/cea/EOP100754_CEA.zip` to `raw/cea/2026-11-01/EOP100754.zip` and runs `curate_cea` on it. It returns `Paths(root=copy)`. The copy keeps `curated/accu.duckdb`, so `load_subset` works with no dbt rerun.
3. `tests/test_s2_trend.py` (written first, red before step 1):
   - `load_subset(cea_paths)`: EOP100754 has `extent == 'cea'` and its geometry equals the union of the two curated CEA features. The other four have `project_area` and equal their boundary polygon. `load_subset(warehouse)` (no `cea.parquet`) gives `project_area` for all five.
   - `project_load_units`: the CEA project has 2 units, each within the CEA geometry. EOP100754 on `warehouse` has 6 units from parcels (the acceptance "units come from parcels").
   - `pooled_project_year` and `project_year` with fake search/load: a project with `extent='cea'` yields `row.extent == 'cea'`. The same synthetic geometry with default extent yields `project_area`. A CEA geometry that is a subset (`UNIT_A` versus `MultiPolygon([UNIT_A, UNIT_B])`) gives `pixel_count` 400 versus 500, which proves the CEA geometry is what gets masked.
   - `run`: output parquet carries per-project extents. A second `run` with the same project switched to `extent='cea'` returns `written == len(years)`, leaves no `project_area` rows for it, keeps other projects' rows, and stays unique on (project_id, year).
4. `src/accu_tracker/cli.py`:
   - In `_s2`, replace the hand-built `boundaries` GeoDataFrame and the `group_load_units(explode_parcels(...))` call with `units = [u for p in projects for u in s2_trend.project_load_units(p)]`, so the estimate uses exactly the units `run` uses.
   - Drop the now-unused imports (`gpd`, `STORAGE_EPSG`, `explode_parcels`, `group_load_units`) if ruff reports them.
   - Print one line, `extent: N cea, M project_area`, after the estimate summary.
   - Update the nearby comment.
   - `src/accu_tracker/budget.py` and `src/accu_tracker/load_units.py` need no change (the estimate is a pure function of units).
5. `tests/test_cli.py` and `tests/test_budget.py`:
   - CLI: `s2 estimate --only EOP100754` on `cea_paths` versus on `warehouse`. Parse `load units:` and `blocks:` from stdout. CEA output has 2 units and fewer blocks than the project-area output (6 units, 11 blocks). The cea blocks equal `budget.project_blocks(s2_trend.project_load_units(project))`. The output contains `extent: 1 cea, 0 project_area`.
   - A fake-`run` test on `cea_paths` shows the projects passed to `run` have `extent == 'cea'`.
   - `test_budget.py`: with synthetic projects, `project_blocks` over `project_load_units` of a small CEA-extent geometry is smaller than for the larger parcel geometry (the estimate follows the extent geometry).
6. dbt end-to-end test (acceptance 4), in `tests/test_dbt_vegetation.py`: a module-scoped fixture copies `cea_paths`, deletes `curated/vegetation_trend.parquet`, runs `s2_trend.run(paths, s2_trend.load_subset(paths), range(2017, 2027), search=fake, load=fake)`, then `load_all`, `snapshot_all`, `build`. The fake `load` returns a constant-NDVI scaled dataset (4 times, `geoframe:scaled`, item ids, crs attrs, like `make_dataset` in `test_s2_trend.py`) on a 3577 10 m GeoBox built from the call's lon/lat `bbox` reprojected to EPSG:3577, padded by about 1 km so every unit is covered. Assertions: `select distinct extent from marts.fct_vegetation_trend` equals `{cea, project_area}`, EOP100754 rows are all `cea` and the others all `project_area`, and `run_dbt(["test", "--select", "fct_vegetation_trend"], paths=...)` passes. The `build` call already runs `accepted_values_fct_vegetation_trend_extent`. Fallback only if `build` rejects the synthetic trend for an unrelated reason: write the parquet via `with_trend_defaults` with `extent='cea'` set for EOP100754, and say so in the commit body.
7. Docs: add a row to `docs/research/framework-findings.md` for st-c3ba (match the column layout of the last rows). The touchpoint is `geoframe.crs.expect_epsg` on the `cea.parquet` read, plus the copy-the-warehouse fixture pattern. Fix stale statements that say the extent is always `project_area` (grep README.md, `docs/`, `dbt/models/marts/schema.yml` and `fct_vegetation_trend.sql` comments for `project_area`).
8. Gate, one command per line, from the worktree: `conda run -n accu-tracker ruff check src tests notebooks`, `... ruff format --check src tests notebooks`, `... mypy src`, `... pytest -q`. Commit subject must not start with `story `; use `st-c3ba: use the CEA as the vegetation extent`.
