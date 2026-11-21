---
id: st-405f
title: Measure the land fraction of each offset ring before the V4 comparison
type: feature
epic: st-e01d
priority: P3
depends_on: []
discovered_from: st-b15f
touches: [docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/s2_trend.py, stories/st-405f-measure-the-land-fraction-of-each-offset.md, stories/st-7690-offsets-page-v2-verifiable-trend-map.md, stories/st-e01d-offsets-validity-checks-v1-v4-and-v5.md, tests/test_cli_s2_offsets.py, tests/test_s2_ring_land_fraction.py]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
parked_complexity: routine
---

## Description

The ring run of 2026-11-20 to 2026-11-21 (ops-log entry of 2026-11-21) showed seven offsets on the coast (7070, 942, 54, 3453, 7192, 7602, 9347) whose 500 m rings take in sea. Water is a kept Fmask class (geoframe.dea DEFAULT_KEEP = valid, snow, water), so the sea counts as valid pixels and those rings have a negative median NDVI over 2017 to 2026 while their sites are 0.21 to 0.62. Before rings are compared with sites (V4), each ring needs a land fraction so a ring that is mostly sea is not read as the site's surroundings.

Compute, from local data only, each ring's land fraction: the ring geometry from offset_ring_geometries (src/accu_tracker/s2_trend.py:463) intersected with the ABS ASGS 2021 WA boundary of the newest raw/abs-states/<as_of>/wa-boundary.json (abs_states.py:161), areas in EPSG:3577 asserted with geoframe.crs.expect_epsg. Store it with the ring results so the V4 work can read it (the planner picks the place: a small curated file or a column carried into the offset vegetation marts), and record the source CRS, operation CRS and units. Check and note whether the ASGS boundary follows the coast closely enough at 500 m; if it is generalised, say so in a story note. No download.

Then park with the real list from luminosity (rings under a land-fraction threshold to agree, suggest 0.9) and the question: leave those rings out of V4, or clip rings to land in offset_ring_geometries and re-run the ring download for the affected offsets only, after an accu-tracker s2 estimate of that subset. Unpublished register fields (proponent, project_name, project_number) never go into git or a shareable output.

## Acceptance Criteria

- [ ] A test on fixture offsets and a fixture WA boundary asserts land fractions are computed in EPSG:3577
- [ ] a ring wholly inside the boundary has land fraction 1 within 1e-6
- [ ] and a ring half over sea is about 0.5 within 0.01
- [ ] The land fraction is stored with each ring's results and a test asserts it is read back per offset; ring rows stay extent offset_ring and the site summary is unchanged
- [ ] A framework-findings row records whether the ASGS boundary is fit for this at 500 m
- [ ] The story is parked with the real list from luminosity and the leave-out or re-run question before any download
- [ ] pytest -q passes

## Implementation Plan

## Verified against the worktree

- `offset_ring_geometries` is at `src/accu_tracker/s2_trend.py:463` and `read_wa_boundary` / `latest_snapshot` are in `src/accu_tracker/abs_states.py`; the story's pointers hold.
- `load_offset_subset(paths, extent=EXTENT_OFFSET_RING)` already returns each non-fund-only offset's ring as a `Project` with EPSG:3577 geometry. `load_offset_subset(paths)` returns the sites as EPSG:7844 geometries. Both read local files only.
- The ring results file `curated/offset_ring_vegetation_trend.parquet` has `TREND_COLUMNS` and is read by no dbt mart, only by `run`. The dbt marts `fct_offset_vegetation_trend` and `fct_offset_vegetation_summary` read the site file and exclude other extents. Adding a column to the ring file would touch `TrendRow`, `with_trend_defaults`, `run` and the dbt schema tests, and could break "site summary unchanged".
- Decision: store land fractions in a small sibling curated file, `curated/offset_ring_land_fraction.parquet` (one row per ring offset). `run`, `TrendRow`, the ring file and the dbt marts stay untouched. V4 joins on `offset_id`.
- The ASGS layer is the generalised states layer (`ABS_STATES_SOURCE` says so). Fit at 500 m cannot be proven from code alone, so the plan adds a local proxy: each site polygon (land) gets a `site_land_fraction` against the same boundary. Sites well under 1 show the boundary lies inland of the true coast. The real-data reading is done in the orchestrator's luminosity step.
- The WA boundary is the state polygon only, so a ring across the WA/NT/SA border counts the other state as non-land. This goes in the docstring and the findings row.
- `tests/fixtures/abs-states/wa-response.json` is an invented, coarse WA outline (lon 112.9 to 129.0, lat -35.2 to -13.7). It is copied as a raw snapshot (`raw/abs-states/<as_of>/wa-boundary.json`, `ABS_STATES_FILENAME`) in tests that need an on-disk boundary.

