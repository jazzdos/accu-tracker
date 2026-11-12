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
updated: 2026-11-03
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

Verified in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-236f: data/SOURCES.md has 3 rows (register, project areas, CEA spike) and no DEA row. `export.DEA_S2_SOURCE = "DEA Sentinel-2 ARD (Geoscience Australia)"` and `TABLE_SOURCES["trend"] = (AREAS_SOURCE, DEA_S2_SOURCE)` exist in src/accu_tracker/export.py; `check_redistributable(sources_md, tables)` raises ExportRefused for a missing row or non-true redistribute_public. s2_trend.py uses `dea.SENTINEL2_COLLECTIONS` on the EPSG:3577 10 m grid. Existing tests (tests/test_sources_notes.py, tests/test_cea.py) already read the repo's data/SOURCES.md by path via `Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"`. No prerequisite is missing; the story is implementable as specified.

1. RED: edit tests/test_sources.py. Add imports `from accu_tracker import export` and a module constant `REPO_SOURCES = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"`. Add two tests:
   - `test_repo_sources_has_the_dea_sentinel2_row`: asserts `export.DEA_S2_SOURCE in [r.source for r in read_rows(REPO_SOURCES)]`; also assert the row's redistribute_public is "true", url starts with https://, fetch_date matches 2026-11-03, checksum starts with "n/a", crs mentions 3577, and licence contains "Creative Commons Attribution 4.0". Proves the AC row exists with each required column.
   - `test_repo_sources_lets_the_trend_table_export`: calls `export.check_redistributable(REPO_SOURCES, {"trend": export.TABLE_SOURCES["trend"]})` and expects no exception. Proves the trend table is not refused with the repo manifest.
   Run `uv run pytest tests/test_sources.py -q` (or the repo's runner) and confirm both fail (ExportRefused / missing row).
2. GREEN: append one row to the table in data/SOURCES.md, directly after the CEA spike row and before the blank line and "Fixture note" paragraph. No `|` characters inside cells. Cells: Source `DEA Sentinel-2 ARD (Geoscience Australia)`; URL `https://explorer.dea.ga.gov.au/stac`; Licence `Creative Commons Attribution 4.0 International Licence`; Fetch date `2026-11-03`; Checksum `n/a (streamed COG reads via STAC; no single downloaded file to hash)`; CRS `EPSG:3577 grid at 10 m (items in UTM zones, loaded onto EPSG:3577)`; redistribute_public `true`; Notes: collections ga_s2am_ard_3, ga_s2bm_ard_3, ga_s2cm_ard_3 (geoframe.dea SENTINEL2_COLLECTIONS, loaded by src/accu_tracker/s2_trend.py, feeds marts.fct_vegetation_trend); licence and attribution quoted from the DEA product pages https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-nbart-sentinel-2a-msi/ and https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/ (fetched 2026-11-03), licence as published: 'Creative Commons Attribution 4.0 International Licence'; attribution as published under 'License and copyright': '© Commonwealth of Australia (Geoscience Australia).'; fetch date is the date the terms were read, the imagery itself is streamed by the stage-1 run and not downloaded. Do not invent any other terms.
3. Re-run `uv run pytest tests/test_sources.py tests/test_sources_notes.py tests/test_export.py tests/test_preflip.py -q`, then the full suite and the repo's lint/type gates (ruff, mypy or whatever AGENTS.md lists) and confirm they pass. Commit.

## Implementation Notes

- 2026-11-02T15:45:42.178Z: Jarrod (2026-11-02), answering the park question: 'Just run what you can in this session.' The implementer may make one small read of DEA's published terms pages for Sentinel-2 ARD (plain HTML, no data files) to quote the licence and attribution, if the host is reachable from this cloud session; if it is blocked, park again with the exact error.
- 2026-11-03T03:35:25.680Z: 2026-11-03 terms read from lux, where the DEA hosts answer (the cloud session got 403), under Jarrod's allowance of one small read of plain HTML. Product pages: https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-nbart-sentinel-2a-msi/ and https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/ (fetched 2026-11-03). Licence as published: 'Creative Commons Attribution 4.0 International Licence'. Attribution as published under 'License and copyright': '© Commonwealth of Australia (Geoscience Australia).' No further network read is needed; use these strings.

## Questions

- 2026-11-02T13:25:28.622Z: May the implementer make one small read of DEA's published terms for Sentinel-2 ARD (the product page on docs.dea.ga.gov.au and the DEA licence/attribution page, plain HTML only, no data files), or will you paste the exact licence and attribution wording to quote? The acceptance criteria require the licence and attribution to be quoted from DEA's published terms and cited in Notes. Nothing in this worktree or in /home/user/geospatial-framework holds that wording. The framework's data/SOURCES.md only says 'CC BY 4.0, Geoscience Australia' with no quoted attribution line or terms URL, and I cannot write a quote from memory without inferring it. The metered-connection rule in CLAUDE.md forbids any fetch without your say-so. Everything else is ready to implement. Add a row to data/SOURCES.md with Source exactly 'DEA Sentinel-2 ARD (Geoscience Australia)', URL https://explorer.dea.ga.gov.au/stac, collections ga_s2am_ard_3, ga_s2bm_ard_3 and ga_s2cm_ard_3, fetch date, checksum 'n/a' with the streamed-COG reason, CRS 'EPSG:3577 grid at 10 m (items in UTM zones, loaded onto EPSG:3577)' and redistribute_public true. Add two tests to tests/test_sources.py: one asserting read_rows(repo data/SOURCES.md) has a row whose source equals export.DEA_S2_SOURCE, and one asserting export.check_redistributable(repo data/SOURCES.md, {'trend': TABLE_SOURCES['trend']}) raises nothing.
- 2026-11-02T16:49:24.419Z: The DEA terms pages cannot be read from this cloud session. Jarrod's 2026-11-02 note allowed one small read of DEA's published Sentinel-2 ARD terms and said to park again with the exact error if the host is blocked. From /home/user/accu-tracker/.worktrees/st-236f, `curl -I https://docs.dea.ga.gov.au/` returned `curl: (56) CONNECT tunnel failed, response 403`. www.dea.ga.gov.au, knowledge.dea.ga.gov.au and www.ga.gov.au/copyright gave curl exit 000, presumably the same egress block. This is the proxy's policy denial, so retrying will not change it. The acceptance criteria require licence and attribution wording quoted from DEA's published terms and cited in Notes. Nothing in the worktree or in /home/user/geospatial-framework holds that wording. The framework's data/SOURCES.md says only 'CC BY 4.0, Geoscience Australia'. Which do you want: (a) paste the exact licence and attribution wording and the terms URL for the DEA Sentinel-2 ARD product (ga_s2am_ard_3, ga_s2bm_ard_3, ga_s2cm_ard_3) so it can be quoted, or (b) allow docs.dea.ga.gov.au (and the DEA licence/attribution page host) through the session's network policy so the implementer can do the single plain-HTML read? The rest is ready and needs no other input. It adds one row to data/SOURCES.md with Source exactly 'DEA Sentinel-2 ARD (Geoscience Australia)' (export.DEA_S2_SOURCE), URL https://explorer.dea.ga.gov.au/stac, the three collections, checksum 'n/a' with the streamed-COG reason, CRS 'EPSG:3577 grid at 10 m (items in UTM zones, loaded onto EPSG:3577)' and redistribute_public true. It also adds two tests to tests/test_sources.py: one asserts the repo's data/SOURCES.md has a row whose source equals export.DEA_S2_SOURCE, and one asserts export.check_redistributable(repo data/SOURCES.md, {'trend': TABLE_SOURCES['trend']}) raises nothing.
