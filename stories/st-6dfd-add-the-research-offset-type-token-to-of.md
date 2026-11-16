---
id: st-6dfd
title: Add the Research offset type token to offset_type_tokens()
type: bug
priority: P2
depends_on: []
discovered_from: st-7400
touches: [dbt/macros/**, dbt/models/staging/**, dbt/tests/**, tests/**]
exclusive: false
created: 2026-11-16
updated: 2026-11-16
---

## Description

The first real WA offsets snapshot (as_of 2026-11-15, profiled in docs/research/2026-11-16-wa-offsets-first-snapshot.md) raised one dbt warning: warn_unknown_offset_type_token returned 2 rows, 2 offsets carrying the token Research, which is not in the macro offset_type_tokens() in dbt/macros/offsets.sql. The macro feeds dbt/models/staging/stg_offset_rows.sql and dbt/tests/warn_unknown_offset_type_token.sql. Out of scope for st-7400, which only profiled the snapshot. Add Research to the token list with whatever per-token handling the other tokens get, and keep the warning test for any further unknown token. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; no change to data/SOURCES.md.

## Acceptance Criteria

- [ ] dbt/macros/offsets.sql offset_type_tokens() includes Research
- [ ] A test builds the offsets models on a row whose offset type includes Research and asserts warn_unknown_offset_type_token returns 0 rows for it
- [ ] while a row with a made-up token still makes it return 1 row
- [ ] pytest -q passes

## Implementation Plan

## Implementation Notes

## Questions
