---
id: st-2960
title: Add the accu-tracker preflip check
type: feature
epic: st-cc44
priority: P3
depends_on: [st-9b9f, st-f195]
touches: [src/accu_tracker/preflip.py, src/accu_tracker/cli.py, tests/test_preflip.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: before `var.public = true` is applied, a pre-flip script must pass. Add `accu-tracker preflip --site site/ --export <export dir>` that checks:

1. Every table and file in the export's `manifest.json` has only sources with `redistribute_public` `true` in `data/SOURCES.md`.
2. The site bundle carries the CER, DEA and Esri attributions (the strings the site story established).
3. No file in the site bundle or the export's JSON and GeoJSON contains a home path (`/Users/`, `/home/`), the owner's user name, an email address, or a local hostname from a configurable deny list.

It prints each failed check with the file and match and exits non-zero on any failure; exit 0 prints a one-line pass.

## Acceptance Criteria

- [ ] On a clean fixture site and export, `accu-tracker preflip` exits 0 (pytest).
- [ ] A fixture export whose manifest names a table from a non-public source fails naming the table (pytest).
- [ ] A fixture site missing the DEA attribution fails naming the missing attribution (pytest).
- [ ] A fixture JSON containing `/Users/` or an email address fails naming the file (pytest).
- [ ] Each failure case exits non-zero (pytest).
