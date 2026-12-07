# accu-tracker method

This is the current method of the accu-tracker project. The dated designs in `docs/plans/` are
kept as history; where they differ from this page, this page follows the code and the dbt project.

## Key details

| Item | Value |
| --- | --- |
| Registers tracked | CER ACCU Scheme project register (national, monthly CSV); WA Offsets Register, layer Offsets (DWER-078) |
| Imagery | DEA Sentinel-2 ARD, collections `ga_s2am_ard_3`, `ga_s2bm_ard_3` and `ga_s2cm_ard_3`, bands `nbart_red` and `nbart_nir_1` |
| Grid | EPSG:3577 at 10 m |
| Season window | 1 August to 31 October each year |
| Years measured | 2017 to 2026 |
| Storage CRS | EPSG:7844 |
| Trend rule | Theil-Sen slope; rising or falling when the two-sided Mann-Kendall p is below 0.10 on at least 4 fitted years |
| Register refresh | Monthly, 2nd of each month at 04:30 UTC, on the host luminosity |
| NDVI refresh | Manual runs only, not part of the monthly run |

Source: `src/accu_tracker/s2_trend.py`, `src/accu_tracker/budget.py`, `dbt/dbt_project.yml`,
`system/README.md`.

## Purpose and scope

The tracker records:

1. Changes in the Clean Energy Regulator (CER) ACCU Scheme project register, as a type-2
   history: a change in a tracked attribute closes the project's current row and opens a new one.
2. Project areas: the area-based project polygons from data.gov.au, measured in EPSG:3577
   (equal-area), and the Carbon Estimation Areas (CEAs) of the WA plantings subset.
3. Sentinel-2 NDVI trends inside the WA planting and plantation project areas.
4. The WA Offsets Register as a second tracked register: monthly snapshots, a type-2 history per
   offset, NDVI trends on offset sites, and overlaps between offsets and ACCU project areas.
5. The V4 comparison of each offset's NDVI with its 500 m surroundings, and for offsets that
   differ from their surroundings, which side moved.

### What the results do not claim

The tracker describes direction, not cause. The repo states its limits in these words:

- ACCU page: "The changes and trends describe the published data; they make no claim about
  whether any project's credits are justified."
- Offsets page: "The trends and overlaps describe the published data; they make no claim about
  whether any offset meets its conditions or whether any project's credits are justified."
- NDVI: "It does not show species, vegetation condition or the cause of a change, and a trend
  flags a change in greenness, not why it happened."
- The overlap table "states geometry only" and makes no claim about eligibility or additionality.
- The surroundings comparison "does not show why a change happened"; the side clause gives "the
  direction of each side, not the cause".
- No clear trend is not evidence of no change.

Source: `README.md`, `site/index.html`, `site/offsets.html`, `docs/plans/2026-10-29-design.md`,
`docs/plans/2026-11-15-offsets-register-design.md`, `docs/plans/2026-12-05-v4-sides-design.md`.

## Inputs and licences

One row per dataset in `data/SOURCES.md`. `redistribute_public` records whether derived outputs
may be published.

| Dataset | Licence as recorded | CRS | redistribute_public | Use |
| --- | --- | --- | --- | --- |
| CER ACCU Scheme project register | CC BY 4.0 (cer.gov.au copyright policy) | n/a, tabular | true | Register history, issuance |
| CER register, Wayback captures | CC BY 4.0 (cer.gov.au copyright policy) | n/a, tabular | true | One-off history backfill |
| ACCU Scheme project areas (data.gov.au) | CC BY 4.0 (CKAN `cc-by-4.0`) | EPSG:7844 | true | Project polygons and areas |
| CER CEA zip, spike EOP100754 | Not stated for project files; cer.gov.au CC BY 4.0 policy treated as covering them by owner decision of 2026-11-14; CER not asked | EPSG:7844 | true | Format spike only |
| CER CEA zips, WA plantings subset | As above | EPSG:7844 by content (the `.prj` has no EPSG code) | true | CEA polygons, NDVI mask |
| DEA Sentinel-2 ARD (Geoscience Australia) | Creative Commons Attribution 4.0 International | EPSG:3577 grid at 10 m (items in UTM zones) | true | NDVI |
| WA Offsets Register, Offsets (DWER-078) | Stated differently by each publisher; the SLIP layer's "Creative Commons Non-Commercial (Any)" read as CC BY-NC 4.0 by owner decision of 2026-11-18; DWER not asked | EPSG:7844 | true | Offsets history, NDVI, overlaps |
| ABS ASGS 2021 states (generalised) | CC BY 4.0 | EPSG:7844 | true | WA boundary for the map and the ring land fraction |
| WA Mining Tenements (DMIRS-003) | CC BY 4.0 | EPSG:7844 | true | Live context layer on the offsets page, no copy kept |
| DBCA Legislated Lands and Waters (DBCA-011) | CC BY-NC 4.0 | EPSG:7844 | true | Live context layer, no copy kept |
| DEA Land Cover Collection 3 | CC BY 4.0 | EPSG:3857 request CRS | true | Live context layer, no copy kept |

