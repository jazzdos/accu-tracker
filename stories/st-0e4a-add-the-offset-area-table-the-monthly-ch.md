---
id: st-0e4a
title: "Add the offset area table, the monthly change list and a mass-change warning"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-07f6]
touches: [README.md, dbt/dbt_project.yml, dbt/models/marts/fct_offset_area.sql, dbt/models/marts/fct_offset_changes.sql, dbt/models/marts/schema.yml, dbt/tests/assert_one_offset_area_row_per_snapshot.sql, dbt/tests/warn_offset_mass_change.sql, docs/research/framework-findings.md, tests/conftest.py, tests/test_offsets_area.py, tests/test_offsets_changes.py, tests/test_offsets_docs.py, tests/test_offsets_mass_change.py]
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

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-0e4a)

Prerequisites st-7243 and st-07f6 are merged. Present and matching the story: `dbt/snapshots/snap_offset.sql` (check cols = var `offset_tracked_columns` + `on_register`, removal rows with `on_register` false), `dbt/models/marts/dim_offset.sql` (removal rows left out, valid_to from the next snapshot incl. removal row, duplicate same-snapshot rows collapsed), `dbt/models/staging/stg_offsets.sql` (one row per as_of and offset_id; has stated_area_ha, computed_area_ha, area_crs, polygon_count, repaired_count, offset_bioregions, geometry_fingerprint and every tracked column), the var `offset_tracked_columns` and `offsets_as_of` in `dbt/dbt_project.yml`, `snapshots.snapshot_offsets` / `warned_tests` / `build` in `src/accu_tracker/snapshots.py`, fixtures `tests/fixtures/offsets/{2026-10-15,2026-11-15}` (11 offsets each; 900002 condition_status change, 900003 moved vertex, 900005 rotated ring + 1e-12 noise, 900007 removed and blank-area, 900011 new) and helpers `build_fixture_root`, `lay_offsets_snapshots` in `tests/fixture_root.py`.

Findings that shape the plan:
- `tests/test_offsets_staging.py::test_every_offsets_node_is_tagged_and_selected_by_the_tag` asserts that every model, snapshot and test node whose name contains "offset" is tagged `offsets` and vice versa. So both new models, the new singular test(s) and every generic test on the new models must carry tag `offsets` and have "offset" in the name. Generic tests in schema.yml need explicit `config: {tags: [offsets]}` like the dim_offset ones.
- Mass-change precedent `dbt/tests/warn_mass_change_on_one_column.sql` reads staging (not the snapshot) so it works without a replay, uses `>= count` and `> share * compared`, `severity='warn'`, `store_failures=true`. The new test does the same on `stg_offsets`. Guard: with only one offsets snapshot there is no previous one, so it must return no rows (otherwise every first snapshot would warn as 100% appeared).
- `fct_offset_changes` reads `marts.dim_offset` (not snap_offset directly). dim_offset already leaves removal rows out and collapses duplicate same-snapshot rows, so: started = rows with valid_from = latest as_of, ended = rows with valid_to = latest as_of; key on both sides is changed, only start is new, only end is removed. A removed offset has valid_to = removal as_of and no started row. An offset that returns after a gap shows as new (its earlier row ended at the removal date). Latest as_of = max(as_of) of stg_offsets.
- The session `warehouse` fixture in tests/conftest.py has no offsets snapshots; the empty-offsets build must stay green (new models and the new test return no rows on empty staging). The existing offsets history fixture lives inside tests/test_offsets_history.py as module-private helpers, so a shared session fixture is added to conftest rather than importing from a test module.
- Fixture expectation for fct_offset_area: 22 rows (11 offsets x 2 as_of), `area_crs` EPSG:3577 on all, `area_ratio` null for 900007 (blank o_area) at 2026-10-15.
- Fixture expectation for fct_offset_changes at 2026-11-15: exactly 4 rows: 900011 new, 900007 removed, 900002 changed `condition_status`, 900003 changed `geometry_fingerprint`; 900005 absent.
- Fixture expectation for warn_offset_mass_change: defaults (0.05, 25) pass. Both vars 0 warn; stored failures in `dbt_test__audit.warn_offset_mass_change` columns `change_kind`, `offsets_changed`, `offsets_compared`: rows ('appeared_or_vanished', 2), ('condition_status', 1), ('geometry_fingerprint', 1). Share denominator: offsets on either snapshot for appeared_or_vanished, offsets on both for column kinds. With min_count 2 and share 0.01 it warns; with min_count 3 it is silent.

