---
id: st-405f
title: Measure the land fraction of each offset ring before the V4 comparison
type: feature
epic: st-e01d
priority: P3
depends_on: []
discovered_from: st-b15f
touches: [src/accu_tracker/s2_trend.py, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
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

## Implementation Notes

## Questions
