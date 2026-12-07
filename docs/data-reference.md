# Data reference

Field reference for the files that `accu-tracker export` writes (manifest `format_version` 1). Each section names a file, its format, its grain, its coordinate system and every field. How the numbers are produced (the Sentinel-2 composite, the Theil-Sen slope, the Mann-Kendall test, the surroundings comparison, the register history rules) is in [method.md](method.md) and is not repeated here.

## Overview

Column descriptions of the dbt models behind these files are on the model documentation page (`/docs/index.html`).

### Finding the current files

Every export writes `manifest.json` last, so a reader that finds a manifest finds every file it names. The export writes `<data root>/reports/export/manifest.json` and the files it names into the same folder. `accu-tracker upload` copies them under the prefix `data/` by default, and the pages request `data/manifest.json`, so the files the manifest names sit beside it under `data/`. Read the manifest first, without caching, check that `format_version` is 1, and take each file name from `files[<logical name>].file`. File names are `<stem>-<sha8>.<ext>`, where `sha8` is the first eight hex characters of the file's SHA-256, so a changed file always has a new name and an unchanged file keeps its name. Do not build a file name from a pattern: `offset-trend-<sha8>.json` and `offset-trend-sensitivity-<sha8>.json` share a prefix, and the hash changes with the content. The site rejects a file name that does not match `^[A-Za-z0-9][A-Za-z0-9._-]*$` or that contains `..`.

New fields are added without changing `format_version`, so a reader should ignore fields it does not know.

### Manifest (`manifest.json`)

Format: JSON, indented two spaces, keys in alphabetical order. One document per export.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `format_version` | integer | none | `1` | Version of this file layout. |
| `generated_at` | string | UTC time | ISO 8601 with seconds, for example `2026-12-07T00:00:00+00:00` | When the export ran. |
| `as_of` | string | date | `YYYY-MM-DD` | Date of the latest register snapshot in the warehouse. |
| `files` | object | none | keys are the logical names below | One entry per file written. |
| `skipped` | object | none | `{}` or keys `offsets`, `wa-boundary` | Optional files that were not written, with a reason. Always present. A reason names `SOURCES.md`, the DuckDB file, a path relative to the data root, or the command to run, and holds no absolute path. |

Every entry in `files` has these five fields.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `file` | string | none | `<stem>-<sha8>.<ext>` | File name, relative to the manifest. |
| `sha256` | string | none | 64 hex characters | SHA-256 of the file. |
| `rows` | integer | count | 0 or more | Rows in a Parquet file, records in a JSON array, features in a GeoJSON file. For `summary.json` it is 1. For `trend-by-project.json` it is the number of projects (object keys), not the number of points. |
| `as_of` | string | date | `YYYY-MM-DD` | The register snapshot date, the same as the top-level `as_of`. The offsets entries also carry `offsets_as_of`. |
| `generated_at` | string | UTC time | ISO 8601 | The same as the top-level `generated_at`. |

Further entry fields, by file:

| Field | Type | Units | Carried by | Meaning |
| --- | --- | --- | --- | --- |
| `crs` | array of string | none | `trend.parquet`, `trend-by-project.json`, `offset-trend` | Operation CRS of the NDVI grid. `["EPSG:3577"]`. |
| `resolution_m` | array of number | metre | the same three | Grid cell size. `[10.0]`. |
| `resolution_unit` | string | none | the same three | `metre`. |
| `withheld_cea_rows` | integer | count | `trend.parquet`, `trend-by-project.json` | Trend rows left out because their extent is `cea` and the CEA source is not marked redistributable. 0 when nothing is withheld. |
| `withheld_touches_cea_rows` | integer | count | `offset-overlap` | Rows whose `touches_cea` was set to null because the CEA source row is not true; counts values that were not already null. Present only when the CEA row is not true. |
| `source_crs` | string | none | every GeoJSON entry and the offsets entries | `EPSG:7844` (GDA2020), the CRS the geometry was stored in. |
| `target_crs` | string | none | every GeoJSON entry and the offsets entries | `EPSG:4326` (WGS 84), the CRS of the published geometry. |
| `transformation` | string | none | every GeoJSON entry | The operation pyproj used from `source_crs` to `target_crs`, for example `GDA2020 to WGS 84 (2) (with axis order normalized for visualization)`. `none: no features transformed` when the file has no features. |
| `simplify_tolerance` | number | degree | `project-areas.geojson`, `cea.geojson`, `offsets`, `wa-boundary` | `0.0001`, the simplification tolerance. |
| `simplify_unit` | string | none | the same four | `degree`. |
| `simplify_crs` | string | none | the same four | `EPSG:7844`, the CRS the tolerance applies in. |
| `boundaries_as_of` | string (date) | none | `project-areas.geojson` | Snapshot date of the project-area boundaries. |
| `cea_as_of` | string (date) | none | `cea.geojson` | Latest CEA snapshot date among the features written. Empty string when there are none. |
| `boundary_as_of` | string (date) | none | `wa-boundary` | Date of the raw ABS snapshot. The spelling differs from `boundaries_as_of`. Both are written as shown here. |
| `offsets_as_of` | string (date) | none | the five offsets entries | Snapshot date of the offsets register used. |
| `area_crs` | string | none | the five offsets entries | `EPSG:3577`, the CRS areas are measured in. |
| `area_unit` | string | none | the five offsets entries | `ha`. |
| `licence` | string | none | the five offsets entries (`CC BY-NC 4.0`) and `wa-boundary` (`CC BY 4.0`) | Licence of the source data. |
| `attribution` | string | none | the same entries | Credit text to show with the data. States that the data was modified. |
| `fund_only_offsets` | integer | count | `offsets` | Current offsets left out of the GeoJSON because they have no curated polygon. See the `offsets` section. |
| `window_start` | string (date) | none | `offset-trend` | Earliest `window_start` over the grid rows, `YYYY-MM-DD`. |
| `window_end` | string (date) | none | `offset-trend` | Latest `window_end` over the grid rows. |
| `point_method` | string | none | `offset-points` | How each point was chosen. |

