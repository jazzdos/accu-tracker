---
id: st-a744
title: Add a made-up offsets fixture in the map service's response shape
type: chore
epic: st-64d0
priority: P2
depends_on: []
touches: [tests/fixtures/offsets/**, tests/test_offsets_fixture.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Every later offsets story is tested offline on a fixture. The licence of the real register is unsettled, so the fixture is invented: no real register record goes in the repo. It copies only the response shape, the field names and the category spellings of the service.

Response shape of an ArcGIS Server `query` request with `f=json` on the polygon layer: an object with `displayFieldName`, `fieldAliases`, `geometryType` (`esriGeometryPolygon`), `spatialReference` (`{"wkid": 7844, "latestWkid": 7844}`), `fields` (each with `name`, `type`, `alias`, and `length` for strings), `features` (each with `attributes` and `geometry.rings`), and `exceededTransferLimit: true` when more rows remain. A count request returns `{"count": N}`. An error arrives with HTTP 200 as `{"error": {"code": ..., "message": ..., "details": [...]}}`. The keys `displayFieldName`, `fieldAliases`, `fields` and `features` were observed on the service on 2026-11-15 in a request without geometry; the geometry keys follow the ArcGIS REST documentation and have not been observed on this service.

The 30 attribute fields, in order: `objectid` (esriFieldTypeOID), `id` (esriFieldTypeInteger), then 28 esriFieldTypeString fields of length 255: `p_id`, `p_number`, `p_name`, `p_status`, `p_p_status`, `p_version`, `p_propnent`, `p_location`, `p_bioreg`, `p_ass_crt`, `p_rimpact`, `p_off_con`, `p_s_proc`, `p_area`, `d_id`, `d_date`, `d_mstmtno`, `o_con_st`, `o_id`, `o_type`, `o_rationle`, `o_sec_arg`, `o_loc_id`, `o_loc_text`, `o_area`, `o_bioreg`, `o_gov_argmt`, `o_del_agent`. Aliases are in the design document.

Raw value conventions seen on the service: a blank is a single space `" "`; `o_type` is wrapped in single quotes with several types comma-joined inside one pair and no space after the comma (`'Land acquisition,Onground management'`); type tokens are `Land acquisition`, `Rehabilitation`, `Onground management`, `Restoration`, `Offset funds`, `Other`; `o_area` and `p_area` are decimal text such as `3.59` or blank; `d_date` is `YYYY-MM-DD` text and `2100-01-01` is a placeholder; `p_s_proc` is `EP Act Clearing (Part V)` or `EP Act Environmental Impact Assessment (Part IV)`; `o_con_st` and `p_p_status` are `Current` or `Complete`; `p_status` is `Published`; `p_version` and `o_loc_id` are always blank; `d_mstmtno` is blank on Part V rows; every attribute repeats on each polygon row of an offset, except that `p_rimpact` differs between the rows of a few offsets.

Write a deterministic generator script under `tests/fixtures/offsets/` and commit its output: two snapshots, `2026-10-15` and `2026-11-15`, as page files. Follow `tests/fixtures/make_fixture.py` and `tests/fixtures/README.md` for style. Use offset IDs from `900001` up and project names that start with `Fixture ` so nothing can be mistaken for a real record. All coordinates lie in Western Australia.

Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes.

## Acceptance Criteria

- [ ] `tests/fixtures/offsets/2026-10-15/` and `tests/fixtures/offsets/2026-11-15/` each hold `count.json` and one or more `page-NNNN.json` files; the 2026-10-15 snapshot has at least two pages, its first page has `exceededTransferLimit` true, and `count.json` equals the number of features over its pages
- [ ] Every page has `spatialReference.wkid` 7844, `geometryType` `esriGeometryPolygon`, a `fields` list naming exactly the 30 attribute fields in the order given, and features with `attributes` and `geometry.rings`; a test asserts this
- [ ] A test reads every page with pyogrio's ESRIJSON driver and gets one polygon per feature
- [ ] The 2026-10-15 snapshot has at least 8 offsets in at least 5 projects and includes, each named by offset ID in `tests/fixtures/offsets/README.md` and asserted by a test: an offset with three polygon rows; an offset with a two-type value; a fund-only offset (`'Offset funds'`) with two polygon rows; an offset typed `'Offset funds,Onground management'`; an offset dated `2100-01-01`; an offset with a blank `o_area`; an offset with one self-intersecting polygon; a Part IV offset with a `d_mstmtno` value; an offset whose `p_rimpact` differs between its polygon rows; an offset whose polygon intersects a WA project area in `tests/fixtures/boundaries_2026-09-17.csv` (project ID named in the README); an offset that intersects no fixture project area
- [ ] The 2026-11-15 snapshot differs from 2026-10-15 in exactly these ways, each asserted by a test: one offset's `o_con_st` goes from `Current` to `Complete`; one offset has a vertex moved by more than 0.00001 degrees; one offset is new; one offset is gone; one offset has the same shape with its ring start vertex rotated and coordinates changed by less than 0.000000001 degrees; every `objectid` and `id` value is different
- [ ] Every `p_name` starts with `Fixture `, every `o_id` is 900001 or higher, and every coordinate lies within longitude 112 to 129 and latitude -36 to -13; a test asserts this
- [ ] A test runs the generator into a temporary folder and gets files byte-identical to the committed ones
- [ ] `tests/fixtures/offsets/README.md` states that the fixture is invented and holds no real register record

## Implementation Notes

- 2026-11-15T00:57:27.170Z: Live probe of the service on 2026-11-15, approved by Jarrod; facts in docs/research/2026-11-15-wa-offsets-service-probe.md. (1) The response shape in the Description is now observed on the service with geometry, so the sentence saying the geometry keys have not been observed no longer holds. Top-level keys in order: displayFieldName, fieldAliases, geometryType, spatialReference, fields, features, exceededTransferLimit. spatialReference is {"wkid": 7844, "latestWkid": 7844}. Every feature has exactly attributes and geometry. Geometry has the single key rings, two values per vertex, every ring closed, no curveRings, hasZ or hasM. Real coordinates carry 13 to 15 decimal places. exceededTransferLimit was true on both non-final pages; its form on the last page was not observed, so the fixture's last page may omit it. (2) Float-noise case of the 2026-11-15 snapshot: use noise of at most 0.000000000001 degrees, not up to 0.000000001, and give that offset's coordinates at most 6 decimal places before the noise is added. Reason: the curation fingerprint snaps to a 0.0000001 degree grid, and an offline test showed noise of 0.000000001 degrees changes it in 376 of 400 trials on a 200-vertex polygon, because some coordinate crosses a rounding boundary. This stays inside the acceptance criterion as written (less than 0.000000001 degrees).
