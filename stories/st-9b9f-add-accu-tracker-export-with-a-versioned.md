---
id: st-9b9f
title: Add accu-tracker export with a versioned manifest
type: feature
epic: st-b8dc
priority: P1
depends_on: []
touches: [AGENTS.md, README.md, dbt/dbt_project.yml, dbt/models/marts/fct_register_changes.sql, dbt/models/marts/schema.yml, dbt/snapshots/snap_project.sql, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/export.py, tests/test_export.py]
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

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-9b9f)

- Story pointers hold. `sources.read_rows(path)` returns `SourceRow`s (column `redistribute_public` is a string). Ingest writes the Source keys `CER ACCU Scheme project register` and `ACCU Scheme project areas (data.gov.au)`. `config.Paths` has `root`, `duckdb`, `duckdb_override` and no export dir yet. The CLI is argparse in `src/accu_tracker/cli.py` (`main` catches `DbtError, ValueError, FileNotFoundError, FileExistsError` and returns 1). `tests/conftest.py` has session fixtures `warehouse` (Paths with duckdb built through `dbt build`) and `pipeline` (CLI-built, SOURCES.md at `<root>/SOURCES.md`).
- Marts: `marts.dim_project` (type-2, `is_current`), `marts.fct_issuance`, `marts.fct_vegetation_trend`; history in `snapshots.snap_project` (`dbt_valid_from`/`dbt_valid_to` timestamps equal the register `as_of`; tracked columns are the `check_cols` list in `dbt/snapshots/snap_project.sql`). Latest register date: `max(as_of)` of `staging.stg_register`. WA projects: `staging.stg_project_state` where `state = 'Western Australia'`.
- DuckDB `COPY (select ... order by ...) TO f (FORMAT parquet)` is byte-deterministic for identical data (checked: two writes gave the same SHA-256), so file names carrying a content hash are stable across reruns.
- Fixture facts for assertions: latest as_of `2026-11-20`; 21 current projects; at that as_of the tracked changes are EOP100702 (proponent renamed), ERF101339 (revoked), EOP100974 (method moved), plus ERF101385 which is new. EOP100636 (untracked Notes edit) and EOP100754 (issuance-only edit) must not appear.
- Story wording issue, resolved as an interpretation (not a blocker): AC 5 says "the fixture project whose tracked column changed", but the fixture has three such projects plus one new project. The test asserts that exact set of four ids, with change_type `changed` for three and `new` for ERF101385.
- Source gap, recorded not blocked: `fct_vegetation_trend` derives from DEA Sentinel-2 and the project areas, but `data/SOURCES.md` has no DEA row. Orchestrator amendment: the `trend` table declares the project-areas source and `DEA_S2_SOURCE`, so export refuses the trend table on real data until discovered story st-236f adds the DEA row (AGENTS.md: a missing row is not `true`).

## Design

New module `src/accu_tracker/export.py`, public entry `run_export(paths, sources_md, *, now=None) -> dict` returning the manifest.

1. Refusal first. `TABLE_SOURCES` maps table name to Source names: `projects`, `issuance`, `changes`, `summary` declare the register; `trend` declares the project-areas source and `DEA_S2_SOURCE = 'DEA Sentinel-2 ARD (Geoscience Australia)'`. `check_redistributable(sources_md, tables=TABLE_SOURCES)` reads `sources.read_rows`. A source is allowed only if its row exists and `redistribute_public.strip().lower() == "true"`. Every violation becomes one line `table '<t>': source '<s>' has redistribute_public '<v>'` (or `has no row in <path>`). It raises `ExportRefused(ValueError)` with all lines, before the export dir is created, so nothing is written. The CLI turns it into `error: ...` on stderr and exit 1.
2. Read-only DuckDB connection to `paths.duckdb` (missing file raises FileNotFoundError with a hint to run `accu-tracker dbt build`; `duckdb.CatalogException` is re-raised as ValueError with the same hint).
3. Build the eight outputs (sorted query results so bytes are stable):
   - `trend.parquet` from `marts.fct_vegetation_trend` order by project_id, year
   - `issuance.parquet` from `marts.fct_issuance` order by project_id, unit_type, fy_start_year
   - `projects.parquet` from `marts.dim_project where is_current` order by project_id
   - `changes.parquet`: full outer join of `snapshots.snap_project` rows started at the latest as_of (`cast(dbt_valid_from as date)`) and rows ended at it (`cast(dbt_valid_to as date)`) on project_id. Columns: project_id, project_name (left join `staging.stg_register_current`), change_type (`new` | `changed` | `removed`), changed_columns (comma-joined tracked columns where new IS DISTINCT FROM old; empty for new/removed), as_of, method, proponent, is_revoked (new row, else old row).
   - JSON `summary.json` (as_of, projects, wa_projects, issuance totals per unit type and overall), `trend-by-project.json` ({project_id: [{year, ndvi_median, ndvi_mean, valid_fraction, observation_count, pixel_count}] by year}), `changes.json` (list), `issuance.json` (list, all rows). No generated-at inside the payloads, so names stay stable. Serialise with `json.dumps(sort_keys=True, separators=(",", ":"))`, dates as ISO strings, NaN as null.
