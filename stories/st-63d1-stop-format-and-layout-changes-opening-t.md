---
id: st-63d1
title: Stop format and layout changes opening type-2 history rows
type: bug
priority: P2
depends_on: []
discovered_from: st-b09e
touches: [dbt/macros/clean.sql, dbt/models/staging/stg_register.sql, tests/test_dbt_contract_dates.py]
exclusive: false
created: 2026-11-03
updated: 2026-11-03
---

## Description

The backfilled register history from st-b09e is noisy: the st-b09e planner's probe found 12,244 snap_project rows for 3,088 projects. Three causes: contracted_on is tracked as text and flips between Apr-15, 1/04/2015 and 42095 across captures, opening about 430 rows per flip; tracked columns absent before 2025-07 (agent, crediting_period_end, permanence_start, project_suppressors) open a row for all 2,631 projects on 2025-07-01 as a result of loading absent columns as null; CER reworded method text for 2,027 projects at 2024-10-24. fct_register_changes at the latest date is unaffected (44 changed, 14 new on the probe). Out of scope for st-b09e, which only makes the history load. Whether rows opened at a layout boundary should be suppressed is a decision for Jarrod, so ask before changing that part.

## Acceptance Criteria

- [ ] A pytest shows the same contract date written as Apr-15
- [ ] 1/04/2015 and 42095 opens no new snap_project row
- [ ] Story notes record the snap_project row count on the lux data root before and after the change

## Implementation Plan

# st-63d1 plan: stop contract-date format flips opening type-2 history rows

## Verified state (worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-63d1`, 2026-11-03)

st-b09e has merged (HEAD 387b29f). File pointers are correct: `dbt/snapshots/snap_project.sql` (check strategy, `check_cols=var('tracked_columns')`), `dbt/dbt_project.yml` (`tracked_columns` includes `contracted_on`), `dbt/models/staging/stg_register.sql` line 40 (`{{ clean_text('contracted_on') }} as contracted_on`, plain text), `dbt/macros/clean.sql` (`clean_text`, `to_date` with d/mm/yyyy and 5-digit Excel serial support). `contracted_on` is read nowhere else in `src/`, `notebooks/` or `site/`; `dim_project.sql` and `snap_project.sql` just pass it through.

Probed a copy of the lux DuckDB (`~/data/accu-tracker/curated/accu.duckdb` copied to the scratchpad; the real file untouched):

- Current `snapshots.snap_project`: 12244 rows, 3088 projects (matches the story).
- `contracted_on` in `staging.stg_register` takes three shapes across the 14 captures: `Apr-15` (mon-yy), `1/04/2015` (d/mm/yyyy), `42095` (Excel serial), plus 14 multi-value cells such as `Nov-15, Jun-18` and `Sep-20, Sep-20` (9 projects), plus n/a (null).
- Parsing each single value to a date (mon-yy via `%b-%y`, dmy via the `to_date` formats, serial via `1899-12-30 + n`): 5950 of 5950 parsed values fall on day 1 of a month, and serial `42095` is 2015-04-01, so the three spellings of one contract date agree once parsed. 57 projects still show more than one distinct parsed date across captures (genuine edits or multi-value cells) and keep opening rows; that is expected.
- DuckDB 1.5.6 `try_strptime(x, ['%d/%m/%Y','%-d/%-m/%Y','%b-%y'])` works; `strptime('Apr-15','%b-%y')` gives 2015-04-01.

## Scope boundary

In scope: only the contract-date format flip (cause 1, ACs 1 to 3). Out of scope and must not be changed: the layout-boundary rows (tracked columns `agent`, `crediting_period_end`, `permanence_start`, `project_suppressors` absent before 2025-07 opening 2,631 rows on 2025-07-01), which the story says is Jarrod's decision, and the CER method-text rewording (cause 3, 2,027 projects at 2024-10-24), which has no acceptance criterion. `tracked_columns` in `dbt/dbt_project.yml` is not edited. The implementer states in the story notes that both remain open and are awaiting Jarrod.

## Approach

Normalise `contracted_on` in staging, so the snapshot's `check` strategy compares equal values and no snapshot or tracked-column change is needed. New macro `to_contract_dates(col)` in `dbt/macros/clean.sql` returns VARCHAR: split the cleaned cell on `,`, parse each part as d/mm/yyyy, d/m/yyyy, mon-yy or 5-digit serial, render as ISO `YYYY-MM-DD` (mon-yy resolves to day 1), keep an unparseable part as its trimmed text, rejoin with `, `. Null/`n/a`/blank stays null. `stg_register.sql` uses it for `contracted_on`. The column stays text so multi-value cells survive. `to_date` itself is not changed, so other columns are unaffected.

Known limit to state in the macro comment: `Apr-15` has no day, so a source that truly moves from `15/04/2015` to `Apr-15` still reads as a change; the register data has no such case (all parsed values are day 1).

## Steps

Tasks leave changes uncommitted; the worker commits after the gates.

### Batch 1: T1 (TDD)

