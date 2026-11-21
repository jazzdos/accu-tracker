---
id: st-7690
title: "Offsets page v2: verifiable trend map"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-19
updated: 2026-11-21
parked_complexity: routine
---
## Description

Epic for v2 of the WA offsets page (`site/offsets.html`, `site/offsets.js`). Design: `docs/plans/2026-11-19-offsets-map-v2-design.md`, approved by Jarrod on 2026-11-19 with option A (significance classes). Review plan and decision sheet: `docs/plans/2026-11-19-offsets-map-review-plan.md`.

Shared context:
- Purpose (D1): education and a proof of concept for Jarrod; a verifiable data visualisation at a professional standard. Every figure on the page traces to a published file and can be recomputed.
- Trend classes (design section 2): rising and falling need at least 4 fitted years and Mann-Kendall p < 0.10, direction from the Theil-Sen slope; `no_clear_trend` for 4 or more years with p >= 0.10; `not_tested` below 4 years or not measured. The 0.005 slope cut-off no longer sets the class.
- Map stays on the pinned ArcGIS Maps SDK 5.1.27, view WKID 3857. Vectors stored in EPSG:7844, areas in EPSG:3577 (AGENTS.md).
- Unpublished register fields (proponent, project_name, project_number) never go into git, a shareable screenshot or the site. Never export a dataset whose `redistribute_public` is not true.
- A new dataset gets its `data/SOURCES.md` row, footer credit and `OFFSETS_ATTRIBUTIONS` entry (`src/accu_tracker/preflip.py:42`) in the story that first uses it.
- Existing offsets tests (`tests/test_offsets_site.py`) pin the current map: four SDK modules, one layer, fixed `OFFSET_PAGE_IDS`, `popupEnabled` false, layer props exactly `offset_id` and `trend_class`. Each story updates the tests its change touches.
- Any change to `--offsets` in `system/accu-tracker.service` on luminosity needs Jarrod's approval and an ops-log entry first. None is planned here.

## Questions

- 2026-11-21T07:37:41.942Z: Epic st-7690 has all seven child stories done (st-c610, st-26c2, st-fa90, st-48a2, st-c2bf, st-832b, st-062f), and the v2 page was deployed with the 2026-11-20 push (ops-log entry of 2026-11-20). Design section 6 calls the page good when V1, V2, V3 and V5 pass; V1 needs your hand check of 20 offsets and V5 needs your QGIS labels, both tracked under epic st-e01d. Options: (a) a worker closes this epic now with --allow-empty, leaving V1 and V5 to st-e01d; (b) keep it parked until V1 and V5 pass, then close it on your confirmation. Which?

## Implementation Notes

- 2026-11-21T15:02:09.561Z: Jarrod, 2026-11-21: closure option (a), the worker's recommended answer. A worker closes this epic now with --allow-empty: all seven child stories are done and the v2 page was deployed with the 2026-11-20 push. V1 and V5, the checks that still need his hand check and QGIS labels, stay tracked under epic st-e01d.