The DEA product pages of all three Sentinel-2 collections show version 3.2.1. The acknowledgment
is "Contains modified Copernicus Sentinel data 2015-present."

### Licence-gated export

No dataset whose `redistribute_public` is not true is exported or published. `accu-tracker
export` checks the source rows of every table before it writes; a missing row counts as not true.
The core ACCU tables are refused when a source fails the check. The CEA polygons, CEA-masked trend
rows and offsets files are optional: they are skipped or withheld with a stated reason and the
rest of the export goes ahead.

Source: `data/SOURCES.md`, `AGENTS.md`, `src/accu_tracker/export.py`.

## Coordinate systems and units

The project uses one fixed CRS pair. Code asserts both with `geoframe.crs.expect_epsg`, and
nothing infers a CRS from coordinates.

| Use | CRS | Notes |
| --- | --- | --- |
| Vector storage | EPSG:7844 (GDA2020 geographic, degrees) | The source CRS of every vector input |
| Areas, overlaps, buffers | EPSG:3577 (GDA94 / Australian Albers, metres) | Equal-area; areas in hectares |
| Sentinel-2 grid | EPSG:3577 at 10 m | Polygons are projected onto the raster grid, never the reverse |
| Web files | EPSG:4326 | Simplified in EPSG:7844 at 0.0001 degree, then transformed once; recorded in `manifest.json` |
| Map display | EPSG:3857 | Display only |

| Quantity | Unit |
| --- | --- |
| `ndvi_median`, `ndvi_mean`, `ring_ndvi_median` | NDVI, unitless |
| `slope_per_year`, `gap_slope_per_year`, `ring_slope_per_year` | NDVI per year |
| `mk_p_value`, `gap_mk_p_value`, `ring_mk_p_value` | Probability, 0 to 1 |
| `stated_area_ha` | Hectares as published in the register (`o_area`) |
| `computed_area_ha`, `area_ha_3577`, `overlap_ha` | Hectares, computed in EPSG:3577 |
| `share_of_offset`, `share_of_project`, `valid_fraction`, `land_fraction` | Share, 0 to 1 |
| `pixel_count`, `valid_pixels` | 10 m pixels on the EPSG:3577 grid |
| `observation_count` | Distinct acquisition times loaded in a year's window |
| `fitted_years`, `compared_years` | Years |
| Ring width | 500 m in EPSG:3577 metres, about 493 to 507 m on the ground over WA |
| Units issued | ACCUs, by financial year starting 1 July |

Source: `AGENTS.md`, `src/accu_tracker/boundaries.py`, `src/accu_tracker/s2_trend.py`,
`src/accu_tracker/export.py`, `README.md`.

## Processing chain

| Stage | Command | What it does |
| --- | --- | --- |
| Ingest | `accu-tracker ingest register`, `boundaries`, `offsets`, `cea`, `abs-states`, `wayback` (each needs `--yes`) | Stores each download as an append-only raw snapshot under `raw/<dataset>/<as_of>/` and appends a line to `manifest/fetches.jsonl`. A download whose checksum matches an existing snapshot is discarded. |
| Curate | `accu-tracker curate boundaries`, `cea`, `offsets` | Asserts EPSG:7844, repairs invalid polygons with `make_valid` and flags each repair, measures area in EPSG:3577, writes GeoParquet under `curated/`. |
| Load | `accu-tracker load` | Loads raw snapshots and curated tables, without geometry, into the `raw` schema of `curated/accu.duckdb`. |
| History | `accu-tracker dbt snapshot-all`, `dbt snapshot-offsets` | Rebuilds each type-2 history from empty, replaying every snapshot oldest first. |
| Build | `accu-tracker dbt build` | Builds the staging models and marts and runs the data tests. |
| Measure | `accu-tracker s2 estimate`, `s2 run` | Prints the download budget, then measures yearly NDVI. Manual only. |
| Export, upload | `accu-tracker export`, `upload` | Writes versioned files and `manifest.json`; uploads the data files first and `manifest.json` last. |

