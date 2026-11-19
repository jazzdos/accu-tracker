---
id: st-fa90
title: Export offset points and the ABS WA boundary
type: feature
epic: st-7690
priority: P1
depends_on: []
touches: [src/accu_tracker/**, data/SOURCES.md, site/offsets.html, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 3 of the offsets page v2 epic. Design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 2, "New export files".

1. `offset-points`: one point per offset, `ST_PointOnSurface` of the stored polygon (EPSG:7844; assert with `geoframe.crs.expect_epsg`), properties `offset_id` and `trend_class`, as a GeoJSON export file with its own manifest key. Offsets without geometry get no point.
2. ABS WA boundary as a new source: ingest the ABS ASGS 2021 states generalised layer (`https://geo.abs.gov.au/arcgis/rest/services/ASGS2021/STE/MapServer/1`, `state_code_2021 = '5'`) as a raw snapshot under the data root with a manifest line in `manifest/fetches.jsonl` (fields per AGENTS.md "Rules"), behind `--yes` like every downloading command. The service's copyright text states "Creative Commons Attribution 4.0 International (CC BY 4.0)"; record it in a new `data/SOURCES.md` row (columns per `src/accu_tracker/sources.py:13`, CRS as the service gives it, `redistribute_public` true) in this story. Store it in EPSG:7844.
3. `wa-boundary`: export the WA polygon as a GeoJSON file with its manifest key and a `TABLE_SOURCES` mapping (`src/accu_tracker/export.py:87-100`) to the new source row, so the existing source gate applies.
4. Add the ABS credit string to `OFFSETS_ATTRIBUTIONS` (`src/accu_tracker/preflip.py:42-46`) and the footer `#credits` of `site/offsets.html`, worded as the ABS asks for CC BY 4.0 attribution (for example "Based on Australian Bureau of Statistics data (CC BY 4.0)"); the footer test in `tests/test_offsets_site.py` changes with it.

Tests must not touch the network: add a small fixture in the service's response shape under `tests/fixtures/` (the offsets fixture under `tests/fixtures/offsets/` is the pattern). Do not wire the boundary into `accu-tracker monthly`; the boundary changes rarely and is ingested by hand. Do not change `system/accu-tracker.service`.

## Acceptance Criteria

- [ ] `accu-tracker ingest abs-states` (or the name the planner picks) without `--yes` exits 2 and downloads nothing; with a fixture-served response and `--yes` it writes a raw snapshot and one manifest line
- [ ] A re-ingest with an identical checksum writes no new snapshot folder (append-only rule)
- [ ] `data/SOURCES.md` has an ABS ASGS 2021 states row with the dataset URL, CC BY 4.0, CRS and `redistribute_public` true; tests/test_sources*.py pass
- [ ] The fixture export manifest has `offset-points` and `wa-boundary` entries; a test asserts every point lies inside its offset polygon and every offset with geometry has exactly one point
- [ ] A test asserts `wa-boundary` holds one polygon or multipolygon in EPSG:7844 coordinates and is refused by the source gate when its row's `redistribute_public` is not true
- [ ] `accu-tracker preflip` lists the ABS string as required for offsets.html and `site/offsets.html` carries it; preflip and footer tests pass
- [ ] pytest -q passes
