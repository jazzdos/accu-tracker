<!--
Copied 2026-10-20 from ~/Documents/meta-geospatial/setups/reference-derived/CLAUDE.md
(drafted 2026-10-14 from practices/registry.yaml, registry sha256 4c191b09...; reviewed on Opus 5.5 at xhigh, verdict pass).
Each rule cites its practice id (P-NNN) in that registry. Sources and licences: NOTICE.md.
Install into a project by importing this file from its AGENTS.md or copying it in; see template/.
Amended 2026-10-22 on candidate/skills-and-practices-v2: the three CRS wording proposals from docs/research/2026-10-20-dry-run-land-clearing-adoption.md are applied (P-174 reworded, two rules added); a citation may also be a NOTICE.md citation key (declared by a `Citation key:` line), not only a P-NNN id. Passed the meta-geospatial gate (ADR 0003) on 2026-10-29 at commit 78b9d5f: run framework-gate-2026-10-29, non-inferior to current-practice on all ten tasks (P 0.99998, margin 0.15), recorded in meta-geospatial LEARNINGS.md and results/suite/2026-10-29-framework-gate/. Merged to main as b40f248 and shipped as plugin version 0.1.0.
-->

# Geospatial practices

## CRS and measurement

- Read each layer's CRS from its authoritative metadata (`gdf.crs`, `rasterio.open(p).crs`) before any spatial operation. (P-001, P-178)
- Never infer a missing CRS from coordinate values or bounds; raise an error when a source CRS is unknown instead of proceeding. (P-008, P-175, P-176)
- Set a missing CRS only from authoritative metadata with `gdf.set_crs(...)` or at construction, `GeoDataFrame(..., crs=...)`. (P-178)
- Never assign `gdf.crs = ...` to set or override CRS metadata. (P-224)
- Replace an existing CRS only with `gdf.set_crs(crs, allow_override=True)` and record the reason in a comment or log line. (P-237)
- Use `gdf.to_crs(...)` to change coordinates; reproject all layers to one common, justified CRS before a join, overlay or plot. (P-177)
- Compare CRS values as `pyproj.CRS` objects (`a_crs == b_crs`), not as raw WKT strings. (P-236)
- Project to a suitable metric CRS before computing area, distance or buffers. (P-091)
- Use a projected CRS, not a geographic one, for nearest joins such as `gpd.sjoin_nearest`. (P-094)
- Use a local UTM zone, or another local conformal CRS, for local distances and angles; `gdf.estimate_utm_crs()` proposes one. (P-239)
- For local data only, check an estimated CRS's area of use against the data extent before accepting it. (P-003)
- Use an equal-area CRS for area totals and areal normalisation. (P-240)
- Never measure distance or area in Web Mercator (EPSG:3857); use it for visualisation only. Using it as a web-service or tile request CRS, with coordinates converted from and back to a measurement CRS, is allowed. (P-174)
- An `inSR`/`outSR`, WMS `CRS` or tile-matrix CRS parameter names the request coordinate system, not a measurement CRS; EPSG:3857 there is not a violation, while any buffer, distance or area is still computed in a projected metric CRS. (P-174, P-091, dry run 2026-10-20)
- A project-fixed CRS pair (for example EPSG:3577 for processing and EPSG:7850 for delivery) is documented once in the project `AGENTS.md`, takes precedence over a generic default, and is enforced with `geoframe.crs.expect_epsg` or an equivalent equality check. (P-091, P-240, P-313, dry run 2026-10-20)
- Build transformers with `pyproj.Transformer.from_crs(src, dst, always_xy=True)` so axis order is explicit x/y. (P-118)
- Confirm the axis unit and conversion factor (`crs.axis_info`) before labelling area, length or distance values; a projected CRS is not automatically metres. (P-238, P-309)
- Record the source CRS, operation CRS, units and transform pipeline alongside each output. (P-313)

## Rasters, nodata and resampling