Offsets pages are stored as Esri JSON because each page states its spatial reference; a fetch
that fails its count, id, field or spatial reference checks stores nothing. Offsets curation
dissolves the polygon rows of each offset into one EPSG:7844 geometry, measures
`computed_area_ha` in EPSG:3577, and records a geometry fingerprint (SHA-256 of the WKB after
snapping to a 1e-7 degree grid), so a boundary change opens a history row. It also writes the
overlap table: one row per offset and ACCU project pair whose polygons share positive area, with
the overlap in hectares, its share of each polygon, whether it touches a CEA, and `is_sliver` for
overlaps under 0.01 ha.

### Type-2 histories

`snap_project` and `snap_offset` use the dbt `check` strategy on the tracked columns in the dbt
vars `tracked_columns` and `offset_tracked_columns`. The offset list includes the geometry
fingerprint. In history rebuilt by `snapshot-all`, a change of text format alone in `method`,
`proponent`, `agent` or `method_type` opens no row, and a history row shows the last spelling of
its run; compilation number changes and source corrections still open rows. An offset absent from
a snapshot gets a row with `on_register` false, which closes its open row.

The dbt tests check key uniqueness, one current row per project and at most one per offset, no
overlapping validity, issuance cells summing to the register totals, and measured area within 1%
of the published area. Two warn-level tests flag a mass change of at least 25 projects or offsets
and more than 5% of those compared.

### Monthly run on luminosity

A systemd timer runs `accu-tracker monthly --yes --publish --offsets` on the 2nd of each month at
04:30 UTC. The ACCU steps run first:

1. Ingest the register.
2. Ingest the boundaries only when the CKAN resource date differs from the latest snapshot.
3. Curate the boundaries when a new snapshot was written or its curated file is missing; load the
   ACCU tables; run `dbt snapshot-all` and `dbt build --exclude tag:offsets`.
4. With `--publish`, export and upload. Then, with or without `--publish`, write the build marker
   `manifest/monthly-build.json`.

Steps 3 and 4 run only when an ingest wrote a new snapshot, the marker is missing or does not
match, or the curated boundaries file is missing. Otherwise the run prints a no-change line.

With `--offsets`, the offsets steps follow, also when the ACCU side had no change: ingest offsets,
curate offsets and the overlap table, load the offsets tables, `dbt snapshot-offsets`, and
`dbt build --select tag:offsets`. They are skipped only when nothing new was stored, the latest
snapshot is already curated, and the offsets build marker matches. The ACCU load reads no offsets file, so offsets cannot hold the ACCU publish.

| Exit code | Meaning |
| --- | --- |
| 0 | Success, or nothing changed |
| 1 | An ACCU step failed; no offsets step runs |
| 2 | Refused: no `--yes` |
| 4 | An offsets step failed; later offsets steps are skipped and the ACCU outputs of the run stand |

A warned dbt test does not fail the run. The monthly run never runs `s2 run`.

Source: `AGENTS.md`, `README.md`, `system/README.md`, `system/accu-tracker.service`,
`src/accu_tracker/monthly.py`, `src/accu_tracker/offsets.py`, `src/accu_tracker/load.py`,
`dbt/dbt_project.yml`, `dbt/models/staging/stg_register_tracked.sql`.

## Project areas versus carbon estimation areas

The register publishes two geometries per area-based project: the project area
(`accu_projectareas.zip`, whole cadastral parcels, one feature per project) and the CEAs, the
credited sub-polygons, in one mapping file per project. Stage 1 used the project areas: one file,
one key (`PROJ_ID` = `Project ID`), refreshed monthly. The cost is that NDVI over a project area
is diluted by uncredited land such as roads, remnant vegetation and excluded land, so no clear
trend over a project area does not mean the credited plantings failed.

Stage 2 fetched the CEA zips of the WA plantings subset (about 47). `s2 run` masks a project to
the union of its CEA polygons where `curated/cea.parquet` holds them (`extent` `cea`) and to its
project area otherwise (`extent` `project_area`); the ACCU page says which. `cea_outside_project`
lists projects with at least one CEA polygon lying more than 0.1 ha outside the project area, and
`missing_boundaries` lists mapped projects with no polygon.

