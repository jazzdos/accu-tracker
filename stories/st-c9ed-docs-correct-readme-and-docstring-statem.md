---
id: st-c9ed
title: "Docs: correct README and docstring statements that disagree with the code"
type: chore
priority: P2
depends_on: []
touches: [AGENTS.md, README.md, dbt/dbt_project.yml, dbt/models/marts/schema.yml, docs/research/2026-11-18-wa-offsets-ndvi-run.md, site/README.md, src/accu_tracker/export.py, src/accu_tracker/load.py, system/README.md]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while writing docs/method.md and docs/data-reference.md on 2026-12-07; both follow the code. Disagreements: (1) README monthly section and load_offsets_tables docstring say the offsets load fills four tables; OFFSETS_LOADERS loads six (adds the ring trend and ring land fraction). (2) system/README.md Publishing names three offsets files; export.py writes four plus offset-points and wa-boundary. (3) README and the dbt var comment call min_observations clear observations; the code filters on observation_count. (4) docs/research/2026-11-18-wa-offsets-ndvi-run.md still describes the old 0.005 slope-cutoff classes (add a superseded note, do not rewrite history). (5) README and export.py docstring describe fund_only_offsets as fund-only offsets; the code counts every current offset with no curated polygon. (6) schema.yml describes baseline_available as an earlier Sentinel-2 year existing; the code is registration_year >= 2017. (7) README says surroundings_* fields are null or not_compared with no ring; surroundings_class is never null (not_compared, reason no_ring). (8) README says ring_ndvi_median is null unless compared; it is also null when the ring has no result that year. (9) AGENTS.md and site README name two Sentinel-2 families; s2_trend.FAMILIES has three (no WA project in other vegetation).

## Acceptance Criteria

- [ ] Each listed statement matches the code
- [ ] or the code is changed by its own story
- [ ] tests/test_offsets_docs.py and the rest of the suite pass

## Implementation Plan

## Verification of the nine items against the worktree (st-c9ed, HEAD 9538865)

All nine still disagree with the code; none was fixed by st-2767 or st-b665. The st-2767/st-b665 sentences (offset-points follows offsets, `touches_cea` withheld while the CEA row is not true) are correct and must be kept.