## Steps

1. Shared fixture and `marts.fct_offset_area` (batch 1)
   - `tests/conftest.py`: add session fixture `offsets_warehouse` (fixture root + curated boundaries + both offsets snapshots curated, `load_all`, `snapshot_all`, `snapshot_offsets`, `build`) and a read-only `offsets_query` connection fixture.
   - `tests/test_offsets_area.py` (red first): proves one row per as_of and offset_id (22 rows, no duplicate keys), `area_crs` EPSG:3577 on every row, `area_ratio` null only where stated area is null (900007 at 2026-10-15) and equal to computed/stated elsewhere, polygon_count/repaired_count match stg_offsets (900008 repaired_count >= 1), built column list equals documented list, every column has a description, and the model is tagged offsets.
   - `dbt/models/marts/fct_offset_area.sql`, plus a block in `dbt/models/marts/schema.yml` with descriptions for every column and tagged tests (not_null, accepted_values area_crs, a singular test `dbt/tests/assert_one_offset_area_row_per_snapshot.sql`).

2. `marts.fct_offset_changes` (batch 2)
   - `tests/test_offsets_changes.py` (red first): exactly the four rows, 900005 absent, columns exactly offset_id, project_name, change_type, changed_columns, as_of; changed_columns empty string for new/removed; removed row keeps project_name from its last row; a single-snapshot root gives all offsets `new`; tag listing includes the model.
   - `dbt/models/marts/fct_offset_changes.sql` and its schema.yml block (all five columns described; tests tagged offsets: not_null, unique offset_id, accepted_values change_type).

3. `warn_offset_mass_change` (batch 2, parallel with step 2: disjoint files)
   - `tests/test_offsets_mass_change.py` (red first): defaults give no warning and `warned_tests()` lacks the name; both vars at 0 warn, `warned_tests()` returns the name, stored failures equal the three rows above; min_count boundary (2 warns, 3 silent with share 0.01); one-snapshot root does not warn; `dbt ls --select tag:offsets` lists the test; the defaults in dbt_project.yml are 0.05 and 25; build exits zero when it warns.
   - `dbt/tests/warn_offset_mass_change.sql` and two vars in `dbt/dbt_project.yml`: `offset_mass_change_min_share: 0.05`, `offset_mass_change_min_count: 25`.

4. Docs and close-out (batch 3)
   - `README.md`: paragraph after the offsets history paragraph naming `marts.fct_offset_area`, `marts.fct_offset_changes`, `warn_offset_mass_change`, the two vars and the stored-failures table.
   - `docs/research/framework-findings.md`: one `| st-0e4a |` row (no framework module touched; note the snapshot-vs-dim_offset choice and the tag invariant).
   - `tests/test_offsets_docs.py`: add assertions (new tests only) that README names the new models/test/vars and the findings file has exactly one st-0e4a row. No em dashes anywhere.
   - Run the full gate in order: ruff check, ruff format --check, mypy src, pytest -q. `tests/test_dbt_facts.py` and `tests/test_dbt_warnings.py` and every other existing test pass with unchanged assertions.

## Acceptance mapping
- AC1: tests/test_offsets_area.py. AC2 and AC3: tests/test_offsets_changes.py. AC4: tests/test_offsets_mass_change.py. AC5: schema column-description tests in both new test files plus the ls test. AC6: full pytest run.

## Implementation Notes

- 2026-11-15T08:04:50.749Z: Build batch b1 (fct_offset_area, offsets_warehouse fixture) done. The fixture has 10 offsets per snapshot (11 on either, 9 on both), not 11 as the plan said; tests assert 20 area rows.
- 2026-11-15T10:21:33.206Z: Build done: fct_offset_changes, warn_offset_mass_change (vars 0.05 and 25), docs and findings row. Gate: ruff clean, mypy clean, pytest 1192 passed, 1 skipped. Stored failures with both vars at 0: appeared_or_vanished 2/11, condition_status 1/9, geometry_fingerprint 1/9.