## Steps

1. `src/accu_tracker/config.py`: add `Paths.offset_ring_land_fraction` returning `curated / "offset_ring_land_fraction.parquet"`. Test in `tests/test_s2_ring_land_fraction.py` asserts the path.
2. `src/accu_tracker/s2_trend.py`, new section after `offset_ring_geometries`:
   - Constants: `RING_LAND_FRACTION_COLUMNS`, `LAND_FRACTION_THRESHOLD = 0.9`.
   - `land_fractions(areas: gpd.GeoSeries, boundary: gpd.GeoDataFrame) -> pd.Series`. `areas` must be EPSG:3577 (`expect_epsg`) and `boundary` EPSG:7844 as `read_wa_boundary` returns it (`expect_epsg`). The boundary is projected to EPSG:3577 and asserted. For each area it intersects only the boundary parts an `STRtree` returns for it, and the result is intersection area divided by area, clipped to [0, 1]. An empty area gives NaN. The result is indexed like `areas` and named `land_fraction`.
   - `ring_land_fraction_table(paths, *, ring_width_m=RING_WIDTH_M) -> pd.DataFrame`. It reads the newest `abs_states` snapshot (`FileNotFoundError` naming `accu-tracker ingest abs-states` if none; this function never downloads). It loads rings via `load_offset_subset(extent=EXTENT_OFFSET_RING)` and sites via `load_offset_subset()`, and builds a ring GeoSeries (EPSG:3577) and a site GeoSeries (reprojected to 3577, asserted). Columns, in order: `offset_id`, `ring_area_ha`, `land_area_ha`, `land_fraction`, `site_land_fraction`, `boundary_as_of`, `source_crs` ("EPSG:7844"), `operation_crs` ("EPSG:3577"), `area_unit` ("ha"). One row per ring offset (an empty-ring offset is absent), sorted by `offset_id`.
   - `write_ring_land_fractions(paths, table)` writes through the existing `_write_results` (temp file plus `os.replace`). `read_ring_land_fractions(paths)` reads the file and raises `FileNotFoundError` naming the CLI command if it is absent.
   - Update the module docstring (Extent paragraph) to name the new file.
3. `tests/test_s2_ring_land_fraction.py` (new), fixtures only, no network:
   - Wholly inside: a 3577 square inside a synthetic EPSG:7844 boundary gives 1 within 1e-6.
   - Half over sea: a 3577 square whose half lies over the boundary edge gives 0.5 within 0.01. Build the boundary by projecting an edge-aligned 3577 polygon to 7844.
   - A ring wholly outside gives 0, and an empty polygon gives NaN.
   - Computation is in 3577: areas given in EPSG:7844 raise (`expect_epsg` ValueError), and a boundary given in 3577 raises.
   - Table: `ring_land_fraction_table` on a copy of `offsets_warehouse` (copy pattern `shutil.copytree`, as in `tests/test_s2_offset_ring.py`) with `tests/fixtures/abs-states/wa-response.json` copied to `raw/abs-states/2026-11-21/wa-boundary.json`. It has the 9 fixture offset ids, the column order above, `source_crs`/`operation_crs`/`area_unit` values, `boundary_as_of` "2026-11-21", fractions in [0, 1], and `land_area_ha` equal to `land_fraction * ring_area_ha`. Inspect the real values first: if the fixture rings lie wholly inside the fixture outline, assert 1 within 1e-6.
   - Read-back: write then `read_ring_land_fractions` returns the same per-offset values. A second test writes a modified newer geometry or boundary only if needed, otherwise it is skipped.
   - Isolation: after writing the file, `paths.offset_ring_vegetation_trend`, `paths.offset_vegetation_trend` and the DuckDB file are byte-identical to before (stamp helper as in `tests/test_s2_offset_ring.py`), and a ring `run` on the same root still writes 9 rows with extent `offset_ring` and no `land_fraction` column.
   - Missing boundary snapshot gives `FileNotFoundError` naming `ingest abs-states`; missing file on read gives `FileNotFoundError`.