### Files written

The logical name is the key under `files`. The first nine are always written. The others are optional.

| Logical name | File | Format | Grain | Written when |
| --- | --- | --- | --- | --- |
| `projects.parquet` | `projects-<sha8>.parquet` | Parquet | one row per project | always |
| `changes.parquet` | `changes-<sha8>.parquet` | Parquet | one row per project that changed this month | always |
| `issuance.parquet` | `issuance-<sha8>.parquet` | Parquet | one row per project, unit type and financial year | always |
| `trend.parquet` | `trend-<sha8>.parquet` | Parquet | one row per project and year | always |
| `summary.json` | `summary-<sha8>.json` | JSON object | one document | always |
| `changes.json` | `changes-<sha8>.json` | JSON array | one record per project that changed this month | always |
| `issuance.json` | `issuance-<sha8>.json` | JSON array | one record per project, unit type and financial year | always |
| `trend-by-project.json` | `trend-by-project-<sha8>.json` | JSON object | one array of yearly points per project | always |
| `project-areas.geojson` | `project-areas-<sha8>.geojson` | GeoJSON | one feature per current WA project | always |
| `cea.geojson` | `cea-<sha8>.geojson` | GeoJSON | one feature per Carbon Estimation Area polygon | CEA source marked redistributable |
| `offsets` | `offsets-<sha8>.geojson` | GeoJSON | one feature per current WA offset with a polygon | offsets files are written |
| `offset-points` | `offset-points-<sha8>.geojson` | GeoJSON | one point per current WA offset with a polygon | offsets files are written |
| `offset-trend` | `offset-trend-<sha8>.json` | JSON array | one record per offset and year | offsets files are written |
| `offset-overlap` | `offset-overlap-<sha8>.json` | JSON array | one record per offset and ACCU project that share area | offsets files are written |
| `offset-trend-sensitivity` | `offset-trend-sensitivity-<sha8>.json` | JSON array | one record per method, parameter and trend class | offsets files are written |
| `wa-boundary` | `wa-boundary-<sha8>.geojson` | GeoJSON | one feature | offsets files are written and the ABS source is marked redistributable and a raw snapshot exists |

The dashboard pages read `summary.json`, `trend-by-project.json`, `changes.json`, `issuance.json` and `project-areas.geojson` for the ACCU page, and the offsets entries for the offsets page. The Parquet files for trend and issuance carry more columns than the JSON files for the same tables. The changes files have the same fields in both formats.

### Licence gate

The export checks the source datasets it lists for each file, and exports nothing whose listed source does not have `redistribute_public` true in `data/SOURCES.md`. A source with no row is treated as not true. One field is read from a source the export does not list for its file; see the note under the sources table. The gate has three outcomes.

- Required files. Before the export folder is created, every source behind the nine always-written files is checked. If any is missing or not true, the export stops with exit code 1, names each table key (for example `trend` or `project-areas`) and its source, and writes nothing.
- CEA. `cea.geojson` is skipped when the CEA source row is not true, with a line on stdout and no manifest entry and no entry under `skipped`. The trend files stay, but rows whose `extent` is `cea` are left out of `trend.parquet` and `trend-by-project.json` and counted in `withheld_cea_rows`. In `project-areas.geojson`, a project with any CEA-masked trend row gets `trend_class` `not_tested` and null `slope_per_year`, `mk_p_value` and `fitted_years`.
- CEA and `offset-overlap`. When the CEA source row is not true, `offset-overlap` is still written with `touches_cea` null on every row and `withheld_touches_cea_rows` in its manifest entry, with a line on stdout.
- Offsets and the WA boundary. The five offsets files are written together or not at all. They are skipped when the offsets source row is missing or not true, when an offsets mart is missing from the warehouse, when `marts.fct_offset_area` has no `as_of`, or when the curated offsets geometry for that `as_of` is missing. The export still succeeds and `skipped.offsets` holds the reason. `wa-boundary` is attempted only when the offsets files are written. It is skipped on its own, with `skipped.wa-boundary`, when the ABS source row is missing or not true or no raw ABS snapshot exists.

The sources behind each file:

| Source (name in `data/SOURCES.md`) | Licence | Behind |
| --- | --- | --- |
| CER ACCU Scheme project register | CC BY 4.0. Credit: "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence". | `projects.parquet`, `changes.*`, `issuance.*`, `summary.json`, `project-areas.geojson`, `offset-overlap` |
| ACCU Scheme project areas (data.gov.au) | CC BY 4.0 | `trend.parquet`, `trend-by-project.json`, `project-areas.geojson`, `offset-overlap` |
| DEA Sentinel-2 ARD (Geoscience Australia) | CC BY 4.0. Credit: Commonwealth of Australia (Geoscience Australia); "Contains modified Copernicus Sentinel data 2015-present." | `trend.parquet`, `trend-by-project.json`, `project-areas.geojson` (`trend_class`, `slope_per_year`, `mk_p_value`, `fitted_years`), `offsets`, `offset-points`, `offset-trend`, `offset-trend-sensitivity` |
| CER Carbon Estimation Area zips (WA plantings subset) | Not stated for the project files. `data/SOURCES.md` records the CER copyright policy (CC BY 4.0 for most website content) as the basis. | `cea.geojson`, trend rows with `extent` `cea`, and `offset-overlap` (`touches_cea`, null on every row while the CEA row is not true) |
| WA Offsets Register - Offsets (DWER-078) | The catalogue record says Custom (Active Acceptance) and the SLIP layer description says Creative Commons Non-Commercial (Any). `data/SOURCES.md` records the owner's reading of 2026-11-18 that the layer statement governs, read as CC BY-NC 4.0, and the manifest carries `CC BY-NC 4.0`. Credit text is in each offsets manifest entry. | `offsets`, `offset-points`, `offset-trend`, `offset-overlap`, `offset-trend-sensitivity` |
| ABS ASGS 2021 states (generalised) | CC BY 4.0. Credit text is in the `wa-boundary` manifest entry. | `wa-boundary` |

