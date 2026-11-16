---
id: st-2547
title: Set offset_min_pixels to 50 from the first-snapshot profile
type: chore
priority: P2
depends_on: []
discovered_from: st-7400
touches: [README.md, dbt/dbt_project.yml, dbt/models/marts/fct_offset_vegetation_summary.sql, dbt/models/marts/schema.yml, docs/research/framework-findings.md, src/accu_tracker/offsets_gpkg.py, tests/test_offsets_vegetation_mart.py]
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

## Plan for st-2547: raise offset_min_pixels from 20 to 50

Verified in the worktree: the value appears in five places, plus one test that depends on the default.

1. `tests/test_offsets_vegetation_mart.py::test_small_site_flag_uses_the_pixel_count_of_the_ok_rows` (red first). Fixture ok-row pixel counts: 900001=5000, 900002=20, 900004=800, 900011=12. At default 50, 900002 flips to small, so change its assertion to `True` and add 900004 `False`. Proves the new default drives `is_small_site` in the real dbt mart on the fixture warehouse. `test_offset_min_pixels_var_changes_the_small_site_flag` passes an explicit 5000 override and is unaffected.
2. `dbt/dbt_project.yml`: `offset_min_pixels: 50`, comment drops "provisional" and cites docs/research/2026-11-16-wa-offsets-first-snapshot.md.
3. `dbt/models/marts/fct_offset_vegetation_summary.sql` line 10: `var('offset_min_pixels', 50)`.
4. `src/accu_tracker/offsets_gpkg.py` line 43: `SMALL_SITE_MIN_PIXELS = 50`. The existing `tests/test_offsets_gpkg.py::test_method_constants_match_the_dbt_vars` proves it agrees with the dbt var.
5. `dbt/models/marts/schema.yml` (~line 429): description no longer says provisional and names docs/research/2026-11-16-wa-offsets-first-snapshot.md as the basis.
6. `README.md` (~lines 187-188): drop the provisional sentence, state default 50 from the first-snapshot profile (`tests/test_offsets_docs.py` must still pass).
7. `docs/research/framework-findings.md` row st-8c74: update the stale "(20) ... provisional" text to 50 (project rule: framework touchpoints recorded in the same task). The research profile itself is left untouched as the historical record.
8. Gate: ruff check, ruff format --check, mypy src, pytest -q; then commit on the worktree branch (no push or merge).

Single batch: all edits are small, interdependent through the agreement and docs tests, and share one verification run.

## Implementation Notes

- 2026-11-16T09:57:18.185Z: build-flow done: ruff check clean, ruff format clean (97 files), mypy clean (21 files), pytest 1335 passed, 1 skipped. offset_min_pixels is 50 in dbt_project.yml, the model default and SMALL_SITE_MIN_PIXELS; schema.yml, README.md and the st-8c74 framework-findings row updated.

## Questions
