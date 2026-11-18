---
id: st-ab3d
title: Enable the offsets steps in the monthly unit on luminosity
type: chore
epic: st-64d0
priority: P2
depends_on: [st-e8d2, st-7400]
touches: [system/**, tests/test_system_units.py, docs/ops-log.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-18
parked_complexity: routine
---
## Description

This is a held operational story. The monthly timer on luminosity runs `accu-tracker monthly --yes --publish` (`system/accu-tracker.service`, installed with `system/install.sh`; see `system/README.md`). The offsets steps run only with `--offsets`. This story adds the flag to the unit so the offsets register is fetched each month.

Unless a note on this story records Jarrod's say-so, park the story with a question. The question states that the Milestone 1 story st-82cd waits on the timer run of Wednesday 2 December 2026 and asks whether to enable the flag before or after that run.

After the say-so, in this order: write the `docs/ops-log.md` entry (the rule in that file is that the entry comes before any unit file is edited on a host), change `ExecStart` in `system/accu-tracker.service` to add `--offsets`, update `tests/test_system_units.py`, get the change to luminosity (a push of main needs Jarrod's say-so), reinstall the unit with `system/install.sh` using the publishing options recorded in the 2026-11-03 ops-log entry, and confirm the installed unit. Never interrupt a run in progress.

Standing rules: docs are flat factual prose with no em dashes; install no packages; no secret or key enters git.

## Acceptance Criteria

- [ ] A note on this story records Jarrod's say-so and its date before any change
- [ ] `docs/ops-log.md` has an entry for the unit change with date, host, what, why and backup path, committed before the commit that edits `system/accu-tracker.service`
- [ ] `ExecStart` in `system/accu-tracker.service` runs `accu-tracker monthly --yes --publish --offsets`, and `tests/test_system_units.py` asserts it
- [ ] The ops-log entry or a note on this story quotes the `ExecStart` line of `systemctl --user cat accu-tracker.service` on luminosity, showing `--offsets`
- [ ] `systemctl --user list-timers accu-tracker.timer` on luminosity still shows the next run, quoted in the note

## Questions

- 2026-11-16T11:29:40.424Z: Enable --offsets in the monthly unit on luminosity (ExecStart becomes accu-tracker monthly --yes --publish --offsets)? The Milestone 1 story st-82cd waits on the timer run of Wednesday 2 December 2026. With the flag, that run would also fetch the WA Offsets Register (about 8.6 MB measured on 2026-11-15) and run curate, load, offset history replay and dbt build for the tag offsets after the ACCU publish and build marker; an offsets failure exits 4 and leaves the ACCU outputs standing. No Sentinel-2 download is part of it. The change also needs a push of main (10 commits ahead of origin) and a pull on luminosity before reinstalling the unit with system/install.sh. Options: enable before the 2 December run, enable after it, or leave it off for now.

## Implementation Notes

- 2026-11-18T05:57:55.991Z: 2026-11-18 ~14:00 AWST: Jarrod's say-so: 'turn on now' (answer to the park question: enable --offsets in the monthly unit now, before the 2 December 2026 timer run). Taken as covering the whole option the question named: ops-log entry first, ExecStart change and test, push of main, git pull --ff-only on luminosity, reinstall with system/install.sh using the publishing options (--upload-bucket jazzdos-accu-tracker-data --distribution-id E4JUOXE3BTAS2), confirm the installed unit and timer. Waits for st-608a to close (both touch tests/**); never interrupt a run in progress.