`touches_cea` in `offset-overlap` comes from the curated CEA file, a source that the file's gate does not list. The export checks it against the CEA row: while that row is not true, every `touches_cea` value is written as null and the count of values nulled is recorded as `withheld_touches_cea_rows` in the `offset-overlap` manifest entry. In `project-areas.geojson`, `trend_class`, `slope_per_year`, `mk_p_value` and `fitted_years` come from Sentinel-2 results, and the export does not check that file against the DEA row directly. A missing or false DEA row still stops the export, because the trend files list it.

### Conventions

- Parquet types are DuckDB types: VARCHAR is a string, INTEGER a 32-bit integer, BIGINT a 64-bit integer, DOUBLE a 64-bit float, BOOLEAN, DATE, and TIMESTAMP without a time zone. Parquet columns keep the order given in each table.
- JSON and GeoJSON are UTF-8 with no extra whitespace, and object keys are in alphabetical order, so the field order in the tables below is not the key order in the file. A date is a string `YYYY-MM-DD`. A timestamp is an ISO 8601 string. A number that is not finite is written as null. A missing value is `null`.
- Register cells that are blank or `n/a` are null. Register text is published as the register gives it, apart from the date and number parsing noted per field.
- Geometry in every GeoJSON file is EPSG:4326 (WGS 84), longitude then latitude in decimal degrees, as RFC 7946 requires, so there is no `crs` member. A collection has only `type` and `features`. A feature has `type`, `geometry` and `properties`, and no `id`. Polygon exterior rings run counter-clockwise.
- The geometry was stored in EPSG:7844 (GDA2020 geographic), simplified there with a 0.0001 degree tolerance (about 11 m north to south) preserving topology, transformed once to EPSG:4326, and rounded to 0.000001 degree. Only polygon parts are kept. A feature whose geometry is empty after these steps is left out. The published geometry is for display. Areas are not measured from it: `computed_area_ha` and `overlap_ha` were measured in EPSG:3577 (GDA94 / Australian Albers) on the unsimplified geometry, and are in hectares.
- The NDVI grid is EPSG:3577 at 10 m. NDVI is unitless. A Sentinel-2 year is the window 1 August to 31 October, measured for 2017 to 2026.
- A slope is in NDVI per year. A p-value is unitless, from 0 to 1.

### Trend classes

`trend_class` appears in `project-areas.geojson`, `offsets`, `offset-points` and `offset-trend-sensitivity`. It is computed in the warehouse. The pages do not recompute it.

| Value | Rule |
| --- | --- |
| `rising` | At least 4 fitted years, a two-sided Mann-Kendall p below 0.10, and a Theil-Sen slope above 0. |
| `falling` | At least 4 fitted years, a p below 0.10, and a slope below 0. |
| `no_clear_trend` | At least 4 fitted years, and the test did not find a rising or falling trend at the 0.10 level. |
| `not_tested` | Fewer than 4 fitted years, or the project or offset was not measured. |

Fitted years are the years with at least 3 clear Sentinel-2 observations, counted from the registration year for an ACCU project (all years when its registration year is unknown) and from the decision year for an offset (all years when the offset has no decision year). The thresholds are the dbt vars `offset_trend_alpha` (0.10) and `offset_trend_min_years` (4). `offset-trend-sensitivity` also uses the older classes `flat` and `none`, described in its section.

## Register files

### `projects.parquet`

- File: `projects-<sha8>.parquet`. Manifest key `projects.parquet`.
- Format: Parquet. Grain: one row per project, taken from the project's current history row. There is no geometry.
- Source: `marts.dim_project` where `is_current`, ordered by `project_id`.
- Gate: CER ACCU Scheme project register.

