# accu-tracker monthly run on luminosity

Two user-level systemd units run `accu-tracker monthly --yes --publish --offsets` (without `--publish` until `install.sh` is given the bucket and distribution id) on the host `luminosity`. The timer fires on the 2nd of each month at 04:30 UTC, clear of luminosity's existing 03:00 and 03:40 jobs, and `Persistent=true` runs a missed firing at the next start. The service runs the command under `~/dataplatform/bin/timer_guard.sh`, reports failure to Discord, and pushes to an Uptime Kuma monitor after success. With `--publish` the run also exports the site data and uploads it to the data bucket; see Publishing below. With `--offsets` (added on 2026-11-18) the run also fetches and builds the WA offsets register after the ACCU steps; an offsets failure exits 4 and fires the OnFailure alert but cannot hold the ACCU publish.

## Files

- `accu-tracker.service`: oneshot unit with `OnFailure=media-failure@%p.service`, an `ExecStartPost=` Uptime Kuma push, and the push URL delivered through `LoadCredential`. A second `LoadCredential=` line delivers the uploader credential for `--publish`, and `Environment=` lines carry the bucket and distribution id.
- `accu-tracker.timer`: `OnCalendar=*-*-02 04:30:00 UTC`.
- `install.sh`: substitutes the env prefix, data root, upload bucket and distribution id into the units, copies them to `~/.config/systemd/user/`, runs `systemctl --user daemon-reload` and `systemctl --user enable --now accu-tracker.timer`.
- `README.md`: this file.

The units are templates. `@ENV_PREFIX@`, `@DATA_ROOT@`, `@UPLOAD_BUCKET@` and `@DISTRIBUTION_ID@` are filled in by `install.sh`. The bucket and distribution id come from the Terraform outputs of the data bucket and its CloudFront distribution and are passed as `--upload-bucket` and `--distribution-id`.

## Human steps

Steps 1 to 4 were done on luminosity on 2026-11-01 and steps 5 to 7 on 2026-11-03. They are recorded here so the setup can be rebuilt; do not repeat them on that host.

### 1. Install the environment on luminosity

Done 2026-11-01. The `accu-tracker` environment exists on luminosity at the prefix `~/micromamba/envs/accu-tracker`, and micromamba is at `~/.local/bin/micromamba`. The planned method, per `docs/plans/2026-10-30-stage-2-design.md` section 2, is to create the environment from `environment.yml`. This step needs Jarrod's go-ahead on any new host.

### 2. Seed the data root

Done 2026-11-01. The data root `/mnt/data/accu-tracker` on luminosity was seeded. The planned method, per `docs/plans/2026-10-30-stage-2-design.md` section 2, is to copy the data root from lux with rsync.

### 3. Create the credential file

Done 2026-11-01. The file `~/.config/credstore/accu-tracker-kuma-push-url` holds one line, the Uptime Kuma push URL without its query string. The directory `~/.config/credstore` is mode 0700 and the file is mode 0600. A copy is in 1Password, luminosity vault, item "accu-tracker Kuma push URL (luminosity)". The URL carries a token, so it is never in this repository.

### 4. Create the Uptime Kuma push monitor

Done 2026-11-01. Monitor #20 `accu-tracker-monthly` is a push monitor with a 35-day interval and 1 retry after 1 day, using the luminosity notification. A month with no successful push alerts.

### 5. Install the units

Done 2026-11-03 with `--upload-bucket` and `--distribution-id`, so publishing is on. Recorded in `docs/ops-log.md`.

Run from a checkout of this repository on luminosity. Preview first, then install:

```
system/install.sh --dry-run
system/install.sh
```

Options:

