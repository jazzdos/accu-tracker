---
id: st-5fd4
title: Publish from the monthly run behind --publish
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-dceb, st-58ec, st-9b9f, st-260a]
touches: [src/accu_tracker/cli.py, src/accu_tracker/monthly.py, system/README.md, system/accu-tracker.service, system/install.sh, tests/test_monthly.py, tests/test_system_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design sections 2 and 4: from milestone 3 the monthly run publishes. Add `--publish` to `accu-tracker monthly`: after `dbt build` succeeds it runs export then upload; any failure exits non-zero. A no-change month publishes nothing. Without `--publish` behaviour is unchanged, so the timer works before AWS exists.

Unit change: `ExecStart` gains `--publish`; the service gets `LoadCredential=aws-uploader:<path outside the repo>` and `Environment=AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader` (systemd 255 supports `%d`), plus env vars for bucket and distribution id. `system/README.md` documents the credential file (from the 1Password `Infra` vault) and the switch-over.

After a manual Sentinel-2 run the trend changes without a register change; document `accu-tracker export && accu-tracker upload` for that case.

## Acceptance Criteria

- [ ] `monthly --yes --publish` with changed sources records a step order ending in dbt build, export, upload (pytest with recorded calls).
- [ ] `monthly --yes --publish` on unchanged sources calls neither export nor upload (pytest).
- [ ] `monthly --yes` without `--publish` never calls export or upload (pytest).
- [ ] An upload failure makes `monthly` exit non-zero (pytest).
- [ ] `system/accu-tracker.service` has `--publish` in `ExecStart`, a `LoadCredential=aws-uploader:` line and `AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader` (pytest).
- [ ] `system/README.md` documents the uploader credential file and the manual export-and-upload command.

## Implementation Notes

- 2026-11-03T06:55:21.552Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): code, unit file and README only; the credential file is a human step. Use LoadCredential=aws-uploader:%h/.config/credstore/accu-tracker-aws-uploader as the credential path; that file exists on luminosity, mode 600, AWS shared credentials format with a [default] profile. Document it in system/README.md next to the Kuma credential. Offline only: fixtures and fakes, no real download, no network request, no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-5fd4)

All four dependencies are merged: `monthly.py` has the `MonthlySteps.post_build` seam (empty, "wired by a separate story"), `cli.py` has `export` and `upload` commands, `export.run_export(paths, sources_md)` and `upload.make_clients(region)` / `upload.run_upload(paths, s3=, cloudfront=, bucket=, distribution_id=, prefix=)` exist, and `system/` has the service, timer, install.sh and README. `run_monthly` already returns early on "no change" before any step runs and writes the build marker only after `post_build`, so (a) a no-change month publishes nothing with no new logic, and (b) a failed export or upload leaves the marker unwritten and the next run retries. Nothing is unimplementable. Offline only: every test uses fakes or monkeypatches, and no test touches the network, systemd or AWS.

Existing tests the change affects, which must be updated and not worked around:
- `tests/test_system_units.py::test_service_exec_start_runs_monthly_under_timer_guard` asserts ExecStart ends with `monthly --yes`.
- `test_service_push_reads_the_loaded_credential` asserts `LoadCredential == [LOAD_CREDENTIAL]` (now two entries).
- `test_service_uses_only_host_and_prefix_specifiers` allows only `%h` and `%p` (must allow `%d`).
- `tests/test_system_install.py` asserts only the substring `accu-tracker monthly --yes`, which still matches `monthly --yes --publish`, and the placeholder scan `@[A-Z_]+@`, which stays clean as long as install.sh resolves every new placeholder.
- `tests/test_monthly.py::test_default_steps_builds_callables_without_running_them` asserts `post_build == ()`, which stays true because `publish` defaults to False.

## Design decisions

- `default_steps(..., publish=False, environ=None)` gains the flag. When true, `post_build` is `publish_steps(...)`, which returns `(("export", ...), ("upload", ...))`. The bucket and distribution id are read from `ACCU_TRACKER_UPLOAD_BUCKET` and `ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION` (same names `accu-tracker upload` already uses), and the prefix from `ACCU_TRACKER_UPLOAD_PREFIX` (default `data/`). The region is ap-southeast-2. Missing bucket or distribution raises `MonthlyError` when the steps are built, so `monthly --yes --publish` fails with exit 1 before any download.
- Export step calls `run_export(paths, sources_md)` using `monthly --sources` (absolute `SOURCES_MD` default). Upload step calls `upload.make_clients` then `upload.run_upload` and prints a one-line summary. `_step` wraps any exception as `MonthlyError`, and `cli.main` already maps that to exit 1.
- The bucket name and distribution id are unknown until `terraform apply`, so the unit carries `Environment=ACCU_TRACKER_UPLOAD_BUCKET=@UPLOAD_BUCKET@` and `Environment=ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=@DISTRIBUTION_ID@`. `install.sh` gains `--upload-bucket NAME` and `--distribution-id ID`, validated by pattern and defaulting to empty. Empty values print a stderr warning and render as empty `Environment=` lines, so the existing install tests still pass and a publish run fails fast with a clear message until values are set.
- Credential: `LoadCredential=aws-uploader:%h/.config/credstore/accu-tracker-aws-uploader` and `Environment=AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader`. The `Environment=` lines contain no URLs, tokens or secrets.
- Switch-over caveat for the README: enabling `--publish` does not publish an already-built month, because the build marker matches and the run is a no-change. The first publish after the switch is `accu-tracker export && accu-tracker upload` by hand, the same command used after a manual Sentinel-2 run.

