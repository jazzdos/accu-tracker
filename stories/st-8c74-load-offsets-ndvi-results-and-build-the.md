---
id: st-8c74
title: Load offsets NDVI results and build the offset vegetation summary
type: feature
epic: st-64d0
priority: P2
depends_on: [st-25b9]
touches: [README.md, dbt/dbt_project.yml, dbt/models/marts/fct_offset_vegetation_summary.sql, dbt/models/marts/fct_offset_vegetation_trend.sql, dbt/models/marts/schema.yml, dbt/models/staging/sources.yml, dbt/tests/assert_one_offset_vegetation_summary_row_per_current_offset.sql, dbt/tests/assert_one_offset_vegetation_trend_row_per_offset_year.sql, docs/research/framework-findings.md, src/accu_tracker/load.py, tests/conftest.py, tests/fixture_root.py, tests/fixtures/offsets/README.md, tests/fixtures/offsets/offset_vegetation_trend.csv, tests/test_cli_s2_offsets.py, tests/test_offset_vegetation_load.py, tests/test_offsets_docs.py, tests/test_offsets_fixture.py, tests/test_offsets_staging.py, tests/test_offsets_vegetation_mart.py, tests/test_s2_offsets.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Take the offsets NDVI results into DuckDB and summarise them per offset. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 4. Precedents: `load.load_vegetation_trend` and `VEGETATION_TREND_DDL` in `src/accu_tracker/load.py` (the table is created empty when there is no results file), `dbt/models/marts/fct_vegetation_trend.sql`, `dbt/models/marts/fct_vegetation_summary.sql` (Theil-Sen slope as the median of pairwise slopes, means before and after registration, the var `min_observations`), `tests/fixtures/vegetation_trend.csv` and `tests/test_dbt_vegetation.py`.

Input: `curated/offset_vegetation_trend.parquet`, written by the engine with the columns of `s2_trend.TrendRow`; its `project_id` column holds the offset ID and its `extent` is `offset_site`.

- Load it as `raw.offset_vegetation_trend`, with the identifier exposed as `offset_id`.
- `marts.fct_offset_vegetation_trend`: one row per offset and year.
- `marts.fct_offset_vegetation_summary`: one row per current offset in `marts.dim_offset`, measured or not, with `slope_per_year` (Theil-Sen over the years at or after the decision year, or over all years when there is no decision year), `n_years`, `mean_before` and `mean_after` (each null when that side has no years; an offset decided before 2018 has no years before), `pixel_count`, `is_small_site`, `trend_class`, `no_trend_reason`, `offset_type`, `statutory_part` and `offset_bioregions`.
- `trend_class` uses the thresholds of the site map (`site/dashboard.js`, 0.005 per year): `rising` above the threshold, `falling` below its negative, `flat` otherwise, `none` with fewer than two usable years. The threshold is a dbt var `offset_trend_threshold`. The site computes a least-squares slope for ACCU projects; this table uses Theil-Sen and says so in its description.
- `is_small_site` is true when `pixel_count` is below the dbt var `offset_min_pixels`. The default of 20 is provisional until the first real snapshot is profiled.
- `no_trend_reason` is one of `fund_only`, `no_geometry`, `not_measured`, `no_valid_pixels`, `too_few_years`, and null when a trend exists.

Add a made-up results file for the fixture offsets under `tests/fixtures/offsets/` with series that cover each case below. Tag the models `offsets`. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] `accu-tracker load` creates `raw.offset_vegetation_trend` from the results file, and creates it empty when the file is absent, after which `dbt build` passes
- [ ] `marts.fct_offset_vegetation_summary` has exactly one row per current offset in `marts.dim_offset` on the fixture, enforced by a dbt test
- [ ] For three named fixture offsets with hand-computed series, `slope_per_year` equals the expected Theil-Sen value to 0.000000001 and `trend_class` is `rising`, `falling` and `flat` respectively
- [ ] A slope of exactly 0.005 gives `flat`, and an offset with one usable year gives `trend_class` `none` and `no_trend_reason` `too_few_years`
- [ ] The fund-only fixture offset has `no_trend_reason` `fund_only`; an offset with no rows in the results file has `not_measured`; an offset whose rows all failed with no valid pixels has `no_valid_pixels`
- [ ] An offset decided before the first measured year has a null `mean_before` and a non-null `mean_after`; the placeholder-date offset has its slope computed over all its years
- [ ] `is_small_site` is true for a fixture offset with a `pixel_count` below 20 and false for one at or above 20, and changing the var changes the result
- [ ] `dbt/models/marts/schema.yml` describes every column of both tables and states that the slope is Theil-Sen; `dbt ls --select tag:offsets` lists both models
- [ ] The tests in `tests/test_dbt_vegetation.py` pass with no change to their assertions

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-8c74)

