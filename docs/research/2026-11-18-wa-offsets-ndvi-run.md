# WA offsets NDVI run

> Note, 2026-12-07: the trend rule in this note (a 0.005 NDVI per year slope threshold, classes flat, rising, falling and none) was superseded. The current rule is a Mann-Kendall test at alpha 0.10 on at least 4 fitted years with a Theil-Sen slope, giving rising, falling, no_clear_trend and not_tested (see `docs/method.md`, section "Fitted years and slope" and the trend class table). The counts and the 0.005 rule below are kept as the record of the 2026-11-18 run.

Results of the Sentinel-2 NDVI run over the 553 measured WA environmental offsets, 2017 to 2026, for story st-0c64 (design `docs/plans/2026-11-15-offsets-register-design.md`). The run and a retry of 15 failed offset-years were made on the host `luminosity` between 2026-11-16 and 2026-11-18, and the figures were read from the logs, the curated parquet and the DuckDB file there, read-only. This note holds counts and distributions only. No register row, offset name, proponent or location is copied here. Offset identifiers appear only in the retried-offset line and the failed-years line. The raw data and the curated files stay on `luminosity`.

## Summary

- The pre-run estimate was 866.06 GB (decimal; the CLI printed it as 806.6 in binary units) for 553 offsets in 756 load units. The main run read 869,168,606,025 bytes (1.004 times the estimate). With the retry the total was 870,008,244,277 bytes (1.003 times the estimate including the retry's own 0.92 GB).
- 5,530 offset-years were written (553 offsets by 10 years). 5,505 were ok before the retry and 5,520 after it. The only failures left are the 10 years of one offset, all `no_valid_pixels`.
- `marts.fct_offset_vegetation_summary` has 557 rows: trend class flat 240, rising 168, falling 103, none 46. 41 offsets are small sites (fewer than 50 pixels).
- The window of 1 August to 31 October suits the south-west. 9 measured offsets sit in the bioregions this note groups as northern or arid, and their results should be read with that window in mind.
- Peak scope memory was 1.49 GiB (stage A), 2.30 GiB (stage B) and 7.80 GiB (stage C), each under its limit. No process was killed.
- The run took 35 h 12 m 30 s. Nothing was exported or uploaded.

## Bytes

The pre-run estimate came from `accu-tracker` budget estimation (`accu_tracker.budget.estimate`) at 25 observations per window over 10 years: 866.06 GB (decimal) for 553 offsets and 756 load units. Estimates in this note are decimal GB taken from the byte reports. The cap for the run was 1.5e12 bytes measured and 1.65e12 bytes received by the host.

| Stage | Offsets | Load units | Estimate (GB) | Measured (bytes) | Measured over estimate |
| --- | --- | --- | --- | --- | --- |
| A | 545 | 728 | 317.19 | 154,524,019,268 | 0.487 |
| B | 7 | 27 | 114.36 | 149,321,377,396 | 1.306 |
| C (offset 7070) | 1 | 1 | 434.50 | 565,323,209,361 | 1.301 |
| Main run total | 553 | 756 | 866.06 | 869,168,606,025 | 1.004 |
| Retry (10 offsets, 15 offset-years) | 10 | | 0.92 | 839,638,252 | 0.915 |
| Run plus retry | | | 866.98 | 870,008,244,277 | 1.003 |

Stage A ran one call per offset. Stages B and C ran one call per offset-year.

The host received 1,076,459,424,825 bytes over the run window, 1.24 times the measured figure. The watcher counts all traffic on the host network interface, so it includes everything the host received and not only the Sentinel-2 reads. The received figure stayed under its cap.

The estimates above are the sums of the `estimated_bytes` column in the per-call byte reports, which use the same fixed 25 observations per window as the pre-run estimate (`--observations` is passed to the metering). The 806.6 GB the CLI printed before the run is the same 866.06 GB in the CLI's binary units (`budget.format_bytes` divides by 1024 and labels the result GB). Stage A measured under half its estimate, and the chunked stages B and C measured about 1.3 times theirs.

## Offset-years

The curated `offset_vegetation_trend.parquet` has 5,530 rows (553 offsets by 10 years, 2017 to 2026, 553 rows for each year) both before and after the retry.

| Item | Before the retry | After the retry |
| --- | --- | --- |
| Rows | 5,530 | 5,530 |
| Distinct offsets | 553 | 553 |
| Status ok | 5,505 rows (552 offsets) | 5,520 rows (552 offsets) |
| Status failed | 25 rows (11 offsets) | 10 rows (1 offset) |
| Failed, APIError | 15 rows (10 offsets) | 0 |
| Failed, no_valid_pixels | 10 rows (1 offset) | 10 rows (1 offset) |

The 15 APIError rows were rerun with `--retry-failed` on 10 offsets, and all cleared. The offsets and years were 3538 (2023), 3801 (2020), 4033 (2018), 4232 (2026), 4281 (2026), 4379 (2022), 5177 (2022), 8477 (2021 to 2026), 9328 (2025) and 9392 (2024).

Failed years left after the retry: offset 7056, all ten years 2017 to 2026, `no_valid_pixels`, in two load units. This was expected.

`marts.fct_offset_vegetation_trend` holds the ok rows only: 5,520 rows over 552 offsets.

## Distributions

`marts.fct_offset_vegetation_summary` has 557 rows, one per current offset in `marts.dim_offset`. 553 offsets were attempted and 552 have ok NDVI years. The other 5 are the 4 fund-only offsets, which were not measured, and offset 7056, which was measured but had no valid pixels.

Rules, from `dbt/models/marts/fct_offset_vegetation_summary.sql`:

- The trend threshold is 0.005 NDVI per year. A slope above it is `rising`, a slope below its negative is `falling`, and anything else is `flat`.
- The trend class is `none` when an offset has fewer than 2 years.
- The minimum pixel count is 50. An offset is a small site when `pixel_count` is under 50.

| trend_class | Offsets |
| --- | --- |
| flat | 240 |
| rising | 168 |
| falling | 103 |
| none | 46 |
| Total | 557 |

| no_trend_reason | Offsets |
| --- | --- |
| null (has a trend class) | 511 |
| too_few_years | 41 |
| fund_only | 4 |
| no_valid_pixels | 1 |

The 46 offsets with trend class none are 41 too_few_years, 4 fund_only and 1 no_valid_pixels. The 511 offsets with a trend are 240 flat, 168 rising and 103 falling.

| is_small_site | Offsets |
| --- | --- |
| true | 41 |
| false | 511 |
| null | 5 |

The 5 nulls are the offsets with no pixel count (the 4 fund-only offsets and offset 7056). Small sites by trend class:

| trend_class | Small sites | Not small |
| --- | --- | --- |
| falling | 10 | 93 |
| flat | 11 | 229 |
| rising | 19 | 149 |
| none | 1 | 40 |
| Total | 41 | 511 |

The 41 small sites and the 41 `too_few_years` offsets are equal in number by coincidence and are not the same set. Only 1 small site has trend class none.

## Bioregion

The field is `offset_bioregions`, the register's own `o_bioreg`. It can hold several comma-separated values. The names match IBRA regions, with one marine IMCRA province, but nothing in the repo defines the scheme, so this note does not claim one. The source stores each value with literal single quotes around it, and 3 blank values are the two-character string `''` and not null. The quotes are stripped in the table below. Filed separately as st-608a and not fixed here.

| Bioregion value | All 557 | With NDVI rows (552) |
| --- | --- | --- |
| Swan Coastal Plain | 271 | 271 |
| Avon Wheatbelt | 112 | 111 |
| Jarrah Forest | 95 | 94 |
| Warren | 20 | 20 |
| Esperance Plains | 18 | 18 |
| Geraldton Sandplains | 17 | 17 |
| Pilbara | 4 | 1 |
| Mallee | 4 | 4 |
| (blank) | 3 | 3 |
| Avon Wheatbelt, Mallee | 2 | 2 |
| Dampierland | 2 | 2 |
| Coolgardie | 2 | 2 |
| Esperance Plains, Mallee | 2 | 2 |
| Murchison | 2 | 2 |
| Victoria Bonaparte | 1 | 1 |
| Northwest IMCRA Province | 1 | 1 |
| Swan Coastal Plain, Warren | 1 | 1 |
| Total | 557 | 552 |

The 5 offsets outside the 552 are Pilbara 3, Avon Wheatbelt 1 and Jarrah Forest 1. 5 offsets carry more than one bioregion. Counted by membership over all 557, Swan Coastal Plain is 272, Avon Wheatbelt 114, Esperance Plains 20, Mallee 8 and Warren 21, which equal the counts in the design document, so the register's bioregion mix has not changed.

## Window limitation

Every offset is measured in the single window of 1 August to 31 October, the window of the ACCU run. That window suits the south-west, where almost all offsets are, and falls in the dry season for the few northern and arid offsets (design document, lines 22, 38 and 99).

No repo file defines which bioregions are northern or arid. This note uses its own grouping: northern or arid means Pilbara, Dampierland, Victoria Bonaparte, Northwest IMCRA Province, Murchison and Coolgardie. The grouping is this note's own choice and not a repo definition. By the 552 column, the measured offsets in it are Pilbara 1, Dampierland 2, Victoria Bonaparte 1, Northwest IMCRA Province 1, Murchison 2 and Coolgardie 2, 9 in total. The other 3 Pilbara offsets have no NDVI rows.

Mallee, Esperance Plains, Avon Wheatbelt, Geraldton Sandplains, Jarrah Forest, Warren and Swan Coastal Plain are treated as south-west or south-coast for this note. The 3 offsets with a blank bioregion are not classified.

Results for the northern and arid offsets should be read with that window in mind.

## Checksums

`curated/vegetation_trend.parquet` (the ACCU table) was not changed by the run or the retry. Its sha256 was recorded before the run, after the run and after the retry, and all three are equal:

`588cd850b9e9c6fdf9d57b65ef785c36ee8302b4610eadaefbee430e88bd9bdf`

`curated/offset_vegetation_trend.parquet` sha256, before the retry: `fd2cf88f` (8-character prefix as recorded). After the retry: `f2b3281b2c8205cb79a6dc4672fdf64000bc2130d640c9a57bfd4bc79a3cab4a`.

## Memory

Peak is the largest `memory.peak` of the scope in each stage. No process was OOM-killed, and the logs hold no ABNORMAL or Killed line and no step exit with a nonzero code.

| Stage | Scope MemoryMax | Calls | Max peak (bytes) | Max peak (GiB) |
| --- | --- | --- | --- | --- |
| A | 4G | 545 | 1,601,470,464 | 1.49 |
| B | 4G | 70 | 2,473,185,280 | 2.30 |
| C | 8G | 10 | 8,374,157,312 | 7.80 |
| Retry | 4G | 1 | 545,619,968 | 0.51 |

Stage C peaked at 97.5 percent of its limit and did not reach it. Across the whole run, the watcher's highest current figure was 7,946,153,984 bytes (7.40 GiB).

## Timing

Times are AEDT as written in the logs.

| Event | Time |
| --- | --- |
| RUN START | 2026-11-16 23:00:25 |
| Stage A | to 2026-11-17 11:54:09 (12 h 53 m 44 s) |
| Stage B | to 2026-11-17 17:16:56 (5 h 22 m 47 s) |
| Stage C | to 2026-11-18 10:12:53 (16 h 55 m 57 s) |
| RUN EXIT 0 | 2026-11-18 10:12:55 (35 h 12 m 30 s after the start) |
| after.sh (load, snapshot-offsets, dbt build tag offsets) | 10:12:56 to 10:13:48, exit 0 |
| Retry | 10:14:29 to 10:18:27 (about 4 minutes), exit 0 |

Stage settings: A used 8 threads and one call per offset, B and C each used 2 threads and one call per year.

The dbt build in after.sh finished with PASS=51 WARN=0 ERROR=0 SKIP=0 TOTAL=51 (1 snapshot, 8 table models, 42 data tests). The dbt build in the retry finished with the same counts. The retry also rebuilt the local-only offsets GeoPackage. `git status` was clean after the run and after the retry.

## Export check

- Nothing under `reports/export` is newer than the run start marker. The newest file there is `manifest.json`, written 2026-11-14 23:47:51, before the run.
- `manifest.json` has the keys as_of, files, format_version and generated_at, and a case-insensitive search for "offset" returns 0 matches. It names nothing offsets related.
- Nothing was exported or uploaded by this run.
