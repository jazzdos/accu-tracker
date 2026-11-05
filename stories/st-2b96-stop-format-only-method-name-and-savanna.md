---
id: st-2b96
title: "Stop format-only method, name and Savanna label changes opening history rows"
type: bug
priority: P2
complexity: hard
depends_on: []
discovered_from: st-4803
touches: [README.md, data/SOURCES.md, dbt/dbt_project.yml, dbt/macros/history_keys.sql, dbt/models/staging/schema.yml, dbt/models/staging/stg_register_tracked.sql, dbt/tests/warn_mass_change_on_one_column.sql, docs/research/2026-10-30-cea-zip-format.md, docs/research/framework-findings.md, site/README.md, src/accu_tracker/cea.py, src/accu_tracker/export.py, src/accu_tracker/preflip.py, stories/st-2b96-stop-format-only-method-name-and-savanna.md, stories/st-5986-keep-cea-masked-trend-rows-out-of-the-ex.md, stories/st-8fe5-accept-the-field-sets-the-47-real-cea-zi.md, stories/st-cc44-milestone-4-public-flip.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, stories/st-f227-stop-format-only-method-name-and-savanna.md, tests/test_cea.py, tests/test_dbt_format_noise.py, tests/test_export.py, tests/test_preflip.py, tests/test_sources.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

st-63d1 and st-4803 left 3,604 reopened rows in snap_project on the lux data root. A measurement on a scratch copy on 2026-11-05 found 2,360 change only text format, 174 are source corrections and 1,070 carry a real change. Jarrod chose Option 2 on 2026-11-05: normalise the method title, the proponent and agent names and the Savanna method_type label for change detection only. Compilation number changes keep opening rows. Source corrections keep opening rows.

## Design

Extend the write-back idiom in `dbt/models/staging/stg_register_tracked.sql`. After the existing carry for columns a layout lacks, take four columns (method, proponent, agent, method_type) and, per project and column, group consecutive captures with the same key into a run. Every capture in a run displays the text of the run's last capture. The check strategy then opens no row inside a run, a key change still differs in text and opens one, and the current row still equals the latest capture.

Do not put a key in `check_cols` and do not add columns to snap_project. A key-only check would freeze the display text and break `test_no_current_row_differs_from_the_latest_capture`. The model's comment must state that history rows show the last spelling of the run, not the text at that capture, and record Jarrod's decision. `snap_project.sql` and `dim_project.sql` keep their pointers to that comment.

Keys, as dbt macros beside `dbt/macros/clean.sql`. These exact rules were replayed against the 14 real captures:

- Determination key: remove a trailing `(Compilation No. N)`, turn `\s+-\s*|\s*-\s+` into `-`, turn `Native Species` into `Native Tree Species`, collapse whitespace, trim. Two aliases follow: a title ending `Animal Effluent Management) Methodology Determination Variation 2022` becomes `Determination 2019`, and one ending `Coal Mine Waste Gas) Methodology Determination Variation 2021` becomes `Determination 2015`.
- Method key: the determination key plus the compilation number. The number comes from the suffix (`Compilation No\.?\s*(\d+)`). A capture with no suffix takes the next suffix of the same project and determination, looking forward: `coalesce(raw, first_value(raw ignore nulls) over (partition by project_id, determination order by as_of rows between current row and unbounded following))`. So a first suffix opens no row, a change from N to M opens one, and a different determination opens one.
- Name key, for proponent and agent separately: lower case; non-alphanumeric runs to a space; `\bproprietary\b` to `pty`; `\blimited\b` to `ltd`; drop `\band\b`; split on whitespace, drop empties, sort as a multiset with no dedupe, rejoin with a space. Null stays null. Same words means same key, so word order, list order, case, punctuation, ampersand and legal-form spelling open no row.
- method_type key: `Savanna Burning` reads as `Savanna Fire Management`; every other value is itself.

The other eight tracked columns stay exact.

Add a warn-level singular dbt test for a mass change: a tracked column in which the latest capture's value differs from the previous capture's in `stg_register_tracked` for more than 5% of projects and at least 25 projects, with both thresholds as dbt vars. The normaliser covers forms seen so far, so a future CER relabel would otherwise flood `fct_register_changes` unnoticed. The test must read the two captures in `stg_register_tracked`, not snap_project, so its result does not depend on whether history has been replayed. It warns and never fails a build.

## Effect on a data root that already has history

The new rules only reach existing history through a replay. `accu-tracker dbt snapshot-all` rebuilds from empty, and `accu-tracker monthly` already runs it. A plain `dbt build` snapshots only the latest capture, whose staged text is unchanged, so it should open nothing and leave old history rows in place. If a newly loaded capture is snapshotted by a plain build without a replay, a format-only change there still opens a row until the next replay. README states this in its pipeline section. Measure the first behaviour on a copy; see the acceptance criteria.

## Out of scope

Source-correction rules (one-day permanence_finish shifts, contracted_on re-dating, self-agent clearing), a `change_kind` classification, entity renames that change words, and dropping compilation number changes. `stg_register`, `raw.*`, the raw snapshot files and `dim_method` keep source text. No export or site code changes; they pick the result up through `fct_register_changes`. Do not touch luminosity and do not push.

## Constraints

- Measure on a fresh copy of `~/data/accu-tracker/curated/accu.duckdb` under a scratch directory, with `ACCU_TRACKER_DUCKDB` pointing at the copy. Never write to the real file. No network.
- Tests use invented names only. No real proponent or agent name goes in tests, code comments, commit messages, story notes or findings rows. Refer to real projects by project id only.
- Add a row to `docs/research/framework-findings.md` in the same task, or state there that there was no framework touchpoint, following the file's format. The file merges with `merge=union`, so add a row without reflowing others.

## Acceptance Criteria

- [ ] A pytest shows dash spacing, the Native Species wording, a Variation title resolving to its parent and a first compilation suffix each open no new snap_project row
- [ ] A pytest shows a change from Compilation No. N to M and a move to a different determination each still open a row
- [ ] A pytest shows, in both proponent and agent, that case, whitespace, punctuation, ampersand against and, legal-form spelling, and word and list order open no row, while a change of words still opens one
- [ ] A pytest shows Savanna Burning to Savanna Fire Management opens no row and any other method_type change still opens one
- [ ] A pytest shows the current snap_project and dim_project rows hold the latest capture's exact text in all four columns, and an earlier capture in a run displays the run's last spelling
- [ ] A pytest shows stg_register and dim_method keep both spellings of a format-only change
- [ ] A pytest shows a format-only change at the latest capture leaves the project out of fct_register_changes
- [ ] A pytest shows a format-only change in one column and a real change in another at one capture open one row whose changed_columns lists only the real column
- [ ] A pytest shows a format-only agent change after the capture that first adds agent opens no row, so the absent-column carry and the runs compose
- [ ] A pytest shows snapshot_all run twice gives identical rows
- [ ] A pytest shows the mass-change test warns above both thresholds, stays silent below either, and dbt build exits 0 in both cases
- [ ] Story notes record, on a fresh copy of the lux DuckDB after dbt snapshot-all and dbt build with exit 0: 4,332 snap_project rows and 3,088 projects, and reopened rows by capture 2024-05-26 13, 2024-10-24 85, 2025-03-16 50, 2025-03-17 12, 2025-04-17 16, 2025-07-01 132, 2025-11-11 295, 2025-12-05 100, 2026-03-13 150, 2026-07-10 234, 2026-09-27 122, 2026-10-20 35
- [ ] Story notes record on that copy: fct_register_changes 35 changed and 14 new, 9 of the changed in Western Australia, dim_method 117 rows, 0 current rows differing from the latest capture in any tracked column, and whether the mass-change test warned
- [ ] Story notes record, on a fresh copy still holding the old history, what a plain dbt build does with the new code: exit status, snap_project row count, fct_register_changes counts and any test that fails or warns
- [ ] The stg_register_tracked comment states that history rows show the run's last spelling and records Jarrod's 2026-11-05 decision, README states that the rules reach existing history only through snapshot-all, and docs/research/framework-findings.md has its row
- [ ] No real proponent or agent name appears in the diff, the commit messages or the story notes

## Implementation Plan

# st-2b96 plan: stop format-only method, name and Savanna label changes opening type-2 rows

## Verified state (worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-2b96`, HEAD a1ddc6e, 2026-11-05)

File pointers checked against the worktree:

- `dbt/models/staging/stg_register_tracked.sql` exists with the absent-column carry and the 2026-11-04 comment.
- `dbt/macros/clean.sql` exists; `dbt/macros/history_keys.sql` does not yet.
- `dbt/snapshots/snap_project.sql` and `dbt/models/marts/dim_project.sql` hold the pointers to the model comment. They stay unchanged.
- `tests/test_dbt_layout_columns.py` holds `test_no_current_row_differs_from_the_latest_capture` and is the pattern for the new test module.
- `raw.register_snapshots.absent_columns` is present in `~/data/accu-tracker/curated/accu.duckdb`, which holds 6,692 `snap_project` rows, 3,088 projects, and `fct_register_changes` 44 changed and 14 new. So 3,604 reopened rows, as the story says.

Probed with the exact code in this plan, on scratch copies of the DuckDB and of the worktree. The real file's sha256 was unchanged (36c258b4...) and the scratch copies are deleted:

- Replay plus build: exit 0, 4,332 rows, 3,088 projects, and every per-capture number in the acceptance criteria. `fct_register_changes` 35 changed, 14 new, 9 changed in Western Australia. `dim_method` 117. 0 current rows differ in `snap_project` and in `dim_project`. Mass-change test status `pass`.
- Plain build on old history: exit 0, PASS=80 WARN=0 ERROR=0, 6,692 rows unchanged, `fct_register_changes` 44 changed and 14 new (11 in Western Australia), `dim_method` 117, 0 current rows differ, mass-change test status `pass`.
- New capture with a plain build, on a fixture root: a format-only change opened a row with `changed_columns` `proponent`; the next `snapshot_all` removed it. This backs the README sentence.
- Existing suite with the model in place: the only failures were 7 git-dependent tests in `tests/test_infra.py` and `tests/test_site.py`, because the scratch copy had no `.git`. They pass in the worktree.
- New test module on unchanged code: 32 failed, 17 passed. On the new code: 49 passed in about 90 s.

Traps confirmed:

- The env's editable install of `accu_tracker` points at the main checkout, so `accu-tracker` and bare `python -m accu_tracker.cli` run `/Users/jarrodbaker/Documents/accu-tracker/dbt`. Measurements must set `PYTHONPATH=<worktree>/src`. `pytest` is fine because `pyproject.toml` sets `pythonpath = ["src"]`.
- `run_dbt` passes `--quiet`. A warned build printed 0 lines and exited 0. The warning's status is in `dbt/target/run_results.json`, so the tests read that file.
- The fixture has 20 projects, and the 25-project threshold needs more, so the tests clone a fixture row under invented ids and names.
- The full suite takes about 9 minutes; the foreground Bash limit is 10.

## Approach

`stg_register_tracked` keeps the carry as a first CTE and adds keys, run starts and runs. Each of the four columns gets `last_value(col) over (partition by project_id, col_run order by as_of rows between unbounded preceding and unbounded following)`. The other eight columns pass through. No key reaches the final select, `check_cols` or `snap_project`.

Keys are macros in `dbt/macros/history_keys.sql`, using the story's exact rules:

```sql
determination_key(col): strip trailing \s*\(Compilation No\.?\s*\d+\)\s*$; \s+-\s*|\s*-\s+ -> '-'; Native Species -> Native Tree Species; collapse whitespace; trim; then the two Variation aliases anchored at the end of the title
compilation_number(col): nullif(regexp_extract(col, 'Compilation No\.?\s*(\d+)', 1), '')
method key: determination || ' #' || coalesce(number, first_value(number ignore nulls) over (partition by project_id, determination order by as_of rows between current row and unbounded following), '')
name_key(col): lower; [^a-z0-9]+ -> ' '; \bproprietary\b -> pty; \blimited\b -> ltd; \band\b -> ' '; split on \s+; drop empties; list_sort with no dedupe; join with ' '. Null stays null
method_type_key(col): Savanna Burning -> Savanna Fire Management; otherwise itself
```

`dbt/tests/warn_mass_change_on_one_column.sql` has `severity='warn'`. It compares the last two captures in `stg_register_tracked` for projects in both, and returns one row per tracked column where `differing >= var('mass_change_min_projects')` and `differing > var('mass_change_min_share') * compared`. A format-only change does not count, because both captures then hold the same text. With one capture it returns nothing.

## To report to Jarrod (not blockers)

1. The mass-change warning is invisible in normal use. `accu-tracker dbt build` and `accu-tracker monthly` go through `run_dbt --quiet`, so a warn prints nothing and the run says `dbt build passed`. The status is only in `dbt/target/run_results.json`. The story asks for a warn-level test and names no Python change, so this plan does not change `snapshots.py`. T4 files it as discovered work.
2. `st-f227` is in the backlog with the same title, description and touches as this story; only the acceptance criteria are split differently. It looks like a duplicate. Left alone.
3. README has no section called pipeline. The paragraph goes in `## Architecture`, which holds the pipeline diagram.
4. `dbt/models/staging/schema.yml` is not in the story's `touches`, but its description of `stg_register_tracked` would be incomplete, so T1 adds one sentence. `story guard` allows the edit.
5. `accu-tracker monthly` runs `snapshot-all` only when it has downstream work (a new snapshot, or a missing or stale build marker). On a no-change run the old history stays until the next capture. The README sentence says so.

## Steps

### Batch 1

**T1 (TDD): keys and runs.** Files: `tests/test_dbt_format_noise.py`, `dbt/macros/history_keys.sql`, `dbt/models/staging/stg_register_tracked.sql`, `dbt/models/staging/schema.yml`.

1. Write the test module. It writes five captures in layouts 2024-10, 2025-07, 2025-11, 2026-09 and 2026-09 from `register_2026-10-20.csv`, so the 20 fixture projects never change, plus one cloned project per scenario with invented names. Then load, `snapshot_all` and a full `build`. See 28 failed, 16 passed.
2. Add the macros and the model, update `schema.yml`. See 44 passed.

What each test proves:

- `test_method_format_change_opens_no_row[...]`: dash spacing (two forms), Native Species, each Variation title resolving to its parent, a first suffix, and a suffix with or without the dot. AC1.
- `test_real_method_change_opens_one_row[...]`: N to M, a different determination, a different year. AC2.
- `test_first_suffix_opens_no_row_and_the_next_number_opens_one`: the forward-looking suffix over a chain. AC1, AC2.
- `test_name_format_change_opens_no_row[...]`: 7 forms times 2 columns. AC3.
- `test_change_of_words_in_a_name_opens_one_row[...]`: other word, repeated word (no dedupe), null to name, in both columns. AC3.
- `test_savanna_relabel_opens_no_row`, `test_other_method_type_change_opens_one_row[...]`: AC4.
- `test_current_rows_hold_the_latest_text_in_all_four_columns`, `test_no_current_row_differs_from_the_latest_capture`, `test_an_earlier_capture_displays_the_last_spelling_of_its_run`: AC5. The last one also shows two runs in one project, each with its own last spelling.
- `test_source_text_models_keep_both_spellings`: AC6.
- `test_format_change_at_the_latest_capture_stays_out_of_the_changes`: AC7.
- `test_format_and_real_change_at_one_capture_open_one_row_for_the_real_column`: AC8.
- `test_format_change_after_the_capture_that_adds_agent_opens_no_row`, `test_real_change_after_the_capture_that_adds_agent_opens_a_row`: AC9.
- `test_row_count_is_one_per_project_plus_the_real_changes`: nothing else opens or closes, including the 20 untouched projects.
- `test_snapshot_all_twice_gives_identical_rows`: AC10.

**T3: docs.** README paragraph in `## Architecture`, and one row in `docs/research/framework-findings.md` directly after the `| st-4803 |` row.

### Batch 2

**T2 (TDD, after T1): mass-change warning.** Files: `tests/test_dbt_format_noise.py`, `dbt/tests/warn_mass_change_on_one_column.sql`, `dbt/dbt_project.yml`.

1. Append the mass-change tests and see 5 failed. The root is 20 fixture rows plus 40 clones, never replayed. At the latest capture 30 clones change agent words (50%), and all 40 change proponent format.
2. Add the test and vars. See 49 passed. Run the full gates in the `AGENTS.md` order.

What each test proves (AC11):

- `test_thresholds_default_to_five_percent_and_twenty_five_projects`: the defaults.
- `test_mass_change_warns_above_both_thresholds_and_build_exits_zero`: status `warn` with 1 failing column, so the format-only proponent change is not counted, and history is not needed. `run_dbt` raises on a non-zero exit.
- `test_mass_change_stays_silent_below_either_threshold[...]`: `pass` with 31 as the project minimum, and with 0.5 as the share minimum (30 of 60 is not more than half). Both exit 0.
- `test_mass_change_counts_a_project_count_at_the_threshold`: `at least` for the project count.

### Batch 3

**T4 (after all): measurements and notes.** Fresh copies only, worktree code through `PYTHONPATH`. Replay plus build, and a plain build on old history. Compare with the expected numbers, scan for real names, write the story notes with `story note`, file the discovered story, delete the copies.

## Acceptance criteria to evidence

| AC | Evidence |
| --- | --- |
| Format-only method forms open no row | `test_method_format_change_opens_no_row`, `test_first_suffix_opens_no_row_and_the_next_number_opens_one` |
| N to M and a different determination open a row | `test_real_method_change_opens_one_row` |
| Name forms in both columns open no row, a change of words opens one | `test_name_format_change_opens_no_row`, `test_change_of_words_in_a_name_opens_one_row` |
| Savanna relabel opens none, any other method_type change opens one | `test_savanna_relabel_opens_no_row`, `test_other_method_type_change_opens_one_row` |
| Current rows hold the latest text, an earlier capture the run's last spelling | `test_current_rows_hold_the_latest_text_in_all_four_columns`, `test_an_earlier_capture_displays_the_last_spelling_of_its_run` |
| `stg_register` and `dim_method` keep both spellings | `test_source_text_models_keep_both_spellings` |
| Format-only change at the latest capture stays out of `fct_register_changes` | `test_format_change_at_the_latest_capture_stays_out_of_the_changes` |
| Format and real change at one capture | `test_format_and_real_change_at_one_capture_open_one_row_for_the_real_column` |
| Carry and runs compose | `test_format_change_after_the_capture_that_adds_agent_opens_no_row` |
| `snapshot_all` twice is identical | `test_snapshot_all_twice_gives_identical_rows` |
| Mass-change test warns, stays silent, exits 0 | the T2 tests |
| Notes: 4,332 rows and rows by capture | T4 note |
| Notes: 35 and 14, 9 in WA, 117, 0 differing, warn or not | T4 note |
| Notes: plain build on old history | T4 note |
| Comment, README, findings row | T1, T3 |
| No real proponent or agent name | T4 scan of added diff lines, commit messages and story notes |

## Out of scope

Source-correction rules, a `change_kind` classification, entity renames that change words, dropping compilation number changes, surfacing dbt warnings from `run_dbt`, export and site code, luminosity, pushing. `stg_register`, `raw.*`, the raw snapshot files and `dim_method` keep source text. `snap_project.sql` and `dim_project.sql` are not edited.

## Implementation Notes

- 2026-11-05T11:38:45.986Z: Measurements on 2026-11-05 with the worktree code (PYTHONPATH set to the worktree src), on copies of the lux DuckDB (sha256 36c258b4da792611...).

(a) Fresh copy after `dbt snapshot-all` then `dbt build`, both exit 0: snap_project 4,332 rows, 3,088 projects. Reopened rows by capture: 2024-05-26 13, 2024-10-24 85, 2025-03-16 50, 2025-03-17 12, 2025-04-17 16, 2025-07-01 132, 2025-11-11 295, 2025-12-05 100, 2026-03-13 150, 2026-07-10 234, 2026-09-27 122, 2026-10-20 35. dbt statuses: pass 63, success 17, nothing else.

(b) Same copy: fct_register_changes 35 changed and 14 new; 9 changed in Western Australia; dim_method 117 rows; current rows differing from the latest capture in any tracked column: 0 in snapshots.snap_project and 0 in marts.dim_project. warn_mass_change_on_one_column: pass, 0 failures, so it did not warn.

(c) Fresh copy still holding the old history, plain `dbt build` with the new code: exit 0, PASS=80 (pass 63, success 17), WARN=0, no test failed or warned. snap_project 6,692 rows, 3,088 projects; fct_register_changes 44 changed and 14 new (11 changed in Western Australia); dim_method 117; 0 current rows differing; mass-change test pass. Old rows stay in place until a replay, so fct_register_changes keeps counting the old format-only rows on that copy (6,692 vs 4,332 rows; 2024-10-24 alone has 2,027 reopened rows there vs 85 after replay).

(d) Planner check on a fixture root: a plain build on a newly loaded capture with a format-only change opened a row, and the next snapshot-all removed it.

(e) sha256 of ~/data/accu-tracker/curated/accu.duckdb before and after is identical (36c258b4da792611f391f0c3876f8b83a63aa15ca757157088d15ca6d806e725); only copies were written. The lux and luminosity DuckDBs are not changed by this story and keep their history until their next snapshot-all. `accu-tracker monthly` runs snapshot-all only on a run with downstream work.

(f) Points for Jarrod: the mass-change warning does not reach stdout, because run_dbt passes --quiet, so `accu-tracker dbt build` and `accu-tracker monthly` print `dbt build passed` on a warned build and the status is only in dbt/target/run_results.json; filed as discovered work st-e9a0. Story st-f227 in the backlog is a superseded stub of this story, filed first with its acceptance criteria split on commas by `story create --ac`; it can be deleted. dbt/models/staging/schema.yml is changed although not in the story's touches, to keep the model description true. README has no section called pipeline, so the paragraph is in Architecture.
- 2026-11-05T11:38:55.107Z: Real-name scan of added diff lines, new files and story notes: 1625 names checked, 0 hits.

## Questions