- Prerequisites have merged: `s2_trend.load_offset_subset`, `Paths.offset_vegetation_trend` (`curated/offset_vegetation_trend.parquet`), `marts.dim_offset`, `stg_offsets`, `raw.offset_geometry`, `fct_offset_accu_overlap` all exist. `load.load_tables` currently returns 7 keys; `load_all` is pinned to the original 4 by `LOAD_ALL_KEYS`.
- `dim_offset` carries `offset_type` and `decision_date` (null for the 2100-01-01 placeholder) but NOT `statutory_part` or `offset_bioregions`; those come from `stg_offsets` (latest `as_of` per offset). `stg_offsets` left-joins `raw.offset_geometry`, so `polygon_count` is null for an offset with no geometry row.
- Current offsets in the fixture after snapshot 2 (900007 is gone): 900001-900006, 900008-900011 (10 offsets). Decision dates: 900001 and 900002 2019; 900003 and 900004 2020; 900005 2017-11-30; 900006 placeholder (null); 900008 and 900009 2021; 900010 and 900011 2022. 900003 is fund-only.
- Invariant in `tests/test_offsets_staging.py::test_every_offsets_node_is_tagged...`: every node whose name contains "offset" must carry tag `offsets`, so every generic test in `schema.yml` on the new models needs `config: {tags: [offsets]}` and every singular test needs `{{ config(tags=['offsets']) }}`.
- `tests/test_offsets_staging.py::test_load_tables_returns_all_seven_counts` pins the exact key list of `load_tables`; adding the new table forces a one-line update there (rename to eight counts, add `offset_vegetation_trend` as the last key, assert 0). This is an offsets test, not an ACCU test. `tests/test_dbt_vegetation.py` and every other ACCU test stay unchanged.
- No new package, no network, no `accu-tracker ingest`, no `s2 run`.

## Design decisions (the implementer must follow these)

- Raw table `raw.offset_vegetation_trend` has the columns of `raw.vegetation_trend` with `project_id` renamed `offset_id`. It is created by `create or replace` every load, empty when `paths.offset_vegetation_trend` is absent. When the file is present it must hold every `TrendRow` column (the same 18 names); a missing column raises `ValueError` naming the file and the columns (as `load_offset_accu_overlap` does), rolling the transaction back. No legacy-defaults update is applied (the engine always writes all columns).
- `fct_offset_vegetation_trend`: one row per offset and year, status `ok` rows only (as `fct_vegetation_trend` does; failed rows stay in raw). Columns: offset_id, year, extent, load_units, ndvi_median, ndvi_mean, valid_fraction, pixel_count, valid_pixels, observation_count, item_ids, crs, resolution_m, window_start, window_end, run_at. It does not ref any non-offsets model.
- Usable year = ok row, non-null `ndvi_median`, `observation_count >= var('min_observations', 3)` (same filter as `fct_vegetation_summary`).
- `fct_offset_vegetation_summary`: one row per `marts.dim_offset` row with `is_current`. Columns: offset_id, decision_year (year of decision_date, null for the placeholder), slope_per_year, n_years, mean_before, mean_after, pixel_count, is_small_site, trend_class, no_trend_reason, offset_type, statutory_part, offset_bioregions.
  - Window: usable years with `decision_year is null or year >= decision_year`. `n_years` = count of usable years in the window (0 when none). `slope_per_year` = median of pairwise slopes (self-join, `b.year > a.year`, as the precedent), null when `n_years < 2`.
  - `mean_after` = mean of `ndvi_median` over the window years; `mean_before` = mean over usable years with `decision_year is not null and year < decision_year`; each null when its side has no years.
  - `pixel_count` = max `pixel_count` over the offset's ok rows, null when there is none; `is_small_site = pixel_count < var('offset_min_pixels', 20)`, null when `pixel_count` is null.
  - `trend_class`: `none` when `n_years < 2`; else `rising` when slope > threshold + 1e-9, `falling` when slope < -(threshold + 1e-9), else `flat`. Threshold is `var('offset_trend_threshold', 0.005)`; the 1e-9 tolerance matches `SLOPE_EPSILON` in `site/dashboard.js` so a slope that is exactly 0.005 but carries float error stays `flat`.
  - `no_trend_reason` (null when `n_years >= 2`), first match wins: `fund_only` when the offset type tokens (split on comma, trimmed) equal `['Offset funds']`; `no_geometry` when the latest `stg_offsets` row has null or zero `polygon_count`; `not_measured` when the offset has no rows in the raw results; `no_valid_pixels` when it has rows, none ok, and at least one failed row whose `failure` contains `no_valid_pixels`; `not_measured` when it has rows, none ok, and no such failure (for example `no_items`); otherwise `too_few_years`.
  - `statutory_part` and `offset_bioregions` come from `stg_offsets` at the latest `as_of` for the offset (`qualify row_number() over (partition by offset_id order by as_of desc) = 1`).
