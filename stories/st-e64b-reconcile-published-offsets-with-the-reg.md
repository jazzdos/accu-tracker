---
id: st-e64b
title: Reconcile published offsets with the register and list 20 for hand check
type: feature
epic: st-e01d
priority: P2
depends_on: [st-c610]
touches: [notebooks/**, docs/research/framework-findings.md, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

V1 of the offsets validity epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6). Check that the published offsets match the register they come from.

Add a notebook (generated like the existing ones by `notebooks/make_notebooks.py`) that reads the latest raw offsets snapshot under `<data root>/raw/offsets/<as_of>/` and the published export (local copy from story 1 of the v2 epic, or the DuckDB marts), and reports: offset count in the register snapshot versus the export; ids present in one and not the other, with the reason where the pipeline records one (`no_trend_reason`, missing geometry); stated versus computed area outliers (ratio outside 0.5 to 2). It then draws a seeded random sample of 20 offset ids and writes them, with only published fields, to `outputs/v1-hand-check.csv` with empty columns for Jarrod's hand check against the register's own viewer (WA Offsets Register map). Jarrod does the hand check; the story ends when the notebook and its empty checklist exist.

## Acceptance Criteria

- [ ] The notebook runs top to bottom on the test fixture data root in a test (as the existing notebook tests do) and writes the reconciliation table and `outputs/v1-hand-check.csv`
- [ ] The sample uses a fixed seed recorded in the notebook, and a test asserts the same seed gives the same 20 ids
- [ ] `outputs/v1-hand-check.csv` columns are only published fields plus empty check columns; a test asserts no withheld field name appears
- [ ] `docs/research/framework-findings.md` has an entry for this notebook's framework touchpoints
- [ ] pytest -q passes
