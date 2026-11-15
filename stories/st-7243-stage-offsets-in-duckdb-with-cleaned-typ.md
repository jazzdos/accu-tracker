---
id: st-7243
title: "Stage offsets in DuckDB with cleaned types, dates and areas"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-5a39]
touches: [dbt/macros/offsets.sql, dbt/models/staging/schema.yml, dbt/models/staging/sources.yml, dbt/models/staging/stg_offset_rows.sql, dbt/models/staging/stg_offsets.sql, dbt/tests/assert_offset_attributes_agree_across_polygon_rows.sql, dbt/tests/assert_offset_maps_to_one_project.sql, dbt/tests/assert_offset_values_parse.sql, dbt/tests/warn_unknown_offset_type_token.sql, src/accu_tracker/cli.py, src/accu_tracker/load.py, tests/test_offsets_staging.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Load the curated offsets files into DuckDB and add the dbt staging models. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 3. Precedents: `load.load_cea` (a DDL creates the table empty when there is no file, so `dbt build` passes on a data root without the dataset), `dbt/models/staging/stg_cea.sql`, `dbt/models/staging/sources.yml` and `schema.yml`, `tests/test_dbt_staging.py`.

Inputs written by `accu-tracker curate offsets`: `curated/offsets/rows/<as_of>.parquet` (one row per polygon row, 30 raw attribute columns as text plus `as_of`) and `curated/offsets/geometry/<as_of>.parquet` (one row per offset: `offset_id`, `as_of`, `polygon_count`, `repaired_count`, `computed_area_ha`, `area_crs`, `geometry_fingerprint`, `geometry`).

Load: `raw.offsets_rows` from every rows file and `raw.offset_geometry` from every geometry file without the geometry column. `accu-tracker load` includes both.

Staging: `stg_offset_rows` (polygon-row grain, cleaned) and `stg_offsets` (one row per `as_of` and offset ID, joined to `raw.offset_geometry`). Cleaning: trim; a blank becomes null; strip the single quotes around `o_type`; cast `o_area` and `p_area` to double; cast `d_date` to date, with `2100-01-01` becoming null and a flag `decision_date_is_placeholder`. Readable column names: `offset_id` (`o_id`), `project_ref` (`p_id`), `project_number`, `project_name`, `proponent` (`p_propnent`), `project_status` (`p_p_status`), `statutory_process` (`p_s_proc`), `statutory_part` (`Part IV` or `Part V`), `offset_type`, `condition_status` (`o_con_st`), `stated_area_ha` (`o_area`), `security_arrangements` (`o_sec_arg`), `governance_arrangements` (`o_gov_argmt`), `delivery_agent` (`o_del_agent`), `decision_id`, `decision_date`, `decision_number` (`d_mstmtno`), `offset_bioregions` (`o_bioreg`), `offset_location` (`o_loc_text`). Type flags from the comma-joined `offset_type`: `is_land_acquisition`, `is_rehabilitation`, `is_onground_management`, `is_restoration`, `is_offset_funds`, `is_other`, and `is_fund_only` (true when `Offset funds` is the only type).

Attributes repeat on every polygon row of an offset, so `stg_offsets` takes one value per offset and a test proves they agree. `p_rimpact` (residual impact) differs between the rows of a few real offsets, so it is not carried to `stg_offsets` and is outside that test.

Give every offsets model and test the dbt tag `offsets`; a later story builds and excludes by that tag. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] `accu-tracker load` on a fixture data root with both offsets snapshots curated creates `raw.offsets_rows` with one row per polygon row over both snapshots and `raw.offset_geometry` with one row per offset per snapshot
- [ ] On a data root with no curated offsets files, `accu-tracker load` creates both tables empty and `dbt build` passes
- [ ] A rows file lacking one of the 30 expected columns makes the load fail with a message naming the column
- [ ] `staging.stg_offsets` has exactly one row per `as_of` and `offset_id`, enforced by a dbt test
- [ ] Tests on named fixture offsets assert: the quotes are stripped from `offset_type`; the two-type offset has both flags true; a single-space value is null; `stated_area_ha` is a double and null for the blank-area offset; `decision_date` is a date; the placeholder-date offset has a null `decision_date` and `decision_date_is_placeholder` true
- [ ] `is_fund_only` is true for the fixture's `'Offset funds'` offset and false for the `'Offset funds,Onground management'` offset
- [ ] `statutory_part` is `Part IV` for the fixture's Part IV offset and `Part V` for the others
- [ ] A dbt test fails when an offset ID maps to more than one project in one snapshot; a pytest proves it on a tampered copy of the fixture, and the test passes on the fixture
- [ ] A dbt test fails when a staged attribute other than `p_rimpact` differs between the polygon rows of an offset in one snapshot; a pytest proves it on a tampered copy, and the test passes on the fixture although `p_rimpact` differs within one offset
- [ ] A type token outside the six known ones makes a dbt test warn, not fail, and the stored failure names the token
- [ ] `dbt ls --select tag:offsets` lists every model and test added here, and `dbt/models/staging/schema.yml` describes every column of `stg_offsets`

