---
id: st-7243
title: "Stage offsets in DuckDB with cleaned types, dates and areas"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-5a39]
touches: [src/accu_tracker/load.py, dbt/**, tests/test_offsets_staging.py]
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
