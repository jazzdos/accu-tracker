# WA offsets first snapshot

Profile of the first real WA Offsets Register snapshot for story st-7400 (epic st-64d0, design `docs/plans/2026-11-15-offsets-register-design.md`, section 9 step 2). The snapshot was fetched and loaded on the host `luminosity` and profiled there read-only. This note holds counts and distributions only. No register row, offset identifier, project number, project name, proponent, location text, coordinate or geometry is copied here. The raw snapshot and curated files stay on `luminosity`.

## Summary

- The snapshot has as_of 2026-11-15, 4 pages of up to 500 features, 1813 polygon rows, 557 offsets and 380 projects. No polygon was repaired.
- The raw folder is 8,580,866 bytes (8.18 MiB), about 2.07 times the estimate taken before the fetch. The estimate was about 3.9 MiB (about 4.1 million bytes; the CLI labels binary units MB). It extrapolated per-feature bytes from a 25-row sample and added a per-page envelope.
- The real response matches the fixture in `tests/fixtures/offsets/` in top-level keys, field names, field order, field types and geometry keys. It differs in 2 field aliases, 1 alias trailing space, 6 string lengths, 2 all-null fields and the folder layout. Nothing in the real data breaks the shape the fixture models.
- The dbt build tagged offsets ran 51 nodes: 50 passed, 1 warned and 0 errored. The warning is `warn_unknown_offset_type_token` with 2 rows for one unknown category token. No test failed, so no bug story was filed.
- Computed offset area has a median of 8.91 ha. 70 of 557 offsets (12.6 percent) have fewer than 100 pixels at 10 m. The recommendation is to raise the dbt var `offset_min_pixels` from 20 to 50. The var is not changed by this story.

## Snapshot

| Item | Value |
| --- | --- |
| as_of | 2026-11-15 |
| Snapshot checksum | `da07cfc961efabf6872ff69e58bbf55e8317b942228cfe621cc675761311d05e` |
| Host | `luminosity` |
| Fetch window | 2026-11-15, 23:18:57Z to 23:20:22Z (ingest, curate, load, snapshot-offsets and the dbt build) |
| Pages | 4 files (`page-0001.json` to `page-0004.json`), page size 500 |
| Features per page | 500, 500, 500, 313 (total 1813, equal to the service count) |
| Raw folder size | 8,580,866 bytes (8.58 MB, 8.18 MiB), including `snapshot.json` at 971 bytes |
| Estimate | About 4,137,241 bytes (about 4.1 million bytes, about 3.9 MiB, printed by the CLI as "3.9 MB" because `budget.format_bytes` divides by 1024) |
| Actual over estimate | About 2.07 (2.074 with `snapshot.json`, 2.074 for the page files alone) |

Page files are 1,792,462, 3,028,314, 2,052,458 and 1,706,661 bytes. That is about 3,585, 6,057, 4,105 and 5,453 bytes per feature, a spread of 1.7 times between pages. `estimate_offsets` takes the first 25 features by `objectid`, splits the sample response into the serialised features and a per-page envelope (the part of the response that is not features), and computes the estimate as pages times envelope plus rows times bytes per feature. Rebuilt from the first 25 features of `page-0001.json`, the sample was 61,309 bytes, of which 56,801 were features (about 2,272 bytes per feature) and about 4,508 were envelope. That gives 4 pages times 4,508 plus 1813 rows times 2,272, about 4,137,241 bytes. A flat 61,309 / 25 x 1813 would give 4.45 million bytes, but the estimator does not do that. The per-feature figure of the sample is below the average of every real page, and the data supports no further explanation than that the first 25 rows are smaller than the rest. `budget.format_bytes` divides by 1024 and labels the result KB or MB, so its "3.9 MB" is 3.9 MiB. The service probe of 2026-11-15 scaled 5.1 MB from 50 rows (`docs/research/2026-11-15-wa-offsets-service-probe.md`); the actual figure is higher than that as well.

The downloaded size over the wire was not measured. `ingest.http_fetch` sends no `Accept-Encoding` header, so the download was the uncompressed size.