- Before combining rasters, align CRS, extent, affine transform, dimensions, pixel registration and resolution. (P-009)
- Use `Resampling.nearest` or mode for categorical rasters; use bilinear or average only for continuous data. (P-010)
- Give `rasterio.warp.reproject` both the source and destination CRS and transform, plus an explicit nodata and resampling choice. (P-169)
- Reproject the polygon to the raster's CRS before clipping with `rasterio.mask.mask`. (P-170)
- Preserve nodata, cloud, shadow and saturation masks through every step. (P-011)
- When changing dtype, update dtype, count and nodata together in the output profile. (P-099)
- Do not give categorical outputs NaN nodata in an integer dtype, or a reflectance nodata code that collides with a class value. (P-101)
- Treat a zero NDVI as a valid observation, not as a nodata sentinel. (P-050)
- Apply cloud and nodata masks before reductions on chunked rasters. (P-160)
- Read only the needed window (`rasterio.windows`) or output bbox rather than full scenes. (P-095)

## Cloud Optimized GeoTIFF

- Build a COG with the GDAL COG driver (`-of COG`) or `rio cogeo create`, then validate it (for example `rio cogeo validate <file>`); compression and tiling alone do not make a COG. (P-102)
- Create overviews as part of the conversion; do not update the output afterwards, which can break the layout. (P-155)
- Do not mutate a COG in place after creation; write a new file instead. (P-007)
- Keep the source nodata value and update dtype, count and nodata together when converting. (P-011, P-099)
- Use DEFLATE as the default COG compression (`COMPRESS=DEFLATE`), since every GeoTIFF client can read it. (P-371)
- When no output name is given, append `_cog` to the input filename. (P-372)
- Check the GDAL version (`gdalinfo --version`) before converting, since the command differs by version. (P-370)
- For a remote input, prefix the URL with `/vsicurl/` and do not download it. (P-373)
- For a remote input with no output location, write to the current working directory unless a location is given. (P-374)
- For any COG conversion, follow the `create-cog` skill, which applies these practices. (P-102, P-155, P-007, P-370, P-371, P-372, P-373, P-374, P-375)

## Sentinel-2, STAC and scale/offset

- Read scale and offset from each selected product's metadata; do not assume they are already applied or zero. (P-046)
- Apply the provider's radiometric transform exactly once. (P-012)
- Apply product-specific additive offsets before computing ratios or indices. (P-106)
- Do not scale QA bands. (P-105)
- Treat scene-level cloud percentage as a coarse filter only and apply per-pixel masks. (P-004)
- For the documented QA60 gap in harmonised Sentinel-2 SR, use SCL or another supported cloud product. (P-108)
- Record STAC item IDs, acquisition times, scale/offset and the QA mask rule with each result. (P-005)
- Do not assume Sentinel-2 STAC asset names are interchangeable between catalogs. (P-036)
- Inspect band descriptions or asset names and record a stack manifest; do not assume Sentinel band positions. (P-104)
- By convention, use SWIR2 (Sentinel-2 B12) for NBR and SWIR1 for NDBI and MNDWI, unless the task specifies the bands. (P-048)
- When a STAC search returns nothing, inspect bbox order, dates, collection IDs and item geometry. (P-112)

## Vector I/O and geometry repair

- Validate geometries before overlay, and compare type, dimension, count and area before and after any repair or overlay. (P-225)
- After repairing geometries, compare area, type and count against the original and keep failed features in a separate layer. (P-092)
- Do not treat `buffer(0)` as a guaranteed equivalent repair; check the repaired result against the original. (P-093, P-092)
- Never rely on implicit overwrite or append when writing vector files; pass an explicit `mode` or a new path. (P-253)
- Write vector output to a new path and reopen it to confirm it reads back. (P-259)
- Set a verified `encoding` explicitly when reading vector files, because auto-detection can fail. (P-260)
- With pyogrio, give `bbox=(minx, miny, maxx, maxy)` in the dataset's CRS. (P-262)
- Test GeoParquet I/O through the receiving system, especially with multiple geometry columns. (P-158)
- When no output format is given, also export analysis results in a vector format a GIS can open. (P-363)

## Environment and verification

- Pin dependencies, including optional plotting, mapping and PostGIS packages, in the project lock file. (P-032)
- Do not mix binary geospatial packages from incompatible channels or independently built GEOS/GDAL/PROJ binaries; keep one coherent stack. (P-111)
- Prefer Python-based approaches and existing packages over building solutions from scratch. (P-347, P-348)
- Spend most of the effort validating results, not only producing them. (P-362)
