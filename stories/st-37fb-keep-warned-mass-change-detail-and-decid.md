---
id: st-37fb
title: Keep warned mass change detail and decide whether it holds a publish
type: bug
priority: P3
depends_on: []
discovered_from: st-e9a0
touches: [README.md, dbt/tests/warn_mass_change_on_one_column.sql, site/index.html, stories/st-37fb-keep-warned-mass-change-detail-and-decid.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, system/README.md, tests/test_dbt_format_noise.py, tests/test_site.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-14
parked_complexity: routine
---

## Description

On accu-tracker monthly --publish a warned mass change prints only the test name at src/accu_tracker/monthly.py:231, then export and upload run and Kuma reports up. dbt/tests/warn_mass_change_on_one_column.sql has no store_failures, so which column changed and how many projects were affected cannot be read afterwards. This is not a defect while nothing is public. It does apply if --publish is still on the monthly unit at a run with changes. Held while no publish is assumed; it must be settled before any public flip.

## Acceptance Criteria

- [ ] warn_mass_change_on_one_column has store_failures true and a test reads the stored column and count
- [ ] Epic st-cc44 records a decision on whether a warned mass change holds export and upload once the site is public

## Implementation Plan

## Findings from the worktree

- `dbt/tests/warn_mass_change_on_one_column.sql` has `{{ config(severity='warn') }}` only. It returns rows `column_name, projects_differing, projects_compared` (one per tracked column over the thresholds), so stored failures already hold the column and the count.
- Verified by a throwaway dbt project in /tmp using this repo's `dbt_project.yml`, `profiles.yml` and `macros/generate_schema_name.sql`: `config(severity='warn', store_failures=true)` builds in DuckDB, exits 0, and the failure table lands in schema `dbt_test__audit`, table `warn_mass_change_on_one_column`. The custom `generate_schema_name` does not interfere. dbt replaces the table on each build (an empty table when the test passes), so it holds the latest run only.
- No existing test or code lists all schemas or tables: every `information_schema` query in tests filters on a named schema (`staging`, `snapshots`, `raw`, `marts`), so a new `dbt_test__audit` schema breaks none of them.
- `monthly.py` line 231 area (`for name in warned: out(...)`) and `snapshots.warned_tests` return test names only. Decision in force is publish anyway, so no hold is added. `monthly.py`, `snapshots.py`, `tests/test_monthly.py` and `tests/test_dbt_warnings.py` need no change: the stored table is the detail, readable afterwards from `curated/accu.duckdb`. (The story lists them as touches, but changing them is optional and the guidance says keep it minimal.)
- Criterion 2 is already met on the board (epic st-cc44 note, 2026-11-14, decision 3). No task, nothing under `stories/` is edited.
- `docs/research/framework-findings.md` is for framework touchpoints; this change touches none, so no row.

## Steps

1. Test first, `tests/test_dbt_format_noise.py` (append after `test_mass_change_counts_a_project_count_at_the_threshold`, using the existing `mass_root` fixture, `_mass_test_result` and `_query` helpers). Add `test_mass_change_stores_the_changed_column_and_count`: call `_mass_test_result(mass_root)` (it runs `dbt build` and returns `("warn", 1)`), then `_query(mass_root, "select column_name, projects_differing, projects_compared from dbt_test__audit.warn_mass_change_on_one_column")` and assert it equals `[("agent", 30, 60)]`. The fixture comment says 60 projects, 30 clones change agent and 40 change proponent format only (which must not count); confirm the AGENT column name in the tracked columns is `agent` and the numbers by running the test. Add a second test, `test_mass_change_failure_table_is_empty_when_the_test_passes`, that runs `_mass_test_result(mass_root, {"mass_change_min_projects": 31})`, expects `("pass", 0)`, and asserts the stored table has zero rows. This proves the table reflects the latest build and does not keep a stale warning. Run it and see the first test fail (relation missing) before step 2.
2. `dbt/tests/warn_mass_change_on_one_column.sql`: change the config line to `{{ config(severity='warn', store_failures=true) }}` and add one comment sentence: the failing rows (column, projects differing, projects compared) are kept in `dbt_test__audit.warn_mass_change_on_one_column` in the DuckDB file, replaced on every `dbt build`, so a warned run can be read afterwards. Both new tests pass; the existing mass-change tests still pass.
3. Docs: `README.md`, after the paragraph that ends "...opens a row until the next replay." (around line 42), add a short paragraph: a warned mass change in one tracked column does not stop the monthly run, export or upload; the warning detail is stored in `dbt_test__audit.warn_mass_change_on_one_column` in `curated/accu.duckdb` (columns `column_name`, `projects_differing`, `projects_compared`), holds the latest `dbt build` only, and is empty when the test passes. Add one matching sentence to the Behaviour list in `system/README.md` (after "Publishing runs only after the dbt build succeeds."): a dbt test warning, including a mass change, does not hold export or upload, and the stored detail is where the README says. Check `tests/test_system_readme.py` and any README test still pass (they check this file's structure, so keep the bullet style).
4. Verify in the conda env, one command each: `conda run -n accu-tracker ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (offline fixtures only, nothing downloads).

## Implementation Notes

- 2026-11-14T04:21:10.925Z: Unparked 2026-11-14: Jarrod approved publishing that day. His decision for the second acceptance criterion is already recorded in the notes of epic st-cc44 (2026-11-14, decision 3): a warned mass change does not hold export and upload once the site is public; the run stores which column changed and how many projects, and still publishes. So this story only has to keep the detail (store_failures and the test that reads the stored column and count). It adds no hold to monthly.py.
- 2026-11-14T04:59:35.407Z: touches-expansion: overlaps st-cf23 (AGENTS.md, README.md, src/accu_tracker/cea.py, src/accu_tracker/fetchlog.py, stories/st-2a4a-stop-ingest-cea-resetting-a-cea-row-that.md, stories/st-37fb-keep-warned-mass-change-detail-and-decid.md, stories/st-7eb6-mark-the-cea-source-rows-redistributable.md, stories/st-cc44-milestone-4-public-flip.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, tests/test_cea.py) — coordinate or split

## Questions

- 2026-11-05T14:28:53.985Z: Held under Jarrod's no publish assumption of 2026-11-05. This must be done before any public flip. Unpark it when publishing resumes?
