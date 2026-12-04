---
id: st-674b
title: "Milestone 2: per-parcel Sentinel-2 and CEAs"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-12-04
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
- 2026-11-12T03:11:23.402Z: Jarrod, 2026-11-12: closure option (b). A worker closes this epic with --allow-empty once Jarrod confirms its done condition is met. It stays parked until then.
- 2026-11-12T03:11:23.613Z: 2026-11-12: Jarrod approved the download for the six left-out projects. Offline estimate (s2 estimate, 25 observations) is 461.4 GB: ERF103442 358.6 GB with all 3 units chunked, the other five 102.9 GB. The five (ERF200644, EOP101138, EOP101139, EOP101137, ERF204079) started on luminosity at 14:10 AEDT at c38349b: one s2 run per project-year, --threads 2 --memory-gb 2.5, MemoryMax=4G, stop at 125e9 B measured. ERF103442 is held for a separate decision on its size. Logs: /mnt/data/accu-tracker/logs/m2-six on luminosity. Ops-log entry 312b78e.
- 2026-11-12T07:07:42.882Z: 2026-11-12 result of the left-out projects run on luminosity (approved by Jarrod 2026-11-12). Five of the six ran, one s2 run call per project-year at --threads 2 --memory-gb 2.5 under MemoryMax=4G. The run stopped at its ceiling of 125e9 B measured with 43 of 50 project-years done, all ok, no failed rows, no OOM kill. Complete for 2017 to 2026: ERF200644, EOP101138, EOP101139, EOP101137. ERF204079 has 2017 to 2019 only; 2020 to 2026 is not run. ERF103442 is not run. Decimal GB from the byte reports: estimated 69.6, measured 120.5, ratio 1.731; host received 132.7. curated/vegetation_trend.parquet holds 1893 rows for 190 projects; accu-tracker load and dbt build passed; no export or upload. Details in docs/ops-log.md (two entries dated 2026-11-12) and the findings row 'M2 left-out projects (st-ff39)', commit 2adf7d1. Open, both waiting on Jarrod: a ceiling for ERF204079 2020 to 2026 (estimate 40.6 GB decimal) and whether ERF103442 runs (estimate 385.0 GB decimal, all 3 units chunked). This epic stays parked until both are settled and Jarrod confirms the done condition.
- 2026-11-14T02:14:49.888Z: Jarrod, 2026-11-14: ERF103442 is left out and this milestone closes on 190 of 191 projects once ERF204079 is finished. Design section 1 is amended (docs/plans/2026-10-30-stage-2-design.md): the run clause now reads 'the 2017 to 2026 run has finished on luminosity for 190 of the 191 projects (ERF103442 is left out)'. The Done when line in the description above keeps the old wording because the story CLI cannot edit a description. Jarrod also approved finishing ERF204079 for 2020 to 2026 with a ceiling of 60e9 B measured; that run started on luminosity at 13:13 AEDT at c38349b, same settings as the 2026-11-12 run, logs in /mnt/data/accu-tracker/logs/m2-erf204079, ops-log entry aca713f.
- 2026-11-14T04:00:08.239Z: 2026-11-14 result: the ERF204079 2020 to 2026 run on luminosity ended 14:44 AEDT, run.sh exit 0. All 7 project-years ok, no failed rows, no OOM kill. Decimal GB from the byte reports: estimated 40.8, measured 54.8 under the 60e9 B ceiling, ratio 1.343; host received 57.8. Per-call memory.peak 2.27 to 3.51 GiB under MemoryMax=4G. curated/vegetation_trend.parquet holds 1900 ok rows for 190 projects with no duplicates. accu-tracker load and dbt build passed; marts.fct_vegetation_trend has 1900 rows (ten years for each of 190 projects) and fct_vegetation_summary 190. No export or upload. Ops-log entry and findings row 'M2 ERF204079 2020 to 2026 (st-ff39)' are in commit 7625338. Against the amended done condition (design section 1, 71ef62e): the 2017 to 2026 run is finished on luminosity for 190 of the 191 projects, with ERF103442 left out; the pilot printout is in the 2026-11-05 note above and the full run followed it; the pilot's single-parcel cross-check on ERF176116 matched the stage-1 path in 10 of 10 years. Closing under closure option (b) on Jarrod's 2026-11-14 decision that this milestone closes once ERF204079 is finished.
- 2026-12-04T08:04:26.239Z: Jarrod, 2026-12-04: ERF103442 (The Goldfields Renewal Forest Regeneration, revoked 2018-02-14, 1,575,147 ha) is not measured; the decision is final, not a deferral. s2 estimate on luminosity 2026-12-04: 358.6 GiB (385 GB decimal) for 2017 to 2026 at 25 observations a year, all 3 load units chunked at 512 px (extra reads up to 4x by arithmetic), so a likely real download of 0.5 to 1.9 TB. The ACCU page already says it was left out of the Sentinel-2 run; no page change.
