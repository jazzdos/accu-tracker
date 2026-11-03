---
id: st-9bba
title: Record fetch dates and checksums in a data-root manifest
type: feature
epic: st-82cd
priority: P1
depends_on: []
touches: [AGENTS.md, docs/research/framework-findings.md, src/accu_tracker/config.py, src/accu_tracker/fetchlog.py, src/accu_tracker/ingest.py, src/accu_tracker/sources.py, tests/test_config.py, tests/test_fetchlog.py, tests/test_ingest.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

The monthly timer on luminosity must make no git writes (design section 2). Today `ingest_register` and `ingest_boundaries` in `src/accu_tracker/ingest.py` call `sources.upsert` on every run, which rewrites the fetch date, checksum and notes of the dataset's row in the tracked `data/SOURCES.md`.

Change: every fetch appends one JSON line to a manifest in the data root (`<data root>/manifest/fetches.jsonl`, exposed as a `Paths` property in `src/accu_tracker/config.py`). `data/SOURCES.md` is written only when the dataset has no row yet, or when its URL, licence, CRS or `redistribute_public` differ from the existing row; fetch date and checksum in SOURCES.md then record the first fetch or the last change of terms. Later stories (Wayback, CEA ingest, monthly run) reuse this helper.

Pointers: `store_snapshot` and the two `ingest_*` functions in `ingest.py`; `SourceRow`, `read_rows`, `upsert` in `sources.py`; existing tests in `tests/test_ingest.py` and `tests/test_sources.py`. AGENTS.md's first rule says "`accu-tracker ingest` writes the row" and needs updating.

## Acceptance Criteria

- [ ] Each call to `ingest_register` or `ingest_boundaries` appends exactly one JSON line to `<data root>/manifest/fetches.jsonl` with keys `dataset`, `as_of`, `fetched_on`, `url`, `checksum`, `path`, `created` (pytest).
- [ ] A second ingest of new bytes for a dataset whose URL, licence, CRS and `redistribute_public` are unchanged leaves `data/SOURCES.md` byte-identical (pytest compares bytes before and after).
- [ ] An ingest into a SOURCES.md with no row for the dataset adds the row (pytest).
- [ ] An ingest whose licence or URL differs from the existing row updates that row (pytest).
- [ ] The manifest path is a `Paths` property and the module docstring of `config.py` lists it in the data-root layout.
- [ ] AGENTS.md's SOURCES.md rule describes the manifest and when SOURCES.md changes.

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-9bba)

- `ingest.py` has `store_snapshot` (returns `Snapshot(dataset, as_of, path, checksum, created)`), and `ingest_register` / `ingest_boundaries` each end with an unconditional `sources.upsert(...)`. Both already take an injectable `today`, so `fetched_on` stays injectable.
- `sources.py` has `SourceRow` (source, url, licence, fetch_date, checksum, crs, redistribute_public, notes), `read_rows`, `upsert`. Nothing else in `src/` or `tests/` calls `upsert` or `read_rows` besides `ingest.py`, `test_ingest.py`, `test_sources.py`.
- `config.py` `Paths` has no manifest property. `SUBDIRS` and `ensure_layout` are asserted by `tests/test_config.py::test_ensure_layout_creates_the_five_subdirs` (exactly five dirs), so the manifest dir must NOT be added to `SUBDIRS`; the helper creates `manifest/` on demand.
- `docs/research/framework-findings.md`: the `st-260a` row is the last row of the first table, so the new row goes right after it.
- No prerequisite is missing; the story is implementable as written.

## Design

New small module `src/accu_tracker/fetchlog.py` (reused later by st-f073 Wayback, st-ea98 CEA ingest, st-dceb monthly run):

`record_fetch(paths, *, sources_md, row, dataset, as_of, path, created) -> bool`
1. Append one JSON line to `paths.fetch_manifest` with keys `dataset`, `as_of`, `fetched_on` (= `row.fetch_date`), `url` (= `row.url`), `checksum` (= `row.checksum`), `path` (snapshot path relative to `paths.root`, POSIX string), `created` (bool). Open in append mode, one `write` of `json.dumps(..., sort_keys=True) + "\n"`, flush. Create `manifest/` if missing.
2. Look up the existing row with the same `source` via `sources.read_rows`. If none, or if `url`, `licence`, `crs` or `redistribute_public` differ, call `sources.upsert(sources_md, row)` and return True. Otherwise do not touch the file (byte-identical) and return False.

