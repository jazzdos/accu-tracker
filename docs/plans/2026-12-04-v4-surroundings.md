# V4 surroundings comparison Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use kit:build-flow to execute this plan.

**Goal:** Compare each current WA offset's NDVI trend with its 500 m ring of surrounding land in the warehouse, export the result, show it on the offsets page, and add a reproducible V4 notebook.

**Architecture:** The offsets load also loads the ring results and ring land fractions into two new raw tables. A dbt model `marts.fct_offset_surroundings` runs the site's own trend rule (Mann-Kendall macro, Theil-Sen, alpha 0.10, 4 years) on the yearly site-minus-ring gap and classes each offset greener, browner, no_clear_difference or not_compared with a reason; `marts.fct_offset_ring_trend` holds the ring's yearly values. The export, `site/offsets.js` and `notebooks/06-v4-surroundings.ipynb` read those marts.

**Tech Stack:** Python 3.12 (conda env `accu-tracker`), DuckDB, dbt-duckdb, plain JavaScript (site), nbformat, pytest, ruff, mypy.

Design: `docs/plans/2026-12-04-v4-surroundings-design.md` (Task 1 copies it in). Story st-4069.

Conventions for every task:
- Activate the env first: `source "$(conda info --base)/etc/profile.d/conda.sh" && conda activate accu-tracker`.
- Test first (kit:tdd): write the failing test, run it, see the expected failure, then implement.
- Fixed CRS pair: vectors EPSG:7844, areas EPSG:3577; assert with `geoframe.crs.expect_epsg` where geometry is touched (nothing here reprojects).
- Never publish or export a dataset whose `redistribute_public` is not true; the offsets rows in `data/SOURCES.md` already govern the offsets files and nothing here changes them.
- No commits, no push, no luminosity.

---

### Task 1: Load the ring results and land fractions

**Files:**
- Create: `docs/plans/2026-12-04-v4-surroundings-design.md` (copy from `/private/tmp/claude-501/s/652562917321/v4-design.md`, verbatim)
- Modify: `src/accu_tracker/load.py` (DDL near line 65; loaders after `load_offset_vegetation_trend` at about line 281; `OFFSETS_LOADERS` at about line 318)
- Modify: `dbt/models/staging/sources.yml` (beside the `offset_vegetation_trend` source at about line 41)
- Test: `tests/test_offset_vegetation_load.py`, `tests/test_load_split.py`

**Step 1: Write the failing tests.** In `tests/test_offset_vegetation_load.py` add:
- `test_ring_results_load_into_their_own_table`: copy the session data root to `tmp_path` (follow `tests/test_s2_ring_water.py:22-65`), write `paths.offset_ring_vegetation_trend` with two rows (`project_id` "900001", years 2020 and 2021, `extent` "offset_ring", `status` "ok", every other `raw.offset_vegetation_trend` column filled as in the site fixture) and `paths.offset_ring_land_fraction` with `s2_trend.write_ring_land_fractions(paths, frame)` for "900001" (columns `s2_trend.RING_LAND_FRACTION_COLUMNS`). Run `load.load_offsets_tables(paths)` (or the function the existing tests call). Assert `raw.offset_ring_vegetation_trend` has 2 rows with `offset_id` "900001", `raw.offset_ring_land_fraction` has 1 row with `land_fraction` as written, and `raw.offset_vegetation_trend` still has 0 rows with `extent = 'offset_ring'` (the existing test at about lines 100-114 keeps passing).
- `test_missing_ring_files_give_empty_tables`: without the two files, both tables exist with 0 rows.
- `test_ring_results_missing_a_column_are_refused`: a ring file without `ndvi_median` raises `ValueError` naming the file and the column.
In `tests/test_load_split.py` add the two table names to the offsets table list (about line 19).

**Step 2: Run them.** `pytest -q tests/test_offset_vegetation_load.py tests/test_load_split.py` — expected: the new tests FAIL (no such table).