## Counts

| Item | Count |
| --- | --- |
| Polygon rows (curated rows parquet) | 1813 |
| Offsets (distinct `o_id`; rows in the geometry parquet) | 557 |
| Projects (distinct `p_number`) | 380 |
| Distinct `p_id` | 380 |
| Rows with null `p_number` or null `o_id` | 0 |
| Offsets with an overlap against ACCU project boundaries | 7 offset and project pairs (offsets 2026-11-15 against boundaries 2026-09-17, CEA used) |

Projects are counted on `p_number`. `p_id` agrees: it also has 380 distinct values and maps one to one with `p_number`. The set of offset identifiers in the rows equals the set in the geometry table.

Polygon rows per offset: minimum 1, median 1, maximum 74. 293 offsets have 1 polygon and 264 have more than 1.

Offsets per project: minimum 1, median 1, maximum 14. 280 of the 380 projects have 1 offset.

The offset type field holds 16 distinct values. 4 offsets are fund only (the only type is the offset funds token), and all 4 have polygon rows.

## Response shape against the fixture

Compared structure only, not counts. Real: 1813 features in 4 pages, 30 fields. Fixture: 14 features in 2 pages, 30 fields.

| Category | Result |
| --- | --- |
| Top-level keys | Match. Both have `displayFieldName`, `fieldAliases`, `geometryType`, `spatialReference`, `fields`, `features`, `exceededTransferLimit`, in that order. |
| Field names | Match. The same 30 names. |
| Field order | Match. Attribute key order equals the field list in every feature in both, with 0 exceptions. Every feature has exactly `attributes` and `geometry`. |
| Field types | Match. `objectid` is `esriFieldTypeOID`, `id` is `esriFieldTypeInteger`, and the other 28 are `esriFieldTypeString`. |
| Geometry keys | Match. Every geometry has the single key `rings`. In the real data there is no null geometry, no `curveRings`, `hasZ` or `hasM`, every ring is closed and every vertex has 2 values. |
| `spatialReference` and `geometryType` | Match. `{"wkid": 7844, "latestWkid": 7844}` on every page, and `esriGeometryPolygon`. |
| `displayFieldName` | Match, `p_name` on every real page. The fixture assumption held. |
| Last page `exceededTransferLimit` | Match. Real pages 1 to 3 carry `true` and real page 4 (313 features) omits the key. The fixture assumption held. |
| `objectid` order | Match. Strictly ascending within every page; real values run 1 to 1813 with no duplicates, ascending across pages. |

Differences:

1. Alias of `objectid`: real `objectid`, fixture `OBJECTID`. The fixture assumption was contradicted.
2. Alias of `id`: real `Id`, fixture `ID`. The fixture assumption was contradicted.
3. Alias of `d_mstmtno`: the real alias has a trailing space, the fixture alias has none. The other 27 aliases are identical. `fieldAliases` and the `alias` entries in `fields` agree in both, and both are identical across the 4 real pages.
4. String lengths: the fixture declares 255 on every string field. Real lengths differ on 6 fields: `p_ass_crt` 750, `p_rimpact` 1073741822, `o_rationle` 1073741822, `o_sec_arg` 1260, `o_loc_text` 630 and `o_gov_argmt` 400. The other 22 string fields are 255 in both.
5. Null values: `o_gov_argmt` and `o_del_agent` are JSON null in all 1813 real features. The fixture holds non-blank strings in both. All other real fields are strings in every feature, and `objectid` and `id` are integers in both.
6. Blank convention: a blank text value is a single space in both, with no empty strings and no other whitespace-only values. The fields that carry blanks differ by data. Real fields with single-space values: `p_version` (all rows), `p_location` (all), `p_off_con` (all), `o_loc_id` (all), `d_mstmtno` (1587 of 1813), `p_area` (17), `o_area` (102), `o_sec_arg` (108) and `o_loc_text` (21). Fixture: `p_version` (all), `o_loc_id` (all), `d_mstmtno` (13 of 14) and `p_area` (1). Tests should not assume the register keeps `p_location`, `p_off_con`, `o_area`, `o_sec_arg` or `o_loc_text` non-blank.
7. Folder layout: the fixture holds `count.json`, `page-0001.json` and `page-0002.json`. The real folder holds `page-0001.json` to `page-0004.json` and `snapshot.json`, and no `count.json`. `snapshot.json` is written by `accu-tracker ingest`, not returned by the service.

