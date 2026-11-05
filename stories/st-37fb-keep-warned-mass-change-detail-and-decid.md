---
id: st-37fb
title: Keep warned mass change detail and decide whether it holds a publish
type: bug
priority: P3
depends_on: []
discovered_from: st-e9a0
touches: [dbt/tests/warn_mass_change_on_one_column.sql, src/accu_tracker/monthly.py, tests/test_dbt_warnings.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
parked_complexity: routine
---

## Description

On accu-tracker monthly --publish a warned mass change prints only the test name at src/accu_tracker/monthly.py:231, then export and upload run and Kuma reports up. dbt/tests/warn_mass_change_on_one_column.sql has no store_failures, so which column changed and how many projects were affected cannot be read afterwards. This is not a defect while nothing is public. It does apply if --publish is still on the monthly unit at a run with changes. Held while no publish is assumed; it must be settled before any public flip.

## Acceptance Criteria

- [ ] warn_mass_change_on_one_column has store_failures true and a test reads the stored column and count
- [ ] Epic st-cc44 records a decision on whether a warned mass change holds export and upload once the site is public

## Implementation Plan

## Implementation Notes

## Questions

- 2026-11-05T14:28:53.985Z: Held under Jarrod's no publish assumption of 2026-11-05. This must be done before any public flip. Unpark it when publishing resumes?