**Step 3: Implement.** In `src/accu_tracker/load.py`:
```python
OFFSET_RING_VEGETATION_TREND_DDL = OFFSET_VEGETATION_TREND_DDL.replace(
    "raw.offset_vegetation_trend", "raw.offset_ring_vegetation_trend"
)
OFFSET_RING_LAND_FRACTION_DDL = """
create or replace table raw.offset_ring_land_fraction (
    offset_id varchar,
    ring_area_ha double,
    land_area_ha double,
    land_fraction double,
    site_land_fraction double,
    boundary_as_of date,
    source_crs varchar,
    operation_crs varchar,
    area_unit varchar
)
"""
```
Check the column names and order against `s2_trend.RING_LAND_FRACTION_COLUMNS` and the DDL style of the file (`create or replace` vs `create table if not exists`) and match them exactly. Refactor the body of `load_offset_vegetation_trend` into a private helper `_load_offset_trend_file(con, table, file)` (column check, `project_id as offset_id`, insert by name) and call it from `load_offset_vegetation_trend` and a new `load_offset_ring_vegetation_trend(con, paths)` (`paths.offset_ring_vegetation_trend`). Add `load_offset_ring_land_fraction(con, paths)`: run the DDL; when `paths.offset_ring_land_fraction.is_file()`, insert by name casting `offset_id` to varchar and `boundary_as_of` to date. Both return `_count(...)`. Append `("offset_ring_vegetation_trend", load_offset_ring_vegetation_trend)` and `("offset_ring_land_fraction", load_offset_ring_land_fraction)` to `OFFSETS_LOADERS`. Add both tables to the `raw` source in `dbt/models/staging/sources.yml` with a one-line description each, following the `offset_vegetation_trend` entry.

**Step 4: Run.** `pytest -q tests/test_offset_vegetation_load.py tests/test_load_split.py` — expected PASS. Then `mypy src` and `ruff check src tests` — clean.

---

### Task 2: dbt models for the ring series and the surroundings comparison

**Files:**
- Create: `dbt/models/marts/fct_offset_ring_trend.sql`, `dbt/models/marts/fct_offset_surroundings.sql`
- Modify: `dbt/models/marts/schema.yml` (offsets models, tagged as at about line 561), `dbt/dbt_project.yml` (vars near line 22)
- Modify: the offsets fixture build used by the `offsets_warehouse` fixture (`tests/conftest.py:72-89` and the helper it calls in `tests/fixture_root.py` or `tests/fixtures/`), adding a ring fixture
- Create: `tests/test_offset_surroundings_mart.py`

**Step 1: Ring fixture.** Add `tests/fixtures/offset_ring_vegetation_trend.csv` and `tests/fixtures/offset_ring_land_fraction.csv` and write them in the `offsets_warehouse` build beside `OFFSET_VEGETATION_CSV` (same writer style; ring rows `extent` "offset_ring"; land fractions through `s2_trend.write_ring_land_fractions`). Read `tests/fixtures/` site rows first and pick current fixture offsets with at least 4 fitted site years for the first three cases. Cases, one offset each, ring NDVI built from that offset's site NDVI per year:
- greener: ring = site minus a gap that rises strictly by 0.02 a year over the fitted years (gap test p < 0.10, slope > 0), land fraction 1.0;
- browner: ring = site plus a gap that rises strictly by 0.02 a year, land 1.0;
- no clear difference: ring = site minus 0.05 with alternating +-0.01 noise, land 1.0;
- water by land fraction: any ring values, land fraction 0.5;
- water by NDVI: ring NDVI -0.3 every year, land 1.0;
- too few years: ring rows for 3 years only, land 1.0;
- no ring: a current offset with site rows and no ring rows or land fraction.
Record the offset id of each case as a constant in the new test file.

