---
id: st-00cd
title: Curate CEA zips into an EPSG:7844 GeoParquet table
type: feature
epic: st-674b
priority: P1
depends_on: [st-ea98]
touches: [src/accu_tracker/cea.py, src/accu_tracker/load.py, src/accu_tracker/cli.py, dbt/models/staging/sources.yml, tests/test_cea.py, tests/test_load.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3: curate reads the CEA zips with pyogrio, stores EPSG:7844, validates geometry, and loads them into DuckDB for dbt. Source CRS comes from the spike note `docs/research/2026-10-30-cea-zip-format.md`; assert it with `geoframe.crs.expect_epsg` and reproject to EPSG:7844 when it differs, recording source CRS, operation CRS and units with the output (AGENTS.md). Repair invalid geometries the way `boundaries.repair_geometries` does and count repairs.

Output: `curated/cea.parquet` (GeoParquet: `project_id`, CEA identifier if the source has one, geometry in EPSG:7844, `area_ha_3577`, `as_of`), loaded into DuckDB as a source table that a later dbt model reads. Add a `curate cea` CLI subcommand and include the table in `accu-tracker load`.

Pointers: `boundaries.py` (`read_boundaries`, `repair_geometries`, `area_ha_3577`, `curate`), `load.py` (`load_boundaries`, `load_all`), `cli.py` (`_curate`), fixture zip in `tests/fixtures/cea/`.

## Acceptance Criteria

- [ ] `accu-tracker curate cea` on the fixture data root writes `curated/cea.parquet` whose CRS is EPSG:7844 (pytest reads it with geopandas).
- [ ] A fixture CEA with a self-intersection is repaired, valid in the output, and counted in the printed summary (pytest).
- [ ] `area_ha_3577` matches a hand-computed area for a fixture square within 0.01 ha (pytest).
- [ ] Input whose CRS is missing or differs from the spike note without a defined transform raises (pytest).
- [ ] `accu-tracker load` creates the CEA table in DuckDB with one row per CEA polygon (pytest).
