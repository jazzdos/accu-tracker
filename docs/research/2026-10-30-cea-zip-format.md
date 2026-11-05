# CEA zip format and licence, one-zip spike

Spike for story st-1900. One Carbon Estimation Area (CEA) zip was downloaded to answer two open facts: what is inside a CEA zip, and what licence covers it. The note keeps the 2026-10-30 date from the story; the spike ran on 2026-11-01.

## Summary

- A CEA zip is a plain ESRI Shapefile bundle (GDAL driver `ESRI Shapefile`, 4 members: `.shp`, `.shx`, `.dbf`, `.prj`) with one layer named `<project_id>_CEA`.
- CRS is geographic GDA2020 (`EPSG:7844` by content), but the `.prj` carries no EPSG authority, so `to_epsg(min_confidence=100)` returns None and `geoframe.crs.expect_epsg` raises on it as read.
- The one zip holds 1 feature (a 154-part MultiPolygon, 24369 vertices, 680.47 ha in EPSG:3577), 1 valid of 1, and a single field `PROJ_ID` holding the project ID.
- Licence: the CER copyright page licenses "most of the content on our website" under CC BY 4.0 "unless it's marked otherwise", and names no project files or mapping files. Verdict: redistribute_public: false until CER confirms in writing that CEA files are covered.

## Source

| Item | Value |
| --- | --- |
| URL | https://cer.gov.au/sites/default/files/projectFiles/EOP100754_CEA.zip |
| Project | EOP100754 (WA environmental planting) |
| Fetch date (UTC) | 2026-11-01 |
| HTTP status | 200 (HTTP/2) |
| Content-Type | application/zip |
| Last-Modified | Tue, 18 Nov 2025 02:16:54 GMT |
| Size | 256152 bytes (matches the Content-Length from the HEAD request) |
| SHA-256 | f1dc138b677f015ea4dec2bb06b5ce543e7c7d772569616223c13cd7df3cca63 |
| Local path | `~/data/accu-tracker/raw/cea-spike/EOP100754/EOP100754_CEA.zip` (headers in `http-headers.txt` beside it, members extracted to `extracted/`) |

Why this project: the register row for EOP100754 (register snapshot 2026-10-20) has `Carbon Estimation Area mapping file URL` equal to the URL above, and EOP100754 is one of the 191 projects returned by the `load_subset` query (`marts.fct_project_area`, families and `Western Australia`). It is also the project in the repo's test fixture. The zip is 0.25 MB, under the 25 MB limit, so the fallback ERF101339 was not needed. No other data file was downloaded.

Register coverage, from the local register snapshot (no download): 625 of 3088 rows have a CEA URL (the other 2463 hold `n/a`); 47 of the 191 WA subset projects have one.

## Format and members

Container: zip (a standard zip, no nested archive, no directory entries). Layer format: ESRI Shapefile, GDAL driver `ESRI Shapefile` (GDAL 3.13.3 through pyogrio 0.13.0). No member path escapes the extraction folder.

| Member | Bytes | Role |
| --- | --- | --- |
| `EOP100754_CEA.shp` | 391860 | geometry (shape type 5, Polygon) |
| `EOP100754_CEA.shx` | 108 | shape index |
| `EOP100754_CEA.dbf` | 147 | attributes (dBase III, 1 record) |
| `EOP100754_CEA.prj` | 141 | CRS in ESRI WKT |

There is no `.cpg`, so no declared encoding; pyogrio reports `UTF-8`. Member timestamps are 2025-11-05 10:46; the `.dbf` header date is 2025-11-04. `zip://` reading and reading the extracted folder gave identical layer lists, info, and geometry (`geom_equals` true).

## Layers

Layer count: 1. Layer name: `EOP100754_CEA` (the file stem, so `<project_id>_CEA`). `pyogrio.list_layers` reports geometry type `Polygon` for it.

## CRS

