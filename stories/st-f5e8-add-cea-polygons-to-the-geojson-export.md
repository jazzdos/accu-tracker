---
id: st-f5e8
title: Add CEA polygons to the GeoJSON export
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-2968, st-00cd]
touches: [src/accu_tracker/export.py, tests/test_export.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: the map's GeoJSON includes WA CEA polygons beside project areas. Extend the export's GeoJSON step to write `cea-<sha8>.geojson` from `curated/cea.parquet` (EPSG:7844 to EPSG:4326, simplified, transformation recorded in `manifest.json` as for project areas), only when the CEA source's `redistribute_public` in `data/SOURCES.md` is `true`; otherwise skip it with a printed reason and no manifest entry. Feature properties: project id and CEA id if any. Assert source CRS with `geoframe.crs.expect_epsg`.

## Acceptance Criteria

- [ ] With the CEA source marked `redistribute_public` true, export writes the CEA GeoJSON and lists it in `manifest.json` with source CRS, target CRS, transformation and tolerance (pytest).
- [ ] With it marked false, no CEA file is written, the manifest has no CEA entry, and the output prints the reason (pytest).
- [ ] CEA coordinates lie within lon 112 to 130 and lat -36 to -13 (pytest).
- [ ] Each feature carries `project_id` (pytest).
