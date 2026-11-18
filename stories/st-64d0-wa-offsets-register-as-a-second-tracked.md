---
id: st-64d0
title: WA offsets register as a second tracked register (local first)
type: epic
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-11-15
updated: 2026-11-18
parked_complexity: routine
---
## Description

The Western Australian Offsets Register becomes a second register beside the ACCU register: a monthly snapshot, a type-2 change history per offset, Sentinel-2 NDVI trends on land-based offset sites, a table of overlaps with ACCU project areas, and a GeoPackage for a desktop GIS. Jarrod approved the design on 2026-11-15. The design is `docs/plans/2026-11-15-offsets-register-design.md`; read it before any child story.

The stage is local first. Nothing about offsets is exported, uploaded or shown on the site. The offsets row in `data/SOURCES.md` has `redistribute_public` false and only Jarrod changes it.

Source: layer 58, `Offsets Register - Offsets (DWER-078)`, of `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer`. Polygons in EPSG:7844. On 2026-11-15 it held 1,813 polygon rows, 557 offset IDs, 380 projects. The key is the Offset ID (`o_id`). Each offset belongs to one project. Every attribute except `objectid` and `id` is text, and attributes repeat on every polygon row of an offset. The row `id` and `objectid` values are regenerated and are not keys.

Order of work: licence note and source row; fixture; ingest; curation; staging; history; area and change tables; monthly steps; first real fetch and profile; NDVI loader; NDVI summary; NDVI run; overlap table; GeoPackage; monthly unit.

Steps that need Jarrod's say-so each time: the first real fetch from the WA service, the Sentinel-2 download, any change to `redistribute_public`, any edit of the monthly unit on luminosity (ops-log entry first), and any push of main.

Standing rules for every child story: tests use no network and install nothing; agents never install packages; docs, comments and messages are flat factual prose with no em dashes; vectors are stored in EPSG:7844 and every area uses EPSG:3577, both asserted with `geoframe.crs.expect_epsg`; a geospatial-framework touchpoint goes in `docs/research/framework-findings.md` in the same story; the existing ACCU tests pass unchanged.

## Questions

- 2026-11-15T00:49:22.267Z: Container epic with no agent-implementable work of its own: its 15 child stories are worked separately. It follows the closure option Jarrod chose for the earlier epics on 2026-11-12 (option b): it stays parked until every child story is done and Jarrod confirms, then a worker closes it with --allow-empty. Parked at filing on 2026-11-15 so no worker claims it.

## Implementation Notes

- 2026-11-18T11:15:13.009Z: 2026-11-18: all 16 child stories are done (last: st-ab3d, st-7964 not a child; st-608a and st-ab3d merged today). Jarrod confirmed closure on 2026-11-18 ('push and close epic'), per the closure option of 2026-11-12 (option b): a worker closes it with --allow-empty.

## Implementation Plan

Container epic with no code of its own. Close it with `story done st-64d0 --allow-empty` after checking that every child story on the board is done (16 of 16 on 2026-11-18) and recording Jarrod's confirmation of 2026-11-18, per the closure option chosen on 2026-11-12 (option b). No files change and no commit is made on the story branch.
