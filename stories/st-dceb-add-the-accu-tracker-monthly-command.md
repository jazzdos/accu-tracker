---
id: st-dceb
title: Add the accu-tracker monthly command
type: feature
epic: st-82cd
priority: P1
depends_on: [st-9bba]
touches: [src/accu_tracker/cli.py, src/accu_tracker/monthly.py, tests/test_monthly.py, tests/test_cli.py, README.md]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 2: `accu-tracker monthly --yes` runs the whole refresh for the systemd timer. Order: ingest register; fetch the CKAN package metadata and ingest boundaries only if the resource's `last_modified` date differs from the latest boundaries snapshot's `as_of`; curate boundaries (only when a new boundaries snapshot was written); load; `dbt snapshot-all`; `dbt build`. If neither ingest wrote a new snapshot, the run prints a no-change line and stops with exit 0. Any failing step stops the run with a non-zero exit, which fires the Discord `OnFailure` alert. Without `--yes` it refuses with `METERED_MESSAGE` and fetches nothing.

Milestone 3 later adds export and upload after `dbt build` behind a flag (separate story); leave a clear seam for those steps.

Pointers: `src/accu_tracker/cli.py` (`build_parser`, `_ingest`, `_curate`, `_load`, `_dbt`, `METERED_MESSAGE`), `ingest.py` (`CKAN_PACKAGE_URL`, `boundaries_resource`, the `ckan-package-show.json` sidecar), `snapshots.py` (`snapshot_all`, `build`). Steps must be injectable or patchable so tests run offline without dbt.

## Acceptance Criteria

- [ ] `accu-tracker monthly` without `--yes` exits non-zero, prints the metered-connection message and makes no fetch call (pytest).
- [ ] When the register bytes match the latest snapshot and CKAN `last_modified` matches the latest boundaries `as_of`, `monthly --yes` writes no snapshot, does not download the boundaries zip, calls none of curate, load or dbt, prints a no-change line and exits 0 (pytest with recorded calls).
- [ ] When only the register changed, the recorded step order is ingest register, load, dbt snapshot-all, dbt build, and the boundaries zip is not downloaded (pytest).
- [ ] When CKAN `last_modified` changed, the boundaries zip is downloaded and curate runs before load (pytest).
- [ ] A step that raises stops the run: no later step is called and the exit code is non-zero (pytest).
- [ ] `README.md` documents `accu-tracker monthly --yes`.
