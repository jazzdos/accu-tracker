---
id: st-4c92
title: Flag offset rings over inland water before the V4 comparison
type: feature
epic: st-e01d
priority: P3
depends_on: []
discovered_from: st-405f
touches: [docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, stories/st-4c92-flag-offset-rings-over-inland-water-befo.md, tests/conftest.py, tests/test_cli_s2_offsets.py, tests/test_s2_ring_water.py]
exclusive: false
created: 2026-11-21
updated: 2026-11-22
parked_complexity: routine
---

## Description

The st-405f land fraction (ring area inside the ABS WA boundary) catches sea but not inland water. Offset 7192's ring reads land fraction 1.0 with negative ring NDVI; the ring lies 1.9 km inside the boundary, likely over the Yalgorup lakes, so it would bias the V4 site-versus-ring comparison. Jarrod decided on 2026-11-21 (st-405f park answers 2 and 3) that the 31 rings under land fraction 0.9 leave V4 with no ring re-run or new download, and that 7192-type rings are a separate story. This story therefore works from local files only: the ring results curated/offset_ring_vegetation_trend.parquet and the land-fraction file curated/offset_ring_land_fraction.parquet. It flags rings that read as water-dominated by their own NDVI, lists them, and parks the leave-out question. It was out of scope in st-405f, which measures land area only. Agents never run a Sentinel-2 download; nothing here needs one.

## Acceptance Criteria

- [ ] A function in s2_trend reads the ring results and the land-fraction file and returns the rings at or above the land-fraction threshold whose yearly ring NDVI median is below a cut-off in at least a set share of their fitted years; the cut-off (default 0) and share (default 0.5) are module constants
- [ ] A fixture test flags a ring with negative NDVI medians in most years
- [ ] does not flag a ring with positive medians
- [ ] and does not list a ring that is already under the land-fraction threshold
- [ ] The tests run under the no_network fixture and the function reads local files only
- [ ] A read-only CLI subcommand prints the flagged offset ids with source CRS
- [ ] operation CRS and units
- [ ] and leaves the DuckDB file and the existing curated parquet files byte-identical
- [ ] A framework-findings row records that the land mask does not remove inland water and the rule used to flag it
- [ ] The story is parked with the real list from luminosity inputs and the question whether those rings also leave V4
- [ ] pytest -q passes

## Implementation Plan

## Verified against the worktree (~/Documents/accu-tracker/.worktrees/st-4c92, HEAD bc0c5ac, st-405f merged)

Present and as the story says: `LAND_FRACTION_THRESHOLD = 0.9`, `RING_LAND_FRACTION_COLUMNS`, `land_fractions`, `ring_land_fraction_table`, `write_ring_land_fractions`, `read_ring_land_fractions` (s2_trend.py ~514-623); `Paths.offset_ring_land_fraction` and `Paths.offset_ring_vegetation_trend` (src/accu_tracker/config.py); `s2 ring-land-fraction` subcommand and `_ring_land_fraction` handler in src/accu_tracker/cli.py (parser ~line 270, dispatch in `_s2` ~line 675, `_unit_fraction` ~line 80); `main` turns `FileNotFoundError` into exit 1 plus stderr. Ring results rows carry `project_id` (= offset id), `year`, `extent` (`offset_ring`), `status` (`ok`/`failed`), `ndvi_median` (null on failed rows). The st-405f findings row is at docs/research/framework-findings.md line 148 (7 columns: Step, Framework says, What happened, Severity, Classification, Proposed change, Where). The `no_network` fixture exists only inside tests/test_cli_s2_offsets.py, not conftest, so step 1 moves it to tests/conftest.py so both new test files can use it. No prerequisite is missing.

## Rule

A ring is flagged when: its land_fraction is at or above `LAND_FRACTION_THRESHOLD` (rings under it are already in the st-405f list and are never listed here); and among its fitted years (ring rows with extent `offset_ring`, status `ok`, non-null `ndvi_median`), the share of years with `ndvi_median` strictly below `WATER_NDVI_CUTOFF` (0.0) is at least `WATER_YEAR_SHARE` (0.5). Rings with no fitted years, no ring-results rows, or no land-fraction row are not flagged. Local files only: curated/offset_ring_vegetation_trend.parquet and curated/offset_ring_land_fraction.parquet.

## Steps