1. Write `tests/test_dbt_contract_dates.py` first and watch it fail. It builds a temp data root from the fixture (`tests/fixture_root.py` `build_fixture_root`, or the `_lay_out`/`_load` pattern in `tests/test_snapshots.py`), writes three register snapshots as copies of `tests/fixtures/register_2026-10-20.csv` with different as_of folders (2026-08-20, 2026-09-20, 2026-10-20) where the `Contracted on` cell of project A is `Apr-15`, `1/04/2015`, `42095` respectively, and project B has `Jun-18` in all three except 2026-10-20 where it is `Jul-18` (control). Then `load_register`, `snapshot_all`, and query `snapshots.snap_project`.
   Tests prove: (a) project A has exactly one `snap_project` row, current, with `dbt_valid_from` 2026-08-20 and `contracted_on = '2015-04-01'` (AC1, AC2); (b) project B, a real date change, has two rows (the fix does not hide genuine edits); (c) total row count equals 20 projects plus 1 (only B opens a second row); (d) `staging.stg_register` shows `2015-04-01` for the three spellings, `2018-11-01, 2020-09-01`-style normalisation for a multi-value cell like `Nov-15, Jun-18` (assert `2015-11-01, 2018-06-01`), keeps an unparseable text part unchanged, and leaves `n/a` null. Before the fix, (a) fails with three rows.
2. Add macro `to_contract_dates` to `dbt/macros/clean.sql` (update the header comment to mention mon-yy), use it in `dbt/models/staging/stg_register.sql` for `contracted_on`. Use `lambda part:` syntax (already used in `fct_register_changes.sql`), `list_transform`, `string_split`, `array_to_string`, `strftime(..., '%Y-%m-%d')`, `try_strptime(trim(part), ['%d/%m/%Y','%-d/%-m/%Y','%b-%y'])` cast to date, and the `[0-9]{5}` serial branch. Check `dbt/models/staging/schema.yml` and `dbt/models/marts/schema.yml` for a `contracted_on` description or test and update it to say ISO text; add none if absent.
3. Run the gates in order from `AGENTS.md` (conda env `/opt/miniconda3/envs/accu-tracker`): `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. All existing tests must still pass (no existing test reads `contracted_on`).

### Batch 2: T2 (depends on T1; real data root)

4. On the lux data root (`~/data/accu-tracker`, machine lux, this machine), record before and after `snap_project` row counts for AC3. Before: `select count(*), count(distinct project_id) from snapshots.snap_project` (expected 12244, 3088; if different, record the actual). Rehearse first on a copy of `curated/accu.duckdb` in the scratchpad using `ACCU_TRACKER_DUCKDB=<copy>` and `PYTHONPATH=<worktree>/src` so the worktree code and `dbt/` are used. Then run `accu-tracker load && accu-tracker dbt snapshot-all && accu-tracker dbt build` on the real root with `PYTHONPATH=<worktree>/src` (the console script's editable install points at the main checkout), expect exit 0, and query the after count plus rows opened per `dbt_valid_from` date. Expect the 2024-04-12, 2025-03-16/17/26, 2025-04-17, 2025-07-01, 2025-11-11 and 2026-07-10 dates to lose roughly 430 rows per flip, while 2025-07-01 stays high (layout boundary, deliberately untouched). Also record `fct_register_changes` at the latest date (was 44 changed, 14 new).
5. Record in the story notes (use the `story note st-63d1 ...` CLI as st-b09e did): the before count, the after count, the per-date table, the command output tail, and a line that the layout-boundary rows and the method-text rewording are unchanged and await Jarrod's decision. Do not touch raw snapshots.

## Acceptance criteria to evidence

| AC | Evidence |
| --- | --- |
| Pytest: same contract date as Apr-15, 1/04/2015, 42095 | `tests/test_dbt_contract_dates.py` (a), (d) |
| Those spellings open no new snap_project row | `tests/test_dbt_contract_dates.py` (a), (c); control (b) shows real edits still open rows |
| Story notes record before/after row counts on lux data root | T2 step 5 |

## Scope beyond the story's `touches`

None: `dbt/macros/**`, `dbt/models/staging/**` and `tests/**` are all covered. `dbt/snapshots/**` is not edited.

## Implementation Notes

- 2026-11-03T15:06:55.733Z: Contract-date flip measured on real data (rehearsed on a copy first, exit 0; real run load + dbt snapshot-all + dbt build exit 0).
BEFORE: snap_project 12244 rows, 3088 distinct projects. AFTER: 9122 rows, 3088 distinct projects (3122 fewer rows).
Rows opened per dbt_valid_from date, before -> after: 2024-04-12 2133->2133; 2024-05-26 405->33; 2024-10-24 2256->2256; 2025-03-16 627->245; 2025-03-17 462->39; 2025-03-26 426->0 (no row opened); 2025-04-17 498->76; 2025-07-01 2631->2631; 2025-11-11 912->554; 2025-12-05 246->246; 2026-03-13 244->244; 2026-07-10 769->410; 2026-09-27 577->197; 2026-10-20 58->58.
fct_register_changes after: changed 44, new 14 (same as before).
Command output tail: "snapshotted 14 register dates: 2024-04-12 ... 2026-10-20" then "dbt build passed" (load reported register_snapshots: 37057, boundaries: 2557).
Layout-boundary rows (2,631 on 2025-07-01) and method-text rewording (2,027 at 2024-10-24; 2,256 rows opened that date) are unchanged and need Jarrod's decision before any change.

## Questions
