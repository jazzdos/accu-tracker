---
id: st-7b5a
title: Write vegetation_trend.parquet through a temp file and rename
type: bug
priority: P1
depends_on: []
discovered_from: st-674b
touches: [src/accu_tracker/s2_trend.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

run() in src/accu_tracker/s2_trend.py rewrites the whole results file in place after every project: table.to_parquet(out, index=False). A process killed during that write (the memory limit on the Sentinel-2 command or the 100 GB watcher stopping the scope) can leave a truncated curated/vegetation_trend.parquet. The next s2 run calls pd.read_parquet(out) on startup and accu-tracker load reads the same file through load_vegetation_trend, so a truncated file loses every finished project in that file and the bytes already paid for. The window grows with the file on a full run of 191 projects. Found by reading the code on 2026-11-05 and not reproduced. Fix: write to a fixed sibling path in the same directory (so the rename stays on one filesystem), then os.replace onto the target. A fixed name means a temp left by a SIGKILL is overwritten by the next write and never accumulates. Nothing reads curated/ by glob: load uses paths.vegetation_trend. Out of scope: the measured-bytes CSV written by budget.write_measured_csv (a torn report loses no results) and any change to what s2 run computes. The pilot running on luminosity uses the old code and must not be pulled onto this until it ends.

## Acceptance Criteria

- [ ] A pytest where the parquet write fails after writing partial bytes leaves the previous results file byte-identical and readable
- [ ] A pytest shows a run resumes from that preserved file and loads only the pending project-years
- [ ] A pytest shows a stale temp file left by an earlier killed run neither breaks the next run nor is read as results
- [ ] No temp file remains after a successful run or after a write that raised
- [ ] The temp path sits in the same directory as curated/vegetation_trend.parquet and the swap uses os.replace

## Implementation Plan

Verified in the worktree: the only results-file write is `table.to_parquet(out, index=False)` at the end of the per-project loop in `run()` (src/accu_tracker/s2_trend.py ~line 816). `out = paths.vegetation_trend` = `curated/vegetation_trend.parquet` (src/accu_tracker/config.py line 91). Startup reads it with `pd.read_parquet(out)`. No prerequisite changed; story is implementable as written. No framework touchpoint, so docs/research/framework-findings.md is not touched. The budget CSV and the compute path are out of scope.

1. Tests first, in tests/test_s2_trend.py (append after the run/resume tests, reusing `_results_paths`, `Fakes`, `_project_3577`, `TWO_UNITS`). Add `import os` only if needed. Use monkeypatch on `pd.DataFrame.to_parquet` to simulate a torn write: the fake writes `b"PAR1-truncated"` to the target path, then raises `OSError("disk full")`.
   a. `test_a_failed_parquet_write_leaves_the_previous_results_file_intact`: run one project for 2020 (file exists), record `paths.vegetation_trend.read_bytes()`, patch to_parquet to the torn-write fake, run a second project and assert `pytest.raises(OSError)`. Assert the results file bytes are identical to the recorded bytes and `pd.read_parquet` still works.
   b. `test_no_temp_file_remains_after_success_or_a_failed_write`: after a successful run, `list(paths.curated.iterdir())` holds only `vegetation_trend.parquet` (the measured CSV is not requested, so nothing else). After the torn-write failure in (a), the same listing holds only the results file. (Put these assertions in a separate test using the same setup or a helper.)
   c. `test_run_resumes_from_the_preserved_file_and_loads_only_pending_years`: projects p1, p2 with years [2020]. Make the patched to_parquet pass the first call through to the real implementation and tear the second call (write partial bytes, raise OSError). The first run raises after p1 is saved. Then un-patch (monkeypatch.undo or a context via `monkeypatch.context()`), rerun with `[p1, p2]` and a fresh `Fakes`; assert it returns 1 (only p2 pending), that the number of `fakes.loads` equals the number a clean single-project run of p2 makes (compute that baseline with a separate Fakes and tmp paths), and that the final table holds both projects once each.
   d. `test_a_stale_temp_file_from_a_killed_run_is_ignored_and_replaced`: create `paths.curated` via `_results_paths`, write garbage bytes to the temp path (`paths.vegetation_trend.with_name(paths.vegetation_trend.name + ".tmp")`, imported from the module constant or recomputed as in step 2), run one project, assert the run succeeds, the result has exactly the expected row (garbage not read as results), and the temp file no longer exists. Also run with a stale temp AND an existing results file to show startup reads the real file, not the temp.
   e. `test_the_temp_path_is_a_sibling_and_the_swap_is_os_replace`: call `s2_trend._temp_path(out)` and assert `.parent == out.parent` and name != out.name; monkeypatch `s2_trend.os.replace` with a recording wrapper that calls the real one and assert one call per project with args `(temp, out)` during a run.
   These must fail before step 2 (RED): a/b/c fail because the torn write lands on the real file; e fails because `_temp_path` and `s2_trend.os` do not exist.
2. Implement in src/accu_tracker/s2_trend.py. Add `import os` to the stdlib imports (alphabetical, before `random`). Add two small module-level helpers above `run()`:
   - `def _temp_path(out: Path) -> Path: return out.with_name(out.name + ".tmp")` (fixed name, same directory, so a temp left by SIGKILL is overwritten by the next write and never accumulates; nothing reads curated/ by glob).
   - `def _write_results(table: pd.DataFrame, out: Path) -> None`: `out.parent.mkdir(parents=True, exist_ok=True)`; `tmp = _temp_path(out)`; `try: table.to_parquet(tmp, index=False); os.replace(tmp, out) except BaseException: tmp.unlink(missing_ok=True); raise`. A docstring says why (a kill mid-write must not truncate the results file; a rename on one filesystem is atomic).
   Replace the two lines `out.parent.mkdir(...)` and `table.to_parquet(out, index=False)` in `run()` with `_write_results(table, out)`. Update the run() docstring sentence "The file is rewritten after each project so progress survives a dropped connection." to say it is rewritten through a temp sibling and an atomic rename, so a kill mid-write leaves the previous file whole.
3. Verify in conda env accu-tracker, one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Leave changes uncommitted.

## Implementation Notes

## Questions
