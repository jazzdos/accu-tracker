---
id: st-8fe5
title: Accept the field sets the 47 real CEA zips use in read_cea
type: bug
priority: P1
depends_on: []
discovered_from: st-674b
touches: [docs/research/2026-10-30-cea-zip-format.md, docs/research/framework-findings.md, src/accu_tracker/cea.py, tests/test_cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---
## Description

`accu-tracker curate cea` stops on real data. On luminosity on 2026-11-05 it failed with `EOP100636.zip: CEA schema drifted: missing [], extra ['Shape_Area', 'Shape_Leng']`, so `load` and `dbt build` did not run and the Milestone 2 pilot (st-674b) cannot start. `read_cea` in `src/accu_tracker/cea.py` requires the non-geometry field set to be exactly `{PROJ_ID}` and every `PROJ_ID` to equal the zip's project id. That rule was fixed from one zip (st-1900, `docs/research/2026-10-30-cea-zip-format.md`) and does not hold across the 47 stored zips.

### What the 47 zips hold

From a read-only check of every stored zip on luminosity:

- 18 zips hold `PROJ_ID` alone, equal to the project id.
- 27 zips hold `PROJ_ID`, `Shape_Leng` and `Shape_Area`, with `PROJ_ID` equal to the project id: EOP100636, ERF101339, ERF101451, ERF120020, ERF121725, ERF121778, ERF157719, ERF165496, ERF168893, ERF169869, ERF173114, ERF177658, ERF181641, ERF183261, ERF183414, ERF183466, ERF184544, ERF185649, ERF185768, ERF186132, ERF188559, ERF188666, ERF191482, ERF191814, ERF193298, ERF195170, ERF200500.
- EOP101147 (Biodiverse Carbon Conservation) holds `FID` only, value 0, one feature, and no `PROJ_ID`. 0.82 of its 732.40 ha lie outside the project area of 771.49 ha.
- ERF170453 (Jarrega Environmental Planting Project) holds `PROJ_ID` alone with the value `ERF270453`. `ERF270453` is not in the latest register and has no boundary. 0.00 of its 1,147.94 ha lie outside the project area of 2,001.58 ha.

All 47 already pass the CRS content check and have no null or empty geometry. The geometry is why the two id oddities are accepted as belonging to the project their zip is named for.

### Required behaviour

1. `Shape_Leng` and `Shape_Area` are ignored on any zip, each independently of the other, and never reach the output. Their values are not used: every area is computed in EPSG:3577.
2. A named-exception table in `cea.py`, keyed by project id, is the only other permitted difference. It has exactly two entries, each with a comment giving the reason:
   - `EOP101147` may have the field set `{FID}` in place of `{PROJ_ID}`.
   - `ERF170453` may have the `PROJ_ID` value `ERF270453` in place of its own id.
3. Both projects still accept the normal schema, so a corrected republication of either zip passes without a code change.
4. Every other difference still raises `ValueError` naming the zip and the difference: any other extra field, `FID` on any other zip, a missing `PROJ_ID` with no exception, a `PROJ_ID` mismatch on any other zip, `ERF270453` on a zip other than ERF170453, and any third `PROJ_ID` value on ERF170453.
5. `read_cea` returns the same columns for every accepted zip. `project_id` is the zip's project id (ERF170453, never ERF270453), and none of `PROJ_ID`, `FID`, `Shape_Leng` or `Shape_Area` reach `curated/cea.parquet`. The current `gdf.drop(columns=CEA_PROJECT_FIELD)` would leave the tolerated fields in the frame, so the drop has to cover them.

### Out of scope

- CRS checks, geometry repair, ingest, `monthly`, dbt models and `data/SOURCES.md` do not change. `tests/fixtures/` does not change.
- Nothing downloads. Tests build their zips in a temporary directory with the `write_cea_zip` helper, which may gain a way to write other fields.
- The real-data proof is `curate cea` on luminosity during the pilot, after this is merged and pulled. It is not part of this story, and this story does not touch the luminosity clone.
- The projects with CEA area outside their project area (largest ERF168893, 68.11 of 1,860.09 ha) are reported by `marts.cea_outside_project`; this story does not change how they are handled.

## Acceptance Criteria

- [ ] `read_cea` on a zip with `PROJ_ID`, `Shape_Leng` and `Shape_Area` returns the same columns as on a `PROJ_ID`-only zip, with neither Shape field present; the same holds when only one Shape field is present (parametrized test in `tests/test_cea.py`)
- [ ] `read_cea(zip, "EOP101147")` on a zip whose only non-geometry field is `FID` returns `project_id` EOP101147 and no `FID` column
- [ ] `read_cea(zip, "ERF170453")` on a zip whose `PROJ_ID` is `ERF270453` returns `project_id` ERF170453 and no `PROJ_ID` column
- [ ] EOP101147 and ERF170453 zips with the normal `PROJ_ID`-only schema and their own id are accepted
- [ ] `read_cea` raises `ValueError` naming the zip for each of: `FID` only on another project id; `PROJ_ID` `ERF270453` on another project id; ERF170453 with a third `PROJ_ID` value; EOP101147 with `FID` plus any field other than `Shape_Leng` and `Shape_Area`; `PROJ_ID` plus any field other than `Shape_Leng` and `Shape_Area`; `Shape_Leng` and `Shape_Area` with no `PROJ_ID`
- [ ] `test_read_cea_project_id_must_match_zip_stem` and `test_read_cea_extra_field_is_an_error` pass with their bodies unchanged
- [ ] A test pins the exception table keys to exactly EOP101147 and ERF170453
- [ ] A `curate_cea` test over one snapshot with a zip of each accepted shape writes `cea.parquet` with those project ids, and the re-read file has none of `PROJ_ID`, `FID`, `Shape_Leng` or `Shape_Area`
- [ ] `docs/research/2026-10-30-cea-zip-format.md` keeps its text and gains a dated section with the field-set counts across the 47 zips and the two exceptions
- [ ] `docs/research/framework-findings.md` gains one row for this story in the existing table format, and `data/SOURCES.md` and `tests/fixtures/` are unchanged

## Implementation Plan

# Plan for st-8fe5: read_cea accepts the real field sets of the 47 stored CEA zips

All pointers in the story were checked against the st-8fe5 worktree (`/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-8fe5`) and match:

- `src/accu_tracker/cea.py`: `CEA_PROJECT_FIELD = "PROJ_ID"`, and `read_cea` raises "CEA schema drifted: missing [...], extra [...]" unless the non-geometry set is exactly `{PROJ_ID}`. It then requires every stripped `PROJ_ID` to equal the project id, and runs `gdf.drop(columns=CEA_PROJECT_FIELD)`.
- `curate_cea` calls `read_cea` once per project and keeps whatever columns remain.
- `tests/test_cea.py` defines `write_cea_zip` (line 569). It always writes a `PROJ_ID` column and has `proj_ids` and `extra` knobs. `tests/test_dbt_cea.py` imports it, so any change must stay backward compatible.
- Existing tests `test_read_cea_project_id_must_match_zip_stem` (matches "ERF8") and `test_read_cea_extra_field_is_an_error` (matches "NOTE") must pass with unchanged bodies. Both error messages must therefore keep naming the offending value or field.
- `docs/research/2026-10-30-cea-zip-format.md` ends with "Implications for CEA ingest and curate". `docs/research/framework-findings.md` has a 7-column table (Step | Framework says | What happened | Severity | Classification | Proposed change | Where) whose last row is `st-4803` (line 95), followed by "## Real-data run".
- `data/SOURCES.md` and `tests/fixtures/` are untouched.

## Steps

1. TDD, test side first (`tests/test_cea.py`).
   - Extend `write_cea_zip` with a keyword-only `fields: dict[str, Sequence[object]] | None = None`. When given, it is the complete non-geometry column set: no `PROJ_ID` is added and `proj_ids` and `extra` are ignored. Existing callers are unchanged.
   - Add the new tests (listed below). Run them and confirm they fail for the right reason.
2. Implement in `src/accu_tracker/cea.py`.
   - Add the ignored-field set `CEA_IGNORED_FIELDS = frozenset({"Shape_Leng", "Shape_Area"})`.
   - Add a frozen dataclass `CeaException` with `fields: frozenset[str] | None` and `proj_id: str | None`.
   - Add the table `CEA_EXCEPTIONS: dict[str, CeaException]` with exactly two entries, each with a comment giving the reason:
     - `EOP101147` has fields `{FID}` and no `PROJ_ID`. FID is 0 on a single feature, and the geometry lies in the project area (0.82 of 732.40 ha outside 771.49 ha).
     - `ERF170453` has `PROJ_ID` value `ERF270453`, which is not in the register and has no boundary. 0.00 of 1,147.94 ha lies outside the project area.
   - Rewrite the schema and id check in `read_cea`:
     - `core = non-geometry columns - CEA_IGNORED_FIELDS`. Each Shape field is ignored independently of the other.
     - If `core == {PROJ_ID}`: strip the values and require each to be in `{project_id}` plus the exception's `proj_id` when there is one. Use `isin(...).all()`, so a null fails. Otherwise raise `ValueError` naming the zip, the found value set and the project id (the message must still contain the found value, e.g. "ERF8").
     - Elif the exception for `project_id` has `fields` and `core == fields`: accept, with no value check.
     - Else raise `ValueError(f"{zip_path.name}: CEA schema drifted: missing {missing}, extra {extra}")`, where missing and extra are computed against `{PROJ_ID}` (extra must contain e.g. "NOTE" and "FID").
   - Keep this check before the CRS checks, as now.
   - Replace `gdf.drop(columns=CEA_PROJECT_FIELD)` with a drop of every non-geometry column, then `insert(0, "project_id", project_id)`. The returned columns are then identical for every accepted shape.
   - Update the docstrings of `CEA_PROJECT_FIELD` and `read_cea`.
3. Docs.
   - Append the dated section to `docs/research/2026-10-30-cea-zip-format.md` without changing existing text.
   - Add one row for st-8fe5 to `docs/research/framework-findings.md`, after the st-4803 row, in the same 7-column format.
4. Gate, in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Confirm `git status` shows no change under `data/` or `tests/fixtures/`.

## Tests (all in `tests/test_cea.py`) and what each proves

- `test_read_cea_ignores_shape_fields` is parametrized over `(Shape_Leng, Shape_Area)`, `(Shape_Leng,)` and `(Shape_Area,)`, on a `PROJ_ID` zip. Each result has the same columns, in the same order, as a `PROJ_ID`-only zip, no Shape column, and `project_id` equal to the zip id.
- `test_read_cea_eop101147_fid_only` reads a zip with `{FID: [0]}` and checks `project_id` is EOP101147 and there is no `FID` column. A variant adds the Shape fields and is still accepted.
- `test_read_cea_erf170453_alternate_proj_id` reads a zip with `PROJ_ID` = ERF270453 and checks `project_id` is ERF170453 and there is no `PROJ_ID` column. A variant adds the Shape fields.
- `test_read_cea_exception_projects_accept_the_normal_schema` checks that EOP101147 and ERF170453 with `PROJ_ID` = own id are accepted. This is the corrected-republication case.
- `test_read_cea_rejects_other_differences` is parametrized. Each case raises `ValueError` whose message contains the zip file name:
  - FID only on ERF9;
  - `PROJ_ID` ERF270453 on ERF9;
  - ERF170453 with `PROJ_ID` ERF999999;
  - EOP101147 with FID plus NOTE;
  - EOP101147 with FID plus `PROJ_ID`;
  - `PROJ_ID` plus NOTE together with the Shape fields;
  - Shape fields with no `PROJ_ID`.
- `test_cea_exception_table_is_exactly_the_two_named_projects` asserts `set(CEA_EXCEPTIONS) == {"EOP101147", "ERF170453"}`.
- `test_curate_cea_accepts_every_field_set_and_drops_them` writes one snapshot (as_of 2026-11-01) with these zips:
  - ERF9 (`PROJ_ID` only);
  - ERF10 (`PROJ_ID` plus Shape fields);
  - EOP101147 (FID only);
  - ERF170453 (`PROJ_ID` = ERF270453).
  It runs `curate_cea`, then re-reads `curated/cea.parquet`. It asserts the project ids are exactly those four and that none of `PROJ_ID`, `FID`, `Shape_Leng` and `Shape_Area` is a column.
- The unchanged `test_read_cea_project_id_must_match_zip_stem` and `test_read_cea_extra_field_is_an_error` guard rule 4.

## Implementation Notes

- 2026-11-05T10:37:14.015Z: Orchestrator corrected the planner's task prompts before build-flow: removed the claim that ERF270453 is a CER typo and not a real project (evidence shows only that it is not in the latest register and has no boundary); removed the commit instruction so review runs first; replaced a statement that the practices require asserting the schema (geospatial-practices.md has no such rule); set the findings row classification to match the M2 pilot row on the same gap. docs/research/framework-findings.md was removed from touches because in-progress st-2b96 holds it and the file is merge=union; this story still adds a row to it.
- 2026-11-05T11:00:44.028Z: touches-expansion: overlaps st-2b96 (docs/research/framework-findings.md) — coordinate or split
- 2026-11-05T11:00:44.035Z: touches-expansion: overlaps st-5986 (docs/research/framework-findings.md) — coordinate or split
