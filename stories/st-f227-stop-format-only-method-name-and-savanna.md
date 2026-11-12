---
id: st-f227
title: "Stop format-only method, name and Savanna label changes opening history rows"
type: bug
priority: P2
complexity: hard
depends_on: []
discovered_from: st-4803
touches: [dbt/models/staging/stg_register_tracked.sql, dbt/macros/history_keys.sql, dbt/tests/warn_mass_change_on_one_column.sql, dbt/dbt_project.yml, tests/test_dbt_format_noise.py, README.md, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-05
updated: 2026-11-12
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

- [ ] A pytest shows dash spacing
- [ ] the Native Species wording
- [ ] a Variation title resolving to its parent and a first compilation suffix each open no new snap_project row
- [ ] A pytest shows a change from Compilation No. N to M and a move to a different determination each still open a row
- [ ] A pytest shows
- [ ] in both proponent and agent
- [ ] that case
- [ ] whitespace
- [ ] punctuation
- [ ] ampersand against and
- [ ] legal-form spelling
- [ ] and word and list order open no row
- [ ] while a change of words still opens one
- [ ] A pytest shows Savanna Burning to Savanna Fire Management opens no row and any other method_type change still opens one
- [ ] A pytest shows the current snap_project and dim_project rows hold the latest capture's exact text in all four columns
- [ ] and an earlier capture in a run displays the run's last spelling
- [ ] A pytest shows stg_register and dim_method keep both spellings of a format-only change
- [ ] A pytest shows a format-only change at the latest capture leaves the project out of fct_register_changes
- [ ] A pytest shows a format-only change in one column and a real change in another at one capture open one row whose changed_columns lists only the real column
- [ ] A pytest shows a format-only agent change after the capture that first adds agent opens no row
- [ ] so the absent-column carry and the runs compose
- [ ] A pytest shows snapshot_all run twice gives identical rows
- [ ] A pytest shows the mass-change test warns above both thresholds
- [ ] stays silent below either
- [ ] and dbt build exits 0 in both cases
- [ ] Story notes record
- [ ] on a fresh copy of the lux DuckDB after dbt snapshot-all and dbt build with exit 0: 4
- [ ] 332 snap_project rows and 3
- [ ] 088 projects
- [ ] and reopened rows by capture 2024-05-26 13
- [ ] 2024-10-24 85
- [ ] 2025-03-16 50
- [ ] 2025-03-17 12
- [ ] 2025-04-17 16
- [ ] 2025-07-01 132
- [ ] 2025-11-11 295
- [ ] 2025-12-05 100
- [ ] 2026-03-13 150
- [ ] 2026-07-10 234
- [ ] 2026-09-27 122
- [ ] 2026-10-20 35
- [ ] Story notes record on that copy: fct_register_changes 35 changed and 14 new
- [ ] 9 of the changed in Western Australia
- [ ] dim_method 117 rows
- [ ] 0 current rows differing from the latest capture in any tracked column
- [ ] and whether the mass-change test warned
- [ ] Story notes record
- [ ] on a fresh copy still holding the old history
- [ ] what a plain dbt build does with the new code: exit status
- [ ] snap_project row count
- [ ] fct_register_changes counts and any test that fails or warns
- [ ] The stg_register_tracked comment states that history rows show the run's last spelling and records Jarrod's 2026-11-05 decision
- [ ] README states that the rules reach existing history only through snapshot-all
- [ ] and docs/research/framework-findings.md has its row
- [ ] No real proponent or agent name appears in the diff
- [ ] the commit messages or the story notes

## Implementation Plan

## Implementation Notes

- 2026-11-05T10:30:04.460Z: Superseded by st-2b96. The --ac flag splits on commas, so this story's acceptance criteria were shredded, and the CLI has no way to rewrite them. Do not claim this story. Nothing was implemented on it.
- 2026-11-12T03:19:53.121Z: 2026-11-12: closed without code at Jarrod's ask (drop from the board). Duplicate of st-2b96, which is done and has the same description; the work landed there. The CLI has no cancel, so this is closed with --allow-empty --allow-unplanned and archived.

## Questions
