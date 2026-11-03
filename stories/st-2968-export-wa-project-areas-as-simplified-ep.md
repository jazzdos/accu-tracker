---
id: st-2968
title: Export WA project areas as simplified EPSG:4326 GeoJSON
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-9b9f]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/export.py, src/accu_tracker/upload.py, tests/test_export.py, tests/test_upload.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 4: the export includes a simplified GeoJSON of WA project areas for the map, reprojected from EPSG:7844 to EPSG:4326 with the transformation recorded.

Change: export writes `project-areas-<sha8>.geojson` (WA projects only, dissolved per project, simplified with a stated tolerance) and lists it in `manifest.json` with source CRS, target CRS, the pyproj transformation description used, and the simplify tolerance and units. Properties per feature: project id, name, method family, and the change flag the map colours by (changed this month, per the changes export). Assert the source CRS with `geoframe.crs.expect_epsg`. GeoJSON (RFC 7946) carries no `crs` member. The project-areas source must be `redistribute_public` true (same refusal rule as the rest of export). CEA polygons are added by a separate story.

## Acceptance Criteria

- [ ] The GeoJSON written from the fixture contains only WA projects, one feature per project (pytest).
- [ ] All coordinates lie within lon 112 to 130 and lat -36 to -13 (pytest).
- [ ] `manifest.json` records `source_crs` EPSG:7844, `target_crs` EPSG:4326, a non-empty transformation description and the simplify tolerance with units (pytest).
- [ ] Each feature has the properties project id, name, method family and change flag (pytest).
- [ ] The file has no `crs` member and parses with `json.load` (pytest).

## Implementation Notes

- 2026-11-02T12:35:26.469Z: Scope decisions by Jarrod (2026-11-02): (1) This story also changes src/accu_tracker/upload.py and tests/test_upload.py. upload.FILE_NAME only matches -<sha8>.(json|parquet) and CONTENT_TYPES has no .geojson, so once manifest.json lists project-areas-<sha8>.geojson, accu-tracker upload refuses the whole export (UploadError). Add geojson to the FILE_NAME extensions and '.geojson': 'application/geo+json' to CONTENT_TYPES, with a test. (2) Add this story's row to docs/research/framework-findings.md for its geoframe touchpoints (expect_epsg and any other geoframe helper used), as CLAUDE.md requires. Do not change src/accu_tracker/cli.py, ingest.py, cea.py or load_units.py.

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-2968)

- st-9b9f is merged: `src/accu_tracker/export.py` has `run_export`, `TABLE_SOURCES`, `check_redistributable`, `_install`, `_write_json` (extension hard-coded to json), and the manifest `files` map keyed by logical name (`trend.parquet`, `summary.json`, ...), each entry `{file, sha256, rows, as_of, generated_at}`.
- The warehouse has no geometry: `load.load_boundaries` selects `* exclude (geometry)`. Geometry lives only in `<data root>/curated/boundaries/<as_of>.parquet` (GeoParquet, EPSG:7844, written by `boundaries.curate`; `Paths.boundaries_parquet(as_of)`). So export must read that parquet with geopandas and join attributes from DuckDB.
- Useful marts: `marts.fct_project_area` (project_id, boundary_as_of, method_family), `marts.dim_project` (is_current, project_name), `marts.fct_register_changes` (one row per project new/changed/removed at the latest as_of), `staging.stg_project_state` (project_id, state; `summary` already defines WA as `state = 'Western Australia'`).
- Fixture (tests/fixtures): 5 boundaries, all WA, project ids EOP100754, ERF101309, ERF101339, ERF101365, ERF101373, boundary as_of 2026-09-17. Of these only ERF101339 is in `fct_register_changes` (revoked), so the change flag is True for it and False for the other four.
- In tests/test_export.py the `paths` fixture is `Paths(root=tmp_path, duckdb_override=warehouse.duckdb)`; the tmp root has no curated boundaries, so the fixture must copy `warehouse.boundaries_curated` into `tmp_path/curated/boundaries`.
- tests/test_export.py currently asserts `LOGICAL_NAMES` equals the manifest keys and 5 files ending `.json` (`.geojson` does not end with `.json`, so that count stays 5), 4 `.parquet`.
- upload.py: `CONTENT_TYPES` lacks `.geojson` and `FILE_NAME` accepts only `json|parquet`, so a geojson manifest entry makes `_validate` raise UploadError. tests/test_upload.py has its own `CONTENT_TYPES` dict and `SPECS` list that build a synthetic export.
- Env: use `conda activate accu-tracker` (env at /root/.local/share/mamba/envs/accu-tracker: shapely 2.2.0, geopandas 1.2.0, pyproj 3.8.0, geoframe available). Install nothing, download nothing. `.gitignore` ignores `*.geojson`; the export writes only under the data root, never into the repo.
- Do not touch cli.py, ingest.py, cea.py, load_units.py (scope decision). cli.py `main` already maps ValueError/FileNotFoundError to exit 1, so new errors need no CLI change.

## Design decisions

