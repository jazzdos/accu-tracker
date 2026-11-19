# Offsets register fixture

This fixture is invented. It holds no real WA Offsets Register record. It copies only the response shape, field names, aliases and category spellings of the register's ArcGIS service (layer 58 of the SLIP Environment MapServer, `query` with `f=json`). Every name, text value, identifier and coordinate is made up, and every project name starts with `Fixture `.

## Files

- `make_offsets_fixture.py`: the generator. Its output is byte-deterministic (compact JSON, fixed key order, trailing newline, no timestamps, a fixed-seed `random.Random` used only for the snapshot 2 coordinate noise).
- `2026-10-15/` and `2026-11-15/`: one folder per snapshot (as_of date). Each holds `count.json` (`{"count": 14}`), `page-0001.json` (8 features, `exceededTransferLimit` true) and `page-0002.json` (6 features, no `exceededTransferLimit` key). Features are ordered by `objectid`.
- `offset_vegetation_trend.csv`: made-up annual NDVI statistics per offset in the `curated/offset_vegetation_trend.parquet` layout (`project_id` holds the offset ID, `extent` is `offset_site`), with a few failed years; it matches no real imagery and is loaded only by the `offsets_warehouse` fixture and the offsets load tests.

## Scenario

There are 11 offsets in 6 projects, and 14 polygon rows in each snapshot. Part IV applies only to project C. Offset IDs run from 900001. Every attribute repeats on each polygon row of an offset, and project attributes repeat across a project's offsets, except `p_rimpact` for 900009.

| Role | Offset ID |
| --- | --- |
| Three polygon rows | 900001 (project A) |
| Two-type value `'Restoration,Onground management'` | 900002 |
| Fund-only (`'Offset funds'`) with two polygon rows | 900003 (project B) |
| `'Offset funds,Onground management'` | 900004 |
| Quoted two-bioregion value `'Avon Wheatbelt,Mallee'` in `o_bioreg` and `p_bioreg` | 900003, 900004 (project B) |
| Part IV with a non-blank `d_mstmtno` (`9001`), one polygon of 10 vertices | 900005 (project C) |
| Decision date `2100-01-01` | 900006 (project D) |
| Blank `o_area` | 900007 |
| Self-intersecting bow-tie ring, the only invalid geometry | 900008 (project E) |
| Two polygon rows with differing `p_rimpact` text | 900009 |
| Intersects an ACCU project area | 900001, row 1, inside project ID ERF101365 of `tests/fixtures/boundaries_2026-09-17.csv`; no other polygon touches any of its five areas |
| Intersects no ACCU project area | 900010 (project F) |
| Two-quote blank `''` in `o_bioreg`, `p_bioreg` and `p_ass_crt` | 900010, 900011 (project F) |
| Quoted `p_ass_crt` (`'Fixture assessment criterion'`), with an inner comma for project D (`'Fixture criterion, with a comma'`) | projects A to D (900001 to 900007) |
| Unquoted `p_ass_crt` (`Fixture assessment criterion`) | 900008, 900009 (project E) |
| Present only in snapshot 2 | 900011 (project F) |

## Snapshot 2 differences

Snapshot 2 (`2026-11-15`) differs from snapshot 1 (`2026-10-15`) in these ways only, apart from the row identifiers:

1. 900002 `o_con_st` changes from `Current` to `Complete`.
2. 900003 row 1 has one non-closing vertex moved by 0.0005 degrees in longitude. The polygon stays valid.
3. 900011 is new.
4. 900007 is gone.
5. 900005 has the same shape with its ring start vertex rotated and every coordinate perturbed by seeded uniform noise of at most 0.000000000001 degrees (1e-12). The snapshot 1 coordinates have at most 6 decimals, so the 1e-7 snapping grid of the geometry fingerprint is never crossed.

Every `objectid` and `id` differs between snapshots: snapshot 1 uses `objectid` 1 to 14 and `id` 101 to 114, snapshot 2 uses `objectid` 1001 to 1014 and `id` 5001 to 5014. The relative row order within each offset is kept.