Item status and exact locations:
1. Offsets load fills six tables. `src/accu_tracker/load.py`: `OFFSETS_LOADERS` has six entries (offsets_rows, offset_geometry, offset_accu_overlap, offset_vegetation_trend, offset_ring_vegetation_trend, offset_ring_land_fraction). Wrong text: README.md "Load offsets rebuilds `raw.offsets_rows`, `raw.offset_geometry`, `raw.offset_accu_overlap` and `raw.offset_vegetation_trend`" (monthly section, about line 421); `load_offsets_tables` docstring "four offsets raw tables" (about line 421); module docstring (line 19-21) "each load their own four tables ... `load_tables` loads all eight" (ACCU is 4, offsets 6, so ten).
2. `system/README.md` line 77 (Publishing) names `offsets`, `offset-trend`, `offset-overlap`. `export.py` writes four offsets files (`offsets`, `offset-trend`, `offset-overlap`, `offset-trend-sensitivity`) plus `offset-points` (same gate, `skipped.offsets`) and `wa-boundary` (its own ABS gate, skipped on its own with `skipped['wa-boundary']`; needs a raw ABS snapshot from `accu-tracker ingest abs-states --yes`, which monthly does not run).
3. The filter is `observation_count >= min_observations` in `fct_vegetation_summary.sql`, `fct_offset_vegetation_summary.sql` and `fct_offset_surroundings.sql`; `observation_count` is the distinct acquisition times loaded in the year's window (`s2_trend.py` line 277, docs/method.md line 109). Wrong text: README.md "Years with fewer clear observations than the dbt var `min_observations`" (about line 213) and "after the `min_observations` filter" is fine; `dbt/dbt_project.yml` line 17 "Clear observations an annual NDVI median needs". Same inaccurate phrase also sits in `dbt/models/marts/schema.yml` (lines about 124, 459, 620); fix those too since that file is edited for item 6. Leave SQL header comments, `site/offsets.html`, `site/offsets.js`, `site/README.md` line 61 and `src/accu_tracker/offsets_gpkg.py` alone (site wording is pinned by tests/test_offsets_site.py "fewer than 3 clear observations"; out of scope).
4. `docs/research/2026-11-18-wa-offsets-ndvi-run.md` still states the 0.005 slope threshold and classes flat/rising/falling/none. Current rule: Mann-Kendall with alpha 0.10, at least 4 fitted years, classes rising/falling/no_clear_trend/not_tested (docs/method.md "Fitted years and slope" and the trend class table around line 265). Add a dated superseded note at the top; the body is not rewritten. The file is not read by any test.
5. `export._offsets_collection` counts every current offset (in `marts.fct_offset_vegetation_summary`) that has no curated polygon, and logs a warning for non-fund-only ones. Wrong text: README.md line ~304 "Fund-only offsets have no polygon, so they are left out and counted as `fund_only_offsets`"; `export.py` module docstring lines 60-62 "Current offsets with no curated geometry (the fund-only offsets)". The correct wording already exists in docs/data-reference.md line 374; mirror it. README line 371 (`s2 estimate` "not fund-only and has a curated polygon") is a different statement and stays.
6. `dbt/models/marts/schema.yml` fct_vegetation_trend description (line ~83) says "whether a Sentinel-2 year before registration exists (baseline_available)". Code: `registration_year >= var('first_sentinel2_year', 2017)`, false when the registration year is unknown (fct_vegetation_trend.sql line 27). Description-only change; the next site deploy rebuilds the dbt docs page.
7. README.md line ~300-302 "The five `surroundings_*` properties ... are null or `not_compared` when no ring is loaded". Code (`fct_offset_surroundings.sql`, OFFSETS_FEATURES_QUERY): `comparison_class` is never null for a current offset; with no ring it is `not_compared` with `not_compared_reason` `no_ring`, and slope, p and ring class are null. Also fix the count: the properties are `surroundings_class`, `_reason`, `_slope`, `_p`, `_ring_class` (five, correct). tests/test_offsets_docs.py line 350 asserts "The four `surroundings_*` properties" is absent; keep "five".
8. README.md line ~306 says `ring_ndvi_median` is null unless the offset was compared. `OFFSET_TREND_QUERY` is `case when v.comparison_class <> 'not_compared' then r.ndvi_median end` over a left join on the ring-trend year, so it is also null for a compared offset in a year where the ring has no row or a null median.
9. AGENTS.md (line 3 "WA planting and plantation project areas"; line 54 "WA environmental plantings and plantation forestry projects with a polygon") and site/README.md line 43 name two families; `s2_trend.FAMILIES` has three (environmental plantings, plantation forestry, other vegetation). docs/method.md line 207-210 and docs/data-reference.md line 279 are already right (no WA project in other vegetation at the 2026-10-20 register). site/README.md line 43 does describe `site/dashboard.js` correctly (lines 404-406 and the test in tests/test_site.py line 800 pin the two-family behaviour). So the site README sentence stays and gains a clause that the run's subset also includes other vegetation, which the popup would label "measured only for ..."; making the popup match is a site code change and is left for its own story (not done here). README.md line 5 and line 64 also say plantings and plantation; leave them (overview prose, CEA zips are a plantings subset).

No behaviour change anywhere: only docstrings, comments, markdown and YAML descriptions change. No framework touchpoint, so no row is added to `docs/research/framework-findings.md`.

## Steps

Batch 1 has three tasks with disjoint files, so they can run in parallel.

1. Task A edits `README.md` only: items 1, 3, 5, 7, 8. Proof: tests/test_offsets_docs.py (needles such as the monthly step list, `raw.offset_vegetation_trend`, `fund_only`, `offset-trend-sensitivity`, "The four `surroundings_*` properties" absent, and the em-dash count not above HEAD).
2. Task B edits `AGENTS.md`, `site/README.md`, `system/README.md` and `docs/research/2026-11-18-wa-offsets-ndvi-run.md`: items 2, 4, 9. Proof: tests/test_offsets_docs.py (AGENTS needles, em-dash count), tests/test_system_readme.py and tests/test_system_units.py (Publishing section needles), tests/test_site.py unaffected since no site code changes.
3. Task C edits `src/accu_tracker/load.py` and `src/accu_tracker/export.py` (docstrings only), `dbt/dbt_project.yml` (comment) and `dbt/models/marts/schema.yml` (descriptions): items 1, 3, 5, 6. Proof: ruff check, ruff format --check, mypy src, and the load/export/dbt-docs tests still pass, showing no behaviour moved.

Final verification (orchestrator): the three targeted gates above, then `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, and one full `pytest -q` run (24 to 35 minutes).

## Implementation Notes

## Questions