Of the fixture's four assumptions, `displayFieldName` `p_name` and the last page omitting `exceededTransferLimit` held, and the aliases `OBJECTID` and `ID` did not. Nothing in the real data breaks the shape the fixture models, and no file under `tests/fixtures/` was changed.

## Area

Source `marts.fct_offset_area.computed_area_ha`, one value per offset, 557 offsets, none null or zero. Source CRS EPSG:7844 (GDA2020 geographic), operation CRS EPSG:3577 (GDA94 / Australian Albers), units hectares. Quantiles use linear interpolation (the numpy default, equal to DuckDB `quantile_cont`). The area in the geometry parquet and in `fct_offset_area` agree to a maximum absolute difference of 0.0 ha.

| Statistic | computed_area_ha | Pixels at 10 m |
| --- | --- | --- |
| Minimum | 0.0025 | 0.25 |
| 10th percentile | 0.81 | 80.57 |
| Median | 8.91 | 890.94 |
| 90th percentile | 371.82 | 37,182.10 |
| Maximum | 1,717,012.94 | 171,701,294.19 |

Pixels are `computed_area_ha` times 100, because one 10 m pixel is 0.01 ha.

Offsets with fewer than N pixels (strict less than):

| N | Offsets | Share of 557 |
| --- | --- | --- |
| 10 | 5 | 0.9 percent |
| 20 | 16 | 2.9 percent |
| 50 | 42 | 7.5 percent |
| 100 | 70 | 12.6 percent |

Pixel histogram (offsets per bin, total 557):

| Pixels | Offsets |
| --- | --- |
| Under 10 | 5 |
| 10 to 19 | 11 |
| 20 to 49 | 26 |
| 50 to 99 | 28 |
| 100 to 499 | 129 |
| 500 to 999 | 89 |
| 1000 to 4999 | 140 |
| 5000 or more | 129 |

The 4 fund-only offsets all have polygons. Their areas run from 2,904.76 to 23,849,274.21 pixels, and none is under 100 pixels.

Recommendation for the dbt var `offset_min_pixels`, currently 20: raise it to 50. The distribution has no gap near any candidate. Each bin below 100 pixels holds between 5 and 28 offsets, so the choice is a judgement. At 20 the flag covers 16 offsets (2.9 percent), which is only the very smallest tail. The var is compared with `pixel_count`, the number of 10 m pixels whose centres fall inside the geometry on the EPSG:3577 grid. It is not cloud masked, so it tracks `computed_area_ha` times 100 apart from centre-rule edge effects on small or thin polygons. Clear-pixel scarcity in a given year is measured by `valid_pixels` or `valid_fraction`, which `is_small_site` ignores, so the threshold says nothing about it. At 50 the flag covers 42 offsets (7.5 percent), which marks the 26 offsets of 20 to 49 pixels as small as well. At 100 it would cover 70 offsets (12.6 percent), with a bin of 28 more offsets that are probably measurable. `is_small_site` is a flag on the summary and does not remove an offset, so the cost of a higher value is a note on more rows. 50 is the recommendation. The recommendation rests on polygon area, and the pixel count will differ from it only by edge effects on small or thin polygons, which the offsets NDVI run (story st-0c64) will show.

This story does not change the var. Changing it is follow-up work and touches two places: `dbt/dbt_project.yml` (and the default in `dbt/models/marts/fct_offset_vegetation_summary.sql`, and the description in `dbt/models/marts/schema.yml`) and the constant `SMALL_SITE_MIN_PIXELS` in `src/accu_tracker/offsets_gpkg.py`, which mirrors the var.

## Regional polygons

