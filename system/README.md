# accu-tracker monthly run on luminosity

Two user-level systemd units run `accu-tracker monthly --yes` on the host `luminosity`. The timer fires on the 2nd of each month at 04:30 UTC, clear of luminosity's existing 03:00 and 03:40 jobs, and `Persistent=true` runs a missed firing at the next start. The service runs the command under `~/dataplatform/bin/timer_guard.sh`, reports failure to Discord, and pushes to an Uptime Kuma monitor after success.

## Files

- `accu-tracker.service`: oneshot unit with `OnFailure=media-failure@%p.service`, an `ExecStartPost=` Uptime Kuma push, and the push URL delivered through `LoadCredential`.
- `accu-tracker.timer`: `OnCalendar=*-*-02 04:30:00 UTC`.
- `install.sh`: substitutes the env prefix and data root into the units, copies them to `~/.config/systemd/user/`, runs `systemctl --user daemon-reload` and `systemctl --user enable --now accu-tracker.timer`.
- `README.md`: this file.

The units are templates. `@ENV_PREFIX@` and `@DATA_ROOT@` are filled in by `install.sh`.

## Human steps

Steps 1 to 4 were done on luminosity on 2026-11-01. They are recorded here so the setup can be rebuilt; do not repeat them on that host.

### 1. Install the environment on luminosity

Done 2026-11-01. The `accu-tracker` environment exists on luminosity at the prefix `~/micromamba/envs/accu-tracker`, and micromamba is at `~/.local/bin/micromamba`. The planned method, per `docs/plans/2026-10-30-stage-2-design.md` section 2, is to create the environment from `environment.yml`. This step needs Jarrod's go-ahead on any new host.

### 2. Seed the data root

Done 2026-11-01. The data root `/mnt/data/accu-tracker` on luminosity was seeded. The planned method, per `docs/plans/2026-10-30-stage-2-design.md` section 2, is to copy the data root from lux with rsync.

### 3. Create the credential file

Done 2026-11-01. The file `~/.config/credstore/accu-tracker-kuma-push-url` holds one line, the Uptime Kuma push URL without its query string. The directory `~/.config/credstore` is mode 0700 and the file is mode 0600. A copy is in 1Password, luminosity vault, item "accu-tracker Kuma push URL (luminosity)". The URL carries a token, so it is never in this repository.

### 4. Create the Uptime Kuma push monitor

Done 2026-11-01. Monitor #20 `accu-tracker-monthly` is a push monitor with a 35-day interval and 1 retry after 1 day, using the luminosity notification. A month with no successful push alerts.

### 5. Install the units

Run from a checkout of this repository on luminosity. Preview first, then install:

```
system/install.sh --dry-run
system/install.sh
```

Options:

- `--env-prefix DIR`: environment prefix, default `$HOME/micromamba/envs/accu-tracker`.
- `--data-root DIR`: data root, default `/mnt/data/accu-tracker`.
- `SYSTEMCTL=<binary>`: environment variable that replaces the `systemctl` binary.

luminosity runs systemd 255 (checked 2026-10-30).

### 6. First manual start

The `accu-tracker monthly` command comes from a separate story. Run this step only after that story is merged and installed on luminosity.

```
systemctl --user start accu-tracker.service
journalctl --user -u accu-tracker.service
systemctl --user list-timers accu-tracker.timer
```

Check the journal for a clean run, check that monitor #20 goes green, and check that the timer lists the next firing on the 2nd at 04:30 UTC.

### 7. Record the host changes

Add a luminosity inventory entry and an ops log entry, following `profiles/ops.md` in the standards repo. Name the unit names (`accu-tracker.service`, `accu-tracker.timer`), the schedule (2nd of each month, 04:30 UTC), the data root `/mnt/data/accu-tracker`, and the credential path `~/.config/credstore/accu-tracker-kuma-push-url`. Do not record the credential content.

## Behaviour

- `timer_guard.sh` takes a lock with flock and retries a bounded number of times. When a previous run still holds the lock it exits 0, so an overlapping start does nothing and does not alert.
- A non-zero exit from the run triggers `OnFailure=media-failure@%p.service`, which sends a Discord alert.
- The Uptime Kuma push runs in `ExecStartPost=`, which only runs after `ExecStart=` succeeds. A failed or skipped month sends no push, so the monitor alerts after its 35-day interval and retry.
- The push URL reaches the unit through `LoadCredential=kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url` and is read from `$CREDENTIALS_DIRECTORY`.
- A failed push fails the unit and fires `OnFailure=` as well.

## Tests

`tests/test_system_units.py` parses the units and scans every file under `system/` for URLs, push-path segments and token query strings. `tests/test_system_install.py` runs `install.sh` against a temporary HOME with `SYSTEMCTL=true`, a stub systemctl, or `--dry-run`. `tests/test_system_readme.py` checks this file. No test touches systemd or luminosity.
