---
id: st-4803
title: Stop register columns first appearing at a layout boundary opening history rows
type: bug
priority: P2
complexity: hard
depends_on: []
discovered_from: st-63d1
touches: [dbt/dbt_project.yml, dbt/models/marts/dim_project.sql, dbt/models/staging/schema.yml, dbt/models/staging/sources.yml, dbt/models/staging/stg_register_tracked.sql, dbt/snapshots/snap_project.sql, docs/research/framework-findings.md, src/accu_tracker/load.py, src/accu_tracker/snapshots.py, tests/test_dbt_layout_columns.py, tests/test_load.py]
exclusive: false
created: 2026-11-03
updated: 2026-11-05
---

## Description

The register gained tracked columns at the 2025-07 layout (agent, crediting_period_end, permanence_start, project_suppressors). Earlier captures load them as null, so snap_project opens a row at 2025-07-01 for a project whose values did not change. After st-63d1 the lux data root has 9,122 snap_project rows for 3,088 projects, with 2,562 rows reopened at 2025-07-01, of which 2,449 changed only from null to a value. Jarrod decided on 2026-11-04 to suppress these rows, because the projects did not change; the register only gained columns. Rows where a project really changed at that date still open. A current row must not be left null in a column the latest capture fills, so a design that stops the row opening must also carry the value through. The method-text rewording (2,027 rows at 2024-10-24) and the 1,445 reopened rows on other dates are out of scope. Any data written back into earlier captures' columns must be stated in a code comment, and raw snapshots stay untouched.

## Acceptance Criteria

- [ ] A pytest shows a project with unchanged values across a capture that first adds a tracked column opens no new snap_project row
- [ ] A pytest shows that project's current snap_project row and dim_project still carry the value the latest capture gives for the added column
- [ ] A pytest shows a real change at the boundary capture in another tracked column still opens a row
- [ ] A pytest shows a real change in the added column after the boundary capture still opens a row
- [ ] Story notes record the snap_project total and the rows opened at 2025-07-01 on the lux data root before and after the change
- [ ] and fct_register_changes at the latest date stays at 44 changed and 14 new

## Implementation Plan

# st-4803 plan: stop the capture that adds a tracked column opening type-2 rows

## Verified state (worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-4803`, HEAD 7c09c0a, 2026-11-04)

st-63d1 has merged. File pointers checked:

- `dbt/snapshots/snap_project.sql`: check strategy, `check_cols=var('tracked_columns')`, reads `ref('stg_register')` in two places.
- `dbt/dbt_project.yml`: `tracked_columns` has 12 entries, including the four added columns.
- `src/accu_tracker/load.py` `_register_select`: writes `null::varchar` for a column the header lacks. This is the only place that knows a column is absent.
- `src/accu_tracker/snapshots.py` `snapshot_all`: runs `dbt run --select stg_register`, then one `dbt snapshot` per `as_of`.
- `tests/test_dbt_backfill.py` asserts that `staging.stg_register` shows `agent` as null at 2024-04-12, so `stg_register` must keep its nulls.

Probed on a copy of the lux DuckDB; the real file was not touched:

- Today: 9,122 rows, 3,088 projects, 2,631 rows opened at 2025-07-01 (69 new, 2,562 reopened), and `fct_register_changes` 44 changed, 14 new.
- At raw level, every capture before 2025-07-01 has 0 non-null cells in the four columns. Every capture from 2025-07-01 has 100% non-null cells, with `n/a` for missing.
- All fixtures also use `n/a`, and fixture `project_suppressors` is `n/a` in every row. A rule based on staged values ("column is all null in this capture") would therefore misread a fixture capture whose column is present.
- 0 pre-boundary projects are missing from the 2025-07-01 capture.

## Approach

1. `load.py` records the header fact: a new `raw.register_snapshots.absent_columns` (`varchar[]`) holds the canonical names of the columns that capture's layout lacks. It is computed from the same `sources` test that writes the nulls. No date is hard-coded and no maintained list of added columns is needed.
2. A new model `dbt/models/staging/stg_register_tracked.sql` loops over `var('tracked_columns')`. For a capture that lacks a tracked column, the column takes the project's value from its earliest capture that has the column:
   ```sql
   case when list_contains(l.absent_columns, 'c')
        then first_value(r.c) over (partition by r.project_id
             order by list_contains(l.absent_columns, 'c'), r.as_of)
        else r.c end
   ```
   Nulls are respected on purpose. A project that is `n/a` at the boundary and filled later must read null before the boundary, or it would flip value, null, value and open two false rows.
