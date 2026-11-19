---
id: st-c610
title: Copy a real export into site/data for local preview
type: chore
epic: st-7690
priority: P1
depends_on: []
touches: [src/accu_tracker/**, site/README.md, tests/**]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

Story 1 of the offsets page v2 epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md`, section 7). Every later page story needs to be checked in a browser against real data, not only the 5-offset fixture. Today `site/README.md` "Local preview" builds fixture data with `python -m tests.test_site site/data`, and that fixture export has no offsets entries, so `offsets.html` shows the not-published message.

Add a documented way to fill the gitignored `site/data/` from a real export: copy `manifest.json` and only the files it lists from an export folder (`<data root>/reports/export/` on luminosity, where the data root is `/mnt/data/accu-tracker`) to a local folder. The step 1 check on 2026-11-19 did this by hand in a scratch folder. Copy only what the manifest names; the export folder holds older versioned files too. Do not list the luminosity reports folder (it holds hundreds of `*_bytes_*.csv` files); read the manifest and fetch the named files. The export carries only published fields, so nothing withheld reaches the local copy. Nothing is committed under `site/data/`.

Suggested shape: a small Python helper (for example `accu-tracker site preview-data --from <dir> --to site/data`) that validates the manifest (`format_version` 1, safe file names as `site/offsets.js` checks) and copies the listed files, with the `rsync`/`scp` step from luminosity documented in `site/README.md`. The planner may choose another shape that meets the criteria.

## Acceptance Criteria

- [ ] A command copies `manifest.json` and exactly the files its `files` entries name from a source folder to a target folder, and refuses (non-zero exit, message) a manifest whose `format_version` is not 1 or that names a file outside the safe-name pattern
- [ ] A test builds the fixture export in a temp data root, runs the command into a temp target, and asserts the target holds the manifest plus exactly the listed files
- [ ] `site/README.md` "Local preview" documents fetching the latest export from luminosity and serving it with `python -m http.server 8000 --bind 127.0.0.1 --directory site`, naming `/mnt/data/accu-tracker/reports/export/` and warning not to list that folder
- [ ] `git check-ignore site/data/manifest.json` succeeds (the target stays untracked)
- [ ] pytest -q passes
