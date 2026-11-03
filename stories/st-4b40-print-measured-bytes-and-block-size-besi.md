---
id: st-4b40
title: Print measured bytes and block size beside the estimate in s2 runs
type: feature
epic: st-674b
priority: P2
complexity: hard
depends_on: [st-f477, st-f6c1]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/s2_trend.py, tests/test_budget.py, tests/test_cli.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: the 20-project stratified pilot runs first on luminosity and prints measured bytes beside the estimate; Jarrod approves that printout before the full run (`s2 run --full --yes`). The DEA COG block size is also confirmed on the first item before the full run.

Change: during `s2 run` (pilot and full), measure bytes actually read over the network and print, per project and in total, estimated bytes, measured bytes and their ratio; also print the block size read from the first item's COG header next to the configured `--block-size`. The env has GDAL 3.13 Python bindings, whose network statistics (`CPL_VSIL_NETWORK_STATS_ENABLED=YES`, `gdal.NetworkStatsReset`, `gdal.NetworkStatsGetAsSerializedJSON`) are the first candidate; psutil is also present. Confirm the counter sees the reads odc-stac makes through rasterio. Do not install anything.

Tests are offline: inject the counter and the block-size reader.

## Acceptance Criteria

- [ ] With an injected counter reporting fixed byte totals, `s2 run --sample` output shows estimated, measured and ratio per project and a total line (pytest).
- [ ] With an injected block-size reader returning 1024 while `--block-size 512` is configured, the output flags the mismatch on one line (pytest).
- [ ] The measured-bytes report is also written as CSV under `<data root>/reports/` with one row per project (pytest).
- [ ] The story notes state which counter was chosen and how it was confirmed to see rasterio reads (a short manual check against one public COG, recorded with the bytes seen).

## Implementation Notes

- 2026-11-03T09:03:35.737Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): write the code and offline tests only; the luminosity pilot is Jarrod's and is not run here, and neither is the manual check against a public COG (acceptance 4 records the chosen counter and leaves the public-COG bytes for the pilot). Offline only: fixtures and fakes, no real download, no external network request, no STAC or DEA call, no --yes run outside tests, no installs. A loopback-only (127.0.0.1) check against a locally written COG is allowed if it helps confirm the counter sees rasterio reads, with proxy environment variables cleared for that check. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.
- 2026-11-03T09:53:19.667Z: Acceptance 4 (2026-11-03, cloud batch 2). Counter chosen: GDAL network statistics (CPL_VSIL_NETWORK_STATS_ENABLED, VSINetworkStatsReset, VSINetworkStatsGetAsSerializedJSON) read through ctypes from the libgdal rasterio loads, as s2_trend.gdal_network_counter. The osgeo bindings are not installed in the cloud env or CI (environment.yml has only libgdal-core), and psutil was rejected because its counters are system or process wide and include STAC JSON and TLS. Confirmation, loopback only (127.0.0.1, proxy variables cleared, COGs written locally, Range-capable server): GDAL bytes equalled the server's body bytes for a rasterio header open (16,384 B), one 512 px window (540,672 B), an odc-stac 4-block load serial and with 4 threads (2,097,192 B), and pooled_project_year through geoframe.dea.load_ard on 3 DEA-shaped items (425,984 B; header probe 16,384 B plus load 409,600 B). Tests test_gdal_network_counter_sees_load_ard_reads_over_loopback and test_run_measures_the_bytes_the_server_sent keep the check. Not done here under the run rules: the manual check against one public DEA COG. For Jarrod's luminosity pilot: record the printed block-size line and one project's estimated, measured and ratio here.

## Implementation Plan

# st-4b40 plan: print measured bytes and block size beside the estimate in s2 runs

## Checked in the worktree (/home/user/accu-tracker/.worktrees/st-4b40, branch story/st-4b40)

- Both prerequisites have merged.
  - **st-f6c1:** `budget.py` has `DEFAULT_BLOCK_PX = 512`, `unit_blocks`, `project_blocks(units, block_px)`, `estimate_bytes(pixels, *, years, observations)`, `format_bytes`, `Estimate.summary()` and `estimate(units, ...)`.
  - **st-f477 and st-d81b:** `s2_trend.run(paths, projects, years, *, search, load, buffer_m, retry_failed)` builds units with `project_load_units` and runs `pooled_project_year` per pending year. It rewrites `curated/vegetation_trend.parquet` after each project and prints `failed project-years: ...`.
  - **cli:** `cli._s2` prints `estimate.summary()`, then gates on `--yes` and the cap, then calls `s2_trend.run(paths, projects, args.years)`, adding `retry_failed=True` only with `--retry-failed`. `--block-size` and `--observations` already exist on `s2 run`.
