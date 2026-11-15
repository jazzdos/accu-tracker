---
id: st-5a39
title: "Curate offsets to one repaired geometry, EPSG:3577 area and fingerprint per offset"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-3013]
touches: [src/accu_tracker/offsets.py, src/accu_tracker/config.py, src/accu_tracker/cli.py, tests/test_offsets_curate.py, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add curation of a raw offsets snapshot (`raw/offsets/<as_of>/page-NNNN.json`, Esri JSON, written by `accu-tracker ingest offsets`) to `src/accu_tracker/offsets.py`, with a subcommand `accu-tracker curate offsets [--as-of]` beside `curate boundaries` and `curate cea` in `src/accu_tracker/cli.py`. Design: `docs/plans/2026-11-15-offsets-register-design.md`, sections 2 and 3. Precedents: `boundaries.curate`, `boundaries.repair_geometries`, `boundaries.area_ha_3577`, `cea.curate_cea`.

The register holds several polygon rows per offset (median 1, maximum 74 on 2026-11-15). Curation writes two files for a snapshot:

- `curated/offsets/rows/<as_of>.parquet`: one row per polygon row, the 30 attribute columns exactly as received (quote marks and single-space blanks kept; cleaning belongs to dbt), plus `as_of`. No geometry.
- `curated/offsets/geometry/<as_of>.parquet`: GeoParquet in EPSG:7844, one row per offset ID (`o_id`), with `offset_id`, `as_of`, `polygon_count`, `repaired_count`, `computed_area_ha`, `area_crs` (`EPSG:3577`), `geometry_fingerprint` and the dissolved `geometry`.

The CRS comes from the `spatialReference` each page states and is asserted with `geoframe.crs.expect_epsg`; it is never guessed from coordinates. Invalid polygons are repaired before the dissolve and counted. The area is computed in EPSG:3577.

The fingerprint lets the history detect a boundary change without storing geometry in dbt. The service may return the same shape with a different vertex order or float noise, so normalise before hashing: dissolve, `shapely.set_precision(geometry, 1e-7)` (about one centimetre), `shapely.normalize`, then the SHA-256 of the WKB. shapely 2.2 in the environment has both functions. The GDAL in the environment reads Esri JSON through pyogrio's ESRIJSON driver; parsing the rings directly is also acceptable.

Tests use the fixture in `tests/fixtures/offsets/` through the helper in `tests/fixture_root.py`; the fixture README names the offset for each case. Standing rules: tests use no network and install nothing; docs and messages are flat factual prose with no em dashes.

## Acceptance Criteria

- [ ] `accu-tracker curate offsets` on a fixture data root writes both files for the latest snapshot, `--as-of` selects another snapshot, and a snapshot that does not exist exits non-zero naming the folder
- [ ] The rows file has one row per polygon row of the snapshot and its 30 attribute columns equal the fixture page values exactly, quote marks and single-space blanks included; a test compares them
- [ ] The geometry file has one row per distinct `o_id`, reads back as EPSG:7844 (asserted with `geoframe.crs.expect_epsg`), and has exactly the columns listed in the Description
- [ ] `polygon_count` equals the number of polygon rows of the offset; the fixture's three-polygon offset has 3
- [ ] The fixture's self-intersecting polygon is repaired: every output geometry is valid, `repaired_count` is 1 for that offset and 0 for the others, and the command prints the total repaired
- [ ] `computed_area_ha` matches an independent calculation in the test (the dissolved geometry reprojected to EPSG:3577, area divided by 10,000) to a relative tolerance of 0.000001
- [ ] Between the two fixture snapshots, `geometry_fingerprint` is equal for an unchanged offset, equal for the offset whose ring start is rotated with sub-nanodegree noise, and different for the offset whose vertex moved
- [ ] A page stating a spatial reference other than 7844 stops curation with a message naming the value, and nothing is written
- [ ] `docs/research/framework-findings.md` has a new entry on reading Esri JSON and asserting its CRS with `geoframe.crs.expect_epsg`

## Implementation Notes

- 2026-11-15T00:57:27.239Z: Live probe of the service on 2026-11-15, approved by Jarrod; facts in docs/research/2026-11-15-wa-offsets-service-probe.md. (1) pyogrio.read_dataframe read two real pages with no new package: CRS EPSG:7844 from the page's spatialReference, geometry type Polygon on all 50 features, none invalid. Real features have 1 to 6 rings and 4 to 326 vertices. (2) Scope of the fingerprint: it must be equal under a rotated ring start, a reversed ring direction and reordered parts when the coordinates are identical; test each. Its tolerance of float noise is best effort only: an offline test showed noise of 0.000000001 degrees changes it in 376 of 400 trials on a 200-vertex polygon, because snapping to a grid flips any coordinate that noise moves across a rounding boundary. The service returned byte-identical coordinates for a repeated request, so this matters only if a later publication of the layer shifts coordinates. Do not build a tolerance comparison between snapshots in this story. State the limit in the fingerprint function's docstring and in the framework-findings entry. The fixture's noise case is at most 0.000000000001 degrees on coordinates of at most 6 decimal places, so the acceptance criterion on it holds.
