---
id: st-4c92
title: Flag offset rings over inland water before the V4 comparison
type: feature
epic: st-e01d
priority: P3
depends_on: []
discovered_from: st-405f
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/cli.py, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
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

## Implementation Notes

## Questions