- `Paths` (src/accu_tracker/config.py) has no `reports` property; `export_dir` is `root/reports/export`.
- **The story's premise is wrong for this environment and CI.** The story says the env has the GDAL Python bindings. This env does not: `from osgeo import gdal` fails, and only `libgdal-core` 3.13.3 is installed.
  - CI builds from `environment.yml`, which does not list `gdal`.
  - Only `environment.lock.yml` (luminosity) lists `gdal=3.13.3`.
  - rasterio 1.5.2 links `$PREFIX/lib/libgdal.so.39`, which exports `CPLSetConfigOption`, `VSINetworkStatsReset`, `VSINetworkStatsGetAsSerializedJSON` and `VSIFree`. These are the C functions that `gdal.NetworkStats*` wrap.
  - psutil 7.2.2 is present.
- **Counter chosen:** GDAL network statistics read through ctypes from the libgdal that rasterio has loaded (found via `/proc/self/maps`). This is the same library instance odc-stac reads through, and it works without the osgeo bindings.
  - psutil is rejected: its counters are system-wide or process-wide and include STAC JSON, TLS and other traffic.
- **Planner loopback check (2026-11-03, 127.0.0.1 only, proxy variables cleared, COGs written locally and served by a Range-capable http.server).** The GDAL bytes equalled the server's body bytes in every case:

  | Read | Bytes |
  | --- | --- |
  | rasterio header open | 16,384 (`block_shapes` [(512, 512)]) |
  | One 512 px window | 540,672 |
  | `odc.stac.load` of 4 blocks, serial and `pool=4` threads | 2,097,192 |
  | Real `s2_trend.pooled_project_year` through `geoframe.dea.load_ard` on 3 DEA-shaped items | 425,984 |
  | Same, with a `read_cog_block_size`-style probe of the first item's red band first | 16,384 + 409,600 = 425,984 |

  - The probe's header bytes are bytes the load would read anyway, because the load reuses GDAL's cache. So the probe is simply counted toward the first project, with no subtraction.
  - The JSON shape is `{"methods": {"GET": {"count", "downloaded_bytes"}}, "handlers": {...}}`. Sum `downloaded_bytes` over the top-level `methods` only.
  - odc-stac loads float32 unless the assets carry `raster:bands` `data_type` and `nodata`. Without them `load_ard` raises "not an integer DN band".
- **Baseline gate:** pytest gives 626 passed and 23 skipped (about 5 min).

## Design

1. **budget.py (pure functions, no I/O apart from the CSV writer)**
   - `project_bytes(units, *, block_px, years, observations)` returns `{project_id: bytes}` using the same formula as `estimate`.
   - `MeasuredBytes(project_id, years, estimated_bytes, measured_bytes)` has a `.ratio` (measured/estimated, None when the estimate is 0) and a `.line()`.
   - `measured_total_line(rows)`.
   - `MEASURED_COLUMNS` and `write_measured_csv(rows, path)`.
   - `block_size_line(configured_px, read, reason=None)` returns one line with `match`, `MISMATCH: rerun s2 estimate with --block-size N`, or `not read (reason)`.
2. **s2_trend.py**
   - `ByteCounter = Callable[[], int]`, which returns cumulative bytes downloaded.
   - `BlockSizeReader = Callable[[pystac.Item], tuple[int, int]]`, which returns `(rows, cols)`.
   - `network_bytes(json)`.
   - `gdal_network_counter()`: enables the statistics, resets them, and returns a counter. Each read folds the statistics into a running total and resets GDAL, so GDAL's per-file map holds at most one project's files on a 191-project run.
   - `read_cog_block_size(item, band=BANDS[0])`: rasterio `block_shapes[0]` under `AWS_NO_SIGN_REQUEST=YES` and `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`.
   - `Metering(counter, block_size, report, block_px, observations)`.
   - `run(..., metering=None)`:
     - It wraps `search` so the first non-empty search triggers one block-size read. Reader errors are caught and printed, and never fail a unit.
     - It reads the counter around each project that has pending years and prints `<id>: N years, estimated X, measured Y, ratio R` per project. The estimate covers the pending years only, so a resumed project is compared like for like.
     - It rewrites the CSV after each project.
     - At the end it prints the total line and the report path. If nothing was read, it prints a `not read (no search returned items)` block-size line.
3. **cli.py and config.py**
   - Add `Paths.reports`.
   - `_s2` builds `Metering(counter=s2_trend.gdal_network_counter(), block_size=s2_trend.read_cog_block_size, report=paths.reports / f"s2_bytes_{UTC:%Y%m%dT%H%M%SZ}.csv", block_px=args.block_size, observations=args.observations)` only after the `--yes` and cap checks, and passes `metering=` to `run`.
   - Tests inject fakes by monkeypatching `s2_trend.gdal_network_counter`, `s2_trend.read_cog_block_size`, `s2_trend.load_subset` and `s2_trend.run` (as `functools.partial(real_run, search=..., load=...)`).

