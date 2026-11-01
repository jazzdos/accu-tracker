---
id: st-b12e
title: Rebuild snap_project from empty on snapshot-all
type: bug
epic: st-82cd
priority: P1
depends_on: []
touches: [docs/research/framework-findings.md, src/accu_tracker/snapshots.py, tests/test_snapshots.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

`snapshot_all` in `src/accu_tracker/snapshots.py` replays `dbt snapshot` once per register `as_of`, oldest first, but does not clear `snap_project` first. On luminosity the seeded DuckDB already holds history from 2026-10; the Wayback backfill then adds snapshots dated 2024-04 to 2026-09, and replaying those after newer history produces wrong validity ranges.

Change: `snapshot_all` rebuilds history from empty (drop or truncate the `snap_project` snapshot table before the replay loop), so any set of snapshots, added in any order, yields the same history. `dbt build` (latest `as_of` only) keeps its current behaviour.

Pointers: `snapshot_all`, `register_as_ofs`, `run_dbt` in `snapshots.py`; `dbt/snapshots/snap_project.sql`; history tests in `tests/test_dbt_history.py` and `tests/test_snapshots.py`.

## Acceptance Criteria

- [ ] A test loads fixture snapshots A (newer) and runs `snapshot_all`, then adds snapshot B (older, with a changed tracked column for one project) and runs `snapshot_all` again; the resulting `snap_project` rows equal those from a fresh database that loaded A and B together (pytest).
- [ ] After that replay, for the changed project the row valid from B's `as_of` ends where the row valid from A's `as_of` starts (pytest).
- [ ] Running `snapshot_all` twice in a row leaves `snap_project` row count unchanged (pytest).

## Implementation Plan

## Plan for st-b12e

Verified in the worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-b12e`. The story pointers are accurate and no prerequisite is missing (`fct_register_changes` from st-9b9f exists).

**Reproduced the defect.** With only the 2026-11-20 fixture loaded, `snapshot_all`, then adding an older snapshot (2026-09-20, with `proponent` changed for EOP100702) and running `snapshot_all` again, `snapshots.snap_project` held 27 rows against 24 for a fresh database with both snapshots. The newer row gained a `dbt_valid_to` of 2026-09-20 and was duplicated. A further `snapshot_all` grew the table to 33 rows. With a `drop table if exists snapshots.snap_project` before the loop, all three cases gave 24 rows and the incremental rows equalled the fresh rows. That experiment code was removed and the worktree is clean.

**Mechanism.** The relation dbt builds is `snapshots.snap_project`. `dbt_project.yml` sets `+schema: snapshots`, `macros/generate_schema_name.sql` uses the custom schema verbatim, and `profiles.yml` sets no schema or database. It lives in `paths.duckdb`, the same file `run_dbt` uses through `ACCU_TRACKER_DUCKDB`. `drop table if exists` on a missing schema is a no-op in DuckDB (checked). dbt snapshot recreates the table on its first replay. A Python-side drop leaves `dbt/snapshots/snap_project.sql` unchanged. A dbt-side drop would need an operation or hook and is more complex. `dbt build` and `build()` are not touched.

**Steps**
1. `src/accu_tracker/snapshots.py`:
   - Add the constant `SNAPSHOT_RELATION = "snapshots.snap_project"`.
   - Add `reset_snapshot_history(paths)`, which drops that table and closes the connection.
   - Call it in `snapshot_all` after `register_as_ofs` and before the replay loop.
   - Update the docstrings.
2. `tests/test_snapshots.py`: a module-scoped fixture builds two data roots from `tests/fixtures/` copies in tmp dirs.
   - The `incremental` root loads A (2026-11-20) and runs `snapshot_all`, then adds B (a 2026-09-20 CSV derived from the 2026-10-20 fixture with EOP100702's proponent changed) and runs `snapshot_all` again.
   - The `fresh` root loads A and B together and runs `snapshot_all` once.
   - No curate or `load_all` is needed, only `raw.register_snapshots`.
   - Test 1 asserts that all rows of `select *` from `snapshot_all` output are equal between the two roots, sorted, with 24 rows and the older proponent present. This proves AC1.
   - Test 2 checks EOP100702 has exactly two rows. The B row is valid from 2026-09-20 to 2026-11-20, the A row is valid from 2026-11-20 to null, and the first row's `valid_to` equals the second's `valid_from`. This proves AC2.
   - Test 3 runs `snapshot_all` again on the incremental DB and checks the row count is unchanged at 24. This proves AC3.
   - Test 4 covers `reset_snapshot_history` directly: it is a no-op when the schema or table is absent, and it removes an existing table.
3. Determinism of the compared columns: the snapshot has no wall-clock column. `snapshot_at` and `dbt_updated_at` are the `as_of` cast to a timestamp, `dbt_valid_from` and `dbt_valid_to` come from `as_of` values, and `dbt_scd_id` hashes `project_id` and `snapshot_at`. The test compares every column from `select *` and excludes none.
4. `docs/research/framework-findings.md`: add a row for st-b12e after the st-9bba row. It records that no framework module, helper or skill applied, the classification is `note`, and the files are `snapshots.py` and `test_snapshots.py`.
5. Gates, each run separately through `conda run -n accu-tracker`: ruff check, ruff format --check, mypy src, pytest -q. The existing history, export and fact tests must pass unchanged, including the 24 rows and 21 current rows in `test_dbt_history.py`.

Only one batch is needed because the work is a single small change.
