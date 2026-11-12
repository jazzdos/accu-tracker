---
id: st-db11
title: Group parcels into Sentinel-2 load units
type: feature
epic: st-674b
priority: P1
depends_on: []
touches: [docs/research/framework-findings.md, src/accu_tracker/load_units.py, tests/test_load_units.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: the 4,588 parcels of the 191 projects are grouped into load units, so each Sentinel-2 load covers a parcel or a cluster of adjacent parcels rather than a whole project's bounding box. A unit is a single parcel, or parcels of the same project merged when their EPSG:3577 bounding boxes overlap after a small buffer (transitively: A overlaps B and B overlaps C puts all three in one unit). Units never span projects, because statistics are per project.

Add a pure function (new module, e.g. `src/accu_tracker/load_units.py`) that takes parcel geometries with project ids in EPSG:7844 and a buffer in metres, asserts the CRS with `geoframe.crs.expect_epsg`, works in EPSG:3577, and returns load units each carrying its project id, parcel ids, union geometry and EPSG:3577 bounding box. Parcels come from the curated boundaries (`src/accu_tracker/boundaries.py`); check whether the curated file keeps one row per parcel and record the parcel identifier used.

## Acceptance Criteria

- [ ] Two parcels of one project whose bounding boxes overlap after the buffer form one unit (pytest).
- [ ] A third parcel of the same project far from both forms its own unit (pytest).
- [ ] Parcels A, B, C where only A-B and B-C overlap form one unit (pytest).
- [ ] Overlapping parcels of two different projects stay in two units (pytest).
- [ ] Every input parcel appears in exactly one unit (pytest property over a fixture of at least 10 parcels).
- [ ] Input not in EPSG:7844 raises (pytest).
- [ ] Unit bounding boxes are in EPSG:3577 metres (pytest checks against a hand-computed box).

## Implementation Plan

# st-db11 plan: group parcels into Sentinel-2 load units

## Verified facts (worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-db11`)

- `src/accu_tracker/load_units.py` and `tests/test_load_units.py` do not exist yet. Nothing else needs to change. Do not touch `boundaries.py`, `stories/` or `.agents/`.
- **Does the curated file keep one row per parcel? No.** `boundaries.read_boundaries` raises if `project_id` is not unique, and `curate` writes one row per project to `curated/boundaries/<as_of>.parquet`. Geometries are Polygon or MultiPolygon. In the test fixture, 3 of the 5 rows are MultiPolygon, and exploding gives 91 parts. So a parcel is one polygon part of a project row (`GeoDataFrame.explode(index_parts=False)`), the unit the 4,588 parcels of 191 projects refers to.
- **Parcel identifier:** the curated file has none. The module builds a synthetic `parcel_id` of the form `f"{project_id}:{part_index:04d}"`, where `part_index` is the zero-based position of the part within its project's geometry, in source part order (explode order). The id is stable only while the source part order is stable within one boundaries snapshot, and it may change between snapshots. The module docstring and the findings row state this.
- The function takes parcel rows from its caller, so it does not depend on the answer above. A helper `explode_parcels` produces parcel rows from the curated one-row-per-project frame.
- `geoframe.crs.expect_epsg(crs, code)` raises `ValueError("expected EPSG:7844, got ...")` on a mismatch. `require_crs` runs first, so a missing CRS also raises.
- Environment, checked with `conda run -n accu-tracker`: shapely 2.2.0, geopandas 1.2.0, pyproj 3.8.0, numpy 2.4.6, scipy 1.18.1. **`hypothesis` is absent**, so the property test uses seeded `numpy.random.default_rng`. Install nothing.
- Python is 3.12, ruff line length is 100 and mypy is strict. Tests live in `tests/` with `tests/__init__.py`, and pytest uses `pythonpath = ["src"]`.

## Design decisions

- **API in `src/accu_tracker/load_units.py`:**
  - `STORAGE_EPSG`, `AREA_EPSG`: reuse `boundaries.STORAGE_EPSG` and `boundaries.AREA_EPSG` by import.
  - `@dataclass(frozen=True) class LoadUnit`:
    - `project_id: str`
    - `parcel_ids: tuple[str, ...]`, sorted
    - `geometry: BaseGeometry`, the union of the unit's parcels in EPSG:3577
    - `bbox: tuple[float, float, float, float]`, as (minx, miny, maxx, maxy) in EPSG:3577 metres
    - `crs_epsg: int = 3577`
    - `units: str = "metre"`
  - `explode_parcels(boundaries: gpd.GeoDataFrame, *, project_col="project_id") -> gpd.GeoDataFrame`:
    - Asserts EPSG:7844.
    - Explodes multipart rows to polygon parts.
    - Returns a frame with columns `project_id`, `parcel_id` and `geometry`. It keeps the CRS and is sorted by `parcel_id`.
    - Raises `ValueError` on a null or empty geometry.
  - `group_load_units(parcels: gpd.GeoDataFrame, buffer_m: float, *, project_col="project_id", parcel_col="parcel_id") -> list[LoadUnit]`.
- **Overlap semantics** (stated exactly in the docstring and tests):
  - Each parcel's EPSG:3577 bounding box is expanded by `buffer_m` on every side.
  - Two parcels of the same project overlap when their expanded boxes share any point, as closed rectangles. Boxes that only touch along an edge or at a corner count as overlapping.
  - Two parcels of different projects never merge.
  - Merging is transitive within a project (connected components).
  - `buffer_m` must be finite and >= 0, otherwise `ValueError`.
- **`bbox` is the bounds of the unbuffered union geometry.** The buffer is used only for grouping. This is documented, and the test asserts it. The buffer does not enter the unit box; it is not part of the geometry's extent. If a later story wants a padded load box, it can pad `bbox` itself.
- **CRS handling:**
  - `expect_epsg(parcels.crs, 7844)` runs first.
  - `to_crs(epsg=3577)` follows.
  - `expect_epsg(projected.crs, 3577)` then runs after the reprojection.
  - Nothing is inferred from coordinates.
  - The operation CRS (EPSG:3577) and the units (metre) are recorded on every `LoadUnit` and in the docstring. The source CRS (EPSG:7844) is stated in the docstring.
- **Algorithm:**
  1. Validate columns, require unique parcel ids, reject null or empty geometries and reject a non-positive-or-nan buffer.
  2. For each project (groupby, sorted), take `shapely.bounds` of the projected geometries and expand them by the buffer.
  3. Build `shapely.box` rectangles and an `STRtree` over them.
  4. Query with `predicate="intersects"` to get the candidate pairs. This is not a quadratic all-pairs loop.
  5. Merge the pairs with a small union-find, written iteratively with path compression.
  6. Emit each component as a `LoadUnit` with `shapely.union_all` of its parcel geometries and that union's bounds.
- **Determinism:**
  - Parcel ids are sorted within a unit.
  - Units are sorted by `(project_id, first parcel id)`.
  - Results do not depend on the input row order. A test shuffles the input and compares the output.

## Steps (TDD)

1. **Write `tests/test_load_units.py` first (red).** Helpers: `parcels(rows)` builds a GeoDataFrame in EPSG:7844 from rows of `(project_id, parcel_id, minx, miny, maxx, maxy)`. Each row is a rectangle given in EPSG:3577 metres, built with `shapely.box` and reprojected with `gpd.GeoSeries(..., crs=3577).to_crs(epsg=7844)`. Rectangles are placed around a WA location such as x=-1_500_000, y=-3_500_000 in EPSG:3577 metres. Tests:
   - `test_two_overlapping_parcels_of_one_project_form_one_unit`. Two parcels 100 m apart with `buffer_m=60` have expanded boxes that overlap. This proves the AC for one merged unit.
   - `test_far_third_parcel_is_its_own_unit`. Adding a parcel 10 km away gives two units, and the far one has a single parcel id. This proves the AC for the far parcel.
   - `test_chain_a_b_c_is_one_unit`. A-B and B-C overlap but A-C do not, and the result is one unit with all three ids. This proves the transitivity AC.
   - `test_overlapping_parcels_of_two_projects_stay_in_two_units`. Parcels with identical extents in projects P1 and P2 give two units, each with its own project id.
   - `test_buffer_decides_overlap_and_touching_counts`. Two parcels with a 100 m gap and `buffer_m=0` give two units. With `buffer_m=50` the expanded boxes touch exactly (gap 100 = 2 x 50) and give one unit. With `buffer_m=49` they give two units. Pick coordinates and a tolerance that are exact in float. This proves the closed-box semantics.
   - `test_negative_or_nan_buffer_raises` and `test_duplicate_parcel_ids_raise`.
   - `test_every_parcel_in_exactly_one_unit_property`. This is the seeded property test. For seeds 0 to 19, `numpy.random.default_rng(seed)` generates 12 to 40 random rectangles over 3 projects, in a 5 km square in EPSG:3577 with sides of 50 to 800 m, with `buffer_m` drawn from {0, 25, 100}. It asserts that the concatenated unit parcel ids equal the sorted input ids with no duplicates and no omissions, that every unit has a single project id, and that the grouping equals an independent brute-force reference. The reference is a quadratic all-pairs box-overlap connected components, written in the test with plain loops.
   - `test_unit_bbox_is_in_3577_metres`. The parcel is the EPSG:3577 rectangle (-1_500_000, -3_500_000) to (-1_499_000, -3_499_400). It is transformed to EPSG:7844 for input. The assertion is that the unit `bbox` equals the hand-written metre values within 0.01 m, that `bbox` is the unbuffered extent, and that the unit has `crs_epsg == 3577` and `units == "metre"`. The expected values are never computed by the code under test. A second case, a unit of two parcels, checks the union box.
   - `test_union_geometry_is_in_3577_and_covers_parcels`. The geometry area for a unit of two disjoint 1 km squares is within 0.01 of 2_000_000 m2, which proves the union is in metres.
   - `test_input_not_in_7844_raises`. A frame in EPSG:3577, in EPSG:4326 and with no CRS must each raise `ValueError`, and the first must match `"expected EPSG:7844"`.
   - `test_output_is_deterministic_and_independent_of_row_order`. Shuffled input gives identical `(project_id, parcel_ids)` lists, and parcel ids are sorted within a unit.
   - `test_explode_parcels_one_row_per_polygon_part`. A frame with one MultiPolygon row (2 parts) and one Polygon row gives 3 parcels with ids `P1:0000`, `P1:0001` and `P2:0000`. The CRS stays 7844 and a non-7844 frame raises.
   - `test_explode_then_group_on_the_fixture_boundaries`. Build the boundaries zip with `tests.fixture_root.write_boundary_zip(tmp_path / "a.zip")` and read it with `read_boundaries`, then explode and group with a 100 m buffer. Assert that every exploded parcel is in exactly one unit, that no unit spans projects, and that the unit count is between the project count (5) and the parcel count (91). Do not assert exact figures that depend on fixture geometry. Run it with the real fixture only, with no network and no `~/data`.
2. Run `conda run -n accu-tracker pytest -q tests/test_load_units.py` and confirm it fails because the module is missing.
3. **Implement `src/accu_tracker/load_units.py`** as designed, with the module docstring covering: purpose, the one-row-per-project finding, the parcel id scheme and its stability caveat, overlap semantics (closed boxes, touching counts), the CRS pair, units, determinism, and that `bbox` is unbuffered. Use full type hints for mypy strict. Flat factual prose, no em dashes.
4. Run the new tests to green.
5. **Append a row to `docs/research/framework-findings.md`.** Insert it immediately after the `st-b12e` row (the last row of the first table), with the Step column `st-db11`. Content:
   - `geoframe.crs.expect_epsg` fit as is for the input guard and the post-`to_crs` check. A missing CRS and a wrong CRS both raise `ValueError` with a message naming the codes. Severity: note. Classification: not the framework's job.
   - No framework helper or practice covers exploding multipart polygons into parcels with stable ids, or grouping them into raster load units. The practices file covers CRS and bounding boxes only.
   - The `geospatial:crs-guard` skill step 4 matched the code, and the skill text was read by the implementer. Say whether it fired unprompted: it did not, because it was read from the task instruction.
   - The curated file is one row per project, so parcel ids are synthetic.
   - Where: `src/accu_tracker/load_units.py`, `tests/test_load_units.py`.
6. **Write the discovered-work finding for the orchestrator.** The ledger's notes file is not named in this task text. The implementer puts the finding in its final report to the orchestrator and in the findings row and the module docstring, and does not invent a new notes file. The finding is: the curated boundaries are one row per project, so there are no per-parcel rows or identifiers, and the parcel id is synthesised from the part index. If any later story needs a parcel id that survives snapshots, it needs the cadastral parcel id from the source, which the current schema does not carry. The orchestrator can file that as discovered work.
7. Run the gates, one command per line:
   - `conda run -n accu-tracker ruff check src tests notebooks`
   - `conda run -n accu-tracker ruff format --check src tests notebooks`
   - `conda run -n accu-tracker mypy src`
   - `conda run -n accu-tracker pytest -q`
   Apply `ruff format` to the two new files if the check fails. Do not commit: the orchestrator commits. Install nothing and download nothing.

## What the tests prove, against the acceptance criteria

- Two overlapping parcels in one unit, a far third parcel in its own unit, the A-B-C chain, and two-project separation: the four `test_*` cases above.
- Every parcel in exactly one unit: the seeded property test over 12 to 40 parcels per seed, cross-checked against an independent quadratic reference.
- Non-7844 input raises: `test_input_not_in_7844_raises`.
- EPSG:3577 metre bounding boxes: `test_unit_bbox_is_in_3577_metres`, with expected values written by hand and the input produced by a pyproj reprojection from 3577 to 7844.

## Implementation Notes

- 2026-11-01T05:47:19.587Z: Curated boundaries (boundaries.read_boundaries / curate) keep one row per project; project_id is enforced unique and geometry is Polygon or MultiPolygon. There are no per-parcel rows and no source parcel id. A parcel is one polygon part (explode_parcels), with the synthetic id <project_id>:<part_index:04d>, stable only while the source part order is stable within one boundaries snapshot. LoadUnit.bbox is the unbuffered union bounds in EPSG:3577 metres; the buffer is used only for grouping. expect_epsg on a missing CRS raises 'CRS is missing', so that test matches that message. The exact-touch buffer case is tested at 49.5 m and 50.5 m because of reprojection round-trip noise.
