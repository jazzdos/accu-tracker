---
id: st-e64b
title: Reconcile published offsets with the register and list 20 for hand check
type: feature
epic: st-e01d
priority: P2
depends_on: [st-c610]
touches: [docs/research/framework-findings.md, notebooks/05-v1-register-check.ipynb, notebooks/make_notebooks.py, tests/test_notebook_v1_check.py, tests/test_notebooks.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---
## Description

V1 of the offsets validity epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6). Check that the published offsets match the register they come from.

Add a notebook (generated like the existing ones by `notebooks/make_notebooks.py`) that reads the latest raw offsets snapshot under `<data root>/raw/offsets/<as_of>/` and the published export (local copy from story 1 of the v2 epic, or the DuckDB marts), and reports: offset count in the register snapshot versus the export; ids present in one and not the other, with the reason where the pipeline records one (`no_trend_reason`, missing geometry); stated versus computed area outliers (ratio outside 0.5 to 2). It then draws a seeded random sample of 20 offset ids and writes them, with only published fields, to `outputs/v1-hand-check.csv` with empty columns for Jarrod's hand check against the register's own viewer (WA Offsets Register map). Jarrod does the hand check; the story ends when the notebook and its empty checklist exist.

## Acceptance Criteria

- [ ] The notebook runs top to bottom on the test fixture data root in a test (as the existing notebook tests do) and writes the reconciliation table and `outputs/v1-hand-check.csv`
- [ ] The sample uses a fixed seed recorded in the notebook, and a test asserts the same seed gives the same 20 ids
- [ ] `outputs/v1-hand-check.csv` columns are only published fields plus empty check columns; a test asserts no withheld field name appears
- [ ] `docs/research/framework-findings.md` has an entry for this notebook's framework touchpoints
- [ ] pytest -q passes

## Implementation Plan

# st-e64b: V1 notebook, reconcile the published offsets with the latest register snapshot

Verified against the worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-e64b` (HEAD a56f189). All prerequisites are merged. Story 1 of the v2 epic (st-c610) gave `accu-tracker site preview-data`, `src/accu_tracker/preview.py` and `site/data/`. The export code (`src/accu_tracker/export.py`) already publishes `offsets-<sha8>.geojson`, `offset-points` and `wa-boundary`.

## Facts the implementer needs (all verified)

- Notebooks are built by `notebooks/make_notebooks.py` (string constants, `_notebook()` assigns ids `cell-NN`, `write_all()` writes a fixed list of names). Existing: `01-explore`, `02-report`, `04-v5-trend-accuracy`. There is no `03`. Use the new name `05-v1-register-check.ipynb`.
- `tests/test_notebook_v5_accuracy.py` is the pattern to copy. It runs each code cell with `exec` in one namespace, sets `ACCU_TRACKER_DATA` (`DATA_ENV`), clears `DUCKDB_ENV`, and sets `ACCU_TRACKER_OUTPUTS` to a temp folder. The notebook resolves `outputs/` by walking up to `pyproject.toml`, with the env var as override. `outputs/` is gitignored.
- `tests/test_notebooks.py` hard-codes the three notebook names in two places. It checks the skeleton headings (`## Introduction`, `## Overview of the task`, `## Setup and data download`, `## Procedure`, `## Sources`, in that order), empty outputs, the strings "EPSG:7844", "EPSG:3577" and "Creative Commons Attribution 4.0" in the markdown, and that `write_all` reproduces the committed notebooks byte for byte. The new notebook must satisfy all of this.
- Raw register snapshot: `paths.offsets_snapshots()` returns `[(as_of, snapshot.json path)]`, oldest first. The folder holds `page-0001.json` etc. (Esri JSON; use `accu_tracker.offsets.page_files(folder)`) and `snapshot.json` with `count` (the polygon-row count). Each page has `features[]` with `attributes` (`o_id` string, `o_area` string that may be blank, `o_type` quoted text) and `geometry` (`{"rings": ...}`). An offset has one or more polygon rows sharing `o_id`. Register offset count = number of distinct stripped `o_id`.
- Fixture root (`tests/fixture_root.py`, `lay_offsets_snapshots`): snapshots `2026-10-15` and `2026-11-15`. The latest has 10 offsets (900001-900006, 900008-900011; 900007 is gone, 900011 is new). Check each number you assert against the actual run.
- Published export: `<data root>/reports/export/manifest.json` (`format_version` 1; `files["offsets"]["file"]` names the GeoJSON, `files["offsets"]["offsets_as_of"]` is its as_of). Feature `properties` hold exactly `OFFSET_FEATURE_FIELDS` (`src/accu_tracker/export.py:167`: offset_id, offset_type, statutory_part, offset_bioregions, stated_area_ha, computed_area_ha, decision_year, trend_class, slope_per_year, mk_p_value, fitted_years, is_small_site). The export drops a current offset only when it has no curated polygon (`_offsets_collection`). `OFFSET_WITHHELD_FIELDS` lists the names that must never be published.
- Marts: `marts.fct_offset_vegetation_summary` has `no_trend_reason` (`fund_only`, `no_geometry`, `not_measured`, `no_valid_pixels`, `too_few_years`, or null when tested). `marts.fct_offset_area` has `stated_area_ha`, `computed_area_ha`, `area_ratio` and `as_of`. `export.OFFSETS_FEATURES_QUERY` takes the as_of date as its parameter and returns the published fields.
- Test export helper: `tests/test_export.py` has fixtures `offsets_paths` (a private root with curated offsets and an ABS snapshot, DuckDB overridden to the session `offsets_warehouse`) and `export_offsets(paths, tmp_path)`, which calls `run_export`. `exported_json` reads a logical file back. `offsets_warehouse.root` holds the raw offsets snapshots, which `offsets_paths` does not.
- `docs/research/framework-findings.md` rows are 8 pipe-delimited cells (`len(row.split("|")) == 9`). The st-c28f rows (lines 139-140) are the template.

