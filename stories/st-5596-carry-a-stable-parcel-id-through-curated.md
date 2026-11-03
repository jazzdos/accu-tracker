---
id: st-5596
title: Carry a stable parcel id through curated boundaries
type: feature
priority: P2
depends_on: []
discovered_from: st-db11
touches: [data/SOURCES.md, src/accu_tracker/boundaries.py, tests/test_boundaries.py, tests/test_sources_notes.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---

## Description

st-db11 found that the curated boundaries are one row per project with no parcel identifier, so load_units.explode_parcels synthesises <project_id>:<part_index:04d> from polygon part order. That id can change between boundaries snapshots, so it cannot key per-parcel history or caching across months. Check whether the data.gov.au project-area source carries a parcel or lot identifier per part; if it does, keep it through curate (one row per parcel or a parcel id list) and use it in explode_parcels; if it does not, record that in data/SOURCES.md notes and keep the synthetic id. Out of scope for st-db11, whose touches were load_units.py and its tests only.

## Acceptance Criteria

- [ ] A written finding (docstring or docs/research) states whether the source boundaries carry a per-part parcel identifier
- [ ] citing the source field list
- [ ] If the source has one
- [ ] explode_parcels returns it as parcel_id and a pytest shows the id is unchanged when part order differs between two fixture snapshots
- [ ] If the source has none
- [ ] the synthetic id scheme and its caveat are recorded in data/SOURCES.md notes for the boundaries row

## Implementation Plan

## Verified against the worktree (/home/user/accu-tracker/.worktrees/st-5596, base 140abd9)

- `src/accu_tracker/load_units.py` does not exist (st-db11 adds it locally). Cloud run rule: do NOT create or edit load_units.py, cli.py, ingest.py or cea.py; downloading the source zip is not allowed. So only the "source has no parcel id" branch is closable here, and it needs none of those files. No parking needed.
- Schema evidence in the repo, no download needed:
  - `boundaries.FIELDS` lists exactly 15 shapefile fields: PROJ_ID, PROPONENT, PROJ_NAME, METHODOLOG, METHODOL_1, Project_De, Date_Proje, Project_lo, postcode, Permanence, STATUS, AREA_HA, GlobalID, Shape_Leng, Shape_Area. `read_boundaries` raises on any missing or extra column, so the real 2026-09-17 layer ACCU_ProjectAreas has exactly these and no others.
  - None is a parcel, lot or plan identifier. PROJ_ID is checked unique by `read_boundaries` (2,557 features, one per project, 881 Polygon and 1,676 MultiPolygon per docs/plans/2026-10-29-design.md), and GlobalID is a per-feature GUID (one per project row, so not per part). Parts of a MultiPolygon carry no attribute at all.
  - tests/fixtures/boundaries_2026-09-17.csv has the same 15 columns plus `wkt`.
- Conclusion: the source carries no per-part parcel identifier. Per the story, record the finding, keep the synthetic id (`<project_id>:<part_index:04d>`, zero-based part order within the project geometry, as st-db11 plans), and record scheme plus caveat in the data/SOURCES.md notes of the boundaries row. The "source has one" ACs (parcel_id in explode_parcels, reorder test) are not applicable and are left unticked as N/A.
- Editing the Notes cell is safe: `fetchlog.record_fetch` only rewrites a SOURCES.md row when URL, licence, CRS or redistribute_public differ, so monthly ingests will not overwrite the note. No test reads the repo's data/SOURCES.md today.
- Out of scope / unchanged: curate still writes one row per project; no schema change; framework-findings.md needs no row (no framework touchpoint).

## Steps (TDD)

1. Red test in `tests/test_boundaries.py` (`test_source_fields_carry_no_parcel_identifier`): asserts `set(FIELDS) == {the 15 names above}` and that no field name, lowercased, contains "parcel", "lot" or "cadastr", and that `boundaries.PARCEL_ID_FINDING` (a module constant, step 2) names every source field. Fails first (constant missing). Proves the finding is pinned to the schema the loader enforces, so a source change that adds a parcel field breaks this test and forces the finding to be revisited.
2. Red test in `tests/test_boundaries.py` (`test_curate_keeps_one_row_per_project_without_a_parcel_column`): `curate` on the fixture zip gives 5 rows, `project_id` unique, no column containing "parcel". Proves the curated output stays project-grain (this passes already; it documents the premise st-db11 relies on).
3. Red test in a new `tests/test_sources_notes.py` (`test_boundaries_row_records_the_synthetic_parcel_id`): reads the repo's `data/SOURCES.md` with `accu_tracker.sources.read_rows`, finds the row whose source is "ACCU Scheme project areas (data.gov.au)", asserts its notes contain `synthetic parcel id`, `<project_id>:<part_index>` scheme text, and `may change between snapshots`. Resolve the path from `Path(__file__).parents[1] / "data" / "SOURCES.md"`.
4. Green: edit `src/accu_tracker/boundaries.py`. Add a "Parcel identifier finding" section to the module docstring and a `PARCEL_ID_FINDING` string constant (not exported elsewhere) stating: the layer ACCU_ProjectAreas has the 15 fields listed in FIELDS (shapefile truncated names, listed in full), none is a per-part parcel/lot identifier; PROJ_ID is unique (one feature per project) and GlobalID is one GUID per feature, so neither identifies a part; checked from `FIELDS`, the `read_boundaries` schema check and the fixtures, no download, 2026-11-02; therefore downstream code synthesises `<project_id>:<part_index:04d>` (zero-based part order within the project's geometry) and that id is stable only within one boundaries snapshot. Do not change any function behaviour.
5. Green: edit `data/SOURCES.md`, boundaries row Notes cell only: append `; no per-part parcel id in the source (15 fields, none a parcel or lot id; PROJ_ID and GlobalID are per project); downstream parcel_id is synthetic, <project_id>:<part_index:04d> from polygon part order, and may change between snapshots so it cannot key history or caching across months`. Avoid the `|` character (SourceRow turns it into `/`). Leave Fetch date and Checksum untouched.
6. Run the gate in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (conda env accu-tracker; install nothing, no network).
7. Close note for the story: AC 1-2 met (docstring plus SOURCES.md, citing the field list), AC "source has none" met; "source has one" ACs not applicable; no change to load_units.py. Follow-up to mention to Jarrod: if a stable per-part key is wanted later, it needs a different source (for example CEA polygons or cadastre lot/plan ids), not this layer.

## Implementation Notes

- 2026-11-02T15:44:35.129Z: Cloud run rule (Jarrod): do not change src/accu_tracker/load_units.py, cli.py, ingest.py or cea.py while the local session works on st-db11 and st-ea98. On main (140abd9) load_units.py does not exist yet; st-db11 (local, in progress) adds it. If closing this story needs load_units.py or its explode_parcels, park with a question instead of creating or editing it. Downloading the source zip is not allowed; use the schema evidence in the repo (boundaries.FIELDS, read_boundaries schema check, tests/fixtures, data/SOURCES.md, docs/plans/2026-10-29-design.md).

## Questions