Source: `README.md`, `docs/plans/2026-10-29-design.md`, `docs/plans/2026-10-30-stage-2-design.md`,
`dbt/models/marts/cea_outside_project.sql`, `site/dashboard.js`.

## Vegetation trend method

### Subjects

The ACCU subject set is the projects in `marts.fct_project_area` whose states include Western
Australia and whose method family is environmental plantings, plantation forestry or other
vegetation. At the 2026-10-20 register no WA project fell in other vegetation, so the subset was
191 projects: 103 environmental plantings and 88 plantation forestry. 190 were measured. Offsets are covered in the
next section.

### Measurement per year

For each subject and each year from 2017 to 2026:

1. Group the subject's polygon parts into load units: parts whose extents, buffered by 100 m in
   EPSG:3577, overlap.
2. Search the DEA STAC catalogue for the three Sentinel-2 ARD collections over each unit in the
   window 1 August to 31 October, with `max_cloud_cover` 60.
3. Load `nbart_red` and `nbart_nir_1` onto the EPSG:3577 10 m grid with `geoframe.dea.load_ard`,
   which applies the Fmask layer and scales reflectance once. Its default keep-set is valid, snow
   and water, so water pixels stay valid.
4. Compute NDVI = (NIR - red) / (NIR + red), dropping non-finite values.
5. Take each pixel's median NDVI over the window. A pixel with fewer than 3 clear values
   (`MIN_CLEAR_OBS`) has no median.
6. Keep the pixels whose centres fall inside the polygon, pool the valid values of all load units,
   and compute `ndvi_median`, `ndvi_mean`, `valid_fraction` and `observation_count`.

The median is over pixels, not over load-unit medians. A subject-year with a failing load unit,
or with no valid pixel, gives one row with `status` `failed`; the marts read `ok` rows only. The window is late winter to spring, chosen for
low cloud and green plantings.

### Fitted years and slope

The marts drop years whose `observation_count` is below the dbt var `min_observations` (3) or
whose `ndvi_median` is null. The fitted years are the remaining years at or after the reference
year: the registration year for an ACCU project, the decision year for an offset, or all years
when there is none. `slope_per_year` (`ndvi_slope_per_year` for ACCU projects) is the Theil-Sen
slope: the median of the slopes between every pair of fitted years.

### Mann-Kendall test

The macro `mann_kendall_p_values` serves both the ACCU and the offsets summaries, so both pages
mean the same by rising and falling.

- S is the sum of sign(later NDVI - earlier NDVI) over all pairs of fitted years.
- The variance is (n(n-1)(2n+5) - Σ t(t-1)(2t+5)) / 18, where each t is the size of a group of
  equal NDVI values.
- p is 1.0 when S is 0.
- For 4 to 10 fitted years without ties, p is exact: the share of permutations with |s| at least
  |S|, made by enumerating every permutation for n = 4 to 10. It is read from one of two identical
  dbt seeds: `mann_kendall_null` for ACCU projects and `offset_mann_kendall_null` for offsets.
- Otherwise p is the tie-corrected normal approximation without continuity correction,
  z = S / sqrt(variance), with the two-sided tail by Abramowitz and Stegun 7.1.26 (absolute error
  below 1.5e-7) because DuckDB has no erf. The macro documents that this matches
  `scipy.stats.kendalltau`.

### Trend classes

| Class | Rule |
| --- | --- |
| `rising` | At least 4 fitted years, p below 0.10, Theil-Sen slope above 0 |
| `falling` | At least 4 fitted years, p below 0.10, Theil-Sen slope below 0 |
| `no_clear_trend` | At least 4 fitted years, otherwise |
| `not_tested` | Fewer than 4 fitted years, no p-value, or not measured |

Alpha is the dbt var `offset_trend_alpha` (0.10) and the minimum is `offset_trend_min_years` (4).
dbt refuses a minimum below 4, the first series length in the null seed. With n years the
smallest possible two-sided p is 2/n!: 0.33 at 3 years and 0.083 at 4.

An ACCU project is not tested when it has fewer than 4 fitted years or no summary row, which
covers projects outside the subject set. The ACCU summary also gives pre- and post-registration
means. In `fct_vegetation_trend`, the column `baseline_available` is true when the registration
year is 2017 or later, and false when it is earlier or unknown.

