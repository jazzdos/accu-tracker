---
id: st-f6c1
title: Estimate Sentinel-2 bytes by whole COG blocks per load unit
type: feature
epic: st-674b
priority: P1
depends_on: [st-db11]
touches: [docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/test_budget.py, tests/test_cli.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: `s2 estimate` sums load-unit bounding boxes rounded up to whole COG blocks, and the default cap becomes 1 TB. Today `src/accu_tracker/budget.py` estimates from bounding-box pixels (`bbox_pixels`, `estimate_bytes`, `DEFAULT_CAP_GB = 10.0`) per project.

Change: estimate per load unit; round each unit's EPSG:3577 bounding box out to whole blocks of a configurable block size in pixels (`--block-size`, default 512 until the pilot confirms DEA's real value) on the 10 m grid aligned to the grid origin; bytes = blocks x block pixels x observations x `BYTES_PER_PIXEL_OBS` x years. Default cap 1000 GB. Print the block size and cap with the estimate. The figure stays approximate: DEA files are UTM-tiled while the estimate uses the EPSG:3577 grid (say so in the printed output).

Pointers: `budget.py`, `_s2` and `build_parser` in `src/accu_tracker/cli.py`, `tests/test_budget.py`; load units come from the load-unit module.

## Acceptance Criteria

- [ ] A unit whose box lies inside one block counts exactly one block (pytest).
- [ ] A unit whose box crosses one block edge counts two blocks; one crossing a corner counts four (pytest).
- [ ] The project total equals the sum over its units (pytest).
- [ ] `DEFAULT_CAP_GB` is 1000 and `accu-tracker s2 estimate --help` shows `--block-size` (pytest).
- [ ] `s2 estimate` output names the block size, the cap and the approximation note (pytest on captured output).
- [ ] An estimate above the cap still refuses `s2 run` as before (pytest).

## Implementation Notes

- 2026-11-03T04:33:04.087Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no STAC, DEA, CER or other network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-f6c1)

- `src/accu_tracker/load_units.py` already exists (st-db11 merged): `explode_parcels(gdf_7844)` then `group_load_units(parcels, buffer_m)` returns `list[LoadUnit]` with `project_id`, `parcel_ids`, `bbox` (minx, miny, maxx, maxy in EPSG:3577 metres, unbuffered). No buffer value is fixed anywhere (design says "small buffer"), so this plan adds a provisional constant `LOAD_UNIT_BUFFER_M = 100.0` in budget.py.
- `budget.py` today has `bbox_pixels`, `estimate_bytes(pixels, years, observations)`, `Estimate(project_count, pixels, ...)`, `estimate(pixels_per_project, ...)`, `DEFAULT_CAP_GB = 10.0`.
- `cli._s2` builds per-project pixels from `s2_trend.Project` (geometry, `geometry_crs`, default 7844) and prints `estimate.summary()`; `s2 run` refuses over cap with exit 2 and "exceeds the cap".
- tests/test_cli.py `test_s2_estimate_prints_the_budget` asserts "cap 10.0 GB" (must become 1000.0). `test_s2_run_refuses_over__the_cap` relies on the 10 GB default; I probed the fixture: EOP100754 alone is 11 blocks at 512 px, about 3.6 GB over 10 years x 25 obs, which is under the new 1000 GB default, so that test must pass an explicit small `--cap-gb 1`. `test_s2_run_with_yes...` already passes `--cap-gb 1000` and stays valid.
- Fixture totals for the 5 projects: 23 blocks at 512 px. Pure-offline; no network.

Run all commands as `conda run -n accu-tracker <cmd>` from the worktree. Offline only, no real download.

## Steps (TDD)

1. **tests/test_budget.py (red first).** Remove `test_bbox_pixels_...`; add tests (build `LoadUnit` objects directly with a shapely `box` geometry and chosen `bbox`; block edge = block_px * 10 m = 5120 m at the default, grid origin (0, 0)):
   - `test_unit_inside_one_block_counts_one`: bbox (100, 100, 900, 900) -> 1. Also a degenerate zero-area bbox and a box whose max edge sits exactly on a block boundary (0..5120) -> 1.
   - `test_unit_crossing_one_edge_counts_two`: x straddles 5120, y inside -> 2; same for y. Negative coordinates (EPSG:3577 is negative in WA): bbox x -100..100 -> 2, proving floor alignment to the origin.
   - `test_unit_crossing_corner_counts_four`: box straddling both x=5120 and y=5120 -> 4.
   - `test_block_size_is_configurable`: same bbox gives different counts for block_px 256 vs 512.
   - `test_project_total_is_sum_of_units`: two units of project A (1 and 2 blocks) and one of B (4); `project_blocks(units)` == {"A": 3, "B": 4}; `estimate(units).blocks == 7`; `total_bytes == 7 * block_px**2 * years * obs * BYTES_PER_PIXEL_OBS`.
   - `test_default_cap_is_one_terabyte`: `budget.DEFAULT_CAP_GB == 1000` and `DEFAULT_BLOCK_PX == 512`.
   - Update `test_estimate_flags_the_cap` to the units API (over/under cap, `"block size: 512"` and `"cap 1000.0 GB"` style strings in `summary()`), `test_window_and_estimate_bytes` unchanged.
   - `test_summary_names_block_size_cap_and_approximation`: summary contains the block size (px and metres), the cap, and the text "approximate" and "UTM" and "EPSG:3577".
