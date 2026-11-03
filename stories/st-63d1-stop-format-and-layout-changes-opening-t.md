---
id: st-63d1
title: Stop format and layout changes opening type-2 history rows
type: bug
priority: P2
depends_on: []
discovered_from: st-b09e
touches: [dbt/snapshots/**, dbt/models/staging/**, dbt/macros/**, tests/**]
exclusive: false
created: 2026-11-03
updated: 2026-11-03
---

## Description

The backfilled register history from st-b09e is noisy: the st-b09e planner's probe found 12,244 snap_project rows for 3,088 projects. Three causes: contracted_on is tracked as text and flips between Apr-15, 1/04/2015 and 42095 across captures, opening about 430 rows per flip; tracked columns absent before 2025-07 (agent, crediting_period_end, permanence_start, project_suppressors) open a row for all 2,631 projects on 2025-07-01 as a result of loading absent columns as null; CER reworded method text for 2,027 projects at 2024-10-24. fct_register_changes at the latest date is unaffected (44 changed, 14 new on the probe). Out of scope for st-b09e, which only makes the history load. Whether rows opened at a layout boundary should be suppressed is a decision for Jarrod, so ask before changing that part.

## Acceptance Criteria

- [ ] A pytest shows the same contract date written as Apr-15
- [ ] 1/04/2015 and 42095 opens no new snap_project row
- [ ] Story notes record the snap_project row count on the lux data root before and after the change

## Implementation Plan

## Implementation Notes

## Questions
