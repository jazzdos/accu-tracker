# 0004 format-only changes open no history row

## Status

Accepted 2026-11-05 (Jarrod), recorded in story st-2b96 as "Option 2".

## Context

`snap_project` is a type-2 history built with the dbt `check` strategy over the monthly register captures (0002). Replaying the 14 register captures, backfilled from the Wayback Machine (st-f073) with historical headers mapped at load (st-b09e), opened far more rows than the register really changed. Three stories dealt with the noise in turn:

- st-63d1 (2026-11-03) normalised `contracted_on`, which flipped between `Apr-15`, `1/04/2015` and `42095` across captures. `snap_project` fell from 12,244 to 9,122 rows for 3,088 projects.
- st-4803 (decided by Jarrod 2026-11-04) stopped the capture that first carries a tracked column opening a row for every project, because "the register only gained columns".
- st-2b96 (2026-11-05) dealt with what remained. After st-63d1 and st-4803 the lux data root held 6,692 `snap_project` rows for 3,088 projects, so 3,604 rows were reopened. A measurement on a scratch copy on 2026-11-05 found that 2,360 of them changed only text format, 174 were source corrections and 1,070 carried a real change.

Options considered: the story names the chosen option as "Option 2" and describes it ("normalise the method title, the proponent and agent names and the Savanna method_type label for change detection only"). Options 1 and 3 are not written down in the story, the commits, the findings log or the ops log; not recorded.

Design choices recorded in the story for how to implement Option 2:

- Put a normalised key in `check_cols` and add columns to `snap_project`. Rejected: a key-only check would freeze the display text and break `test_no_current_row_differs_from_the_latest_capture`.
- Chosen: keep `check_cols` on the displayed text, group each project's consecutive captures that share a key into a run in `stg_register_tracked`, and show every capture in a run with the text of the run's last capture. The check strategy then opens no row inside a run, a key change still differs in text and opens one, and the current row still equals the latest capture.

Sources: `stories/archive/st-2b96-stop-format-only-method-name-and-savanna.md` (description, design, implementation plan and notes), `stories/archive/st-63d1-stop-format-and-layout-changes-opening-t.md`, `stories/archive/st-4803-stop-register-columns-first-appearing-at.md`, `stories/archive/st-f45d-pin-history-key-and-cea-id-edge-cases-an.md`, commits 7b3f945 and ed0a518, `docs/research/framework-findings.md` (st-4803 and st-2b96 rows).

## Decision

Format-only changes in `method`, `proponent`, `agent` and `method_type` open no history row in history rebuilt by `accu-tracker dbt snapshot-all`, which the monthly run does. A plain `dbt build` on a new capture opens a row until the next rebuild. Compilation-number changes and source corrections still open rows. The four columns are compared by a key, and the other eight tracked columns stay exact:

- Method: the title with a trailing `(Compilation No. N)`, dash spacing, the `Native Species` wording and two Variation titles resolved to their parent determination, plus the compilation number. A capture with no suffix takes the next suffix of the same project and determination, so a first suffix opens no row while a change from N to M opens one.
- Proponent and agent: the same words in any case, punctuation, ampersand or `and`, `Pty` or `Proprietary`, `Ltd` or `Limited` spelling, and word or list order. A change of words opens a row.
- method_type: `Savanna Burning` reads as `Savanna Fire Management`; any other change opens a row.

A history row shows the last spelling of its run, not the text at that capture. `stg_register`, `raw.*`, the raw snapshot files and `dim_method` keep the source text.

Out of scope in the story: source-correction rules (one-day `permanence_finish` shifts, `contracted_on` re-dating, self-agent clearing), a `change_kind` classification, entity renames that change words, and dropping compilation-number changes.

## Consequences

- The rules reach existing history only through `accu-tracker dbt snapshot-all`, which rebuilds `snap_project` from empty and which `accu-tracker monthly` runs when it has downstream work. A plain `dbt build` leaves old rows in place. `README.md` says so.
- Measured on a copy of the lux DuckDB after a replay: 4,332 `snap_project` rows for 3,088 projects against 6,692, and `fct_register_changes` at the latest capture 35 changed and 14 new against 44 and 14. No current row differs from the latest capture. A plain build on the old history exits 0 and leaves 6,692 rows (story st-2b96, notes).
- The key rules cover only the forms seen in the 14 captures, so a future register relabel would flood `fct_register_changes`. A warn-level singular test, `warn_mass_change_on_one_column`, flags a tracked column that differs between the last two captures for more than 5 percent of projects and at least 25 projects (dbt vars `mass_change_min_share` and `mass_change_min_projects`). It reads `stg_register_tracked`, so it does not depend on a replay, and it never fails a build.
- A warn is hidden by `--quiet`, so st-e9a0 made `accu-tracker dbt build` and `monthly` report warned tests without alerting. st-37fb stores the warned column and project count. Jarrod decided on 2026-11-14 that a warned mass change does not hold export and upload (st-37fb notes, epic st-cc44).
- st-f45d (2026-11-05) pinned the key edge cases and stated the rule in the `dim_project` and `snap_project` comments, `dbt/models/marts/schema.yml` and the `AGENTS.md` locked decisions. It found names differing only in non-ASCII characters merged into one key (a bug, st-0ffb), fixed in commit 5463cb8. Changing a key changes history only through `snapshot-all`.
- Reversing this decision needs a new ADR that supersedes this one.