4. `src/accu_tracker/cli.py`: add a read-only subcommand `s2 ring-land-fraction` with `--threshold` (default 0.9, float in (0, 1]). It computes `ring_land_fraction_table`, writes the parquet, and prints: a header line with source CRS EPSG:7844, operation CRS EPSG:3577, units ha, boundary `as_of` and ring width; counts (rings, rings under threshold, sites under 0.99 as the fit evidence, the lowest `site_land_fraction`); then a table of `offset_id` and `land_fraction` only for rings under the threshold, ascending. It prints no register field (no proponent, project_name or project_number) and needs no `--yes` (local data only). Add it to the module docstring. Errors fall through the existing `ValueError`/`FileNotFoundError` handler (exit 1).
5. `tests/test_cli_s2_offsets.py`: add tests that the subcommand runs under the `no_network` fixture, writes only `offset_ring_land_fraction.parquet` (a `_listing` diff of the root shows one new file), lists only offsets under the threshold and only the two columns (a threshold of 1.0 on a copied root with a shrunken boundary lists the affected ids), rejects `--threshold 0` and `--threshold 1.5`, and that `s2 estimate` and `s2 run` parsers are unchanged.
6. `docs/research/framework-findings.md`: append one row after the `st-b15f ring results` row, in the same column form. It names the framework items (`geoframe.dea` `DEFAULT_KEEP` water, `geospatial:crs-guard`, P-091) and states what the build does: land fraction from EPSG:7844 vs 3577, expect_epsg on both sides, the separate parquet, the `site_land_fraction` proxy. It says the layer is the ASGS 2021 generalised states layer and the fit at 500 m is judged by the real-data run (orchestrator fills the measured `site_land_fraction` result after the luminosity run). It names the border caveat. Severity note, classification missing or unclear practice, proposed change: a reference-area practice that requires a land mask built from a coastline of known generalisation.
7. Orchestrator after merge: run `accu-tracker s2 ring-land-fraction` on luminosity, fill the real fit result into the findings row, write the story note, and park with the list of offset ids under 0.9 plus the question: leave those rings out of V4, or clip rings to land in `offset_ring_geometries` and re-run the ring download for the affected offsets only after `accu-tracker s2 estimate`. No unpublished register fields in git or shareable output.