## Design decisions

1. Published source: the notebook reads the latest local export when `manifest.json` has an `offsets` entry. The folder comes from env `ACCU_TRACKER_EXPORT`, default `paths.export_dir`, so a copy from `accu-tracker site preview-data` also works. Otherwise it falls back to the DuckDB marts: `export.OFFSETS_FEATURES_QUERY` restricted to ids with a row in `paths.offsets_geometry_parquet(as_of)`. It prints and records which source it used. The export is the real published artefact, so it wins when present.
2. Pure, importable-by-exec functions in a notebook cell, so they can be unit tested with synthetic data:
   - `draw_check_sample(offset_ids, n, seed)`: sort ids in numeric-then-text order, `np.random.default_rng(seed).choice(len, size=min(n, len), replace=False)`, return the ids sorted in the same order. Output does not depend on input order.
   - `reconcile(register_ids, export_ids, reasons)`: returns the counts and a frame of (offset_id, in_register, in_export, reason).
   - `area_outliers(frame, low=0.5, high=2.0)`: ratio = computed_area_ha / stated_area_ha where stated > 0. Outliers are ratio < 0.5 or ratio > 2. Ids with no stated or no computed area are returned separately as "no ratio".
3. Reasons for an id difference:
   - Register-only: `no_trend_reason` from the warehouse summary when the id is there. Otherwise "no polygon in snapshot" when all its raw features lack geometry, otherwise "not in the warehouse build (warehouse as_of X, snapshot as_of Y)", otherwise "no curated geometry".
   - Export-only: "not in the latest register snapshot (removed, or export older than the snapshot)".
   - The snapshot as_of, warehouse as_of and export as_of are all reported. A mismatch is reported as a finding, not raised.