The design Risks section (`docs/plans/2026-11-15-offsets-register-design.md`) asks whether some polygons are not managed sites, for example a regional polygon for on-ground management. No field in the register marks a polygon as regional, so size is the only signal here. Counts below use `computed_area_ha` per offset. Of the 557 offsets, the total computed area is 2,599,534 ha.

| Computed area above | Offsets | Fund only | Other offsets with the offset funds token | On-ground management token | Land acquisition token | No usable stated area |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 ha | 13 | 3 | 2 | 9 | 5 | 8 |
| 10,000 ha | 7 | 3 | 1 | 4 | 1 | 6 |
| 100,000 ha | 5 | 3 | 1 | 2 | 0 | 5 |

An offset can carry more than one type token, so the token columns do not add to the offset count. Offsets with no usable stated area are those with a blank `o_area` or a stated area of 0 or less. Of the 13 offsets above 1,000 ha, 4 have a ratio of computed to stated area between 0.5 and 2, 1 has a ratio above 2 and up to 5, none has a ratio above 5 or below 0.5, and the other 8 have no usable ratio.

- The group of 36 offsets with computed area more than 5 times the stated area does not overlap the large offsets. Its largest computed area is 778 ha and its median is 138 ha, so the overstatement group is a set of small and mid-sized offsets, not of regional polygons.
- 5 offsets are above 100,000 ha, with polygon counts from 1 to 27 (median 1) and one bioregion value each. They hold 2,475,322 ha, 95.2 percent of the total computed area. 3 are fund only. The largest, 1,717,012.94 ha, is not fund only and carries neither the fund-only nor the offset funds token. The next largest offset that is not fund only is 43,164 ha.
- These look like regional polygons by size, and 4 of the 5 have no stated area to compare against. This is a size-based flag, not a confirmation, and the register fields do not settle it.
- Effect on the st-0c64 NDVI budget: fund-only offsets get no trend (`fund_only`), so 3 of the 5 are not loaded. The other 2 offsets above 100,000 ha hold 1,865,660 ha, 93.8 percent of the 1,989,842 ha of the 553 offsets that are not fund only, which is about 186.6 million pixels at 10 m. The byte estimate for the offsets NDVI run is therefore dominated by these 2 offsets, as one revoked ACCU project dominated the ACCU estimate (`docs/research/framework-findings.md`). st-0c64 should run `s2 estimate` first and decide whether to cap, defer or skip them. This note makes no decision.

## Geometry repair and stated area

Repairs: 0 polygons were repaired. The sum of `repaired_count` over the geometry parquet and over `fct_offset_area` is 0, and no offset is affected. The sum of polygon counts is 1813 in both, equal to the rows parquet.

Stated area is `marts.fct_offset_area.stated_area_ha`, the register field `o_area` parsed to hectares and null when blank. 540 of the 557 offsets have a stated area and 17 have none. Of the 540, 14 state an area of 0 or less, so the area ratio (computed over stated) is defined for 526 offsets. The `area_ratio` column in the mart equals the ratio recomputed from the two area columns.

| Ratio of computed to stated area | Value |
| --- | --- |
| Minimum | 0.12 |
| 10th percentile | 0.99 |
| Median | 1.00 |
| 90th percentile | 2.32 |
| Maximum | 86 |

- 462 offsets have a ratio between 0.5 and 2.
- 36 offsets have a computed area more than 5 times the stated area.
- 1 offset has a computed area less than one fifth (0.2) of the stated area. Its ratio is 0.12, so the stated area is about 8 times the computed area.
- The largest ratio is 86 in the direction computed larger than stated. The second largest is 85, also computed larger. The two smallest ratios are 0.12 and 0.37.
- No offset has a computed area of 0 with a positive stated area.

## dbt tests tagged offsets

`dbt build --select tag:offsets` on dbt 1.12.6 ran 51 nodes with PASS=50, WARN=1, ERROR=0, TOTAL=51.

| Node type | Count | Status |
| --- | --- | --- |
| Models | 8 | all success |
| Snapshots | 1 | success |
| Data tests | 42 | 41 pass, 1 warn |

The 42 data tests:

