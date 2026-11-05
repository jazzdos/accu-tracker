---
id: st-e9a0
title: Surface dbt warnings from accu-tracker dbt build and monthly
type: bug
priority: P2
depends_on: []
discovered_from: st-2b96
touches: [README.md, dbt/dbt_project.yml, dbt/macros/history_keys.sql, dbt/models/staging/schema.yml, dbt/models/staging/stg_register_tracked.sql, dbt/tests/warn_mass_change_on_one_column.sql, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/monthly.py, src/accu_tracker/snapshots.py, stories/st-2b96-stop-format-only-method-name-and-savanna.md, stories/st-e9a0-surface-dbt-warnings-from-accu-tracker-d.md, tests/test_dbt_format_noise.py, tests/test_dbt_warnings.py, tests/test_monthly.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

run_dbt passes --quiet, so a warn-level dbt test prints nothing and accu-tracker dbt build and monthly report success. st-2b96 added warn_mass_change_on_one_column to flag a mass relabel of a tracked column, and that warning is visible only in dbt/target/run_results.json. Print warned tests after a build, and decide whether monthly should alert on them.

## Acceptance Criteria

- [ ] A pytest shows accu-tracker dbt build prints the name of a test that warned and still exits 0
- [ ] accu-tracker monthly reports warned tests in its output

## Implementation Plan

## Findings (verified in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-e9a0)

- `src/accu_tracker/snapshots.py::run_dbt` passes `--quiet`; `build()` returns None. `cli.py::_dbt` prints only "dbt build passed". `monthly.py::default_steps.build_step` calls `build()`, `MonthlySteps.dbt_build: Callable[[], None]`, and `run_monthly` does `_step("dbt build", steps.dbt_build, out)`.
- Prototype confirmed: a minimal dbt project (copy of `dbt/dbt_project.yml` + `dbt/profiles.yml`, no models, one singular test `tests/warn_always.sql` containing `{{ config(severity='warn') }} select 1 as x`) run with the exact `run_dbt` flags exits 0, prints nothing, and writes `<project>/target/run_results.json` with a result `{"unique_id": "test.accu_tracker.warn_always", "status": "warn", "failures": 1}`. So a self-contained fixture project works without touching `dbt/` or st-2b96's files and without `warn_mass_change_on_one_column`.
- No prerequisite is missing. Do not touch: dbt/models/staging/stg_register_tracked.sql, dbt/macros/history_keys.sql, dbt/tests/warn_mass_change_on_one_column.sql, dbt/dbt_project.yml, tests/test_dbt_format_noise.py, README.md, docs/research/framework-findings.md. No network, export or upload.
- Decision (from the story notes): monthly reports warned tests in its output and adds no alert (exit code stays 0).

## Steps

1. `src/accu_tracker/snapshots.py`
   - Add `warned_tests(project_dir: Path = PROJECT_DIR) -> list[str]`: read `project_dir / "target" / "run_results.json"`; return, in file order and de-duplicated, the test name for each result with `status == "warn"` and `unique_id` starting `test.`. Name is `unique_id.split(".")[2]`. Missing or unparseable file returns `[]`.
   - Change `build()` to return `list[str]`: unlink `project_dir/"target"/"run_results.json"` (missing_ok) before `run_dbt(["build"], ...)` so a stale file can never be reported, then `return warned_tests(project_dir)`. Update docstring (warn-level tests do not fail the build; their names are returned).
2. `src/accu_tracker/cli.py::_dbt`: for build, `warned = build(...)`; print `dbt test warned: <name>` per name, then `dbt build passed` (keep that exact line so existing output and docs stay valid; when warned is non-empty print `dbt build passed with N warned test(s)` instead is NOT wanted, keep the single unchanged line). Return 0.
3. `src/accu_tracker/monthly.py`
   - `MonthlySteps.dbt_build: Callable[[], Sequence[str] | None]` (import Sequence from collections.abc); `build_step` returns `build(...)`.
   - In `run_monthly`, `warned = _step("dbt build", steps.dbt_build, out) or ()`; for each name `out(f"monthly: dbt test warned: {name}")`. Final line stays `monthly: done` when none warned, becomes `monthly: done (N dbt tests warned)` hmm no: keep `monthly: done` unchanged and emit the warned lines directly after the dbt build step, before post_build steps. No alert, no exit-code change. Update the module docstring with one sentence.
4. New tests in `tests/test_dbt_warnings.py` (do not edit test_dbt_format_noise.py):
   - Fixture `warning_project(tmp_path)`: create `tmp_path/"dbt"` containing copies of `PROJECT_DIR/dbt_project.yml` and `profiles.yml` plus `tests/warn_always.sql` (`{{ config(severity='warn') }}\nselect 1 as x\n`); a `tmp_path/"root"` data root. Also a `tests/pass_always.sql` selecting zero rows (`select 1 as x where false`).
   - `test_cli_dbt_build_prints_warned_test_and_exits_zero(capsys)`: `main(["--data-root", root, "dbt", "build", "--project-dir", project])` returns 0; stdout contains `warn_always` (the line `dbt test warned: warn_always`), does not name `pass_always`, and still contains `dbt build passed`. Proves AC1 with a real dbt run and its own warning fixture.
   - `test_build_returns_only_warned_test_names`: `build(paths, project_dir=project) == ["warn_always"]`.
   - `test_build_ignores_a_stale_run_results_file`: pre-write `project/target/run_results.json` naming a warned test `stale_warn`, run build, assert `stale_warn` not in the result.
   - `test_warned_tests_missing_file_is_empty(tmp_path)`: `warned_tests(tmp_path) == []`.
   - Unit test with a hand-written run_results.json (statuses pass/warn/fail, a `model.` node with warn status, a duplicate) proving only `test.` nodes with `warn` are returned, order kept, de-duplicated.
5. `tests/test_monthly.py` (additions only): `test_monthly_reports_warned_dbt_tests`: use `make_steps` then `dataclasses.replace(steps, dbt_build=lambda: ["warn_a", "warn_b"])`, run with a collecting `out`, assert `monthly: dbt test warned: warn_a` and `...warn_b` are in the output after `monthly: dbt build` and before `monthly: done`, and the return value is 0. Second test: with the default fake (returns None) no `warned` line appears. Also a test that warned lines precede post_build steps (`export`).
6. Run the verification gate in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (inside `conda activate accu-tracker`; conda env at /opt/miniconda3/envs/accu-tracker). No downloads.

## Implementation Notes

- 2026-11-05T11:53:53.456Z: Choice on monthly: report warned tests in its output and add no alert. The acceptance criteria ask only for monthly to report them, and the pilot session relayed this choice on 2026-11-05. Scope limits for this story: stay out of the files st-2b96 touches (dbt/models/staging/stg_register_tracked.sql, dbt/macros/history_keys.sql, dbt/tests/warn_mass_change_on_one_column.sql, dbt/dbt_project.yml, tests/test_dbt_format_noise.py, README.md, docs/research/framework-findings.md). The pytest uses its own warning fixture and must not depend on warn_mass_change_on_one_column or on st-2b96 having landed. No network, no export, no upload.

## Questions
