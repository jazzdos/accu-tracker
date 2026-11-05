---
id: st-9358
title: Stop s2 run when measured downloads reach --cap-gb
type: bug
priority: P1
complexity: hard
depends_on: [st-7b5a]
discovered_from: st-674b
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, system/README.md, tests/test_cli.py, tests/test_s2_trend.py, tests/test_system_readme.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

The --cap-gb option only compares the estimate with the cap before the run starts (_s2 in src/accu_tracker/cli.py, the estimate.over_cap branch). Once running nothing limits bytes, so an estimate that is wrong by a factor (the block size was unconfirmed for this reason) downloads past the cap. The pilot on 2026-11-05 needed a stand-in watcher that counts all traffic on the host, including unrelated qBittorrent and Jellyfin traffic, so it trips early and cannot be trusted for a run of 500 GB or more. s2 run already measures the right thing: Metering.counter is gdal_network_counter, cumulative GDAL network bytes, which its docstring says to read between loads and not during one. Design: pass the cap into run() and read the counter after each project-year in the list comprehension over pending years in run(). When measured bytes since the run started reach the cap, finish no further project-years, persist the rows for the years already finished in the current project so those bytes are not paid for twice, record that project in the byte report with the years it finished, close the report, and exit non-zero with a code distinct from the existing refusal code 2 (use 3). Convert the cap with the same cap_gb * 1024**3 that budget.estimate uses, so the two checks agree. Stated limits, to be documented: the cap applies per invocation and a rerun starts a fresh count; it counts GDAL raster bytes only and not STAC searches; a project-year in flight finishes, so a run can overshoot by up to one project-year. A run with no metering has no cap, as library callers and most tests do today. Out of scope: whole-host traffic counting, chunked loading, and removing the pilot scripts under logs/m2-pilot on luminosity. The pilot on luminosity uses the old code and must not be pulled onto this until it ends. Depends on the atomic write story because both change the same part of run().

## Acceptance Criteria

- [ ] A pytest with a fake byte counter shows run stops before the next project-year once measured bytes reach the cap
- [ ] After that stop the results file holds the project-years already finished including those of the partly finished project
- [ ] A rerun after the stop loads only project-years not yet finished and never reloads a finished one
- [ ] A CLI pytest shows s2 run exits 3 on reaching the cap and prints the measured bytes and the cap and the count of project-years not started
- [ ] The measured-bytes CSV and the total line are still written after a cap stop
- [ ] A pytest shows a run that stays under the cap keeps exit 0 and writes the same rows as before
- [ ] A pytest shows --retry-failed obeys the cap
- [ ] The --cap-gb help text and system/README.md state the cap is per invocation and counts GDAL raster bytes and may overshoot by one project-year

## Implementation Plan

# st-9358: stop `s2 run` when measured downloads reach `--cap-gb`

## Facts checked in the worktree

- st-7b5a has merged. `run()` in `src/accu_tracker/s2_trend.py` writes through `_write_results` (temp sibling plus `os.replace`). All file pointers in the story are correct.
- `tests/test_cli.py` and `tests/test_s2_trend.py` fake `s2_trend.run` with functions returning an int, and `test_cli_without_retry_failed_passes_no_retry_keyword` asserts the only run keyword is `metering`. So the return type stays `int` and the cap travels inside `Metering`.
- The design below was prototyped in a scratch copy, then deleted. On that copy `ruff check`, `ruff format --check` and `mypy src` passed. `pytest -q` passed apart from the tests that need `site/` and `infra/`, which the copy left out; those tests touch nothing this story changes.
- Seven deliberate mutations were each caught by at least one test: replacing all pending years, no per-run baseline, `>` instead of `>=`, a report with all pending years, no later-project count, a write with no rows, and stale rows counted as done.

## Design decisions

1. `Metering` gains `cap_bytes: int | None = None` as its last field. `None` means no cap, so library callers and existing tests are unaffected.
2. The CLI passes `estimate.cap_bytes`, so both checks use the one `int(cap_gb * 1024**3)` in `budget.estimate`.
3. `run()` signals a stop by raising `s2_trend.CapReached(measured_bytes, cap_bytes, not_started, written)` after the rows are on disk and the report is closed. `_s2` catches it and returns 3. It is a plain `Exception`, so the handler in `main` (`ValueError` and others, exit 1) does not catch it.
4. The counter is read before each project-year, not after. This is the moment the story describes (after the previous one finishes), and it also covers the case below.
5. A cap first reached by the last pending project-year stops nothing, so that run exits 0. The story does not address this case directly. Non-zero then always means work was left, and a test records the choice.
6. Measured bytes count from a baseline read when `_ByteReport` is built, so a rerun starts a fresh count even on a cumulative counter.
7. `replaced` in `run()` must filter on finished years, not all `pending` years. With `pending`, a cap stop under `--retry-failed` would delete the failed rows of unfinished years, and they could never be retried.
8. A project with no finished years gets no write and no report row, so its stale-extent rows stay in the file.
9. `_pending_years` is extracted so the `not_started` count for later projects follows the same rules as the loop. It does not mutate `table`.

