---
id: st-b15f
title: Add a ring extent around offsets to s2 estimate
type: feature
epic: st-e01d
priority: P3
complexity: hard
depends_on: [st-26c2]
touches: [README.md, dbt/models/marts/fct_offset_vegetation_summary.sql, dbt/models/marts/fct_offset_vegetation_trend.sql, dbt/models/marts/schema.yml, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/s2_trend.py, tests/test_budget.py, tests/test_cli_s2_offsets.py, tests/test_config.py, tests/test_offset_vegetation_load.py, tests/test_offsets_docs.py, tests/test_offsets_vegetation_mart.py, tests/test_s2_offset_ring.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-20
parked_complexity: hard
---
## Description

V4 of the offsets validity epic (design `docs/plans/2026-11-19-offsets-map-v2-design.md` section 6). Compare each offset's NDVI trend with a ring around it, so a regional greening or drying signal can be told apart from change at the site.

Add the ring as a new measurement extent beside `EXTENT_OFFSET_SITE` (`src/accu_tracker/s2_trend.py:94`): the area between the site polygon and a buffer of it, buffered in EPSG:3577, minus every other offset polygon. Build the geometry in `load_offset_subset` (`s2_trend.py:450-489`). Pick the ring width with Jarrod at the start (park the story with the question; suggest 500 m). Extend `accu-tracker s2 estimate --subject offsets` (`cli.py:224-285`, `_s2` at `cli.py:567-610`) to include the ring extent, so the estimate prints projects, load units, blocks and GiB with and without the ring. The estimate reads local data only and downloads nothing.

Do not run `accu-tracker s2 run`. After the estimate, park the story with the printed estimate from luminosity (run by Jarrod or with Jarrod's say-so) and the question whether to run it. Nothing about V4 shows on the page until it has run.

## Acceptance Criteria

- [ ] A test builds ring geometry for fixture offsets and asserts each ring is in EPSG:3577 while built, excludes its own and other offset polygons, and has the agreed width within 1 m
- [ ] `accu-tracker s2 estimate --subject offsets --sample N` on the fixture prints separate site and ring lines; a test asserts both and that no network call is made
- [ ] The extent name is stored with results so ring rows can never be read as site rows; a test asserts the site summary ignores ring rows
- [ ] The story is parked with the estimate and the run question before any download
- [ ] pytest -q passes

## Questions

- 2026-11-19T22:16:42.264Z: V4 ring width: how wide should the ring around each offset be (buffered in EPSG:3577, minus every other offset polygon)? The design suggests 500 m. Other options: 250 m (tighter, closer to the site's conditions, fewer pixels for small sites) or 1 km (more pixels, more mixed land use). After the width is set the story builds the ring extent and the s2 estimate, then parks again with the estimate for your run decision; nothing downloads.
- 2026-11-20T07:17:54.532Z: Ring extent (500 m) and its estimate are built and committed on story/st-b15f (28a20d8, pytest 1707 passed), not merged. On the test fixtures, s2 estimate --subject offsets --full prints: offset_site 9 projects, 12 load units, 24 blocks, 7.3 GiB; offset_ring 12 load units, 37 blocks, 11.3 GiB; offset_site + offset_ring 61 blocks, 18.6 GiB (cap 1000 GiB, within cap); 0 of 9 sites have no ring. The real-data numbers need this code on luminosity, which has main only. Two decisions. (1) Real estimate: may I run, on luminosity, 'accu-tracker s2 estimate --subject offsets --full' (no network, writes nothing) plus 'select extent, count(*) from raw.offset_vegetation_trend group by 1' read-only? Options: (a) push story/st-b15f to origin and run it from a separate checkout on luminosity, leaving ~/projects/accu-tracker on main; (b) merge st-b15f to main first (story done), then push and pull as usual; (c) wait. (2) Ring download: after you see the real estimate, run 'accu-tracker s2 run --subject offsets --ring --full --yes' on luminosity? It downloads DEA Sentinel-2 for the rings and writes only curated/offset_ring_vegetation_trend.parquet; the offsets site results, marts, export and page do not change. Options: yes now, yes after a set date, or no.

## Implementation Notes

- 2026-11-20T01:19:41.059Z: Jarrod, 2026-11-20: ring width 500 m, approved. Build the ring extent and the s2 estimate at 500 m, then park again with the printed estimate and the run question; nothing downloads.
- 2026-11-20T06:18:11.856Z: build-flow run wf_7305cebc-30b blocked at batch 0 on contradictory prompt text (planner task prompts said commit and run the full suite; build-flow agents must not). T1 (ring geometry, ring file, run guard) and T2 (dbt extent filter) were done with targeted tests passing. Orchestrator reworded the T2 and T3 commit and full-suite lines and resumed the same run (task wa1kc4wtj); T1 reused from cache.
- 2026-11-20T07:17:54.459Z: build-flow done (run wf_7305cebc-30b resumed): T1 ring geometry and ring file, T2 dbt extent filter, T3 estimate ring lines and s2 run --ring. Final verification: ruff check clean, ruff format clean (115 files), mypy clean (24 files), pytest 1707 passed, 1 skipped. Committed 28a20d8 on story/st-b15f; not merged. Fixture estimate (tests/fixtures offsets, no network): --full gives offset_site 9 projects, 12 load units, 24 blocks, 7.3 GiB; offset_ring 12 load units, 37 blocks, 11.3 GiB; combined 61 blocks, 18.6 GiB; 0 of 9 sites without a ring. Real-data estimate not run: the code is only on the story branch and luminosity has main.
- 2026-11-20T07:27:54.557Z: Owner, 2026-11-20, on decision (1): merge and push, then pull on luminosity and run the real estimate there (option b). Decision (2), the ring download, waits for the real estimate.

## Implementation Plan

## st-b15f: V4 ring extent and the s2 estimate (ring width 500 m, approved by the owner 2026-11-20)

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-b15f` (branch `story/st-b15f`). Env: `conda run -n accu-tracker ...`. Gates: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.

### Story pointers checked against the code
- `EXTENT_OFFSET_SITE` is at `src/accu_tracker/s2_trend.py:94`. Correct.
- `load_offset_subset` is at `s2_trend.py:450-489`. Correct.
- The `s2` subparsers in `cli.py` are now at lines 254-310 (the story says 224-285), and `_s2` is now at 616-704 (the story says 567-610). The code is the same; only the line numbers moved.
- `budget.Estimate` / `estimate` are at `budget.py` around lines 118-190.
- st-26c2 is merged (Mann-Kendall `fct_offset_vegetation_summary`).

### Facts from the code that shape the design
1. **Shared results file.** `s2_trend.run` keys rows by `project_id`. Before a project is processed, it drops that project's rows at any other extent. If ring rows (same offset id, extent `offset_ring`) went into `curated/offset_vegetation_trend.parquet`, a ring run would delete the live site rows. So the ring rows get their own file, `curated/offset_ring_vegetation_trend.parquet`. `run` refuses ring projects for any other file, and refuses non-ring projects for that file.
2. **Load.** `accu-tracker load` reads only `paths.offset_vegetation_trend`, so the monthly offsets load never picks up ring rows. A test pins this.
3. **dbt guard.** `fct_offset_vegetation_trend` and the `activity` CTE of `fct_offset_vegetation_summary` read `raw.offset_vegetation_trend` without filtering on extent. Both get `extent = 'offset_site'`, so ring rows can never be read as site rows (AC3).
   - Every live row and every fixture row is `offset_site`. The st-0c64 run wrote `project.extent` = `offset_site`, and the fixture CSV is all `offset_site`. The filter therefore changes nothing on the live page.
   - Export reads only `marts.fct_offset_vegetation_summary`, `fct_offset_vegetation_trend` and `fct_offset_trend_sensitivity`, so the filter covers it too.
4. **Fixture geometry.** No two fixture offsets are within 1.5 km of each other. The "excludes other offset polygons" test therefore writes a newer geometry file into a copied root, with neighbours moved to within 200 m:
   - non-subset fund-only 900003 next to 900004;
   - 900011 next to 900010.
   The latest geometry file wins.
5. **Buffer precision.** GEOS buffer arcs are chords inside the true circle. At the default 8 segments per quarter circle, a 500 m chord sags 2.4 m, which fails the 1 m tolerance. At `quad_segs=16` it sags 0.6 m. EPSG:3577 is equal-area, not equidistant: over WA its scale factor is 0.987 to 1.013, so 500 m in EPSG:3577 is about 493 to 507 m on the ground. This goes in the findings row.
6. **Ring cost.** A ring load unit's bounding box is the site's box plus 500 m on each side, so the ring estimate is at least the site estimate. On the unmodified fixture all 9 subset offsets have a non-empty ring.

### Scope decision: `--ring` on `s2 run`
The story ends by parking with the question whether to run the ring. So `s2 run --subject offsets --ring --yes` is added as an explicit opt-in that writes only the ring file. Without `--ring`, `s2 run --subject offsets` behaves exactly as before: it does not build rings, and its output, cap, report and file are unchanged. Tests use only the network-free fakes in `tests/s2_offsets_fakes.py`. Nobody runs `s2 run` or the estimate on real data.

### Steps

**Batch 1, task T1: ring geometry, ring results file, run guard (s2_trend.py, config.py).**
1. Add constants and the Paths property:
   - `EXTENT_OFFSET_RING = "offset_ring"`, `RING_WIDTH_M = 500.0` and `RING_QUAD_SEGS = 16` in `s2_trend.py`;
   - `Paths.offset_ring_vegetation_trend` = `curated/offset_ring_vegetation_trend.parquet`.
2. Add `offset_ring_geometries(offsets, offset_ids, *, width_m=RING_WIDTH_M) -> gpd.GeoSeries`:
   - asserts EPSG:7844 in and EPSG:3577 after projecting and on output;
   - buffers in EPSG:3577 at `quad_segs=16`;
   - subtracts the union of every polygon in `offsets` that intersects the buffer, its own included;
   - keeps polygon parts only;
   - returns an empty Polygon when nothing is left;
   - raises `ValueError` for a width that is not finite and positive.
3. Add `load_offset_subset(paths, *, extent=EXTENT_OFFSET_SITE, ring_width_m=RING_WIDTH_M)`:
   - the site path is unchanged;
   - the ring path returns one Project per subset offset with a non-empty ring, with the same id, family and year, `geometry_crs=3577`, `area_ha` the ring area in EPSG:3577 and extent `offset_ring`;
   - "every offset polygon" means every row of the latest curated geometry file, fund-only offsets included;
   - any other extent raises `ValueError`.
4. Add a `run` guard: ring projects go only to `paths.offset_ring_vegetation_trend`, and that file takes only ring projects. The `ValueError` is raised before any search.
5. Tests:
   - `tests/test_s2_offset_ring.py` (new):
     - CRS 3577 while built;
     - no overlap with the ring's own polygon or any other offset polygon, a moved non-subset fund-only neighbour included;
     - width within 1 m;
     - rings mirror the sites;
     - an empty ring is left out;
     - the site path never calls the ring builder;
     - a ring run writes only the ring file;
     - the guard refuses the mixes.
   - `tests/test_config.py`: the new path.
   - `tests/test_offset_vegetation_load.py`: load ignores the ring file.
6. Add a `docs/research/framework-findings.md` row for st-b15f covering `geospatial:crs-guard` / P-091 (the buffer CRS, the scale error, the arc segment count), and a docs test for it.

**Batch 1, task T2: dbt guard (parallel with T1, no shared files).**
7. `fct_offset_vegetation_trend.sql`: `where status = 'ok' and extent = 'offset_site'`.
8. `fct_offset_vegetation_summary.sql`: `activity` CTE `where extent = 'offset_site'`.
9. `schema.yml`: `accepted_values ['offset_site']` (tag offsets) on `fct_offset_vegetation_trend.extent`, plus updated descriptions.
10. Test in `tests/test_offsets_vegetation_mart.py`:
    - inserts flipped ring copies of every raw row, plus ok ring rows for 900009 (not_measured) and 900008 (no_valid_pixels), into a copy of the warehouse;
    - reruns trend, summary and sensitivity;
    - asserts the summary, the trend mart, sensitivity and the export queries (`OFFSET_TREND_QUERY`, `OFFSET_SENSITIVITY_QUERY`, `OFFSETS_FEATURES_QUERY`) are identical to the baseline;
    - asserts the dbt tests on the trend mart pass.
11. One README sentence in the marts paragraph.

**Batch 2, task T3: estimate lines and `--ring` (needs T1).**
12. Add `budget.Estimate.brief(label)` and its exact-format test in `tests/test_budget.py`.
13. `cli._s2`:
    - for offsets on `estimate`, and on `run --ring`, build the rings of the selected sites;
    - print a `ring: ...` header and three `brief` lines: `offset_site`, `offset_ring`, `offset_site + offset_ring`;
    - on estimate, also print the ring memory lines prefixed `ring `;
    - with `--ring` (run only), measure the rings, write the ring file and `offset_ring_s2_bytes_<UTC>.csv`, and apply the cap to the ring estimate;
    - `--ring` without `--subject offsets` exits 2.
    The ACCU output and the site run are byte-for-byte unchanged.
14. Tests in `tests/test_cli_s2_offsets.py`:
    - `--sample 3` prints the exact site, ring and combined lines computed independently in the test, with no network and no file change;
    - ACCU output has no ring lines;
    - a site run builds no rings;
    - the ring run end to end with the fakes;
    - the ring run passes the ring path;
    - `--ring` needs offsets;
    - `--ring` without `--yes` exits 2;
    - `--ring` is not accepted by `estimate`.
15. README: a ring paragraph and command lines, plus a docs test. Update the `cli.py` and `s2_trend.py` module docstrings.

### Acceptance criteria mapping
- **AC1:** T1 `test_s2_offset_ring.py`.
- **AC2:** T3 `--sample 3` test.
- **AC3:** extent stored on every ring row in its own file plus the `run` guard (T1), the load ignoring the ring file (T1), and the dbt summary and export ignoring ring rows (T2).
- **AC5:** the full gate after batch 2.
- **AC4:** the orchestrator's (see below).

### Notes for the orchestrator (after code complete; agents do none of this)
- After merge, request on luminosity: `ACCU_TRACKER_DATA=/mnt/data/accu-tracker accu-tracker s2 estimate --subject offsets --full`. Optionally add `--threads 8 --memory-gb 2.5` to match the st-0c64 stage A memory plan.
- The printed block to park with:
  - the `ring:` header;
  - the `offset_site:`, `offset_ring:` and `offset_site + offset_ring:` lines;
  - the `ring largest unit ...` and `ring load units: ...` lines.
- Expect the ring estimate to be about the site estimate or more. Ring load units cover the site box plus 500 m, and offset 7070 (1.7M ha) dominates.
- A one-line read-only check worth asking for at the same time: `select extent, count(*) from raw.offset_vegetation_trend group by 1`. It should be `offset_site` only, which confirms the new dbt filter leaves the live marts unchanged at the next offsets build.
- The run question to put to the owner: whether to run `accu-tracker s2 run --subject offsets --ring --full --yes` (with a cap), which writes only `curated/offset_ring_vegetation_trend.parquet`.
