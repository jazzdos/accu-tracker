---
id: st-58ec
title: Add systemd user units and an install script for the monthly run
type: feature
epic: st-82cd
priority: P1
depends_on: []
touches: [AGENTS.md, docs/research/framework-findings.md, system/README.md, system/accu-tracker.service, system/accu-tracker.timer, system/install.sh, tests/test_system_install.py, tests/test_system_readme.py, tests/test_system_units.py]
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

## Implementation Notes

- 2026-11-01T03:18:56.900Z: Credential already in place on luminosity (2026-11-01, Jarrod-approved): the Uptime Kuma push monitor is #20 accu-tracker-monthly (Push, 35-day interval, 1 retry after 1 day, luminosity notification). Its push URL, without query string, is in ~/.config/credstore/accu-tracker-kuma-push-url (dir 700, file 600), e.g. LoadCredential=kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url and ExecStartPost=/bin/sh -c 'curl -fsS -m 10 -o /dev/null "$(cat "$CREDENTIALS_DIRECTORY/kuma-push-url")?status=up&msg=OK"'. Copy in 1Password: luminosity vault item 'accu-tracker Kuma push URL (luminosity)'. system/README.md should name this path. Other facts: micromamba env prefix is ~/micromamba/envs/accu-tracker (binary ~/.local/bin/micromamba), data root /mnt/data/accu-tracker is seeded, ~/dataplatform/bin/timer_guard.sh and media-failure@.service exist, linger is on.

## Implementation Plan

## Verified state (worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-58ec)

- `system/` does not exist. `accu-tracker monthly` does not exist in `src/accu_tracker/cli.py` (sibling story); nothing here may import or run it. Tests never touch systemd, ssh or the network.
- No prerequisite is missing: the story only adds files under `system/`, three test files under `tests/`, and one row in `docs/research/framework-findings.md`.
- The findings log's first table ends with the `| st-5464 | ...` row (line 71, just before `## Real-data run`). The new row goes directly after it. Columns (7): Step, Framework says, What happened, Severity, Classification, Proposed change, Where.
- Gates: `conda run -n accu-tracker pytest -q`; `conda run -n accu-tracker ruff check src tests notebooks`; `conda run -n accu-tracker ruff format --check src tests notebooks`; `conda run -n accu-tracker mypy src`; `bash -n system/install.sh`; `shellcheck system/install.sh` (installed at /opt/homebrew/bin/shellcheck, advisory, fix findings).
- No commits (orchestrator commits). Do not edit `stories/` or `.agents/`. No push URL, token or `http` URL anywhere in the repo.

## Shared contract (fixed names all tasks use)

- Unit templates carry two placeholders, `@ENV_PREFIX@` (micromamba env prefix) and `@DATA_ROOT@` (data root). `install.sh` substitutes both. Defaults: `$HOME/micromamba/envs/accu-tracker` and `/mnt/data/accu-tracker`.
- Credential name `kuma-push-url`, source file `%h/.config/credstore/accu-tracker-kuma-push-url` (the URL reaches the unit only via `LoadCredential=`).

## Steps

1. `system/accu-tracker.timer` and `system/accu-tracker.service` (task t1). Tests in `tests/test_system_units.py` parse both files with a small section/key parser that keeps repeated keys as lists. They prove: timer has `OnCalendar=*-*-02 04:30:00 UTC`, `Persistent=true`, `WantedBy=timers.target`; service has `Type=oneshot`, `After=` and `Wants=network-online.target`, `OnFailure=media-failure@%p.service`, an `Environment=ACCU_TRACKER_DATA=@DATA_ROOT@` line, an `ExecStart` that starts with `%h/dataplatform/bin/timer_guard.sh -n accu-tracker --` and ends with `accu-tracker monthly --yes`, an `ExecStartPost=` whose command mentions `CREDENTIALS_DIRECTORY` and `kuma-push-url`, and a `LoadCredential=kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url` line; and no file under `system/` matches `https?://`, `/api/push/` or `token=` (a secret-leak guard that also covers the README written in t3).
2. `system/install.sh` (task t2), executable, `bash -n` clean, shellcheck clean. Tests in `tests/test_system_install.py` run it as a subprocess with `HOME` set to `tmp_path`. They prove: `bash -n` exits 0; `--dry-run` prints the two target paths under `$HOME/.config/systemd/user/` and the `daemon-reload` and `enable --now accu-tracker.timer` commands, and leaves the temp HOME empty; a real run with `SYSTEMCTL=true` writes both units with no placeholder left, the env prefix in `ExecStart` and `PATH`, and the data root in `ACCU_TRACKER_DATA`; `--env-prefix` and `--data-root` overrides are substituted; a stub `SYSTEMCTL` script records exactly `--user daemon-reload` then `--user enable --now accu-tracker.timer`; a rerun overwrites cleanly; an unknown option exits 2; a path with a space or shell metacharacter is rejected before anything is written.
3. `system/README.md` (task t3). Test `tests/test_system_readme.py` proves the README names each human step (env install, data-root seed, credential path and mode 0600, uptime-kuma push monitor, install, first manual start, inventory and ops log entries) and the exact credential path `~/.config/credstore/accu-tracker-kuma-push-url`. Also adds the findings row and a `system/` line in the AGENTS.md layout block.
4. Run the full gate list above; all must be green.
