# WA offsets map service probe

Probe for the offsets register epic st-64d0 (design `docs/plans/2026-11-15-offsets-register-design.md`). Before the stories run in sequence, four small requests were made to the live service to check three things the stories rest on: the response shape with geometry, paging, and whether a repeated request returns the same coordinates. Jarrod approved the probe on 2026-11-15. This note holds shape facts only. No register row is copied here, and the four responses stay outside the repo in a session scratch folder.

## Summary

- The response shape with geometry matches what story st-a744 describes for the fixture: same top-level keys, the same 30 fields in the same order, polygons as `rings` only, spatial reference 7844.
- Paging works with the parameters story st-3013 specifies. Page 1 held `objectid` 1 to 25 and page 2 held 26 to 50, with `exceededTransferLimit` true on both.
- A repeated request returned byte-identical content with the same `ETag`, so a geometry hash is stable within one publication of the layer.
- Whether the next publication returns the same coordinates for an unchanged polygon is not known and cannot be tested before the second monthly snapshot.
- The planned geometry fingerprint is safe against vertex order and ring direction. It is not safe against coordinate noise of about 0.000000001 degrees (offline test below).
- The whole layer is about 5.1 MB uncompressed, or about 0.75 MB with gzip, scaled from 50 of 1,813 rows.

## Requests

Endpoint: `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58/query`. The requests were made on 2026-11-15 at 00:54 UTC with curl, asking for gzip.

| Request | Parameters | Status | Downloaded (gzip) | Uncompressed |
| --- | --- | --- | --- | --- |
| Count | `where=1=1&returnCountOnly=true&f=json` | 200 | 34 B | 14 B |
| Page 1 | `where=1=1&outFields=*&outSR=7844&f=json&orderByFields=objectid&resultRecordCount=25&resultOffset=0` | 200 | 7,117 B | 61,309 B |
| Page 1 again | the same | 200 | 7,117 B | 61,309 B |
| Page 2 | the same with `resultOffset=25` | 200 | 13,436 B | 78,603 B |

The count was 1,813, the same as the attribute read earlier that day. Page responses carried `Content-Type: application/json;charset=UTF-8`, `Content-Encoding: gzip`, `Cache-Control: max-age=0,must-revalidate` and an `ETag`.

## Response shape

- Top-level keys, in order: `displayFieldName`, `fieldAliases`, `geometryType`, `spatialReference`, `fields`, `features`, `exceededTransferLimit`.
- `geometryType` is `esriGeometryPolygon`. `spatialReference` is `{"wkid": 7844, "latestWkid": 7844}`.
- `fields` lists 30 fields with the names and order given in the design: 1 `esriFieldTypeOID`, 1 `esriFieldTypeInteger` and 28 `esriFieldTypeString`.
- Every feature has exactly `attributes` and `geometry`. The attribute keys equal the field list, in order, on all 50 features.
- `objectid` and `id` are JSON integers. `o_id`, `o_area` and `d_date` are JSON strings.
- Every geometry has one key, `rings`. There is no `curveRings`, `hasZ` or `hasM`. Every vertex has two values and every ring is closed.
- Coordinates are sent at full precision: 2,302 of 2,304 values have 13 to 15 decimal places and 2 have 8.
- Features have 1 to 6 rings and 4 to 326 vertices. The median is 9 vertices on page 1 and 12 on page 2.
- `objectid` runs 1 to 25 on page 1 and 26 to 50 on page 2, ascending, with no value shared between the pages.

Not observed: the last page, so the form `exceededTransferLimit` takes there is unknown; an error body; and the other 1,763 rows.

## Reading the pages with the project environment

`pyogrio.read_dataframe` (pyogrio 0.13.0 on GDAL 3.13.3) read both real pages with no new package: 25 rows each, CRS EPSG:7844 taken from the page's `spatialReference`, geometry type Polygon on all 50, none invalid and none empty.

Two offline checks on made-up data ran in the same environment. A made-up Esri JSON page was read by the `ESRIJSON` driver with CRS EPSG:7844 and a single-space attribute value kept as a single space. A GeoPackage with one MultiPolygon layer and two attribute-only tables was written and read back with the three layers listed and the spatial layer in EPSG:7844.

## Repeat request

The two page 1 responses are byte-identical and carry the same `ETag`. Fingerprints computed from them are equal for all 25 features.

## Size

Over the 50 sampled features the responses average 2,798 B per feature uncompressed and 411 B per feature with gzip. Scaled to 1,813 rows that is about 5.1 MB uncompressed and about 0.75 MB with gzip. The sample is the first 50 rows by `objectid` and vertex counts vary from 4 to 326, so the full figure can differ. `ingest.http_fetch` calls `urllib.request.urlopen` and sends no `Accept-Encoding` header, so the ingest as planned downloads the uncompressed size.

## Geometry fingerprint, offline test

The design's fingerprint is: dissolve per offset, `shapely.set_precision(geometry, 1e-7)`, `shapely.normalize`, then the SHA-256 of the WKB. It was tested on a made-up 200-vertex polygon near Perth.

| Change to the polygon | Fingerprint |
| --- | --- |
| Ring start rotated | same |
| Ring direction reversed | same |
| Uniform noise of up to 0.000000001 degrees on every coordinate | changed in 376 of 400 trials |
| Uniform noise of up to 0.00000000001 degrees | changed in 0 of 400 trials |
| Uniform noise of up to 0.0000000000001 degrees | changed in 0 of 400 trials |
| Uniform noise of up to 0.000000000000001 degrees | changed in 0 of 400 trials |

Snapping to a grid changes the result whenever noise moves a coordinate across a rounding boundary. The chance grows with the size of the noise and with the number of vertices. The three smaller noise levels were tested on one base shape, so 0 of 400 does not show that the rate is zero.

## What this settles

- The fixture in st-a744 can be built on the documented shape; the live service matches it.
- The paged fetch in st-3013 can use `orderByFields=objectid` with `resultOffset` and `resultRecordCount`.
- Within one publication the service returns identical coordinates, so the fingerprint is stable for repeat fetches of the same publication.

## What it does not settle

Whether the next publication of the layer returns the same coordinates for a polygon that did not change. If the coordinates shift, the fingerprint changes and a history row opens for the offset. Three things limit the damage:

- The warn-severity test `warn_offset_mass_change` (st-0e4a) reports a month in which many offsets change on one column.
- Raw snapshots are append-only and the offset history is rebuilt by replay, so the fingerprint can be replaced later and the whole history recomputed.
- No tolerance comparison between snapshots is built now. It is built only if the second monthly snapshot shows the problem.

## Changes recorded on the board

Notes were added to three stories on 2026-11-15:

- st-a744 (fixture): the float-noise case uses noise of at most 0.000000000001 degrees on coordinates that have at most 6 decimal places before the noise is added, so the case never sits on a rounding boundary.
- st-5a39 (curation): the fingerprint is guaranteed against ring start, ring direction and part order. Tolerance of float noise is best effort and is documented as such. No tolerance comparison is built.
- st-3013 (ingest): the observed shape, paging and size facts above.
