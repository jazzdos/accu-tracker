---
id: st-3013
title: "Add `accu-tracker ingest offsets` with paged fetch, count check and append-only snapshots"
type: feature
epic: st-64d0
priority: P2
depends_on: [st-8eb5, st-a744]
touches: [AGENTS.md, README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/config.py, src/accu_tracker/ingest.py, src/accu_tracker/offsets.py, tests/fixture_root.py, tests/offsets_service.py, tests/test_cli_offsets.py, tests/test_fixture_root.py, tests/test_offsets.py, tests/test_offsets_docs.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

Add the ingest of the WA Offsets Register, layer 58 of the SLIP Environment map service, as a new module `src/accu_tracker/offsets.py`, following how `src/accu_tracker/cea.py` added a source: a function that takes an injected `Fetch` (`ingest.Fetch`, so tests never touch the network), `ingest.http_fetch` for the real thing, `fetchlog.record_fetch` for the manifest line, and a subcommand under `ingest` in `src/accu_tracker/cli.py` that refuses to download without `--yes`. Design: `docs/plans/2026-11-15-offsets-register-design.md`, section 2.

Query endpoint: `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58/query`. First ask for the count (`where=1=1&returnCountOnly=true&f=json`). Then page with `where=1=1`, `outFields=*`, `outSR=7844`, `f=json`, `orderByFields=objectid`, `resultOffset` and `resultRecordCount` (default page size 500, set by `--page-size`). The service supports pagination and has `maxRecordCount` 10000. Store Esri JSON, not GeoJSON, because each Esri JSON page states its `spatialReference` and the project never infers a CRS from coordinates. An ArcGIS error arrives with HTTP 200 as a body with an `error` key.

A raw snapshot is `raw/offsets/<as_of>/` holding every page exactly as received (`page-0001.json` and so on) and a sidecar `snapshot.json` (query URL, count, page size, page file names with their SHA-256, fetch date). The snapshot checksum is the SHA-256 of the page bytes concatenated in page order. `as_of` is the fetch date (`ingest._today()`), or `--as-of`. Snapshots are append-only as for the other sources: identical content to an existing snapshot is discarded, and different content for an existing `as_of` is refused. Add the paths to `config.Paths` (an offsets raw folder and a list of its snapshots) and `offsets` to `ingest.Dataset` where that helps.

The source row already exists in `data/SOURCES.md` (Source `WA Offsets Register - Offsets (DWER-078)`, URL the layer URL without `/query`, CRS `EPSG:7844`, `redistribute_public` false). Call `record_fetch` with `keep_existing_terms=True` so the row's licence and `redistribute_public` are never rewritten by a fetch.

Add `--estimate`: with `--yes` it requests the count and one page of at most 25 features, prints the row count and an estimated total download size, and stores nothing. Jarrod uses it to see the size before the first real fetch.

Add a helper to `tests/fixture_root.py` that lays the fixture snapshots from `tests/fixtures/offsets/` under a data root in the raw layout, for later stories.

Do not run the real fetch in this story. Standing rules: tests use no network and install nothing; docs and messages are flat factual prose with no em dashes; the offsets row stays `redistribute_public` false.

## Acceptance Criteria

- [ ] `accu-tracker ingest offsets` without `--yes` exits 2, prints the metered-connection message and makes no request; a test uses a fetch function that fails when called
- [ ] With a fake fetch serving the 2026-10-15 fixture, the command writes `raw/offsets/<as_of>/` holding every page byte for byte plus `snapshot.json`, and appends one line to `manifest/fetches.jsonl` with `dataset` `offsets`, the `as_of`, the query URL, the snapshot checksum, the relative path and `created` true
- [ ] A test asserts on the recorded request URLs: the first is a count request; every page request has `f=json`, `outSR=7844`, `outFields=*`, `orderByFields=objectid`, `resultRecordCount` equal to the page size and a `resultOffset` that advances by the page size
- [ ] When the features over all pages differ in number from the count, when an `objectid` repeats across pages, or when the count is zero, nothing is written under `raw/offsets/`, no manifest line is appended, and the command exits non-zero naming the numbers
- [ ] A page whose `spatialReference` has neither `wkid` nor `latestWkid` 7844, a page with an `error` key, and a page whose `fields` list lacks any of the 30 expected fields each stop the ingest with nothing written; the message names the spatial reference, the error message or the missing field
- [ ] A second ingest of identical content creates no folder, appends a manifest line with `created` false and exits 0; an ingest of different content for an existing `as_of` exits non-zero and leaves the existing folder unchanged
- [ ] With the offsets row present in the sources file, an ingest leaves that file byte-identical; with no row, the row is written with `redistribute_public` false
- [ ] `accu-tracker ingest offsets --estimate --yes` makes exactly two requests (the count and one page of at most 25 features), prints the row count and an estimated size, and writes nothing under the data root; without `--yes` it exits 2
- [ ] `--as-of YYYY-MM-DD` sets the snapshot folder name and an invalid value is refused
- [ ] `AGENTS.md` names `raw/offsets/<as_of>/` in the append-only rule and lists `offsets` in the layout line; `README.md` documents `ingest offsets`, `--page-size` and `--estimate`
- [ ] `docs/research/framework-findings.md` has a new entry on ingesting from an ArcGIS REST service

## Implementation Notes

- 2026-11-15T00:57:27.310Z: Live probe of the service on 2026-11-15, approved by Jarrod; facts in docs/research/2026-11-15-wa-offsets-service-probe.md. The requests this story specifies work on the service as written. The count request returned {"count": 1813}. Pages requested with where=1=1, outFields=*, outSR=7844, f=json, orderByFields=objectid, resultOffset and resultRecordCount=25 returned objectid 1 to 25 and then 26 to 50, with exceededTransferLimit true and spatialReference {"wkid": 7844, "latestWkid": 7844}. A repeated request was byte-identical. Size: about 2,800 B per feature uncompressed (about 5.1 MB for the layer) and about 410 B per feature with gzip. ingest.http_fetch sends no Accept-Encoding header, so the ingest downloads the uncompressed size; do not add compression in this story. The form of exceededTransferLimit on the last page and an error body were not observed, so the tests cover a last page with the key absent and one with it false.

## Implementation Plan

# st-3013 plan: ingest of the WA Offsets Register (layer 58)

Verified in the worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-3013` (HEAD a1a0039): `src/accu_tracker/offsets.py` does not exist; `cea.py`, `ingest.py` (`Fetch`, `http_fetch`, `Snapshot`, `Dataset`, `validate_as_of`, `_today`, `existing_checksums`), `fetchlog.record_fetch(keep_existing_terms=...)`, `config.Paths`, `cli.py` (`METERED_MESSAGE`, `_positive_int`, `main` catching `ValueError`/`FileExistsError` as exit 1), `budget.format_bytes`, the invented fixture `tests/fixtures/offsets/{2026-10-15,2026-11-15}/{count.json,page-0001.json,page-0002.json}` (14 features, pages of 8 and 6, page 1 has `exceededTransferLimit` true, page 2 omits the key) and the SOURCES.md row `WA Offsets Register - Offsets (DWER-078)` (URL = layer URL without `/query`, CRS `EPSG:7844`, `redistribute_public` false) all exist as the story says. The probe note `docs/research/2026-11-15-wa-offsets-service-probe.md` is present. No prerequisite is missing.

Key design decisions
- Pages are validated entirely in memory before anything is written, so every failure leaves `raw/offsets/` and the manifest untouched. The snapshot folder is built in a hidden temp folder inside `raw/offsets/` and renamed into place, so a crash cannot leave a half snapshot.
- Paging rule: request `resultOffset` 0, N, 2N, ...; stop after a page with no features or whose `exceededTransferLimit` is absent or false; stop with an error if more than `ceil(count/page_size)+1` pages are requested. Then compare the feature total with the count.
- `Snapshot.path` for offsets is the snapshot folder, so the manifest `path` is `raw/offsets/<as_of>`. The manifest `url` is the query endpoint (no parameters). The checksum is the SHA-256 of the page bytes concatenated in page order. Existing snapshots are re-hashed from their page files (not from the sidecar) for the duplicate check.
- `--estimate` reuses the page validation, makes exactly two requests (count, one page of 25) and estimates total bytes as `pages * envelope + count * bytes_per_feature`, where the envelope is the page bytes minus the compact-JSON bytes of its features. Uncompressed size, because `http_fetch` sends no `Accept-Encoding`.

## Steps

1. `src/accu_tracker/config.py`, `src/accu_tracker/ingest.py`, new `src/accu_tracker/offsets.py`, new `tests/offsets_service.py` (fake service helper), new `tests/test_offsets.py`. Batch 1, task `core`. Tests prove: request URLs and parameters, page validation failures write nothing, count and objectid checks, byte-for-byte snapshot with sidecar, manifest line fields, dedupe and append-only behaviour, SOURCES.md left byte-identical when the row exists and written with `redistribute_public` false when absent, `as_of` validation, estimate makes two requests and stores nothing.
2. `src/accu_tracker/cli.py`, `tests/test_cli_offsets.py`. Batch 2, task `cli`. Tests prove: no `--yes` exits 2 with the metered message and makes no request (for the ingest and for `--estimate`), `--estimate --yes` makes two requests and writes nothing, exit codes 1 with messages naming the numbers, invalid `--as-of` refused, `--page-size` reaches the requests.
3. `tests/fixture_root.py`, `tests/test_fixture_root.py`. Batch 2, task `fixture-helper`. Test proves the helper lays the fixture snapshots in the same tree a real ingest produces.
4. `AGENTS.md`, `README.md`, `docs/research/framework-findings.md`. Batch 2, task `docs`. A small test in `tests/test_offsets_docs.py` pins the AGENTS.md and README wording and the absence of em dashes in the new text.
5. Verification after both batches, in order, one command per line: `conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. The real fetch is never run.