- `--env-prefix DIR`: environment prefix, default `$HOME/micromamba/envs/accu-tracker`.
- `--data-root DIR`: data root, default `/mnt/data/accu-tracker`.
- `--upload-bucket NAME`: S3 bucket for `--publish`, from the Terraform outputs. Empty by default, which prints a warning and installs the unit without `--publish`, so publishing is disabled until both options are given.
- `--distribution-id ID`: CloudFront distribution id for `--publish`, from the Terraform outputs. Empty by default, with the same warning and effect.
- `SYSTEMCTL=<binary>`: environment variable that replaces the `systemctl` binary.

luminosity runs systemd 255 (checked 2026-10-30).

### 6. First manual start

Done 2026-11-03: the unit finished with `Result=success`, which includes the Uptime Kuma push, and the timer lists its next firing on 2026-12-02 at 04:30 UTC. On a new host, run this after installing the units:

```
systemctl --user start accu-tracker.service
journalctl --user -u accu-tracker.service
systemctl --user list-timers accu-tracker.timer
```

Check the journal for a clean run, check that monitor #20 goes green, and check that the timer lists the next firing on the 2nd at 04:30 UTC.

### 7. Record the host changes

Done 2026-11-03 in `docs/ops-log.md` and the luminosity inventory in the standards repo.

Add a luminosity inventory entry and an ops log entry, following `profiles/ops.md` in the standards repo. Name the unit names (`accu-tracker.service`, `accu-tracker.timer`), the schedule (2nd of each month, 04:30 UTC), the data root `/mnt/data/accu-tracker`, and the credential path `~/.config/credstore/accu-tracker-kuma-push-url`. Do not record the credential content.

## Publishing

The service passes `--publish`, so after a successful build the monthly run exports the site data and uploads it. The bucket, distribution id and optional prefix reach the command as `ACCU_TRACKER_UPLOAD_BUCKET`, `ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION` and `ACCU_TRACKER_UPLOAD_PREFIX` (default `data/`).

The export also writes and uploads the WA offsets files (`offsets`, `offset-trend`, `offset-overlap`, `offset-trend-sensitivity` and `offset-points`) when the offsets row in `data/SOURCES.md` has `redistribute_public` true, and otherwise records the reason under `skipped.offsets` in `manifest.json`. When the offsets files are written, it also writes `wa-boundary`, unless the ABS row in `data/SOURCES.md` does not have `redistribute_public` true or no raw ABS snapshot exists; then `skipped['wa-boundary']` in `manifest.json` records the reason. The snapshot comes from `accu-tracker ingest abs-states --yes`, which the monthly run does not run. The monthly export runs before the offsets steps, so it carries the offsets build of the previous month; a manual `accu-tracker export && accu-tracker upload` after an offsets build publishes the new one.

### Uploader credential file

The file `~/.config/credstore/accu-tracker-aws-uploader` exists on luminosity. It is mode 0600 and in AWS shared credentials format, with a `[default]` profile that holds the access key of the uploader IAM user. The source copy is in the 1Password `Infra` vault. The file lives outside this repository and its content is never put in the repository. Like the Kuma credential in step 3, it sits in `~/.config/credstore`, which is mode 0700.

The unit delivers it with `LoadCredential=aws-uploader:%h/.config/credstore/accu-tracker-aws-uploader` and points `AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader` at the loaded copy. systemd 255 supports the `%d` specifier.

### Switch-over

Run `system/install.sh` with no bucket options before the AWS resources exist. It warns and renders `ExecStart=` without `--publish`, so the monthly ingest and dbt build run and nothing is published. After the Terraform apply and with the credential file in place, first publish by hand with the environment described under Manual export and upload, then rerun the installer with both options:

```
system/install.sh --upload-bucket <bucket> --distribution-id <id>
systemctl --user start accu-tracker.service
journalctl --user -u accu-tracker.service
```

A monthly run that finds nothing changed publishes nothing, so the first publish is manual. Then start the service and check the journal. To go back, rerun `system/install.sh` without `--upload-bucket` and `--distribution-id`.

### Manual export and upload

