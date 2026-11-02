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
updated: 2026-11-02
parked_complexity: routine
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

- 2026-11-02T15:45:42.178Z: Jarrod (2026-11-02), answering the park question: 'Just run what you can in this session.' The implementer may make one small read of DEA's published terms pages for Sentinel-2 ARD (plain HTML, no data files) to quote the licence and attribution, if the host is reachable from this cloud session; if it is blocked, park again with the exact error.

## Questions

- 2026-11-02T13:25:28.622Z: May the implementer make one small read of DEA's published terms for Sentinel-2 ARD (the product page on docs.dea.ga.gov.au and the DEA licence/attribution page, plain HTML only, no data files), or will you paste the exact licence and attribution wording to quote? The acceptance criteria require the licence and attribution to be quoted from DEA's published terms and cited in Notes. Nothing in this worktree or in /home/user/geospatial-framework holds that wording. The framework's data/SOURCES.md only says 'CC BY 4.0, Geoscience Australia' with no quoted attribution line or terms URL, and I cannot write a quote from memory without inferring it. The metered-connection rule in CLAUDE.md forbids any fetch without your say-so. Everything else is ready to implement. Add a row to data/SOURCES.md with Source exactly 'DEA Sentinel-2 ARD (Geoscience Australia)', URL https://explorer.dea.ga.gov.au/stac, collections ga_s2am_ard_3, ga_s2bm_ard_3 and ga_s2cm_ard_3, fetch date, checksum 'n/a' with the streamed-COG reason, CRS 'EPSG:3577 grid at 10 m (items in UTM zones, loaded onto EPSG:3577)' and redistribute_public true. Add two tests to tests/test_sources.py: one asserting read_rows(repo data/SOURCES.md) has a row whose source equals export.DEA_S2_SOURCE, and one asserting export.check_redistributable(repo data/SOURCES.md, {'trend': TABLE_SOURCES['trend']}) raises nothing.
- 2026-11-02T16:49:24.419Z: The DEA terms pages cannot be read from this cloud session. Jarrod's 2026-11-02 note allowed one small read of DEA's published Sentinel-2 ARD terms and said to park again with the exact error if the host is blocked. From /home/user/accu-tracker/.worktrees/st-236f, `curl -I https://docs.dea.ga.gov.au/` returned `curl: (56) CONNECT tunnel failed, response 403`. www.dea.ga.gov.au, knowledge.dea.ga.gov.au and www.ga.gov.au/copyright gave curl exit 000, presumably the same egress block. This is the proxy's policy denial, so retrying will not change it. The acceptance criteria require licence and attribution wording quoted from DEA's published terms and cited in Notes. Nothing in the worktree or in /home/user/geospatial-framework holds that wording. The framework's data/SOURCES.md says only 'CC BY 4.0, Geoscience Australia'. Which do you want: (a) paste the exact licence and attribution wording and the terms URL for the DEA Sentinel-2 ARD product (ga_s2am_ard_3, ga_s2bm_ard_3, ga_s2cm_ard_3) so it can be quoted, or (b) allow docs.dea.ga.gov.au (and the DEA licence/attribution page host) through the session's network policy so the implementer can do the single plain-HTML read? The rest is ready and needs no other input. It adds one row to data/SOURCES.md with Source exactly 'DEA Sentinel-2 ARD (Geoscience Australia)' (export.DEA_S2_SOURCE), URL https://explorer.dea.ga.gov.au/stac, the three collections, checksum 'n/a' with the streamed-COG reason, CRS 'EPSG:3577 grid at 10 m (items in UTM zones, loaded onto EPSG:3577)' and redistribute_public true. It also adds two tests to tests/test_sources.py: one asserts the repo's data/SOURCES.md has a row whose source equals export.DEA_S2_SOURCE, and one asserts export.check_redistributable(repo data/SOURCES.md, {'trend': TABLE_SOURCES['trend']}) raises nothing.
