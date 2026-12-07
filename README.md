# accu-tracker

Change tracker for Australia's ACCU Scheme project register: monthly register snapshots replayed
into a type-2 history, joined to the published project areas, with Sentinel-2 vegetation trends
inside the Western Australian plantings and plantation projects. Stage 1 of a two-stage project;
it is also the spike test of the owner's [geospatial-framework](https://github.com/jazzdos/geospatial-framework)
on a greenfield repo (findings in `docs/research/framework-findings.md`).

The method in one place: `docs/method.md`. Every published file and field: `docs/data-reference.md`. Model documentation (dbt): `/docs/index.html` on the site, built by the site deploy.
Decision records: `docs/decisions/`.

## Architecture

```mermaid
flowchart LR
  CER["CER project register CSV<br/>(monthly, CC BY 4.0)"] -->|ingest| RAW[("raw/ snapshots<br/>sha256 + response headers")]
  DGA["data.gov.au project areas<br/>(shapefile zip, CC BY 4.0)"] -->|ingest| RAW
  RAW -->|"curate: keep EPSG:7844,<br/>measure area in EPSG:3577"| GP["GeoParquet"]
  RAW -->|load| DUCK[("DuckDB<br/>schema raw")]
  GP --> DUCK
  DUCK -->|dbt staging| STG["typed staging models"]
  STG -->|"dbt snapshot, once per as_of"| SNAP["snap_project (SCD2)"]
  SNAP --> DIM["dim_project<br/>dim_method"]
  STG --> FCT["fct_issuance<br/>fct_project_area<br/>fct_register_changes<br/>missing_boundaries<br/>cea_outside_project"]
  DEA["DEA Sentinel-2 ARD<br/>(STAC + S3)"] -->|"geoframe.dea via<br/>accu-tracker s2 run"| VEG["vegetation_trend.parquet"]
  VEG --> DUCK
  DUCK --> SUM["fct_vegetation_summary<br/>(Theil-Sen slope, Mann-Kendall class)"]
  DIM --> NB["notebooks/"]
  FCT --> NB
  SUM --> NB
```

Every layer is reproducible from the raw snapshots with no network. `dbt build` runs the data
tests (key uniqueness, one current row per project, at most one current row per offset, no
overlapping validity, issuance cells summing to the register totals, measured area within 1% of
the published area).

`stg_register_tracked` decides what opens a history row. A change of text format in `method`,
`proponent`, `agent` or `method_type` opens none, so a `snap_project` or `dim_project` history row
shows the last spelling of its run of captures, not the text at that capture; `stg_register`,
`raw.*`, the raw snapshot files and `dim_method` keep the source text. These rules reach existing
history only through `accu-tracker dbt snapshot-all`, which rebuilds `snap_project` from empty and
which `accu-tracker monthly` runs whenever it has downstream work. A plain `dbt build` snapshots
only the latest capture: it opens nothing for a capture already in the history and leaves old rows
in place, and if it is the first build to see a newly loaded capture, a format-only change there
opens a row until the next replay.

A warned mass change in one tracked column does not stop the monthly run, the export or the upload.
The column and the number of projects are stored in `dbt_test__audit.warn_mass_change_on_one_column`
in `curated/accu.duckdb`, with the columns `column_name`, `projects_differing` and
`projects_compared`. The table holds the latest `dbt build` only and is empty when the test passes.

## The trade-off: project areas, not carbon estimation areas

The register publishes two geometries per area-based project: the whole project area
(`accu_projectareas.zip`, one polygon per project, 2,557 of 3,088 projects) and the carbon
estimation areas (CEAs), the sub-polygons that are actually credited, published per project as
separate mapping files. Stage 1 uses the project areas. The join is one file, one key
(`PROJ_ID` = `Project ID`), and refreshed monthly; the CEAs would need thousands of per-project
downloads and a second join. The cost is that vegetation statistics are diluted by the
uncredited land inside a project area (roads, remnant vegetation, land excluded from the
method), so a flat NDVI trend over a project area does not mean the credited plantings failed.
`missing_boundaries` lists the mapped projects that have no polygon at all.
`accu-tracker ingest cea --yes` fetches the CEA zips of the WA plantings subset as raw
snapshots, and `cea_outside_project` lists projects whose CEAs fall outside their project area
(tolerance 0.1 ha, EPSG:3577). `accu-tracker s2 run` masks a project to the union of its CEA
polygons when `curated/cea.parquet` holds them (`extent` is `cea` in `fct_vegetation_trend`) and
to its project area otherwise (`project_area`), so the table can hold both extents. Their licence
is not stated for project files. On 2026-11-14 Jarrod decided to treat the cer.gov.au CC BY 4.0
copyright policy as covering them (CER was not asked), so the CEA rows in data/SOURCES.md have
`redistribute_public` true. `ingest cea` records false on the first fetch when no row exists and
never resets a row later edited in data/SOURCES.md. While a CEA row is not true, the export withholds CEA-extent trend rows and the `touches_cea` values in the offset overlap file.

