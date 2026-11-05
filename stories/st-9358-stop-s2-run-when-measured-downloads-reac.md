---
id: st-9358
title: Stop s2 run when measured downloads reach --cap-gb
type: bug
priority: P1
complexity: hard
depends_on: [st-7b5a]
discovered_from: st-674b
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/cli.py, tests/test_s2_trend.py, tests/test_cli.py, system/README.md]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

The --cap-gb option only compares the estimate with the cap before the run starts (_s2 in src/accu_tracker/cli.py, the estimate.over_cap branch). Once running nothing limits bytes, so an estimate that is wrong by a factor (the block size was unconfirmed for this reason) downloads past the cap. The pilot on 2026-11-05 needed a stand-in watcher that counts all traffic on the host, including unrelated qBittorrent and Jellyfin traffic, so it trips early and cannot be trusted for a run of 500 GB or more. s2 run already measures the right thing: Metering.counter is gdal_network_counter, cumulative GDAL network bytes, which its docstring says to read between loads and not during one. Design: pass the cap into run() and read the counter after each project-year in the list comprehension over pending years in run(). When measured bytes since the run started reach the cap, finish no further project-years, persist the rows for the years already finished in the current project so those bytes are not paid for twice, record that project in the byte report with the years it finished, close the report, and exit non-zero with a code distinct from the existing refusal code 2 (use 3). Convert the cap with the same cap_gb * 1024**3 that budget.estimate uses, so the two checks agree. Stated limits, to be documented: the cap applies per invocation and a rerun starts a fresh count; it counts GDAL raster bytes only and not STAC searches; a project-year in flight finishes, so a run can overshoot by up to one project-year. A run with no metering has no cap, as library callers and most tests do today. Out of scope: whole-host traffic counting, chunked loading, and removing the pilot scripts under logs/m2-pilot on luminosity. The pilot on luminosity uses the old code and must not be pulled onto this until it ends. Depends on the atomic write story because both change the same part of run().

## Acceptance Criteria

- [ ] A pytest with a fake byte counter shows run stops before the next project-year once measured bytes reach the cap
- [ ] After that stop the results file holds the project-years already finished including those of the partly finished project
- [ ] A rerun after the stop loads only project-years not yet finished and never reloads a finished one
- [ ] A CLI pytest shows s2 run exits 3 on reaching the cap and prints the measured bytes and the cap and the count of project-years not started
- [ ] The measured-bytes CSV and the total line are still written after a cap stop
- [ ] A pytest shows a run that stays under the cap keeps exit 0 and writes the same rows as before
- [ ] A pytest shows --retry-failed obeys the cap
- [ ] The --cap-gb help text and system/README.md state the cap is per invocation and counts GDAL raster bytes and may overshoot by one project-year

## Implementation Plan

## Implementation Notes

## Questions