- `.prj` literal text: `GEOGCS["GCS_GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]`.
- GDAL/pyproj name: `GCS_GDA2020`; datum resolves to `Geocentric_Datum_of_Australia_2020` (datum id EPSG:1168), ellipsoid GRS 1980, units degrees, axes longitude then latitude.
- EPSG code: `EPSG:7844` (GDA2020 geographic) by content. It is not carried by the file: `gdf.crs.to_epsg(min_confidence=100)` returns None, and so do confidence 90, 70, 50 and 20; `list_authority` is empty. `crs.equals(CRS.from_epsg(7844))` is False, but `crs.equals(CRS.from_epsg(7844), ignore_axis_order=True)` is True, and the datum and ellipsoid compare equal to EPSG:7844's.
- `geoframe.crs.expect_epsg(gdf.crs, 7844)` raises `ValueError: expected EPSG:7844, got 'GCS_GDA2020'`. The project boundaries zip, by contrast, reports `EPSG:7844` directly.
- Operation CRS for areas: EPSG:3577 (to_crs after setting 7844 explicitly). Units for area: hectares.

## Fields

One attribute field.

| Name | pyogrio dtype | OGR type | Source type and width |
| --- | --- | --- | --- |
| `PROJ_ID` | object (str) | OFTString | dBase `C`, width 80, precision 0 |

`PROJ_ID` holds the project ID (value `EOP100754`; stored space-padded to 80 characters, returned trimmed by GDAL). No other field holds a CEA identifier, area, date or proponent. Sample attribute row (all fields): `PROJ_ID = EOP100754`.

## Features

- Feature count: 1 feature in the layer.
- Geometry type: shapefile shape type 5 (Polygon, multi-part). pyogrio lists the layer as `Polygon`; geopandas reads the feature as `MultiPolygon` with 154 parts and 24369 vertices. No Z, no M, no empty geometry.
- Validity: 1 valid of 1; 0 invalid, so there are no `explain_validity` messages.
- Total area in EPSG:3577: 680.4744889320431 ha (one feature). `make_valid` does not change it.
- Bounding box in EPSG:7844 (lon_min, lat_min, lon_max, lat_max): 116.2275217, -31.0691381, 119.01471189999998, -29.560442899999998.

## Geometry notes

- The 154 parts are spread over about 2.8 degrees of longitude and 1.5 degrees of latitude, so the bounding box is far larger than the 680 ha of area. Sentinel-2 download sizing from the bounding box would overstate the need, as it already does for the cadastral parcels.
- Against the repo boundary data (`raw/boundaries/2026-09-17/accu_projectareas.zip`, layer `ACCU_ProjectAreas`, `PROJ_ID = 'EOP100754'`, 1 polygon row, EPSG:7844): the CEA geometry intersects the project area. 99.99990% of the CEA area (0.9999989661) lies inside the project area polygon. The project area polygon is 1294.94 ha (EPSG:3577) and the CEA is 680.47 ha, so the CEA covers 52.5% of the project area polygon, which is whole cadastral parcels.
- This is one project. Whether other CEA zips hold several features, other field names, invalid geometry or a different CRS is not determined.

## Licence

Pages read on 2026-11-01:

- Copyright page: https://cer.gov.au/about-us/our-policies/copyright (page states "Last updated 28 January 2026"). It is linked as "Copyright" in the cer.gov.au footer.
- Disclaimer page: https://cer.gov.au/about-us/our-policies/disclaimer
- Register page: https://cer.gov.au/markets/reports-and-data/accu-project-and-contract-register (the register download page; the register file page is https://cer.gov.au/document/accu-scheme-project-register-0).

Wording on the copyright page, quoted from the page text:

> You can use most of the content on our website under the Creative Commons Attribution 4.0 international license unless it's marked otherwise. As long as you attribute it properly, you can: copy and share our content in any medium or format; adapt it for any purpose.

> If you use our material ‘as supplied’, use the following attribution: Licensed from the Clean Energy Regulator, Commonwealth of Australia under a Creative Commons Attribution 4.0 licence.