2. **src/accu_tracker/budget.py.**
   - `DEFAULT_CAP_GB = 1000.0`, `DEFAULT_BLOCK_PX = 512`, `LOAD_UNIT_BUFFER_M = 100.0` (comment: provisional, grouping only, block size to be confirmed by the pilot against DEA's real value).
   - `unit_blocks(bbox, block_px=DEFAULT_BLOCK_PX, resolution_m=10.0) -> int`: `edge = block_px*resolution_m`; `cols = max(1, ceil(maxx/edge) - floor(minx/edge))`, same for rows; return cols*rows. Validate `block_px >= 1`.
   - `project_blocks(units) -> dict[str, int]`.
   - `Estimate` fields: `project_count`, `unit_count`, `blocks`, `block_px`, `years`, `observations_per_window`, `total_bytes`, `cap_bytes`; `pixels` becomes a property (`blocks * block_px**2`). `estimate(units: Sequence[LoadUnit], *, block_px=..., years=..., observations=..., cap_gb=DEFAULT_CAP_GB)`; bytes via existing `estimate_bytes(pixels, ...)`.
   - `summary()` prints: projects, load units, blocks, "block size: {block_px} px ({metres} m) on the EPSG:3577 10 m grid", years/observations, "estimated download: ... (cap {cap_gb:.1f} GB, verdict)", and a note line: "approximate: the estimate uses the EPSG:3577 block grid, but DEA files are UTM-tiled". Remove `bbox_pixels` and its now-unused imports (`geopandas`, `BaseGeometry`, `AREA_EPSG`) and update the module docstring. Keep `pixels_for`, `window`, `format_bytes`, `count_observations`. Import `LoadUnit` from `accu_tracker.load_units` (check no import cycle; load_units imports only boundaries).
3. **tests/test_cli.py (red first).**
   - Update `test_s2_estimate_prints_the_budget`: expects "projects: 5", "cap 1000.0 GB", "block size: 512", "approximate".
   - New `test_s2_estimate_block_size_option`: `--block-size 256` prints "block size: 256" and a larger-or-equal block count than 512 (parse not needed; just assert the text and exit 0).
   - New `test_s2_estimate_help_shows_block_size`: `main([... "s2","estimate","--help"])` raises `SystemExit(0)`, captured stdout contains `--block-size`; same for `s2 run --help`.
   - New `test_default_cap_constant`: `budget.DEFAULT_CAP_GB == 1000` (can sit in test_budget only).
   - `test_s2_run_refuses_over_the_cap`: add `"--cap-gb", "1"` (EOP100754 estimate is about 3.6 GB at 512 px); still asserts exit 2, "exceeds the cap" on stderr and that `s2_trend.run` is never called. This proves the refusal is unchanged.
   - New `test_s2_run_rejects_non_positive_block_size` (argparse error, exit code 2 via SystemExit) if a positive-int type is added.
4. **src/accu_tracker/cli.py.**
   - In `build_parser`: `sub.add_argument("--block-size", type=_positive_int, default=budget.DEFAULT_BLOCK_PX, metavar="PIXELS", help="COG block edge in pixels for the byte estimate (default 512 until the pilot confirms DEA's value)")` for both `estimate` and `run`; update `--cap-gb` help to name the default.
   - `_s2`: build a GeoDataFrame with one row per project (`project_id`, geometry, reprojected to `STORAGE_EPSG` with `to_crs` when a project's `geometry_crs` differs; build per project GeoSeries then concat, or group by crs), `parcels = explode_parcels(gdf)`, `units = group_load_units(parcels, budget.LOAD_UNIT_BUFFER_M)`, `estimate = budget.estimate(units, block_px=args.block_size, years=args.years, observations=args.observations, cap_gb=args.cap_gb)`. Its project_count must equal the number of selected projects (5 for `--full` on the fixture); if needed pass `project_count=len(projects)` through `estimate`. Print `estimate.summary()`; the rest of `_s2` (estimate-only return 0, `--yes` gate exit 2, over-cap refusal exit 2) is unchanged.
   - `s2_trend.run` must still receive the projects, not the units (stage-2 wiring of units into the run is out of scope).
5. **docs/research/framework-findings.md.** Per project CLAUDE.md, append a row in the same task (task 11 section) noting: the estimate moved from project bounding boxes to per-load-unit COG-block rounding; the buffer constant (100 m) is provisional because the design leaves it unspecified; the framework still has no `geoframe.dea` byte-estimate helper that models COG blocks (candidate: `geoframe.dea.estimate_bytes(blocks, ...)`). Follow the existing table's column format. Do not touch `data/SOURCES.md` (no new dataset).
6. **Verification** (one command per line): `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, each via `conda run -n accu-tracker`. Never write a commit subject starting with "story ". Do not touch st-b09e or st-236f.

## What the tests prove
- Block counting: inside one block = 1, one edge = 2, corner = 4, negative coordinates align to the grid origin, exact boundary does not add a block.
- Project total = sum of its units; total bytes = blocks x block pixels x obs x 5 x years.
- Default cap 1000 GB; `--block-size` in `s2 estimate --help`; printed output names block size, cap and the approximation note; over-cap `s2 run --yes` still exits 2 without calling the runner.
