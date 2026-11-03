---
id: st-ea98
title: Add accu-tracker ingest cea for the plantings CEA zips
type: feature
epic: st-674b
priority: P1
depends_on: [st-9bba, st-1900]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/cea.py, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/ingest.py, tests/test_cea.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 3: `accu-tracker ingest cea --yes` fetches the plantings CEA zips (47 for the 191-project WA subset) as checksummed raw snapshots with a `data/SOURCES.md` row. URLs come from the register column `cea_mapping_file_url` in the latest register snapshot, filtered to the subset (`STATES`, `FAMILIES` in `s2_trend.py`, projects with a polygon) and to the host `cer.gov.au`. Use the format and licence recorded in `docs/research/2026-10-30-cea-zip-format.md`.

Layout: `raw/cea/<as_of>/<project_id>.zip`, append-only, deduplicated per project by checksum (the single-file `store_snapshot` raises when a folder exists, so this needs a per-project variant). Each fetch goes to the data-root manifest; SOURCES.md gains one CEA row (licence and `redistribute_public` from the spike note). `ingest.Dataset` gains `cea`. Fetching uses `http_fetch` with its retries. Without `--yes` it refuses.

## Acceptance Criteria

- [ ] Without `--yes` the command exits non-zero and makes no fetch call (pytest).
- [ ] From a fixture register with 3 subset projects carrying CEA URLs and 1 non-subset project, `ingest cea --yes` fetches exactly the 3 subset URLs and writes 3 zips under `raw/cea/<as_of>/` (pytest with fake fetch).
- [ ] A URL whose host is not `cer.gov.au` is refused before fetching (pytest).
- [ ] A rerun with identical bytes writes nothing new; a changed zip for one project writes only that project's file under a new `as_of` (pytest).
- [ ] A response that is not a zip fails with an error naming the project id (pytest).
- [ ] `data/SOURCES.md` gains one CEA row with the spike note's licence and `redistribute_public` value (pytest).

## Implementation Plan

# st-ea98 plan: `accu-tracker ingest cea --yes`

Worktree: `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-ea98`. All pointers verified against the worktree (HEAD 712d28f). Prerequisites st-9bba (manifest and `record_fetch`) and st-1900 (spike note `docs/research/2026-10-30-cea-zip-format.md`) have both merged. The story is implementable as written, with the adjustments below.

## Verified facts and adjustments to the story

- `src/accu_tracker/cea.py` and `tests/test_cea.py` do not exist yet; create them.
- `store_snapshot` in `ingest.py` raises `FileExistsError` when `raw/<dataset>/<as_of>/` exists and dedupes against whole-dataset checksums, so a per-project variant `store_project_snapshot` is needed (new function in `ingest.py`).
- `ingest.Dataset` is `Literal["register", "boundaries"]`; add `"cea"`. `existing_checksums` has an else-branch that would treat `cea` as boundaries, so make it raise for `cea`.
- `Paths` (`config.py`) has no CEA helpers; add `cea_dir` and `cea_snapshots(project_id)`.
- Subset definition: `s2_trend.load_subset` reads `marts.fct_project_area` in DuckDB (`STATES = ("Western Australia",)`, `FAMILIES = ("environmental plantings", "plantation forestry", "other vegetation")`). It also loads geometry from curated parquet, which CEA ingest does not need. `cea.subset_project_ids(paths)` therefore runs the same query for project ids only. A test pins it to `load_subset` so the two cannot drift. Only projects in `marts.fct_project_area` have a polygon.
- URLs come from the latest raw register snapshot CSV (`paths.register_snapshots()[-1]`), column header `Carbon Estimation Area mapping file URL` (snake case `cea_mapping_file_url` in `schema.REGISTER_COLUMNS`). Blank and `n/a` mean no CEA. The subset comes from the DuckDB marts, so `load` and `dbt build` must have run; if the DB file is missing the command fails with a message saying so (`FileNotFoundError`, exit 1 via `main`).
- `http_fetch` currently makes one attempt with no retries. Retries are story st-e821, which is not a dependency of this story. Use `http_fetch` as it stands, change nothing in it (no merge conflict with st-e821), and make no claim about retries.
- Licence and flag, from the spike note and the existing spike row in `data/SOURCES.md`: licence text `Not stated for project files; cer.gov.au copyright page licenses most website content CC BY 4.0 unless marked otherwise (https://cer.gov.au/about-us/our-policies/copyright)`, `redistribute_public` = `false`, CRS `EPSG:7844`. The spike note records `.prj` text `GCS_GDA2020` with no EPSG authority, and the CRS comes from content.
- The spike row `CER Carbon Estimation Area zip (spike, EOP100754)` stays untouched. The new row has a different Source name, so SOURCES.md gains exactly one row.
- Fixture register: 8 projects carry CEA URLs but only 2 have polygons, so the "3 subset plus 1 non-subset" ACs are tested with synthetic one-column registers written into a tmp data root and an injected `project_ids` set. One test checks `subset_project_ids` against the `warehouse` session fixture.