`accu-tracker ingest offsets --yes` fetches layer 58 (Offsets Register - Offsets, DWER-078) of
the WA SLIP Environment ArcGIS map service. It requests the row count first, then pages with
`where=1=1`, `outFields=*`, `outSR=7844`, `f=json`, `orderByFields=objectid`, `resultOffset` and
`resultRecordCount`. `--page-size` sets the page size (default 500, service maximum 10000). It
stores Esri JSON, not GeoJSON, because each page states its `spatialReference` and the project
never infers a CRS from coordinates. A snapshot is `raw/offsets/<as_of>/` holding every page as
received (`page-0001.json` and so on) and a sidecar `snapshot.json` (query URL, count, page size,
page file names with SHA-256, fetch date); the snapshot checksum is the SHA-256 of the page bytes
concatenated in page order. `as_of` is the fetch date, or `--as-of YYYY-MM-DD`. The ingest stores
nothing when the feature total differs from the count, an `objectid` repeats, the count is 0, a
page has an `error` key, a page's `spatialReference` is not 7844, or a page lacks any of the 30
expected fields. `--estimate` with `--yes` requests the count and one page of at most 25
features, prints the row count and an estimated size, and stores nothing. The layer held 1,813
features on 2026-11-15 and is about 5 MB uncompressed (about 0.75 MB with gzip; the ingest sends
no `Accept-Encoding`, so it downloads the uncompressed size), measured by the probe in
`docs/research/2026-11-15-wa-offsets-service-probe.md`. The command needs `--yes`. The offsets row in data/SOURCES.md has `redistribute_public` true by Jarrod's
decision of 2026-11-18: the SLIP layer's Creative Commons Non-Commercial (Any) statement governs,
read as CC BY-NC 4.0, and DWER was not asked. An ingest never rewrites an existing row's licence or
`redistribute_public`, and a fresh row with no decision records false. The first real fetch was the
as_of 2026-11-15 snapshot (st-7400, fetched 2026-11-15 UTC); any further download still needs `--yes`.

`accu-tracker dbt snapshot-offsets` builds the WA offsets history. It runs the offsets staging
models (`dbt run --select +stg_offsets`), drops `snapshots.snap_offset`, and replays every offsets
`as_of` in `raw.offsets_rows`, oldest first, as `dbt snapshot --select snap_offset` with the dbt var
`offsets_as_of`, which is separate from the register's `as_of` var. It then rebuilds
`marts.dim_offset` and prints `snapshotted N offsets dates: ...`. It needs `accu-tracker curate
offsets` and `accu-tracker load` first. Running it twice gives the same rows, and loading the
snapshots in any order and then replaying gives the same history. The key is the offset ID. The
tracked columns are the dbt var `offset_tracked_columns` (offset_type, condition_status,
stated_area_ha, security_arrangements, governance_arrangements, delivery_agent, decision_date,
decision_number, project_number, project_name, proponent, project_status, statutory_process and
geometry_fingerprint), so a boundary change opens a history row through the fingerprint.
`p_rimpact` (residual_impact) is not tracked. An offset absent from a snapshot gets a row in
`snap_offset` with `on_register` false at that `as_of`, which closes its open row there.
`dim_offset` leaves those rows out, so a removed offset has no current row, and an offset that
returns opens a new row. dbt's `hard_deletes` snapshot setting is not used, because dbt 1.12 stamps
the closing time from the clock of the run (`snapshot_get_time()`), not from `as_of`, so a replay
from raw would differ from run to run and would not close a removed offset at the snapshot it left.
History starts at the first snapshot; the register offers no past states. `accu-tracker dbt
snapshot-all` snapshots only `snap_project` (`--select snap_project`) and `snapshot-offsets` only
`snap_offset`, so neither disturbs the other history. A plain `dbt build` snapshots only the latest
offsets `as_of`. The offsets history tests are tagged `offsets`:
`assert_one_current_row_per_offset`, `assert_no_overlapping_offset_validity`,
`assert_offset_valid_from_matches_as_of` and `assert_one_offset_area_row_per_snapshot`.