**Step 2: Write the failing tests** in `tests/test_offset_surroundings_mart.py` against the `offsets_warehouse` DuckDB:
- columns of `marts.fct_offset_surroundings` are exactly `offset_id, comparison_class, not_compared_reason, gap_slope_per_year, gap_mk_p_value, compared_years, ring_land_fraction`, one row per current offset in `marts.dim_offset`;
- each fixture case has the expected `comparison_class` and `not_compared_reason` (`greener`/null, `browner`/null, `no_clear_difference`/null, `not_compared`/`ring_mostly_water` twice, `not_compared`/`too_few_years`, `not_compared`/`no_ring`); every other current offset is `not_compared`/`no_ring`;
- for the greener case `gap_slope_per_year` equals the Theil-Sen slope of the hand-built gap and `gap_mk_p_value` equals `scipy.stats.kendalltau(years, gap).pvalue` to 1e-9; for not_compared rows both are null;
- `marts.fct_offset_ring_trend` has columns `offset_id, year, ndvi_median, observation_count` and holds only `status = 'ok'` ring rows;
- `test_ring_thresholds_match_python`: load `dbt/dbt_project.yml` with `yaml.safe_load` and assert `offset_ring_land_fraction_min == s2_trend.LAND_FRACTION_THRESHOLD`, `offset_ring_water_ndvi_cutoff == s2_trend.WATER_NDVI_CUTOFF`, `offset_ring_water_year_share == s2_trend.WATER_YEAR_SHARE`.
Run `pytest -q tests/test_offset_surroundings_mart.py` — expected FAIL (no such table).

**Step 3: Vars** in `dbt/dbt_project.yml`, with a comment that they mirror `s2_trend` (st-405f, st-4c92):
```yaml
  offset_ring_land_fraction_min: 0.9
  offset_ring_water_ndvi_cutoff: 0.0
  offset_ring_water_year_share: 0.5
```

**Step 4: `dbt/models/marts/fct_offset_ring_trend.sql`:**
```sql
{{ config(tags=['offsets']) }}

-- The 500 m context ring's yearly NDVI per offset (V4), ok rows only. The ring is the offset
-- polygon buffered by 500 m in EPSG:3577 minus every offset polygon (st-b15f).
select offset_id, year, ndvi_median, observation_count
from {{ source('raw', 'offset_ring_vegetation_trend') }}
where extent = 'offset_ring' and status = 'ok'
```