## Steps

### Batch 1

1. **cap-run** changes `src/accu_tracker/s2_trend.py` and `tests/test_s2_trend.py`. It adds `cap_bytes`, `CapReached`, `_ByteReport.measured`, `_pending_years`, the per-year check and the docstrings.

What each new test proves:

| Test | Proves |
| --- | --- |
| `test_run_stops_before_the_next_project_year_when_the_cap_is_reached` | Exactly at the cap, the next year does not load; exception fields are right (AC1) |
| `test_one_byte_under_the_cap_starts_the_next_project_year` | Boundary, and overshoot by one project-year |
| `test_a_project_year_in_flight_finishes_all_its_units` | All units of a started year load, even if the cap is reached mid-year |
| `test_a_cap_stop_keeps_the_years_of_the_partly_finished_project` | The results file holds the finished years (AC2) |
| `test_a_rerun_after_a_cap_stop_loads_only_what_is_not_finished` | Only unfinished years load; finished rows keep their `run_at` (AC3) |
| `test_a_rerun_starts_a_fresh_count` | Per-run baseline on a cumulative counter |
| `test_a_cap_stop_writes_the_report_with_the_years_finished` | CSV, total line and failure summary after a stop, with years finished and a matching estimate (AC5) |
| `test_a_cap_reached_at_a_project_boundary_leaves_the_next_project_alone` | No report row and no lost stale rows for an unstarted project |
| `test_a_cap_reached_by_the_last_project_year_is_not_a_stop` | Decision 5 |
| `test_a_run_under_the_cap_writes_the_same_rows_as_an_uncapped_run` | Same rows and count apart from `run_at` (AC6) |
| `test_a_metering_without_a_cap_never_stops` | `cap_bytes=None` means no cap |
| `test_retry_failed_obeys_the_cap_and_keeps_the_unfinished_failed_rows` | Retry stops at the cap, unfinished failed rows survive, a second retry finishes them (AC7) |
| `test_not_started_leaves_out_a_project_a_retry_would_skip` | The count follows the retry extent rule |

### Batch 2 (disjoint files, can run in parallel)

2. **cap-cli** changes `src/accu_tracker/cli.py`, `tests/test_s2_trend.py` and `tests/test_cli.py`. It passes the cap, returns exit 3, prints the stop line and adds the `--cap-gb` help.

| Test | Proves |
| --- | --- |
| `test_cli_s2_run_exits_3_at_the_cap_and_prints_the_measured_bytes_and_the_cap` | Exit 3, the printed values, CSV, total line, rows (AC4, AC5) |
| `test_cli_s2_run_under_the_cap_exits_0` | Exit 0 and the expected rows (AC6) |
| `test_cli_s2_run_exits_3_on_either_runner_call` | Both the normal and `--retry-failed` branches are inside the `try` (AC7) |
| `test_cli_s2_run_passes_the_cap_the_estimate_used` | The cap equals `budget.estimate(...).cap_bytes` |
| `test_s2_help_states_the_limits_of_the_cap` | Help text for both commands (AC8) |

3. **cap-docs** changes `system/README.md`, `README.md`, `src/accu_tracker/budget.py` (docstring only), `tests/test_system_readme.py` and `docs/research/framework-findings.md`. `test_readme_states_the_limits_of_the_s2_cap` proves the README half of AC8.

The findings row records the framework touchpoint: `geoframe.dea.load_ard` has no byte budget hook, which is why the check can only run between loads.

## Verification

Run from `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-9358`, in environment `accu-tracker`:

- `ruff check src tests notebooks`
- `ruff format --check src tests notebooks`
- `mypy src`
- `pytest -q`

## Out of scope and notes

- Whole-host traffic counting, chunked loading, and the pilot scripts under `logs/m2-pilot` on luminosity are out of scope.
- No step touches luminosity. The running pilot uses the old code and must not be pulled onto this change until it ends.
- Implementers leave all changes uncommitted; the worker commits them.

## Implementation Notes

- 2026-11-05T14:51:26.956Z: Choices the story left open. A cap first reached by the last pending project-year stops nothing and exits 0, so a non-zero exit always means work was left (test_a_cap_reached_by_the_last_project_year_is_not_a_stop, stated in system/README.md). The counter is read before each project-year, which is the same moment as after the previous one and also covers a project with no finished year: that project gets no write and no report row, so its stale-extent rows stay. A partly finished project with stale-extent rows loses those rows for its unfinished years when the finished years are written, and a rerun recomputes them. The cap travels in Metering.cap_bytes and the CLI passes estimate.cap_bytes, so both checks use one conversion.

## Questions
