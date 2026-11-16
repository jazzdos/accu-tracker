---
id: st-7400
title: Make the first real offsets fetch on luminosity and profile the snapshot
type: chore
epic: st-64d0
priority: P2
depends_on: [st-0e4a, st-e8d2]
touches: [docs/ops-log.md, docs/research/2026-11-16-wa-offsets-first-snapshot.md, docs/research/framework-findings.md]
exclusive: false
created: 2026-11-15
updated: 2026-11-16
parked_complexity: routine
---
## Description

This is a held operational story. It makes the first real fetch of the WA Offsets Register and writes a profile of what came back. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 9 step 2 and the Risks section.

Step 1, allowed without a further ask: from the main checkout run `accu-tracker ingest offsets --estimate --yes`. It requests the row count and one page of at most 25 features and stores nothing. Jarrod approved this one small request when he approved this board on 2026-11-15. Record the row count and the estimated size.

Step 2: unless a note on this story records Jarrod's say-so for the fetch, park the story with a question that gives the estimate and lists what the say-so covers: pushing main to origin, pulling on luminosity (`ssh luminosity`), and running `accu-tracker ingest offsets --yes` there. Do none of these before the say-so. Never interrupt a job that is running on luminosity.

Step 3, after the say-so: write the `docs/ops-log.md` entry, push, pull on luminosity, and run there in order `accu-tracker ingest offsets --yes`, `accu-tracker curate offsets`, `accu-tracker load`, `accu-tracker dbt snapshot-offsets`, and `dbt build` for the tag `offsets`. The environment on luminosity is the conda environment `accu-tracker`; install nothing.

Step 4: write the profile note in `docs/research/`. It holds counts and distributions only. No row of the register is copied into the repo, because the licence is unsettled. If a dbt test fails on the real data, do not fix it here: file a bug story with `--discovered-from` and record it in the note.

Standing rules: docs are flat factual prose with no em dashes; nothing about offsets is exported or uploaded; the offsets row in `data/SOURCES.md` stays `redistribute_public` false.

## Acceptance Criteria

- [ ] A note on this story records the estimate (row count and estimated size) and Jarrod's say-so with its date, before any step 3 action
- [ ] `docs/ops-log.md` has an entry for the fetch on luminosity with date, host, what and why
- [ ] A file matching `docs/research/*-wa-offsets-first-snapshot.md` exists and states the snapshot `as_of`, the snapshot checksum, the size on disk beside the estimate, and the counts of polygon rows, offsets and projects
- [ ] The note states whether the real response's top-level keys, field names and field order match the fixture in `tests/fixtures/offsets/`, and lists every difference
- [ ] The note gives the distribution of `computed_area_ha` per offset (minimum, 10th percentile, median, 90th percentile, maximum), the number of offsets with fewer than 10, 20, 50 and 100 pixels at 10 m, and a recommended value for the dbt var `offset_min_pixels` with the reason
- [ ] The note gives the number of repaired polygons, the number of offsets whose computed area is more than five times or less than one fifth of the stated area, and the largest such ratio
- [ ] The note lists each dbt test tagged `offsets` with its result on the real snapshot (pass, warn or fail), and names the bug story filed for each failure
- [ ] `git status` on luminosity shows no change to `data/SOURCES.md` after the fetch
- [ ] No file under `tests/fixtures/` changes and the note contains no register row

## Implementation Notes