3. `snap_project` reads the new model. `snapshot_all` selects `+stg_register_tracked`. `stg_register`, `raw.*` values and the raw files keep the null. The write-back is stated in a comment in the model, with a pointer in `snap_project.sql` and `dim_project.sql`.

No snapshot strategy change is needed. Because the earlier captures already hold the value, the check strategy opens no row, and the current row and `dim_project` carry the value through.

This design was prototyped in a scratch copy and replayed on a copy of the lux DuckDB with load, snapshot-all and build (the build exited 0):

- **Totals:** 6,692 rows, 3,088 projects, 201 rows at 2025-07-01 (69 new, 132 reopened).
- **Other dates:** every other date is unchanged.
- **Register changes:** `fct_register_changes` stays at 44 changed, 14 new.
- **Current rows:** 0 current rows in `snap_project` or `dim_project` differ from the latest capture in any tracked column.

The pytest below, run on that scratch copy, passed 11 of 11. On an unchanged copy it gave 6 failed, 5 passed.

The scratch copy is deleted, so T1 implements from scratch.

## Discrepancy to report to Jarrod (not a blocker)

The story says 2,449 of the reopened rows "changed only from null to a value". Measured here, 2,430 changed only in the four added columns, so 2,430 rows go, not 2,449. The expected count at 2025-07-01 is therefore 201, not 182.

The other 19 went from null to a date in `permanence_finish`, a column every layout has. All 20 projects with that null-to-date change (the 19 plus ERF177374, which also changed `permanence_period`) have a `permanence_start` between 2025-03-24 and 2025-05-27, and 16 of them fall between the 2025-04-17 and 2025-07-01 captures. These are real register changes around that date, so under "rows where a project really changed still open" they stay. Do not widen the rule to suppress them. T2 states this in the story notes.

The 132 reopened rows that remain are:

| Changed columns | Rows |
| --- | --- |
| `permanence_finish` | 115 |
| `permanence_period` and `permanence_finish` | 1 |
| `is_revoked` | 8 |
| `method` | 4 |
| `proponent` | 4 |

## Steps

### Batch 1: T1 (TDD)

1. Write `tests/test_dbt_layout_columns.py` first and see 6 failed, 5 passed. It writes captures in layouts 2024-10 (2025-04-17), 2025-07 (2025-07-01) and 2025-11 (2025-11-11), plus the two canonical fixtures, then runs load, snapshot-all and a full `dbt build`. What each test proves:
   - `test_unchanged_project_opens_no_row_at_the_boundary`: AC1.
   - `test_current_row_and_dimension_carry_the_latest_value`: AC2 for all four columns, in `snap_project` and `dim_project`, against literals and the latest capture.
   - `test_no_current_row_differs_from_the_latest_capture`: the same guard across all projects and all tracked columns.
   - `test_real_change_at_the_boundary_in_another_column_still_opens_a_row`: AC3. Both rows hold the same agent, so only the real change differs.
   - `test_real_change_in_the_added_column_after_the_boundary_still_opens_a_row`: AC4.
   - `test_carried_value_is_the_boundary_value_even_when_null`: guards against an ignore-nulls implementation.
   - `test_null_to_value_in_a_column_every_layout_has_still_opens_a_row`: pins the 19-row decision and guards against a rule that suppresses every null-to-value change.
   - `test_project_with_no_capture_carrying_the_column_stays_null`: a project gone before the boundary keeps null.
   - `test_row_count_is_the_fixture_history_plus_the_real_changes`: nothing else opens or closes.
   - `test_only_the_tracked_model_holds_written_back_values`: raw and `stg_register` keep the null.
   - `test_raw_snapshot_files_are_unchanged`: raw files are byte-identical.
2. Edit `src/accu_tracker/load.py` to add `absent_columns`.
3. Create `dbt/models/staging/stg_register_tracked.sql`.
4. Point `dbt/snapshots/snap_project.sql` at it and change `src/accu_tracker/snapshots.py` to select `+stg_register_tracked`.
5. Update `dbt/models/staging/schema.yml`, `dbt/models/staging/sources.yml`, the `tracked_columns` comment in `dbt/dbt_project.yml`, and the header comment of `dbt/models/marts/dim_project.sql`.
6. Update `tests/test_load.py`: the column-name assertion, plus `test_absent_columns_name_what_each_layout_lacks`.
7. Add one row to `docs/research/framework-findings.md`.
8. Run the gates in the `AGENTS.md` order.

### Batch 2: T2 (depends on T1, real data root)

9. Record before counts on `~/data/accu-tracker` and a checksum list of the raw register files.
10. Rehearse load, snapshot-all and build on a copy. `load` must come first, because the raw table gains a column.
11. Run the same three commands on the real root using worktree code.
12. Compare against the expected numbers and confirm the raw checksums are unchanged.
13. Write the story note with `story note st-4803 --body`.