**Step 5: `dbt/models/marts/fct_offset_surroundings.sql`:**
```sql
{{ config(tags=['offsets']) }}

-- V4: one row per current offset comparing its NDVI trend with its 500 m ring. The gap is site
-- ndvi_median minus ring ndvi_median over the years where both have at least
-- var('min_observations') clear observations, from the decision year on (all years without one),
-- the fitted-year rule of fct_offset_vegetation_summary. The gap is tested with the same
-- Mann-Kendall macro, alpha and minimum years as the site trend: greener when p < alpha and the
-- Theil-Sen gap slope > 0, browner when < 0, no_clear_difference otherwise. not_compared reasons,
-- in order: no_ring (no ring result or land fraction), ring_mostly_water (land fraction under
-- var('offset_ring_land_fraction_min'), or ring yearly median NDVI below
-- var('offset_ring_water_ndvi_cutoff') in at least var('offset_ring_water_year_share') of its ok
-- years; s2_trend.water_dominated_rings uses the same rule), too_few_years.
{% set min_obs = var('min_observations', 3) %}
{% set alpha = var('offset_trend_alpha', 0.10) %}
{% set min_years = var('offset_trend_min_years', 4) %}
{% set land_min = var('offset_ring_land_fraction_min', 0.9) %}
{% set water_cutoff = var('offset_ring_water_ndvi_cutoff', 0.0) %}
{% set water_share = var('offset_ring_water_year_share', 0.5) %}

with current_offsets as (

    select offset_id, year(decision_date) as decision_year
    from {{ ref('dim_offset') }}
    where is_current

),

site as (

    select offset_id, year, ndvi_median
    from {{ ref('fct_offset_vegetation_trend') }}
    where observation_count >= {{ min_obs }}
      and ndvi_median is not null

),

ring as (

    select offset_id, year, ndvi_median, observation_count
    from {{ ref('fct_offset_ring_trend') }}
    where ndvi_median is not null

),

ring_water as (

    select
        offset_id,
        count(*) as ring_years,
        count(*) filter (where ndvi_median < {{ water_cutoff }}) as low_years
    from ring
    group by 1

),

land as (

    select offset_id, land_fraction
    from {{ source('raw', 'offset_ring_land_fraction') }}

),

paired as (

    select s.offset_id, s.year, s.ndvi_median - r.ndvi_median as ndvi_median
    from site s
    join ring r on r.offset_id = s.offset_id and r.year = s.year
    join current_offsets c on c.offset_id = s.offset_id
    where r.observation_count >= {{ min_obs }}
      and (c.decision_year is null or s.year >= c.decision_year)

),

gap_pairs as (

    select a.offset_id, (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from paired a
    join paired b on a.offset_id = b.offset_id and b.year > a.year

),

gap_slopes as (

    select offset_id, median(slope) as gap_slope_per_year
    from gap_pairs
    group by 1

),

gap_years as (

    select offset_id, count(*) as compared_years
    from paired
    group by 1

),

gap_p as (

    {{ mann_kendall_p_values('paired', 'offset_id', ref('offset_mann_kendall_null'), min_years) }}

),

joined as (

    select
        c.offset_id,
        l.land_fraction as ring_land_fraction,
        coalesce(w.ring_years, 0) as ring_years,
        coalesce(w.low_years, 0) as low_years,
        coalesce(y.compared_years, 0) as compared_years,
        g.gap_slope_per_year,
        p.mk_p_value as gap_mk_p_value
    from current_offsets c
    left join land l using (offset_id)
    left join ring_water w using (offset_id)
    left join gap_years y using (offset_id)
    left join gap_slopes g using (offset_id)
    left join gap_p p using (offset_id)

),

reasoned as (

    select
        *,
        case
            when ring_years = 0 or ring_land_fraction is null then 'no_ring'
            when ring_land_fraction < {{ land_min }}
                or low_years >= {{ water_share }} * ring_years then 'ring_mostly_water'
            when compared_years < {{ min_years }} or gap_mk_p_value is null then 'too_few_years'
        end as not_compared_reason
    from joined

)

select
    offset_id,
    case
        when not_compared_reason is not null then 'not_compared'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year > 0 then 'greener'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year < 0 then 'browner'
        else 'no_clear_difference'
    end as comparison_class,
    not_compared_reason,
    case when not_compared_reason is null then gap_slope_per_year end as gap_slope_per_year,
    case when not_compared_reason is null then gap_mk_p_value end as gap_mk_p_value,
    compared_years,
    ring_land_fraction
from reasoned
```
Check the macro's argument list in `dbt/macros/mann_kendall.sql:20` and how `fct_offset_vegetation_summary.sql` calls it, and match.

**Step 6: Schema.** In `dbt/models/marts/schema.yml` add both models with column descriptions and tests tagged offsets like the neighbouring offsets models: `offset_id` unique and not_null on `fct_offset_surroundings`; `accepted_values` for `comparison_class` (`greener`, `browner`, `no_clear_difference`, `not_compared`) and `not_compared_reason` (`no_ring`, `ring_mostly_water`, `too_few_years`); unique combination of `offset_id, year` on `fct_offset_ring_trend` if the project already uses such a test (else not_null on both).

**Step 7: Run.** `pytest -q tests/test_offset_surroundings_mart.py tests/test_offsets_vegetation_mart.py tests/test_offset_vegetation_load.py` — expected PASS; then the dbt tests the suite runs on the fixture (find them with `grep -rn "dbt" tests/conftest.py`) pass.

---

### Task 3: Export the comparison and the ring series

**Files:**
- Modify: `src/accu_tracker/export.py` (`OFFSET_FEATURE_FIELDS` about line 202, `OFFSET_TREND_FIELDS` line 216, `OFFSETS_MARTS` about line 242, `OFFSETS_FEATURES_QUERY` and `OFFSET_TREND_QUERY` about lines 270-280)
- Test: `tests/test_export.py` (about lines 1020-1060, 1153-1159, 1227-1281), `tests/test_offsets_site.py` (constants at about 226, 273, 321 and the stub export at about 134-420), `tests/test_export_offset_map.py`

