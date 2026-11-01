---
id: st-236f
title: Add the DEA Sentinel-2 ARD row to data/SOURCES.md
type: chore
priority: P2
depends_on: [st-9b9f]
discovered_from: st-9b9f
touches: [data/SOURCES.md, tests/test_sources.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---

## Description

data/SOURCES.md has no row for DEA Sentinel-2 ARD (the geoframe.dea SENTINEL2_COLLECTIONS that src/accu_tracker/s2_trend.py loads), although marts.fct_vegetation_trend derives from it; AGENTS.md requires a row per dataset. accu-tracker export (st-9b9f) declares the trend table's sources as the project-areas source plus export.DEA_S2_SOURCE ('DEA Sentinel-2 ARD (Geoscience Australia)'), so on real data export refuses the trend table until this row exists with redistribute_public true. Out of scope for st-9b9f because the row's licence, attribution and terms must be taken from DEA's published terms, not inferred. No download: the row describes data already streamed by the stage-1 run; the checksum column may read n/a with the reason (streamed COG reads, no single file).

## Acceptance Criteria

- [ ] data/SOURCES.md has a row whose Source equals accu_tracker.export.DEA_S2_SOURCE
- [ ] with URL
- [ ] licence and attribution quoted from DEA's published terms (cited in Notes)
- [ ] fetch date
- [ ] checksum or n/a with reason
- [ ] CRS
- [ ] and redistribute_public
- [ ] A pytest asserts that data/SOURCES.md has a row whose Source equals export.DEA_S2_SOURCE
- [ ] With the repo's data/SOURCES.md
- [ ] export.check_redistributable raises no error for the trend table when the DEA row's redistribute_public is true (pytest)

## Implementation Plan

## Implementation Notes

## Questions
