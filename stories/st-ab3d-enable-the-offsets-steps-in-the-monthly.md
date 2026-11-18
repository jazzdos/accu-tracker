---
id: st-ab3d
title: Enable the offsets steps in the monthly unit on luminosity
type: chore
epic: st-64d0
priority: P2
depends_on: [st-e8d2, st-7400]
touches: [AGENTS.md, README.md, docs/ops-log.md, system/README.md, system/accu-tracker.service, tests/test_monthly.py, tests/test_system_units.py]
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
- 2026-11-18T07:14:10.665Z: 2026-11-18: plan recorded (planner sonnet; one batch: A ops-log entry, B unit ExecStart + tests/test_system_units.py, C AGENTS.md, README.md, system/README.md). build-flow wee26amh9 (run wf_a22d94f8-357) launched from .worktrees/st-ab3d. Checked system/accu-tracker.service: OnFailure=media-failure and the Kuma push is ExecStartPost, so an offsets failure (exit 4) fails the unit, alerts, and sends no Kuma push for that month; ACCU outputs stand.
- 2026-11-18T07:33:45.402Z: 2026-11-18: build-flow wee26amh9 blocked after task A: task B asked to confirm (1) its rename of tests/test_monthly.py test_monthly_unit_does_not_pass_offsets to test_monthly_unit_passes_offsets and (2) the stale AGENTS.md and system/README.md text. Resolved by the orchestrator: (1) approved, the old test guarded the hold this story lifts; (2) task C's scope in the same batch. Relaunched as wrib3o7gs (run wf_ecd13578-da9) with A and B verify-only and C to run.
- 2026-11-18T08:08:36.133Z: 2026-11-18: build-flow wrib3o7gs (wf_ecd13578-da9) finished tasks A, B and C; blocked only on the two-commit split, which the orchestrator does. ruff check, ruff format --check and mypy pass; full pytest running before commit. Luminosity precheck: accu-tracker.service inactive, timer never fired (next Wed 2026-12-02 15:30 AEDT), ~/projects/accu-tracker clean at bb6d6b8, installed ExecStart ends 'monthly --yes --publish'.
- 2026-11-18T08:32:58.431Z: 2026-11-18: full pytest on the build tree had 2 failures, both fixed: README re-wrap split the pinned MONTHLY_OFFSETS_STEPS phrase across a line (rejoined), and an untracked gitignored Finder .DS_Store in tests/fixtures/offsets (removed). Rerun of every README-reading test: 180 passed, 1 skipped; ruff/format/mypy clean. Commits fd3a37f (ops-log alone) and 73fb2bf (unit, tests, docs) on story/st-ab3d. Running story done.
- 2026-11-18T08:51:46.695Z: 2026-11-18 luminosity install done. Main pushed to 3567eef (st-ab3d commits fd3a37f ops-log, 73fb2bf unit/tests/docs, merge 0922013). On luminosity: accu-tracker.service inactive and no accu-tracker process before the change; unit backed up to ~/.config/systemd/user/accu-tracker.service.bak-20261118; ~/projects/accu-tracker fast-forwarded bb6d6b8 -> 3567eef; system/install.sh --upload-bucket jazzdos-accu-tracker-data --distribution-id E4JUOXE3BTAS2 exit 0. systemctl --user cat accu-tracker.service: 'ExecStart=%h/dataplatform/bin/timer_guard.sh -n accu-tracker -- /home/jarrod/micromamba/envs/accu-tracker/bin/accu-tracker monthly --yes --publish --offsets'. systemctl --user list-timers accu-tracker.timer: next Wed 2026-12-02 15:30:00 AEDT, last never; timer enabled, service inactive (not started).

## Implementation Plan

## Verified facts (worktree story/st-ab3d at b528554)

- `system/accu-tracker.service` line 19 ends `... accu-tracker monthly --yes --publish`. `system/install.sh` strips the literal ` --publish` from the rendered content when bucket or distribution id is missing (`content=${content// --publish/}`). So if the template ends `monthly --yes --publish --offsets`, a publishing install renders `... monthly --yes --publish --offsets` and a non-publishing install renders `... monthly --yes --offsets`. No change to install.sh is needed.
- `tests/test_system_units.py` asserts the template ExecStart `.endswith("accu-tracker monthly --yes --publish")` (test_service_exec_start_runs_monthly_under_timer_guard), the publishing install `.endswith("accu-tracker monthly --yes --publish")` (test_install_renders_bucket_and_distribution) and the non-publishing install `.endswith("accu-tracker monthly --yes")` (test_install_without_bucket_renders_empty_values_and_warns). All three change.
- `tests/test_system_install.py` lines 81 and 99 use `in` checks on `monthly --yes`, which still pass. No test checks the "off by default / not passed by the unit" prose in docs (grepped tests/).
- Docs that become wrong: `AGENTS.md` line 45, `README.md` line 250 and the paragraph at README.md lines 302-305, README.md lines 296-300 (the "Without --offsets the monthly run no longer refreshes" sentence stays true for the CLI but should say the unit now passes the flag), `system/README.md` line 3 (command description), line 114 area (only s2 text, leave), and the Tests paragraph at line 141 (mentions "checks the `--publish` command").
- AC 1 is met by the story note (2026-11-18). AC 4 and 5 are host steps done by the orchestrator, not by implementers.

## Steps

1. Append the ops-log entry to `docs/ops-log.md` (task A). It must be its own commit, first (orchestrator commits). Forward-looking form, same four fields as the 2026-11-14 install.sh entry, no claim of outcomes not yet observed, no em dashes.
2. Edit `system/accu-tracker.service` ExecStart to end `monthly --yes --publish --offsets` (task B).
3. Update `tests/test_system_units.py` (task B): template assertion ends with `accu-tracker monthly --yes --publish --offsets`; publishing install ends with the same; non-publishing install ends with `accu-tracker monthly --yes --offsets` and still has no `--publish`. Add one assertion to the template test that `--offsets` is present exactly once in ExecStart. Proves: the template carries the flag, install.sh renders it with and without publishing, and the publish flag removal does not eat or duplicate `--offsets`.
4. Update docs (task C): AGENTS.md line 45, README.md line 250 and the monthly paragraph, system/README.md line 3 and Tests paragraph, so they say the unit passes `--offsets` since 2026-11-18, while the CLI flag itself remains off by default.
5. Verify in order in the worktree with conda env `accu-tracker`: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Also `system/install.sh --dry-run --upload-bucket jazzdos-accu-tracker-data --distribution-id E4JUOXE3BTAS2` prints only `would` lines (no writes).
6. Orchestrator only (not in batches): two commits (ops-log first, then unit/test/docs), story done, push main, then on luminosity check no run in progress, back up the installed unit to `~/.config/systemd/user/accu-tracker.service.bak-20261118`, `git pull --ff-only`, run `system/install.sh --upload-bucket jazzdos-accu-tracker-data --distribution-id E4JUOXE3BTAS2`, quote `systemctl --user cat accu-tracker.service` ExecStart and `systemctl --user list-timers accu-tracker.timer` in a story note.