- dbt vars added to `dbt/dbt_project.yml`: `offset_trend_threshold: 0.005` and `offset_min_pixels: 20` (comment: provisional until the first real snapshot is profiled).
- Both models carry `{{ config(tags=['offsets']) }}`. The slope description says Theil-Sen and that the site uses a least-squares slope for ACCU projects.

## Fixture series (tests/fixtures/offsets/offset_vegetation_trend.csv, invented)

Columns, in order: project_id,year,extent,load_units,ndvi_median,ndvi_mean,valid_fraction,pixel_count,valid_pixels,observation_count,item_ids,crs,resolution_m,window_start,window_end,run_at,status,failure. `project_id` holds the offset ID, extent is `offset_site`, load_units 1, crs EPSG:3577, resolution_m 10, window 1 Aug to 31 Oct of the year, run_at `2026-11-15T00:00:00`, item_ids `fixture`, ndvi_mean = ndvi_median + 0.01, valid_fraction 0.9, valid_pixels = round(0.9 * pixel_count), observation_count 6 unless stated.

| Offset | pixel_count | Rows (year: median) | Expected |
| --- | --- | --- | --- |
| 900001 (decision 2019) | 5000 | 2017 .30, 2018 .31, 2019 .32, 2020 .34, 2021 .35, 2022 .38, 2023 .39, 2024 .41 | slope 0.018, n_years 6, mean_before 0.305, mean_after 0.365, rising, not small |
| 900002 (2019) | 20 | 2018 .52, 2019 .50, 2020 .48, 2021 .47, 2022 .44, 2023 .43 | slope -0.01875, n_years 5, mean_before 0.52, mean_after 0.464, falling, not small (exactly 20) |
| 900004 (2020) | 800 | 2020 .400, 2021 .405 | slope 0.005 (float 0.0050000000000000044, above 0.005), n_years 2, flat |
| 900005 (2017-11-30) | 450 | 2018 .25, 2019 .26, 2020 .28, 2021 .27, 2022 .29 | slope 0.01 (0.009999999999999992), n_years 5, mean_before null, mean_after 0.27, rising |
| 900006 (placeholder) | 300 | 2019 .40, 2020 .41, 2021 .43, 2022 .42, 2023 .45 | slope 0.01125 over all five years, mean_before null, mean_after 0.422, rising, decision_year null |
| 900008 (2021) | 0 | 2017, 2018, 2019 failed: status failed, ndvi null, valid_fraction null, counts 0, observation_count 0, item_ids empty, failure `u1=no_valid_pixels` | none, no_valid_pixels, pixel_count null |
| 900010 (2022) | 150 | 2022 .33 (obs 5, ok), 2023 .35 (obs 2, ok, dropped by min_observations), 2024 failed with failure `u1=no_items` | n_years 1, none, too_few_years, mean_after 0.33 |
| 900011 (2022) | 12 | 2022 .300, 2023 .302, 2024 .303, 2025 .306 | slope 0.002 (0.0020000000000000018), flat, is_small_site true |
| 900007 (removed from the register) | 400 | 2019 .30 | in the trend table, not in the summary |
| 900003 (fund-only), 900009 | none | no rows | 900003 fund_only, 900009 not_measured |

