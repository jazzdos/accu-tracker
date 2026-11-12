---
id: st-a899
title: Set PROJ_DATA in the monthly unit to stop a false PROJ error in the journal
type: bug
priority: P3
depends_on: []
discovered_from: st-58ec
touches: [system/**, tests/test_system_units.py]
exclusive: false
created: 2026-11-03
updated: 2026-11-12
---

## Description

accu-tracker.service runs without an activated environment and sets no PROJ_DATA, so importing pyogrio prints 'ERROR 1: PROJ: proj_create_from_database: Open of <env>/share/proj failed' once per process. It does not change results: on luminosity on 2026-11-03, curate of the 2026-09-17 boundaries with and without PROJ_DATA wrote Parquet files with the same SHA-256, and PROJ_DATA removes the line. The C-level reason for the message was not traced. Left out of the install because it is journal noise, but an ERROR line on every run reads like a failure.

## Acceptance Criteria

- [ ] tests/test_system_units.py asserts the service template sets PROJ_DATA to @ENV_PREFIX@/share/proj
- [ ] After reinstalling on luminosity
- [ ] the journal for a manual run of accu-tracker.service has no 'ERROR 1: PROJ' line

## Implementation Plan

## Implementation Notes

- 2026-11-03T10:40:31.957Z: Premise was wrong, not needed. The false PROJ line only prints when pyogrio is imported first. The real command imports accu_tracker.cli, which stays silent: the 2026-11-03 journal of the unit has no such line, and curate after importing accu_tracker.cli in the unit's environment, with and without PROJ_DATA, wrote Parquet files with the same SHA-256. Moved to backlog because the CLI has no cancel; drop it from the board if you prefer.
- 2026-11-12T03:11:28.572Z: 2026-11-12: closed without code at Jarrod's ask (drop from the board). The premise was disproved on 2026-11-03: the installed unit's journal has no PROJ error line. The CLI has no cancel, so this is closed with --allow-empty --allow-unplanned and archived. Its acceptance criteria were not implemented.

## Questions