The tracked fields (`is_revoked` to `project_suppressors`) come from the history row. The fields from `project_name` to `notes` come from the latest register snapshot, and are null for a project that is not in it. Register history rules, including how format-only changes are handled, are in [method.md](method.md).

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_sk` | VARCHAR | none | 32 hex characters | Surrogate key of the history row. |
| `project_id` | VARCHAR | none | register Project ID, for example `EOP100754`, `ERF101339` | Key of the project. Unique in this file. |
| `as_of` | DATE | date | register snapshot date | Snapshot at which this version of the tracked fields first appeared. |
| `snapshot_at` | TIMESTAMP | time | midnight of `as_of` | `as_of` as a timestamp. |
| `dbt_valid_from` | TIMESTAMP | time | the same as `snapshot_at` | Start of the row in the dbt snapshot. |
| `dbt_valid_to` | TIMESTAMP | time | null for an open row | End of the row in the dbt snapshot. |
| `valid_from` | DATE | date | the same date as `as_of` | First date this version applies. |
| `valid_to` | DATE | date | always null here | Date the next version started. Null for a current row. |
| `is_current` | BOOLEAN | none | always true here | True for the latest history row of the project. |
| `is_revoked` | BOOLEAN | none | true, false | True when the register's project revoked cell is yes, y or true (case ignored). |
| `proponent` | VARCHAR | none | free text, null when blank | Project proponent. |
| `agent` | VARCHAR | none | free text, null when blank | Agent for the project. |
| `method` | VARCHAR | none | free text | Title of the methodology determination. |
| `method_type` | VARCHAR | none | free text, for example `Vegetation` | Register method type. |
| `contract_id` | VARCHAR | none | free text, null when blank | Contract ID. |
| `contracted_on` | VARCHAR | date text | `YYYY-MM-DD`, several values joined by `, `; text that is not a date is kept as written | Contract date or dates. |
| `crediting_period_end` | DATE | date | null when blank | End of the crediting period. |
| `permanence_period` | VARCHAR | not stated | free text, for example `100` | Nominated permanence period as the register gives it. |
| `permanence_start` | DATE | date | null when blank | Start of the permanence period. |
| `permanence_finish` | DATE | date | null when blank | Finish of the permanence period. |
| `project_suppressors` | VARCHAR | none | free text, null when blank | Register "Project suppressors, if applicable". |
| `project_name` | VARCHAR | none | free text | Project name in the latest snapshot. |
| `date_registered` | DATE | date | null when blank | Date the project was registered. |
| `registration_year` | INTEGER | year | null when `date_registered` is null | Year of `date_registered`. |
| `crediting_period_start` | DATE | date | null when blank | Start of the crediting period. |
| `project_location` | VARCHAR | none | comma-separated state names, for example `Western Australia` | State or states the project is in. |
| `project_postcode` | VARCHAR | none | free text | Project postcodes as the register gives them. |
| `project_areas` | VARCHAR | none | free text, may hold line breaks | Register "Project Area(s)" cell: lot and plan references and sometimes a local government area sentence. |
| `mapping_file_url` | VARCHAR | none | URL, null when blank | Register project mapping file URL. |
| `cea_mapping_file_url` | VARCHAR | none | URL, null when blank | Register Carbon Estimation Area mapping file URL. |
| `estimation_approach` | VARCHAR | none | free text, null when blank | Register "Estimation or measurement approach or model". |
| `project_description` | VARCHAR | none | free text | Project description. |
| `project_activities` | VARCHAR | none | free text | Project activities. |
| `notes` | VARCHAR | none | free text | Register notes. |

### `changes.parquet`

- File: `changes-<sha8>.parquet`. Manifest key `changes.parquet`.
- Format: Parquet. Grain: one row per project whose history started or ended at the latest register snapshot. There is no geometry.
- Source: `marts.fct_register_changes`, ordered by `project_id`.
- Gate: CER ACCU Scheme project register.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | VARCHAR | none | register Project ID | Key of the project. Unique in this file. |
| `project_name` | VARCHAR | none | free text | Name in the latest snapshot. Null for a removed project, which is not in it. |
| `change_type` | VARCHAR | none | `new`, `changed`, `removed` | `new`: a history row started at this snapshot. `removed`: a row ended with no new row. `changed`: both. The project history has no deletion rule, so a project dropped from the register is not reported as `removed`, and `removed` does not occur in practice. A project dropped from the register keeps its last history row as current. |
| `changed_columns` | VARCHAR | none | empty string, or comma-separated names (no spaces) from `is_revoked`, `proponent`, `agent`, `method`, `method_type`, `contract_id`, `contracted_on`, `crediting_period_end`, `permanence_period`, `permanence_start`, `permanence_finish`, `project_suppressors` | The tracked fields whose values differ. Empty for `new` and `removed`. |
| `as_of` | DATE | date | latest register snapshot date | Snapshot the changes are measured at. |
| `method` | VARCHAR | none | free text | Method title of the new row, or of the ended row for a removed project. |
| `proponent` | VARCHAR | none | free text | Proponent, taken the same way. |
| `is_revoked` | BOOLEAN | none | true, false | Revoked flag, taken the same way. |

### `changes.json`

- File: `changes-<sha8>.json`. Manifest key `changes.json`.
- Format: JSON array. Grain: one record per project whose history started or ended at the latest snapshot. There is no geometry.
- Source: the same query as `changes.parquet`, with the same rows in the same order.
- Gate: CER ACCU Scheme project register.

The records have the same eight fields as `changes.parquet`, with the same meanings and allowed values, in JSON types.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | string | none | register Project ID | Key of the project. |
| `project_name` | string or null | none | free text | Name in the latest snapshot. Null for a removed project. |
| `change_type` | string | none | `new`, `changed`, `removed` | Kind of change at the latest snapshot. |
| `changed_columns` | string | none | empty string, or comma-separated tracked field names | The tracked fields whose values differ. Empty for `new` and `removed`. |
| `as_of` | string | date | `YYYY-MM-DD` | Snapshot the changes are measured at. |
| `method` | string or null | none | free text | Method title of the new row, or of the ended row for a removed project. |
| `proponent` | string or null | none | free text | Proponent, taken the same way. |
| `is_revoked` | boolean | none | true, false | Revoked flag, taken the same way. |

### `issuance.parquet`

- File: `issuance-<sha8>.parquet`. Manifest key `issuance.parquet`.
- Format: Parquet. Grain: one row per project, unit type and financial year, including zeros. There is no geometry.
- Source: `marts.fct_issuance`, ordered by `project_id`, `unit_type`, `fy_start_year`.
- Gate: CER ACCU Scheme project register.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `issuance_sk` | VARCHAR | none | 32 hex characters | Surrogate key (hash of project, unit type and financial year). Unique. |
| `project_id` | VARCHAR | none | register Project ID | Project. |
| `unit_type` | VARCHAR | none | `KACCU`, `NKACCU` | The register's two unit types, from its `KACCUs` and `NKACCUs` columns. |
| `financial_year` | VARCHAR | none | `YYYY/YY`, from `2012/13` to `2026/27` | Financial year label. |
| `fy_start_year` | INTEGER | year | 2012 to 2026 | Calendar year in which the financial year starts. |
| `units_issued` | BIGINT | units | 0 or more | Units issued in that financial year. A blank or non-numeric register cell is 0. |
| `as_of` | DATE | date | latest register snapshot date | Snapshot the figures come from. |

### `issuance.json`

- File: `issuance-<sha8>.json`. Manifest key `issuance.json`.
- Format: JSON array. Grain: one record per project, unit type and financial year, including zeros. There is no geometry.
- Source: `marts.fct_issuance`, five columns, in the same order as `issuance.parquet`.
- Gate: CER ACCU Scheme project register.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | string | none | register Project ID | Project. |
| `unit_type` | string | none | `KACCU`, `NKACCU` | Unit type. |
| `financial_year` | string | none | `YYYY/YY`, `2012/13` to `2026/27` | Financial year label. |
| `fy_start_year` | integer | year | 2012 to 2026 | Calendar year in which the financial year starts. |
| `units_issued` | integer | units | 0 or more | Units issued in that financial year. |

### `summary.json`

- File: `summary-<sha8>.json`. Manifest key `summary.json`.
- Format: JSON object. Grain: one document, so `rows` is 1. There is no geometry.
- Source: counts over `marts.dim_project`, `staging.stg_project_state` and `marts.fct_issuance`.
- Gate: CER ACCU Scheme project register.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `as_of` | string | date | `YYYY-MM-DD` | Latest register snapshot date. |
| `projects` | integer | count | 0 or more | Distinct projects with a current history row. |
| `wa_projects` | integer | count | 0 or more | Of those, projects whose `project_location` lists Western Australia (a project in several states counts once). |
| `issuance.total_units` | integer | units | 0 or more | Sum of `units_issued` over every project, unit type and financial year. |
| `issuance.by_unit_type` | object | units | keys `KACCU`, `NKACCU`; integer values | The same sum split by unit type. |
| `issuance.projects_with_issuance` | integer | count | 0 or more | Distinct projects with rows in the issuance table. Every project has rows, with zeros for blank cells, so projects with 0 units are counted. |

## Vegetation trend files

### `trend.parquet`

- File: `trend-<sha8>.parquet`. Manifest key `trend.parquet`.
- Format: Parquet. Grain: one row per project and year. There is no geometry.
- CRS: the NDVI grid is EPSG:3577 at 10 m, recorded in `crs` and `resolution_m` on every row and in the manifest entry.
- Source: `marts.fct_vegetation_trend`, ordered by `project_id`, `year`. Project-years that failed in the Sentinel-2 run are not in the mart. Rows with `extent` `cea` are left out while the CEA source is not marked redistributable.
- Gate: ACCU Scheme project areas, DEA Sentinel-2 ARD. Manifest extras: `crs`, `resolution_m`, `resolution_unit`, `withheld_cea_rows`.

Which projects are measured is set by the Sentinel-2 run, not by this file. The run's default subset in `s2_trend.py` is Western Australian projects with a polygon whose method family is environmental plantings, plantation forestry or other vegetation.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | VARCHAR | none | register Project ID | Project. With `year` it is unique. |
| `year` | INTEGER | calendar year | 2017 to 2026 | Year of the 1 August to 31 October window. |
| `extent` | VARCHAR | none | `cea`, `project_area` | Geometry the pixels were masked to: the project's Carbon Estimation Area polygons, or the project area polygon where it has none. |
| `load_units` | INTEGER | count | 1 or more | Raster loads pooled into the row. |
| `ndvi_median` | DOUBLE | NDVI, unitless | about -1 to 1 | Median over the valid pixels of each pixel's median NDVI in the window. |
| `ndvi_mean` | DOUBLE | NDVI, unitless | about -1 to 1 | Mean over the same pixels. |
| `valid_fraction` | DOUBLE | fraction | 0 to 1 | `valid_pixels` divided by `pixel_count`. |
| `pixel_count` | BIGINT | pixels (10 m) | 0 or more | Pixels inside the extent. |
| `valid_pixels` | BIGINT | pixels (10 m) | 0 or more | Pixels with a median, which needs at least 3 clear observations at the pixel. |
| `observation_count` | INTEGER | count | 0 or more | Distinct acquisition times (clear Sentinel-2 observations) over the loads. |
| `item_ids` | VARCHAR | none | comma-separated identifiers | Sentinel-2 scenes used. |
| `crs` | VARCHAR | none | `EPSG:3577` | Operation CRS of the grid. |
| `resolution_m` | DOUBLE | metre | `10.0` | Grid cell size. |
| `window_start` | DATE | date | `YYYY-08-01` | First day of the window. |
| `window_end` | DATE | date | `YYYY-10-31` | Last day of the window. |
| `run_at` | TIMESTAMP | UTC time | timestamp | When the Sentinel-2 run wrote the row. |
| `baseline_available` | BOOLEAN | none | true, false | True when the project's registration year is 2017 or later. False when it was registered before 2017 or the registration year is unknown. |

### `trend-by-project.json`

- File: `trend-by-project-<sha8>.json`. Manifest key `trend-by-project.json`.
- Format: JSON object. Grain: one key per project, each holding an array of yearly points sorted by year. `rows` is the number of projects. There is no geometry.
- CRS: EPSG:3577 at 10 m, repeated on every point and in the manifest entry.
- Source: `marts.fct_vegetation_trend`, 12 columns, with `project_id` as the key. The same withholding rule as `trend.parquet`.
- Gate: ACCU Scheme project areas, DEA Sentinel-2 ARD. Manifest extras: `crs`, `resolution_m`, `resolution_unit`, `withheld_cea_rows`.

Each point has these fields. They have the same meanings as the columns of the same name in `trend.parquet`. The file leaves out `load_units`, `valid_pixels`, `item_ids`, `run_at` and `baseline_available`.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `year` | integer | calendar year | 2017 to 2026 | Year of the window. |
| `extent` | string | none | `cea`, `project_area` | Geometry the pixels were masked to. |
| `ndvi_median` | number | NDVI, unitless | about -1 to 1 | Median NDVI. |
| `ndvi_mean` | number | NDVI, unitless | about -1 to 1 | Mean NDVI. |
| `valid_fraction` | number | fraction | 0 to 1 | Share of pixels that were valid. |
| `observation_count` | integer | count | 0 or more | Clear observations in the window. |
| `pixel_count` | integer | pixels (10 m) | 0 or more | Pixels inside the extent. |
| `crs` | string | none | `EPSG:3577` | Operation CRS. |
| `resolution_m` | number | metre | `10.0` | Grid cell size. |
| `window_start` | string | date | `YYYY-08-01` | First day of the window. |
| `window_end` | string | date | `YYYY-10-31` | Last day of the window. |

## Project geometry files

### `project-areas.geojson`

- File: `project-areas-<sha8>.geojson`. Manifest key `project-areas.geojson`.
- Format: GeoJSON FeatureCollection. Grain: one feature per current Western Australian project that has a polygon, ordered by `project_id`. Geometry type Polygon or MultiPolygon: the project's parcels dissolved into one feature.
- CRS: EPSG:4326, simplified and transformed as described under Conventions. Manifest extras: `source_crs`, `target_crs`, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs`, `boundaries_as_of`.
- Source: curated boundaries (`curated/boundaries`, EPSG:7844) joined to `marts.fct_project_area`, `marts.dim_project`, `marts.fct_register_changes` and `marts.fct_vegetation_summary`. A project with no polygon is left out.
- Gate: ACCU Scheme project areas, CER ACCU Scheme project register.