**Step 1: Failing tests.** In `tests/test_export.py`: the offsets features carry `surroundings_class`, `surroundings_reason`, `surroundings_slope`, `surroundings_p` with the mart's values for the Task 2 fixture cases (greener case: class "greener", reason null; water case: "not_compared", "ring_mostly_water", slope and p null); the offset-trend rows carry `ring_ndvi_median` equal to the ring's yearly NDVI for a compared offset and null for every year of a not_compared offset; no withheld field appears. Update the pinned field tuples. Run `pytest -q tests/test_export.py tests/test_export_offset_map.py` — FAIL.

**Step 2: Implement.**
```python
OFFSET_FEATURE_FIELDS = (
    ...existing fields...,
    "surroundings_class",
    "surroundings_reason",
    "surroundings_slope",
    "surroundings_p",
)
OFFSET_TREND_FIELDS = (
    "offset_id", "year", "ndvi_median", "valid_fraction", "observation_count", "ring_ndvi_median"
)
OFFSETS_MARTS = (..., "fct_offset_surroundings", "fct_offset_ring_trend")
OFFSETS_FEATURES_QUERY = (
    "select s.offset_id, s.offset_type, s.statutory_part, s.offset_bioregions, "
    "a.stated_area_ha, a.computed_area_ha, s.decision_year, s.trend_class, "
    "s.slope_per_year, s.mk_p_value, s.fitted_years, s.is_small_site, "
    "v.comparison_class as surroundings_class, v.not_compared_reason as surroundings_reason, "
    "v.gap_slope_per_year as surroundings_slope, v.gap_mk_p_value as surroundings_p "
    "from marts.fct_offset_vegetation_summary s "
    "left join marts.fct_offset_area a on a.offset_id = s.offset_id and a.as_of = ? "
    "left join marts.fct_offset_surroundings v on v.offset_id = s.offset_id"
)
OFFSET_TREND_QUERY = (
    "select t.offset_id, t.year, t.ndvi_median, t.valid_fraction, t.observation_count, "
    "case when v.comparison_class <> 'not_compared' then r.ndvi_median end as ring_ndvi_median "
    "from marts.fct_offset_vegetation_trend t "
    "left join marts.fct_offset_surroundings v on v.offset_id = t.offset_id "
    "left join marts.fct_offset_ring_trend r on r.offset_id = t.offset_id and r.year = t.year "
    "order by t.offset_id, t.year"
)
```
Keep the existing field order and append the new ones. Check `OFFSETS_MARTS` is used to require the marts before export and that the manifest records the new columns.

**Step 3: Run.** `pytest -q tests/test_export.py tests/test_export_offset_map.py tests/test_offsets_site.py` — PASS (update the stub export in `tests/test_offsets_site.py` so it carries the new fields).

---

### Task 4: Offsets page: detail line, NDVI table column

**Files:**
- Modify: `site/offsets.js` (`renderDetail` about lines 1400-1431, `NDVI_COLUMNS` about line 868, labels near `TREND_LABELS` line 40)
- Test: `tests/test_offsets_site.py`

**Step 1: Failing tests** (follow the node-driven tests already in `tests/test_offsets_site.py`): the detail panel of a greener offset has the row "Compared with surroundings (500 m ring)" with "Greener than its surroundings"; browner gives "Browner than its surroundings"; no_clear_difference gives "No clear difference from its surroundings"; not_compared gives "Not compared: the ring is mostly water or sea", "Not compared: fewer than 4 years with both measured" or "Not compared: no ring was measured"; a missing field gives "Not compared: no ring was measured". The NDVI table has a "Surroundings NDVI" column formatted with two decimals and an empty cell when `ring_ndvi_median` is null. Run — FAIL.

