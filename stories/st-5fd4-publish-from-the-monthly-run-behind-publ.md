---
id: st-5fd4
title: Publish from the monthly run behind --publish
type: feature
epic: st-b8dc
priority: P2
depends_on: [st-dceb, st-58ec, st-9b9f, st-260a]
touches: [src/accu_tracker/monthly.py, src/accu_tracker/cli.py, system/**, tests/test_monthly.py, tests/test_system_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
