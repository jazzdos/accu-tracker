---
id: st-d81b
title: Record failed project-years and add --retry-failed
type: feature
epic: st-674b
priority: P2
depends_on: [st-f477]
touches: [README.md, dbt/models/marts/fct_vegetation_trend.sql, dbt/models/marts/schema.yml, dbt/models/staging/sources.yml, src/accu_tracker/cli.py, src/accu_tracker/load.py, src/accu_tracker/s2_trend.py, tests/test_dbt_vegetation.py, tests/test_s2_trend.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 5: a failed unit-year (no STAC items, load error) must not stop the Sentinel-2 run. Because results keep the (project, year) grain, the planned rule is: if any of a project-year's units fails, the project-year row is written with `status = 'failed'`, null statistics and the failing unit ids plus error class in a column; otherwise `status = 'ok'`. The run continues. `--retry-failed` reruns only failed project-years (replacing their rows), and the run ends with a summary of failure counts by error class.

Pointers: `run` and `TrendRow` in `src/accu_tracker/s2_trend.py`, `load.VEGETATION_TREND_DDL`, `_s2` in `cli.py`, `dbt/models/marts/fct_vegetation_trend.sql`. The mart keeps only `status = 'ok'` rows so statistics stay non-null downstream.

## Acceptance Criteria

- [ ] A fake loader that raises for one unit of a two-unit project writes that project-year with `status = 'failed'`, null `ndvi_median` and `ndvi_mean`, and the unit id in the failure column; the next project-year still runs (pytest).
- [ ] A fake search returning no items produces `status = 'failed'` with error class `no_items` (pytest).
- [ ] A normal rerun skips both ok and failed project-years; `--retry-failed` reruns only the failed ones and replaces their rows (pytest counting loader calls).
- [ ] The run prints a summary line with counts by error class (pytest on captured output).
- [ ] `fct_vegetation_trend` excludes failed rows and its `ndvi_median` has a `not_null` test that passes on a fixture containing a failed row (pytest via dbt build).

## Implementation Notes

- 2026-11-03T08:12:36.655Z: Run rules (Jarrod, 2026-11-03, cloud batch 2): offline only. Fixtures and fakes only; no real download, no STAC, DEA or other network request, and no --yes run outside tests. Do not claim or edit st-b09e or st-236f. Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree. Never write a commit subject starting with 'story '.

## Implementation Plan

# st-d81b: record failed project-years and add --retry-failed

All pointers verified in `/home/user/accu-tracker/.worktrees/st-d81b` (branch `story/st-d81b`). st-f477 (pooling) and st-c3ba (CEA extent) are merged: `pooled_project_year`, `project_load_units`, `TrendRow.extent/load_units/valid_pixels` and the matching DDL exist. Offline only: fakes and fixtures, no download, no `--yes` outside tests. Run commands as `conda run -n accu-tracker <cmd>` from the worktree. Do not touch st-b09e or st-236f. No commit subject starting with `story `.

## Decisions (the story leaves these open)

1. **Schema.** `TrendRow` and `raw.vegetation_trend` gain two columns, appended last so `test_vegetation_trend_ddl_matches_trend_row` still holds:
   - `status varchar`: `'ok'` or `'failed'`.
   - `failure varchar`: null when ok. When failed it is `unit_id=error_class` entries joined by `;`.
   - A unit id is `"+".join(unit.parcel_ids)`. Parcel ids look like `PROJ:0003`, are sorted, and are stable across runs, so the id is deterministic.
   - A failed row has null `ndvi_median`, `ndvi_mean` and `valid_fraction`; `pixel_count`, `valid_pixels` and `observation_count` are 0; `item_ids` is `""`; `load_units` is the project's unit count; `crs` is `EPSG:3577`; `extent` is the project's extent.
   - Files and rows without the columns read as `status='ok'`, `failure` null (extend `with_trend_defaults` and `VEGETATION_TREND_DEFAULTS`).
2. **Failure rules in `pooled_project_year`** (the `run` path; `project_year` stays the stage-1 reference, unchanged).
   - Each unit is wrapped. `search` returning zero items is error class `no_items`. Any `Exception` raised by search, load, NDVI or masking is classed by `type(exc).__name__`.
   - The project-year stops at the first failing unit. Remaining units are not loaded, so no bytes are spent on a row that will be discarded. The failure column holds that unit.
   - The up-front validation errors (empty unit list, unit of another project, wrong CRS) still raise `ValueError`; they are caller bugs, not data failures.
   - If all units load but the pooled result has `valid_pixels == 0` (all pixels masked, or no pixel centres in the extent), the row is `failed` with class `no_valid_pixels` on every unit. The mart's `ndvi_median` `not_null` test must hold on real data, and an `ok` row with a null median would break it. `--retry-failed` will also rerun these rows; say so in the docstring.
   - This removes the old behaviour where a no-items unit added its pixels to `pixel_count` and the row stayed `ok`. `_unit_pixel_count` (and its `GeoBox` import if unused) then has no caller; delete it. Two existing tests encode the old behaviour and are rewritten (see step 3).
3. **`run(..., retry_failed: bool = False)`.**
   - Existing rows are read through `with_trend_defaults` as before. The wrong-extent drop is unchanged and applies to every status.
   - Normal run: pending years are the requested years with no row at all, so ok and failed rows are both skipped.
   - `retry_failed=True`: pending years are the requested years whose existing row is `failed` and nothing else. The failed rows are removed from the table, the rerun rows are appended, and they replace them one-for-one, with no duplicate (project, year).
   - The file is still rewritten after each project.
   - It returns the number of rows written (failed rows included).
   - It prints one summary line to stdout at the end, always: `failed project-years: N` when N is 0, otherwise `failed project-years: N (error_class=count, ...)`, classes sorted by name. The count is of project-years written in this call, and a row with two classes counts once under each. Add a helper `failure_classes(failure: str | None) -> list[str]` that parses the column.
4. **CLI.** `s2 run` gets `--retry-failed`. `_s2` calls `s2_trend.run(paths, projects, args.years)` unchanged when the flag is off and adds `retry_failed=True` only when it is on. That leaves the `fake_run(paths, projects, years)` stubs in `tests/test_cli.py` working, and that file is outside this story's `touches`. `--retry-failed` is not added to `estimate`.
5. **dbt.**
   - `fct_vegetation_trend.sql` filters `where t.status = 'ok'` and keeps its current column list. Exposing `status`/`failure` would change the versioned export parquet through `select *`. Failed rows stay in `raw.vegetation_trend` and the parquet.
   - `schema.yml` adds `tests: [not_null]` on `ndvi_median` for `fct_vegetation_trend`, updates the description (failed project-years are excluded) and adds a short note on `sources.yml`'s `vegetation_trend` entry.
   - `fct_vegetation_summary` already ignores null medians and needs no change.
6. `docs/research/framework-findings.md`: no new geoframe touchpoint (`geoframe.dea` calls are unchanged), so no entry is required. Add one only if the implementer hits a framework issue.
7. README: add one line under the `s2 run` command for `--retry-failed`. The implementer may skip this if README is judged out of scope.

## Steps and what each test proves (TDD: red first, then green)

**Batch 1, task A: `src/accu_tracker/s2_trend.py`, `src/accu_tracker/load.py`, `tests/test_s2_trend.py`**
- A1. Test: a fake loader raises for the second of two units (the `UNIT_A`/`UNIT_B` multipolygon). `pooled_project_year` returns `status == 'failed'`, null `ndvi_median` and `ndvi_mean`, `failure == f"{unit_b_id}=RuntimeError"` (the unit id is `"+".join(unit.parcel_ids)` of the second unit). Via `run` on two projects, the next project-year still runs and is `ok`. This proves the run continues and the failing unit id is recorded.
- A2. Test: a fake search returning an empty `pystac.ItemCollection` gives `failed` with `failure` ending `=no_items`, and the loader is never called. A search that returns items for the first unit and none for the second fails on the second.
- A3. Test, counting loader calls: after a first `run` with one failing project-year plus ok ones, a second normal `run` makes 0 loader calls and writes 0 rows. With `retry_failed=True` and a loader that now works, only the failed project-year is loaded. Its row is replaced (`status == 'ok'`, same (project, year) key, no duplicates, other rows' `run_at` unchanged) and the return value is 1. Retry on a table with no failed rows does 0 loads. Retry with `years` limited only touches failed rows in those years.
- A4. Test with `capsys`: `run` prints `failed project-years: 2 (RuntimeError=1, no_items=1)` for a mixed run, and `failed project-years: 0` for a clean run. `failure_classes` is unit-tested on a two-entry string and on `None`/`""`.
- A5. Test: `TrendRow` fields end with `status`, `failure`, and `TREND_COLUMNS` match. A legacy file without them (reuse `test_run_resumes_on_a_results_file_without_the_pooling_columns`) reads as `status == 'ok'` with null `failure`, and the parquet written by `run` has both columns. The existing `test_vegetation_trend_ddl_matches_trend_row` in `tests/test_load.py` must pass unmodified. Add `status`/`failure` to `load.VEGETATION_TREND_DDL` and `status = coalesce(status, 'ok')` to `VEGETATION_TREND_DEFAULTS`. Add a `tests/test_s2_trend.py` test that `load_all` on a root holding a failed row and the legacy fixture yields `status` values `failed`/`ok` with no nulls.
- A6. Rewrite the two tests that encode the old no-items behaviour. `test_a_unit_without_items_counts_its_pixels_as_not_valid` becomes the A2 case. In `test_pooled_path_matches_project_year_for_a_single_parcel` the `found=False` branch asserts `status == 'failed'` and `no_items` instead of the equality with the reference. Add a test that an all-NaN load gives `failed` with `no_valid_pixels`.
- Implement, then run `ruff check/format --check src tests notebooks`, `mypy src` and `pytest -q` on the whole suite (all in the `accu-tracker` conda env, one command per line).

**Batch 2, task B: dbt mart, `dbt/models/marts/fct_vegetation_trend.sql`, `dbt/models/marts/schema.yml`, `dbt/models/staging/sources.yml`, `tests/test_dbt_vegetation.py`**
- B1. Test (module fixture modelled on `extent_warehouse`): build a warehouse via `s2_trend.run` on fakes where one project-year fails (loader raises for one project's one year) and the rest are ok, then `load_all`, `snapshot_all`, `build`. `marts.fct_vegetation_trend` has no row for the failed (project, year) and `raw.vegetation_trend` has it with `status = 'failed'` and null `ndvi_median`. The mart's column set is unchanged (no `status`/`failure`).
- B2. Test: `run_dbt(["test", "--select", "fct_vegetation_trend"])` on a copy of that warehouse passes, which includes the new `not_null` on `ndvi_median` and shows the test passes with a failed row in raw. Test that the `not_null` test is real: insert a row with null `ndvi_median` into `marts.fct_vegetation_trend` on a copy and expect `DbtError` mentioning `not_null_fct_vegetation_trend_ndvi_median`.
- B3. Existing dbt tests (54-row passthrough, summary slopes, `extent_warehouse`) must stay green.

**Batch 2, task C: `src/accu_tracker/cli.py` and CLI test in `tests/test_s2_trend.py`**
- C1. Test (`cli.main` with `monkeypatch` of `s2_trend.run`, on the `warehouse` fixture): `s2 run --yes --only EOP100754 --retry-failed --cap-gb 1000` calls `run` with `retry_failed=True`. Without the flag, `run` is called with no `retry_failed` argument (the existing `tests/test_cli.py` stubs stay valid). `s2 run --help` lists `--retry-failed`, and `s2 estimate --retry-failed` exits 2 (argparse rejects it).
- C2. Add the flag to the `run` branch of the `s2` parser and wire it in `_s2`. Keep the "wrote N project-year rows" line.

## Final verification (after both batches)
One command per line: `conda run -n accu-tracker ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Commit without a `story ` subject prefix.