## Design

- `ingest.py`: `Dataset` gains `"cea"`. `store_project_snapshot(paths, dataset, as_of, project_id, data, filename)` does the following.
  - Validates `as_of` with `validate_as_of`.
  - Validates the project id against `^[A-Za-z0-9_-]+$`, because it becomes a path.
  - Returns `Snapshot(created=False)` pointing at the existing file if any `raw/cea/*/<project_id>.zip` has the same SHA-256.
  - Raises `FileExistsError` if the target file already exists with different bytes.
  - Otherwise writes via a temp file and `os.replace` into `raw/cea/<as_of>/<project_id>.zip` (creating the folder with `exist_ok=True`, since other projects may share the `as_of`), verifies the checksum with `sha256sum`, and returns `created=True`.
- `config.py`: `Paths.cea_dir` (`raw/cea`) and `Paths.cea_snapshots(project_id)`, returning `(as_of, path)` pairs, oldest first.
- `cea.py`:
  - Constants: `CEA_HOST = "cer.gov.au"`, `CEA_SOURCE`, `CEA_URL_TEMPLATE`, `CEA_LICENCE`, `CEA_CRS`, `CEA_REDISTRIBUTE_PUBLIC`.
  - `latest_register_urls(paths) -> dict[str, str]` reads the latest register CSV with `utf-8-sig`. It raises `FileNotFoundError` with no snapshot and `ValueError` if either column is missing.
  - `validate_cea_url(project_id, url)` requires scheme `https` and `urlsplit(url).hostname == "cer.gov.au"` exactly. It raises `ValueError` naming the project id.
  - `validate_cea_bytes(project_id, data)` requires `zipfile.is_zipfile`; otherwise `ValueError(f"CEA download for {project_id} is not a zip archive")`.
  - `subset_project_ids(paths, states=STATES, families=FAMILIES) -> set[str]` queries read-only DuckDB.
  - `ingest_cea(paths, *, sources_md, fetch, project_ids, today=None) -> CeaResult`.
- `ingest_cea` flow:
  1. Build the target list: subset ids that have a real URL in the latest register, sorted by id.
  2. Validate every target URL and project id BEFORE any fetch, so a bad host aborts the whole run with zero fetch calls.
  3. For each target: `fetch(url)`, then `validate_cea_bytes`, then `as_of = as_of_from_headers(headers, today)`, then `store_project_snapshot`, then `record_fetch`.
  4. `record_fetch` gets `dataset="cea"`, `url=` the actual zip URL, and one `SourceRow`.
  5. The `SourceRow` has these fields: `source=CEA_SOURCE`; `url=CEA_URL_TEMPLATE` (a constant, `https://cer.gov.au/sites/default/files/projectFiles/<project_id>_CEA.zip`, so it never triggers a rewrite); `licence=CEA_LICENCE`; `crs=CEA_CRS`; `redistribute_public="false"`; `checksum` is that project's. Notes say that per-project checksums and URLs are in `manifest/fetches.jsonl`, that the checksum cell holds the first zip fetched, the layout `raw/cea/<as_of>/<project_id>.zip`, and the `.prj` without EPSG authority.
  - A non-zip response raises with the project id; earlier projects stay stored and a rerun dedupes them.
