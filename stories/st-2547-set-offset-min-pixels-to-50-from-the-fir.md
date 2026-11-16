---
id: st-2547
title: Set offset_min_pixels to 50 from the first-snapshot profile
type: chore
priority: P2
depends_on: []
discovered_from: st-7400
touches: [dbt/dbt_project.yml, dbt/models/marts/**, src/accu_tracker/offsets_gpkg.py, tests/**]
exclusive: false
created: 2026-11-16
updated: 2026-11-16
---

## Description

The dbt var offset_min_pixels (dbt/dbt_project.yml, default 20 in dbt/models/marts/fct_offset_vegetation_summary.sql) was provisional until the first real snapshot was profiled. docs/research/2026-11-16-wa-offsets-first-snapshot.md recommends 50: at 20 the small-site flag covers 16 of 557 offsets (2.9 percent), at 50 it covers 42 (7.5 percent), at 100 it covers 70 (12.6 percent); is_small_site is a flag, not a filter. The constant SMALL_SITE_MIN_PIXELS in src/accu_tracker/offsets_gpkg.py mirrors the var and tests/test_offsets_gpkg.py asserts they agree. The description in dbt/models/marts/schema.yml calls the 20 provisional. Out of scope for st-7400, which only made the recommendation. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes.

## Acceptance Criteria

- [ ] dbt/dbt_project.yml sets offset_min_pixels to 50 and the default in fct_offset_vegetation_summary.sql is 50
- [ ] SMALL_SITE_MIN_PIXELS in src/accu_tracker/offsets_gpkg.py is 50 and the existing agreement test passes
- [ ] The schema.yml description no longer calls the value provisional and names docs/research/2026-11-16-wa-offsets-first-snapshot.md as the basis
- [ ] pytest -q passes

## Implementation Plan

## Implementation Notes

## Questions
