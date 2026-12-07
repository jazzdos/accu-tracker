---
id: st-615b
title: "Site: popup family text and 'clear observations' wording versus the code"
type: chore
priority: P3
depends_on: []
discovered_from: st-c9ed
touches: []
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while planning st-c9ed on 2026-12-07. That story is docs-only, so it left two site statements alone. (1) site/dashboard.js (about lines 404-406, pinned by tests/test_site.py about line 800) labels a project outside environmental plantings and plantation forestry as not measured, but s2_trend.FAMILIES also measures other vegetation. No WA project is in other vegetation at the 2026-10-20 register, so no reader sees a wrong label today. (2) site/offsets.html and site/offsets.js say a year needs 'fewer than 3 clear observations' (pinned by tests/test_offsets_site.py). The filter is observation_count >= min_observations, and observation_count is the distinct acquisition times loaded in the year's window (s2_trend.py about line 277; docs/method.md about line 109).

## Acceptance Criteria

- [ ] The popup's measured-family text follows s2_trend.FAMILIES (or names all three families)
- [ ] with its test updated
- [ ] The offsets page wording for min_observations matches docs/method.md
- [ ] with the pinned test updated
- [ ] tests/test_site.py and tests/test_offsets_site.py pass

## Implementation Plan

## Implementation Notes

## Questions
