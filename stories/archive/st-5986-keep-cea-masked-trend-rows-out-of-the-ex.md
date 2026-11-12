---
id: st-5986
title: Keep CEA-masked trend rows out of the export while the CEA row is false
type: bug
priority: P2
depends_on: []
discovered_from: st-cc44
touches: [docs/research/2026-10-30-cea-zip-format.md, docs/research/framework-findings.md, site/README.md, src/accu_tracker/cea.py, src/accu_tracker/export.py, src/accu_tracker/preflip.py, stories/st-2b96-stop-format-only-method-name-and-savanna.md, stories/st-5986-keep-cea-masked-trend-rows-out-of-the-ex.md, stories/st-8fe5-accept-the-field-sets-the-47-real-cea-zi.md, stories/st-cc44-milestone-4-public-flip.md, stories/st-cf23-carry-the-dea-copernicus-acknowledgment.md, stories/st-f227-stop-format-only-method-name-and-savanna.md, tests/test_cea.py, tests/test_export.py, tests/test_preflip.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

Found while gathering public-flip evidence for st-cc44 on 2026-11-05. The current luminosity export does not contain this data because its trend table has 0 rows, so the leak is latent and `accu-tracker preflip` does not report it.

Path of the leak. `s2_trend.load_subset` masks a project's Sentinel-2 pixels to the union of its CEA polygons when `curated/cea.parquet` holds that project, and sets `extent = 'cea'` (st-c3ba). `marts.fct_vegetation_trend` keeps those rows. `export.TREND_QUERY` and `export.TREND_JSON_QUERY` select them with no filter on `extent`. `export.TABLE_SOURCES['trend']` lists only the project-areas and DEA sources, so neither `check_redistributable` nor `preflip.check_sources` reads the CEA row. Probe on 2026-11-05: `preflip.check_sources` on a manifest listing `trend.parquet` and `trend-by-project.json`, with the CEA row false, returned no failures. `trend-by-project.json` also omits the `extent` column, so a reader cannot tell which rows are CEA-masked.

Rule it breaks. `docs/research/2026-10-30-cea-zip-format.md` says `accu-tracker` must not export or publish CEA geometry or CEA-derived numbers. The `data/SOURCES.md` header says `redistribute_public` records whether derived outputs may be published. Both CEA rows are false pending written confirmation from CER. `cea.geojson` is already skipped when the row is false (st-f5e8); the trend numbers need the same gate.

When it goes live. As soon as `curate cea` and an `s2 run` finish. At 2026-11-05 20:51 AEDT luminosity had `raw/cea/` snapshots from `ingest cea` and no `curated/cea.parquet`. Up to 47 of the 191 WA subset projects are affected. `s2 run` discards a project's `project_area` rows when it gains a CEA (st-c3ba plan), so withholding the `cea` rows leaves those projects with no public trend until CER replies. `site/dashboard.js` already renders that case as "No NDVI trend for this project."

Pointers: `src/accu_tracker/export.py` (`TABLE_SOURCES`, `TREND_QUERY`, `TREND_JSON_QUERY`, `TREND_GRID_QUERY`, `cea_skip_reason`, `run_export`), `src/accu_tracker/preflip.py` (`check_sources`), `tests/test_export.py`, `tests/test_preflip.py`, `site/README.md` (pre-flip section). `_summary` reads no trend data and needs no change. Do not change `redistribute_public` in this story, and do not change what `s2 run` computes: the local analysis keeps using the CEA.

## Acceptance Criteria

- [ ] With the CEA source row false and fct_vegetation_trend holding both extents
- [ ] accu-tracker export writes trend.parquet and trend-by-project.json with no row whose extent is cea
- [ ] prints the withheld row count
- [ ] and records that count in manifest.json (pytest).
- [ ] With the CEA source row true
- [ ] the same warehouse exports every trend row
- [ ] and the export reports 0 rows withheld (pytest).
- [ ] With no CEA source row
- [ ] the export behaves as for a false row
- [ ] matching cea_skip_reason (pytest).
- [ ] accu-tracker preflip fails on an export whose trend.parquet has a row with extent cea while the CEA source row is not true
- [ ] naming the file and the row count
- [ ] and passes the same export once those rows are absent (pytest).
- [ ] site/README.md states that CEA-masked trend rows are withheld while the CEA source row is false and that those projects show the no-trend message.

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-5986, branch story/st-5986, clean)

