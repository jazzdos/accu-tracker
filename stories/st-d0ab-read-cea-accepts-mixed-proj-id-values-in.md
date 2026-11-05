---
id: st-d0ab
title: read_cea accepts mixed PROJ_ID values in an exception zip
type: bug
priority: P2
depends_on: []
discovered_from: st-f45d
touches: [src/accu_tracker/cea.py, tests/test_cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

read_cea (src/accu_tracker/cea.py) accepts a zip when every PROJ_ID is in {project_id, CEA_EXCEPTIONS[pid].proj_id}. For ERF170453 a zip holding one feature with ERF170453 and another with ERF270453 is accepted, although the exception documents a zip whose PROJ_ID is ERF270453 throughout, so a mix is drift. Found while adding tests in tests/test_cea.py; pinned by test_read_cea_erf170453_mixed_proj_ids_are_an_error (xfail strict).

## Acceptance Criteria

- [ ] read_cea raises ValueError starting with the zip name when an exception zip has more than one distinct PROJ_ID value
- [ ] all-ERF170453 and all-ERF270453 zips for project ERF170453 are still accepted
- [ ] the xfail marker on test_read_cea_erf170453_mixed_proj_ids_are_an_error is removed

## Implementation Plan

## Implementation Notes

## Questions