## Implementation Plan

## Verified against the worktree (st-7243)

- Prerequisites are present: `src/accu_tracker/offsets.py` (`EXPECTED_FIELDS` 30 names, `ROWS_COLUMNS` = fields + `as_of`, `GEOMETRY_COLUMNS`, `curate_offsets`), `config.Paths.offsets_curated / offsets_rows_parquet(as_of) / offsets_geometry_parquet(as_of)`, `tests/fixture_root.py::lay_offsets_snapshots`, `tests/offsets_service.py`, fixtures for 2026-10-15 and 2026-11-15. Rows parquet: `objectid` and `id` are int64, all other fields string, plus `as_of` string. `load.load_cea` is the empty-DDL precedent. `dbt/macros/clean.sql` has `clean_text` (which also nulls `'n/a'`, so offsets get their own macro). `snapshots.run_dbt` and `snapshots.build` exist and `build` returns warned test names.
- Fixture facts to test against (README plus pages): snapshot 1 has 14 polygon rows and 10 offsets (900001..900010); snapshot 2 has 14 rows and 10 offsets (900001..900006, 900008..900011). Expect 28 rows in `raw.offsets_rows` and 20 rows in `raw.offset_geometry`; the implementer re-checks these counts against the curated parquet before hard-coding. Named cases: 900001 (3 rows, `'Rehabilitation'`, `d_mstmtno` blank, `d_date` 2019-03-12); 900002 two types; 900003 `'Offset funds'`; 900004 `'Offset funds,Onground management'`; 900005 the only Part IV offset (`d_mstmtno` 9001, `p_area` is a single space); 900006 placeholder date 2100-01-01 (900007 also has it but exists only in snapshot 1); 900007 blank `o_area`; 900009 `p_rimpact` differs between its 2 rows.
- Conflict resolved: `tests/test_load.py::test_load_all_builds_the_raw_schema` asserts `load_all(paths) == {four ACCU keys}` and the story says existing tests pass unchanged. So `load_all` keeps returning exactly the four existing keys, but now also loads the offsets tables. A new `load_tables(paths)` returns all six counts and `accu-tracker load` (cli `_load`) prints those. `load_all` must load the offsets tables, because every existing dbt build in the test suite now builds `stg_offsets` from `raw.offsets_rows`.
- The `warehouse` fixture in `tests/conftest.py` has no curated offsets, so it is the "no curated offsets files" case: both raw tables empty and the full `dbt build` passes. conftest.py is not edited.

## Steps

### Step 1: load (batch 1), `src/accu_tracker/load.py` and `tests/test_offsets_staging.py`

1. Add `OFFSETS_ROWS_DDL` (create or replace `raw.offsets_rows`: `objectid bigint, id bigint`, the other 28 expected fields as varchar in `EXPECTED_FIELDS` order, `as_of date`) and `OFFSET_GEOMETRY_DDL` (`offset_id varchar, as_of date, polygon_count integer, repaired_count integer, computed_area_ha double, area_crs varchar, geometry_fingerprint varchar`; check the real parquet dtypes first and match them).
2. `load_offsets_rows(con, paths)` and `load_offset_geometry(con, paths)`: run the DDL, then for each sorted `*.parquet` under `paths.offsets_curated / "rows"` and `/ "geometry"`, read the file's column names with `con.sql("select * from read_parquet(...) limit 0").columns`, compute missing names against `ROWS_COLUMNS` (rows) or `GEOMETRY_COLUMNS` minus `geometry` (geometry), and raise `ValueError(f"{file}: missing columns {missing!r}")` naming each column. Then `insert into ... by name select <explicit columns>, as_of::date as as_of`; never select `geometry`. No files means empty tables. Return `_count`.
3. `load_tables(paths) -> dict[str, int]` holds the existing transaction (begin, rollback on any error, commit) and now also loads the offsets tables, giving six keys: `register_snapshots, boundaries, cea, vegetation_trend, offsets_rows, offset_geometry`. `load_all(paths)` calls `load_tables` and returns only the four original keys. Update the module docstring. `cli._load` calls `load_tables`.
4. Tests in `tests/test_offsets_staging.py` (written first):
   - module fixture `loaded_root`: `build_fixture_root`, curate boundaries (as `tests/test_load.py` `paths` fixture does), `lay_offsets_snapshots`, `curate_offsets` for both as_ofs, then `main(["--data-root", root, "load"])`; assert exit 0 and that stdout contains `offsets_rows: 28` and `offset_geometry: 20`.
   - AC1: `raw.offsets_rows` has 28 rows (14 per as_of), `raw.offset_geometry` 20 rows (10 per as_of), `geometry` is not a column of the latter, `as_of` is DATE in both.
   - AC2: `load_all` on a root with the ACCU fixtures and no curated offsets creates both tables with 0 rows and the same columns (`load_all(paths)` still equals the four-key dict). The existing `warehouse`/`query` fixtures prove `dbt build` passes on that root: assert `raw.offsets_rows` and `staging.stg_offsets` are empty there (the staging assertion is added in step 3).
   - AC3: copy the curated rows parquet, drop column `o_type` with pyarrow, write it into a tampered root, and `pytest.raises(ValueError, match="o_type")` around `load_tables`; also assert the previous `raw` content survives (transaction rollback).

