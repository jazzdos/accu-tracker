---
id: st-f5e8
title: Add CEA polygons to the GeoJSON export
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-2968, st-00cd]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/export.py, tests/test_export.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 4: the map's GeoJSON includes WA CEA polygons beside project areas. Extend the export's GeoJSON step to write `cea-<sha8>.geojson` from `curated/cea.parquet` (EPSG:7844 to EPSG:4326, simplified, transformation recorded in `manifest.json` as for project areas), only when the CEA source's `redistribute_public` in `data/SOURCES.md` is `true`; otherwise skip it with a printed reason and no manifest entry. Feature properties: project id and CEA id if any. Assert source CRS with `geoframe.crs.expect_epsg`.

## Acceptance Criteria

- [ ] With the CEA source marked `redistribute_public` true, export writes the CEA GeoJSON and lists it in `manifest.json` with source CRS, target CRS, transformation and tolerance (pytest).
- [ ] With it marked false, no CEA file is written, the manifest has no CEA entry, and the output prints the reason (pytest).
- [ ] CEA coordinates lie within lon 112 to 130 and lat -36 to -13 (pytest).
- [ ] Each feature carries `project_id` (pytest).

## Implementation Notes

- 2026-11-03T05:54:56.055Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-f5e8)

- Prerequisites are merged. st-2968: `src/accu_tracker/export.py` has `_project_area_collection`, writes `project-areas-<sha8>.geojson`, and records `source_crs`, `target_crs`, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs` and `boundaries_as_of` in `manifest.json`. st-00cd: `accu_tracker.cea.curate_cea(paths)` writes `Paths.cea_parquet` (`<root>/curated/cea.parquet`, EPSG:7844). Its columns are `project_id`, `feature_index`, `geometry`, `area_ha_3577`, `as_of`, `source_crs`, `source_file` and others.
- The CEA source has no per-feature identifier (only `PROJ_ID`; `feature_index` is a synthetic, snapshot-local index; see the st-00cd rows in `docs/research/framework-findings.md`). So "CEA id if any" resolves to none, and each feature's properties are exactly `{"project_id"}`.
- The CEA source row name is `accu_tracker.cea.CEA_SOURCE` = "CER Carbon Estimation Area zips (WA plantings subset)". `data/SOURCES.md` currently has only a spike row with a different name, so it counts as "no row" and the CEA file is skipped today. The first `ingest cea` writes the real row with `redistribute_public` false.
- `src/accu_tracker/preflip.py` fails on any manifest entry whose table is not in `export.TABLE_SOURCES` (stem of the logical name, here `cea`). So `TABLE_SOURCES` must gain a `cea` entry, but `check_redistributable`'s default (used by `run_export`) must not require it, or a false CEA row would refuse the whole export. Resolution: add `cea` to `TABLE_SOURCES`, add `REQUIRED_TABLE_SOURCES` (everything except `cea`) as the default for `check_redistributable` and for the `run_export` gate. `preflip.py` then needs no change and still checks the CEA row if a `cea.geojson` entry is ever present.
- `tests/test_cea.py` shows how to get a curated CEA table offline: copy `tests/fixtures/cea/EOP100754_CEA.zip` to `<root>/raw/cea/<as_of>/EOP100754.zip` and call `curate_cea(paths)` (2 synthetic squares, EPSG:7844, inside WA). No network, no `--yes`.
- No import cycle: `cea.py` does not import `export.py`.
- CLAUDE.md requires a `docs/research/framework-findings.md` row for every framework touchpoint, and README.md describes `accu-tracker export`. Both are outside the story's `touches`, but st-2968 and st-f195 did the same, so a docs task adds them.

## Steps

1. Tests first in `tests/test_export.py` (red).
   - Extend `write_sources` with `cea: str | None = None` writing a row for `accu_tracker.cea.CEA_SOURCE`. Default None means no row, so every existing test is unchanged.
   - Add helper `seed_cea(paths)` that copies the fixture zip into the temp root's `raw/cea/2026-11-01/EOP100754.zip` and calls `curate_cea(paths)`.
   - Add helper `load_cea(paths)` that reads the `cea.geojson` manifest entry's file.
   - Tests:
     - `test_cea_written_and_listed_when_redistributable`: with cea "true" and the curated table seeded, `cli(...) == 0`. The manifest has `cea.geojson` with `file` matching `^cea-[0-9a-f]{8}\.geojson$`, sha256 equal to the file hash, `rows` equal to the feature count (2), `source_crs` "EPSG:7844", `target_crs` "EPSG:4326", a non-empty `transformation` that is not the placeholder and not `NO_TRANSFORMATION`, `simplify_tolerance` > 0, `simplify_unit` "degree", `simplify_crs` "EPSG:7844", and `cea_as_of` "2026-11-01". The other nine logical names are still present. Proves AC1.
     - `test_cea_skipped_when_not_redistributable` (parametrised: row "false", row absent): `cli(...) == 0`. No `cea-*.geojson` in `export_dir`. The manifest keys equal `LOGICAL_NAMES`. `capsys` stdout contains "cea.geojson skipped" and, for "false", "redistribute_public 'false'". Absent-row case: contains "no row". The curated parquet is not required in this case (do not seed it). Proves AC2.
     - `test_cea_coordinates_in_western_australia`: every lon/lat pair lies in 112..130 and -36..-13, and at least one point exists. Proves AC3.
     - `test_cea_features_carry_project_id`: every feature has `properties == {"project_id": "EOP100754"}`. The geometry type is Polygon or MultiPolygon, geometries are valid, and there is no `crs` member. Proves AC4.
     - `test_cea_excludes_non_wa_projects`: use `copy_warehouse` and set `staging.stg_project_state.state = 'Victoria'` for EOP100754. Export succeeds and the CEA collection has no features for it.
     - `test_cea_true_but_curated_table_missing`: cea "true", no parquet, so `run_export` raises `FileNotFoundError` matching "curate cea" and `export_dir` does not exist.
     - `test_cea_rerun_keeps_name`: two runs give the same `cea.geojson` file name and hash.
     - `test_cea_collection_rejects_wrong_crs`: write a parquet in EPSG:4326 and call `_cea_collection` directly, expecting `ValueError` (from `expect_epsg`).
     - `test_preflip_accepts_cea_entry_only_when_redistributable`: after a export with cea "true", `accu_tracker.preflip.check_sources(paths.export_dir, sources_md)` returns no failures. After rewriting the CEA row to "false" with `sources.upsert`, it returns a failure naming `cea-`.
2. Implement in `src/accu_tracker/export.py`.
   - Import `CEA_SOURCE` from `accu_tracker.cea`. Add `TABLE_SOURCES["cea"] = (CEA_SOURCE,)`. Add `REQUIRED_TABLE_SOURCES = {k: v for k, v in TABLE_SOURCES.items() if k != "cea"}`. Make it the default for `check_redistributable`, and have `run_export` call `check_redistributable(sources_md)` with that default.
   - Factor the shared tail of `_project_area_collection` into `_web_features(items, layer)`, where `items` is a list of `(properties, simplified_geometry)`. It builds the `Transformer.from_crs(7844, 4326, always_xy=True)`, applies `_polygonal`, `shapely.transform`, `set_precision`, `_polygonal` again and `orient_polygons`. It logs "project %s dropped from %s: ..." with `layer` ("project areas" or "cea") and returns `(features, description)` using `get_last_used_operation().description` or `NO_TRANSFORMATION`. `_project_area_collection` keeps its read, `expect_epsg`, dissolve and simplify steps and its "no curated boundaries" and "no curated boundary" handling. The existing project-area tests, including the caplog "B dropped" and "S dropped" checks, must stay green unchanged.
   - Add `_cea_collection(parquet_path, project_ids) -> tuple[dict, str, str]`, returning the collection, the transformation description and the latest `as_of` string. It raises `FileNotFoundError("no curated CEA at <path>; run `accu-tracker curate cea`")` when the file is absent. It reads columns `project_id`, `feature_index`, `geometry`, `as_of` with `geopandas.read_parquet`, then calls `expect_epsg(gdf.crs, SOURCE_EPSG)`. It keeps rows whose `project_id` is in `project_ids`, sorts by `project_id` then `feature_index`, and simplifies each geometry with `SIMPLIFY_TOLERANCE` and `preserve_topology=True` in EPSG:7844 before transforming. Properties are `{"project_id": ...}` only. One feature per curated polygon row, not dissolved.
   - Add `cea_skip_reason(sources_md) -> str | None`. It calls `check_redistributable(sources_md, {"cea": TABLE_SOURCES["cea"]})` and returns `"cea.geojson skipped: " + str(exc)` on `ExportRefused`, else None.
   - In `run_export`, after the existing `areas` collection and before `paths.export_dir.mkdir`: `reason = cea_skip_reason(sources_md)`. If `reason`, `print(reason)`. Otherwise build the CEA collection with the project ids from `area_attributes`, so a missing parquet raises before the export directory is created. After writing `project-areas.geojson`, when the CEA collection exists write it with `_write_json(cea, export_dir, "cea", ext="geojson")`. Then `record("cea.geojson", written, len(features))` and update the entry with `source_crs`, `target_crs`, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs` and `cea_as_of`. No manifest entry on skip.
   - Update the module docstring to describe `cea-<sha8>.geojson`, the gate and the skip.
3. Run the gate and make it green (see task prompt for exact commands). Do not touch `src/accu_tracker/cli.py`: `_export` already prints every manifest entry.
4. Docs (separate task): README.md `accu-tracker export` line mentions the optional CEA GeoJSON; a `st-f5e8` row in `docs/research/framework-findings.md`.
5. Commit on the story branch with a subject like `st-f5e8: add CEA polygons to the GeoJSON export`. The subject must not start with `story `.