Three further offsets items are tagged `offsets`, so `dbt ls --select tag:offsets` lists them.
`marts.fct_offset_area` has one row per `as_of` and `offset_id` with `stated_area_ha` (the
register's `o_area`), `computed_area_ha` (the repaired dissolved geometry), `area_crs` (EPSG:3577),
`area_ratio` (computed over stated, null when no area is stated), `polygon_count`,
`repaired_count` and `offset_bioregions`. Stated and computed area are not required to agree,
because some polygons may not be managed sites; the first real snapshot is profiled.
`marts.fct_offset_changes` lists the changes at the latest offsets `as_of` from `dim_offset`, one
row per offset with `offset_id`, `project_name`, `change_type`, `changed_columns` and `as_of`.
`change_type` is `new` when a `dim_offset` row starts at that `as_of` with none ending there,
`removed` when one ends with none starting, and `changed` when both do; `changed_columns` then lists
the columns from `offset_tracked_columns` that differ. An offset that returns after a gap is `new`.
The dbt test `warn_offset_mass_change` has severity `warn` and stores its failures in
`dbt_test__audit.warn_offset_mass_change` with the columns `change_kind`, `offsets_changed` and
`offsets_compared`. It compares the last two offsets snapshots and warns when the offsets that
appeared plus those that vanished, or the offsets that differ on any one tracked column, both reach
the var `offset_mass_change_min_count` (default 25) and exceed the var
`offset_mass_change_min_share` (default 0.05) of the offsets compared. With one snapshot it returns
nothing. A plain `dbt build` runs the test, and a warning does not fail the build.

`accu-tracker curate offsets` also writes `curated/offset_accu_overlap.parquet`, the latest state,
rewritten on each run: one row per offset and ACCU project pair whose polygons share positive area,
from the latest curated offsets geometry and the latest curated boundaries. Both inputs are asserted
as EPSG:7844 and the areas are computed in EPSG:3577. The columns are `offset_id`, `project_id`,
`overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea`, `cea_overlap_ha`, `is_sliver`,
`offsets_as_of`, `boundaries_as_of` and `area_crs`. An overlap below 0.01 ha (one 10 m pixel) is
kept with `is_sliver` true. `touches_cea` and `cea_overlap_ha` are null without
`curated/cea.parquet` or when the project has no CEA polygon. With no curated boundaries the table
is written empty and the command says why. `accu-tracker load` creates `raw.offset_accu_overlap`
(empty when the file is absent), and `marts.fct_offset_accu_overlap` (tag `offsets`) adds the
project name (from the boundaries snapshot at `boundaries_as_of`), method family, offset type and
statutory part. `method_family` is null until the register marts are built, so after
`dbt build --select tag:offsets` alone it is null on every row. The table states geometry only.

`accu-tracker s2 estimate` and `accu-tracker s2 run` take `--subject accu|offsets`, default `accu`;
without the flag they behave as before. `--subject offsets` measures WA offset sites. The subject
set comes from `s2_trend.load_offset_subset`: every current offset in `marts.dim_offset` whose type
is not only `Offset funds` and that has a polygon in the latest
`curated/offsets/geometry/<as_of>.parquet` (EPSG:7844). Each site is masked to its curated polygon
with extent `offset_site`: `project_id` is the offset ID, `method_family` is the cleaned offset
type, `registration_year` is the decision year (empty for the 2100-01-01 placeholder date) and
`area_ha` is the curated `computed_area_ha` (EPSG:3577). The measurement is unchanged: DEA
Sentinel-2 ARD at 10 m, 1 August to 31 October, 2017 to 2026, the same cloud mask and the EPSG:3577
grid. With `--subject offsets`, `--only` takes offset IDs, and an ID outside the subset exits 1
with `not in the offsets subset: <id>`. Results go to `curated/offset_vegetation_trend.parquet` and
the measured-bytes report to `reports/offset_s2_bytes_<UTC>.csv`; an offsets run never reads or
writes `curated/vegetation_trend.parquet`. `accu-tracker load` loads the offsets results file as
`raw.offset_vegetation_trend`. `s2 run --subject offsets` without `--yes` exits 2, as for ACCU. The window suits
the south-west, where almost all offsets are; for the few northern and arid offsets it falls in the
dry season, and the design (`docs/plans/2026-11-15-offsets-register-design.md` section 4) records
the bioregion elsewhere. Size the download with `s2 estimate --subject offsets`, which fetches
nothing and prints `extent: N offset_site` and `subject: offsets, results to <path>`, and put the
estimate to the owner before any fetch.

The V4 ring (`load_offset_subset(paths, extent="offset_ring")`) is the context area around each offset
site: the site polygon buffered by 500 m in EPSG:3577 (`RING_WIDTH_M`, the width the owner approved on
2026-11-20), with 16 segments per quarter circle so the outer edge is within 0.6 m of 500 m. The width
is in EPSG:3577 metres, about 493 to 507 m on the ground over WA. The ring is minus every polygon in
the latest curated offsets geometry file, the site's own and fund-only ones included, so a site whose
ring is wholly covered by other offsets has none. `s2 estimate --subject offsets` also prints a `ring:`
header line and the `offset_site:`, `offset_ring:` and `offset_site + offset_ring:` lines, giving
projects, load units, blocks and GiB without the ring, of the ring alone and with it, followed by the
`ring ` memory lines for the ring load units; the estimate fetches nothing. Ring load units cover the
site box plus 500 m, so the ring estimate is at least the site estimate. `s2 run --subject offsets
--ring --yes` measures the ring (extent `offset_ring`) instead of the site and writes
`curated/offset_ring_vegetation_trend.parquet` and `reports/offset_ring_s2_bytes_<UTC>.csv`; it never
reads or writes the site file, and `s2_trend.run` refuses ring projects for any other file.
`accu-tracker load` loads the ring results file and the ring land fractions into the raw ring tables
(`raw.offset_ring_vegetation_trend` and `raw.offset_ring_land_fraction`), never into
`raw.offset_vegetation_trend`. Two dbt marts, both tagged `offsets`, are built from them:
`marts.fct_offset_surroundings` (the comparison of each current offset's trend with its ring) and
`marts.fct_offset_ring_trend` (the ring series by year). The export carries the comparison
(`surroundings_class`, `surroundings_reason`, `surroundings_slope`, `surroundings_p`) and the ring
series (`ring_ndvi_median`), and the offsets page shows them. `marts.fct_offset_surroundings` also
classes the ring's own trend over the compared years with the site trend rule (`ring_trend_class`,
`ring_slope_per_year` and `ring_mk_p_value`, null when the offset is not compared; st-5a0c); the
export carries the class as `surroundings_ring_class`, and for greener and browner offsets the page
adds a clause saying which side moved, which gives the direction of each side, not the cause. The
ring results are not refreshed by the
monthly run: they come from the one-off 2026-11-20 run, `accu-tracker s2 run --subject offsets --ring`.

`accu-tracker load` reads `curated/offset_vegetation_trend.parquet` into `raw.offset_vegetation_trend`,
with the `project_id` column (which holds the offset ID) exposed as `offset_id`; the table is
created empty when the file is absent. The load raises a `ValueError` naming the file and the
columns when the results file lacks an expected column. Two dbt marts, both tagged `offsets`, sit on
it. `marts.fct_offset_vegetation_trend` has one row per offset and year and keeps only years whose
status is ok; failed years stay in the raw table. Both offsets vegetation marts read only rows with
extent `offset_site`, so rows at another extent (the V4 ring, `offset_ring`) in
`raw.offset_vegetation_trend` are never read as site rows. `marts.fct_offset_vegetation_summary` has one row
per current offset in `marts.dim_offset`, measured or not, with the columns `offset_id`,
`decision_year`, `slope_per_year`, `n_years`, `fitted_years`, `mk_p_value`, `mean_before`,
`mean_after`, `pixel_count`, `is_small_site`, `trend_class`, `no_trend_reason`, `offset_type`,
`statutory_part` and `offset_bioregions`. `slope_per_year` is a Theil-Sen slope, the median of the pairwise slopes of the
annual median NDVI, over the years at or after the decision year, or over all years when the offset
has no decision year (the 2100-01-01 placeholder date). `marts.fct_vegetation_summary` uses the
same Theil-Sen slope and Mann-Kendall class for ACCU projects. Years whose `observation_count` (the
distinct acquisition times loaded in the year's window) is below the dbt var `min_observations` (3)
are dropped first. `mean_before` and `mean_after` are the
means of the remaining years before and at or after the decision year, and each is null when that
side has no years; an offset decided before 2018 has none before. `fitted_years` is the number of
years the Theil-Sen slope uses and equals `n_years`. `mk_p_value` is the two-sided Mann-Kendall p
over those years; it is null with fewer than four fitted years and 1.0 when the statistic S is 0.
For 4 to 10 fitted years without ties it is exact, read from the dbt seed
`offset_mann_kendall_null` (`dbt/seeds/offset_mann_kendall_null.csv`, generated by enumeration with
`dbt/seeds/make_offset_mann_kendall_null.py`; the dbt test
`assert_offset_mann_kendall_null_is_complete` and a test that regenerates the file check it).
Otherwise it is the tie-corrected normal approximation without continuity correction, with the
normal tail by Abramowitz and Stegun 7.1.26 because DuckDB has no erf. `trend_class` is one of:

- `rising`: at least four fitted years, `mk_p_value` below the dbt var `offset_trend_alpha` (0.10)
  and a positive slope.
- `falling`: at least four fitted years, `mk_p_value` below `offset_trend_alpha` and a negative slope.
- `no_clear_trend`: at least four fitted years, otherwise.
- `not_tested`: fewer fitted years than the dbt var `offset_trend_min_years` (4), or not measured.

dbt refuses an `offset_trend_min_years` below 4. The earlier fixed slope cut-off var is gone; the
slope is still published as a value. `is_small_site` is true when `pixel_count` is below the dbt var
`offset_min_pixels` and null when the offset has no measured pixels. The default of 50 pixels is
taken from the profile of the first real snapshot in
docs/research/2026-11-16-wa-offsets-first-snapshot.md. `no_trend_reason` is null when the offset
was tested (at least `offset_trend_min_years` fitted years) and otherwise one of:

- `fund_only`: the offset type is only `Offset funds`, so there is no site to measure.
- `no_geometry`: the offset has no polygon in the curated offsets geometry.
- `not_measured`: the offset is in the subject set but has no row in the results file.
- `no_valid_pixels`: the offset was measured and no year has a valid pixel.
- `too_few_years`: fewer than `offset_trend_min_years` (4) years remain after the `min_observations` filter.

The dbt test `assert_one_offset_vegetation_summary_row_per_current_offset` checks that the summary
has exactly one row per current offset in `marts.dim_offset`.

`marts.fct_vegetation_summary` (ACCU projects, not tagged `offsets`) has the same three trend
columns at the end: `fitted_years` (the post-registration years with enough observations, equal
to `post_years`), `mk_p_value` and `trend_class` (`rising`, `falling`, `no_clear_trend` or
`not_tested`). They follow the offsets rule exactly: the Mann-Kendall p below the dbt var
`offset_trend_alpha` (0.10) on at least `offset_trend_min_years` (4) fitted years, with the
Theil-Sen slope sign giving the direction. Both summaries call the one macro
`mann_kendall_p_values` in `dbt/macros/mann_kendall.sql`, so the two pages mean the same by rising
and falling. The ACCU build runs with `--exclude tag:offsets`, so the ACCU model reads a second,
untagged seed `mann_kendall_null` (`dbt/seeds/mann_kendall_null.csv`, identical to the offsets
seed and written by the same generator, with the test `assert_mann_kendall_null_is_complete`).
A project with no row in the summary has no measured years and is `not_tested` in the export.

`marts.fct_offset_trend_sensitivity` (tag `offsets`) has one row per method, parameter and
`trend_class` with `offset_count`. The method `mann_kendall` uses the alphas in the dbt var
`offset_sensitivity_alphas` (0.05, 0.10, 0.20) and the exact p values or normal approximation above.
The method `slope_cutoff` gives the earlier Theil-Sen classes `rising`, `falling`, `flat` and `none`
at the cut-offs in the dbt var `offset_sensitivity_cutoffs` (0.003, 0.005, 0.0075, 0.01 NDVI per
year). The dbt test `assert_offset_trend_sensitivity_is_complete` checks its grain and totals.

## Offsets outputs

The GeoPackage is local only. `accu-tracker offsets gpkg` writes one GeoPackage for viewing
the offsets in a desktop GIS. The default path is `<data root>/reports/offsets/offsets-<as_of>.gpkg`,
where `as_of` is the latest curated offsets geometry snapshot. `--out PATH` overrides the path and
`--sources PATH` overrides the sources file (default `data/SOURCES.md`). The command needs
`accu-tracker curate offsets`, `accu-tracker load` and `accu-tracker dbt build` first, because it
reads the marts. It makes no network call and needs no `--yes`. It writes through a temporary file
and a rename, so a rerun overwrites the file and leaves one file.

Layers:

- `offsets`: one multipolygon per current offset in `marts.dim_offset`, in EPSG:7844, with
  `offset_id`, `project_number`, `project_name`, `proponent`, `statutory_part`, `offset_type`,
  `condition_status`, `decision_date`, `stated_area_ha`, `computed_area_ha`, `polygon_count`,
  `offset_bioregions`, `slope_per_year`, `trend_class`, `n_years`, `mean_before`, `mean_after`,
  `pixel_count`, `is_small_site`, `no_trend_reason` and `as_of`. Areas are hectares, computed in
  EPSG:3577. Fund-only offsets are included, with `trend_class` `not_tested` and `no_trend_reason`
  `fund_only`.
- `offset_accu_overlap`: an attribute table with the rows of `marts.fct_offset_accu_overlap`.
- `about`: key and value rows for the source name and URL, the licence as stated in
  `data/SOURCES.md`, the `redistribute_public` value, the source CRS (EPSG:7844), the area CRS
  (EPSG:3577), the area units (hectares), the NDVI window (1 August to 31 October) and years (2017
  to 2026), the slope method (Theil-Sen), the trend test (Mann-Kendall), alpha 0.10 and the minimum
  of 4 fitted years, the snapshot `as_of` and the time written.

The file is never written under `reports/export/`, and `accu-tracker upload` does not read it.
`accu-tracker export` writes four separate WA offsets files beside the ACCU files, from the offsets
marts and the curated offsets geometry, never from the GeoPackage. `offsets-<sha8>.geojson` has one
feature per current offset at the latest offsets `as_of` that has a polygon, with the properties
`offset_id`, `offset_type`, `statutory_part`, `offset_bioregions`, `stated_area_ha`,
`computed_area_ha`, `decision_year`, `trend_class`, `slope_per_year`, `mk_p_value`, `fitted_years`,
`is_small_site`, `surroundings_class`, `surroundings_reason`, `surroundings_slope`,
`surroundings_p` and `surroundings_ring_class`. The five `surroundings_*` properties come from
`marts.fct_offset_surroundings` (site minus ring NDVI gap, and the ring's own trend class); with no
ring loaded, `surroundings_class` is `not_compared`, `surroundings_reason` is `no_ring`, and
`surroundings_slope`, `surroundings_p` and `surroundings_ring_class` are null. The
geometry is simplified in EPSG:7844 with the ACCU tolerance and transformed once to EPSG:4326.
Current offsets with no curated polygon, normally the fund-only ones, are left out of the GeoJSON
and counted as `fund_only_offsets` in `manifest.json`; the count includes any other current offset
with no polygon. `offset-trend-<sha8>.json` has the rows `offset_id`, `year`, `ndvi_median`,
`valid_fraction`, `observation_count` and `ring_ndvi_median`, which is null when the offset was
not compared and in a year where the ring has no result (no ring row or a null median); its manifest entry records `crs`, `resolution_m`,
`window_start` and `window_end` once. `offset-overlap-<sha8>.json` has the rows `offset_id`,
`project_id`, `project_name`, `overlap_ha`, `share_of_offset`, `share_of_project`, `touches_cea` and
`is_sliver`. While the CEA row in data/SOURCES.md is not true, every `touches_cea` value in `offset-overlap` is written as null (the column and rows stay), the manifest entry gains `withheld_touches_cea_rows` with the count nulled, and stdout names the count; with the row true the file and entry are unchanged. `offset-trend-sensitivity-<sha8>.json` has the rows `method`, `parameter`,
`trend_class` and `offset_count` from `marts.fct_offset_trend_sensitivity`. The manifest names them
`offsets`, `offset-trend`, `offset-overlap` and `offset-trend-sensitivity`; each entry
records `offsets_as_of`, the source CRS EPSG:7844, the target CRS EPSG:4326, the area CRS EPSG:3577,
area units in hectares, the licence `CC BY-NC 4.0` and an attribution that names the Department of
Water and Environmental Regulation, the layer WA Offsets Register (DWER-078), the licence URL
https://creativecommons.org/licenses/by-nc/4.0/ and that the data was modified. The files are
written only when the offsets row in `data/SOURCES.md` has `redistribute_public` true. Otherwise,
or when an offsets mart (the sensitivity mart included) or the curated offsets geometry is absent, they are skipped, the export
still succeeds, and the reason is recorded in `manifest.json` under `skipped.offsets` (path-free,
because the manifest is uploaded) and printed to stdout with full paths.
These fields are never published: proponent, delivery agent, security and governance arrangements,
rationale, offset conditions, offset and project location text, and the offset's own project name,
project number and decision number. `format_version` stays 1.

Two map files are written with them. `offset-points-<sha8>.geojson` has one Point feature per
offset in `offsets-<sha8>.geojson` (the same offsets, in the same order)
with the properties `offset_id` and `trend_class`. Each point is `shapely.point_on_surface` of the
stored, unsimplified EPSG:7844 polygon, transformed once to EPSG:4326 and rounded to 1e-6 degree;
its manifest entry records the offsets fields above, the transformation and `point_method`. It is
gated like the offsets files (`skipped.offsets`). `wa-boundary-<sha8>.geojson` has one feature, the
Western Australia polygon from the newest raw ABS snapshot (ABS ASGS 2021 states, generalised),
simplified in EPSG:7844 with the ACCU tolerance and transformed once to EPSG:4326; its manifest
entry records the CRS pair, the transformation, the simplification, `boundary_as_of`, the licence
`CC BY 4.0` and the ABS attribution. It is written only when the ABS row in `data/SOURCES.md` has
`redistribute_public` true and a raw snapshot exists. Otherwise it is skipped on its own, the
offsets files and the rest of the export still succeed, and the reason is recorded under
`skipped.wa-boundary` (path-free) and printed to stdout. The snapshot is fetched by hand with
`accu-tracker ingest abs-states --yes`; `accu-tracker monthly` does not fetch it.

## Quick start

```
conda env create -f environment.yml
conda activate accu-tracker
pip install -e ../geospatial-framework --no-deps --no-build-isolation   # geoframe helpers
pip install -e . --no-deps --no-build-isolation

accu-tracker ingest register --yes          # downloads ~5 MB; or --from-file CSV --as-of DATE
accu-tracker ingest boundaries --yes        # downloads ~60 MB
accu-tracker ingest wayback --yes            # one-off backfill from Internet Archive captures of the register CSV, about 39 MB; stores each capture whose header is a known layout (UTF-8 or cp1252) with bytes unchanged; a capture with an unknown header or a truncated body is listed as skipped and kept under `interim/wayback/<timestamp>/`, which load does not read
accu-tracker curate boundaries
accu-tracker load
accu-tracker dbt snapshot-all
accu-tracker dbt snapshot-offsets           # rebuilds the WA offsets history (snap_offset, then dim_offset) from empty, one offsets as_of at a time, oldest first; needs curate offsets and load first; leaves snap_project alone
accu-tracker dbt build
accu-tracker monthly --yes                  # the whole refresh in one command (the systemd timer runs it with --publish --offsets); see below
accu-tracker monthly --yes --offsets        # also runs the WA offsets steps after every ACCU step; off by default on the command line, passed by the systemd unit since 2026-11-18; an offsets failure exits 4
accu-tracker ingest cea --yes               # needs the marts for the subset; downloads about 47 small zips
accu-tracker ingest offsets --estimate --yes   # two requests (row count and one page of at most 25 features); prints the row count and an estimated download size; stores nothing
accu-tracker ingest offsets --yes              # WA Offsets Register layer 58 as raw Esri JSON pages under raw/offsets/<as_of>/; --page-size N (default 500, at most 10000), --as-of YYYY-MM-DD
accu-tracker offsets gpkg                    # one local GeoPackage (layers offsets, offset_accu_overlap, about) under reports/offsets/; never read by export or upload; needs curate offsets, load and dbt build first; --out PATH, --sources PATH
accu-tracker export                         # versioned Parquet and JSON, plus GeoJSON of WA project areas (simplified, EPSG:4326; CRS pair and transformation recorded in manifest.json; properties `project_id`, `name`, `method_family`, `changed` and the trend fields `trend_class`, `slope_per_year`, `mk_p_value`, `fitted_years` from `marts.fct_vegetation_summary`, with `not_tested` and null values for a project that has CEA-masked trend rows while the CEA row is not true; `touches_cea` in the offset overlap file is likewise null while the CEA row is not true) and of the WA CEA polygons (written only when the CEA source row is redistribute_public true, otherwise skipped with a printed reason), plus four WA offsets files (offsets GeoJSON, offset trend, offset overlap and offset trend sensitivity JSON; written only when the offsets row is redistribute_public true and the offsets marts and curated geometry exist, otherwise skipped with a printed reason and a `skipped.offsets` entry in manifest.json), with manifest.json last, under reports/export; refuses non-redistributable sources
accu-tracker upload                         # uploads the export (data files first, manifest.json last) and invalidates /data/*; run on luminosity; needs AWS credentials, bucket and distribution id from options or env

accu-tracker s2 estimate                    # prints the Sentinel-2 download budget, fetches nothing
accu-tracker s2 run --yes                   # stratified sample of 20 WA projects, 2017 to 2026; also prints estimated and measured bytes per project with their ratio, a total, the first item's COG block size beside --block-size, and writes reports/s2_bytes_<UTC>.csv
accu-tracker s2 run --yes --retry-failed    # reruns only project-years recorded as failed
accu-tracker s2 run --yes --cap-gb 500      # refuses to start (exit 2) if the estimate is over the cap, stops (exit 3) once measured GDAL raster bytes reach it; per invocation, may overshoot by one project-year; see system/README.md
accu-tracker s2 run --yes --threads 4      # read threads per load, passed to geoframe load_ard as pool for units loaded unchunked; for units loaded in chunks it is the dask worker count (load_ard refuses pool with chunks); the cap, the bytes report and the results are unchanged; exits 2 before any search if load_ard has no pool parameter (needs geospatial-framework feature/load-ard-pool)
accu-tracker s2 run --yes --memory-gb 4     # memory budget per load, default 4.0: a unit whose estimated peak exceeds it loads in dask chunks (never under the 512 px COG block, at most --threads workers), a unit under it loads unchunked, and a unit that cannot fit one 512 px chunk is refused (exit 2 before any search); `s2 estimate --memory-gb` prints the largest unit's expected peak, chunk edge, workers and extra-read factor; all of these are estimates, not measurements
accu-tracker s2 estimate --subject offsets --full   # the same budget and memory plan for every current WA offset site that is not fund-only and has a curated polygon; fetches nothing; also prints the ring, offset_site, offset_ring and offset_site + offset_ring lines for the 500 m ring and the `ring ` memory lines
accu-tracker s2 run --subject offsets --full --yes  # measures those sites with the same engine (extent offset_site) and writes curated/offset_vegetation_trend.parquet and reports/offset_s2_bytes_<UTC>.csv; curated/vegetation_trend.parquet is not touched
accu-tracker s2 run --subject offsets --ring --full --yes  # measures the 500 m ring around each site (extent offset_ring) and writes curated/offset_ring_vegetation_trend.parquet and reports/offset_ring_s2_bytes_<UTC>.csv; the site and ACCU results files are not touched; not run until the owner decides
```

The data root is `~/data/accu-tracker` (override with `ACCU_TRACKER_DATA`). Nothing downloads
without `--yes`.

`accu-tracker monthly --yes` runs the whole refresh in this order: ingest the register; read the
CKAN package metadata and ingest boundaries only when the resource date differs from the `as_of`
of the latest boundaries snapshot; curate boundaries; load; dbt snapshot-all; dbt build. The
resource date is `last_modified`, falling back to `metadata_modified` when that is empty. If CKAN
gives neither date, the boundaries ingest is forced; an unchanged download is discarded by
checksum, so this costs bandwidth but writes no snapshot.

The downstream steps (curate, load, dbt snapshot-all, dbt build) do not depend only on whether
this run wrote a new snapshot. After a successful build the run writes a build marker,
`<data root>/manifest/monthly-build.json`, holding the latest register and boundaries `as_of`
values. The downstream steps run when any of these holds: the register or boundaries ingest wrote
a new snapshot; the marker is missing or does not match the latest snapshots; or the curated
boundaries Parquet for the latest boundaries snapshot is missing. Curate runs only when a new
boundaries snapshot was written or that Parquet is missing. Only when none of these holds does the
run print a no-change line and exit 0.

Retry: if a run fails after ingest, the snapshots stay on disk and the next ingest reports them as
unchanged, but the marker was not written, so rerunning `accu-tracker monthly --yes` redoes the
downstream steps. The first run on a new machine, such as luminosity's first manual start after the data
root is seeded by rsync (`system/README.md`, steps 2 and 6), has no marker and so curates if needed, loads and builds
once even though no new snapshot is written.

Any failing ACCU step stops the run and exits 1, which fires the Discord OnFailure alert on
luminosity. Without `--yes` it refuses with the `--yes` refusal message and fetches nothing
(exit 2). `--sources` defaults to the repo's `data/SOURCES.md`. The monthly ACCU load reads no
offsets file, and the monthly ACCU dbt build is `dbt build --exclude tag:offsets`. It rebuilds only
`raw.register_snapshots`, `raw.boundaries`, `raw.cea` and `raw.vegetation_trend`. A broken offsets
file from an earlier month therefore cannot stop the ACCU steps or the publish. Without `--offsets`
the monthly run no longer refreshes the offsets raw tables or models; the manual `accu-tracker load`
and `accu-tracker dbt build` still load and build everything.

`accu-tracker monthly --yes --offsets` adds the WA offsets steps. The flag is off by default on the
command line. `system/accu-tracker.service` runs `accu-tracker monthly --yes --publish --offsets`
since 2026-11-18 (ops-log entry of that date), so the timer run executes the offsets steps. Any
change to the unit's `--offsets` on luminosity, removal included, needs Jarrod's approval with an
ops-log entry written first (`docs/plans/2026-11-15-offsets-register-design.md`, Approvals needed).
With the flag, the steps run after every ACCU step, after export and upload when `--publish` is
given, and after the ACCU build marker is written. They also run when the ACCU side prints its
no-change line. In order they are:
ingest offsets, curate offsets, load offsets, dbt snapshot-offsets, dbt build offsets.
Ingest offsets is `accu-tracker ingest offsets` at the default page size of 500, and `--yes` covers
that download. Curate offsets curates every raw offsets snapshot that has no curated rows or
geometry file yet, then rewrites `curated/offset_accu_overlap.parquet`. Load offsets rebuilds
`raw.offsets_rows`, `raw.offset_geometry`, `raw.offset_accu_overlap`, `raw.offset_vegetation_trend`,
`raw.offset_ring_vegetation_trend` and `raw.offset_ring_land_fraction` in one transaction. The dbt snapshot-offsets step is the same replay
as `accu-tracker dbt snapshot-offsets`, and the build is `dbt build --select tag:offsets`. Warned
tests such as `warn_offset_mass_change` are listed and do not fail the run.

After a successful offsets build the run writes `<data root>/manifest/monthly-offsets-build.json`.
It holds the latest raw offsets `as_of` and the register and boundaries `as_of` of the ACCU state,
because `fct_offset_accu_overlap` joins ACCU tables. The later offsets steps are skipped when the
ingest stored nothing new, the curated rows and geometry files exist for the latest offsets
snapshot, and the marker matches. The run then prints one line: `monthly: offsets unchanged:
snapshot <as_of> is already built; skipped the later offsets steps`. An offsets step failure skips
the remaining offsets steps and prints `monthly: offsets failed, later offsets steps skipped:
<step>: <error>`. The command exits 4, and the ACCU outputs of that run stand (build marker, export,
upload). An ACCU step failure stops the run before any offsets step and exits 1. systemd counts
exit 4 as a failure, so with the flag in the unit an offsets failure fires the OnFailure alert and
skips the Uptime Kuma push.

## Verification

```
ruff check src tests notebooks && ruff format --check src tests notebooks && mypy src && pytest -q
```

The suite builds the whole pipeline twice on a 20-project fixture (`tests/fixtures/`, derived
from the real register and boundaries, see `data/SOURCES.md`). CI runs the same gate plus the CLI
on the fixture root (`.github/workflows/ci.yml`). The notebooks are generated by
`python notebooks/make_notebooks.py`, committed without outputs, and never executed by the suite.

## Trend class counts before and after

`python -m accu_tracker.trend_class_counts` prints how many mapped WA projects fall in each ACCU
vegetation trend class under the old rule (least-squares slope against a fixed 0.005 per year
cut-off: rising, flat, falling, none) and under the Mann-Kendall rule the page now uses (rising,
falling, no_clear_trend, not_tested), with the total and a transition table of the old class by
the new class. It has two modes:

```
python -m accu_tracker.trend_class_counts --duckdb PATH [--withhold-cea] [--json]
python -m accu_tracker.trend_class_counts --export DIR [--json]
```

`--duckdb` reads the warehouse (the same WA project set the export maps) and cross-checks the
dbt `trend_class` of `marts.fct_vegetation_summary` against the Python class, reporting the number
of mismatches (0 expected). `--export` reads `manifest.json` in an export directory and the
`project-areas.geojson`, `trend-by-project.json` and `projects.parquet` files it names. The script
is read-only: it opens DuckDB with `read_only=True`, only reads export files and writes nothing
except stdout. It exits 2 with a message when a file or table is missing. Runs on real data belong
to the owner's host operator; agents run it on the test fixtures only.

## Layout

See `AGENTS.md`. Design: `docs/plans/2026-10-29-design.md`. Stage 1 plan:
`docs/plans/2026-10-29-stage-1.md`. Stage 2 (schedule, hosting, dashboard, Terraform if
warranted): `docs/plans/2026-10-29-stage-2-epic.md`.

## Deploying the site

The workflow `.github/workflows/site.yml` deploys `site/` to the private S3 site bucket behind
CloudFront. It assumes an AWS role through GitHub OIDC, so no AWS access keys are stored in GitHub.
Set these in the GitHub repository settings (Settings, Secrets and variables, Actions):

| Kind | Name | Value |
| --- | --- | --- |
| Variable | `AWS_DEPLOY_ROLE_ARN` | terraform output `deploy_role_arn` |
| Variable | `SITE_BUCKET` | terraform output `site_bucket` |
| Variable | `DISTRIBUTION_ID` | terraform output `distribution_id` |
| Secret | `ARCGIS_API_KEY` | ArcGIS Location Platform API key limited to the Basemap Styles service and the CloudFront referrer |

The workflow writes the key into `site/config.js` at deploy time; it is never committed. The values
come from `terraform -chdir=infra output` after `infra/` is applied (see `infra/README.md`).

The workflow runs on push to `main` that touches `site/**` and on manual dispatch. Run manual
dispatch on `main`, because the role's trust policy is pinned to `refs/heads/main`. It syncs `site/`
to the bucket with `--delete`, excluding `data/*`, `config.local.js` and `README.md`. It invalidates
the site paths (`/`, `/index.html` and the page's own files) and never `/data/*`, which
`accu-tracker upload` owns. `tests/test_site_workflow.py` checks the workflow offline.

The deploy also builds the dbt docs page with `scripts/build_dbt_docs.sh` (`dbt docs generate --static --empty-catalog` against an empty DuckDB, with `DBT_SEND_ANONYMOUS_USAGE_STATS=false` so the page sends no usage tracking) and copies it to `site/docs/index.html`, which is gitignored. The workflow also runs on changes under `dbt/**`. The catalog is empty, so a column shows a type only where `schema.yml` gives one.

## Licences

Code: MIT. Register and project-area data: Clean Energy Regulator, CC BY 4.0. "Based on Clean
Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence." Sentinel-2
ARD: Digital Earth Australia, CC BY 4.0.
WA offsets data on the offsets page and in the offsets export files: WA Offsets Register (DWER-078),
Department of Water and Environmental Regulation, CC BY-NC 4.0.
