---
id: st-b665
title: "Export: gate touches_cea in offset-overlap on the CEA source row"
type: bug
priority: P2
depends_on: []
touches: []
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while checking docs/data-reference.md on 2026-12-07. offset-overlap's touches_cea is computed from curated/cea.parquet whenever that file exists (src/accu_tracker/offsets.py:806-808), but TABLE_SOURCES['offset-overlap'] (src/accu_tracker/export.py:130) lists only the offsets, register and areas sources. A false or missing CEA row in data/SOURCES.md therefore would not withhold touches_cea, unlike the CEA-extent trend rows, which cea_redistributable withholds. No live exposure today: both CEA rows are true.

## Acceptance Criteria

- [ ] With the CEA row false or missing
- [ ] the export publishes offset-overlap without CEA-derived values (touches_cea null or the column withheld
- [ ] as the trend rows' precedent does) and the manifest says why
- [ ] With the CEA row true
- [ ] offset-overlap is unchanged
- [ ] tests/test_export.py covers both cases; docs/data-reference.md and README describe the rule

## Implementation Plan

## Implementation Notes

## Questions
