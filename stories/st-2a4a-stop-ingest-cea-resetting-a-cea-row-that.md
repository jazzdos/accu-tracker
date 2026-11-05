---
id: st-2a4a
title: Stop ingest cea resetting a CEA row that was set to true
type: bug
priority: P3
depends_on: []
discovered_from: st-5986
touches: [src/accu_tracker/cea.py, src/accu_tracker/fetchlog.py, tests/test_cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
parked_complexity: routine
---

## Description

ingest_cea always passes CEA_REDISTRIBUTE_PUBLIC false (src/accu_tracker/cea.py:63 and :208), and fetchlog.record_fetch rewrites a row whose redistribute_public differs. After the CEA row in data/SOURCES.md is set to true the next ingest cea silently resets it, which dirties the tracked file and withholds cea.geojson and every CEA trend row with no signal as to why. It fails closed. Fix by keeping an existing row's redistribute_public and licence once a row exists, so data/SOURCES.md is the only authority after the first fetch. Held while no publish is assumed; it must be done before any public flip.

## Acceptance Criteria

- [ ] ingest cea keeps the redistribute_public value of an existing row
- [ ] A test sets the CEA row to true then runs ingest cea and asserts the row is unchanged
- [ ] A first fetch with no row still records false

## Implementation Plan

## Implementation Notes

## Questions

- 2026-11-05T14:28:53.910Z: Held under Jarrod's no publish assumption of 2026-11-05. This must be done before any public flip. Unpark it when publishing resumes?
