---
id: st-2767
title: Check offsets dropped from offsets.geojson but kept in offset-points
type: task
priority: P2
depends_on: []
touches: [README.md, docs/data-reference.md, src/accu_tracker/export.py, tests/test_export_offset_map.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while drafting docs/data-reference.md on 2026-12-07. The export drops an offset from offsets-<sha8>.geojson when its simplified polygon is empty (src/accu_tracker/export.py near line 542), but offset-points is built from the stored unsimplified polygon, so such an offset would stay in offset-points. The export.py docstring says the two files hold the same offsets in the same order. Unknown whether any real offset is affected.

## Acceptance Criteria

- [ ] A read-only count on luminosity says how many current offsets have an empty simplified polygon
- [ ] If any
- [ ] offsets and offset-points hold the same offsets (or the docstring and docs/data-reference.md state the difference)
- [ ] with a test

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-2767)

- `src/accu_tracker/export.py`: `_offsets_collection` (about line 725) reads OFFSETS_FEATURES_QUERY, sorts by `_offset_order`, simplifies, and passes items to `_web_features`, which drops an item whose geometry is empty after simplify or rounding (logs "offset <id> dropped from offsets: ..."). `_offset_points_collection` (about line 766) separately reads `marts.fct_offset_vegetation_summary` for ids and `trend_class` and builds points from the stored polygon, so an offset dropped from `offsets` would stay in `offset-points`. `_write_offsets` (about line 840) calls both. Both ids sets come from the same vegetation summary table, so the only divergence today is the `_web_features` drop (0 cases in the published export, per AC 1).
- Docs that say or imply the contrary: `export.py` module docstring (lines 64-65, "the same offsets, in the same order"), `docs/data-reference.md` line 402 ("An offset whose simplified polygon is empty after rounding is left out of `offsets` but not of this file."), line 397 (grain "in the same order as `offsets`"), `README.md` lines 325-326.
- Existing test `test_offset_points_match_the_offsets_file` in `tests/test_export_offset_map.py` already asserts same ids and order on the fixture; there is no test where a geometry empties. Fixture helpers: `offsets_paths`, `export_offsets`, `exported_json` (tests/test_export.py); the pattern for editing the curated geometry parquet is at tests/test_export.py about line 1412; a sliver polygon that rounds to empty is used at tests/test_export.py line 646.
- AC 1 is already done (implementation note: 0 affected, 562 features in each file). No further luminosity work.

## Steps

1. Test first (RED), `tests/test_export_offset_map.py`: add `test_offset_emptied_by_rounding_is_missing_from_both_files(offsets_paths, tmp_path, caplog)`. Run a baseline `export_offsets`, pick one offset id from the baseline `offsets` features that is in the stored geometry parquet. Read `offsets_paths.offsets_geometry_parquet(OFFSETS_AS_OF)` with geopandas, replace that offset's geometry with a valid EPSG:7844 sliver (for example `Polygon([(120, -30), (120.0000001, -30), (120.0000001, -29.9999999)])`; keep the CRS) and write it back with `to_parquet`. Run the export again with caplog at WARNING for `accu_tracker.export`. It proves: the offset id is absent from both `offsets` and `offset-points`; the id lists of the two files are equal and in `_offset_order`; both counts equal baseline minus 1; a warning "dropped from offsets" naming the id was logged; every remaining point still has `trend_class` equal to the one in `offsets`. Confirm it fails before the code change (the point is present in `offset-points`).
2. Implement in `src/accu_tracker/export.py`: change `_offset_points_collection` to `(geometry_path: Path, kept: Sequence[tuple[str, str]])`, where `kept` is the (offset_id, trend_class) of the features `_offsets_collection` actually kept, in their order. Remove the `con` read of `marts.fct_offset_vegetation_summary`, the `sorted(classes, key=_offset_order)` loop and the `if offset_id not in stored.index: continue` skip (every kept offset has a stored polygon, since an offset without one never reaches the collection). Leave the point method (point_on_surface, transform, round, cover check, `POINT_METHOD`) unchanged. In `_write_offsets` build `kept = [(f["properties"]["offset_id"], f["properties"]["trend_class"]) for f in collection["features"]]` and pass it; adjust the caller's `con` and `as_of` arguments to match the new signature (drop unused parameters). Update the function docstring to say the offsets and their order are taken from the features `_offsets_collection` kept, so an offset dropped there is dropped here. Re-run the new test (GREEN).
3. Wording (only where it changes): the `export.py` module docstring lines 64-65 to say the points are built from the features kept in `offsets-<sha8>.geojson`, so the two files hold the same offsets in the same order by construction, including when an offset is dropped for an empty polygon; `docs/data-reference.md` line 402: replace the sentence about an offset left out of `offsets` but not of this file with one saying an offset dropped from `offsets` for an empty polygon is also left out of this file; line 397 grain to "one Point per offset in `offsets`" (a curated polygon that survives simplification and rounding), same order; `README.md` lines 325-326 to match ("current offset in `offsets-<sha8>.geojson`"). Do not touch `docs/method.md` unless a grep for the old claim finds one.
4. Framework findings: no framework touchpoint is used by this change (no geoframe, skill or template step beyond `expect_epsg` already in the code), so no new row in `docs/research/framework-findings.md`. The existing 2026-12-07 documentation row already names st-2767; leave it. State this in the commit message.
5. Gates (targeted, not the 24 minute full suite; run in the conda env `accu-tracker`): `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q tests/test_export_offset_map.py`, `pytest -q tests/test_export.py -k offset`. The full `pytest -q` is left to final verification.
6. No published data changes: with 0 offsets dropped today, the next export writes byte-identical files, so no ops-log entry or SOURCES.md change.

## What each test proves
- New test: offsets and offset-points hold the same ids in the same order by construction, even when one offset empties after simplification or rounding (AC 3 and 4).
- Existing `test_offset_points_match_the_offsets_file`, `test_each_offset_point_lies_inside_its_stored_polygon`, `test_export_is_deterministic` and the manifest test: the point method, row counts and determinism are unchanged.

## Implementation Notes

- 2026-12-07T07:40:28.472Z: Read-only count on luminosity, 2026-12-07: the published export (manifest generated_at 2026-12-07T03:41:59+00:00, reports/export) has 562 features in offsets and 562 in offset-points, the same ids in the same order. The 2026-12-06 export log (logs/2026-12-06-v4-sides/04-export.log) has no 'dropped from offsets' line. So 0 current offsets have an empty simplified (or rounded) polygon today. The two files still pick their offsets separately: offsets uses OFFSETS_FEATURES_QUERY at as_of minus the drops in _web_features, and offset-points uses marts.fct_offset_vegetation_summary ids with a stored polygon. The docstring's 'same offsets, same order' therefore holds by coincidence, not by construction.

## Questions
