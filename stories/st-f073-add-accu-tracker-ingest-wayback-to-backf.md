---
id: st-f073
title: Add accu-tracker ingest wayback to backfill register snapshots
type: feature
epic: st-82cd
priority: P2
depends_on: [st-9bba]
touches: [src/accu_tracker/ingest.py, src/accu_tracker/wayback.py, src/accu_tracker/cli.py, tests/test_wayback.py, tests/fixtures/wayback/**]
exclusive: false
created: 2026-11-01
updated: 2026-11-01
---
## Description

Design section 2: a one-off `accu-tracker ingest wayback --yes` backfills register history from Internet Archive captures, so `snap_project` can start in 2024-04. The brainstorm session found about 15 CSV captures of `https://cer.gov.au/document/accu-scheme-project-register-0` from 2024-04 to 2026-09, irregularly spaced (about 7.5 MB in total).

Steps: query the CDX API (`https://web.archive.org/cdx/search/cdx?url=cer.gov.au/document/accu-scheme-project-register-0&output=json&fl=timestamp,original,mimetype,statuscode,digest,length&filter=statuscode:200&collapse=digest`); skip captures whose mimetype is not CSV-like (record them as skipped); fetch each remaining capture from `https://web.archive.org/web/<timestamp>id_/<original>` (the `id_` form returns the original bytes with no Wayback banner); validate with `validate_register_bytes`; store through `store_snapshot(paths, "register", <capture date>, ...)` so the existing checksum dedupe discards duplicates, with a `wayback.json` sidecar (timestamp, original, digest). Process captures in timestamp order; when two captures share a date with different bytes, keep the later one (avoid `store_snapshot`'s `FileExistsError`). Every fetch goes to the data-root manifest; `data/SOURCES.md` gains one row for the Wayback-sourced register (CER licence CC BY 4.0, `redistribute_public` true) via the manifest-aware helper.

Header differences in old captures are a separate story; this one only stores bytes. Tests are offline: fixture CDX JSON under `tests/fixtures/wayback/` and a fake fetch.

## Acceptance Criteria

- [ ] `accu-tracker ingest wayback` without `--yes` exits non-zero and makes no fetch call (pytest).
- [ ] Given a fixture CDX listing with 3 CSV captures (one byte-identical to an existing snapshot) and 1 `text/html` capture, `ingest wayback --yes` fetches only the 3 CSV `id_` URLs, writes 2 new snapshot folders under `raw/register/<capture date>/`, and prints created 2, duplicate 1, skipped 1 (pytest).
- [ ] Every requested capture URL matches `https://web.archive.org/web/<14 digits>id_/<original>` (pytest).
- [ ] Each new snapshot folder contains `wayback.json` with `timestamp`, `original` and `digest` (pytest).
- [ ] Two captures on the same date with different bytes leave one snapshot holding the later capture's bytes and raise no error (pytest).
- [ ] `data/SOURCES.md` gains the Wayback row on the first run and is byte-identical after a rerun (pytest).
- [ ] A rerun on the same fixtures creates no snapshot folder (pytest).