`marts.fct_offset_trend_sensitivity` re-classes the offsets at alpha 0.05, 0.10 and 0.20, and by
the earlier slope cut-offs of 0.003, 0.005, 0.0075 and 0.01 NDVI per year. The offsets page shows
it; its class is the 0.10 row.

Source: `src/accu_tracker/s2_trend.py`, `src/accu_tracker/budget.py`,
`src/accu_tracker/load_units.py`, `dbt/macros/mann_kendall.sql`, `dbt/macros/offset_trend.sql`,
`dbt/models/marts/fct_vegetation_summary.sql`, `dbt/models/marts/fct_vegetation_trend.sql`,
`dbt/models/marts/fct_offset_trend_sensitivity.sql`, `dbt/seeds/make_offset_mann_kendall_null.py`,
`dbt/dbt_project.yml`, `docs/plans/2026-11-19-offsets-map-v2-design.md`,
`docs/research/framework-findings.md` (step 16 and the st-b15f row).

## Offsets

### Which offsets are measured

The offsets subject set is every current offset in `marts.dim_offset` that has a polygon in the
latest curated geometry file and whose type is not only `Offset funds`. Every other type is
measured, Part IV and Part V offsets alike. An offset whose type tokens are exactly
`Offset funds` is fund-only and has no site to measure.

Each site is masked to its curated polygon with extent `offset_site`. The measurement is the ACCU
one: the same collections, bands, cloud mask, window, years and grid.

### Decision year as the reference year

The reference year is the year of the decision date, and the fitted years run from it. The
register's placeholder date 2100-01-01 is read as no decision date, so such an offset is fitted
over all measured years. `mean_before` and `mean_after` are the means of the usable years before
and from the decision year; an offset decided before 2018 has no year before.

### Small sites and reasons for no trend

`is_small_site` is true when `pixel_count` is below the threshold of 50 pixels (dbt var
`offset_min_pixels`), a value chosen from the profile of the first snapshot. An offset's
`pixel_count` is the maximum over its `ok` rows of the pixel centres inside the polygon, and is not
cloud masked. The flag does not remove an offset.

`no_trend_reason` is null for a tested offset, and otherwise the first that applies:

| Reason | Meaning |
| --- | --- |
| `fund_only` | Type is only `Offset funds` |
| `no_geometry` | No polygon in the curated geometry |
| `not_measured` | In the subject set but no result row, or every result row failed for a reason other than no valid pixels |
| `no_valid_pixels` | Measured, but no year has a valid pixel |
| `too_few_years` | Fewer than 4 fitted years |

Source: `src/accu_tracker/s2_trend.py`, `dbt/models/marts/fct_offset_vegetation_summary.sql`,
`dbt/models/staging/stg_offset_rows.sql`, `dbt/dbt_project.yml`, `README.md`,
`docs/research/2026-11-16-wa-offsets-first-snapshot.md`.

## Surroundings comparison (V4)

### The ring

The ring is the offset polygon buffered by 500 m in EPSG:3577, minus every polygon in the latest
curated offsets geometry file: the site itself, other offsets and fund-only offsets. A ring never
covers an offset. The buffer uses 16 segments per quarter circle, so the outer edge is within
0.6 m of 500 m. An offset whose ring has no area left has no ring.

The rings were measured with the site method (extent `offset_ring`) in a one-off run from
2026-11-20 to 2026-11-21: 552 rings, 2017 to 2026, in `curated/offset_ring_vegetation_trend.parquet`. The
monthly offsets steps reload that file and rebuild the comparison but never re-measure the rings.

### Land fraction and water rules

`land_fraction` is the share of the ring inside the Western Australia polygon of the ABS ASGS
2021 generalised states layer, with areas in EPSG:3577, written by
`accu-tracker s2 ring-land-fraction`. A ring is left out as mostly water when its land fraction is
below `offset_ring_land_fraction_min` (0.9), or when its yearly median NDVI is below
`offset_ring_water_ndvi_cutoff` (0.0) in at least `offset_ring_water_year_share` (0.5) of its
measured years. The second rule was added for offset 7192, whose ring reads land fraction 1.0 but
has a negative median NDVI from water inland of the coast.

### Yearly gap and its test

