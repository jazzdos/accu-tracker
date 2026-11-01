---
id: st-f477
title: Pool load-unit pixels into project-year vegetation statistics
type: feature
epic: st-674b
priority: P1
complexity: hard
depends_on: [st-db11]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/load.py, dbt/models/marts/**, tests/test_s2_trend.py, tests/test_load.py, tests/test_dbt_vegetation.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