## Steps

### Batch 1 (parallel, disjoint files)

**T1, budget report helpers** (`src/accu_tracker/budget.py`, `tests/test_budget.py`). Tests first:

| Test | What it proves |
| --- | --- |
| `test_project_bytes_follows_the_block_formula` | Per-project bytes equal blocks x px² x years x obs x 5, and their sum equals `estimate(...).total_bytes` |
| `test_measured_bytes_ratio_and_line` | Ratio, the line format, and `n/a` when the estimate is 0 |
| `test_measured_total_line_sums_the_projects` | The total line sums the projects |
| `test_block_size_line_flags_a_mismatch_on_one_line` | 512 vs (1024, 1024) gives one line with MISMATCH and `--block-size 1024`; a match says `match`; None says `not read (reason)` |
| `test_write_measured_csv_writes_one_row_per_project` | The CSV has a header, one row per project, a blank ratio for None, and its parent directory is created |

**T2, counter and block-size reader** (`src/accu_tracker/s2_trend.py`, `tests/test_s2_trend.py`). Tests first:

| Test | What it proves |
| --- | --- |
| `test_network_bytes_sums_downloaded_bytes_over_methods` | Handlers are not double counted; empty JSON gives 0 |
| `test_read_cog_block_size_reads_the_band_header` | A local 600x300 COG with BLOCKSIZE 256 gives (256, 256); a missing band raises KeyError |
| `test_gdal_network_counter_sees_load_ard_reads_over_loopback` | Uses a `loopback` fixture. After creation the counter reads 0. A real `read_cog_block_size` over HTTP gives (256, 256). The real `pooled_project_year` with the default `dea.load_ard` gives an ok row (NDVI 0.6). The counter delta equals the server's body bytes, which are above 0 |

### Batch 2 (after T1 and T2)

**T3, run and CLI wiring, docs** (`src/accu_tracker/s2_trend.py`, `src/accu_tracker/cli.py`, `src/accu_tracker/config.py`, `tests/test_s2_trend.py`, `tests/test_cli.py`, `README.md`, `docs/research/framework-findings.md`, plus a story note).

Run-level tests with fakes:

| Test | What it proves |
| --- | --- |
| Per-project lines and total | Exact estimated, measured and ratio values |
| Block size read once from the first item | The reader is called once even with many searches |
| A reader error does not fail the run | Rows stay ok and the line says `not read (RuntimeError: ...)` |
| No items | The `not read` line is printed |
| A resumed project | It is estimated for its pending years only, and a finished project has no row |
| No metering | Output is unchanged |
| `test_run_measures_the_bytes_the_server_sent` (loopback, end to end) | CSV `measured_bytes` equals the server's bytes, and the block line says 256x256 match |

CLI acceptance tests:

| Test | Acceptance criterion |
| --- | --- |
| `test_cli_s2_run_sample_prints_estimated_measured_and_ratio` | AC1 |
| `test_cli_s2_run_flags_a_block_size_mismatch_on_one_line` | AC2 |
| `test_cli_s2_run_writes_the_byte_report_csv` | AC3 |

Other CLI tests:
- `--block-size` and `--observations` reach `Metering`, and the report path is `reports/s2_bytes_<UTC>.csv`.
- `s2 estimate` and an `s2 run` without `--yes` never create the counter.

Update the existing fakes for the new `metering` keyword:
- In `tests/test_cli.py`, three `fake_run` functions get `**kwargs`.
- In `tests/test_s2_trend.py`, two retry-failed CLI tests now assert on keys instead of whole-dict equality.

Docs and notes:
- README `s2 run` line.
- framework-findings `st-4b40` row (the AGENTS rule).
- `story note st-4b40` covers AC4: the counter chosen, the loopback evidence, and the public-COG check left for Jarrod's luminosity pilot.

### Gate

Run each step separately, one command per line, from the worktree:

```
conda run -n accu-tracker ruff check src tests notebooks
conda run -n accu-tracker ruff format --check src tests notebooks
conda run -n accu-tracker mypy src
conda run -n accu-tracker pytest -q
```

Expect about 645 passed and 23 skipped.

## Rules for every task

- Offline only: fixtures and fakes. The only network allowed is a loopback 127.0.0.1 server inside tests, with proxy variables cleared through monkeypatch.
- No STAC, DEA or other external request, no `--yes` run outside tests, no installs, and no edits to `environment.yml`.
- Do not claim or edit st-b09e or st-236f.
- Commit subjects start with `st-4b40:` and never with `story `.

## Open points for Jarrod (they do not block the work)

- The public-DEA-COG byte check and the real DEA block size are left for the luminosity pilot. Record the pilot's block-size line and one project's measured and estimated bytes in the story notes.
- Optionally add `gdal` to `environment.yml` if the osgeo bindings are wanted for other work. The counter does not need them.
