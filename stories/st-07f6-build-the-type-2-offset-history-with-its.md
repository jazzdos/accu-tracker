---
id: st-07f6
title: Build the type-2 offset history with its own replay driver
type: feature
epic: st-64d0
priority: P2
complexity: hard
depends_on: [st-7243]
touches: [dbt/**, src/accu_tracker/snapshots.py, src/accu_tracker/cli.py, tests/test_offsets_history.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add the change history per offset: a dbt snapshot `snap_offset`, the dimension `marts.dim_offset`, and a driver that rebuilds the history from the raw snapshots. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 3. Precedents: `dbt/snapshots/snap_project.sql` (strategy `check`, `check_cols` from a var, replay of one `as_of` at a time), `dbt/models/marts/dim_project.sql`, `snapshots.snapshot_all` and `snapshots.reset_snapshot_history` in `src/accu_tracker/snapshots.py`, the tests `dbt/tests/assert_one_current_row_per_project.sql`, `assert_no_overlapping_validity.sql` and `assert_dbt_valid_from_matches_as_of.sql`, and `tests/test_dbt_history.py`.

Input: `staging.stg_offsets`, one row per `as_of` and `offset_id`. The key is `offset_id`. Tracked columns go in a new dbt var `offset_tracked_columns`: `offset_type`, `condition_status`, `stated_area_ha`, `security_arrangements`, `governance_arrangements`, `delivery_agent`, `decision_date`, `decision_number`, `project_number`, `project_name`, `proponent`, `project_status`, `statutory_process`, `geometry_fingerprint`. A boundary change therefore opens a history row through the fingerprint. An offset that leaves the register has its open row closed at that snapshot, and one that returns opens a new row. History starts at the first snapshot; the register offers no past states.

Driver: `snapshots.snapshot_offsets(paths)` drops `snapshots.snap_offset` and replays every offsets `as_of`, oldest first, selecting only `snap_offset`, with its own var (for example `offsets_as_of`) so it does not collide with the register's `as_of` var. Command: `accu-tracker dbt snapshot-offsets`. The two histories must not disturb each other: `snapshots.snapshot_all` today runs `dbt snapshot` with no selector, which would also run `snap_offset` once per register capture, so restrict it to `snap_project`.

Tag the snapshot, the model and the tests `offsets`. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] After `accu-tracker dbt snapshot-offsets` on a fixture data root with both snapshots loaded, `marts.dim_offset` has: two rows for the offset whose condition status changed; two rows for the offset whose vertex moved; one row for the offset with a rotated ring start and float noise; one row, valid from 2026-11-15, for the new offset; one row closed at 2026-11-15 and none current for the removed offset; one row for an unchanged offset and for the offset whose `p_rimpact` varies
- [ ] `dim_offset` has `offset_id`, the tracked columns, `valid_from`, `valid_to` and `is_current`, and `dbt/models/marts/schema.yml` describes each
- [ ] dbt tests enforce one current row per offset at most, no overlapping validity per offset, and every `valid_from` equal to an offsets `as_of`; all pass on the fixture
- [ ] Running `snapshot-offsets` twice leaves `snapshots.snap_offset` with identical rows, and loading the two snapshots in the other order then replaying gives the same history; a test compares the rows
- [ ] `accu-tracker dbt snapshot-all` leaves `snapshots.snap_offset` unchanged (same rows before and after), and `snapshot-offsets` leaves `snapshots.snap_project` unchanged; a test asserts both
- [ ] The tests in `tests/test_dbt_history.py`, `tests/test_dbt_backfill.py` and `tests/test_snapshots.py` pass with no change to their assertions
- [ ] `dbt build` on the fixture data root passes, and `dbt ls --select tag:offsets` lists `snap_offset`, `dim_offset` and the new tests
- [ ] `README.md` or `AGENTS.md` documents `accu-tracker dbt snapshot-offsets` beside `snapshot-all`
