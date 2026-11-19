---
id: st-fa90
title: Export offset points and the ABS WA boundary
type: feature
epic: st-7690
priority: P1
depends_on: []
touches: [AGENTS.md, README.md, data/SOURCES.md, site/README.md, site/offsets.html, src/accu_tracker/abs_states.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/export.py, src/accu_tracker/ingest.py, src/accu_tracker/preflip.py, tests/abs_service.py, tests/fixtures/abs-states/README.md, tests/fixtures/abs-states/wa-response.json, tests/test_abs_states.py, tests/test_export.py, tests/test_export_offset_map.py, tests/test_offsets_site.py, tests/test_preflip.py, tests/test_sources_notes.py]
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

## Implementation Plan

# st-fa90: offset-points, ABS WA boundary source, wa-boundary export, ABS credit

Verified in worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-fa90` (clean, HEAD 3113da4). Every pointer in the story is accurate (TABLE_SOURCES at export.py:87-100, OFFSETS_ATTRIBUTIONS at preflip.py:42-46, SourceRow columns at sources.py:13, offsets fixture pattern). Findings that shape the plan:

- Existing export files are written in EPSG:4326 via `_web_features` (pyproj op "GDA2020 to WGS 84 (2)" is a null shift, so 7844 and 4326 coordinates are identical). The new files follow the same convention: manifest records `source_crs` EPSG:7844 and `target_crs` EPSG:4326. Tests may therefore compare exported coordinates directly with stored EPSG:7844 coordinates.
- `OFFSET_LOGICALS` (export.py:105) is also used by test_offsets_site.py to compare the page's data links, so it must NOT grow. New tuple `OFFSET_MAP_LOGICALS = ("offset-points", "wa-boundary")` is added beside it and to `OPTIONAL_TABLES`.
- Raw snapshots: `store_snapshot` in `src/accu_tracker/ingest.py` handles one file per folder with checksum dedupe; extend its `Dataset` literal, `existing_checksums` and `config.Paths` with `abs-states`. Parsing of the Esri JSON uses `pyogrio.read_dataframe` as `offsets._read_pages` does (GDAL groups rings), then `expect_epsg(..., 7844)`.
- wa-boundary is only exported inside the offsets group of `run_export` (when offsets are exported), so exports without offsets are unchanged and `manifest["skipped"] == {}` assertions elsewhere stay valid. When the ABS row is missing or not true, or no raw ABS snapshot exists, only wa-boundary is skipped, with a path-free reason under `manifest["skipped"]["wa-boundary"]` and a stdout line. `accu-tracker preflip` (`check_sources`) refuses a manifest holding wa-boundary when the ABS row is not true, because the stem `wa-boundary` maps through TABLE_SOURCES.
- The ABS service is not contacted by the planner or tests. Only `state_code_2021` is assumed to exist as a field; other field names in the fixture are invented and recorded as "assumed" in the fixture README. Native CRS is requested as `outSR=7844` and the response spatialReference is asserted 7844.
- Not wired into `accu-tracker monthly`; `system/accu-tracker.service` untouched. On luminosity the wa-boundary file is skipped (with a printed reason) until Jarrod runs `accu-tracker ingest abs-states --yes` by hand.

## Steps

Batch 1 (parallel, independent files)

1. Task A, ABS states ingest. New `src/accu_tracker/abs_states.py` (constants, URL builder, validate, `ingest_abs_states`, `read_wa_boundary`); edit `src/accu_tracker/ingest.py` (Dataset, existing_checksums), `src/accu_tracker/config.py` (`abs_states_dir`, `abs_states_snapshots`, `ABS_STATES_FILENAME`), `src/accu_tracker/cli.py` (`ingest abs-states`); new `tests/abs_service.py`, `tests/fixtures/abs-states/{wa-response.json,README.md}`, `tests/test_abs_states.py`; `data/SOURCES.md` row; extra test in `tests/test_sources_notes.py`. Proves: no `--yes` gives exit 2 and no request/write; fixture-served ingest writes one raw snapshot and one manifest line; identical re-ingest writes no folder and adds a second manifest line with `created` false; bad responses (error body, wrong CRS, 0 or 2 features, wrong state code, `exceededTransferLimit`) are refused before any write; SOURCES row matches the constants so a real ingest never rewrites it.
2. Task B, ABS credit. Edit `src/accu_tracker/preflip.py` (`OFFSETS_ATTRIBUTIONS["ABS"]`), `site/offsets.html` footer, `site/README.md`; tests `tests/test_preflip.py`, `tests/test_offsets_site.py`. Proves: preflip requires the ABS string on offsets.html (missing gives one failure naming ABS), footer carries it with a CC BY 4.0 link.

Batch 2 (needs Task A)

3. Task C, export. Edit `src/accu_tracker/export.py` (TABLE_SOURCES, OFFSET_MAP_LOGICALS, points and boundary builders, skip reason, `run_export` wiring, module docstring), `tests/test_export.py` (helpers and existing set assertions), new `tests/test_export_offset_map.py`, `tests/test_preflip.py` (one wa-boundary source-gate test), `README.md`, `AGENTS.md`. Proves: manifest has `offset-points` and `wa-boundary`; one point per offset with geometry, each inside its stored polygon, properties exactly `offset_id` and `trend_class`; wa-boundary is one Polygon/MultiPolygon matching the stored EPSG:7844 boundary; the gate refuses (ExportRefused, export skip, preflip Failure) when the ABS row is not true.

Final gate, in order: ruff check src tests notebooks; ruff format --check src tests notebooks; mypy src; pytest -q.

## Implementation Notes

- 2026-11-19T12:35:31.044Z: build-flow done: ruff, mypy clean; pytest 1564 passed, 1 skipped. Committing and closing.
