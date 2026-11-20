---
id: st-062f
title: Move the ACCU page to the significance trend classes
type: feature
epic: st-7690
priority: P3
depends_on: [st-26c2, st-832b]
touches: [README.md, dbt/dbt_project.yml, dbt/macros/mann_kendall.sql, dbt/models/marts/fct_offset_vegetation_summary.sql, dbt/models/marts/fct_vegetation_summary.sql, dbt/models/marts/schema.yml, dbt/seeds/make_offset_mann_kendall_null.py, dbt/seeds/mann_kendall_null.csv, dbt/seeds/schema.yml, dbt/tests/assert_mann_kendall_null_is_complete.sql, site/README.md, site/app.js, site/dashboard.js, site/style.css, src/accu_tracker/export.py, src/accu_tracker/trend_class_counts.py, tests/test_dbt_vegetation_trend_class.py, tests/test_export.py, tests/test_offset_mann_kendall_seed.py, tests/test_site.py, tests/test_trend_class_counts.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-20
---
## Description

Follow-up to the offsets page v2 epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 5). The ACCU page (`site/index.html`, `site/dashboard.js`) still classes vegetation trends by the fixed slope cut-off, while the offsets page moves to Mann-Kendall significance classes (story 2). Move the ACCU vegetation trend classes to the same rule so the two pages mean the same thing by rising and falling.

Reuse story 2's Mann-Kendall macro or seed in the ACCU vegetation summary model (find it from `dbt/models/marts/fct_vegetation_trend.sql` and its summary), publish `mk_p_value` and `fitted_years` for projects, and update `site/dashboard.js` class keys, labels and legend and `tests/test_site.py` swatch tests. Colours follow story 6 of the v2 epic. Check the class counts before and after on the latest real export and record them in the story notes for Jarrod.

## Acceptance Criteria

- [ ] A test compares ACCU project `mk_p_value` with `scipy.stats.kendalltau` for fixture projects with at least 4 fitted years
- [ ] ACCU `trend_class` values are `rising`, `falling`, `no_clear_trend`, `not_tested` by the same rule; a test asserts it on the fixture
- [ ] `site/dashboard.js` legend shows the four labels; `tests/test_site.py` passes with updated swatch tests
- [ ] Story notes record the before and after class counts on the latest real export
- [ ] pytest -q passes

## Implementation Plan

## Verified facts (worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-062f, HEAD b576c85, both dependencies merged)

- ACCU trend classes are computed client-side in `site/dashboard.js` (`ndviSlope` least-squares slope on the exported series, `trendClass` with `TREND_THRESHOLD` 0.005 and `SLOPE_EPSILON` 1e-9, classes `rising/flat/falling/none`). Nothing in dbt or export.py publishes an ACCU class today.
- `dbt/models/marts/fct_vegetation_summary.sql` already has the fitted-year set (`post` CTE: `observation_count >= var('min_observations')`, `ndvi_median` not null, `year >= registration_year` or no registration year), the Theil-Sen slope (`ndvi_slope_per_year`) and `post_years`. It has no Mann-Kendall, no class.
- Mann-Kendall for offsets lives inline in `dbt/models/marts/fct_offset_vegetation_summary.sql` (CTEs `tie_groups`, `ties`, `mann_kendall`, `exact_p`, `p_values`), with macros `offset_normal_two_sided_p` and `offset_trend_class` in `dbt/macros/offset_trend.sql`, vars `offset_trend_alpha` (0.10) and `offset_trend_min_years` (4) in `dbt/dbt_project.yml`, and the seed `dbt/seeds/offset_mann_kendall_null.csv` (generator `dbt/seeds/make_offset_mann_kendall_null.py`, test `tests/test_offset_mann_kendall_seed.py`).
- Trap 1: the seed is tagged `offsets` (project-wide `seeds: +tags: ['offsets']`), and the monthly ACCU dbt build runs `--exclude tag:offsets`. An ACCU model that refs that seed would break the ACCU build. Several offsets tests also build `--select tag:offsets` from scratch and need the offsets seed to stay tagged. Plan: the ACCU model refs a second, untagged copy of the seed (`mann_kendall_null`); both copies come from the same generator; the Mann-Kendall SQL becomes one shared macro used by both models.
- Trap 2: `export.py` withholds CEA-masked trend rows from `trend-by-project.json` when the CEA source row is not `redistribute_public` true (currently true, but the gate has tests). A class published from `fct_vegetation_summary` is derived from those rows. While withholding, projects that have any CEA-masked trend row publish `not_tested` with null derived fields.
- Delivery of the class to the page: add `trend_class`, `slope_per_year`, `mk_p_value`, `fitted_years` to the `project-areas.geojson` feature properties (additive; `FORMAT_VERSION` unchanged). `dashboard.js` stops computing the class and reads it. An older export without the property shows `not_tested` for every project.
- The offsets page already has the colours and legend (st-832b): `site/offsets.js` `TREND_COLOURS`, `TREND_OUTLINES`, `TREND_LABELS`, `.swatch-offset-*` in `site/style.css`. The ACCU page copies them under its own `.swatch-*` class names.