> If you changed or derived material from us, you will need to indicate that changes have been made and use the following attribution: Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence.

> The following content isn't covered by the Creative Commons licence: the Commonwealth Coat of Arms; our corporate logo, monograms and word marks; River of Life, 2022 artwork; content we identify as being provided by third parties.

Scope. The copyright page speaks of "content on our website" in general. It does not mention project files, mapping files, KML, shapefiles, data or documents. The register page describes the register and the map but says nothing about licence for the project files or CEA zips; the zip URLs sit under `/sites/default/files/projectFiles/` on the same site. The zip itself holds no licence or metadata file. The earlier recorded wording for the register (CC BY 4.0 under the cer.gov.au copyright policy) rests on the same general sentence, so it reaches the CEA zips only by inference from "most of the content on our website", and the "unless it's marked otherwise" and third-party exclusions leave room for exceptions.

Other CER wording that bears on publication, quoted from the register page:

> While we publish a lot of information on the project register, we are limited in what we can publish due to legislative secrecy provisions.

The register page also says participants can apply to withhold publication of data to protect "Aboriginal tradition" or threatened species or ecological communities. That wording is about the register's data; it does not mention CEA zips.

Disclaimer page, quoted: "We don't guarantee and, to the extent permissible by law, accept no legal liability regarding the accuracy, reliability or currency of material on this website or any linked site." and "You should exercise your own skill and care when using this website." It has no clause about project files.

Decision: redistribute_public: false

Reason: the wording that licenses the site content under CC BY 4.0 does not name project mapping files or CEA zips, and carries an "unless it's marked otherwise" caveat, so republishing derived CEA outputs is not clearly permitted. To change it to true, ask CER (via the contact page) to confirm in writing that the `*_CEA.zip` and `*.kml` project files are licensed CC BY 4.0, and whether the secrecy provisions or withheld-data exemptions limit publishing CEA-derived maps. If confirmed, the attribution for derived outputs would be: "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence."

Until then, CEA-derived outputs stay local: nothing from the zip is committed to the repo, and `accu-tracker` must not export or publish CEA geometry or CEA-derived numbers.

## Reproduce

Run from a scratch folder outside the data folders, with `python -I` and the paths as arguments. `ZIP` is the zip path and `FOLDER` the extracted folder under `~/data/accu-tracker/raw/cea-spike/EOP100754/`.

```python
import pyogrio
from pyproj import CRS
from shapely.validation import explain_validity
from geoframe.crs import expect_epsg
from geoframe.data import sha256sum

src = f"zip://{ZIP}"                     # or FOLDER for the extracted shapefile
print(sha256sum(ZIP))
print(pyogrio.list_layers(src))          # [['EOP100754_CEA' 'Polygon']]
info = pyogrio.read_info(src)            # driver, crs, fields, dtypes, ogr_types, features, total_bounds
gdf = pyogrio.read_dataframe(src)
print(gdf.crs.to_epsg(min_confidence=100))   # None
print(gdf.crs.equals(CRS.from_epsg(7844), ignore_axis_order=True))   # True
expect_epsg(gdf.crs, 7844)               # raises ValueError for this file
valid = gdf.geometry.is_valid            # 1 valid of 1
area_ha = gdf.set_crs(7844, allow_override=True).to_crs(3577).area.sum() / 1e4   # 680.4744889320431
print(gdf.total_bounds, gdf.geometry.geom_type.value_counts(), gdf.geometry.has_z.tolist())
```

The dBase field width and precision were read from the `.dbf` header bytes (field descriptor at offset 32: type `C`, width 80, decimals 0). The boundary comparison read `pyogrio.read_dataframe(boundaries_zip, layer="ACCU_ProjectAreas", where="PROJ_ID = 'EOP100754'")`, moved both sides to EPSG:3577, applied `make_valid`, and compared the union of each side.

## Implications for CEA ingest and curate