1. tests/conftest.py: move the `no_network` fixture (monkeypatches socket.socket.connect, connect_ex, socket.create_connection to raise AssertionError("network")) out of tests/test_cli_s2_offsets.py into conftest; remove it and the now-unused `socket` import from the CLI test file. Proves nothing new; keeps existing tests green.
2. src/accu_tracker/s2_trend.py, after `read_ring_land_fractions`: add constants `WATER_NDVI_CUTOFF = 0.0`, `WATER_YEAR_SHARE = 0.5`, `WATER_FLAG_COLUMNS`, and `water_dominated_rings(paths, *, threshold=LAND_FRACTION_THRESHOLD, cutoff=WATER_NDVI_CUTOFF, share=WATER_YEAR_SHARE) -> pd.DataFrame` (reads the two local parquet files only; raises FileNotFoundError naming `s2 run --subject offsets --ring` if the ring results are absent, and `read_ring_land_fractions` raises for the land-fraction file).
3. tests/test_s2_ring_water.py (new): fixture test with hand-built frames written to a tmp Paths root: negative-median ring flagged; positive-median ring not flagged; ring with land fraction below the threshold and negative medians not listed; share boundary (exactly 0.5 flagged, below not); failed rows and null medians ignored; ring with no fitted years not flagged; non-ring extents ignored; all tests take `no_network`; a test proves the function does not touch the DuckDB or write any file (byte/mtime stamp of both parquet files and a directory listing before and after).
4. src/accu_tracker/cli.py: add read-only `s2 ring-water [--threshold T]` that calls `water_dominated_rings` and prints a header with source CRS EPSG:7844, operation CRS EPSG:3577, units (NDVI unitless, land fraction 0..1), the rule, counts and a table of flagged offset ids; update the module docstring. Tests in tests/test_cli_s2_offsets.py: lists exactly the flagged ids, header strings present, no unpublished field names in output, exit 1 with a message naming the missing file, and `_listing` (path, size, mtime) of the whole data root, including accu.duckdb and curated parquet files, identical before and after, under `no_network`.
5. docs/research/framework-findings.md: one new row after the st-405f row, same seven-column form, recording that the ABS land mask does not remove inland water (7192 reads land fraction 1.0000 with negative ring NDVI, about 1.9 km inside the boundary, likely Yalgorup lakes, unchecked) and the flag rule above. No real-data counts (the orchestrator adds the list when it parks the story).
6. Verify in order: ruff check, ruff format --check, mypy src, pytest -q (conda env accu-tracker). The final AC (park with the real list from luminosity inputs) is the orchestrator's step after merge-ready code, not a build task.

## Implementation Notes

- 2026-11-22T00:46:17.468Z: build-flow done (wf_f8c54f92-286): ruff check, ruff format and mypy src clean; pytest 1741 passed, 1 skipped. Committed 6be8740 on story/st-4c92. Next: the real list from luminosity inputs, read-only, then park.
- 2026-11-22T00:49:05.266Z: Real list, 2026-11-22, from luminosity inputs copied read-only to a local data root (no accu-tracker process on luminosity; nothing written there; all four sha256 values match): curated/offset_ring_vegetation_trend.parquet (2,495,745 B, sha256 77d460ed5e8c..., written 2026-11-21), the 2026-11-20 ring-run bundle (dim_offset DuckDB and offsets geometry 2026-11-15, matching bundle.sha256) and raw/abs-states/2026-11-20/wa-boundary.json. s2 ring-land-fraction on that root gave 552 rings, 31 under 0.9, as in st-405f. s2 ring-water flagged 1 ring: offset 7192, land fraction 1.0000, 10 fitted years, 10 below 0, median NDVI -0.5700. Sensitivity: all 552 rings have 10 fitted years; of the 521 at or above 0.9, only 7192 has any yearly median below 0, so the cut-off and share are not close to deciding any other ring. Environment: the accu-tracker conda env's editable install points at the main checkout, so running the CLI from a worktree needs PYTHONPATH=<worktree>/src.
- 2026-11-22T04:00:05.296Z: Jarrod, 2026-11-22: option (a). Offset 7192 leaves V4 as well, so V4 uses 520 of 552 rings: the 31 rings under land fraction 0.9 and 7192 (land fraction 1.0000, ring NDVI median below 0 in 10 of 10 fitted years) are left out, with no ring re-run or new download. The code on story/st-4c92 (6be8740) needs no change for this answer.

## Questions

- 2026-11-22T00:49:05.352Z: s2 ring-water on the luminosity inputs flags one ring: offset 7192 (land fraction 1.0000, ring NDVI median below 0 in all 10 fitted years, median -0.57, likely the Yalgorup lakes). No other ring at or above land fraction 0.9 has a single negative year. Should 7192 also leave V4? Options: (a) leave it out, so V4 uses 520 of 552 rings (the 31 under 0.9 and 7192 out); (b) keep it in V4 and only report it as water-dominated. The code is committed on story/st-4c92 (6be8740), unmerged; on your answer a worker runs story done. The land-fraction file is not on luminosity yet: s2 ring-land-fraction runs there after the next approved push and pull.
