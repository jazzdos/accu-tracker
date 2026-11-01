---
id: st-58ec
title: Add systemd user units and an install script for the monthly run
type: feature
epic: st-82cd
priority: P1
depends_on: []
touches: [system/**, tests/test_system_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 2: user-level systemd units on luminosity fire the monthly run on the 2nd at 04:30 UTC, clear of the existing 03:00 and 03:40 jobs. They follow luminosity's existing pattern: units in `~/.config/systemd/user/`, `Type=oneshot`, `After=` and `Wants=network-online.target`, `ExecStart=%h/dataplatform/bin/timer_guard.sh -n accu-tracker -- <command>` (flock plus bounded retry; it exits 0 when a previous run still holds the lock), `OnFailure=media-failure@%p.service` (Discord alert), timers with `OnCalendar=... UTC` and `Persistent=true`. luminosity runs systemd 255 (checked 2026-10-30).

The command is `accu-tracker monthly --yes` from the micromamba env, with `Environment=ACCU_TRACKER_DATA=/mnt/data/accu-tracker`. On success an uptime-kuma push runs in `ExecStartPost=` (so it runs only after `ExecStart` succeeds; a missed month therefore alerts). The push URL carries a token: it reaches the unit through `LoadCredential=` from a file outside the repo (STANDARDS: headless secrets via `LoadCredential=`), never as a literal in the repo.

Files: `system/accu-tracker.service`, `system/accu-tracker.timer`, `system/install.sh`, `system/README.md`. `install.sh` substitutes the env prefix and data root, copies the units to `$HOME/.config/systemd/user/`, runs `systemctl --user daemon-reload` and `enable --now accu-tracker.timer`; `--dry-run` prints the actions and writes nothing; the `systemctl` binary is overridable (e.g. `SYSTEMCTL=true`) for tests. The command itself lands in a sibling story; the name is fixed by the design.

## Acceptance Criteria

- [ ] `system/accu-tracker.timer` contains `OnCalendar=*-*-02 04:30:00 UTC` and `Persistent=true` (pytest parses the unit).
- [ ] `system/accu-tracker.service` contains `Type=oneshot`, `After=network-online.target`, `Wants=network-online.target`, `OnFailure=media-failure@%p.service`, an `Environment=ACCU_TRACKER_DATA=` line, and an `ExecStart` that starts with `%h/dataplatform/bin/timer_guard.sh -n accu-tracker --` and ends with `accu-tracker monthly --yes` (pytest).
- [ ] The service has an `ExecStartPost=` push that reads its URL from the credential directory and a matching `LoadCredential=` line; no file under `system/` contains an `http` URL with a token or `/api/push/` path segment (pytest).
- [ ] `bash -n system/install.sh` exits 0.
- [ ] `system/install.sh --dry-run` with `HOME` set to a temp dir prints the target unit paths and systemctl commands and creates no files (pytest).
- [ ] `system/install.sh` with `HOME` set to a temp dir and `SYSTEMCTL=true` writes both units with the env prefix and data root substituted (pytest).
- [ ] `system/README.md` lists the human steps: env install, data-root seed, credential file path and mode 0600, uptime-kuma push monitor, install, first manual start, inventory and ops log entries.