What `src/accu_tracker/cea.py` must do, based on this one zip:

- Read through `zip://<path>` with pyogrio; no extraction is needed. Do not hard-code a layer name: it is `<project_id>_CEA` (equal to the zip stem), and the zip has exactly 1 layer, so read the only layer and assert there is one.
- Rename `PROJ_ID` to `project_id`; strip whitespace; assert it equals the project ID in the URL or file name. No other field exists to carry over.
- CRS: do not call `expect_epsg` on the raw frame, since it fails. Assert the file is geographic, with datum EPSG:1168 (GDA2020) and degree units (for example `crs.equals(CRS.from_epsg(7844), ignore_axis_order=True)`), then `set_crs(7844, allow_override=True)` and run `expect_epsg(..., 7844)` on the result. Record the source CRS as the `.prj` text and the stored CRS as EPSG:7844.
- Areas: reproject to EPSG:3577 and compute hectares there, asserting 3577 with `expect_epsg`.
- Geometry: the layer type is Polygon but features arrive as MultiPolygon with many parts; keep as MultiPolygon (use `promote_to_multi` or `force_multi` so a single-part feature does not change type). This zip needed no repair (1 valid of 1); still check `is_valid` per feature and apply `make_valid` plus a recorded count for invalid ones, because other zips are not examined.
- Expect one feature per zip but do not assume it: handle several features by keeping them and dissolving per project at curate time. Not determined from this spike.
- Only 625 of 3088 register rows (47 of 191 WA subset projects) have a CEA URL; the rest hold `n/a` and need no fetch.
- Licence: `data/SOURCES.md` records `redistribute_public` false for this source, so any CEA-derived export must stay blocked until CER confirms.
- Keep the downloaded zip untrusted: read with `zip://`, never extract unsanitised members into the repo.

## Field sets across the 47 stored zips (2026-11-05)

The figures below come from a read-only check of every stored CEA zip on luminosity on 2026-11-05 (story st-8fe5), run after `accu-tracker curate cea` failed on `EOP100636.zip` with `CEA schema drifted: missing [], extra ['Shape_Area', 'Shape_Leng']`. All 47 zips pass the CRS content check and have no null or empty geometry.

| Non-geometry fields | Zips | Projects |
|---|---|---|
| PROJ_ID | 18 | PROJ_ID equals the project id |
| PROJ_ID, Shape_Leng, Shape_Area | 27 | EOP100636, ERF101339, ERF101451, ERF120020, ERF121725, ERF121778, ERF157719, ERF165496, ERF168893, ERF169869, ERF173114, ERF177658, ERF181641, ERF183261, ERF183414, ERF183466, ERF184544, ERF185649, ERF185768, ERF186132, ERF188559, ERF188666, ERF191482, ERF191814, ERF193298, ERF195170, ERF200500 (PROJ_ID equals the project id in each) |
| FID only | 1 | EOP101147 |
| PROJ_ID with the value ERF270453 | 1 | ERF170453 |
| Total | 47 | |

Two zips differ from the rest in their id field, and both are accepted as belonging to the project named by the zip:

- EOP101147 (Biodiverse Carbon Conservation) holds FID only, with value 0 and one feature, and no PROJ_ID. 0.82 ha of its 732.40 ha lie outside the project area of 771.49 ha.
- ERF170453 (Jarrega Environmental Planting Project) holds PROJ_ID alone with the value ERF270453, which is not in the latest register and has no boundary. 0.00 ha of its 1,147.94 ha lie outside the project area of 2,001.58 ha.

Shape_Leng and Shape_Area are ignored and never used, because every area is computed in EPSG:3577. The earlier statement that the zip holds a single field PROJ_ID holds for the first zip only.

The two exceptions are recorded in the named-exception table in `src/accu_tracker/cea.py`. Every other difference from the expected field set still raises a ValueError naming the zip. The real-data proof is pending: `curate cea` on luminosity during the pilot after merge has not been run for this story.
