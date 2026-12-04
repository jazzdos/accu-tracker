# V4: each offset compared with its 500 m surroundings

Date: 2026-12-04. Story: st-4069 (epic st-e01d). Approved by Jarrod on 2026-12-04: page content
"panel line + ring on chart", go-live "by hand once built", approach "A, in the database".

## Purpose

Check V4 of `docs/plans/2026-11-19-offsets-map-review-plan.md`: "the same slope in a ring around
each site, so a run of wet or dry years is not read as change at the site." The ring results
exist on luminosity (`curated/offset_ring_vegetation_trend.parquet`, 552 rings, 2017 to 2026,
from the 2026-11-20 EC2 run) with land fractions (`curated/offset_ring_land_fraction.parquet`).
Decisions already made: ring width 500 m (st-b15f); rings with land fraction under 0.9 are left
out (st-405f); a ring whose yearly median NDVI is below 0 in at least half its fitted years is
left out as water (st-4c92, offset 7192).

A read-only scratch run on 2026-12-04 found site and ring NDVI move together year to year
(median correlation 0.76) and, on the yearly site-minus-ring gap with the site's own trend rule:

| Site class | Offsets | Greener than ring | No clear difference | Browner than ring |
| --- | --- | --- | --- | --- |
| rising | 55 | 34 | 21 | 0 |
| falling | 18 | 0 | 18 | 0 |
| no_clear_trend | 293 | 32 | 247 | 14 |
| not_tested | 150 | not compared | not compared | not compared |

## Approach

Approach A: the comparison is a dbt model, so the export, the page and the notebook read one
result and the monthly run keeps it current. Rejected: a separate Python command writing a file
(a second copy of the trend rule) and a notebook-written file read by the export (the site would
depend on a notebook run).

## Components

1. **Load.** `load_offset_ring_vegetation_trend` and `load_offset_ring_land_fraction` in
   `src/accu_tracker/load.py`, registered in `OFFSETS_LOADERS`, create `raw` tables from DDL and
   insert only when the file exists (the `load_cea` precedent). Ring rows keep `extent =
   'offset_ring'`; the results file names the offset `project_id`. dbt sources are added.
2. **Model `marts.fct_offset_surroundings`** (tag offsets), one row per current offset:
   - Paired years: years where the site row and the ring row both have `status = 'ok'`,
     `observation_count >= min_observations` (3) and a non-null `ndvi_median`, and `year >=
     decision_year` when there is one. Gap = site `ndvi_median` minus ring `ndvi_median`.
   - Gap trend: `mann_kendall_p_values` on the gap series (aliased `ndvi_median`) with
     `offset_trend_min_years` (4) and the exact null seed; Theil-Sen slope as the median of
     pairwise gap slopes.
   - `comparison_class`: `greener` when p < `offset_trend_alpha` (0.10) and slope > 0;
     `browner` when p < alpha and slope < 0; `no_clear_difference` otherwise with at least 4
     paired years; else `not_compared`.
   - `not_compared_reason`: `no_ring` (no ring result), `ring_mostly_water` (land fraction
     under 0.9, or ring yearly median NDVI below 0 in at least half its fitted years),
     `too_few_years` (fewer than 4 paired years). Checked in that order.
   - Columns: `offset_id, comparison_class, not_compared_reason, gap_slope_per_year,
     gap_mk_p_value, compared_years, ring_land_fraction`.
   - dbt vars for 0.9, 0.0 and 0.5, tested equal to `LAND_FRACTION_THRESHOLD`,
     `WATER_NDVI_CUTOFF` and `WATER_YEAR_SHARE` in `s2_trend`.
3. **Export.** The offset features gain `surroundings_class`, `surroundings_reason`,
   `surroundings_slope` and `surroundings_p`; the yearly NDVI file gains `ring_ndvi_median`
   (null where the offset is not compared). Allowlists, manifest and tests updated. Offsets data
   are already published; the ring series is derived from the same DEA data under the same terms.
4. **Page (`site/offsets.js`, `site/offsets.html`).**
   - Detail panel: "Compared with surroundings (500 m ring)": "Greener than its surroundings",
     "Browner than its surroundings", "No clear difference from its surroundings", or "Not
     compared: the ring is mostly water or sea" / "fewer than 4 years with both measured" /
     "no ring was measured".
   - Chart: the ring's yearly NDVI as a second line in a neutral grey with its own markers and a
     legend ("Offset site", "Surroundings, 500 m ring"); the hover shows both values.
   - NDVI table: a "Surroundings NDVI" column.
   - Method section: a paragraph saying the comparison tests whether the gap between the site
     and its ring widened or narrowed, that a site and its surroundings share weather, and that
     the comparison does not show why a change happened; plus the count per class.
5. **Notebook `notebooks/06-v4-surroundings.ipynb`** (builder in `make_notebooks.py`, module
   skeleton): reads `marts.fct_offset_surroundings`, the site summary and the raw ring rows;
   writes `v4-surroundings.csv` (per offset), `v4-crosstab.csv` (site class by comparison class)
   and `v4-year-correlation.csv` to `outputs/`; states source CRS EPSG:7844, operation CRS
   EPSG:3577 and units.
6. **Records.** A framework-findings row; README's ring paragraph updated.

## Error handling

Missing ring files give empty tables, every offset `not_compared` with `no_ring`, and an export
whose comparison fields are present but not compared; the page shows the reason. The monthly run
needs no change: the new loaders and model run with the offsets steps.

## Testing

Test first. A small ring fixture (a few offsets: greener, browner, no clear difference, water by
land fraction, water by NDVI, too few years, no ring) drives the load, model, export, page and
notebook tests. After deployment, the luminosity counts are checked against the table above.

## Go-live

After the full gates pass: ops-log entry first, push main, luminosity `git pull --ff-only`, then
once by hand the offsets load, `dbt build --select tag:offsets`, export and upload. The systemd
unit is not changed.
