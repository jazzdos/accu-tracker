---
id: st-ff39
title: Load Sentinel-2 units in dask chunks so ERF103442 fits the memory limit
type: feature
priority: P3
depends_on: []
discovered_from: st-674b
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, stories/st-ff39-load-sentinel-2-units-in-dask-chunks-so.md, tests/test_budget.py, tests/test_cli.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-06
---
## Description

`s2_trend` calls `geoframe.dea.load_ard` without `chunks` (in `_load_unit` and `project_year`), and odc-stac 0.5.3 then loads each load unit's raw bands whole into memory. ERF103442 (1.58 million ha in 43 parts, about 311 by 340 km) has load units estimated from their bounding boxes at 16.2 GB, 10.6 GB and 4.9 GB of raw bands per year (the largest is 139.5 Mpx at 25 observations and 5 bytes per pixel-observation). That is above luminosity's 15 GB of RAM and the 4G MemoryMax the pilot and the full run use. Every other subset project's load units are under 1.1 GB. These sizes are arithmetic, not a measured load.

Jarrod decided on 2026-11-06 to leave ERF103442 out of the Milestone 2 full run and file this for later. Its download estimate alone is 358.6 GB: about 198 GB at the pilot's measured ratio of 0.551 and about 495 GB at the worst pilot project ratio of 1.379. Running ERF103442 after this lands is a separate download decision for Jarrod; this story downloads nothing.

The `geospatial:dea-load-and-mask` skill's step 9 says to keep loads chunked with dask, but its geoframe shortcut example also omits `chunks` (existing findings row on that skill).

## Acceptance Criteria

- [ ] `s2_trend` passes `chunks` to `load_ard` for every load unit, and a fixture test asserts it.
- [ ] A test shows a load unit larger than a set memory budget is computed in bounded pieces, so peak memory does not grow with the unit's full pixel count.
- [ ] NDVI results for the existing fixture projects are unchanged by the chunked path, within float tolerance.
- [ ] `s2 estimate` prints the largest load unit's expected peak memory, so a run can be checked against MemoryMax before any download.
- [ ] `docs/research/framework-findings.md` gets a row for the change, and no command in the story downloads data.

## Implementation Notes

- 2026-11-06T05:55:26.299Z: Scope widened 2026-11-06 (Jarrod approved): five more projects are left out of the Milestone 2 full run until this story lands, alongside ERF103442. They are the pending projects with a load unit of 2 Mpx or more: ERF204079 (largest unit 10.9 Mpx), EOP101137 (3 units, largest 4.35 Mpx), EOP101139 (3 units, largest 4.3 Mpx), EOP101138 (6 units, largest 2.5 Mpx) and ERF200644 (largest 2.3 Mpx). Evidence: the full run was OOM-killed at 2026-11-06 15:16:12 AEDT (exit 137, cgroup oom-kill, anon-rss 4.18 GB under MemoryMax=4G, MemorySwapMax=0) while loading EOP101137 at --threads 8; results for finished projects were intact (240 rows). Correction to the description's arithmetic: 5 B per pixel-observation counts raw bands only. Unchunked load_ard holds about 21 to 25 B per pixel per solar day (raw int16 bands and uint8 fmask, float32 after mask_and_scale, NDVI temporaries, nanmedian), plus about 1 GB base. EOP101137's 4.35 Mpx unit lies in a tile overlap with 19 to 37 solar days (35 to 81 STAC items) a year, so 3.4 to 4.0 GB plus base, over 4 GiB even at one thread. Finished units were at most 1.0 Mpx with 9 to 21 days. This is arithmetic from unit sizes and STAC counts, not a measured load. The next largest pending units (1.6, 1.5, 1.5, 1.3 Mpx) stay in the run. Running the six left-out projects after this lands is a separate download decision for Jarrod. The id list without them is full-ids-185.txt in the run's log folder on luminosity.
- 2026-11-06T12:36:33.441Z: Design decision, Jarrod 2026-11-06 (chosen over chunking every unit): chunk only load units over the memory budget. AC1 is amended to: s2_trend passes chunks to load_ard for every load unit whose estimated unchunked peak exceeds the memory budget, and loads units that fit unchunked as today (--threads as the odc-stac pool); fixture tests assert both paths. Chunked units use dask chunks as large as the budget allows and never under 512 px (the DEA COG block). Reason: odc-stac opens the COG for each chunk read, so tiles along chunk edges are downloaded more than once, about (1 + 512/edge)^2 times the bytes by arithmetic (2.25x at 1024 px, 4x at 512 px, 25x at 128 px; not measured), and chunking every unit would also replace the measured 8-thread pool path (about 5.3 MB/s on the M2 full run). s2 estimate prints the largest unit's expected peak memory and, for units that would be chunked, the chunk edge and the extra-read factor, each labelled as an estimate. The other ACs are unchanged.

## Implementation Plan

# st-ff39 plan: chunk only the load units that exceed the memory budget

