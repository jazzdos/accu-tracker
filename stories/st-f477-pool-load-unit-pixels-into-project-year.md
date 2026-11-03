---
id: st-f477
title: Pool load-unit pixels into project-year vegetation statistics
type: feature
epic: st-674b
priority: P1
complexity: hard
depends_on: [st-db11]
touches: [dbt/models/marts/fct_vegetation_trend.sql, dbt/models/marts/schema.yml, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/load.py, src/accu_tracker/s2_trend.py, tests/test_budget.py, tests/test_cli.py, tests/test_dbt_vegetation.py, tests/test_load.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: each unit-year runs the stage-1 chain (search, `geoframe.dea.load_ard` on the EPSG:3577 10 m grid, NDVI, August to October annual median) with only the bounding box changed from project to load unit. Valid pixels from all of a project's units are pooled, then median and mean are computed, so a project-year still yields one row.

Changes:
- `src/accu_tracker/s2_trend.py`: a per-project path that loads each load unit, masks the per-pixel annual median to the unit's parcels, pools valid pixel values across units, and computes the statistics. `project_year` stays as the stage-1 reference.
- `TrendRow` gains `extent` (always `project_area` here; CEAs come later), `load_units` (count) and `valid_pixels`; `load.VEGETATION_TREND_DDL` and `load_vegetation_trend` follow. `run` keeps appending finished project-years to `curated/vegetation_trend.parquet` and resuming; existing files without the new columns must still load (fill defaults) or the story documents a one-off migration.
- `dbt/models/marts/fct_vegetation_trend.sql` exposes the new columns plus `baseline_available` (false when the project's registration year is before 2017, the first Sentinel-2 year in `budget.YEARS`; the design counts 32 such projects).
- dbt tests: unique (`project_id`, `year`) on `fct_vegetation_trend`; accepted values `cea`, `project_area` for `extent`.

Cross-check (design section 3): for single-parcel projects the pooled path and `project_year` give identical statistics. Stage 1 fetched no real Sentinel-2 data, so the check is on fixtures here and on the pilot later.

## Acceptance Criteria

- [ ] For a single-parcel fixture project, the pooled path and `project_year` return equal `ndvi_median`, `ndvi_mean`, `valid_fraction` and `pixel_count` from the same fake load (pytest).
- [ ] For a two-unit fixture project, `ndvi_median` equals the median of the concatenated valid pixels of both units, not the median of unit medians (pytest with values chosen so the two differ).
- [ ] `TrendRow`, `VEGETATION_TREND_DDL` and the parquet schema written by `run` carry `extent`, `load_units` and `valid_pixels` (pytest).
- [ ] `run` resumes on a results file written before this change (without the new columns) without error (pytest).
- [ ] `fct_vegetation_trend` has columns `extent`, `load_units`, `valid_pixels`, `baseline_available`; `dbt build` on the fixture passes the new unique and accepted-values tests (pytest in `tests/test_dbt_vegetation.py`).
- [ ] A fixture project registered in 2015 has `baseline_available = false` and one registered in 2019 has `true` (pytest).

## Implementation Notes

- 2026-11-03T04:54:55.150Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no STAC, DEA, CER or other network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

# st-f477 plan: pool load-unit pixels into project-year vegetation statistics

## Checked in the worktree (/home/user/accu-tracker/.worktrees/st-f477, branch story/st-f477)

- st-db11 has merged. `src/accu_tracker/load_units.py` provides `explode_parcels(gdf_7844)` and `group_load_units(parcels, buffer_m) -> list[LoadUnit]`. `LoadUnit` has `project_id`, `parcel_ids`, `geometry` (the union of the unit's parcels in EPSG:3577), `bbox` (EPSG:3577 metres) and `crs_epsg=3577`. `budget.LOAD_UNIT_BUFFER_M = 100.0` and `budget.YEARS = range(2017, 2027)`.
- `s2_trend.py` contains `project_year`, `zonal_stats`, a 13-field `TrendRow` and `run`, which calls `project_year`. `load.VEGETATION_TREND_DDL` and `load_vegetation_trend` insert by name. `dbt/models/marts/fct_vegetation_trend.sql` passes raw rows straight through. Marts `schema.yml` has `not_null` tests and a `crs` accepted-values test, but no uniqueness test on (project_id, year).
- All fixture register projects were registered between 2013 and 2015. The 5 vegetation projects are EOP100754 (2014) and ERF101309, ERF101339, ERF101365 and ERF101373 (all 2015). No fixture project was registered in 2019, so the 2019 case needs a second warehouse built from a temp copy with "Date Project Registered" rewritten. That column is not tracked, so the history is unchanged. `dbt build` passes and the build takes about 21 s.
- `tests/fixtures/vegetation_trend.csv` was written before pooling and has none of the new columns, so the session warehouse exercises the legacy-fill path. Fixture files stay unchanged.
- Today's `run` cannot resume on the fixture-style parquet, whose window dates are timestamps: pyarrow raises `ArrowTypeError` on the concat. `with_trend_defaults` normalises the dates to fix this.
- `cli._s2` has a stopgap from st-f6c1, `budget.whole_project_units` plus the "whole project bounding boxes as loaded" refusal, along with its tests `tests/test_cli.py::test_s2_run_checks_the_cap_against_the_whole_project_bbox` and `tests/test_budget.py::test_whole_project_units_span_each_projects_units`. The code and the st-f6c1 row in framework-findings both say it lasts "until st-f477 loads per unit". This story makes `run` load per unit, so the stopgap is removed here. **This goes beyond the story's `touches` list (cli.py, budget.py, test_cli.py, test_budget.py), and it is deliberate.**
- Baseline gate is green: ruff, format and mypy are clean, and pytest gives 519 passed, 23 skipped.
- I applied the whole plan to a scratch copy. ruff, format and mypy were clean, and pytest gave 525 passed. The only 7 failures were the git-dependent infra/site tests, which failed because the copy was not a git repo. dbt 1.12.6 accepts a model-level generic `unique` on the expression `project_id || ':' || cast(year as varchar)`. I checked that both it and the `extent` accepted-values test fail on a duplicated row with a bad extent.

## Design decisions

- **New API in s2_trend:**
  - `project_load_units(project, *, buffer_m=LOAD_UNIT_BUFFER_M)` builds units from the project geometry, using the same functions and buffer as `cli._s2`.
  - `pooled_project_year(project, year, *, units=None, search, load, run_at)` runs search and `load_ard` once per unit on that unit's lon/lat bounds. It masks the unit's annual median to `unit.geometry` (centre rule) and pools the finite values.
  - The pooled row has `pixel_count` (sum over units), `valid_pixels`, `observation_count` (distinct acquisition times across loads) and `item_ids` (union, in first-seen order).
  - A unit with no items contributes no pixels. Failed-unit status is st-d81b's job.
  - No pixel is counted twice: distinct units have buffered boxes more than 200 m apart.
- **Shared summarising:** `zonal_stats` is split into `_inside_values` and `summarise`. Both paths summarise identically, so a single-parcel project gives the same row both ways.
- **TrendRow, DDL and parquet column order:** project_id, year, extent, load_units, ndvi_median, ndvi_mean, valid_fraction, pixel_count, valid_pixels, observation_count, item_ids, crs, resolution_m, window_start, window_end, run_at. `TREND_COLUMNS` is derived from `TrendRow`.
- **Legacy defaults** are `extent='project_area'`, `load_units=1` and `valid_pixels=round(valid_fraction*pixel_count)`. The last is exact, because valid_fraction was computed as valid/pixel_count. They are applied twice:
  - in Python by `s2_trend.with_trend_defaults`, which also normalises window dates to `date` and `run_at` to a UTC timestamp;
  - in SQL by `load.VEGETATION_TREND_DEFAULTS`, an update with coalesce run after the insert by name.
- **baseline_available** = `coalesce(registration_year >= var('first_sentinel2_year', 2017), false)`, taking the current `dim_project` row by left join. A null registration year gives false.
- **dbt tests:** model-level `unique` on that expression, `extent` not_null plus accepted_values [cea, project_area], and not_null on load_units, valid_pixels and baseline_available. All of these stay inside `dbt/models/marts/**`.

## Steps

### Batch 1, task T1

1. `tests/test_s2_trend.py`: write the tests first.
   - `test_pooled_path_matches_project_year_for_a_single_parcel`, parametrised with items and with no items, covers **AC1**. It uses an irregular single parcel and an NDVI-graded fake load. The pooled `TrendRow` must equal `project_year`'s exactly, including `ndvi_median`, `ndvi_mean`, `valid_fraction` and `pixel_count`.
   - `test_pooled_median_is_over_pixels_not_unit_medians` covers **AC2**. It uses two parcels 3.2 km apart: 400 px at NDVI 0.2 and 100 px at 0.8. The pooled median must be 0.2 (the median of unit medians would be 0.5), the mean 0.32, `load_units` 2, and there must be one load per unit, each on its own bbox.
   - `test_a_unit_without_items_contributes_no_pixels`.
   - `test_pooled_rejects_a_unit_of_another_project`.
   - `test_trend_row_and_run_output_carry_the_pooling_columns` covers **AC3** (TrendRow and the parquet written by `run`).
   - `test_run_resumes_on_a_results_file_without_the_pooling_columns`, parametrised on two legacy files, covers **AC4**. One file is the old `run` output minus the new columns; the other is the committed fixture parquet. Resume must succeed, and the legacy rows must get the defaults.
   - The existing tests also assert `valid_pixels`, `extent` and `load_units`.
2. `tests/test_load.py`:
   - `test_vegetation_trend_ddl_matches_trend_row` covers **AC3** for the DDL: the DDL columns must equal the TrendRow fields in order.
   - `test_load_fills_the_pooling_columns_of_a_file_written_before_pooling` checks that SQL defaults equal `with_trend_defaults`, giving (project_area, 1, 10800) on the fixture.
   - `test_load_keeps_the_pooling_columns_of_a_pooled_file`.
   - Add type asserts in `test_load_all_builds_the_raw_schema`.
3. `src/accu_tracker/s2_trend.py`: implement everything above, and make `run` use `project_load_units` plus `pooled_project_year`.
4. `src/accu_tracker/load.py`: add the DDL columns, `VEGETATION_TREND_DEFAULTS`, and an update after the insert.

### Batch 2, tasks T2 and T3 (disjoint files)

5. **T2**, `dbt/models/marts/fct_vegetation_trend.sql` and `dbt/models/marts/schema.yml`: add the new columns, `baseline_available`, the expression `unique` test, and `extent` not_null plus accepted_values.
6. **T2**, `tests/test_dbt_vegetation.py`:
   - The pooling-columns test covers **AC5**: the four columns exist and hold the fixture defaults.
   - The no-baseline test covers **AC6** for 2015: every fixture project, including ERF101365, has false.
   - `test_trend_key_and_extent_tests_pass_on_the_fixture_and_catch_bad_rows` covers **AC5**. It copies the warehouse DuckDB file and runs `dbt test --select fct_vegetation_trend`, which passes. It then inserts a duplicate row with a bad extent; DbtError must name both the unique test and the extent test.
   - `test_baseline_available_starts_at_the_first_sentinel2_year` covers **AC6** for 2019 and pins the threshold. It builds a module-scoped second warehouse with ERF101373 set to 2019, ERF101339 to 2017 and ERF101309 to 2016. The result must be 2014/2015/2016 false, 2017/2019 true, and equal to `year >= budget.YEARS[0]`.
7. **T3**:
   - `src/accu_tracker/cli.py`: drop the whole-project `loaded` estimate and refuse only on the per-unit estimate.
   - `src/accu_tracker/budget.py`: remove `whole_project_units` and the `unary_union` import.
   - `tests/test_budget.py`: remove that function's test.
   - `tests/test_cli.py`: replace the whole-bbox test with `test_s2_run_checks_the_cap_against_the_load_units`. For EOP100754, `--cap-gb 100` now reaches `run`.
   - `docs/research/framework-findings.md`: append an st-f477 row, as CLAUDE.md requires.
8. Run the full gate in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Expect about 525 passed.

## Open points for Jarrod (they do not block the work)

- The 2017 boundary. The story says false only when registered *before* 2017, so a 2017 registration gets `baseline_available = true`. But YEARS has no Sentinel-2 window before a 2017 registration, and the summary counts 0 pre-registration years for it. If "true" should mean "a pre-registration year exists", the rule becomes `> 2017`.
- A project with no current register row gets `baseline_available = false`.