The compared years are the years where the site and the ring both have `status` `ok`, an
`observation_count` of at least 3 and a non-null `ndvi_median`, from the decision year on (all
years when there is none). Each year's gap is site `ndvi_median` minus ring `ndvi_median`. The
gap series gets the site rule: the same Mann-Kendall macro and null seed, a Theil-Sen gap slope,
alpha 0.10 and at least 4 compared years.

| `comparison_class` | Rule |
| --- | --- |
| `greener` | p below 0.10 and gap slope above 0 |
| `browner` | p below 0.10 and gap slope below 0 |
| `no_clear_difference` | At least 4 compared years, otherwise |
| `not_compared` | One of the reasons below |

| `not_compared_reason` (checked in order) | Meaning | Page text |
| --- | --- | --- |
| `no_ring` | No ring result or no land fraction | "no ring was measured" |
| `ring_mostly_water` | Land fraction under 0.9, or the NDVI water rule | "the ring is mostly water or sea" |
| `too_few_years` | Fewer than 4 compared years | "fewer than 4 years with both measured" |

### Which side moved

For each compared offset, the ring's own NDVI is classed with the site rule over the compared
years (`ring_trend_class`, `ring_slope_per_year`, `ring_mk_p_value`; null when not compared). The
site side is the offset's existing `trend_class`, over the site's own fitted years, so the detail
panel cannot contradict it. On 2026-12-05 the two sets of years gave the same site class for all
80 compared greener or browner offsets. For greener and browner offsets the page adds a clause:

| Site | Ring | Clause |
| --- | --- | --- |
| rising | no clear trend | the site rose; its surroundings show no clear trend |
| falling | no clear trend | the site fell; its surroundings show no clear trend |
| no clear trend | rising | its surroundings rose; the site shows no clear trend |
| no clear trend | falling | its surroundings fell; the site shows no clear trend |
| rising | falling | the site rose and its surroundings fell |
| falling | rising | the site fell and its surroundings rose |
| rising | rising | both rose, the site faster (greener) or the surroundings faster (browner) |
| falling | falling | both fell, the surroundings faster (greener) or the site faster (browner) |
| no clear trend | no clear trend | neither shows a clear trend on its own, but the difference between them does |

A site and its surroundings share weather, and the gap removes what both share. The clause gives
the direction of each side and does not show why a change happened.

Source: `dbt/models/marts/fct_offset_surroundings.sql`, `dbt/models/marts/fct_offset_ring_trend.sql`,
`dbt/models/marts/fct_offset_vegetation_summary.sql`, `src/accu_tracker/s2_trend.py`, `site/offsets.js`, `site/offsets.html`,
`docs/plans/2026-12-04-v4-surroundings-design.md`, `docs/plans/2026-12-05-v4-sides-design.md`,
`docs/ops-log.md` (2026-11-21 entry), `docs/research/framework-findings.md` (st-405f and st-4c92
rows).

## Checks of the method

The offsets validity checks V1 to V5 are set in section 6 of
`docs/plans/2026-11-19-offsets-map-v2-design.md`. Notebook outputs go to `outputs/`, which is not
tracked; the offsets register is CC BY-NC 4.0 and the outputs are never published.

### V1: register check

`notebooks/05-v1-register-check.ipynb` compares the published offsets with the latest raw
register snapshot. It counts offset IDs on both sides, gives a reason for every ID on one side
only, lists offsets whose computed over stated area is below 0.5 or above 2.0, and draws a seeded
sample of up to 20 IDs (seed 20261120) for a hand check against the register's own viewer. It
writes `v1-reconciliation.csv`, `v1-id-differences.csv`, `v1-area-outliers.csv` and
`v1-hand-check.csv`. In the hand check of 2026-11-22 all 20 values came from the register's
project pages: the owner read offsets 817 and 1147, and an agent read the other 18. All 20 were
found; type and bioregion agreed for 20 and area for 18 (offsets 817 and 5291 are area outliers).
The owner accepted it as V1 on 2026-12-05.

### V2 and V3

V2 is the sensitivity table above, shown on the offsets page. V3 is the Mann-Kendall test, now the
class rule.

### V4: surroundings

`notebooks/06-v4-surroundings.ipynb` writes `v4-surroundings.csv` (one row per offset),
`v4-crosstab.csv` (site class by comparison class), `v4-year-correlation.csv` (Pearson correlation
of site and ring yearly NDVI for compared offsets with at least 4 paired years, as context, not a
test) and `v4-sides.csv` (counts by comparison, site and ring class). The owner decided to leave
out the 31 rings with land fraction under 0.9 and offset 7192, so V4 uses 520 of the 552 rings.