## Steps

1. Batch 1, task t1 (dbt). New macro `dbt/macros/mann_kendall.sql` (`mann_kendall_p_values`), new untagged seed `mann_kendall_null` (same CSV as the offsets seed, written by the same generator), new singular test, `fct_vegetation_summary` gains `fitted_years`, `mk_p_value`, `trend_class`; the offsets summary is refactored onto the macro with identical output. Tests in `tests/test_dbt_vegetation_trend_class.py` and the existing seed test. What they prove: p-values equal `scipy.stats.kendalltau` on the fixture (all 5 fixture projects have 9 to 10 fitted years), the class follows the offsets rule on the fixture, edited series cover falling, no_clear_trend, ties and not_tested, the ACCU build selects the new seed and excludes the offsets seed, and the offsets suite is unchanged.
2. Batch 2, task t2 (export). `PROJECT_AREAS_QUERY` becomes a function of `withhold_cea`, joins `marts.fct_vegetation_summary`, and the four fields go into the project-areas feature properties. Tests in `tests/test_export.py`: exact property set, values equal the mart, CEA withholding behaviour.
3. Batch 2, task t3 (before and after counts script). `src/accu_tracker/trend_class_counts.py`, read-only, computes before (fixed slope cut-off, replicating the old page code) and after (Mann-Kendall rule, via scipy) from a DuckDB file or an export directory, with a before-to-after transition table. Tests in `tests/test_trend_class_counts.py`. It is not run on real data by the agent; the orchestrator runs it after merge and records the counts in the story notes.
4. Batch 3, task t4 (site). `site/dashboard.js`, `site/style.css`, `site/app.js`, `site/README.md`, `tests/test_site.py`: four classes, offsets colours, four-label legend, popup shows class, p-value, fitted years and Theil-Sen slope. Tests prove the keys, labels, colours, swatch CSS, legend counts from the exported fixture, and that the 0.005 cut-off and the least-squares slope are gone.
5. Close out per CLAUDE.md: `kit:verify` (ruff check, ruff format --check, mypy src, pytest -q, one command per line), then commit. Framework findings (`docs/research/framework-findings.md`): add a line only if a framework skill or practice was actually touched.

## Orchestrator after merge (acceptance criterion 4)

On a copy of the luminosity DuckDB (never the live file) or on the export directory: `python -m accu_tracker.trend_class_counts --duckdb <copy>/accu.duckdb` and/or `--export /mnt/data/accu-tracker/reports/export`. It prints before counts (rising, flat, falling, none), after counts (rising, falling, no_clear_trend, not_tested) and the transition table. Paste into the story notes.

## Implementation Notes

- 2026-11-20T05:32:49.767Z: build-flow wf_9f0ba4b0-c59 done: t1 shared Mann-Kendall macro (dbt/macros/mann_kendall.sql), untagged seed mann_kendall_null, fct_vegetation_summary fitted_years/mk_p_value/trend_class, offsets summary refactored with output unchanged; t2 project-areas properties trend_class, slope_per_year, mk_p_value, fitted_years (CEA withholding gives not_tested); t3 read-only src/accu_tracker/trend_class_counts.py; t4 ACCU page four classes with offsets colours. Commit on story/st-062f. Verification: ruff, ruff format, mypy clean; pytest 1684 passed, 1 skipped. Model p is exact up to 10 years, asymptotic above (tests compare with scipy's asymptotic p there); a constant series gives p 1.0 (scipy nan). Before/after class counts on the latest real export: pending, run by the orchestrator on luminosity after push and pull.
