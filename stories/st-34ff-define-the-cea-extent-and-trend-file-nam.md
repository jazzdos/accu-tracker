---
id: st-34ff
title: Define the CEA extent and trend file names once
type: chore
priority: P3
depends_on: [st-9358]
discovered_from: st-5986
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/export.py, src/accu_tracker/preflip.py, src/accu_tracker/cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

Review of d9e7c6a..669c31f found the row-level CEA gate wired by hand. The extent value is defined at src/accu_tracker/s2_trend.py:76 (EXTENT_CEA) and at export.py:111 and preflip.py:38 (CEA_EXTENT). The trend file pair is repeated at export.py:493 and preflip.py:39. The predicate at export.py:426 and preflip.py:134 builds a skip message only to answer a yes or no question. TABLE_SOURCES['trend'] omits the conditional CEA source. cea.py already imports s2_trend, so importing EXTENT_CEA adds no new dependency. This waits for st-9358, which changes s2_trend.py. No behaviour change. fct_vegetation_summary has no extent column and is not exported today, so it stays out of scope.

## Acceptance Criteria

- [ ] EXTENT_CEA is defined once in s2_trend.py and imported by export.py and preflip.py
- [ ] CEA_TREND_FILES is defined once in export.py and used by export.py and preflip.py
- [ ] cea_redistributable(sources_md) returns a bool and cea_skip_reason is built on it
- [ ] The predicates in export.py and preflip.py call cea_redistributable
- [ ] A comment at TABLE_SOURCES['trend'] names the conditional CEA source
- [ ] Existing export and preflip tests pass without edits to their assertions

## Implementation Plan

## Implementation Notes

## Questions