`ingest_register` and `ingest_boundaries` build the same `SourceRow` as today and call `record_fetch` instead of `upsert`. Fetch date and checksum in SOURCES.md therefore record the first fetch or the last change of terms.

## Steps

1. `src/accu_tracker/config.py`: add `FETCH_MANIFEST = Path("manifest") / "fetches.jsonl"` (or inline) and properties `Paths.manifest_dir` (`root / "manifest"`) and `Paths.fetch_manifest` (`manifest_dir / "fetches.jsonl"`). Extend the module docstring to list the layout: `raw/`, `external/`, `interim/`, `curated/`, `reports/` and `manifest/fetches.jsonl` (append-only JSON Lines, one line per fetch). Leave `SUBDIRS` unchanged. Test in `tests/test_config.py`: `fetch_manifest == root / "manifest" / "fetches.jsonl"`, and a check that `config.__doc__` contains `manifest/fetches.jsonl`.
2. `src/accu_tracker/fetchlog.py` and `tests/test_fetchlog.py` (TDD). Tests prove: one line appended per call with exactly the seven keys and the right values (relative posix `path`, bool `created`); two calls give two lines in order; missing `manifest/` dir is created; no SOURCES.md row yet means the row is added and True returned; same terms but new checksum/fetch_date/notes leaves SOURCES.md bytes identical and returns False; changed licence, url, crs or redistribute_public (parametrized) updates the row and returns True; a SOURCES.md with other rows keeps them.
3. `src/accu_tracker/ingest.py`: replace both `upsert` calls with `record_fetch(...)` (dataset, `as_of=snapshot.as_of`, `path=snapshot.path`, `created=snapshot.created`); drop the now-unused `upsert` import; update the module docstring (SOURCES.md row written on first fetch or change of terms, every fetch logged to the manifest). `src/accu_tracker/sources.py`: fix the `PREAMBLE` sentence so it says `accu-tracker ingest` adds a row for a new dataset and updates it only when URL, licence, CRS or `redistribute_public` change, and that per-fetch records are in `<data root>/manifest/fetches.jsonl`. New tests in `tests/test_ingest.py`: each `ingest_register` / `ingest_boundaries` call (including a repeat with identical bytes, `created` false) appends exactly one line with the seven keys; a second ingest of new bytes (new `as_of`, same URL, licence, CRS, redistribute_public) leaves a temp SOURCES.md byte-identical; ingest into a SOURCES.md with no row for the dataset adds it; a SOURCES.md holding a row with a different licence or URL gets that row updated (monkeypatch the licence constant or pre-seed a row with a stale licence/URL). Existing tests must still pass unchanged (they only check the first-ingest row; failed validation still leaves no SOURCES.md and no manifest line because recording happens after `store_snapshot`).
4. `AGENTS.md`: rewrite the first Rules bullet to say each dataset gets a row in `data/SOURCES.md` in the commit that first uses it; every fetch appends a JSON line (`dataset`, `as_of`, `fetched_on`, `url`, `checksum`, `path`, `created`) to `<data root>/manifest/fetches.jsonl`; `accu-tracker ingest` writes the SOURCES.md row only when the dataset has no row or its URL, licence, CRS or `redistribute_public` changed, so fetch date and checksum there mean the first fetch or last change of terms (the monthly timer makes no git writes); keep the redistribute rule. Add `manifest/` to the data-root sentence in the Layout section. Do not touch `data/SOURCES.md`.
5. `docs/research/framework-findings.md`: add one row after the `st-260a` row of the first table. Step `st-9bba`; framework says: template rule that every dataset has a SOURCES.md row with fetch date and checksum (and the template implies the row is rewritten per fetch); what happened: a tracked per-fetch rewrite makes an unattended timer dirty the git tree, so per-fetch facts moved to an untracked JSONL manifest and SOURCES.md changes only on new dataset or changed terms; severity note or friction; classification missing or unclear practice; proposed change: say in the SOURCES.md rule that unattended runs log fetches outside git; where: `src/accu_tracker/fetchlog.py`. State that `geoframe.data.sha256sum` is still used unchanged for snapshot checksums (no new framework helper). Flat prose, no em dashes.
6. Gates (run via `conda run -n accu-tracker`): `pytest -q`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`. Agents never commit, install or touch the network or `~/data`.
