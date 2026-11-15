---
id: st-25b9
title: Give the NDVI engine an offsets subject loader and a separate results file
type: feature
epic: st-64d0
priority: P2
complexity: hard
depends_on: [st-0e4a]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/s2_trend.py, tests/s2_offsets_fakes.py, tests/test_cli_s2_offsets.py, tests/test_config.py, tests/test_offsets_docs.py, tests/test_s2_offsets.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Let the existing Sentinel-2 NDVI engine measure offset sites. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 4. Code: `src/accu_tracker/s2_trend.py` (`Project`, `load_subset`, `stratified_sample`, `project_load_units`, `run`), `src/accu_tracker/cli.py` (`_select_projects`, `_s2`, the `s2 estimate` and `s2 run` commands), `src/accu_tracker/budget.py`, `tests/test_s2_trend.py`.

The measurement stays the same as the ACCU run: Sentinel-2 ARD at 10 m, 1 August to 31 October, 2017 to 2026, the same cloud mask and the EPSG:3577 grid. The functions that measure (`ndvi`, `annual_median`, `zonal_stats`, `summarise`, `pooled_project_year`) are not edited.

What to add:

- A loader beside `load_subset`, returning the `Project` records the engine already takes: one per current offset in `marts.dim_offset` that is not fund-only and has a geometry in the latest `curated/offsets/geometry/<as_of>.parquet`. `project_id` is the offset ID, `method_family` is the cleaned offset type, `registration_year` is the decision year (none for a placeholder date), `area_ha` is the computed area, `geometry_crs` is 7844, and `extent` is a new constant `offset_site`.
- `run` writes to `curated/vegetation_trend.parquet` through `paths.vegetation_trend`. Give it an output path argument that defaults to that file, and add `curated/offset_vegetation_trend.parquet` to `config.Paths` for offsets. The metering CSV follows the same split. The ACCU file is never touched by an offsets run.
- `accu-tracker s2 estimate` and `accu-tracker s2 run` take `--subject accu|offsets`, default `accu`. `--only` takes offset IDs when the subject is offsets. `s2 estimate` downloads nothing and is how the offsets download gets sized before Jarrod decides on it.

Do not run a real download in this story. Tests use fake search and load functions as `tests/test_s2_trend.py` does. Standing rules: tests use no network and install nothing; docs and messages are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] On a fixture data root with the offsets pipeline built, the loader returns one `Project` per current offset that is not fund-only; a test asserts the exact set of offset IDs and that the fund-only fixture offset is absent
- [ ] Each returned record has `extent` `offset_site`, `geometry_crs` 7844, `method_family` equal to the cleaned offset type, and `registration_year` equal to the decision year, or none for the placeholder-date offset
- [ ] `accu-tracker s2 estimate --subject offsets --full` on the fixture data root exits 0, prints the estimate summary and the memory plan, and makes no network request
- [ ] `accu-tracker s2 run --subject offsets --full` without `--yes` exits 2 and writes nothing
- [ ] With fake search and load functions, an offsets run writes `curated/offset_vegetation_trend.parquet` whose rows all have `extent` `offset_site`, and leaves an existing `curated/vegetation_trend.parquet` byte-identical
- [ ] `--only` with an ID that is not an offset in the subset exits non-zero naming the ID
- [ ] With no `--subject`, the commands behave as before: the tests in `tests/test_s2_trend.py` and `tests/test_cli.py` pass with no change to their assertions
- [ ] The diff of `src/accu_tracker/s2_trend.py` does not touch the bodies of `ndvi`, `annual_median`, `zonal_stats`, `summarise` or `pooled_project_year`
- [ ] `README.md` documents `--subject`, and `docs/research/framework-findings.md` has a new entry on reusing the engine for a second subject

## Implementation Plan

