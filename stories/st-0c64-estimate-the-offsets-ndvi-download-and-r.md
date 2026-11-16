---
id: st-0c64
title: Estimate the offsets NDVI download and run it on luminosity at Jarrod's decision
type: chore
epic: st-64d0
priority: P2
depends_on: [st-7400, st-8c74]
touches: [docs/research/**, docs/ops-log.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-16
---
## Description

This is a held operational story. It sizes the Sentinel-2 download for the offset sites, puts the figure to Jarrod, and runs the measurement on luminosity only after his decision. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 4 and section 9 step 5.

Step 1, allowed without a further ask: on luminosity, where the first real offsets snapshot is already built, run `accu-tracker s2 estimate --subject offsets --full`. It downloads nothing. Record the number of offsets and load units, the hectares, the estimated bytes, and any load unit the memory plan refuses. Getting the code to luminosity needs a push of main and a pull there; if main is not already pushed, that push needs Jarrod's say-so.

Step 2: unless a note on this story records Jarrod's decision, park the story with a question that gives the estimate and asks whether to run all offsets, a subset, or nothing.

Step 3, after the decision: write the `docs/ops-log.md` entry, then run `accu-tracker s2 run --subject offsets` on luminosity with the selection he chose and the same memory limit and download cap as the ACCU run (the flags are in the Milestone 2 entries of `docs/ops-log.md`). Never interrupt a job already running on luminosity. Then run `accu-tracker load` and `dbt build` for the tag `offsets` there.

Step 4: write a results note in `docs/research/` with counts and distributions only, no register rows. It states the limitation of the window: 1 August to 31 October suits the south-west, where almost all offsets are, and falls in the dry season for the few northern and arid ones.

Standing rules: docs are flat factual prose with no em dashes; nothing about offsets is exported or uploaded; install nothing.

## Acceptance Criteria

- [ ] A note on this story records the estimate (offsets, load units, hectares, estimated bytes) and Jarrod's decision with its date, before any download
- [ ] `docs/ops-log.md` has an entry for the run on luminosity with date, host, what and why, and the memory limit and cap used
- [ ] A file matching `docs/research/*-wa-offsets-ndvi-run.md` exists and gives the measured bytes beside the estimate, the number of offset-years written, and the failed offset-years by error class
- [ ] The note gives the number of offsets per `trend_class`, per `no_trend_reason`, and per bioregion, and the number with `is_small_site` true
- [ ] The note states the window limitation for northern and arid bioregions and how many measured offsets are in them
- [ ] On luminosity, `curated/vegetation_trend.parquet` has the same checksum before and after the run; the note records both
- [ ] The note contains no register row and nothing is added under `reports/export/`

## Implementation Notes

- 2026-11-16T00:08:16.030Z: From st-7400 (docs/research/2026-11-16-wa-offsets-first-snapshot.md, Regional polygons): 5 offsets are above 100,000 ha and hold 95.2 percent of the computed area; 3 are fund only and get no trend. The other 2 hold 1,865,660 ha, 93.8 percent of the 1,989,842 ha of the 553 offsets that are not fund only, about 186.6 million pixels at 10 m, so they dominate the offsets NDVI byte estimate. Run s2 estimate first and decide whether to cap, defer or skip them.
