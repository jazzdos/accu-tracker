---
id: st-b15f
title: Add a ring extent around offsets to s2 estimate
type: feature
epic: st-e01d
priority: P3
complexity: hard
depends_on: [st-26c2]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/cli.py, src/accu_tracker/budget.py, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-20
parked_complexity: hard
---
## Description

V4 of the offsets validity epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6). Compare each offset's NDVI trend with a ring around it, so a regional greening or drying signal can be told apart from change at the site.

Add the ring as a new measurement extent beside `EXTENT_OFFSET_SITE` (`src/accu_tracker/s2_trend.py:94`): the area between the site polygon and a buffer of it, buffered in EPSG:3577, minus every other offset polygon. Build the geometry in `load_offset_subset` (`s2_trend.py:450-489`). Pick the ring width with Jarrod at the start (park the story with the question; suggest 500 m). Extend `accu-tracker s2 estimate --subject offsets` (`cli.py:224-285`, `_s2` at `cli.py:567-610`) to include the ring extent, so the estimate prints projects, load units, blocks and GiB with and without the ring. The estimate reads local data only and downloads nothing.

Do not run `accu-tracker s2 run`. After the estimate, park the story with the printed estimate from luminosity (run by Jarrod or with Jarrod's say-so) and the question whether to run it. Nothing about V4 shows on the page until it has run.

## Acceptance Criteria

- [ ] A test builds ring geometry for fixture offsets and asserts each ring is in EPSG:3577 while built, excludes its own and other offset polygons, and has the agreed width within 1 m
- [ ] `accu-tracker s2 estimate --subject offsets --sample N` on the fixture prints separate site and ring lines; a test asserts both and that no network call is made
- [ ] The extent name is stored with results so ring rows can never be read as site rows; a test asserts the site summary ignores ring rows
- [ ] The story is parked with the estimate and the run question before any download
- [ ] pytest -q passes

## Questions

- 2026-11-19T22:16:42.264Z: V4 ring width: how wide should the ring around each offset be (buffered in EPSG:3577, minus every other offset polygon)? The design suggests 500 m. Other options: 250 m (tighter, closer to the site's conditions, fewer pixels for small sites) or 1 km (more pixels, more mixed land use). After the width is set the story builds the ring extent and the s2 estimate, then parks again with the estimate for your run decision; nothing downloads.

## Implementation Notes

- 2026-11-20T01:19:41.059Z: Jarrod, 2026-11-20: ring width 500 m, approved. Build the ring extent and the s2 estimate at 500 m, then park again with the printed estimate and the run question; nothing downloads.