### Step 2: staging models (batch 2), `dbt/**` and `tests/test_offsets_staging.py`

Every new model, singular test and generic test carries the dbt tag `offsets`: `{{ config(tags=['offsets']) }}` in models and singular tests, `config: {tags: [offsets]}` on each generic test in YAML (model tags do not reliably reach tests).

1. `dbt/macros/offsets.sql`: `offset_blank(col)` = `nullif(trim(col), '')`; `offset_type_tokens()` returning the six known tokens (`Land acquisition, Rehabilitation, Onground management, Restoration, Offset funds, Other`); `offset_attribute_columns()` returning the list of cleaned columns that must agree across the polygon rows of an offset (all staged attributes except `residual_impact`, the row ids and `as_of`/`offset_id`).
2. `dbt/models/staging/stg_offset_rows.sql` (polygon-row grain, source `raw.offsets_rows`): trim and blank-to-null; `offset_type` strips the single quotes (`trim(trim(o_type), '''')` then blank-to-null); `stated_area_ha` and `project_area_ha` via `try_cast(... as double)`; `decision_date` via `try_cast(... as date)` nulled when it equals `date '2100-01-01'`; `decision_date_is_placeholder` boolean; readable names exactly as in the story (`offset_id`, `project_ref`, `project_number`, `project_name`, `proponent`, `project_status`, `statutory_process`, `statutory_part`, `offset_type`, `condition_status`, `stated_area_ha`, `security_arrangements`, `governance_arrangements`, `delivery_agent`, `decision_id`, `decision_date`, `decision_number`, `offset_bioregions`, `offset_location`); also `project_area_ha`, `project_location` (p_location), `project_bioregions` (p_bioreg), `assessment_criterion`, `residual_impact` (p_rimpact), `offset_conditions` (p_off_con), `rationale` (o_rationle), `published_status` (p_status), `source_objectid` (objectid), `as_of` (date). Drop the always-blank `p_version`, `o_loc_id` and `id`. `statutory_part` is `Part IV` when `statutory_process` contains `(Part IV)`, `Part V` when it contains `(Part V)`, else null. Type flags come from the trimmed tokens of `string_split(offset_type, ',')`: `is_land_acquisition`, `is_rehabilitation`, `is_onground_management`, `is_restoration`, `is_offset_funds`, `is_other`, each false (never null) when the type is null; `is_fund_only` is true when the token list is exactly `['Offset funds']`.
3. `dbt/models/staging/stg_offsets.sql`: one row per `as_of` and `offset_id`, `group by as_of, offset_id`, each attribute in `offset_attribute_columns()` taken with `any_value`, `polygon_row_count = count(*)`, then a left join to `raw.offset_geometry` on (`as_of`, `offset_id`) adding `polygon_count`, `repaired_count`, `computed_area_ha`, `area_crs`, `geometry_fingerprint`. `residual_impact` is not carried.
4. `dbt/models/staging/sources.yml`: add `offsets_rows` and `offset_geometry` with descriptions (curated by `accu-tracker curate offsets`, geometry column not loaded).
5. `dbt/models/staging/schema.yml`: add `stg_offset_rows` and `stg_offsets`. `stg_offsets` describes every one of its columns. Tests, all tagged `offsets`: `unique` on `cast(as_of as varchar) || ':' || offset_id` (the `stg_cea` precedent), `not_null` on `as_of`, `offset_id`, `project_ref`, `geometry_fingerprint`, `accepted_values [Part IV, Part V]` on `statutory_part`.
6. Tests (written first): the six `tests/test_offsets_staging.py` cases below use a module fixture that extends `loaded_root` with `run_dbt(["build", "--select", "tag:offsets"], paths=paths)` (imports from `accu_tracker.snapshots`).
   - the quotes are gone from `offset_type` (no value contains `'`; 900001 is `Rehabilitation`);
   - 900002 has `is_restoration` and `is_onground_management` true and the other flags false;
   - 900005 `project_area_ha` is null and 900001 `decision_number` is null (single-space values become null);
   - `stated_area_ha` is DOUBLE in `information_schema`, null for 900007 in snapshot 1 and 3.59 for 900001;
   - `decision_date` is DATE (900001 is 2019-03-12); 900006 has null `decision_date` and `decision_date_is_placeholder` true, and 900001 has it false;
   - `is_fund_only` is true for 900003, false for 900004 (which has `is_offset_funds` true and `is_onground_management` true);
   - `statutory_part` is `Part IV` for 900005 and `Part V` for every other offset, in both snapshots;
   - `stg_offsets` has 10 rows per as_of with no repeated (`as_of`, `offset_id`), and `polygon_count` equals `polygon_row_count` for every offset;
   - the warehouse fixture without offsets has an empty `staging.stg_offsets` (completes AC2).

