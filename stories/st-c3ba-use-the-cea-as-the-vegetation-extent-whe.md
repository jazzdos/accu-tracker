---
id: st-c3ba
title: Use the CEA as the vegetation extent where one exists
type: feature
epic: st-674b
priority: P1
depends_on: [st-f477, st-00cd]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/load_units.py, src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/test_s2_trend.py, tests/test_budget.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
