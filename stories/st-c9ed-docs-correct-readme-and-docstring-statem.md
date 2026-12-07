---
id: st-c9ed
title: "Docs: correct README and docstring statements that disagree with the code"
type: chore
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while writing docs/method.md and docs/data-reference.md on 2026-12-07; both follow the code. Disagreements: (1) README monthly section and load_offsets_tables docstring say the offsets load fills four tables; OFFSETS_LOADERS loads six (adds the ring trend and ring land fraction). (2) system/README.md Publishing names three offsets files; export.py writes four plus offset-points and wa-boundary. (3) README and the dbt var comment call min_observations clear observations; the code filters on observation_count. (4) docs/research/2026-11-18-wa-offsets-ndvi-run.md still describes the old 0.005 slope-cutoff classes (add a superseded note, do not rewrite history). (5) README and export.py docstring describe fund_only_offsets as fund-only offsets; the code counts every current offset with no curated polygon. (6) schema.yml describes baseline_available as an earlier Sentinel-2 year existing; the code is registration_year >= 2017. (7) README says surroundings_* fields are null or not_compared with no ring; surroundings_class is never null (not_compared, reason no_ring). (8) README says ring_ndvi_median is null unless compared; it is also null when the ring has no result that year. (9) AGENTS.md and site README name two Sentinel-2 families; s2_trend.FAMILIES has three (no WA project in other vegetation).

## Acceptance Criteria

- [ ] Each listed statement matches the code
- [ ] or the code is changed by its own story
- [ ] tests/test_offsets_docs.py and the rest of the suite pass

## Implementation Plan

## Implementation Notes

## Questions
