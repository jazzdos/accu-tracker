---
id: st-82cd
title: "Milestone 1: monthly ingest and backfill on luminosity"
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-01
updated: 2026-11-21
parked_complexity: routine
---
## Description

Milestone 1 of the stage-2 design (`docs/plans/2026-10-30-stage-2-design.md`, sections 1, 2 and 5): turn the stage-1 pipeline into a monthly run on luminosity and backfill register history from Wayback captures. History only accumulates from the first scheduled run, so this milestone comes first.

Done when (design section 1): the timer has run once unattended, the uptime-kuma monitor reports it, and `snap_project` starts in 2024-04 with dbt tests passing.

Constraints for every child story:
- Metered connection: nothing downloads without `--yes`; tests use offline fixtures and injected fetch functions. Agents never install packages.
- The timer makes no git writes: fetch dates and checksums go to a manifest in the data root; `data/SOURCES.md` changes only when a dataset or its terms change.
- Raw snapshots stay append-only (AGENTS.md rules).

Human steps (Jarrod, not stories):
1. Approve and install user-level micromamba and the `accu-tracker` env on luminosity; clone both repos into `~/projects/` with editable installs.
2. Seed `/mnt/data/accu-tracker` from lux by rsync (about 233 MB); luminosity holds the primary copy afterwards.
3. Create the uptime-kuma push monitor and put its push URL in the credential file `system/README.md` names.
4. Run `system/install.sh`, start the service once by hand, then let the timer fire.
5. Add the luminosity inventory and ops log entries (standards `profiles/ops.md`).
6. Run `accu-tracker ingest wayback --yes` (about 7.5 MB) unless an agent is approved to run it in the header-mapping story.

## Implementation Notes

- 2026-11-01T03:04:17.524Z: Human step 1 done 2026-11-01 (geospatial-framework session): user-level micromamba 2.9.0 at ~/.local/bin/micromamba on luminosity, root prefix ~/micromamba, env accu-tracker built from environment.yml; clones at ~/projects/accu-tracker (d18e9fd) and ~/projects/geospatial-framework (bbf62e5) with editable installs of accu-tracker and geoframe. ruff, ruff format, mypy and pytest (99 passed) pass in the env on luminosity. Also in place: op 2.41.0 at ~/.local/bin/op and the luminosity service-account token at ~/.config/credstore/op-service-account-token (mode 600) for LoadCredential=. Standards inventory commit 37e3169. Steps 2 to 6 remain.
- 2026-11-01T03:26:05.184Z: Human steps 2, 3 and 5 done 2026-11-01 (geospatial-framework session). Step 2: /mnt/data/accu-tracker created on luminosity (jarrod:jarrod, 755) through a root docker container, since sudo now needs the password (media-server ADR 0010), then seeded from lux by rsync, 14 files, 234M, SHA-256 matched. Step 3: Uptime Kuma push monitor #20 accu-tracker-monthly (heartbeat 3024000 s, 1 retry at 86400 s, luminosity notification); the push URL, with no query string, is at ~/.config/credstore/accu-tracker-kuma-push-url (mode 600) and in the luminosity 1Password vault. system/README.md must name that path (st-58ec note). Step 5: media-server ops-log entry 9dd0922 (pushed) and standards inventory d3bc038 cover steps 1 to 3; the install itself needs its own entries. Remaining: step 4 (waits on st-9bba, st-dceb, st-58ec) and step 6.
- 2026-11-03T10:40:32.110Z: 2026-11-03, on Jarrod's approval: human step 6 done on luminosity (ingest wayback --yes: created 13, skipped 2 truncated captures; 14 register dates from 2024-04-12; dbt build passed). Human step 4 done up to the timer: install.sh run with publishing on, manual start finished with Result=success including the Kuma push. Human step 5: docs/ops-log.md and the luminosity inventory written. Still open for the done condition: the timer running once unattended, first firing 2026-12-02 04:30 UTC, and monitor #20 reporting it.
- 2026-11-05T23:45:18.810Z: 2026-11-06: --publish removed from the installed monthly unit on luminosity at Jarrod's ask (no publish). The 2 Dec run builds without export or upload, so the 'published manifest changed' done condition cannot be met as written. Backup ~/.config/systemd/user/accu-tracker.service.bak-20261106; ops-log entry d537b2b.
- 2026-11-12T03:11:23.335Z: Jarrod, 2026-11-12: closure option (b). A worker closes this epic with --allow-empty once Jarrod confirms its done condition is met. It stays parked until then.
- 2026-11-18T06:42:11.879Z: 2026-11-18 ~14:10 AWST: Jarrod chose to wait for the unattended timer run of 2026-12-02 15:30 AEDT rather than accept the manual start of 2026-11-03 in its place. That run is also the first unattended run with --offsets (st-ab3d, approved 2026-11-18). Epic stays parked.
- 2026-11-20T07:27:54.485Z: Owner, 2026-11-20: took the recommended option, wait. The epic stays parked until the 2026-12-02 timer run has fired unattended, Uptime Kuma has reported it and snap_project starts in 2024-04 with dbt tests passing; close it after that.
- 2026-11-21T14:40:45.070Z: Jarrod, 2026-11-21: closure option (b), the worker's recommended answer. A worker closes this epic with --allow-empty once Jarrod confirms the three facts: the timer has run unattended, uptime-kuma reports that run, and snap_project starts in 2024-04 with dbt tests passing. The timer was installed 2026-11-03 and fires on the 2nd of each month at 04:30 UTC, so the first unattended run is 2026-12-02. It stays parked until then.

## Questions

- 2026-11-01T04:10:22.437Z: Milestone 1 epic st-82cd is a container whose done condition needs your actions: run system/install.sh on luminosity, start the service once by hand and let the timer fire unattended (human step 4, waits on st-9bba and st-dceb landing), add the install's inventory and ops-log entries, and run 'accu-tracker ingest wayback --yes' (about 7.5 MB, human step 6) unless you approve an agent to run it. Its child stories (st-9bba, st-b09e, st-b12e, st-dceb, st-e821, st-f073; st-58ec is done) are worked separately. Options: (a) keep the epic parked until the timer has run, uptime-kuma reports it and snap_project starts in 2024-04 with dbt tests passing, then close it yourself; (b) have a worker close it with --allow-empty once you confirm those three facts. Which do you want?