## NDVI scenarios

`offset_vegetation_trend.csv` is built so each current offset exercises one branch of the trend rule in `fct_offset_vegetation_summary` (Theil-Sen slope, Mann-Kendall S and two-sided p, alpha 0.10, at least 4 fitted years). Fitted years equal `n_years` in the summary. Offset 900007 is not current. The p values were checked with `scipy.stats.kendalltau`.

| offset | fitted years | slope per year | S | p | trend_class | no_trend_reason | notes |
|---|---|---|---|---|---|---|---|
| 900001 | 6 | 0.018 | 15 | 0.00278 (exact) | rising | null | mean_before 0.305, mean_after 0.365 |
| 900002 | 5 | -0.01875 | -10 | 0.01667 (exact) | falling | null | mean_before 0.52, mean_after 0.464 |
| 900003 | 0 | null | | null | not_tested | fund_only | |
| 900004 | 3 | 0.0050000000000000044 | | null | not_tested | too_few_years | raw pairwise (0.31 - 0.3) / 2 is above 0.005 with float error |
| 900005 | 5 | 0.01 | 8 | 0.08333 (exact) | rising | null | decision year 2017, no mean_before |
| 900006 | 5 | 0.008333333333333333 | 6 | 0.23333 (exact) | no_clear_trend | null | no decision year |
| 900008 | 0 | null | | null | not_tested | no_valid_pixels | |
| 900009 | 0 | null | | null | not_tested | not_measured | |
| 900010 | 1 | null | | null | not_tested | too_few_years | |
| 900011 | 4 | 0.002 | 5 | 0.07095 (normal, one tie) | rising | null | scipy gives 0.07095149; the 2023 and 2024 values tie |

## Value conventions

- A blank value is a single space, `" "`. `p_version` and `o_loc_id` are always blank, and `d_mstmtno` is blank on Part V rows.
- `p_status` is `Published`. `p_p_status` and `o_con_st` are `Current` or `Complete`.
- `p_s_proc` is `EP Act Clearing (Part V)` or `EP Act Environmental Impact Assessment (Part IV)`.
- `o_type` is wrapped in one pair of single quotes with tokens joined by commas and no space, for example `'Restoration,Onground management'`. The tokens are Land acquisition, Rehabilitation, Onground management, Restoration, Offset funds, Other and Research.
- `o_bioreg` and `p_bioreg` are wrapped in one pair of single quotes like `o_type`, `p_ass_crt` is quoted in some projects, and a blank in these three fields can arrive as `''` instead of a single space.
- `o_area` and `p_area` are decimal text such as `3.59`, or blank. `d_date` is `YYYY-MM-DD` text.
- `objectid` and `id` are JSON integers. Every other attribute is a JSON string, including `o_id` (for example `"900001"`).
- Coordinates are EPSG:7844 degrees inside Western Australia. Outer rings are clockwise and closed, and the polygons are about 0.005 to 0.02 degrees across. Each geometry has the single key `rings`.

## Observed and assumed

Observed on the live service by the probe in `docs/research/2026-11-15-wa-offsets-service-probe.md`: the top-level keys and their order, `geometryType` `esriGeometryPolygon`, `spatialReference` `{"wkid": 7844, "latestWkid": 7844}`, the 30 fields with their names, order and types, string length 255, the attribute keys equal to the field list, `objectid` and `id` as integers and everything else as strings, geometry with `rings` only, `exceededTransferLimit` true on page 1 and page 2, and the aliases recorded in `docs/plans/2026-11-15-offsets-register-design.md`.

Assumed, not observed:

- The aliases `OBJECTID` for `objectid` and `ID` for `id`.
- The `displayFieldName` value `p_name`.
- That the last page omits `exceededTransferLimit`. The probe did not reach the last page.
- The error body of the service is not represented.

## Regenerate

```
conda run -n accu-tracker python -I tests/fixtures/offsets/make_offsets_fixture.py
```

`--out <folder>` writes the two snapshot folders elsewhere.
