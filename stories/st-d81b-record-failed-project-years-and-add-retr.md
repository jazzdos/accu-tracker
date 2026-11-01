---
id: st-d81b
title: Record failed project-years and add --retry-failed
type: feature
epic: st-674b
priority: P2
depends_on: [st-f477]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/load.py, src/accu_tracker/cli.py, dbt/models/marts/**, tests/test_s2_trend.py, tests/test_dbt_vegetation.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 5: a failed unit-year (no STAC items, load error) must not stop the Sentinel-2 run. Because results keep the (project, year) grain, the planned rule is: if any of a project-year's units fails, the project-year row is written with `status = 'failed'`, null statistics and the failing unit ids plus error class in a column; otherwise `status = 'ok'`. The run continues. `--retry-failed` reruns only failed project-years (replacing their rows), and the run ends with a summary of failure counts by error class.

Pointers: `run` and `TrendRow` in `src/accu_tracker/s2_trend.py`, `load.VEGETATION_TREND_DDL`, `_s2` in `cli.py`, `dbt/models/marts/fct_vegetation_trend.sql`. The mart keeps only `status = 'ok'` rows so statistics stay non-null downstream.

## Acceptance Criteria

- [ ] A fake loader that raises for one unit of a two-unit project writes that project-year with `status = 'failed'`, null `ndvi_median` and `ndvi_mean`, and the unit id in the failure column; the next project-year still runs (pytest).
- [ ] A fake search returning no items produces `status = 'failed'` with error class `no_items` (pytest).
- [ ] A normal rerun skips both ok and failed project-years; `--retry-failed` reruns only the failed ones and replaces their rows (pytest counting loader calls).
- [ ] The run prints a summary line with counts by error class (pytest on captured output).
- [ ] `fct_vegetation_trend` excludes failed rows and its `ndvi_median` has a `not_null` test that passes on a fixture containing a failed row (pytest via dbt build).