## Steps

1. `src/accu_tracker/monthly.py`: add constants, `publish_steps`, and the `publish`/`environ` parameters on `default_steps`. Update the `post_build` comment and the module docstring.
2. `src/accu_tracker/cli.py`: add `monthly --publish` (store_true, help text), update the monthly help string, and pass `publish=args.publish` to `default_steps` in `_monthly`.
3. `tests/test_monthly.py`: add tests (below). They go in this file, not `test_cli.py`, to stay within the story's `touches`.
4. `system/accu-tracker.service`: `--publish` in ExecStart, second `LoadCredential`, three new `Environment=` lines.
5. `system/install.sh`: two new options, validation, placeholder substitution, usage text, dry-run line, empty-value warning.
6. `system/README.md`: intro text, Files, new "Publishing" section (uploader credential file, switch-over, manual export and upload), Behaviour bullets.
7. `tests/test_system_units.py`: update the three affected tests and add new ones (below).

## What each test proves

tests/test_monthly.py
- `test_publish_changed_sources_ends_in_dbt_build_export_upload`: `default_steps(paths, publish=True, environ={...})`, other fields replaced by recording fakes via `dataclasses.replace`, `run_monthly` with a changed register; monkeypatched `monthly.run_export`, `monthly.upload.make_clients` and `monthly.upload.run_upload` record calls. Recorded order ends `dbt build`, `export`, `upload`, and the export got the `sources_md` path and upload got the bucket, distribution id and prefix. (AC 1)
- `test_publish_unchanged_sources_calls_neither_export_nor_upload`: same wiring with marker and boundaries up to date (`make_latest_boundaries`, `write_marker`, `register_created=False`, `boundaries_created=False`, remote date equal to LATEST). Recorded calls are empty for export and upload and no build step runs. (AC 2)
- `test_without_publish_never_calls_export_or_upload`: `default_steps(paths)` has `post_build == ()`; a full changed run with the monkeypatched export and upload (set to raise AssertionError) never calls them. (AC 3)
- `test_upload_failure_makes_monthly_exit_nonzero`: `upload.run_upload` monkeypatched to raise `UploadError`; `run_monthly` raises `MonthlyError` matching `upload:`, the marker is not written, and through `cli.main(["--data-root", ..., "monthly", "--yes", "--publish"])` with `cli.http_fetch` and `cli.run_monthly`-level fakes the exit code is 1. (AC 4)
- `test_publish_without_bucket_or_distribution_fails_before_any_run`: with both env vars deleted, `default_steps(publish=True, environ={})` raises `MonthlyError` naming both variables, and `cli.main(... monthly --yes --publish)` returns 1 without calling `run_monthly` or `http_fetch`.
- `test_cli_publish_flag_wires_post_build`: monkeypatch `cli.run_monthly` to capture `steps`. With `--publish` and env set, `[name for name, _ in steps.post_build] == ["export", "upload"]`; without it, `post_build == ()`. `--publish` without `--yes` still returns 2.
- `test_export_failure_stops_before_upload`: export raises, upload is not called, `MonthlyError` names `export`.

tests/test_system_units.py
- Updated ExecStart test: ends with `accu-tracker monthly --yes --publish` and still starts with the timer_guard prefix. (AC 5)
- Updated credential tests: `LoadCredential` contains the Kuma entry unchanged and `aws-uploader:%h/.config/credstore/accu-tracker-aws-uploader`; `Environment` contains exactly `AWS_SHARED_CREDENTIALS_FILE=%d/aws-uploader`; the Kuma `ExecStartPost` is unchanged. (AC 5)
- Updated specifier test: allowed set is `{"%h", "%p", "%d"}`.
- New: Environment has exactly one `ACCU_TRACKER_UPLOAD_BUCKET=@UPLOAD_BUCKET@` and one `ACCU_TRACKER_CLOUDFRONT_DISTRIBUTION=@DISTRIBUTION_ID@`.
- New: README mentions `--publish`, `accu-tracker-aws-uploader`, `aws-uploader`, `AWS_SHARED_CREDENTIALS_FILE`, `1Password`, `Infra`, `accu-tracker export && accu-tracker upload`, and has a heading containing "Publishing". (AC 6)
- New install.sh tests (reuse `run_install`, `make_home`, `unit_dir` from `tests.test_system_install`): `--upload-bucket b --distribution-id E123` render into the unit with no placeholder left; with no options the unit renders with empty values and stderr has a warning; invalid values (spaces, quotes, slash) exit 2.
- Existing secret scan (no `https?://`, `/api/push/`, `token=`) runs over the new service lines and README unchanged.

## Verification (run from the worktree, one per line)

```
conda run -n accu-tracker ruff check src tests notebooks
conda run -n accu-tracker ruff format --check src tests notebooks
conda run -n accu-tracker mypy src
conda run -n accu-tracker pytest -q
```

No framework touchpoint arises, so `docs/research/framework-findings.md` is not edited. Do not touch st-b09e, st-236f, the story files under `stories/`, or `data/SOURCES.md`. No commit subject may start with `story `.
