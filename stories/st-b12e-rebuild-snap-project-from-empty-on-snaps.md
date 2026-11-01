---
id: st-b12e
title: Rebuild snap_project from empty on snapshot-all
type: bug
epic: st-82cd
priority: P1
depends_on: []
touches: [src/accu_tracker/snapshots.py, dbt/snapshots/**, tests/test_snapshots.py, tests/test_dbt_history.py]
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