### V5: trend class accuracy

`notebooks/04-v5-trend-accuracy.ipynb` (builder `v5_accuracy`) estimates how often an offset's
trend class agrees with what imagery shows.

- Population: the tested sites (`rising`, `falling`, `no_clear_trend`).
- Sample: stratified random by class, min(25, class count) sites per class, seed 20261119. At
  as_of 2026-11-15 this gave 70 sites, with all 20 falling sites included.
- Labelling: blind; the sample GeoPackage carries no class. The protocol asks for August to
  October imagery finer than 10 m, where available, over the years from the later of the decision
  year and 2017 to 2026. In the review, at 51 of 70 sites at least one of the two main photos
  fell outside August to October.
- Estimation: the Stehman (2014) stratified estimators through `geoframe.accuracy.stehman`, with
  strata equal to the trend classes. The finite population correction 1 - n_h / N_h applies, so
  a class sampled in full has no sampling error; the point estimates equal those of Olofsson et
  al. (2014). User's accuracy gets a Wilson (1927) 95% interval on the effective sample size
  n_h / f_h; other intervals are normal, clipped to the valid range. The code is checked against
  Olofsson Table 8 first. Estimates are per site, not per hectare, and 25 sites per class is below
  the skill's 50, so the intervals are wide.

It writes `v5-units.csv`, `v5-error-matrix.csv`, `v5-error-matrix-proportions.csv` and
`v5-accuracy.csv`. The blind review was complete on 2026-12-04, with all 70 sites labelled. The
estimates and the review's recorded limits are in the row "V5 blind review complete 2026-12-04"
of `docs/research/framework-findings.md`.

Source: `notebooks/make_notebooks.py`, `docs/plans/2026-11-19-offsets-map-v2-design.md`,
`docs/research/framework-findings.md`, `stories/st-e01d-offsets-validity-checks-v1-v4-and-v5.md`.

## Known limitations

These are the limitations the repo states.

Measurement:

- One season window, 1 August to 31 October, for every subject. It suits the south-west, where
  almost all offsets are; for the few northern and arid offsets it falls in the dry season.
- NDVI over a whole project area is diluted by uncredited land; CEA masking applies only where
  CEA zips were fetched. The CEA licence is not stated for project files; if the CEA row is set
  to false, the export withholds CEA-masked trend rows.
- Fmask keeps water as valid, so water pixels count in the NDVI.
- `pixel_count` is not cloud masked, and `is_small_site` says nothing about clear-pixel scarcity
  in a given year.
- With at most 10 yearly values the Mann-Kendall test has low power. No clear trend means the
  change cannot be told from year-to-year noise, not that the site is unchanged.
- The change is often a few hundredths of NDVI over the decade and may not be visible in aerial
  photos.
- NDVI is not refreshed by the monthly run; the ACCU, site and ring results come from manual runs.

Coverage:

- ERF103442 (The Goldfields Renewal Forest Regeneration, revoked 2018-02-14, 1,575,147 ha) is not
  measured. Its download estimate was 385 GB (decimal) and each of its three load units is too
  large to load unchunked in 4 GiB. The owner left it out on 2026-11-14 and made that final on
  2026-12-04.
- Projects registered before 2017 have no Sentinel-2 years before registration, and offsets
  decided before 2018 have none before the decision.
- Fund-only offsets have no site and are not measured.
- Some offset polygons may not be managed sites. In the first snapshot five offsets exceeded
  100,000 ha and looked like regional polygons by size; the register fields do not settle it.

Surroundings comparison:

- The ring results come from the one-off run of 2026-11-20 to 2026-11-21, which the monthly run
  does not repeat.
- The offsets page's method sentence says the clause gives the direction of both sides over the
  compared years. In the code only the ring is classed over the compared years; the site class is
  over the site's own fitted years.
- The land fraction is a screen for sea, not a water mask. The generalised boundary sits up to
  about 4.5% inland of the coast at four sites, counts lakes and wetlands as land, and covers WA
  only, so a ring across the NT or SA border reads that part as not land.
- The NDVI water rule is also a screen: a mixed ring of some water and mostly vegetation is not
  flagged, and a bare or burnt ring with a negative median would be.
- The ring width is nominal, because EPSG:3577 is equal-area, not equidistant.

History:

- History starts at the first stored snapshot. The offsets register offers no past states, and
  monthly snapshots miss changes made and reversed within a month.
- In a capture whose layout lacks a tracked column, the column holds the project's value from its
  earliest capture that has it. On the real captures this fills `agent`, `crediting_period_end`,
  `permanence_start` and `project_suppressors` before 2025-07-01.
- A plain `dbt build` on a new capture can open a format-only row until the next `snapshot-all`.
- The geometry fingerprint tolerates float noise only on a best-effort basis, so false boundary
  changes are possible.
- The project-area source has no parcel identifier; the synthetic `parcel_id` may change between
  snapshots.
- The monthly export runs before the offsets steps, so it carries the previous month's offsets
  build.

V5 review: at 51 of 70 sites at least one of the two main photos falls outside August to October,
and an NDVI change can be too small to see in an image pair, so a disagreement does not show by
itself which of the two is wrong.

Source: `README.md`, `docs/plans/2026-11-15-offsets-register-design.md`,
`docs/plans/2026-10-30-stage-2-design.md`, `docs/research/2026-11-18-wa-offsets-ndvi-run.md`,
`docs/research/2026-11-16-wa-offsets-first-snapshot.md`, `docs/research/framework-findings.md`,
`stories/st-674b-milestone-2-per-parcel-sentinel-2-and-ce.md`, `site/offsets.html`,
`system/README.md`, `src/accu_tracker/offsets.py`, `dbt/models/staging/stg_register_tracked.sql`.

## Published outputs

`accu-tracker export` names each file `<stem>-<sha8>.<ext>` from its SHA-256 and writes
`manifest.json` last. The ACCU files are `trend.parquet`, `issuance.parquet`, `projects.parquet`,
`changes.parquet`, `summary.json`, `trend-by-project.json`, `changes.json`, `issuance.json`,
`project-areas.geojson` and, when the CEA row allows it, `cea.geojson`. The offsets files, written
only when the offsets row allows it, are `offsets.geojson`, `offset-trend.json`,
`offset-overlap.json` and `offset-trend-sensitivity.json`, with the map files
`offset-points.geojson` and `wa-boundary.geojson`. They never carry the proponent, delivery agent,
security and governance arrangements, rationale, conditions, location text, or the offset's
project name, project number or decision number. The local GeoPackage and the notebook outputs are
not published. Field definitions are in [docs/data-reference.md](data-reference.md).

Source: `src/accu_tracker/export.py`, `README.md`.

## References

- Abramowitz and Stegun 7.1.26, the approximation used for the two-sided normal tail
  (`dbt/macros/offset_trend.sql`).
- Meroni, M., Schucknecht, A., Fasbender, D., Rembold, F., Fava, F., Mauclaire, M., Goffner, D.,
  Di Lucchio, L. M. and Leonardi, U. (2017), Remote sensing monitoring of land restoration
  interventions in semi-arid environments with a before-after control-impact statistical design,
  International Journal of Applied Earth Observation and Geoinformation 59, 42-52,
  https://doi.org/10.1016/j.jag.2017.02.016 (cited only): a before-after control-impact
  comparison of NDVI against nearby control areas, which the ring comparison follows in simpler
  form.
- Olofsson, P., Foody, G. M., Herold, M., Stehman, S. V., Woodcock, C. E. and Wulder, M. A.
  (2014), Good practices for estimating area and assessing accuracy of land change, Remote
  Sensing of Environment 148, 42-57, https://doi.org/10.1016/j.rse.2014.02.015 (cited only).
- Stehman, S. V. (2014), Estimating area and map accuracy for stratified random sampling when
  the strata are different from the map classes, International Journal of Remote Sensing 35(13),
  4923-4939, https://doi.org/10.1080/01431161.2014.930207 (cited only).
- Wilson, E. B. (1927), Probable inference, the law of succession, and statistical inference,
  Journal of the American Statistical Association 22(158), 209-212,
  https://doi.org/10.1080/01621459.1927.10502953 (cited only).

Data references, with URLs, fetch dates and checksums, are the rows of `data/SOURCES.md`. The
methods survey in `docs/plans/2026-11-19-offsets-map-review-plan.md` lists five further papers on
judging a per-site trend besides Meroni et al. (2017); it says to check each before citing it, so
they are not listed here.

Source: `notebooks/make_notebooks.py`, `README.md`, `dbt/macros/offset_trend.sql`.