## st-25b9 plan: measure WA offset sites with the existing Sentinel-2 NDVI engine

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-25b9` (branch `story/st-25b9`, base 9c4755a). The pointers in the story are correct. `s2_trend.Project`, `load_subset`, `stratified_sample`, `project_load_units` and `run` exist. `cli._select_projects` and `_s2` hold the `s2 estimate` and `s2 run` logic. `budget.estimate` and `memory_summary_lines` print the summary. The offsets prerequisites have merged: `marts.dim_offset` (type-2, `is_current`, cleaned `offset_type`, `decision_date` null for the 2100-01-01 placeholder), `curated/offsets/geometry/<as_of>.parquet` (EPSG:7844, columns `offset_id`, `computed_area_ha`, `geometry`, ...), `Paths.offsets_curated`, `Paths.offsets_geometry_parquet`, and the session fixture `offsets_warehouse` in `tests/conftest.py`. That fixture holds both offsets snapshots built, plus the ACCU `curated/vegetation_trend.parquet` written by `build_fixture_root`.

`dim_offset` has no `is_fund_only` column. The loader therefore applies the staging rule in Python: split the type on commas, trim each token, and treat the offset as fund-only when the tokens are exactly `["Offset funds"]`.

Expected subset on the fixture: `900001 900002 900004 900005 900006 900008 900009 900010 900011`, 9 offsets.
- 900003 is fund-only.
- 900007 was removed in snapshot 2, so it has no current row.

Types and decision years:

| Offset | Type | Decision year |
| --- | --- | --- |
| 900001 | Rehabilitation | 2019 |
| 900002 | Restoration,Onground management | 2019 |
| 900004 | Offset funds,Onground management | 2020 |
| 900005 | Land acquisition | 2017 |
| 900006 | Land acquisition | None (placeholder) |
| 900008 | Land acquisition | 2021 |
| 900009 | Rehabilitation | 2021 |
| 900010 | Land acquisition | 2022 |
| 900011 | Land acquisition | 2022 |

### Steps

1. **`src/accu_tracker/config.py`**: add the property `Paths.offset_vegetation_trend`, which returns `curated / "offset_vegetation_trend.parquet"`.
   - Test `tests/test_config.py::test_offset_vegetation_trend_sits_beside_the_accu_file` proves the path and that it differs from `vegetation_trend`.

2. **`src/accu_tracker/s2_trend.py`**: changes outside the five measuring functions only.
   - Add the constants `EXTENT_OFFSET_SITE = "offset_site"` and `OFFSET_FUNDS = "Offset funds"`.
   - Add `is_fund_only_type(offset_type)`.
   - Add the private `_latest_offsets_geometry(paths)`. It returns the last file of `sorted(glob("*.parquet"))` and raises `FileNotFoundError` naming `accu-tracker curate offsets` when there is none.
   - Add `load_offset_subset(paths) -> list[Project]`. It reads the latest geometry with `expect_epsg(..., STORAGE_EPSG)` and refuses duplicate `offset_id` rows. It queries `select offset_id, offset_type, year(decision_date) from marts.dim_offset where is_current order by offset_id` read-only. It drops fund-only offsets and offsets with no geometry row. Each record gets `project_id`=offset ID, `method_family`=type, `registration_year`=year or None, `area_ha`=`computed_area_ha`, `geometry_crs`=7844 and `extent`=`offset_site`.
   - Add the keyword `out: Path | None = None` to `run` (`None` means `paths.vegetation_trend`). Only line `out = paths.vegetation_trend` changes in the run body.
   - Update the docstrings of the module, `Project`, `TrendRow` and `run`.
   - Leave `ndvi`, `annual_median`, `zonal_stats`, `summarise` and `pooled_project_year` byte-identical, docstrings included.

3. **`tests/s2_offsets_fakes.py`** (new helper module, not a test file): `one_item_search(*args, **kwargs)` returns a single fixed `pystac.Item` dated 2021-08-01. `grid_load(items, bands, *, crs, resolution, bbox, **kwargs)` returns a constant dataset on the requested grid (red 0.1, NIR 0.4, four August and September 2021 dates, geoframe attrs). This fake was verified during planning: every curated fixture offset came out with status ok.

4. **`tests/test_s2_offsets.py`** (new). Library tests:
   - **AC1, exact set:** `load_offset_subset(offsets_warehouse)` returns exactly the 9 IDs above in order, and 900003 and 900007 are absent.
   - **AC2, field mapping:** each record has extent `offset_site` (equal to the constant), `geometry_crs` 7844, `method_family` equal to the expected type (also cross-checked against `marts.dim_offset.offset_type`), and the expected decision year (None for 900006).
   - Area and geometry equal the `computed_area_ha` and geometry of `offsets_geometry_parquet("2026-11-15")`.
   - The latest file wins and a missing geometry drops the offset: a copied root gets a later `2026-12-15.parquet` without 900005, and 8 IDs come back.
   - On the ACCU-only `warehouse` fixture the loader raises `FileNotFoundError` matching `curate offsets`.
   - `is_fund_only_type` cases: `Offset funds`, padded spelling, two-token type, other types, empty string, None.
   - **AC5, library half:** in a copytree of `offsets_warehouse`, `run(paths, offsets, [2021], search=one_item_search, load=grid_load, out=paths.offset_vegetation_trend)` returns 9. The offset file then holds the 9 IDs, all with extent `offset_site` and status ok, and the ACCU file is byte-identical with the same mtime.
   - `run` without `out` still writes `paths.vegetation_trend` and creates no offset file.

5. **`src/accu_tracker/cli.py`**:
   - Add `S2_SUBJECTS = ("accu", "offsets")` and `--subject` (choices, default `accu`) to both `s2 estimate` and `s2 run`.
   - `--only` gets metavar `ID` and help saying it takes offset IDs with `--subject offsets`.
   - `_select_projects` calls `s2_trend.load_offset_subset(paths)` for offsets and `s2_trend.load_subset(paths)` otherwise. Both are looked up at call time so existing monkeypatches keep working.
   - The unknown-ID message is `not in the offsets subset: ...` for offsets. The ACCU message stays `not in the subset: ...`.
   - For offsets, `_s2` prints `subject: offsets, results to <path>` and `extent: N offset_site`. The ACCU output is unchanged.
   - The offsets byte report is `reports/offset_s2_bytes_<UTC>.csv`; ACCU stays `s2_bytes_<UTC>.csv`.
   - The runner gets `out=paths.offset_vegetation_trend` only for offsets, so ACCU kwargs stay `{metering, threads, memory}` (plus `retry_failed`). The `wrote ...` messages, including the `CapReached` one, print the subject's output path.
   - Update the module docstring.

6. **`tests/test_cli_s2_offsets.py`** (new). CLI tests:
   - Parser: default subject `accu` for both commands, `--subject offsets` parses, `--subject cea` exits 2, and `--help` lists `--subject`.
   - **AC3:** `s2 estimate --subject offsets --full` on `offsets_warehouse` exits 0. It prints `projects: 9`, the `load units:`, `estimated download:`, `memory budget:` and `largest unit memory:` lines, `extent: 9 offset_site` and the subject line. `socket.socket.connect`, `socket.create_connection` and `s2_trend.run` are patched to fail, and the data-root file listing (path, size, mtime_ns) is unchanged.
   - **AC4:** `s2 run --subject offsets --full` without `--yes` exits 2, prints `METERED_MESSAGE` on stderr and leaves the listing unchanged.
   - **AC5, CLI half:** in a copied root with `s2_trend.run` patched to `functools.partial(real_run, search=one_item_search, load=grid_load)` and fake counter and block size, `s2 run --subject offsets --full --yes --years 2021` exits 0. It writes the offset file (9 IDs, all `offset_site`) and exactly one `offset_s2_bytes_\d{8}T\d{6}Z\.csv`, no `s2_bytes_*.csv`, and prints `wrote 9 project-year rows to <offset path>`. The ACCU file stays byte-identical.
   - A fake runner receives `out == offset_vegetation_trend` with and without `--retry-failed`, and `CapReached` exits 3, naming the offset path.
   - `--only 900001 900005` with offsets gives `projects: 2`.
   - **AC6:** `--only` with 900003, 900007 or EOP100754 exits 1 with `not in the offsets subset: <id>`.
   - **AC7:** without `--subject`, `--only 900001` fails with `not in the subset: 900001`, and `--subject accu` prints the same stdout as no flag.

7. **Docs**:
   - `README.md`: a paragraph after the offsets marts paragraph (before `## Quick start`). It covers the subject set, the field mapping, the unchanged measurement, the output and report names, that the ACCU file is untouched, that `accu-tracker load` does not read the offsets file, the dry-season limitation in the north and the arid interior, and the instruction to size with `s2 estimate --subject offsets` before any fetch. Two Quick start lines: `s2 estimate --subject offsets --full` and `s2 run --subject offsets --full --yes`.
   - `docs/research/framework-findings.md`: one `| st-25b9 |` row after the st-0e4a row.
   - `tests/test_offsets_docs.py`: two new tests check the README strings and the single st-25b9 row. The existing `test_no_new_em_dashes` covers both files.

