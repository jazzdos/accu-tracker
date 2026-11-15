---
id: st-8c74
title: Load offsets NDVI results and build the offset vegetation summary
type: feature
epic: st-64d0
priority: P2
depends_on: [st-25b9]
touches: [src/accu_tracker/load.py, dbt/**, tests/fixtures/offsets/**, tests/test_offsets_vegetation.py]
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