| Test | Status |
| --- | --- |
| accepted_values_fct_offset_area_area_crs__EPSG_3577 | pass |
| accepted_values_fct_offset_changes_change_type__new__changed__removed | pass |
| accepted_values_fct_offset_vegetation_summary_no_trend_reason__fund_only__no_geometry__not_measured__no_valid_pixels__too_few_years | pass |
| accepted_values_fct_offset_vegetation_summary_trend_class__rising__falling__flat__none | pass |
| accepted_values_stg_offsets_statutory_part__Part_IV__Part_V | pass |
| assert_no_overlapping_offset_validity | pass |
| assert_offset_attributes_agree_across_polygon_rows | pass |
| assert_offset_maps_to_one_project | pass |
| assert_offset_valid_from_matches_as_of | pass |
| assert_offset_values_parse | pass |
| assert_one_current_row_per_offset | pass |
| assert_one_offset_area_row_per_snapshot | pass |
| assert_one_offset_vegetation_summary_row_per_current_offset | pass |
| assert_one_offset_vegetation_trend_row_per_offset_year | pass |
| not_null_dim_offset_is_current | pass |
| not_null_dim_offset_offset_id | pass |
| not_null_dim_offset_offset_sk | pass |
| not_null_dim_offset_valid_from | pass |
| not_null_fct_offset_accu_overlap_area_crs | pass |
| not_null_fct_offset_accu_overlap_is_sliver | pass |
| not_null_fct_offset_accu_overlap_offset_id | pass |
| not_null_fct_offset_accu_overlap_overlap_ha | pass |
| not_null_fct_offset_accu_overlap_project_id | pass |
| not_null_fct_offset_area_as_of | pass |
| not_null_fct_offset_area_offset_id | pass |
| not_null_fct_offset_changes_as_of | pass |
| not_null_fct_offset_changes_offset_id | pass |
| not_null_fct_offset_vegetation_summary_offset_id | pass |
| not_null_fct_offset_vegetation_trend_offset_id | pass |
| not_null_stg_offset_rows_as_of | pass |
| not_null_stg_offset_rows_offset_id | pass |
| not_null_stg_offsets_as_of | pass |
| not_null_stg_offsets_geometry_fingerprint | pass |
| not_null_stg_offsets_offset_id | pass |
| not_null_stg_offsets_project_ref | pass |
| unique_dim_offset_offset_sk | pass |
| unique_fct_offset_accu_overlap_cast_offset_id_as_varchar_project_id | pass |
| unique_fct_offset_changes_offset_id | pass |
| unique_fct_offset_vegetation_summary_offset_id | pass |
| unique_stg_offsets_cast_as_of_as_varchar_offset_id | pass |
| warn_offset_mass_change | pass |
| warn_unknown_offset_type_token | warn (2 failing rows) |

`warn_unknown_offset_type_token` has 2 failing rows, which are 2 distinct offsets. They carry one unknown category token, `Research`, with a count of 2. The list `offset_type_tokens()` does not include it and needs extending. That is follow-up work for the orchestrator and no change is made here. The offset type field has 16 distinct values in all.

No test failed, so no bug story was filed.

## Limits

- No offsets NDVI run exists yet (story st-0c64), so `raw.offset_vegetation_trend` holds 0 rows and the `pixel_count` values that `offset_min_pixels` applies to are not available. The recommendation above rests on polygon area, which `pixel_count` tracks apart from edge effects on small or thin polygons.
- Nothing was exported or uploaded.
- The offsets row in `data/SOURCES.md` is unchanged, with `redistribute_public` false and the licence unsettled (see `docs/research/2026-11-15-wa-offsets-register-licence.md`). `git status` on `luminosity` after the fetch was empty.
- The raw snapshot and the curated files stay on `luminosity` under `/mnt/data/accu-tracker`, not in the repo.
- The load wrote these row counts: `register_snapshots` 37057, `boundaries` 2557, `cea` 47, `vegetation_trend` 1900, `offsets_rows` 1813, `offset_geometry` 557, `offset_accu_overlap` 7 and `offset_vegetation_trend` 0.