**Step 2: Implement.**
```javascript
  const SURROUNDINGS_LABELS = Object.freeze({
    greener: "Greener than its surroundings",
    browner: "Browner than its surroundings",
    no_clear_difference: "No clear difference from its surroundings",
  });
  const SURROUNDINGS_REASONS = Object.freeze({
    ring_mostly_water: "Not compared: the ring is mostly water or sea",
    too_few_years: "Not compared: fewer than 4 years with both measured",
    no_ring: "Not compared: no ring was measured",
  });
  function surroundingsText(row) {
    const label = SURROUNDINGS_LABELS[row.surroundings_class];
    if (label) {
      return label;
    }
    return SURROUNDINGS_REASONS[row.surroundings_reason] || SURROUNDINGS_REASONS.no_ring;
  }
```
Add `["Compared with surroundings (500 m ring)", surroundingsText(row)]` after the "Mann-Kendall p-value" pair, and `{ key: "ring_ndvi_median", label: "Surroundings NDVI", format: (value) => fixed(value, 2) }` after the NDVI median column (check `fixed` returns "" for null; if not, guard it). Export the new helpers on the test hook object the file already exposes (see how `noTrendReason`-style helpers are exported at the end of the file).

**Step 3: Run.** `pytest -q tests/test_offsets_site.py` — PASS.

---

### Task 5: Offsets page: ring line on the chart, method paragraph and counts

**Files:**
- Modify: `site/offsets.js` (`chartModel` about line 963, `chartCaption` 1020, `renderChart` 1184), `site/offsets.html` (method section about lines 66-70), `site/README.md` if it lists page elements
- Test: `tests/test_offsets_site.py`

Read the dataviz rules first (the `dataviz` skill): two series need a legend and direct labels, thin 2px lines, markers of at least 8px, a recessive grid; text in text colours, never the series colour; one y-axis.