- `cli.py`: add `cea` to the ingest subparser as `--yes` and `--sources` only (no `--from-file`/`--as-of`). In `_ingest`, handle `cea` first: without `--yes` print `METERED_MESSAGE` to stderr and return 2 before touching the DB or the network. With `--yes`, run `ingest_cea(..., fetch=http_fetch, project_ids=subset_project_ids(paths))` and print one line per project (`cea <as_of> stored|unchanged <project_id>: <path>`) and a summary count.
- Docs: README quick start gets `accu-tracker ingest cea --yes`, with a note that it needs `load` and `dbt build` first, that it downloads about 47 zips, and that its `redistribute_public` is false. Also append one row to `docs/research/framework-findings.md` (see task 2).
- Do NOT hand-edit `data/SOURCES.md` and do NOT run a real fetch (metered connection). The first real `ingest cea --yes` run writes the row, and that commit must include it.

## Steps and what each test proves

Batch 1, task `t1` (storage layer), `tests/test_cea.py` part A:
1. `src/accu_tracker/config.py`: add `cea_dir` and `cea_snapshots`. A test proves it lists only `<as_of>/<pid>.zip` for that project, oldest first, and returns `[]` when the folder is absent.
2. `src/accu_tracker/ingest.py`: add `"cea"` to `Dataset`, raise for `cea` in `existing_checksums`, and add `store_project_snapshot`. Tests prove:
   - a first write creates `raw/cea/<as_of>/<pid>.zip`;
   - identical bytes later give `created=False` and no new file, even under a different `as_of`;
   - changed bytes under a new `as_of` write only that file and leave the old one intact;
   - changed bytes under the same `as_of` and project raise `FileExistsError` and leave the file untouched;
   - two projects can share one `as_of` folder;
   - an id like `../x` raises `ValueError`;
   - a malformed `as_of` raises `ValueError`.

Batch 2, task `t2` (command), `tests/test_cea.py` part B and `tests/test_cli.py`:
3. `src/accu_tracker/cea.py` as designed. Tests, with a synthetic register CSV written to `paths.register_dir/<as_of>/accu-scheme-project-register.csv` (header = `list(REGISTER_COLUMNS)`, only `Project ID` and `Carbon Estimation Area mapping file URL` filled) and a recording fake fetch:
   - 3 subset projects with URLs, 1 non-subset project with a URL and 1 subset project with `n/a`: exactly the 3 URLs are fetched and 3 zips exist under `raw/cea/<as_of>/`; the manifest has 3 `dataset: cea` lines with the zip URLs.
   - Non-`cer.gov.au` URLs are refused before any fetch (parametrized: `https://example.com/X_CEA.zip`, `https://cer.gov.au.evil.test/X_CEA.zip`, `http://cer.gov.au/...`, `https://user@evil.test/...`, `ftp://cer.gov.au/...`). The error names the project id and the fetch recorder is empty, even when a valid project sits alongside the bad one. A bad-host URL on a non-subset project is ignored.
   - Rerun with identical bytes: all `created=False`, the file set and each file's mtime/bytes are unchanged, and SOURCES.md is byte-identical.
   - Changed zip for one project, with a later `Last-Modified`: only that project's file appears under a new `as_of` folder, and the other two projects are not rewritten.
   - Non-zip bytes (an HTML page): `ValueError` naming that project id, no file for it, no manifest line for it.
   - SOURCES.md, seeded with a copy of the repo's spike row: the row count is +1; the new row has `licence == CEA_LICENCE`, which equals the repo spike row's licence, `redistribute_public == "false"` (which the spike note also records as `redistribute_public: false`), and `crs == "EPSG:7844"`. A second run leaves the file unchanged.
   - Only the latest register snapshot is used: a URL present only in an older snapshot is not fetched.
   - No register snapshot gives `FileNotFoundError`.
   - A register missing the CEA column gives `ValueError`.
   - `subset_project_ids(warehouse)` equals `{p.project_id for p in s2_trend.load_subset(warehouse)}` and is non-empty.
4. `src/accu_tracker/cli.py` changes. In `tests/test_cli.py` or `tests/test_cea.py`:
   - `ingest cea` without `--yes` returns 2, stderr contains "metered", the monkeypatched `accu_tracker.cli.http_fetch` and `subset_project_ids` are never called, and no manifest is created.
   - With `--yes`, using monkeypatched `cli.http_fetch` and `cli.subset_project_ids` against a tmp data root, it returns 0 and prints a line per project.
   - A missing DuckDB file returns 1 with a message to run `load` and `dbt build`.
5. README line and framework-findings row.

Final gate, run in this order in the `accu-tracker` conda env, one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Commit once green (the kit:verify flow).
