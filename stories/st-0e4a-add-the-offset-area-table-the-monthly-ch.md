---
id: st-0e4a
title: "Add the offset area table, the monthly change list and a mass-change warning"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-07f6]
touches: [dbt/**, tests/test_offsets_marts.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add three things on top of the offset history. Design: `docs/plans/2026-11-15-offsets-register-design.md`, sections 3 and 7. Precedents: `dbt/models/marts/fct_project_area.sql`, `dbt/models/marts/fct_register_changes.sql` (rows of the snapshot table that started or ended at the latest `as_of`; a key on both sides is `changed` with the tracked columns that differ, only a start is `new`, only an end is `removed`), `dbt/tests/warn_mass_change_on_one_column.sql` (severity warn, `store_failures`, thresholds from vars), `snapshots.warned_tests`, `tests/test_dbt_facts.py` and `tests/test_dbt_warnings.py`.

- `marts.fct_offset_area`: one row per `as_of` and `offset_id` with `stated_area_ha`, `computed_area_ha`, `area_crs` (`EPSG:3577`), `area_ratio` (computed over stated, null when no area is stated), `polygon_count`, `repaired_count` and `offset_bioregions`. The stated and computed areas are not required to agree: some polygons may not be managed sites, and the first real snapshot is profiled for that.
- `marts.fct_offset_changes`: the changes at the latest offsets `as_of`, in the shape of `fct_register_changes`: `offset_id`, `project_name`, `change_type`, `changed_columns` (from the var `offset_tracked_columns`) and `as_of`.
- A dbt test `warn_offset_mass_change`: warns when the offsets that appeared plus those that vanished between the last two snapshots, or the offsets differing on any one tracked column, exceed both `offset_mass_change_min_share` (default 0.05) and `offset_mass_change_min_count` (default 25). The failing rows are stored so a warned run can be read afterwards.

Inputs: `snapshots.snap_offset`, `marts.dim_offset`, `staging.stg_offsets` and the var `offset_tracked_columns`, all from earlier stories. Tag everything `offsets`. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] `marts.fct_offset_area` has one row per `as_of` and `offset_id` on the fixture, `area_crs` is `EPSG:3577` on every row, and `area_ratio` is null for the blank-area offset
- [ ] After the history replay on the fixture, `marts.fct_offset_changes` holds exactly four rows at 2026-11-15: one `new`, one `removed`, one `changed` with `changed_columns` `condition_status`, and one `changed` with `changed_columns` `geometry_fingerprint`
- [ ] The offset with a rotated ring start and float noise has no row in `fct_offset_changes`
- [ ] With the two threshold vars at their defaults, `dbt build` on the fixture reports no warning from `warn_offset_mass_change`; with both set to zero it warns, `snapshots.warned_tests` returns its name, and the stored failures name the kind of change and the count
- [ ] `dbt/models/marts/schema.yml` describes every column of both tables, and `dbt ls --select tag:offsets` lists both models and the test
- [ ] The tests in `tests/test_dbt_facts.py` and `tests/test_dbt_warnings.py` pass with no change to their assertions