Verified against the worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-ff39` (HEAD 8d9ecc5). The story's file pointers hold: `_load_unit` (s2_trend.py ~507) and `project_year` (~447) call `load` without `chunks`; `pooled_project_year`, `run`, `cli._s2` and `budget.py` are as described. geoframe main c4ea4d0 has `load_ard(chunks=, pool=)` (ValueError if both) and `dea.estimate_bytes` with `memory_bytes_per_pixel_observation`, `grid_pixels`, `grid_bytes`, `over_memory`. odc-stac 0.5.3, dask 2026.8.0 and xarray 2026.9.0 are in the `accu-tracker` env (`/opt/miniconda3/envs/accu-tracker/bin/python`). A scratch check showed that xarray `median("time", skipna=True)` on a dask array works once time is rechunked to one chunk. `budget.count_observations` already counts distinct solar days. Nothing in the story is unimplementable. No command in any task downloads data or installs a package.

## Design (binding, from Jarrod's 2026-11-06 amendment)

- A load unit is chunked only if its estimated unchunked peak exceeds the memory budget (default 4.0 GiB, luminosity's MemoryMax). Units that fit load exactly as today: no `chunks`, `pool=threads` when threads > 1. `require_pool`, `PoolUnsupported` and the existing --threads tests stay valid.
- Memory model (arithmetic, labelled "estimate" in every output; none of it is a measured load):
  - Unchunked peak = base (1 GiB) + `dea.estimate_bytes(...).grid_bytes`, which is grid pixels x observations x 23 B (geoframe's tracemalloc figure for two nbart bands).
  - Chunked peak = base + result term + workers x edge^2 x observations x 23 B. The result term is 5 B per unit pixel: float32 valid values plus the boolean parcel mask. Pooled values of the project's other units and the final float64 cast in `summarise` are not modelled, and the docstring says so.
  - Chunk edge = the largest multiple of `block_px` (default 512, the DEA COG block) that fits with `workers = threads`. If that edge is below `block_px`, workers drop one at a time. If one worker still gives an edge below `block_px`, the unit is refused. The edge is never below `block_px`.
  - Extra-read factor = (1 + block_px/edge)^2: 2.25x at 1024, 4x at 512, 25x at 128 (arithmetic, not measured).
- On the chunked path `--threads` becomes the dask worker count (synchronous scheduler at 1, `ThreadPoolExecutor(workers)` otherwise), because `load_ard` refuses `pool` together with `chunks`.
- Observations: `s2 run` uses the searched distinct solar days of each unit-year. `s2 estimate` has no network, so it uses `--observations` (25) and says so.
- Refusal: `s2 run` preflight in `cli._s2` refuses (exit 2, before any search or download) when any unit cannot fit one `block_px` chunk at one worker, using configured observations. `_load_unit` raises `MemoryBudgetExceeded` after the search and before the load, using the real observation count. `pooled_project_year` turns that into a failed row of class `MemoryBudgetExceeded`.

## Steps

1. `src/accu_tracker/budget.py` and `tests/test_budget.py`. New constants, `MemoryBudget`, `UnitMemoryPlan`, `plan_unit` and `memory_summary_lines`. The tests prove: the fit and chunk decision at the boundary; the edge is a multiple of `block_px`, at least `block_px`, the largest that fits, and its peak is within the limit; more threads never give a larger edge; workers drop before the edge shrinks; refusal when one 512 chunk cannot fit at one worker; the factors 2.25, 4 and 25; the real units from the story (a 139.5 Mpx unit at 25 observations is chunked, a 4.35 Mpx unit at 37 days and 8 threads is chunked at 512, a 1.0 Mpx unit at 21 days fits, a 1.6 Mpx unit at 25 days fits); and that the unchunked peak equals `dea.estimate_bytes` plus base.
2. `src/accu_tracker/s2_trend.py` and `tests/test_s2_trend.py`. Add `MemoryBudgetExceeded`, a dask scheduler context, a dask-aware `annual_median` (rechunk time to one chunk) and a strip-wise `_inside_values`. `_load_unit`, `pooled_project_year`, `project_year` and `run` take `memory`. The tests prove: AC1 on both paths; AC3 (chunked equals unchunked within float tolerance on the fixture data, at 1 and 3 workers); AC2 (bounded pieces: block sizes at most edge^2, and a tracemalloc comparison against the unchunked load); refusal before load; and that `run` passes `memory` through.
3. `src/accu_tracker/cli.py` and `tests/test_cli.py`. Add `--memory-gb` to `s2 estimate` and `s2 run`, and `--threads` to `s2 estimate` too (default 1). `s2 estimate` prints the largest unit's expected peak, and for chunked units the edge, the workers and the extra-read factor, all labelled estimates. `s2 run` refuses before any download when a unit is refused, and passes `memory` to `run`. This covers AC4.
4. `docs/research/framework-findings.md`, `README.md`, and the full gates. Add the st-ff39 findings row (AC5), update the README flag lines, and run ruff check, ruff format --check, mypy and pytest.

Order is strictly sequential: 1, then 2, then 3, then 4.
