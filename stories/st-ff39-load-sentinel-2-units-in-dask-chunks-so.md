---
id: st-ff39
title: Load Sentinel-2 units in dask chunks so ERF103442 fits the memory limit
type: feature
priority: P3
depends_on: []
discovered_from: st-674b
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/test_s2_trend.py, docs/research/framework-findings.md]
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
