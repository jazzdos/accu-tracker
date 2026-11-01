---
id: st-4b40
title: Print measured bytes and block size beside the estimate in s2 runs
type: feature
epic: st-674b
priority: P2
complexity: hard
depends_on: [st-f477, st-f6c1]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/test_s2_trend.py, tests/test_budget.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3: the 20-project stratified pilot runs first on luminosity and prints measured bytes beside the estimate; Jarrod approves that printout before the full run (`s2 run --full --yes`). The DEA COG block size is also confirmed on the first item before the full run.

Change: during `s2 run` (pilot and full), measure bytes actually read over the network and print, per project and in total, estimated bytes, measured bytes and their ratio; also print the block size read from the first item's COG header next to the configured `--block-size`. The env has GDAL 3.13 Python bindings, whose network statistics (`CPL_VSIL_NETWORK_STATS_ENABLED=YES`, `gdal.NetworkStatsReset`, `gdal.NetworkStatsGetAsSerializedJSON`) are the first candidate; psutil is also present. Confirm the counter sees the reads odc-stac makes through rasterio. Do not install anything.

Tests are offline: inject the counter and the block-size reader.

## Acceptance Criteria

- [ ] With an injected counter reporting fixed byte totals, `s2 run --sample` output shows estimated, measured and ratio per project and a total line (pytest).
- [ ] With an injected block-size reader returning 1024 while `--block-size 512` is configured, the output flags the mismatch on one line (pytest).
- [ ] The measured-bytes report is also written as CSV under `<data root>/reports/` with one row per project (pytest).
- [ ] The story notes state which counter was chosen and how it was confirmed to see rasterio reads (a short manual check against one public COG, recorded with the bytes seen).
