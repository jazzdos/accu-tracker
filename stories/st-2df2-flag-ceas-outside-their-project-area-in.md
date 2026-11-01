---
id: st-2df2
title: Flag CEAs outside their project area in dbt
type: feature
epic: st-674b
priority: P1
depends_on: [st-00cd]
touches: [dbt/models/**, tests/test_dbt_staging.py, tests/test_dbt_cea.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design sections 3 and 5: dbt staging for CEAs plus a named output of CEAs that fall outside their project area, with dbt tests, following the `missing_boundaries` pattern (`dbt/models/marts/missing_boundaries.sql` and its entry in `dbt/models/marts/schema.yml`).

Models: `stg_cea` (one row per CEA polygon, typed columns, `project_id` joined to `stg_register_current`), and `cea_outside_project` listing each CEA whose area outside the latest project-area polygon exceeds a small tolerance (state the tolerance in the model description; compute with DuckDB spatial or precomputed in curate, whichever the repo already uses for geometry). Tests: `not_null` and `relationships` on `stg_cea.project_id`; `unique` and `not_null` on `cea_outside_project.project_id`.

## Acceptance Criteria

- [ ] `dbt build` on the fixture data root builds `stg_cea` and `cea_outside_project` and all their tests pass (pytest in `tests/test_dbt_staging.py` or a new dbt test module).
- [ ] The fixture CEA built outside its project area appears in `cea_outside_project`; the fixture CEA inside its project does not (pytest).
- [ ] `stg_cea.project_id` has `not_null` and `relationships` tests in `schema.yml`.
- [ ] `cea_outside_project` has a model description stating the tolerance and units.