4. Publishing each file: write to a hidden temp name in the export dir, hash, then `os.replace` to `<stem>-<sha8>.<ext>` (stems: trend, issuance, projects, changes, summary, trend-by-project, changes, issuance). If the final name already exists with the same SHA-256, keep it. Stale files from earlier versions are left alone.
5. `manifest.json` is written last through temp plus `os.replace`: `{"format_version": 1, "generated_at": <UTC ISO seconds>, "as_of": <latest>, "files": {"<logical name, e.g. trend.parquet>": {"file", "sha256", "rows", "as_of", "generated_at"}}}`. rows is the record count (summary is 1; trend-by-project is the number of projects).
6. `Paths.export_dir` = `root/reports/export`. CLI: `accu-tracker export [--sources data/SOURCES.md]` prints one line per file and the manifest path. No geometry or area is exported, so no CRS record is needed beyond the NDVI grid in the summary. Nothing uploads.

## Tests (tests/test_export.py, plus CLI cases), all offline on the `warehouse` fixture

Each test builds `Paths(root=tmp_path, duckdb_override=warehouse.duckdb)` and a tmp SOURCES.md written with `sources.upsert` (both sources true unless overridden), so the session warehouse is never written to.

- writes_all_outputs (AC1, via `main([... "export" ...])` == 0): four parquet files, four json files and manifest.json exist; manifest has the 8 logical names; parquet row counts equal the mart counts (projects 21).
- manifest_matches_files (AC2): every named file exists, its SHA-256 equals the manifest, and `sha8` is in the file name.
- manifest_is_newest (AC3): manifest mtime >= every other file mtime.
- refuses_non_redistributable (AC4): areas source false makes exit non-zero, stderr names `trend` and the areas source, and the export dir has no files (and `reports/` is absent). A second case with the register false names projects, issuance, changes and summary. A third case with no SOURCES.md refuses naming the missing rows.
- changes_lists_fixture_changes (AC5): ids equal {EOP100702, ERF101339, EOP100974, ERF101385}; change types and changed_columns as above; EOP100636 and EOP100754 absent; the parquet and json agree.
- rerun_same_names (AC6): two runs with different `now` give identical file-name sets and sha256 values; manifest `generated_at` differs.
- summary_and_trend_json: as_of `2026-11-20`, projects 21, wa_projects equals an independent query on `staging.stg_project_state`, issuance totals equal `sum(units_issued)` from `marts.fct_issuance`; trend JSON keys are project ids and series are year-ordered.
- tracked_columns_match_snapshot: `export.TRACKED_COLUMNS` equals the `check_cols` list parsed from `dbt/snapshots/snap_project.sql`.

## Docs

`AGENTS.md` layout comment gains `export`; `docs/research/framework-findings.md` gets a row `st-9b9f` after the `st-58ec` row (no framework module touched; notes the DEA SOURCES gap and that `read_rows` was reused); README gets one line if it lists CLI commands. Never edit `stories/` or `.agents/`; never commit.
