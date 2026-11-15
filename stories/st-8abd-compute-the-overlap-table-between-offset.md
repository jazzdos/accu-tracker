---
id: st-8abd
title: Compute the overlap table between offsets and ACCU project areas
type: feature
epic: st-64d0
priority: P2
depends_on: [st-7243]
touches: [src/accu_tracker/offsets.py, src/accu_tracker/load.py, dbt/**, tests/test_offsets_overlap.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add one table of offset and ACCU project pairs whose polygons intersect. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 5. It states geometry only. It makes no claim about eligibility or additionality, and no column name, description or message suggests one.

Inputs: the latest `curated/offsets/geometry/<as_of>.parquet` (one dissolved geometry per offset, EPSG:7844), the latest curated ACCU boundaries (`config.Paths.boundaries_parquet`, read as in `cea.latest_boundaries_path` and `s2_trend.load_subset`), and `curated/cea.parquet` when it exists (Carbon Estimation Areas, see `cea.curate_cea`). Assert both CRSs with `geoframe.crs.expect_epsg`, compute in EPSG:3577, and follow `cea.outside_project_ha_3577` for the area pattern.

Compute it in `src/accu_tracker/offsets.py` as part of `accu-tracker curate offsets`, so the monthly offsets steps pick it up with no change. Write `curated/offset_accu_overlap.parquet` (latest state only, rewritten each time) with `offset_id`, `project_id`, `overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea`, `cea_overlap_ha`, `is_sliver`, `offsets_as_of`, `boundaries_as_of` and `area_crs`. `is_sliver` is true below 0.01 ha, which is one 10 m pixel; slivers are kept. `touches_cea` is null when there is no CEA file or the project has no CEA. With no curated boundaries the table is written empty and the command says why.

Load it as `raw.offset_accu_overlap` in `src/accu_tracker/load.py` (created empty when the file is absent) and add `marts.fct_offset_accu_overlap`, tagged `offsets`, which adds the project name and method family and the offset type and statutory part.

The fixture README in `tests/fixtures/offsets/` names the offset that intersects a fixture project area. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; the existing ACCU tests pass unchanged.

## Acceptance Criteria

- [ ] After `accu-tracker curate offsets` on a fixture data root with boundaries curated, `curated/offset_accu_overlap.parquet` has a row for the fixture pair, and its `overlap_ha` matches an independent calculation in the test (intersection in EPSG:3577, area divided by 10,000) to a relative tolerance of 0.000001
- [ ] `share_of_offset` and `share_of_project` equal `overlap_ha` divided by the offset's and the project's EPSG:3577 areas, and both lie above 0 and at most 1
- [ ] The fixture offset that intersects no project area has no row, and a constructed pair that only shares an edge has no row
- [ ] A constructed pair overlapping by less than 0.01 ha is kept with `is_sliver` true; the fixture pair has `is_sliver` false
- [ ] With a constructed CEA file, a pair whose overlap intersects the project's CEA has `touches_cea` true and a positive `cea_overlap_ha`; with no CEA file `touches_cea` is null
- [ ] Every row has `area_crs` `EPSG:3577` and both `as_of` columns filled
- [ ] With no curated boundaries the command exits 0, writes an empty table and prints the reason
- [ ] `accu-tracker load` creates `raw.offset_accu_overlap`, empty when the file is absent; `marts.fct_offset_accu_overlap` builds, is listed by `dbt ls --select tag:offsets`, and its description in `schema.yml` says it states geometry only