The file covers every Western Australian project that has a polygon, not only the projects whose vegetation is measured. A project that is not measured has `trend_class` `not_tested` and 0 fitted years.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | string | none | register Project ID | Project. |
| `name` | string | none | free text | Project name in the latest register snapshot. |
| `method_family` | string or null | none | `HIR`, `savanna`, `soil carbon`, `plantation forestry`, `environmental plantings`, `other vegetation`, `other`; null when the register gives the project no method | Family derived from the method title. `other vegetation` is a Vegetation method type outside the named families. |
| `changed` | boolean | none | true, false | True when the project is in this month's changes (`new`, `changed` or `removed`). |
| `trend_class` | string | none | `rising`, `falling`, `no_clear_trend`, `not_tested` | Trend class of the annual median NDVI from the registration year on. See Trend classes. `not_tested` also covers a project with no measured years. |
| `slope_per_year` | number or null | NDVI per year | any sign | Theil-Sen slope of the annual median NDVI over the fitted years. Null with fewer than 2 fitted years (the years from the registration year on with enough observations), with no measured years, or when CEA-masked rows are withheld. |
| `mk_p_value` | number or null | none | 0 to 1 | Two-sided Mann-Kendall p over the fitted years. Null with fewer than 4 fitted years, with no measured years, or when CEA-masked rows are withheld. It is 1.0 when the Mann-Kendall statistic is 0. |
| `fitted_years` | integer or null | years | 0 or more | Years used by the slope and the test. 0 with no measured years. Null when CEA-masked rows are withheld. |