All story pointers exist as described. Facts that shape the plan:
- `src/accu_tracker/export.py`: `TABLE_SOURCES["trend"] = (AREAS_SOURCE, DEA_S2_SOURCE)`; `TREND_QUERY`, `TREND_JSON_QUERY` and `TREND_GRID_QUERY` read `marts.fct_vegetation_trend` unfiltered; `TREND_JSON_QUERY` omits `extent`. `cea_skip_reason(sources_md)` returns None only when the CEA row is `true` (a missing row or false gives a reason string). `run_export` already computes `skip_reason` after the queries run, and `record()` adds `trend_grid` fields to the `trend.parquet` and `trend-by-project.json` manifest entries. `_trend_by_project`, `_trend_grid` and `parquet_rows` all use the module-level query constants.
- `marts.fct_vegetation_trend` has a not-null `extent` column accepted as `cea` or `project_area`.
- `src/accu_tracker/preflip.py`: `check_sources` walks manifest entries, maps `trend-by-project` to `trend` via `TABLE_ALIASES`, and calls `check_redistributable` per table. It never reads the CEA row for trend.
- `tests/test_preflip.py::make_export` writes `b"PAR1\x00\x01"` as a fake `trend-0123abcd.parquet`. Once preflip reads the parquet, this fixture must become a real parquet file. `make_sources` writes only the register, areas and DEA rows, so the CEA row is absent by default, which is the "not true" case.
- `tests/test_export.py` has the `paths` fixture (private data root, shared session warehouse DuckDB read-only), the `cli(paths, sources_md)` helper, `write_sources(path, cea=...)`, `manifest_of`, `parquet_rows`, `copy_warehouse` and `seed_cea`. The session warehouse likely holds only `project_area` rows, so export tests must copy the DuckDB and set `extent = 'cea'` on some rows (dbt marts are materialized tables, so a plain `update` works). They then build `Paths(root=paths.root, duckdb_override=<copy>)`.

## Design decisions
- Gate: `withhold_cea = cea_skip_reason(sources_md) is not None`. This is the same predicate as for `cea.geojson`, so a missing row behaves like a false row. `data/SOURCES.md` and `redistribute_public` are not touched, and `s2 run` is not touched.
- When withholding, trend.parquet, trend-by-project.json and the trend grid are built from rows where `extent is distinct from 'cea'`. When not withholding, every row is exported.
- The withheld count is `count(*)` of `extent = 'cea'` rows in the mart when withholding, else 0. It is printed to stdout by `run_export` as `trend: N CEA-masked row(s) withheld`, with the reason when N is withheld, and recorded as `withheld_cea_rows` on both the `trend.parquet` and `trend-by-project.json` manifest entries. The key is always present, and 0 when not withholding.
- `extent` is added to the `TREND_JSON_QUERY` columns, so a reader can tell the rows apart when the CEA row is later true. The dashboard ignores unknown fields.
- Preflip: in `check_sources`, after the table-source loop, when the CEA row is not true (`cea_skip_reason(sources_md) is not None`), read each manifest entry whose logical name is `trend.parquet` or `trend-by-project.json`. Count rows with extent `cea` (parquet via in-memory duckdb `read_parquet`; JSON by walking the per-project lists). A non-zero count gives `Failure("sources", <entry file name>, "<N> row(s) with extent 'cea' while the CEA source row '<CEA_SOURCE>' is not redistribute_public true")`. An unreadable file, or a parquet with no `extent` column, is also a Failure, because it cannot be shown safe. When the CEA row is true, nothing is read.

## Steps
1. export.py gating and manifest (task t1). Tests in `tests/test_export.py` prove: false row withholds cea rows from parquet and JSON, prints the count and records it; true row exports everything with 0 withheld; absent row behaves as false and the printed reason matches `cea_skip_reason`.
2. preflip.py check (task t2). Tests in `tests/test_preflip.py` (fixtures updated to a real parquet) prove: a cea row with the CEA row false or absent fails naming the file and count; the same export without cea rows passes; a true CEA row passes; the JSON file is checked too; an unreadable file fails; the CLI exits 1 with the file and count on stderr. One end-to-end test in `tests/test_export.py` proves a real export with the false row passes `preflip.check_sources`.
3. Docs (task t3). `site/README.md` pre-flip section states the withholding and the no-trend message. Update the `export.py` and `preflip.py` module docstrings. Append one row to `docs/research/framework-findings.md`.
4. Verify in order, one command per line: `conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. No downloads or installs.

## Implementation Notes

- 2026-11-05T11:00:44.012Z: touches-expansion: overlaps st-2b96 (docs/research/framework-findings.md) — coordinate or split
- 2026-11-05T11:00:44.019Z: touches-expansion: overlaps st-8fe5 (docs/research/framework-findings.md) — coordinate or split

## Questions
