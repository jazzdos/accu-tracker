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
parked_complexity: routine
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
- 2026-11-16T08:51:03.365Z: Step 1 estimate, 2026-11-16, on luminosity at bf336ba (offline, nothing downloaded; logs in /mnt/data/accu-tracker/logs/st-0c64): accu-tracker s2 estimate --subject offsets --full gives 553 offsets (current, not fund-only, with a polygon), 756 load units, 2,643 blocks of 512 px, 10 years, 25 observations per window, estimated download 806.6 GB (default cap 1000 GB). Hectares: 1,989,842.36 ha in all. Memory at the 4.0 GiB budget: 751 units fit unchunked, 5 are chunked, none refused; the largest unit is 360.6 Mpx, chunked at 1536 px with a 3.9 GiB estimated peak. The two largest offsets (1,717,012.94 ha and 148,646.69 ha, 1,865,659.63 ha together) drive most of it: the other 551 offsets (124,182.74 ha, 754 load units) estimate at 369.0 GB, and the 549 offsets of 10,000 ha or less (60,705.09 ha, 751 load units) at 338.7 GB. For scale, the Milestone 2 ACCU full run measured 176.6 GB against an estimate of 311.9 GB (ratio 0.566). Before the run, curated/vegetation_trend.parquet sha256 is 588cd850b9e9c6fdf9d57b65ef785c36ee8302b4610eadaefbee430e88bd9bdf.

## Questions

- 2026-11-16T08:51:03.433Z: Offsets NDVI download on luminosity (offline estimate, 2026-11-16, 10 years, 25 observations, memory budget 4 GiB, nothing refused): all 553 offsets, 756 load units, 1,989,842 ha, about 806.6 GB; or the 551 offsets without the two largest (1,717,013 ha and 148,647 ha, likely regional polygons), 754 load units, 124,183 ha, about 369.0 GB; or the 549 offsets of 10,000 ha or less, 751 load units, 60,705 ha, about 338.7 GB. The Milestone 2 ACCU run measured 0.566 of its estimate. The run would use MemoryMax=4G with MemorySwapMax=0 and --cap-gb set to the chosen estimate, as in the Milestone 2 entries, then accu-tracker load and dbt build --select tag:offsets. Which do you want: all 553, the 551 without the two largest, the 549 of 10,000 ha or less, or nothing for now?