8. **Verification**:
   - Gate, in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`, all in conda env `accu-tracker`.
   - **AC7:** `tests/test_s2_trend.py` and `tests/test_cli.py` must pass unedited.
   - **AC8:** an ast check compares the source segments of the five measuring functions between `git show main:src/accu_tracker/s2_trend.py` and the working tree, and they must be identical. Read `git diff main -- src/accu_tracker/s2_trend.py` as well.
   - Do not run a real download in this story. No network, no installs.

### Acceptance criteria to tests

| AC | Covered by |
| --- | --- |
| AC1 | `test_s2_offsets.py` exact-set test |
| AC2 | `test_s2_offsets.py` field-mapping test |
| AC3 | `test_cli_s2_offsets.py` estimate test (socket patched, listing unchanged) |
| AC4 | `test_cli_s2_offsets.py` no-`--yes` test |
| AC5 | Library run test and CLI run test (byte-identical ACCU file, offset file all `offset_site`) |
| AC6 | Parametrized `--only` test |
| AC7 | Unchanged `test_s2_trend.py` and `test_cli.py`, plus the default-subject tests |
| AC8 | ast check in the gate step |
| AC9 | `test_offsets_docs.py` new tests |

### Batches

- **Batch 1 (parallel, disjoint files):**
  - T1, library: `config.py`, `s2_trend.py`, `tests/s2_offsets_fakes.py`, `tests/test_s2_offsets.py`, `tests/test_config.py`.
  - T3, docs: `README.md`, `docs/research/framework-findings.md`, `tests/test_offsets_docs.py`.
- **Batch 2:** T2, CLI: `cli.py`, `tests/test_cli_s2_offsets.py`. It needs T1's loader, constant, `run(out=...)`, `Paths.offset_vegetation_trend` and the fakes module.

## Implementation Notes

- 2026-11-15T12:23:48.067Z: build-flow wf_1dd5aef4-6a8 done: 2 batches (T1 loader + run out path + Paths.offset_vegetation_trend; T3 README + findings; T2 CLI --subject). Verification: ruff check clean, ruff format clean (89 files), mypy clean (20 files), pytest 1228 passed, 1 skipped. Protected functions unchanged; test_s2_trend.py and test_cli.py unedited.
