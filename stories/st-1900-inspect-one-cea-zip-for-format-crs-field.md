---
id: st-1900
title: "Inspect one CEA zip for format, CRS, fields and licence"
type: spike
epic: st-674b
priority: P1
depends_on: []
touches: [docs/research/**, tests/fixtures/cea/**]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 3 lists two unverified facts that the CEA work depends on: the file format inside the CER Carbon Estimation Area (CEA) zips, and the CEA licence. Answer both on one zip before CEA ingest is written.

The zips are linked from the register column "Carbon Estimation Area mapping file URL" (`cea_mapping_file_url` in `src/accu_tracker/schema.py`), with URLs of the form `https://cer.gov.au/sites/default/files/projectFiles/<ID>_CEA.zip`. Pick one from the 191-project WA subset (the `STATES` and `FAMILIES` filters in `src/accu_tracker/s2_trend.py`). Fetch it once (Jarrod approved this single download at board time) into the data root under `raw/cea-spike/`, never into the repo. Read it with pyogrio; record format, member files, layer count, CRS (from the `.prj` or equivalent), field names and types, feature count, geometry type and validity. Find the licence on the CER site (copyright or disclaimer page covering project files) and record the URL and wording, plus whether derived outputs may be published (`redistribute_public`).

Output: `docs/research/2026-10-30-cea-zip-format.md` and a synthetic fixture zip under `tests/fixtures/cea/` with the same format, CRS and field schema but invented geometries (two small polygons, one deliberately outside a fixture project area), built by a script committed beside it.

## Acceptance Criteria

- [ ] `docs/research/2026-10-30-cea-zip-format.md` records the source URL, fetch date, SHA-256, format and member files, CRS with EPSG code, field names and types, feature count, geometry type and validity count.
- [ ] The note records the licence URL, the quoted licence wording, and a `redistribute_public` value with the reason.
- [ ] `tests/fixtures/cea/` holds a fixture zip and the script that builds it; rerunning the script reproduces the zip's SHA-256.
- [ ] `pyogrio.read_info` on the fixture zip reports the same CRS, geometry type and field names as the note (pytest).
- [ ] No real CEA file is committed (`git ls-files tests/fixtures/cea` lists only the synthetic zip and its script).
