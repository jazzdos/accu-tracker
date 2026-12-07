---
id: st-2767
title: Check offsets dropped from offsets.geojson but kept in offset-points
type: task
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while drafting docs/data-reference.md on 2026-12-07. The export drops an offset from offsets-<sha8>.geojson when its simplified polygon is empty (src/accu_tracker/export.py near line 542), but offset-points is built from the stored unsimplified polygon, so such an offset would stay in offset-points. The export.py docstring says the two files hold the same offsets in the same order. Unknown whether any real offset is affected.

## Acceptance Criteria

- [ ] A read-only count on luminosity says how many current offsets have an empty simplified polygon
- [ ] If any
- [ ] offsets and offset-points hold the same offsets (or the docstring and docs/data-reference.md state the difference)
- [ ] with a test

## Implementation Plan

## Implementation Notes

## Questions