- 2026-11-15T19:52:17.478Z: Step 1 estimate, run 2026-11-15T19:52Z (2026-11-16 03:52 AWST) from the main checkout on this Mac: `accu-tracker ingest offsets --estimate --yes` (approved with the board on 2026-11-15). Output: 1813 rows; a sample of 25 features is 61309 bytes; estimated download about 3.9 MB uncompressed in 4 pages of up to 500 (approximate; the sample is the first rows by objectid). Nothing stored: manifest/fetches.jsonl stayed at 13 lines, raw/offsets/ stayed empty, git status clean. No say-so for the step 3 fetch is recorded yet, so the story is parked at step 2.
- 2026-11-15T23:15:56.821Z: Jarrod's say-so for step 3, given 2026-11-16 in the worker session in reply to the parked question: "approved all". It covers: the docs/ops-log.md entry, pushing main to origin (all commits of this run), git pull on luminosity, then on luminosity accu-tracker ingest offsets --yes, accu-tracker curate offsets, accu-tracker load, accu-tracker dbt snapshot-offsets and dbt build --select tag:offsets in the conda env accu-tracker (install nothing, interrupt no running job), and the profile note in docs/research/. Estimate on record: 1813 rows, about 3.9 MB uncompressed in 4 pages of 500.
- 2026-11-15T23:21:34.176Z: Step 3 done 2026-11-16. ops-log entry b2543ed on story/st-7400; main pushed to origin (7b4656b..bf336ba); luminosity fast-forwarded to bf336ba; DuckDB backed up to /mnt/data/accu-tracker/logs/st-7400/accu.duckdb.pre-offsets-fetch. run.sh ran ingest offsets --yes, curate offsets, load, dbt snapshot-offsets and dbt build --select tag:offsets, all rc 0, 2026-11-15T23:18:57Z to 23:20:22Z. Snapshot as_of 2026-11-15: 1813 features, 557 offsets, 0 repaired, 7 overlap pairs. dbt: PASS=50 WARN=1 (warn_unknown_offset_type_token, 2 results) ERROR=0. git status on luminosity empty, so data/SOURCES.md unchanged. Logs in /mnt/data/accu-tracker/logs/st-7400.
- 2026-11-15T23:40:31.319Z: Step 4 draft in the worktree (uncommitted): docs/research/2026-11-16-wa-offsets-first-snapshot.md plus one st-7400 row in docs/research/framework-findings.md, kept because CLAUDE.md requires every framework touchpoint there. Headlines: raw folder 8,580,866 bytes, about 2.07 times the estimate of about 4.1 million bytes (the CLI prints 3.9 MB but means MiB). 557 offsets, 380 projects. computed_area_ha min 0.0025, p10 0.81, median 8.91, p90 371.82, max 1,717,012.94 ha. Under 10/20/50/100 pixels: 5/16/42/70. Recommended offset_min_pixels 50 (not changed). Repairs 0. Computed over 5x stated: 36; under 1/5: 1; largest ratio 86. dbt 50 pass, 1 warn (unknown type token Research, 2 offsets), 0 fail, so no bug story. Shape vs fixture: aliases objectid and Id differ from the fixture's OBJECTID and ID, d_mstmtno alias has a trailing space, 6 string lengths differ, o_gov_argmt and o_del_agent all null, no count.json. 5 offsets above 100,000 ha (3 fund only) dominate the st-0c64 NDVI budget. Relaunching build-flow at batch 2 for review of the fixed note.

## Questions

- 2026-11-15T19:52:17.551Z: The offsets estimate is 1813 rows, about 3.9 MB uncompressed in 4 pages of 500 (run 2026-11-16 from this Mac; nothing stored). Do you give the say-so for step 3 of st-7400? It covers, in order: (1) writing a docs/ops-log.md entry for the fetch; (2) pushing main to origin, which also pushes every commit of this run (stories st-8eb5 to st-e8d2); (3) on luminosity (ssh luminosity), git pull, then accu-tracker ingest offsets --yes, accu-tracker curate offsets, accu-tracker load, accu-tracker dbt snapshot-offsets and dbt build --select tag:offsets in the conda env accu-tracker, installing nothing and not interrupting any running job; (4) writing the profile note in docs/research/ with counts and distributions only. Options: yes to all of it; yes but without the push (I would need another way to get the code onto luminosity); or not now.

## Implementation Plan

## Verified state

- Worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-7400`, branch `story/st-7400`, HEAD b2543ed (ops-log entry already committed there; AC 2 is met). Steps 1 to 3 are done and must not be repeated.
- On luminosity, `/mnt/data/accu-tracker/raw/offsets/2026-11-15/` holds page-0001..0004.json and snapshot.json (8,580,866 bytes by `du -sb`; checksum da07cfc9...d05e is in snapshot.json). Curated parquet is at `/mnt/data/accu-tracker/curated/offsets/{rows,geometry}/2026-11-15.parquet`. The curated geometry layout has `offset_id, as_of, polygon_count, repaired_count, computed_area_ha, area_crs, geometry_fingerprint, geometry`. The dbt model `marts.fct_offset_area` carries `stated_area_ha`, `computed_area_ha`, `area_ratio` (computed over stated), `repaired_count`. The staged model is `stg_offsets`. Python (duckdb 1.5.6) is in `~/micromamba/envs/accu-tracker/bin`. `/mnt/data/accu-tracker/logs/st-7400/profile/` does not exist yet.
- The fixture `tests/fixtures/offsets/2026-11-15/` has count.json, page-0001.json, page-0002.json (no snapshot.json). The real folder also has snapshot.json, which `ingest` writes, and it has 4 pages.
- dbt var `offset_min_pixels` is 20 in `dbt/dbt_project.yml` (provisional per `dbt/models/marts/schema.yml`). The note only recommends a value. No dbt, src or fixture file changes in this story.
- The only file this story adds in the repo is `docs/research/2026-11-16-wa-offsets-first-snapshot.md`. It is flat factual prose with no em dashes. It holds counts and distributions only, with no offset id, project number, name, proponent, coordinate or geometry.

## Steps

1. Batch 1, task `profile`: on luminosity, READ ONLY, write a scratch script and its aggregate output under `/mnt/data/accu-tracker/logs/st-7400/profile/` (`profile.py`, `results.json`). It computes: the response shape of every raw page, the counts, the area and pixel distributions, the repair counts, the stated against computed ratios, and the dbt result table from `05-run_results.json`. It also reads the two unknown offset type tokens with their counts from `dbt_test__audit.warn_unknown_offset_type_token`. Output is aggregates only. The proof is that `results.json` exists, contains no id or name strings, and the key totals reconcile with the logs (1813 polygon rows, 557 offsets, 0 repaired).
2. Batch 1, task `fixture-compare`, which runs after `profile` inside the same batch (it needs `results.json`; the prompt says to run only after `profile` has finished): on the Mac, compute the same shape summary for the fixture, and diff it against the real summary. The output is a difference list kept in `/tmp`-style scratch, not in the repo, and handed to batch 2 by writing it into `results.json`'s sibling `shape-diff.txt` on luminosity. To avoid cross-task handoff risk, fold it into batch 2 instead if the implementer prefers; the contract is that batch 2 has the diff list before writing the note.
3. Batch 2, task `write-note`: write `docs/research/2026-11-16-wa-offsets-first-snapshot.md` from `results.json` and the shape diff, and run the checks. Checks: `ls docs/research/*-wa-offsets-first-snapshot.md` matches, no em dash (U+2014) or en dash used as a dash, a leak check run on luminosity by piping the note over stdin to a read-only script that loads `o_id`, `p_number`, `p_id` and `p_name` values from the curated rows parquet and reports any occurrence in the note, `git diff --stat` shows only the new note, `git diff --name-only -- tests/fixtures data/SOURCES.md` is empty. Then commit on `story/st-7400` (no push, no merge).

## What each check proves

- The reconciliation in step 1 proves the profile reads the right snapshot, since the counts match the logged curate and load output.
- The leak check proves AC 9 (no register row in the note).
- The empty `git diff` on fixtures and SOURCES.md proves AC 9 and the standing rule. `06-git-status.txt` being empty on luminosity already proves AC 8, and the note cites it.
- No test code is added; this story is documentation of a real run, so there is no TDD cycle. The repo gate (`ruff`, `mypy`, `pytest`) is unaffected by a markdown-only change and need not be rerun beyond a `git status` check.

## Close-out for the orchestrator

The orchestrator records the note on the story, closes st-7400, and files a follow-up story if the note recommends changing `offset_min_pixels` from 20 (the recommendation is not applied here). No bug story is needed because no dbt test failed.
