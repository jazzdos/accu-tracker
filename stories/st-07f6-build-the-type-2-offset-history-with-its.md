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

## Implementation Plan

# st-07f6 plan: type-2 offset history with its own replay driver

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-07f6` (branch `story/st-07f6`, clean, at 73c02af). Every file pointer in the story was checked there. st-7243 is merged: `staging.stg_offsets` (one row per `as_of` and `offset_id`, tag `offsets`) holds all 14 tracked columns. `offset_id` is VARCHAR (`'900001'`), `decision_date` is DATE, `stated_area_ha` is DOUBLE, and `geometry_fingerprint` comes from `raw.offset_geometry`. dbt is 1.12.6 with dbt-duckdb 1.11.1.

## Design decision checked before planning: removals

dbt's `hard_deletes` (`invalidate` or `new_record`) closes a removed record at `snapshot_get_time()`, which is the clock time of the run (see `default__snapshot_staging_table` in the installed dbt). It would therefore not close the removed offset at 2026-11-15, and two replays would give different rows. The plan does not use `hard_deletes`. `snap_offset` adds a **removal row** for each offset that appears in an earlier snapshot but not in the replayed `as_of`. The removal row has `on_register = false` and carries the values from the offset's latest earlier snapshot. `check_cols` is `var('offset_tracked_columns') + ['on_register']`. The effect:

- The removal row closes the open row at that `as_of`.
- Repeated removal rows change nothing, because the check is null-safe and the values are the same.
- An offset that returns flips `on_register` back and opens a new row.

`dim_offset` computes `valid_to = lead(snapshot_at)` over all snapshot rows, then keeps only rows where `on_register` is true. I prototyped this in a scratch copy of the dbt project on the fixture, and it gave:

- 14 snapshot rows (13 real plus a removal row for 900007 at 2026-11-15).
- `dim_offset` exactly as the acceptance criteria require.
- Identical `select *` rows when the two snapshots are loaded in reverse order, and identical rows on a second replay.
- A passing full `dbt build`, with 0 rows when no offsets are curated.
- `snap_offset` in `dbt ls --select tag:offsets`.

## Steps

1. `dbt/dbt_project.yml`: add the vars `offsets_as_of: null` and `offset_tracked_columns` (the 14 columns in story order), each with a comment.
2. `dbt/snapshots/snap_offset.sql` (new): check strategy with `unique_key='offset_id'`, `updated_at='snapshot_at'` and `tags=['offsets']`. It replays one `as_of` through `var('offsets_as_of')`, which defaults to the latest `as_of` in `stg_offsets`. It writes present rows and removal rows as described above.
3. `dbt/models/marts/dim_offset.sql` (new, tag `offsets`): columns are `offset_sk` (dbt_scd_id), `offset_id`, the 14 tracked columns, `valid_from`, `valid_to` and `is_current`, with removal rows left out.
4. `dbt/models/marts/schema.yml`: add a `dim_offset` entry with a description for the model and for every built column. It gets generic tests (`unique`/`not_null` on `offset_sk`, and `not_null` on `offset_id`, `valid_from` and `is_current`), each with `config: {tags: [offsets]}`.
5. New singular tests in `dbt/tests/`, each tagged `offsets` with "offset" in the name:
   - `assert_one_current_row_per_offset.sql`: at most one current row per offset.
   - `assert_no_overlapping_offset_validity.sql`: no overlapping validity per offset.
   - `assert_offset_valid_from_matches_as_of.sql`: `snap_offset.dbt_valid_from` equals its `as_of`, and every `dim_offset` `valid_from` and non-null `valid_to` is an `as_of` in `stg_offsets`.
6. `src/accu_tracker/snapshots.py`:
   - Add `OFFSET_SNAPSHOT_RELATION` and `offsets_as_ofs(paths)`, which reads distinct `as_of` from `raw.offsets_rows`.
   - Give `reset_snapshot_history(paths, relation=SNAPSHOT_RELATION)` a relation parameter; the default keeps current behaviour.
   - Restrict `snapshot_all` to `dbt snapshot --select snap_project`.
   - Add `snapshot_offsets(paths, *, project_dir)`. It runs `dbt run --select +stg_offsets`, drops `snapshots.snap_offset`, and runs `dbt snapshot --select snap_offset --vars {"offsets_as_of": d}` for each `as_of`, oldest first. When there is no `as_of` it runs one `dbt snapshot --select snap_offset` instead, which creates an empty table. It ends with `dbt run --select dim_offset` and returns the dates.
7. `src/accu_tracker/cli.py`: add the subcommand `dbt snapshot-offsets` (with `--project-dir`), which prints `snapshotted N offsets dates: a, b`.
8. `tests/test_offsets_staging.py`: in `test_every_offsets_node_is_tagged_and_selected_by_the_tag`, change the resource types from `("model", "test")` to `("model", "snapshot", "test")`. Without this, tagging `snap_offset` makes `selected != tagged`. This file is not in the story's touches list, but the AC requires the tag.
9. `tests/test_offsets_history.py` (new, written first; the test list is below).
10. `README.md`: in Quick start, put `accu-tracker dbt snapshot-offsets` on the line right after `accu-tracker dbt snapshot-all`, and add one prose paragraph on the offsets history. `docs/research/framework-findings.md`: add one `| st-07f6 |` row about the clock-time behaviour of `hard_deletes`, as the CLAUDE.md rule requires. `tests/test_offsets_docs.py`: add two doc tests. These three files are also outside the touches list; the AC and the repo rules require them.

## What each test proves (`tests/test_offsets_history.py`)

The module fixture `history` builds a fixture root with both register and both offsets snapshots. It then runs the CLI `load`, `dbt snapshot-all` and `dbt snapshot-offsets`, captures the `dim_offset` rows, and runs `dbt build`.

- `test_offset_tracked_columns_var`: the var lists exactly the 14 columns, and `offsets_as_of` defaults to null.
- `test_snapshot_offsets_cli_reports_both_dates`: exit 0, and the printed line names 2026-10-15 and 2026-11-15.
- `test_rows_per_offset`: the per-offset row counts are {900001:1, 900002:2, 900003:2, 900004..900006:1, 900007:1, 900008..900011:1}.
- Condition status change (900002), moved vertex through the fingerprint (900003), rotated ring and float noise (900005, one row), new offset valid from 2026-11-15 (900011), and removed offset closed at 2026-11-15 with no current row and a removal row in `snap_offset` (900007). Each case is an AC1 check.
- `test_unchanged_and_residual_impact_offsets_have_one_row` (900001, 900009).
- `test_current_rows_match_the_latest_snapshot`: the current set equals the 2026-11-15 offsets, and no tracked value differs.
- `test_dim_offset_columns_are_documented` (AC2): the built column list equals the expected list, and `schema.yml` documents exactly those columns with non-empty descriptions.
- `test_build_leaves_dim_offset_unchanged` (AC7): the build passes and does not change `dim_offset`.
- `test_offsets_tag_lists_snapshot_model_and_tests` (AC7): `dbt ls --select tag:offsets` includes `snap_offset` (snapshot), `dim_offset` and the new singular and generic tests.
- `test_history_dbt_tests_fail_on_a_broken_dimension` (parametrized, AC3): tampering `marts.dim_offset` makes each new singular test fail when run with `dbt test`.
- `test_snapshot_offsets_twice_gives_identical_rows` (AC4).
- `test_reverse_load_order_gives_the_same_history` (AC4): loading and replaying 2026-11-15 and then 2026-10-15 gives the same `select *` rows as the module fixture.
- `test_histories_do_not_disturb_each_other` (AC5): a staggered root. Both histories are first built at the older date only; then the newer captures are loaded. `snapshot-offsets` must leave `snap_project` unchanged while `snap_offset` grows, and `snapshot-all` must leave `snap_offset` unchanged while `snap_project` grows. Without the `--select snap_project` restriction, `snapshot-all` would add the 2026-11-15 offset rows, so this test discriminates.
- `test_returning_offset_opens_a_new_row`: a third curated snapshot, 2026-12-15, is a copy of 2026-10-15. Then 900007 has 2 rows (the second current from 2026-12-15), 900011 is closed at 2026-12-15, and 900002 has 3 rows; `dbt build --select tag:offsets` passes.
- `test_snapshot_offsets_command_sequence` (monkeypatched `run_dbt`): pins the dbt arguments of both drivers, including `--select snap_project` in `snapshot_all`.
- `test_snapshot_offsets_with_no_offsets_creates_empty_tables`.
- `test_cli_parser_accepts_dbt_snapshot_offsets`.

AC6 (unchanged ACCU tests): `tests/test_dbt_history.py`, `tests/test_dbt_backfill.py` and `tests/test_snapshots.py` are not edited and must pass. AC8 is covered by the README test in `tests/test_offsets_docs.py`.

Gate, in the worktree, each command on its own: `conda run -n accu-tracker ruff check src tests notebooks`, `conda run -n accu-tracker ruff format --check src tests notebooks`, `conda run -n accu-tracker mypy src`, `conda run -n accu-tracker pytest -q`.
