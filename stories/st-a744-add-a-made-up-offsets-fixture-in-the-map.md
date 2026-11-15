---
id: st-a744
title: Add a made-up offsets fixture in the map service's response shape
type: chore
epic: st-64d0
priority: P2
depends_on: []
touches: [docs/research/framework-findings.md, tests/fixtures/offsets/2026-10-15/count.json, tests/fixtures/offsets/2026-10-15/page-0001.json, tests/fixtures/offsets/2026-10-15/page-0002.json, tests/fixtures/offsets/2026-11-15/count.json, tests/fixtures/offsets/2026-11-15/page-0001.json, tests/fixtures/offsets/2026-11-15/page-0002.json, tests/fixtures/offsets/README.md, tests/fixtures/offsets/make_offsets_fixture.py, tests/test_offsets_fixture.py]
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

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-a744, branch story/st-a744, clean)

- `tests/fixtures/offsets/` does not exist yet. Style references: `tests/fixtures/make_fixture.py`, `tests/fixtures/cea/build_cea_fixture.py` (has `build(dest)`, `main(argv)`, argparse `--out`, `DEFAULT_OUT`, `Final` constants, module docstring with usage) and its test `tests/test_cea_fixture.py` (loads the builder with `importlib.util.spec_from_file_location`, asserts byte-identical rebuild and that only the expected files are tracked in the fixture folder). Follow these.
- Gate (AGENTS.md): `conda activate accu-tracker`, then `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, one command per line. Line length 100, py312. `tests/` is under ruff, so the generator is linted and formatted. The system python has no pyogrio; the conda env must be active.
- The ACCU fixture boundaries are in `tests/fixtures/boundaries_2026-09-17.csv` (columns PROJ_ID ... wkt, EPSG:7844), loaded by `tests.fixture_root.boundary_frame()`. ERF101365 is a single simple polygon with vertices (116.142022,-30.195303), (116.152385,-30.200249), (116.162325,-30.200252), (116.162344,-30.225327), (116.136129,-30.225361), (116.136096,-30.193992). The box lon 116.145 to 116.155, lat -30.215 to -30.205 lies inside it. This is where the overlapping offset goes. EOP100754, ERF101309, ERF101339 and ERF101373 must stay clear of every other offset.
- Field aliases are in `docs/plans/2026-11-15-offsets-register-design.md` lines 40-56 (all 28 string fields). `objectid` and `id` have no recorded alias, and the value of `displayFieldName` was not recorded in `docs/research/2026-11-15-wa-offsets-service-probe.md`. Use alias `OBJECTID` for `objectid`, `ID` for `id`, and `displayFieldName` `p_name`, and say in the README that these three values are assumptions, not observations.
- The story sentence that geometry keys were not observed is out of date. The probe note of 2026-11-15 observed the shape with geometry (top-level key order displayFieldName, fieldAliases, geometryType, spatialReference, fields, features, exceededTransferLimit; features hold exactly attributes and geometry; geometry holds only rings; closed rings; two values per vertex). The README cites that note. The last page of the live service was not observed, so the fixture's last page omits `exceededTransferLimit`.
- No prerequisite is missing, nothing contradicts the code. The story is implementable as specified.

## Fixed scenario table (both the generator and the tests use these IDs)

Page size 8 features. Snapshot 2026-10-15 has 14 features in 2 pages (8 and 6); snapshot 2026-11-15 also has 14 features in 2 pages. Offsets are listed by `o_id`; `o_id` is a JSON string, `objectid`/`id` are JSON integers. Six invented projects, all names start `Fixture `.

| o_id | Project | Statutory process | Role in 2026-10-15 | Rows |
| --- | --- | --- | --- | --- |
| 900001 | A Fixture Coastal Road Upgrade | Part V | overlaps ACCU project ERF101365 (row 1 box inside ERF101365; rows 2 and 3 elsewhere, clear of all five fixture areas); also the offset with three polygon rows; type `'Rehabilitation'` | 3 |
| 900002 | A | Part V | two-type value `'Restoration,Onground management'`; `o_con_st` Current (becomes Complete in snapshot 2) | 1 |
| 900003 | B Fixture Quarry Expansion | Part V | fund-only `'Offset funds'` with two polygon rows (snapshot 2 moves one vertex of row 1 by 0.0005 degrees) | 2 |
| 900004 | B | Part V | `'Offset funds,Onground management'` | 1 |
| 900005 | C Fixture Harbour Works | Part IV | `d_mstmtno` non-blank (for example `9001`); small polygon, coordinates 6 decimals; the float-noise offset in snapshot 2 | 1 |
| 900006 | D Fixture Gravel Pit | Part V | `d_date` `2100-01-01` | 1 |
| 900007 | D | Part V | blank `o_area` (single space); gone in snapshot 2 | 1 |
| 900008 | E Fixture Solar Farm | Part V | one self-intersecting (bow-tie) ring, the only invalid geometry | 1 |
| 900009 | E | Part V | `p_rimpact` differs between its two rows | 2 |
| 900010 | F Fixture Rail Siding | Part V | intersects no fixture project area | 1 |
| 900011 | F | Part V | new in snapshot 2 only | 1 |

Rules: every project-level attribute repeats on every row of the offset and across the offsets of a project; blanks are a single space; `o_type` is single-quoted with comma-joined tokens, no space after the comma; `d_mstmtno` blank on Part V rows; `p_version` and `o_loc_id` always blank; `p_status` `Published`; `p_p_status` and `o_con_st` `Current` except as stated; areas are decimal text such as `3.59`; all text is invented. Snapshot 1 coordinates are rounded to 6 decimals, outer rings clockwise (Esri convention), closed. Polygons are small (about 0.005 to 0.02 degrees) and lie in WA, lon 112 to 129, lat -36 to -13, with offsets 900002 to 900011 well away from the five ACCU areas.

Snapshot 2 differs from snapshot 1 only by: 900002 `o_con_st` Complete; 900003 row 1 has one non-closing vertex moved 0.0005 degrees in longitude (still valid); 900011 added; 900007 removed; 900005 ring start rotated and each coordinate changed by seeded uniform noise of at most 0.000000000001 degrees (fixed `random.Random` seed, nonzero change); `objectid` runs 1..14 in snapshot 1 and 1001..1014 in snapshot 2, `id` runs 101.. in snapshot 1 and 5001.. in snapshot 2 (the two sets are disjoint); features ordered by `objectid`.

## Steps

1. `tests/fixtures/offsets/make_offsets_fixture.py`: deterministic generator. Module docstring with usage `python -I tests/fixtures/offsets/make_offsets_fixture.py [--out <dir>]` (default the folder holding the script), states the data is invented, copies only response shape, field names, aliases and category spellings. `build(dest: Path) -> Path` writes `<dest>/<as_of>/count.json` (`{"count": N}`) and `page-0001.json`, `page-0002.json` for both as_of values. Page object keys in the observed order, `exceededTransferLimit: true` on every page except the last, which omits it. Compact JSON (`separators=(",", ":")`), trailing newline, no timestamps, no unordered iteration. `main(argv)` with argparse like the CEA builder. Run once and commit the output.
2. `tests/fixtures/offsets/README.md`: states the fixture is invented and holds no real register record; lists the files; names offset IDs for every required role (three-row, two-type, fund-only, `'Offset funds,Onground management'`, 2100-01-01, blank `o_area`, self-intersecting, Part IV with `d_mstmtno`, differing `p_rimpact`, overlap with ACCU project ERF101365, no overlap); lists the five differences in snapshot 2; the value conventions; the observed-versus-assumed facts (cite `docs/research/2026-11-15-wa-offsets-service-probe.md`; assumed: objectid and id aliases, displayFieldName value, last-page form, error body not in the fixture); regeneration command. Flat factual prose, no em dashes.
3. `tests/test_offsets_fixture.py` (see below).
4. Append one row to `docs/research/framework-findings.md` (table and, if the file's closing list is per-step, keep its format) only for framework touchpoints actually used (for example `geoframe.crs.expect_epsg` on the ESRIJSON read CRS, and whether pyogrio read the ESRIJSON pages with CRS from `spatialReference`).
5. Run the gate in order and fix failures. Commit.

## Tests (all offline, no installs)

- `test_snapshot_layout`: both folders hold `count.json` and `page-NNNN.json` files; 2026-10-15 has at least two pages, first page `exceededTransferLimit` is true, and `count.json` equals the feature total.
- `test_page_shape`: every page has wkid 7844, `geometryType` `esriGeometryPolygon`, `fields` names exactly the 30 names in order (types and string length 255), features with `attributes` and `geometry.rings`, attribute keys equal the field list.
- `test_pyogrio_reads_one_polygon_per_feature`: `pyogrio.read_dataframe` on every page, driver ESRIJSON via `read_info`, row count equals features, geometry type Polygon on all, CRS EPSG:7844.
- `test_snapshot_1_roles`: at least 8 offsets in at least 5 projects, and one assertion per README-named role by `o_id` (row counts, type strings, date, blank area, Part IV `d_mstmtno`, differing `p_rimpact`, `is_valid` false only for 900008 and true for the rest after reading with pyogrio, only 900001 intersects any ACCU boundary and it intersects ERF101365, 900010 intersects none). Also that the README names each of these IDs.
- `test_snapshot_2_differences`: compare per offset, ignoring `objectid`/`id`: only 900002 `o_con_st` Current to Complete; 900003 has exactly one vertex moved more than 0.00001 and less than 0.001; 900011 new; 900007 gone; 900005 first vertex differs, max coordinate difference above 0 and at most 0.000000000002, and `shapely.normalize(shapely.set_precision(g, 1e-7))` equal for the two snapshots; all other offsets identical in attributes and rings; `objectid` and `id` sets disjoint between snapshots.
- `test_invented_values`: every `p_name` starts with `Fixture `, every `o_id` is at least 900001, every coordinate in lon 112 to 129 and lat -36 to -13.
- `test_rebuild_is_byte_identical`: load the generator with importlib, `build(tmp_path)`, same file set and equal bytes as the committed snapshot folders.
- `test_fixture_dir_contents`: only the generator, README and the two snapshot folders are present and tracked (as in `test_cea_fixture.py`).
- `test_readme_says_invented`: README contains the statement that the fixture is invented and holds no real register record.
