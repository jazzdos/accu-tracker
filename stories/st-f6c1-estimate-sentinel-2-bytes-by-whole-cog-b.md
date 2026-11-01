---
id: st-f6c1
title: Estimate Sentinel-2 bytes by whole COG blocks per load unit
type: feature
epic: st-674b
priority: P1
depends_on: [st-db11]
touches: [src/accu_tracker/budget.py, src/accu_tracker/cli.py, tests/test_budget.py, tests/test_cli.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3: `s2 estimate` sums load-unit bounding boxes rounded up to whole COG blocks, and the default cap becomes 1 TB. Today `src/accu_tracker/budget.py` estimates from bounding-box pixels (`bbox_pixels`, `estimate_bytes`, `DEFAULT_CAP_GB = 10.0`) per project.

Change: estimate per load unit; round each unit's EPSG:3577 bounding box out to whole blocks of a configurable block size in pixels (`--block-size`, default 512 until the pilot confirms DEA's real value) on the 10 m grid aligned to the grid origin; bytes = blocks x block pixels x observations x `BYTES_PER_PIXEL_OBS` x years. Default cap 1000 GB. Print the block size and cap with the estimate. The figure stays approximate: DEA files are UTM-tiled while the estimate uses the EPSG:3577 grid (say so in the printed output).

Pointers: `budget.py`, `_s2` and `build_parser` in `src/accu_tracker/cli.py`, `tests/test_budget.py`; load units come from the load-unit module.

## Acceptance Criteria

- [ ] A unit whose box lies inside one block counts exactly one block (pytest).
- [ ] A unit whose box crosses one block edge counts two blocks; one crossing a corner counts four (pytest).
- [ ] The project total equals the sum over its units (pytest).
- [ ] `DEFAULT_CAP_GB` is 1000 and `accu-tracker s2 estimate --help` shows `--block-size` (pytest).
- [ ] `s2 estimate` output names the block size, the cap and the approximation note (pytest on captured output).
- [ ] An estimate above the cap still refuses `s2 run` as before (pytest).