## Acceptance criteria to evidence

| AC | Evidence |
| --- | --- |
| Unchanged project opens no row at the capture adding a tracked column | `test_unchanged_project_opens_no_row_at_the_boundary`, `test_row_count_is_the_fixture_history_plus_the_real_changes` |
| Current `snap_project` row and `dim_project` carry the latest value | `test_current_row_and_dimension_carry_the_latest_value`, `test_no_current_row_differs_from_the_latest_capture` |
| Real change at the boundary in another tracked column opens a row | `test_real_change_at_the_boundary_in_another_column_still_opens_a_row`, `test_null_to_value_in_a_column_every_layout_has_still_opens_a_row` |
| Real change in the added column after the boundary opens a row | `test_real_change_in_the_added_column_after_the_boundary_still_opens_a_row`, `test_carried_value_is_the_boundary_value_even_when_null` |
| Notes record total and 2025-07-01 rows before and after, and 44 changed, 14 new | T2 note. Expected before 9,122 and 2,631, after 6,692 and 201 |
| Write-back stated in a code comment, raw snapshots untouched | Comment in `stg_register_tracked.sql`, `test_only_the_tracked_model_holds_written_back_values`, `test_raw_snapshot_files_are_unchanged`, T2 raw checksums |

## Out of scope

- The method-text rewording (2,027 rows at 2024-10-24) and the 1,445 reopened rows on other dates.
- The other reopened `permanence_finish` changes at 2025-07-01, including the 71 that moved by one day. They stay as real changes.
- The luminosity DuckDB. It keeps its current history until its next monthly run that has work to do; that run does load, snapshot-all and build in order, so it needs no special step.

## Implementation Notes

- 2026-11-04T00:28:13.543Z: Measured effect of the stg_register_tracked change on real data (lux DuckDB, run with PYTHONPATH set to the worktree src).

snap_project total rows / distinct projects: before 9122 / 3088, after 6692 / 3088.
Rows opened at 2025-07-01: before 2631, after 201.

Rows opened per date, before -> after:
2024-04-12 2133 -> 2133
2024-05-26 33 -> 33
2024-10-24 2256 -> 2256
2025-03-16 245 -> 245
2025-03-17 39 -> 39
2025-04-17 76 -> 76
2025-07-01 2631 -> 201
2025-11-11 554 -> 554
2025-12-05 246 -> 246
2026-03-13 244 -> 244
2026-07-10 410 -> 410
2026-09-27 197 -> 197
2026-10-20 58 -> 58

fct_register_changes after: 44 changed, 14 new at 2026-10-20 (same as before).

Command output tail (accu-tracker load && dbt snapshot-all && dbt build, exit 0; the same sequence was first rehearsed on a copy with identical results):
  register_snapshots: 37057
  boundaries: 2557
  cea: 0
  vegetation_trend: 0
  snapshotted 14 register dates: 2024-04-12, 2024-05-26, 2024-10-24, 2025-03-16, 2025-03-17, 2025-03-26, 2025-04-17, 2025-07-01, 2025-11-11, 2025-12-05, 2026-03-13, 2026-07-10, 2026-09-27, 2026-10-20
  dbt build passed

Checks: raw register checksums are unchanged (shasum diff of 28 files before and after is empty). Current snap_project rows and marts.dim_project is_current rows have 0 differences from stg_register_current for every one of the 12 tracked columns. Raw nulls are kept: count of agent, project_suppressors, crediting_period_end, permanence_start before 2025-07-01 is 0, 0, 0, 0.

Why 2,430 rows were suppressed and not the 2,449 in the story: 19 rows went from null to a date in permanence_finish, a column every layout has. All 20 projects with that null-to-date change (the 19 plus ERF177374, which also changed permanence_period) have a permanence_start between 2025-03-24 and 2025-05-27, so they are real register changes and still open, giving 201 rows at 2025-07-01 rather than 182. The 132 reopened rows (a row closed and a new one opened at 2025-07-01 for the same project; the other 69 are new projects) are permanence_finish 115, permanence_period and permanence_finish 1, is_revoked 8, method 4, proponent 4.

Out of scope and unchanged: the method-text rewording (2,027 rows at 2024-10-24) and the reopened rows on other dates.

The luminosity DuckDB is not touched by this story and keeps its current history until its next monthly run that has work to do.
- 2026-11-05T08:49:56.760Z: Correction to the per-date list in the note above: it omits 2025-03-26, the 14th snapshotted date, which opened 0 rows before and after. The listed lines still sum to 9,122 and 6,692.

## Questions
