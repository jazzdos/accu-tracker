---
id: st-0991
title: Find the project-areas zip on data.gov.au by its download file name
type: bug
priority: P1
depends_on: []
touches: [src/accu_tracker/ingest.py, tests/test_ingest.py, tests/test_monthly.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
---

## Description

The manual monthly rerun on luminosity on 2026-12-04 (after st-4a5a) stored the 2026-11-23 register, then stopped at ckan metadata in all three attempts: 'CKAN package 4eac1209-869f-466f-b583-70ffded90a56 has no resource f696a1cb-be0c-42cc-8a2b-98d77f923f83; the dataset layout changed'. data.gov.au replaced the resource: package_show on 2026-12-04 lists one resource, id e9c694c6-ec2b-44f9-9c3a-2dcad6cf35a9, name accu_projectareas, format ZIP, created 2026-11-18, last_modified 2026-12-04, 96,740,219 bytes, url .../resource/e9c694c6-.../download/accu_projectareas.zip. The 2026-09-17 sidecar shows the old one as id f696a1cb-..., name 'ACCU Scheme Project Areas', format 'esri shapefile - zipped', url .../download/accu_projectareas.zip, beside WMS, WFS and GeoJSON resources that are now gone. Only the download file name stayed the same. Jarrod chose 2026-12-04 to select the resource by name rather than pin the new id; since the display name changed too, the stable name is the file name in the url. Strict: no match or more than one match must stop the run.

## Acceptance Criteria

- [ ] boundaries_resource returns the one resource whose url path ends in accu_projectareas.zip (case-insensitive)
- [ ] whatever its id
- [ ] name or format
- [ ] for both the 2026-09-17 and the 2026-12-04 package shapes
- [ ] No matching resource raises ValueError naming the file name and the package id; two or more raise ValueError naming how many matched
- [ ] A resource with the file name only in a query string or another path segment does not match
- [ ] BOUNDARIES_RESOURCE_ID is removed and no test or source file refers to it

## Implementation Plan

Select the project-areas resource by the file name at the end of its download url, not by a pinned resource id.

1. Tests first in tests/test_ingest.py: the 2026-09-17 and 2026-12-04 package shapes (ids, names and formats from the saved sidecar and the live package_show) both select the zip; matching ignores case; no match names the file and package; two matches name the count; a url with the file name in a query string, a middle segment or a longer last segment does not match. Fixtures in tests/test_ingest.py and tests/test_monthly.py drop BOUNDARIES_RESOURCE_ID and use urls ending in accu_projectareas.zip.
2. Watch them fail, then change boundaries_resource in src/accu_tracker/ingest.py to compare the last path segment of the url (urllib.parse.urlsplit) with BOUNDARIES_FILENAME, case-insensitive, require exactly one match, and remove BOUNDARIES_RESOURCE_ID.
3. Check the live package_show saved on 2026-12-04 with the new code, outside the repo.

## Implementation Notes

## Questions
