---
id: st-db11
title: Group parcels into Sentinel-2 load units
type: feature
epic: st-674b
priority: P1
depends_on: []
touches: [src/accu_tracker/load_units.py, tests/test_load_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3: the 4,588 parcels of the 191 projects are grouped into load units, so each Sentinel-2 load covers a parcel or a cluster of adjacent parcels rather than a whole project's bounding box. A unit is a single parcel, or parcels of the same project merged when their EPSG:3577 bounding boxes overlap after a small buffer (transitively: A overlaps B and B overlaps C puts all three in one unit). Units never span projects, because statistics are per project.

Add a pure function (new module, e.g. `src/accu_tracker/load_units.py`) that takes parcel geometries with project ids in EPSG:7844 and a buffer in metres, asserts the CRS with `geoframe.crs.expect_epsg`, works in EPSG:3577, and returns load units each carrying its project id, parcel ids, union geometry and EPSG:3577 bounding box. Parcels come from the curated boundaries (`src/accu_tracker/boundaries.py`); check whether the curated file keeps one row per parcel and record the parcel identifier used.

## Acceptance Criteria

- [ ] Two parcels of one project whose bounding boxes overlap after the buffer form one unit (pytest).
- [ ] A third parcel of the same project far from both forms its own unit (pytest).
- [ ] Parcels A, B, C where only A-B and B-C overlap form one unit (pytest).
- [ ] Overlapping parcels of two different projects stay in two units (pytest).
- [ ] Every input parcel appears in exactly one unit (pytest property over a fixture of at least 10 parcels).
- [ ] Input not in EPSG:7844 raises (pytest).
- [ ] Unit bounding boxes are in EPSG:3577 metres (pytest checks against a hand-computed box).
