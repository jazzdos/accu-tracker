# 0002 dbt-duckdb owns transforms, history and data tests

## Status

Accepted 2026-10-29 (Jarrod), as part of the stage 1 design approved that day.

## Context

The project loads the Clean Energy Regulator ACCU project register as monthly snapshots into a type-2 (slowly-changing) history, joins the area-based project boundaries, and measures Sentinel-2 vegetation trends inside a subset of project areas (`docs/plans/2026-10-29-design.md`, Goal). The design session chose the data-test tool and the project structure from options.

Options recorded in the design, section "Decisions taken in the design session":

- Data tests: dbt tests, or Great Expectations. Great Expectations was declined because "two test frameworks on one small pipeline is padding, and dbt snapshots are the SCD2 mechanism anyway".
- Structure: template plus a small package with dbt on dbt-duckdb and notebooks for the narrative (chosen), notebooks only, or warehouse first. Notebooks only was declined because it means a hand-rolled SCD2 and no data tests. Warehouse first was declined because it needs cloud credentials before any finding and the raster stage would still run locally.

The design places the work as follows. Ingest and curation are Python: `accu-tracker ingest` fetches and checksums the register and boundaries, and boundary curation reads the shapefile with pyogrio and writes GeoParquet (section 3). The Sentinel-2 stage is Python, in `src/accu_tracker/s2_trend.py` (section 5). dbt on DuckDB reads the snapshots and owns staging, the `snap_project` check-strategy snapshot, the marts and the tests (section 4). The design gives no separate reason for assigning ingest, curation and rasters to Python beyond this placement; not recorded.

Sources: `docs/plans/2026-10-29-design.md` (Decisions taken in the design session, sections 3 to 6), `docs/plans/2026-10-29-stage-1.md` (locked decisions bullet), `docs/research/framework-findings.md` (steps 7 and 8).

## Decision

dbt-duckdb owns transforms, history and data tests. Python owns ingest, curation and rasters. In practice:

- Staging models, the type-2 `snap_project` snapshot, the marts and their tests are dbt. History is the dbt `check` strategy with `updated_at` set to the register `as_of`, replayed once per capture in `as_of` order.
- Data tests are dbt tests: built-in generic tests plus singular tests (one current row per project, no overlapping validity ranges, and others).
- Python fetches, checksums, curates geometry and loads raw tables, and computes Sentinel-2 statistics.

## Consequences

- dbt is run as a subprocess from Python (`run_dbt` in `src/accu_tracker/snapshots.py`), with the DuckDB path passed in `ACCU_TRACKER_DUCKDB`, so DuckDB's single-writer lock never collides (findings log, step 7). `accu-tracker dbt snapshot-all` replays the history from empty.
- The dbt project lives in `dbt/`, outside the Python gate: ruff and mypy skip it, and `dbt build` runs on the fixture in `pytest -q` and in CI (findings log, step 7; design section 6).
- Work that needs geometry libraries stays in Python and reaches dbt as plain columns. For example, DuckDB spatial was not installed, so the CEA-outside-project overlap was computed with shapely at curate time and carried into dbt as `area_outside_project_ha_3577` (findings log, st-2df2).
- Later work followed the split: the offsets history (`snap_offset`, `dim_offset`) and the offsets trend class, which was put in dbt "because dbt owns transforms" (findings log, st-07f6 and st-26c2).
- The history rules for which register changes open a row are a dbt concern; see 0004.
- Reversing this decision needs a new ADR that supersedes this one.
