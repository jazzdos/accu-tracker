---
id: st-674b
title: "Milestone 2: per-parcel Sentinel-2 and CEAs"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-06
parked_complexity: routine
---
## Description

Milestone 2 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1, 3 and 5): per-parcel Sentinel-2 vegetation statistics for the 191-project WA subset and Carbon Estimation Areas (CEAs) for the 47 plantings projects that publish them.

Done when (design section 1): Jarrod has approved the printed pilot estimate, the 2017 to 2026 run for all 191 projects has finished on luminosity, and single-parcel projects match the stage-1 path.

Shared context:
- Stage-1 chain lives in `src/accu_tracker/s2_trend.py` (`project_year`, `zonal_stats`, `annual_median`, `ndvi`, `run`) and `src/accu_tracker/budget.py` (estimate and cap). Grid: EPSG:3577 at 10 m; vectors stored in EPSG:7844; code asserts CRS with `geoframe.crs.expect_epsg`.
- `fct_vegetation_trend` keeps its (project, year) grain.
- Each framework touchpoint (geoframe helper used, missing, or awkward) gets a line in `docs/research/framework-findings.md` (CLAUDE.md rule).
- Unverified until the spike: the file format inside the CEA zips and the CEA licence.

Human steps (Jarrod, not stories):
1. Approve the one-zip CEA download for the spike, and the 47-zip ingest run.
2. Run the 20-project pilot on luminosity, check the printed DEA block size against the configured one, and approve the measured-bytes printout.
3. Approve and start the full run (`accu-tracker s2 run --full --yes`) on luminosity.

## Questions

- 2026-11-01T04:10:10.378Z: Milestone 2 epic st-674b is a container whose done condition needs your actions: approve the 47-zip CEA ingest, run the 20-project pilot on luminosity and approve the measured bytes, then approve and start 'accu-tracker s2 run --full --yes'. Its child stories (st-db11, st-f6c1, st-f477, st-ea98, st-00cd, st-2df2, st-c3ba, st-4b40, st-d81b) are worked separately. Options: (a) keep the epic parked until you have done the pilot and full run, then close it yourself; (b) have a worker close it with --allow-empty once all children are done and you confirm the runs finished. Which do you want?

## Implementation Notes

- 2026-11-05T16:55:47.924Z: M2 pilot on luminosity at 5534ae6, 19 projects without ERF103442, ended 2026-11-06 03:50 AEDT, exit 0. block size: configured 512 px, first item COG 512x512 px, match. ERF176116: estimated 327,680,000 B, measured 99,713,024 B, ratio 0.304. Total: estimated 55,377,920,000 B, measured 30,522,178,128 B, ratio 0.551. Failed project-years: 1 of 190 (ERF195602 2023, APIError). Cross-check on ERF176116: 10 of 10 years identical. Logs: /mnt/data/accu-tracker/logs/m2-pilot/ on luminosity.
- 2026-11-05T23:45:19.026Z: 2026-11-06: ERF195602 2023 retried on luminosity at d537b2b: ok, NDVI median 0.679, 307.6 MB measured (ratio 1.640 on 187.5 MB estimated). Full run started 10:44 AEDT on all subset projects but ERF103442 (190; 19 pilot projects already have rows and are skipped), MemoryMax=4G, --cap-gb 600 so the 558.5 GB estimate can start, watcher stop at 450e9 B measured or 500e9 B host received. Logs /mnt/data/accu-tracker/logs/m2-full.
- 2026-11-06T15:11:49.949Z: 2026-11-07 AEDT: M2 full run finished on luminosity at 200c06d. Last stretch (--threads 8, 153 projects) exit 0 at 01:39: estimated 311.9 GB, measured 176.6 GB, ratio 0.566; failed project-years 2 (APIError: ERF185455, ERF193380). One --retry-failed pass cleared both: estimated 312.5 MB, measured 386.9 MB, ratio 1.238. curated/vegetation_trend.parquet: 1850 ok rows, 185 projects, 2017 to 2026, no duplicates. Since the full run started (2026-11-06 10:44 AEDT): GDAL meter 244.7 GB, host received 264.8 GB. Last-stretch cgroup memory.peak 4,006,834,176 B under MemoryMax=4G, no OOM kill. accu-tracker load, dbt snapshot-all (14 register dates) and dbt build (16 models, 1 snapshot, 63 tests pass, 0 warnings) all exit 0; marts.fct_vegetation_trend 1850 rows, fct_vegetation_summary 185. No export or upload. Open against the done condition: 6 of 191 projects (ERF103442, ERF204079, EOP101137, EOP101139, EOP101138, ERF200644) need st-ff39 on luminosity and a download decision from Jarrod. Logs: /mnt/data/accu-tracker/logs/m2-full on luminosity.