### Step 3: data tests and tag/doc checks (batch 3), `dbt/tests/**` and `tests/test_offsets_staging.py`

1. `dbt/tests/assert_offset_maps_to_one_project.sql`: from `stg_offset_rows`, `group by as_of, offset_id having count(distinct project_ref) > 1 or count(*) filter (where project_ref is null) > 0`. Tagged `offsets`, severity error.
2. `dbt/tests/assert_offset_attributes_agree_across_polygon_rows.sql`: loop over `offset_attribute_columns()` and `union all` one select per column returning (`as_of`, `offset_id`, `column_name`, `distinct_values`) for offsets where the values differ, counting null as a value (`count(distinct col) > 1 or (count(*) filter (where col is null) > 0 and count(col) > 0)`). `residual_impact` is not in the list, so 900009 passes. Tagged `offsets`.
3. `dbt/tests/assert_offset_values_parse.sql`: rows of `raw.offsets_rows` where the trimmed source of `o_area`, `p_area` or `d_date` is non-blank but its cleaned typed value is null (excluding the placeholder date), so a format change fails a test rather than silently becoming null. Tagged `offsets`.
4. `dbt/tests/warn_unknown_offset_type_token.sql`: `config(severity='warn', store_failures=true, tags=['offsets'])`; unnest the trimmed tokens of `stg_offsets.offset_type` and return rows (`as_of`, `offset_id`, `offset_type`, `unknown_token`) whose token is not in `offset_type_tokens()`. Find how the existing `warn_mass_change_on_one_column` stored failure is read (grep `dbt_test__audit` in tests and `dbt/macros/generate_schema_name.sql`) and read the new one the same way.
5. Tests in `tests/test_offsets_staging.py`, each on a tampered copy (`shutil.copytree` of the curated root to `tmp_path`, edit the copied `curated/offsets/rows/<as_of>.parquet` with pyarrow or pandas, `load_all`, then `run_dbt(["build","--select","tag:offsets"])` and catch `DbtError`):
   - fixture passes all offsets tests with no warnings (`snapshots.build`-style `warned_tests` is empty; 900009's differing `p_rimpact` does not fail);
   - one-project: set `p_id` of one polygon row of 900001 to another project; the error names `assert_offset_maps_to_one_project`;
   - attribute disagreement: change `o_con_st` on one polygon row of 900001 only; the error names `assert_offset_attributes_agree_across_polygon_rows` and not `assert_offset_maps_to_one_project`;
   - unknown token: change one `o_type` to `'Land acquisition,Mystery token'`; the build succeeds, `warned_tests()` contains `warn_unknown_offset_type_token`, and the stored failure table contains `Mystery token`;
   - parse guard: set `o_area` to `abc` on 900001; the error names `assert_offset_values_parse`.
6. Tag and doc checks: run `dbt ls --output json --output-keys name,resource_type,tags` with `run_dbt` (parse the stdout lines); assert every node whose name contains `offset` carries the tag `offsets`, no other node does, both models and all four singular tests are present, and `dbt ls --select tag:offsets` lists the same set. Parse `dbt/models/staging/schema.yml` with `yaml.safe_load` and assert the documented `stg_offsets` columns equal the columns of the built `staging.stg_offsets` (each with a non-empty description).

### Close-out

Run in order via `conda run -n accu-tracker`: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. No downloads or installs, no commits, `redistribute_public` untouched, no em dashes in docs or comments. No `docs/research/framework-findings.md` entry is needed unless a geospatial-framework touchpoint occurs (none expected, since this story is DuckDB and dbt only); add one if it does.