### `cea.geojson`

- File: `cea-<sha8>.geojson`. Manifest key `cea.geojson`. Optional.
- Format: GeoJSON FeatureCollection. Grain: one feature per curated Carbon Estimation Area polygon of the current Western Australian projects, ordered by `project_id` and polygon index. Geometry type Polygon or MultiPolygon. A Carbon Estimation Area is a sub-polygon of a project area that the project credits.
- CRS: EPSG:4326, simplified and transformed as under Conventions. Manifest extras: `source_crs`, `target_crs`, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs`, `cea_as_of`.
- Source: `curated/cea.parquet` (EPSG:7844). The project list is the one used for `project-areas.geojson`.
- Gate: CER Carbon Estimation Area zips (WA plantings subset). When the row is not true the file is not written and nothing is recorded in the manifest.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `project_id` | string | none | register Project ID | Project the polygon belongs to. The source has no polygon identifier, so this is the only property. |

## WA offsets files

These files describe the offsets in the Western Australian Offsets Register (layer DWER-078). A current offset is one present in the latest offsets snapshot (`offsets_as_of` in the manifest entry). The register's free-text and party fields are never published: proponent, delivery agent, security and governance arrangements, rationale, offset conditions, offset and project location text, the offset's own project name and project number, and the decision number. The `project_name` in `offset-overlap` is the ACCU project's name, not an offset project's name.

Every offsets entry carries `offsets_as_of`, `source_crs` (`EPSG:7844`), `target_crs` (`EPSG:4326`), `area_crs` (`EPSG:3577`), `area_unit` (`ha`), `licence` (`CC BY-NC 4.0`) and `attribution`. The five files are written together or not at all.

### `offsets-<sha8>.geojson`

- File: `offsets-<sha8>.geojson`. Manifest key `offsets`. Optional.
- Format: GeoJSON FeatureCollection. Grain: one feature per current offset that has a curated polygon, in numeric order of `offset_id` (all-digit ids first, then others as text). Geometry type Polygon or MultiPolygon: the offset's polygons dissolved.
- CRS: EPSG:4326, simplified and transformed as under Conventions. Areas are in EPSG:3577, in hectares. Manifest extras: the common offsets fields, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs`, `fund_only_offsets`.
- Source: `marts.fct_offset_vegetation_summary`, `marts.fct_offset_area` (at `offsets_as_of`) and `marts.fct_offset_surroundings`, with the curated offsets geometry.
- Gate: WA Offsets Register - Offsets (DWER-078), DEA Sentinel-2 ARD.

