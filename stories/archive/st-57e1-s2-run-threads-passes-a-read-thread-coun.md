---
id: st-57e1
title: s2 run --threads passes a read thread count to load_ard
type: feature
priority: P1
depends_on: []
touches: [README.md, dbt/macros/history_keys.sql, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, stories/st-0ffb-name-key-treats-names-differing-only-in.md, stories/st-57e1-s2-run-threads-passes-a-read-thread-coun.md, stories/st-674b-milestone-2-per-parcel-sentinel-2-and-ce.md, stories/st-82cd-milestone-1-monthly-ingest-and-backfill.md, stories/st-ff39-load-sentinel-2-units-in-dask-chunks-so.md, tests/test_cli.py, tests/test_dbt_format_noise.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-06
updated: 2026-11-06
---
## Description

The M2 full run on luminosity (started 2026-11-06 10:44 AEDT, 190 projects) pulls 1.2 to 1.7 MB/s at about 12% of one CPU, while Jarrod says the link gives about 40 MB/s. The run waits on network round trips: s2_trend calls geoframe.dea.load_ard with no chunks, and odc-stac 0.5.3 reads one band and time slice after another when odc.stac.load gets no pool (odc/loader/_utils.py pmap falls back to map). At this rate the run takes 39 to 47 hours.

geoframe commit 75070d3 on branch feature/load-ard-pool of geospatial-framework (not yet on main) adds `pool: int | None = None` to load_ard, passed to odc.stac.load, refused below 1 and together with chunks.

This story adds `accu-tracker s2 run --threads N` so the run can pass a thread count through. The default stays 1, which calls the load function exactly as today. Tests use fake load functions, so they do not need the framework branch; the run itself does, so a run with --threads above 1 must refuse to start when the installed load_ard has no pool parameter. Threads fill the same output array inside one load call, so memory stays near the current 2 GB peak, and GDAL's network statistics are process-wide, so the measured-bytes counter still counts every read when read between loads.

Out of scope: dask chunks for ERF103442 (st-ff39), parallel project-years, and any change to s2 estimate.

## Acceptance Criteria

- [ ] `accu-tracker s2 run` accepts `--threads N` with N a positive integer and default 1; `--threads 0` is an argparse error; `s2 estimate` has no --threads option
- [ ] with the default of 1 thread every load call has no pool keyword, shown by a test whose fake load function rejects a pool keyword
- [ ] with --threads 4 every load call gets pool=4, shown by a test with a recording fake load function
- [ ] with --threads above 1 and a load function that has no pool parameter, s2 run exits 2 before any search or download and its message names geoframe load_ard and the pool parameter
- [ ] README's s2 run lines and the --threads help say the option sets the read threads per load and leaves the cap, the bytes report and the results unchanged
- [ ] docs/research/framework-findings.md gets a row for this touchpoint: odc-stac reads serially without pool, geoframe load_ard gained pool on feature/load-ard-pool (75070d3), measured rate before the change
- [ ] ruff check, ruff format --check, mypy src and pytest -q pass

## Implementation Plan

# st-57e1: `accu-tracker s2 run --threads N`

Verified in the worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-57e1` (HEAD d537b2b):

- `src/accu_tracker/s2_trend.py`: `LoadFn = Callable[..., xr.Dataset]` (line 86). `_load_unit` (line 478) calls `load(items, list(BANDS), crs=..., resolution=..., bbox=bbox)`. `pooled_project_year` (line 524) calls `_load_unit`. `run` (line 801) calls `pooled_project_year(project, y, units=units, search=pooled_search, load=load)`. Both default `load` to `dea.load_ard`, bound at def time. `project_year` (stage-1 reference path) is out of scope and is left unchanged.
- `src/accu_tracker/cli.py`: `_positive_int` exists (line 33) and `--block-size` already uses it. The `s2` parser loops over `("estimate", "run")`, with run-only options under `if command == "run":` (`--yes`, `--retry-failed`). `_s2` returns 2 for missing `--yes` and for an estimate over the cap, then builds `Metering` and calls `s2_trend.run(paths, projects, args.years, ...)`.
- The installed `geoframe.dea.load_ard` has NO `pool` parameter. Its signature is `(items, bands, *, crs, resolution, bbox, keep, resampling, groupby, chunks, unsigned)`. So the refusal path is live today, and tests must not depend on the installed signature: they monkeypatch `s2_trend.dea.load_ard` or pass fake loads.
- `docs/research/framework-findings.md`: the M2 pilot rows end at line 108 (the `expect_epsg` row), just before `## Real-data run`. A "no pool" row from the pilot already exists (`load_ard passes no pool`); the new row is a follow-up, not a duplicate.
- `README.md` lines 82-85 hold the `s2 estimate` and `s2 run` example lines.
- Existing tests in `tests/test_cli.py` use a `warehouse` fixture and a monkeypatched `s2_trend.run` taking `**kwargs`. `tests/test_s2_trend.py` uses fake search and load functions (`_project`, `_item`, `_dataset` helpers).

## Design

- `s2_trend.require_pool(load)` raises `PoolUnsupported(ValueError)` unless `inspect.signature(load)` has a `pool` parameter or a `**kwargs` parameter. The message names `geoframe load_ard`, the `pool` parameter and branch `feature/load-ard-pool` (75070d3).
- `_load_unit`, `pooled_project_year` and `run` gain `threads: int = 1`. When `threads > 1` the load call gets `pool=threads`. When `threads == 1` the call is identical to today, with no `pool` key. `threads < 1` raises `ValueError`.
- `run` changes `load` to `LoadFn | None = None`, resolved with `load if load is not None else dea.load_ard` at call time (this makes the default monkeypatchable). When `threads > 1` it calls `require_pool(load_fn)` first, before any search.
- The CLI adds `--threads` (`type=_positive_int`, default 1, `metavar="N"`) under `if command == "run":` only. In `_s2`, after the `--yes` and cap checks and before `Metering` is built, `if args.threads > 1:` call `s2_trend.require_pool(s2_trend.dea.load_ard)`. On `PoolUnsupported`, print the message to stderr and return 2. This happens before any search or download. It then passes `threads=args.threads` to both `s2_trend.run` calls.
- Memory and the metering counter need no change: threads fill the same output array inside one load call, and the GDAL counter is process-wide and read between loads.

## Steps

1. Tests first in `tests/test_s2_trend.py`.
   - `test_default_threads_calls_load_without_pool`: a fake load with signature `(items, bands, *, crs, resolution, bbox)` that raises `TypeError` on a pool keyword. `pooled_project_year` and `run` with the default succeed. Proves AC2.
   - `test_threads_4_passes_pool_to_every_load`: a recording fake load (`**kwargs`) over a 2-unit project through `run(..., threads=4)`. Every recorded call has `kwargs["pool"] == 4` and the number of calls equals the number of units times years. Proves AC3.
   - `test_threads_above_1_without_pool_parameter_raises_before_search`: a search that raises `AssertionError` if called, and a load without a pool parameter. `run(..., threads=2)` raises `PoolUnsupported` whose message contains `load_ard` and `pool`. Also assert `require_pool` accepts a `**kwargs` load and rejects an explicit-args one. Proves AC4 at the library level.
   - `threads=0` raises `ValueError`.
2. Implement in `src/accu_tracker/s2_trend.py`: `import inspect`, `PoolUnsupported`, `require_pool`, the `threads` plumbing, and the `run` docstring paragraph. The paragraph says `threads` sets the read threads per load, leaves the cap, the bytes report and the results unchanged, and that the default 1 calls load without `pool`.
3. Tests first in `tests/test_cli.py`.
   - `test_s2_run_help_lists_threads_and_estimate_does_not`: `main(["s2","run","--help"])` output contains `--threads`, and `s2 estimate --help` does not (AC1).
   - `test_s2_rejects_a_zero_threads`: `s2 run --yes --threads 0` raises `SystemExit` with code 2. A non-integer also exits 2 (AC1).
   - `test_s2_run_passes_threads_to_the_runner`: monkeypatch `s2_trend.dea.load_ard` to a function that accepts `pool`, and monkeypatch `s2_trend.run` to record kwargs. `--threads 4` gives `threads == 4`, and the default gives `threads == 1`.
   - `test_s2_run_threads_refuses_when_load_ard_has_no_pool`: monkeypatch `s2_trend.dea.load_ard` to a function without `pool`, and `s2_trend.run` to a function that raises `AssertionError`. `--threads 4 --yes --only EOP100754` returns 2 and stderr contains `load_ard` and `pool` (AC4). The default of 1 with the same patched load_ard still reaches the runner.
   - Help text test (whitespace-stripped, as the existing cap-limit test does): `s2 run --help` contains `readthreadsperload`, and states that the cap, the bytes report and the results are unchanged (AC5).
4. Implement in `src/accu_tracker/cli.py` as in Design. The help text is: "read threads per load (default 1). Passed to geoframe load_ard as pool, so a value above 1 needs a load_ard that has the pool parameter and s2 run refuses to start (exit 2) without it. Sets the read threads per load only; the cap, the bytes report and the results are unchanged". Update the module docstring's exit-code line if it needs a mention.
5. Docs.
   - `README.md`: add after line 85 a line `accu-tracker s2 run --yes --threads 4      # sets the read threads per load (geoframe load_ard pool); leaves the cap, the bytes report and the results unchanged; refuses to start (exit 2) if load_ard has no pool parameter`, and keep the existing lines accurate.
   - `docs/research/framework-findings.md`: insert a row after line 108, before `## Real-data run`, with 7 columns: Step `M2 full run`; Framework says "odc-stac 0.5.3 `load` reads serially without a pool; `geoframe.dea.load_ard` passes none"; What happened (full run on luminosity from 2026-11-06 10:44 AEDT, 190 projects: 1.2 to 1.7 MB/s at about 12% of one CPU against a link of about 40 MB/s per Jarrod, projected 39 to 47 hours; pilot measured 1.97 MB/s; `odc/loader/_utils.py` `pmap` falls back to `map`; geoframe commit 75070d3 on branch `feature/load-ard-pool` adds `pool`, refused below 1 and with `chunks`; accu-tracker adds `s2 run --threads N`, default 1, refusing to start when `load_ard` has no `pool`; effect of N untested); severity friction; classification missing helper; proposed change "merge feature/load-ard-pool and have the skill's example show pool"; Where `src/geoframe/dea.py`, `src/accu_tracker/s2_trend.py`, `src/accu_tracker/cli.py`.
6. Gate, from the worktree with the `accu-tracker` conda env, one per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (AC7). Use `ruff format` on new code if needed. No installs and no network.
