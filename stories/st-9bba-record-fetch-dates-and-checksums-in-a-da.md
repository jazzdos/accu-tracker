---
id: st-9bba
title: Record fetch dates and checksums in a data-root manifest
type: feature
epic: st-82cd
priority: P1
depends_on: []
touches: [src/accu_tracker/ingest.py, src/accu_tracker/sources.py, src/accu_tracker/config.py, tests/test_ingest.py, tests/test_sources.py, tests/test_config.py, AGENTS.md]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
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