- Logical name `project-areas.geojson`; file `project-areas-<sha8>.geojson` through the existing `_install` (sha256 of bytes), deterministic bytes (features sorted by project_id, `_json_bytes` sorted keys and compact separators) so a rerun keeps the name.
- Population: current projects with `state = 'Western Australia'` in `stg_project_state` (same definition as `summary.wa_projects`, so multi-state projects that include WA are in) that have a polygon in the latest boundaries. Dissolve per project: `geometry.groupby(project_id).union_all()` (defensive; the source enforces unique PROJ_ID).
- Pipeline per geometry: assert source CRS with `geoframe.crs.expect_epsg(gdf.crs, 7844)` -> dissolve -> `simplify(0.0001, preserve_topology=True)` in EPSG:7844 degrees (about 11 m; constants `SIMPLIFY_TOLERANCE = 0.0001`, `SIMPLIFY_UNIT = "degree"`) -> reproject with one explicit `pyproj.Transformer.from_crs(7844, 4326, always_xy=True)` applied via `shapely.transform`/`shapely.ops.transform`, so the recorded description is the transformation really used (do not use `to_crs` and describe a different transformer) -> round to 1e-6 degrees with `shapely.set_precision(geom, 1e-6)` -> `shapely.orient_polygons(geom, exterior_cw=False)` (RFC 7946 right-hand rule). Assert target with `expect_epsg(CRS.from_epsg(4326), 4326)`. No `crs` member in the FeatureCollection (RFC 7946).
- Feature properties: `project_id`, `name` (dim_project.project_name), `method_family` (fct_project_area.method_family), `changed` (bool: project_id is in `marts.fct_register_changes`, i.e. changed this month per the changes export). Keep exactly these four.
- Manifest entry for `project-areas.geojson`: the usual keys (`rows` = feature count) plus `source_crs: "EPSG:7844"`, `target_crs: "EPSG:4326"`, `transformation` (the `Transformer.description`, non-empty), `simplify_tolerance: 0.0001`, `simplify_unit: "degree"`, `simplify_crs: "EPSG:7844"`, `boundaries_as_of` (ISO date).
- Redistribution: add `"project-areas": (AREAS_SOURCE, REGISTER_SOURCE)` to `TABLE_SOURCES` (polygons from the areas dataset, name/family/flag from the register). The check stays all-or-nothing and runs before the export dir is created.
- Missing curated parquet raises `FileNotFoundError` naming the path and "run `accu-tracker curate boundaries`".

## Steps

1. tests/test_export.py (red first): extend the `paths` fixture to copy curated boundaries; add `project-areas.geojson` to `LOGICAL_NAMES`; add the tests below; run `pytest -q tests/test_export.py` and see them fail.
2. src/accu_tracker/export.py: implement as designed (generalise `_write_json` to take `ext="json"`, add `_project_area_features`, wire into `run_export`), green.
3. tests/test_upload.py and src/accu_tracker/upload.py: add geojson to `FILE_NAME` (`json|geojson|parquet`) and `'.geojson': 'application/geo+json'` to `CONTENT_TYPES`; test first (red), then green.
4. docs: add the st-2968 row(s) to docs/research/framework-findings.md; update the `accu-tracker export` line in README.md to mention the GeoJSON; update the export.py module docstring.
5. Gate, one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.

## What each test proves (tests/test_export.py unless noted)

- `test_project_areas_geojson_has_one_feature_per_wa_project`: file `project-areas-<sha8>.geojson` exists; FeatureCollection; feature project_ids are unique and equal the five fixture WA ids; `rows` equals feature count.
- `test_project_areas_excludes_non_wa_projects`: copy the warehouse DuckDB to tmp, `update staging.stg_project_state set state = 'Victoria' where project_id = 'ERF101309'` (a table, so it is updatable), point `Paths.duckdb_override` at the copy; ERF101309 is absent and the other four remain.
- `test_project_areas_dissolves_to_one_feature_per_project`: in the tmp copy of the curated parquet append a second polygon row with project_id ERF101373 (shifted geometry); export has still one ERF101373 feature, geometry type MultiPolygon, bbox covers both parts.
- `test_project_areas_coordinates_in_western_australia`: every coordinate has 112 <= lon <= 130 and -36 <= lat <= -13.
- `test_manifest_records_project_areas_crs_and_simplification`: `source_crs == "EPSG:7844"`, `target_crs == "EPSG:4326"`, non-empty `transformation`, `simplify_tolerance` > 0 with `simplify_unit == "degree"`, `boundaries_as_of == "2026-09-17"`.
- `test_project_areas_feature_properties`: each feature's properties keys are exactly project_id, name, method_family, changed; name and method_family non-empty; `changed` True only for ERF101339 (matches changes.parquet ids).
- `test_project_areas_file_has_no_crs_member_and_parses`: `json.load` works; no `crs` key at top level or on features; geometry types only Polygon/MultiPolygon.
- `test_project_areas_simplified_not_larger_than_source`: total vertex count of the output is <= the source's (proves simplify was applied, tolerance is not a dead parameter).
- `test_refuses_areas_not_redistributable` extended: stderr also contains `table 'project-areas'`; `test_refuses_register_not_redistributable` loop includes `project-areas`; no reports dir created.
- `test_missing_curated_boundaries_raises`: remove the copied parquet -> `run_export` raises FileNotFoundError mentioning `curate boundaries`, and no export dir is left half-written (the check happens before the directory is created, or document otherwise).
- Existing `test_rerun_on_unchanged_data_keeps_names_and_hashes` covers determinism of the geojson bytes.
- tests/test_upload.py: SPECS gains a geojson entry and the local CONTENT_TYPES gains `.geojson`, so the put-order and manifest tests now cover it; a dedicated test asserts the geojson put carries `ContentType` `application/geo+json` and the immutable cache header, and that a name with an unknown extension (e.g. `-<sha8>.geoj`) is still refused with UploadError.
