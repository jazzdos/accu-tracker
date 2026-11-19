# ABS states fixture

`wa-response.json` is invented. It copies only the shape of an ArcGIS `query` response with
`f=json`. Nothing was fetched from the live ABS service. The outline is a coarse made-up
shape of Western Australia: one clockwise outer ring (Esri convention) spanning roughly
lon 112.9 to 129.0 and lat -35.2 to -13.7, plus a separate small clockwise island ring, so
the geometry reads as a MultiPolygon. It covers lon 115.6 to 123.1, lat -32.2 to -17.4,
where the offsets fixture polygons lie. Coordinates are EPSG:7844 degrees.

Observed versus assumed:

- Observed: none. No request was made to the service.
- Assumed from the story: the field `state_code_2021`, with Western Australia as the string
  `'5'`, and the query parameters (`where`, `outFields`, `outSR`, `returnGeometry`, `f`).
- Invented: every other field name (`objectid`, `state_name_2021`, `area_albers_sqkm`),
  the area value, the aliases and the coordinates.

Verify the response shape against the live service on the first real
`accu-tracker ingest abs-states --yes`.