4. The hand-check sample is write-once, like V5: `outputs/v1-hand-check.csv` is kept on a rerun, because Jarrod fills it in. The notebook says "delete it to redraw". The reconciliation outputs are rewritten every run.
5. Sample columns are the published field names plus these empty check columns: `viewer_found`, `viewer_area_ha`, `viewer_type`, `viewer_bioregion`, `area_agrees`, `note`. None of these may equal any `OFFSET_WITHHELD_FIELDS` name (do not call one `offset_location`). Values come from the published export rows only. Write `offset_id` as a string.
6. Seed: `SEED = 20261120` in the setup cell, and `SAMPLE_SIZE = 20`. The sample size is min(20, published count), so the fixture (10 offsets) yields 10 and a real run yields 20.
7. Outputs (all under `outputs/`): `v1-reconciliation.csv` (columns check, register_snapshot, published, difference; rows: offsets, ids only in one side, area outliers, no-ratio count), `v1-id-differences.csv`, `v1-area-outliers.csv`, `v1-hand-check.csv`.
8. The notebook states the CRS record: polygons EPSG:7844 (not used for any computation here), areas measured in EPSG:3577, units hectares. It states that outputs stay local and are CC BY-NC 4.0 offsets material (published fields only). The Sources section carries the DWER-078 CC BY-NC 4.0 line and the DEA CC BY 4.0 line, so the skeleton test passes.

## Steps

1. Batch 1, task `v1-notebook`: add the notebook to `notebooks/make_notebooks.py` as `v1_register_check()`, register `05-v1-register-check.ipynb` in `write_all`, and generate it with `python notebooks/make_notebooks.py`. Write `tests/test_notebook_v1_check.py`. Update the two name lists in `tests/test_notebooks.py`. Run `ruff format notebooks` equivalence: the code-cell strings in the generator must already be ruff-formatted and import-sorted, because `ruff check` and `ruff format --check` lint `.ipynb` and the generator test compares bytes. Iterate on the strings, not on the generated file.
2. Batch 2, task `v1-findings`: append the framework-findings rows and add the findings test, then run the full gate.

## What each test proves (`tests/test_notebook_v1_check.py`)

- `test_runs_on_fixture_and_writes_outputs` (export present): build the export with `offsets_paths` and `export_offsets`. Run the notebook with data root `offsets_warehouse.root` and `ACCU_TRACKER_EXPORT` set to `offsets_paths.export_dir`. It proves the notebook runs top to bottom, writes `v1-reconciliation.csv` and `v1-hand-check.csv`, reports 10 offsets on both sides with no id differences, and records the source as the export.
- `test_falls_back_to_marts_without_an_export`: the data root has no `reports/export`. It proves the fallback runs, records the source as the marts, and gives the same published ids.
- `test_sample_is_seeded`: `draw_check_sample` on a 200-id synthetic population gives 20 ids. It gives the same 20 ids for the same seed even when the input is shuffled, and different ids for another seed. All sampled ids are unique members of the population. `"SEED = 20261120"` appears in the notebook's code, and the fixture run's sample equals `draw_check_sample(published_ids, 20, SEED)`.
- `test_hand_check_columns_are_published_fields_only`: the CSV header equals `OFFSET_FEATURE_FIELDS` plus the six empty check columns. No `OFFSET_WITHHELD_FIELDS` name is in the header. The check columns are all empty. Only published ids appear, and `offset_id` is read back as string.
- `test_rerun_keeps_the_hand_check`: edit a check cell in the CSV, rerun, and the bytes are unchanged. The reconciliation file is rewritten.
- `test_reconcile_reports_differences_with_reasons`: synthetic ids with an id on only one side give both difference rows with the stated reasons. `no_trend_reason` is passed through.
- `test_area_outliers`: synthetic frame with ratios 0.49, 0.5, 2.0, 2.01, a null stated area and a zero stated area. Only 0.49 and 2.01 are outliers, and the null and zero rows are listed as "no ratio".
- `test_notebook_names_the_check_and_crs`: the markdown names V1, the design file, EPSG:7844, EPSG:3577 and the WA Offsets Register viewer. The notebook follows the skeleton (also covered by the updated `tests/test_notebooks.py`).
- `test_findings_record_the_v1_touchpoints`: `docs/research/framework-findings.md` has at least one `| st-e64b |` row, each with 8 cells.

## Verification (AGENTS.md order, one per line, env `accu-tracker`)

`ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.

## Implementation Notes

- 2026-11-19T20:35:38.693Z: build-flow done: ruff, mypy clean; pytest 1608 passed, 1 skipped.
