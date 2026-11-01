---
id: st-2968
title: Export WA project areas as simplified EPSG:4326 GeoJSON
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-9b9f]
touches: [src/accu_tracker/export.py, tests/test_export.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