`fund_only_offsets` counts current offsets that have no curated polygon and so are not in the file. Offsets whose only type is Offset funds are the expected members. The count includes any other current offset with no polygon, and does not include an offset dropped because its simplified geometry was empty.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `offset_id` | string | none | register offset identifier (`o_id`) | Key of the offset. Stable across snapshots. |
| `offset_type` | string or null | none | comma-separated tokens; known tokens are `Land acquisition`, `Rehabilitation`, `Onground management`, `Restoration`, `Offset funds`, `Other`, `Research` | Offset type text with the register's wrapping quotes removed. Null when blank. |
| `statutory_part` | string or null | none | `Part IV`, `Part V`; null when neither is stated | Part of the Environmental Protection Act the decision was made under, read from the statutory process text. |
| `offset_bioregions` | string or null | none | comma-separated bioregion names, null when blank | Bioregions of the offset. Commas inside a bioregion name are kept. |
| `stated_area_ha` | number or null | hectare | 0 or more | Area the register states for the offset. Null when blank or not numeric. |
| `computed_area_ha` | number or null | hectare | 0 or more | Area of the repaired, dissolved offset geometry measured in EPSG:3577. It need not equal `stated_area_ha`. |
| `decision_year` | integer or null | calendar year | null when there is no decision date or the date is the placeholder 2100-01-01 | Year of the decision date. |
| `trend_class` | string | none | `rising`, `falling`, `no_clear_trend`, `not_tested` | NDVI trend of the site from the decision year on. See Trend classes. |
| `slope_per_year` | number or null | NDVI per year | any sign | Theil-Sen slope of the annual median NDVI over the fitted years. Null when fewer than 2 years remain. |
| `mk_p_value` | number or null | none | 0 to 1 | Two-sided Mann-Kendall p over the fitted years. Null with fewer than 4 fitted years. 1.0 when the statistic is 0. |
| `fitted_years` | integer | years | 0 or more | Years used by the slope and the test. |
| `is_small_site` | boolean or null | none | true, false, null | True when the largest pixel count over the offset's measured years is below 50 (10 m pixels). Null when the offset was not measured. |
| `surroundings_class` | string | none | `greener`, `browner`, `no_clear_difference`, `not_compared` | Comparison of the site with its surroundings, the 500 m ring (the offset polygon buffered by 500 m in EPSG:3577, minus every offset polygon). `greener`: the gap, site minus ring annual median NDVI, has a rising trend (p below 0.10). `browner`: the gap has a falling trend. `no_clear_difference`: the test found neither. `not_compared`: see `surroundings_reason`. |
| `surroundings_reason` | string or null | none | `no_ring`, `ring_mostly_water`, `too_few_years`; null when compared | Why the offset was not compared. `no_ring`: no ring result or land fraction. `ring_mostly_water`: the ring's land fraction is under 0.9, or its yearly median NDVI is below 0 in at least half its years. `too_few_years`: fewer than 4 years, from the decision year on, where site and ring both have at least 3 clear observations. |
| `surroundings_slope` | number or null | NDVI per year | any sign; null when not compared | Theil-Sen slope of the site minus ring gap. |
| `surroundings_p` | number or null | none | 0 to 1; null when not compared | Two-sided Mann-Kendall p of the gap. |
| `surroundings_ring_class` | string or null | none | `rising`, `falling`, `no_clear_trend`; null when not compared | The ring's own NDVI trend over the same compared years, by the same rule as `trend_class`. Read with `trend_class` it says which side moved. It gives the direction of each side, not the cause. |

### `offset-points-<sha8>.geojson`

- File: `offset-points-<sha8>.geojson`. Manifest key `offset-points`. Optional.
- Format: GeoJSON FeatureCollection. Grain: one Point per offset in `offsets`, in the same order.
- CRS: EPSG:4326, longitude then latitude, rounded to 0.000001 degree. Manifest extras: the common offsets fields, `transformation`, `point_method`.
- Source: `marts.fct_offset_vegetation_summary` and the stored, unsimplified EPSG:7844 polygon. The point is the polygon's point on surface, so it lies inside the polygon, transformed once to EPSG:4326. The unrounded point is kept when rounding would move it off the stored polygon.
- Gate: WA Offsets Register - Offsets (DWER-078), DEA Sentinel-2 ARD.

The offsets page draws the points at wide zoom so small sites show. An offset whose simplified polygon is empty after rounding is left out of both `offsets` and this file.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `offset_id` | string | none | register offset identifier | Offset. |
| `trend_class` | string | none | `rising`, `falling`, `no_clear_trend`, `not_tested` | The same value as in `offsets`. |

### `offset-trend-<sha8>.json`

- File: `offset-trend-<sha8>.json`. Manifest key `offset-trend`. Optional.
- Format: JSON array. Grain: one record per offset and year, ordered by `offset_id` (as text) and `year`. There is no geometry.
- CRS: NDVI grid EPSG:3577 at 10 m, recorded once in the manifest entry (`crs`, `resolution_m`, `resolution_unit`, `window_start`, `window_end`) together with the common offsets fields.
- Source: `marts.fct_offset_vegetation_trend`, with the ring series from `marts.fct_offset_ring_trend` and the comparison class from `marts.fct_offset_surroundings`. Only measured years are present. A failed offset-year is not.
- Gate: WA Offsets Register - Offsets (DWER-078), DEA Sentinel-2 ARD.

The file lists every measured year, including years before the decision year and years with fewer than 3 clear observations. Those years are not fitted. A reader that wants the fitted years applies the rule in Trend classes.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `offset_id` | string | none | register offset identifier | Offset. |
| `year` | integer | calendar year | 2017 to 2026 | Year of the 1 August to 31 October window. |
| `ndvi_median` | number or null | NDVI, unitless | about -1 to 1 | Median NDVI of the site's pooled valid pixels. Null when no pixel was valid. |
| `valid_fraction` | number | fraction | 0 to 1 | Share of the offset's pixels that were valid. |
| `observation_count` | integer | count | 0 or more | Clear Sentinel-2 observations in the window. |
| `ring_ndvi_median` | number or null | NDVI, unitless | about -1 to 1 | Median NDVI of the 500 m ring in the same year. Null when the offset was not compared with its surroundings, or the ring has no result for that year. |

### `offset-overlap-<sha8>.json`