After a manual Sentinel-2 run (`accu-tracker s2 run`) the trend changes without a register change, so the monthly run sees no change and publishes nothing. Publish by hand with `accu-tracker export && accu-tracker upload`, with the credential file and the bucket settings in the environment.

Run it from the repository checkout, because `export --sources` defaults to the relative `data/SOURCES.md` (or pass `--sources` with an absolute path). The environment's `bin` is not on `PATH` in an interactive shell, so put it there first (or call `~/micromamba/envs/accu-tracker/bin/accu-tracker`):

```
export PATH=$HOME/micromamba/envs/accu-tracker/bin:$PATH
export ACCU_TRACKER_DATA=/mnt/data/accu-tracker
export AWS_SHARED_CREDENTIALS_FILE=$HOME/.config/credstore/accu-tracker-aws-uploader
export ACCU_TRACKER_UPLOAD_BUCKET=<bucket>
export ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=<id>
accu-tracker export && accu-tracker upload
```

Without `ACCU_TRACKER_DATA`, the command reads `~/data/accu-tracker` and finds no DuckDB.

## Sentinel-2 download cap

`accu-tracker s2 run` is a manual command; the monthly unit does not run it. `--cap-gb` (default 1000 GiB, converted as `cap_gb * 1024**3`) is checked twice, and `--retry-failed` runs obey both checks:

- Before the run, an estimate over the cap refuses to start (exit 2).
- During the run, the measured bytes are read before each project-year. Once they reach the cap, no further project-year starts. The rows already finished are written, including those of a partly finished project, that project is recorded in the byte report with the years it finished, the report and its total line are written, and the command prints the measured bytes, the cap and the count of project-years not started and stops with exit 3. Rerun the command to continue: finished project-years are skipped.
- A run whose last pending project-year reaches the cap has nothing left to stop and exits 0.

Limits of the measured check:

- The cap applies per invocation. A rerun starts a fresh count, so two runs can together download up to twice the cap.
- It counts GDAL raster bytes only, not STAC searches and not other traffic on the host.
- A project-year in flight finishes, so a run may overshoot by one project-year.
- A library call to `s2_trend.run` with no metering has no cap.

## Behaviour

- `timer_guard.sh` takes a lock with flock and retries a bounded number of times. When a previous run still holds the lock it exits 0, so an overlapping start does nothing and does not alert.
- A non-zero exit from the run triggers `OnFailure=media-failure@%p.service`, which sends a Discord alert.
- The Uptime Kuma push runs in `ExecStartPost=`, which only runs after `ExecStart=` succeeds. A failed or skipped month sends no push, so the monitor alerts after its 35-day interval and retry.
- The push URL reaches the unit through `LoadCredential=kuma-push-url:%h/.config/credstore/accu-tracker-kuma-push-url` and is read from `$CREDENTIALS_DIRECTORY`.
- A failed push fails the unit and fires `OnFailure=` as well.
- Publishing runs only after the dbt build succeeds.
- A dbt test warning, including a mass change in one tracked column, does not hold export or upload. The stored detail is in `dbt_test__audit.warn_mass_change_on_one_column` in the DuckDB file.
- A month with no change publishes nothing.
- An export or upload failure exits non-zero, fires `OnFailure=`, sends no Kuma push, and leaves the build marker unwritten, so the next run retries.
- An offsets step failure exits 4, which systemd counts as a failure: OnFailure fires and no Kuma push is sent. The ACCU outputs of that run (build marker, export, upload) stand.

## Tests

`tests/test_system_units.py` parses the units, checks the `--publish --offsets` command, the `aws-uploader` credential, the bucket and distribution placeholders, this file's Publishing section, and the bucket and distribution options of `install.sh`, and scans every file under `system/` for URLs, push-path segments and token query strings. `tests/test_system_install.py` runs `install.sh` against a temporary HOME with `SYSTEMCTL=true`, a stub systemctl, or `--dry-run`. `tests/test_system_readme.py` checks this file. No test touches systemd or luminosity.