The implementer must re-derive each expected slope with `scipy.stats.theilslopes` before writing the constants, and confirm the 900004 raw float is above 0.005 (so the tolerance is what keeps it flat).

## Steps

1. Loader (`src/accu_tracker/load.py`, `dbt/models/staging/sources.yml`, `tests/fixtures/offsets/offset_vegetation_trend.csv`, `tests/fixture_root.py`, `tests/conftest.py`, `tests/test_offset_vegetation_load.py`, `tests/test_offsets_staging.py`). Add `OFFSET_VEGETATION_TREND_DDL`, `load_offset_vegetation_trend`, the `offset_vegetation_trend` key at the end of `load_tables`; `load_all` stays four keys. Add the source table. Add the fixture CSV, an `OFFSET_VEGETATION_CSV` constant, and copy its parquet to `paths.offset_vegetation_trend` inside the `offsets_warehouse` fixture before `load_all`. Tests: table created with `offset_id` and no `project_id`; row count equals the CSV; empty and with the same columns when the file is absent; a results file missing a column raises naming file and column and leaves the previous `raw` intact; `dbt build` passes with the table empty.
2. Models (`dbt/dbt_project.yml`, `dbt/models/marts/fct_offset_vegetation_trend.sql`, `dbt/models/marts/fct_offset_vegetation_summary.sql`, `dbt/tests/assert_one_offset_vegetation_summary_row_per_current_offset.sql`, `dbt/models/marts/schema.yml`, `tests/test_offsets_vegetation_mart.py`). Tests prove each acceptance case on the fixture (values above), the dbt test fires on a deliberately broken table, the vars change the result, `dbt ls --select tag:offsets` lists both, and `schema.yml` describes every built column and says Theil-Sen.
3. Docs (`README.md`, `AGENTS.md`, `docs/research/framework-findings.md`, `data/SOURCES.md` not touched, `tests/test_offsets_docs.py`). README: replace the sentence saying `accu-tracker load` does not load the offsets results file; describe the two marts, vars and reasons. AGENTS.md: layout line unchanged unless needed, add nothing that is not true. Findings: one new `| st-8c74 |` row. Doc tests check the names appear, one findings row, no em dash in the new SQL and docs.
4. Close-out: run the verification commands one per line (`conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`) and confirm `tests/test_dbt_vegetation.py` is byte-identical to main.

## Risks

- `no_geometry` has no case in the fixture (every fixture offset has a geometry row); a test copies the warehouse root and deletes one `raw.offset_geometry` row, then reruns the models.
- Floating point at the threshold is handled by the 1e-9 tolerance; documented in the model and schema.
- `is_small_site` and `pixel_count` are null for offsets with no ok rows; stated in schema.yml.

## Implementation Notes

- 2026-11-15T16:20:20.264Z: build-flow wf_e799597a-53b done. t1: load.py OFFSET_VEGETATION_TREND_DDL and load_offset_vegetation_trend (raw.offset_vegetation_trend, offset_id, empty when absent, ValueError on missing columns), sources.yml, fixture tests/fixtures/offsets/offset_vegetation_trend.csv, write_vegetation_parquet now reads project_id/item_ids/failure as strings. t2: fct_offset_vegetation_trend, fct_offset_vegetation_summary (Theil-Sen, 1e-9 tolerance), vars offset_trend_threshold and offset_min_pixels, two singular tests, schema.yml. Summary description says an offset decided in 2017 or earlier has a null mean_before, because budget.YEARS starts at 2017. t3: README and framework-findings row. Verification: ruff check clean, ruff format clean (93 files), mypy clean (20 files), pytest 1284 passed, 1 skipped.