- File: `offset-overlap-<sha8>.json`. Manifest key `offset-overlap`. Optional.
- Format: JSON array. Grain: one record per pair of an offset polygon and an ACCU project polygon that share positive area, ordered by `offset_id` and `project_id` (as text). There is no geometry. The file states shared area and no other relationship between the two.
- CRS: areas measured in EPSG:3577, in hectares, on the latest curated offsets geometry and the latest curated project-area boundaries. Manifest extras: the common offsets fields.
- Source: `marts.fct_offset_accu_overlap`.
- Gate: WA Offsets Register - Offsets (DWER-078), CER ACCU Scheme project register, ACCU Scheme project areas. `touches_cea` is read from the curated CEA file, which the CEA source row governs. While that row is false or missing, the file is still written and every row has `touches_cea` null (the column and all rows are kept), stdout prints `offset-overlap: N touches_cea value(s) withheld (the CEA source row is not redistributable)`, and the manifest entry gains `withheld_touches_cea_rows` (the number of non-null values nulled). The key is absent when the CEA row is true. The export is not refused in the false case, as for CEA-extent trend rows.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `offset_id` | string | none | register offset identifier | Offset. |
| `project_id` | string | none | register Project ID | ACCU project whose polygon overlaps the offset. |
| `project_name` | string or null | none | free text | ACCU project name from the project-area boundaries snapshot. Null when the project is not in it. |
| `overlap_ha` | number | hectare | above 0 | Area shared by the two polygons. |
| `share_of_offset` | number | fraction | 0 to 1 | `overlap_ha` divided by the offset's area. |
| `share_of_project` | number | fraction | 0 to 1 | `overlap_ha` divided by the project polygon's area. |
| `touches_cea` | boolean or null | none | true, false, null | True when any of the shared area lies inside the project's Carbon Estimation Areas (the part inside is above 0 ha), false when none does. Null when there is no curated CEA file or the project has no CEA polygon. Null on every row while the CEA source row in `data/SOURCES.md` is not true. |
| `is_sliver` | boolean | none | true, false | True when `overlap_ha` is below 0.01 (one 10 m pixel). Slivers are kept. |

### `offset-trend-sensitivity-<sha8>.json`

- File: `offset-trend-sensitivity-<sha8>.json`. Manifest key `offset-trend-sensitivity`. Optional.
- Format: JSON array. Grain: one record per method, parameter and trend class, ordered by `method`, `parameter` and `trend_class`, 28 records. There is no geometry.
- Source: `marts.fct_offset_trend_sensitivity`. It shows how the counts of offsets in each class move with the method settings. Manifest extras: the common offsets fields.
- Gate: WA Offsets Register - Offsets (DWER-078), DEA Sentinel-2 ARD.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `method` | string | none | `mann_kendall`, `slope_cutoff` | `mann_kendall` re-classes the offsets by the current rule at each alpha. `slope_cutoff` applies the earlier slope-only rule at each cut-off. |
| `parameter` | number | alpha, or NDVI per year | `mann_kendall`: 0.05, 0.1, 0.2. `slope_cutoff`: 0.003, 0.005, 0.0075, 0.01 | The Mann-Kendall significance level, or the slope cut-off. |
| `trend_class` | string | none | `mann_kendall`: `rising`, `falling`, `no_clear_trend`, `not_tested`. `slope_cutoff`: `rising`, `falling`, `flat`, `none` | Class under that method and parameter. `flat` is a slope within the cut-off. `none` is fewer than 2 usable years. |
| `offset_count` | integer | count | 0 or more | Current offsets in the class. 0 when no offset is. |

### `wa-boundary-<sha8>.geojson`

- File: `wa-boundary-<sha8>.geojson`. Manifest key `wa-boundary`. Optional.
- Format: GeoJSON FeatureCollection. Grain: one feature, the Western Australia polygon. Geometry type Polygon or MultiPolygon.
- CRS: EPSG:4326, simplified and transformed as under Conventions. Manifest extras: `source_crs`, `target_crs`, `transformation`, `simplify_tolerance`, `simplify_unit`, `simplify_crs`, `boundary_as_of`, `licence` (`CC BY 4.0`), `attribution`.
- Source: the newest raw ABS snapshot (`raw/abs-states/<as_of>/wa-boundary.json`, EPSG:7844), the ASGS 2021 States and Territories layer (generalised), state code 5. The snapshot is fetched by hand, not by the monthly run.
- Gate: ABS ASGS 2021 states (generalised). Skipped on its own, with `skipped.wa-boundary`, when the row is not true or no snapshot exists.

| Field | Type | Units | Allowed values | Meaning |
| --- | --- | --- | --- | --- |
| `state_code` | string | none | `5` | ABS state code for Western Australia. |
| `state_name` | string | none | `Western Australia` | State name. |

## Local-only outputs

These are not published. The export never reads them and nothing here appears in the manifest.

- Offsets GeoPackage. `accu-tracker offsets gpkg` writes `<data root>/reports/offsets/offsets-<as_of>.gpkg` for viewing the offsets in a desktop GIS. Layer `offsets` holds one MultiPolygon per current offset in EPSG:7844, with areas in hectares measured in EPSG:3577, and the fields `offset_id`, `project_number`, `project_name`, `proponent`, `statutory_part`, `offset_type`, `condition_status`, `decision_date`, `stated_area_ha`, `computed_area_ha`, `polygon_count`, `offset_bioregions`, `slope_per_year`, `trend_class`, `n_years`, `mean_before`, `mean_after`, `pixel_count`, `is_small_site`, `no_trend_reason` and `as_of`. An offset with no curated polygon keeps a null geometry, and fund-only offsets are included. Layer `offset_accu_overlap` is `marts.fct_offset_accu_overlap` as a table without geometry. Layer `about` holds key and value rows for the source, licence, CRS pair, units, NDVI window and years, trend method and snapshot date. It carries fields that the published offsets files withhold (`project_number`, `project_name`, `proponent`), which is why it is never written under `reports/export/`.
- Notebook outputs. The notebooks write CSV files (for example `v1-*.csv` and `v5-*.csv`) to `outputs/`, or to the folder in `ACCU_TRACKER_OUTPUTS`. The same folder holds GeoPackages and QGIS project files made for local review. It is not tracked in git. Each notebook describes its own columns.
- The warehouse and curated files. `curated/accu.duckdb` and the Parquet files under `curated/` (boundaries, CEA, offsets geometry, vegetation results) are inputs to the export. They hold more fields than the published files, including the withheld offsets fields.
