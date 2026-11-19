---
id: st-c28f
title: Draw a blind stratified sample and estimate trend class accuracy
type: feature
epic: st-e01d
priority: P2
complexity: hard
depends_on: [st-26c2]
touches: [notebooks/**, docs/research/framework-findings.md, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

V5 of the offsets validity epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6). Estimate how often the trend class agrees with what imagery shows, with confidence intervals.

Depends on the new classes from story 2 of the v2 epic. Add a notebook that draws a stratified random sample of about 25 offsets per tested class (`rising`, `falling`, `no_clear_trend`; fewer where a class has fewer sites), with a recorded seed, and writes a GeoPackage under `outputs/` with the sampled polygons, `offset_id`, `decision_year` and empty label fields (`label`, `confidence`, `note`), and no `trend_class`, so labelling in QGIS is blind. A second notebook section reads the labelled GeoPackage back and computes overall and per-class accuracy with intervals by the method in the `geospatial:accuracy-and-area` skill (stratified estimator, strata weights from the class counts). Jarrod labels the sample in QGIS against imagery; the story ends when both sections exist and the analysis section runs on a test-labelled copy.

## Acceptance Criteria

- [ ] The sampling section, run on the fixture data in a test, writes the GeoPackage with the label fields and without `trend_class`; a test asserts the field list
- [ ] Per-class sample sizes are min(25, class count) and a test asserts them for the fixture
- [ ] The analysis section, run in a test on a copy with synthetic labels, gives the accuracy and standard errors that a hand calculation in the test gives for the same labels
- [ ] The notebook names the accuracy-and-area method it follows and records CRS (EPSG:7844 stored, EPSG:3577 for any area)
- [ ] `docs/research/framework-findings.md` has an entry for the skill and notebook touchpoints
- [ ] pytest -q passes