**Step 1: Failing tests.** `chartModel` returns `ringPoints` (year, ndvi) for years with a numeric `ring_ndvi_median`, empty when the offset is not compared; the rendered SVG for a greener fixture offset has a second polyline/path with class `ring-line` and hollow markers with class `ring-point`, a legend naming "Offset site" and "Surroundings (500 m ring)", and both lines share the existing y scale (the scale's domain includes the ring values); a not_compared offset draws no ring line and no ring legend entry. The method section has an element `id="surroundings-method"` with text that includes "500 m ring", "gap", "weather" and "does not show why", and an element `id="surroundings-counts"` that the script fills with the count of offsets per comparison class from the features file ("Greener than surroundings: N offsets" and so on, then "Not compared: N"). Run — FAIL.

**Step 2: Implement.** Extend `chartModel` with `ringPoints`; widen the y domain over site and ring values; draw the ring as a 2px line in a neutral grey (`#7a7a7a`, check contrast against the chart surface with the dataviz validator script) with hollow 8px markers, drawn under the site series; add the two-entry legend; add the ring value to the hover/tooltip text if the chart has one. In `site/offsets.html` add, inside the method section after the sensitivity paragraph:
```html
        <h3>Compared with surroundings</h3>
        <p id="surroundings-method">Each offset is compared with a 500 m ring of land around it, the offset buffered by 500 m with every offset polygon taken out. A site and its surroundings share the same weather, so a run of wet or dry years moves both. The comparison tests whether the yearly gap between the site's NDVI and the ring's NDVI widened or narrowed, with the same trend test and years as the site's own trend. It does not show why a change happened. Offsets whose ring is mostly water or sea are not compared.</p>
        <ul id="surroundings-counts"></ul>
```
Add both ids to `OFFSET_PAGE_IDS` in `tests/test_offsets_site.py` if the page-element test requires it. Fill `#surroundings-counts` from the features in the same place the trend counts are computed (`trendCounts` about line 501).

**Step 3: Run.** `pytest -q tests/test_offsets_site.py` — PASS.

---

### Task 6: V4 notebook

**Files:**
- Modify: `notebooks/make_notebooks.py` (new `V4_*` cell constants after the V1 block; builder `v4_surroundings()` beside `v1_register_check()` at about line 1042; `write_all()` tuple at about line 1064)
- Create (generated): `notebooks/06-v4-surroundings.ipynb`
- Modify: `tests/test_notebooks.py` (file lists at about lines 20-28 and 43-48)
- Create: `tests/test_notebook_v4_surroundings.py`

**Step 1: Failing tests.** In `tests/test_notebook_v4_surroundings.py`, run the notebook's code cells against the `offsets_warehouse` fixture with the pattern of `tests/test_notebook_v1_check.py:28-49` (set `DATA_ENV`, delete `DUCKDB_ENV`, set `ACCU_TRACKER_OUTPUTS` to `tmp_path`). Assert it writes `v4-surroundings.csv` (columns `offset_id, site_class, comparison_class, not_compared_reason, gap_slope_per_year, gap_mk_p_value, compared_years, ring_land_fraction`, one row per current offset, values equal to the marts), `v4-crosstab.csv` (rows site trend class, columns comparison class, counts summing to the current offsets) and `v4-year-correlation.csv` (per compared offset, the Pearson correlation of site and ring yearly NDVI over the paired years, plus nothing for offsets with fewer than 4 paired years); the markdown names `geospatial:accuracy-and-area` is NOT required, but it names "EPSG:7844", "EPSG:3577", "500 m", "Mann-Kendall" and "Theil-Sen". Add `06-v4-surroundings.ipynb` to both lists in `tests/test_notebooks.py`. Run — FAIL.

**Step 2: Implement** the cells following the V1/V5 skeleton exactly: `V4_INTRO` ("# WA offsets: comparison with surroundings (V4)" then "## Introduction": what V4 checks and why, the 500 m ring, the decisions st-b15f, st-405f and st-4c92), `V4_OVERVIEW` ("## Overview of the task"), `V4_SETUP_MD` ("## Setup and data download": the ring run of 2026-11-20 on EC2 is not repeated here; the notebook reads the warehouse built by `accu-tracker load` and `dbt build`; CRS record paragraph: source EPSG:7844, operation EPSG:3577, NDVI unitless, slopes NDVI per year; outputs stay local), `V4_SETUP` (imports, `paths = Paths.from_env()`, outputs folder as in V5 lines 299-303, read-only DuckDB connection), a "## Procedure" cell and code cells that read `marts.fct_offset_surroundings`, `marts.fct_offset_vegetation_summary` (`trend_class` as `site_class`), `marts.fct_offset_vegetation_trend` and `marts.fct_offset_ring_trend`, write the three CSVs and print the cross table, and `V4_SOURCES` ("## Sources": WA Offsets Register CC BY-NC 4.0; DEA Sentinel-2 ARD under Creative Commons Attribution 4.0 (CC BY 4.0); ABS ASGS 2021 States and Territories CC BY 4.0 for the land fraction; Meroni et al. 2017, doi:10.1016/j.jag.2017.02.016, cited only). Register `("06-v4-surroundings.ipynb", v4_surroundings)` in `write_all()`. Generate: `python notebooks/make_notebooks.py`.

**Step 3: Run.** `pytest -q tests/test_notebook_v4_surroundings.py tests/test_notebooks.py` — PASS.

---

### Task 7: Records

**Files:**
- Modify: `docs/research/framework-findings.md` (table header at line 5: `| Step | Framework says | What happened | Severity | Classification | Proposed change | Where |`)
- Modify: `README.md` (the ring paragraph at about lines 169-190 that says nothing about the ring is loaded, built, exported or shown until the owner decides)

**Step 1.** Add one row with Step `st-4069`: the geospatial-framework module skeleton was followed for `06-v4-surroundings.ipynb`, the Mann-Kendall macro was reused on a difference series, and the ring thresholds live in both Python (`s2_trend`) and dbt vars with a test tying them; proposed change: none for the framework, or a note that a difference-series trend test is a reusable pattern. Match the column count of the other rows exactly.

**Step 2.** Rewrite the README ring paragraph: the ring results and land fractions are loaded by the offsets load, `marts.fct_offset_surroundings` and `marts.fct_offset_ring_trend` are built with tag offsets, the export carries the comparison and the ring series, the page shows them, and the ring results are not refreshed by the monthly run (they come from the one-off 2026-11-20 run).

**Step 3: Gates.** Run in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. All pass.
