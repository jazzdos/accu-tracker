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
updated: 2026-11-05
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
