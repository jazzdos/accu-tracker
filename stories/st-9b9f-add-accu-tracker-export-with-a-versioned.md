---
id: st-9b9f
title: Add accu-tracker export with a versioned manifest
type: feature
epic: st-b8dc
priority: P1
depends_on: []
touches: [src/accu_tracker/export.py, src/accu_tracker/cli.py, tests/test_export.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 4: `accu-tracker export` writes the marts the dashboard and downloads need, under versioned names, with `manifest.json` written last so a half-finished upload is never visible.

Outputs in `<data root>/reports/export/`:
- Parquet: vegetation trend (`fct_vegetation_trend`), issuance (`fct_issuance`), projects (`dim_project` current rows), and this month's register changes derived from `snap_project` type-2 history (rows that started or ended at the latest `as_of`).
- JSON for the page: summary counts (projects, WA projects, latest `as_of`, issuance totals), per-project NDVI trend keyed by project id, this month's changes, issuance table.
- File names carry a content hash (e.g. `trend-<sha8>.parquet`); `manifest.json` maps each logical name to its file, SHA-256, row count, `as_of`, and generation time.

Refusal rule (AGENTS.md: never export or publish a dataset whose `redistribute_public` is not true): each exported table declares its source datasets; export reads `data/SOURCES.md` via `sources.read_rows` and refuses, before writing anything, any table with a source whose `redistribute_public` is not `true`.

Pointers: marts in `dbt/models/marts/`, `snap_project` in `dbt/snapshots/`, `sources.py`, `cli.py`, `config.Paths`.

## Acceptance Criteria

- [ ] On the fixture data root after `dbt build`, `accu-tracker export` writes the four Parquet files, the JSON files and `manifest.json` (pytest).
- [ ] Every file named in `manifest.json` exists and its SHA-256 matches the manifest (pytest).
- [ ] `manifest.json` has the newest modification time of the export's files (pytest).
- [ ] With a fixture SOURCES.md marking one source `redistribute_public` false, export exits non-zero naming the table and the source, and writes no file (pytest).
- [ ] The changes export lists exactly the fixture project whose tracked column changed at the latest `as_of` (pytest).
- [ ] Re-running export on unchanged data writes the same file names (pytest).
