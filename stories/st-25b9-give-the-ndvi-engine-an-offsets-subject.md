---
id: st-25b9
title: Give the NDVI engine an offsets subject loader and a separate results file
type: feature
epic: st-64d0
priority: P2
complexity: hard
depends_on: [st-0e4a]
touches: [src/accu_tracker/s2_trend.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, tests/test_offsets_s2.py, README.md, docs/research/framework-findings.md]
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