## Verification
`ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.

## Implementation Notes

- 2026-11-21T09:01:25.174Z: build-flow done (wf_328345c2-ae1): pytest 1725 passed, 1 skipped; ruff check, ruff format and mypy src clean. Committed 96bc250 on story/st-405f. The claim went stale during the 78-minute build (lease limit 1 h) and was re-claimed; worktree and commit kept. Real-data land fractions from luminosity inputs are being computed on the Mac next.
- 2026-11-21T09:04:09.728Z: Real list computed 2026-11-21 on the Mac from luminosity inputs copied read-only: the 2026-11-20 ring-run bundle (accu.duckdb with marts.dim_offset only, offsets geometry 2026-11-15, checksums match bundle.sha256) and raw/abs-states/2026-11-20/wa-boundary.json; no accu-tracker process was running on luminosity. 552 rings, 31 under 0.9, 4 sites under 0.99 (lowest 0.9552, offset 942). Separately, a build-flow fixer agent (fix:b3:r1) rsynced the worktree src to luminosity:/tmp/st405f and ran the command there against the production DuckDB opened read-only, writing only under /tmp/st405f, which it then removed; nothing under /mnt/data/accu-tracker was written. Its numbers match the Mac run.
- 2026-11-21T09:06:02.829Z: ASGS boundary fit at 500 m: the layer is the ABS ASGS 2021 STE generalised states layer (MapServer/1, state_code_2021 5); the 2026-11-20 WA polygon has 2,605 parts and 270,161 vertices. It is generalised: four sites read under 0.99 against it (942 0.9552, 817 0.9613, 3453 and 54 0.9701), so the boundary lies up to about 4.5 percent inland of land those sites cover. Six of the seven negative-ring-NDVI offsets read 0.05 to 0.53, so it flags rings that take in sea. 7192 reads 1.0 with its ring 1.9 km inside the boundary edge at about 115.65 E, 32.78 S (EPSG:3577 distance): inland water, likely the Yalgorup coastal lakes, not checked against imagery. 20 all-land rings lie within 1 km of the edge, where seaward generalisation would hide sea (not tested). Verdict, in the findings row (9849ed4): fit as a sea screen, not a water mask. Code and row on story/st-405f at 9849ed4, unmerged; the curated file on luminosity is not written yet (accu-tracker s2 ring-land-fraction after merge).
- 2026-11-21T14:40:13.902Z: Jarrod, 2026-11-21: approved the worker's recommended answers to the park question. (1) The threshold stays 0.9. (2) V4 option (a): the 31 rings under 0.9 are left out of V4; no ring re-run and no new download (the 2026-11-20 ring run measured 1195.6 GiB, so options (b) and (c) would repeat a download of that order). (3) Rings like 7192 (land fraction 1, negative ring NDVI, inland water) are filed as a separate story, not handled here. A worker now closes this story; the luminosity run of accu-tracker s2 ring-land-fraction follows the next approved push of main.

## Questions

- 2026-11-21T09:06:02.954Z: Real list, 2026-11-21, from luminosity inputs (ring-run bundle of 2026-11-20, ABS WA boundary as_of 2026-11-20): 31 of 552 rings have land fraction under 0.9, ascending: 942 0.054, 3453 0.106, 54 0.106, 7070 0.293, 7602 0.436, 7331 0.467, 7332 0.504, 8548 0.519, 7601 0.524, 9347 0.533, 1633 0.539, 817 0.563, 8476 0.568, 9712 0.568, 6969 0.569, 9333 0.582, 9596 0.595, 806 0.653, 4826 0.659, 9531 0.691, 6274 0.693, 224 0.698, 7058 0.720, 3518 0.727, 3932 0.731, 4074 0.731, 7026 0.753, 9212 0.846, 7157 0.856, 4254 0.876, 7664 0.883. Offset 7192 reads 1.0 although its ring NDVI is negative: its ring is 1.9 km inside the boundary, so the water there is inland (likely the Yalgorup lakes) and a land fraction cannot catch it. Questions: (1) is 0.9 the threshold, or another value? (2) For V4: (a) leave the rings under the threshold out of V4; (b) clip rings to land in offset_ring_geometries and re-run the ring download for those offsets only, after an accu-tracker s2 estimate of that subset; or (c) re-run the rings with the Fmask water class dropped from the ring keep-set, which removes sea and inland water alike and would also cover 7192, after an s2 estimate. (3) Should 7192-type rings (all land, negative NDVI) be handled now or filed as a separate story? The code is committed on story/st-405f (96bc250, 9849ed4), unmerged; on your answer a worker finishes and runs story done, then runs accu-tracker s2 ring-land-fraction on luminosity to write the curated file.
