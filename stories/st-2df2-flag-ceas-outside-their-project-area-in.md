---
id: st-2df2
title: Flag CEAs outside their project area in dbt
type: feature
epic: st-674b
priority: P1
depends_on: [st-00cd]
touches: [README.md, dbt/models/marts/cea_outside_project.sql, dbt/models/marts/schema.yml, dbt/models/staging/schema.yml, dbt/models/staging/sources.yml, dbt/models/staging/stg_cea.sql, docs/research/framework-findings.md, src/accu_tracker/cea.py, src/accu_tracker/load.py, tests/test_cea.py, tests/test_dbt_cea.py, tests/test_dbt_staging.py, tests/test_load.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design sections 3 and 5: dbt staging for CEAs plus a named output of CEAs that fall outside their project area, with dbt tests, following the `missing_boundaries` pattern (`dbt/models/marts/missing_boundaries.sql` and its entry in `dbt/models/marts/schema.yml`).

Models: `stg_cea` (one row per CEA polygon, typed columns, `project_id` joined to `stg_register_current`), and `cea_outside_project` listing each CEA whose area outside the latest project-area polygon exceeds a small tolerance (state the tolerance in the model description; compute with DuckDB spatial or precomputed in curate, whichever the repo already uses for geometry). Tests: `not_null` and `relationships` on `stg_cea.project_id`; `unique` and `not_null` on `cea_outside_project.project_id`.

## Acceptance Criteria

- [ ] `dbt build` on the fixture data root builds `stg_cea` and `cea_outside_project` and all their tests pass (pytest in `tests/test_dbt_staging.py` or a new dbt test module).
- [ ] The fixture CEA built outside its project area appears in `cea_outside_project`; the fixture CEA inside its project does not (pytest).
- [ ] `stg_cea.project_id` has `not_null` and `relationships` tests in `schema.yml`.
- [ ] `cea_outside_project` has a model description stating the tolerance and units.

## Implementation Notes

- 2026-11-03T06:22:03.196Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

# st-2df2: Flag CEAs outside their project area in dbt

All work is in `/home/user/accu-tracker/.worktrees/st-2df2`. Run commands as `conda run -n accu-tracker <cmd>` from that directory. Offline only: no downloads, no `--yes`, no installs. Do not touch st-b09e or st-236f. Never start a commit subject with "story ".

## Findings from the worktree (story pointers checked)
- st-00cd has merged. `src/accu_tracker/cea.py` has `curate_cea`, which writes `curated/cea.parquet`. Each row is one CEA feature with columns project_id, feature_index, area_ha_3577, as_of, geometry_repaired, source_crs, storage_crs, area_crs, area_units, source_file, plus the EPSG:7844 geometry.
- `load.py` loads `raw.cea` WITHOUT geometry (`CEA_DDL` + `load_cea`), and so does `raw.boundaries`. DuckDB spatial is not installed (`load spatial` fails offline) and autoinstall is deliberately off on this metered connection. So dbt cannot compute geometry overlap. The repo's geometry work is done in Python (geopandas/shapely) at curate time, so the "precomputed in curate" option is the only workable one.
- Fixture: `tests/fixtures/cea/EOP100754_CEA.zip` has 2 features for project EOP100754: feature 0 is a ~4 ha square inside the project parcel, feature 1 is a ~4 ha square about 1.6 degrees away (outside). The shared `warehouse` fixture in `tests/conftest.py` does NOT ingest or curate CEAs, so `raw.cea` is empty there. `tests/test_load.py::cea_paths` shows how to seed one (copy the zip to `raw/cea/2026-11-01/EOP100754.zip`, call `curate_cea`).
- `curate_cea` tests in `tests/test_cea.py` run with no curated boundaries, so the new column must be NULL when no boundaries parquet exists.
- Story says `unique` on `cea_outside_project.project_id` but also "listing each CEA". Resolved by one row per project that has at least one CEA over the tolerance, with a feature count, the list of feature indexes and summed outside area. Needs a note in the model description.
- `touches` lists only dbt/models, test_dbt_staging.py and test_dbt_cea.py. Python changes in `src/accu_tracker/cea.py` and `load.py` are required by the precompute route and are small. `exclusive: false`, so this is allowed. `tests/conftest.py` and `tests/fixture_root.py` are left alone: the new test module builds its own CEA warehouse.

## Steps
1. TDD, curate side (`src/accu_tracker/cea.py`, `tests/test_cea.py`).
   - Tests first (add to `tests/test_cea.py`):
     - With curated boundaries present (use `tests.fixture_root.build_fixture_root` plus `accu_tracker.boundaries.curate` into `paths.boundaries_parquet(BOUNDARIES_AS_OF)`) and the fixture CEA zip seeded, `curate_cea(paths).frame` has `area_outside_project_ha_3577` ~0 (< 0.001) for feature 0 and ~ area_ha_3577 (within 1%) for feature 1. `project_area_as_of` equals "2026-09-17" on both rows.
     - With no boundaries, the column is all NaN and `project_area_as_of` is all null (existing tests keep passing).
     - A CEA for a project with no polygon in the boundaries gets NaN.
     - Partial overlap: a square half inside a parcel gives about half its area outside.
   - Implement: add `latest_boundaries_path(paths) -> Path | None` (last of `sorted(paths.boundaries_curated.glob("*.parquet"))`, file stem is the as_of; consistent with `stg_boundaries` using max as_of). Add `outside_project_ha_3577(cea: gpd.GeoDataFrame, boundaries: gpd.GeoDataFrame) -> pd.Series`: read the boundaries with `gpd.read_parquet(path, columns=["project_id", "geometry"])`, `expect_epsg` 7844 on both, `to_crs(AREA_EPSG)` both (existing code already does this offline, `boundaries.area_ha_3577` pattern), `expect_epsg(..., AREA_EPSG)`, map project_id to the boundary geometry, `cea_geom.difference(project_geom).area / 10_000`, NaN where the project has no polygon. In `curate_cea`, after `area_ha_3577`, add `area_outside_project_ha_3577` and `project_area_as_of` (string or None). No new network use; no PROJ network use beyond what `area_ha_3577` already does.
2. TDD, load side (`src/accu_tracker/load.py`, `tests/test_load.py`).
   - Test first: extend `test_load_all_loads_curated_cea_without_geometry` (or add a sibling) to assert `raw.cea` has `area_outside_project_ha_3577` DOUBLE and `project_area_as_of` VARCHAR, and that an old parquet without them still loads with NULLs.
   - Implement: add `area_outside_project_ha_3577 double` and `project_area_as_of varchar` to `CEA_DDL`. `load_cea` already inserts `by name`, so no other change. Update the module docstring only if needed.
3. dbt staging (`dbt/models/staging/stg_cea.sql`, `dbt/models/staging/schema.yml`, `dbt/models/staging/sources.yml`).
   - `stg_cea`: select from `{{ source('raw', 'cea') }}` with typed columns (project_id, feature_index integer, area_ha_3577 double, area_outside_project_ha_3577 double, project_area_as_of cast to date, as_of date, geometry_repaired, source_crs, storage_crs, area_crs, area_units, source_file), `left join {{ ref('stg_register_current') }}` using (project_id) to add project_name and project_location. LEFT join so CEAs of projects absent from the current register stay visible and the `relationships` test catches them instead of an inner join hiding them.
   - `schema.yml`: model description (one row per CEA polygon, no geometry); `project_id` tests `not_null` and `relationships` (to `ref('stg_register_current')`, field `project_id`); model-level `unique` on `project_id || ':' || cast(feature_index as varchar)` (same `column_name` expression pattern as `fct_vegetation_trend` in marts/schema.yml); `area_ha_3577` not_null.
   - `sources.yml`: replace "No model reads it yet." in the `cea` table description with the new column facts.
4. dbt mart (`dbt/models/marts/cea_outside_project.sql`, `dbt/models/marts/schema.yml`), following the `missing_boundaries` pattern.
   - SQL header comment plus `{% set tolerance_ha = var('cea_outside_tolerance_ha', 0.1) %}` (inline default as in `fct_vegetation_trend.sql`, so `dbt_project.yml` is untouched).
   - Select from `stg_cea` where `area_outside_project_ha_3577 > {{ tolerance_ha }}`, group by project_id (+ join `stg_register_current` for project_name and `stg_boundaries` for `area_ha_3577 as project_area_ha_3577`): columns project_id, project_name, cea_features_outside (count), feature_indexes (`list(feature_index order by feature_index)`), area_outside_ha_3577 (sum), max_outside_ha_3577, cea_area_ha_3577 (sum of the project's CEA areas), project_area_ha_3577, cea_as_of, project_area_as_of. CEAs of projects with no polygon (NULL outside area) are not listed; `missing_boundaries` covers them.
   - `schema.yml` entry `cea_outside_project`: description states "tolerance 0.1 ha (1,000 square metres) of CEA area outside the project-area polygon, measured in EPSG:3577, units hectares; override with var cea_outside_tolerance_ha; one row per project; computed at `accu-tracker curate cea` time against the latest curated boundaries, so re-run curate cea after curating new boundaries (project_area_as_of shows which snapshot was used); CEA-derived, redistribute_public false". Tests: `project_id` `unique` and `not_null`; `area_outside_ha_3577` `not_null`.
5. Tests (`tests/test_dbt_cea.py` new, `tests/test_dbt_staging.py` edit).
   - `test_dbt_staging.py`: add `"stg_cea"` to the expected staging table set in `test_staging_models_land_in_the_staging_schema`. Add a test that on the shared `warehouse` (no CEAs) `staging.stg_cea` and `marts.cea_outside_project` exist with 0 rows, proving the models build on an empty `raw.cea`.
   - `test_dbt_cea.py`: module-scoped fixture `cea_warehouse(tmp_path_factory)`: `build_fixture_root`, `curate(...)` boundaries as in `tests/conftest.py::warehouse`, copy `tests/fixtures/cea/EOP100754_CEA.zip` to `raw/cea/2026-11-01/EOP100754.zip`, `curate_cea`, `load_all`, `snapshot_all`, `build` (runs every dbt test, so schema tests are exercised; a failure raises `DbtError`). Tests: (a) `stg_cea` has 2 rows, typed columns (feature_index INTEGER, area_ha_3577 DOUBLE, as_of DATE), no geometry; (b) `cea_outside_project` has exactly one row, project_id EOP100754, `feature_indexes == [1]`, `cea_features_outside == 1`, `area_outside_ha_3577` between 3.5 and 4.5; feature 0 (inside) is not counted: `area_outside_ha_3577` < 5 ha total proves only the outside one contributed, and `stg_cea` feature 0 has outside area < 0.001; (c) the schema.yml entries exist: parse `dbt/models/staging/schema.yml` and assert `stg_cea.project_id` carries `not_null` and a `relationships` test to `stg_register_current`; (d) parse `dbt/models/marts/schema.yml` and assert the `cea_outside_project` description contains "0.1 ha" and "EPSG:3577" and "hectares"; (e) tolerance respected: rebuild with `--vars` is not needed; instead assert via a copy of the DuckDB that no `stg_cea` row with outside area <= 0.1 appears in the mart (query comparison).
6. Docs and findings (required by CLAUDE.md in the same task).
   - Append a row to `docs/research/framework-findings.md` (same 7-column format, step "st-2df2"): framework says use geoframe/practices for geometry work; what happened: DuckDB spatial is not installed and autoinstall is off on the metered connection, so overlap was precomputed with shapely at curate time and carried into dbt as a plain column; unique-per-project test forced one-row-per-project aggregation; the practices have no guidance on offline spatial extensions in dbt-duckdb or on sliver tolerance for overlay checks. Classification "missing or unclear practice"; severity note; Where: `src/accu_tracker/cea.py`, `dbt/models/marts/cea_outside_project.sql`.
   - `README.md`: add `cea_outside_project` next to `missing_boundaries` in the Mermaid line (line 21) and replace "nothing reads them yet" (line 44-47) with one sentence that `cea_outside_project` lists projects whose CEAs fall outside their project area.
   - `tests/test_cli_pipeline.py` TABLES need no change.
7. Verify in this order, one command per line: `conda run -n accu-tracker ruff check src tests notebooks`; `conda run -n accu-tracker ruff format --check src tests notebooks` (run `ruff format` if it fails); `conda run -n accu-tracker mypy src`; `conda run -n accu-tracker pytest -q`. Also run `dbt build` by hand is covered by the `cea_warehouse` fixture. Then commit (subject must not start with "story ").

## What the tests prove
- Curate tests: the precomputed outside area is correct for fully inside, fully outside, partially overlapping and no-polygon cases, and old callers without boundaries still work.
- Load test: the new columns reach `raw.cea` and older parquet files still load.
- dbt tests on the CEA warehouse: `stg_cea` and `cea_outside_project` build, all schema tests pass (not_null, relationships, uniqueness), the fixture CEA outside the parcel is listed and the inside one is not, and the description states tolerance and units.
- Empty-warehouse test: the models build with no CEAs loaded, so the shared pipeline is unaffected.
