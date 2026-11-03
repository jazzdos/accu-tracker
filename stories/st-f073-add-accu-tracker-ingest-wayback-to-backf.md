---
id: st-f073
title: Add accu-tracker ingest wayback to backfill register snapshots
type: feature
epic: st-82cd
priority: P2
depends_on: [st-9bba]
touches: [README.md, docs/research/framework-findings.md, src/accu_tracker/cli.py, src/accu_tracker/wayback.py, tests/fixtures/wayback/README.md, tests/fixtures/wayback/cdx.json, tests/test_wayback.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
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

## Implementation Notes

- 2026-11-03T03:34:20.522Z: Run rules (Jarrod, 2026-11-03, cloud batch): offline only. Tests use fixture CDX JSON under tests/fixtures/wayback/ and a fake fetch; make no CDX or Internet Archive call, no CER request, no real download, and no 'accu-tracker ingest wayback --yes' or other --yes run outside tests. The data/SOURCES.md acceptance criterion is tested against a temporary SOURCES.md, not the repo's file. Do not touch src/accu_tracker/load_units.py, cea.py or anything for st-ea98, st-db11 or st-b09e (st-b09e handles old headers). Environment: conda is a micromamba shim; run commands as 'conda run -n accu-tracker <cmd>' from the worktree.

## Implementation Plan

# st-f073 plan: `accu-tracker ingest wayback`

Verified against the worktree `/home/user/accu-tracker/.worktrees/st-f073`. The prerequisite st-9bba has merged. `src/accu_tracker/fetchlog.py::record_fetch`, `Paths.fetch_manifest` and the `ingest.py` functions `store_snapshot`, `validate_register_bytes`, `http_fetch`, `Fetch`, `REGISTER_URL`, `REGISTER_LICENCE`, `REGISTER_ATTRIBUTION` all exist as the story assumes. The story is implementable as written. All work is offline; nothing runs `--yes` outside tests, and `data/SOURCES.md` in the repo is not edited. The Wayback row appears there when Jarrod does the real run.

## Facts that shape the design

- `store_snapshot(paths, "register", as_of, data, filename, sidecars)` already dedupes by sha256 against every existing register snapshot. It returns `created=False` for a duplicate, and raises `FileExistsError` when the date folder exists with different bytes.
- `validate_register_bytes` calls `check_header`, which accepts only the 2026-10-20 header. Real 2024 captures with older headers will fail it. The story says header mapping is st-b09e. So a capture that fails validation is not stored and not raised. It is listed as skipped with its reason, and a rerun after st-b09e widens the check stores it.
- `record_fetch(paths, sources_md=, row=, dataset=, as_of=, path=, created=, url=)` writes the manifest line and touches `SOURCES.md` only for a new source row or changed url/licence/crs/redistribute_public. `url=` goes to the manifest only. A rerun leaves `SOURCES.md` byte-identical for free, as long as the row's url, licence, crs and redistribute_public are constants.
- `cli.py::_ingest` currently reads `args.from_file`, which the wayback subparser will not have, so the wayback branch must come first. Tests inject fetches by `monkeypatch.setattr(cli, "http_fetch", fake)`, as `tests/test_cli.py` does for `monthly`. The wayback command must therefore look up `http_fetch` as a `cli` module global at call time.
- Append-only rule: a snapshot folder is never rewritten. "Keep the later capture on a shared date" is therefore done by choosing the later capture before fetching, not by overwriting. The earlier same-date capture is never fetched and is listed as skipped ("superseded"). If a date folder already exists on disk with different bytes (an earlier run or a non-Wayback snapshot), `FileExistsError` is caught, the capture is listed as skipped ("date taken") and nothing is rewritten.

## Design

New module `src/accu_tracker/wayback.py`. `ingest.py` is left alone, because st-b09e changes it.

- Constants: `CDX_URL`, the exact CDX query from the story. `CAPTURE_URL = "https://web.archive.org/web/{timestamp}id_/{original}"`. `WAYBACK_SOURCE = "CER ACCU Scheme project register (Wayback captures)"`. `WAYBACK_ROW_URL = "https://web.archive.org/web/*/" + REGISTER_URL`. `SIDECAR = "wayback.json"`.
- `@dataclass(frozen=True) Capture`: `timestamp`, `original`, `mimetype`, `statuscode`, `digest`, `length`, with properties `as_of` (`YYYY-MM-DD` from the first 8 digits of the timestamp) and `url` (the `id_` URL).
- `parse_cdx(body: bytes) -> list[Capture]`: empty body or `[]` gives `[]`. The first JSON row is the header and columns are looked up by name. Result is sorted by timestamp.
- `is_csv_like(mimetype)`: lower-case, true when it contains `csv`, or is `application/vnd.ms-excel`, or is `application/octet-stream`. Everything else, `text/html` included, is skipped. Keep this set in one constant tuple.
- `@dataclass WaybackResult`: `created: list[Snapshot]`, `duplicates: list[Snapshot]`, `skipped: list[tuple[Capture, str]]`, with `summary()` returning exactly `created N, duplicate N, skipped N`.
- `ingest_wayback(paths, *, sources_md, fetch, today=None) -> WaybackResult`:
  1. `body, _ = fetch(CDX_URL)`, then `parse_cdx`.
  2. Non-CSV captures go to skipped with reason `mimetype <x>`.
  3. Group the remaining captures by `as_of`. Keep only the latest per date. The others go to skipped with reason `superseded by <later timestamp>`.
  4. Process the kept captures in timestamp order. For each one, `data, _ = fetch(capture.url)`.
  5. `validate_register_bytes(data)`. On `ValueError` the capture goes to skipped with reason `invalid register: <msg>`, with no store and no manifest line.
  6. `store_snapshot(paths, "register", capture.as_of, data, REGISTER_FILENAME, {SIDECAR: json.dumps({"timestamp","original","digest"}, indent=2, sort_keys=True)})`. On `FileExistsError` the capture goes to skipped with reason `date taken by different bytes`.
  7. `record_fetch(paths, sources_md=, dataset="register", as_of=snapshot.as_of, path=snapshot.path, created=snapshot.created, url=capture.url, row=SourceRow(source=WAYBACK_SOURCE, url=WAYBACK_ROW_URL, licence=REGISTER_LICENCE, fetch_date=today or utc today, checksum=snapshot.checksum, crs=<same crs text as ingest_register>, redistribute_public="true", notes=<Internet Archive id_ captures, sidecar wayback.json, REGISTER_ATTRIBUTION>))`.
  8. Append the snapshot to `created` or `duplicates`.
  - The raw rows (including the sidecar) are never written for duplicates, which matches the existing dedupe.
  - The CDX listing itself is not a dataset snapshot and is not written to the manifest.

CLI (`src/accu_tracker/cli.py`):
- Add an `ingest wayback` subparser with `--yes` and `--sources` (default `data/SOURCES.md`) only.
- In `_ingest`, handle `args.dataset == "wayback"` before the `from_file` logic. Without `--yes`, print `METERED_MESSAGE` to stderr, return 2, and make no fetch call. With `--yes`, call `ingest_wayback(paths, sources_md=args.sources, fetch=http_fetch)` and print one line per snapshot (`stored <as_of> <path>` or `unchanged <as_of>`), one line per skipped capture (`skipped <timestamp> <reason>`), then `wayback: created N, duplicate N, skipped N`. Catch `OSError` there, print `error: ...` to stderr and return 1.
- Update the module docstring: the metered rule also covers `ingest wayback`.

## Steps (TDD, each test written red first)

1. Fixtures. Create `tests/fixtures/wayback/cdx.json`: a CDX JSON array with the header row `["timestamp","original","mimetype","statuscode","digest","length"]` and 4 data rows, all with original `https://cer.gov.au/document/accu-scheme-project-register-0` and status 200:
   - `20260115093000`, `text/html`
   - `20260301120000`, `text/csv`
   - `20260915093000`, `text/csv`
   - `20261020040810`, `text/csv`
   Digests are distinct 32-character uppercase base32 strings. `tests/fixtures/wayback/README.md` is a short note: the file is hand-written in the CDX `output=json` shape and holds no third-party data. No capture bytes are committed. Tests build CSV bytes from `REGISTER_COLUMNS` (the `_register_bytes` helper pattern in `tests/test_ingest.py`).
2. `tests/test_wayback.py` and `src/accu_tracker/wayback.py`. A fake fetch is a class or closure that serves `CDX_URL` from the fixture JSON and each capture URL from a `{url: bytes}` dict, records every requested URL, and raises `AssertionError` on an unknown URL. The seeded existing snapshot is made with `store_snapshot` using the bytes of the 20261020040810 capture, at as_of `2026-10-20`. Tests:
   - `test_parse_cdx_*`: the header row is dropped, captures are sorted, `as_of` and `url` are right, and an empty body gives `[]`.
   - `test_fixture_run_counts`: result is created 2, duplicate 1, skipped 1. The folders `raw/register/2026-03-01` and `raw/register/2026-09-15` exist. The capture requests (every URL except `CDX_URL`) are exactly the 3 CSV `id_` URLs and the html one is never requested. This proves acceptance criterion 2.
   - `test_capture_urls_match_pattern`: every capture URL matches `^https://web\.archive\.org/web/\d{14}id_/https://cer\.gov\.au/document/accu-scheme-project-register-0$`.
   - `test_sidecar`: each new folder holds `wayback.json` with `timestamp`, `original` and `digest` equal to the CDX row.
   - `test_same_date_keeps_later`: two CSV captures `20260301090000` (bytes X) and `20260301150000` (bytes Y) with different valid bytes. No exception is raised, exactly one folder `2026-03-01` exists holding Y, X's URL is never requested, and the skipped reason mentions superseded.
   - `test_date_taken_is_skipped_not_raised`: a pre-existing `2026-03-01` folder with different bytes is left untouched and the capture is skipped as date taken.
   - `test_invalid_header_is_skipped`: a CSV-typed capture whose body is HTML is skipped, with no folder and no exception.
   - `test_sources_row_added_then_stable`: against a temp `SOURCES.md`, run 1 adds exactly one row with source `WAYBACK_SOURCE`, licence `REGISTER_LICENCE` and `redistribute_public` true, and the file bytes after run 2 equal the bytes after run 1.
   - `test_manifest_lines`: one line per stored or duplicate capture, `dataset == "register"`, `url` is the `id_` URL, and `created` is `[true, true, false]` in timestamp order.
   - `test_rerun_creates_nothing`: a second run on the same fixtures has created 0 and duplicate 3, and the set of directories under `raw/register` is unchanged. This proves criterion 7.
3. CLI tests, also in `tests/test_wayback.py` (they fake `cli.http_fetch`):
   - `test_cli_without_yes_refuses`: `main(["--data-root", tmp, "ingest", "wayback", "--sources", S])` returns 2, stderr contains `metered`, and a forbidden fake `cli.http_fetch` is never called. This proves criterion 1.
   - `test_cli_with_yes_prints_summary`: with `cli.http_fetch` monkeypatched to the fake, exit code is 0 and stdout contains `created 2, duplicate 1, skipped 1`.
   - `test_cli_fetch_error_exits_1`: an `OSError` from the fake gives exit 1 and `error:` on stderr.
4. `src/accu_tracker/cli.py` as designed above.
5. Docs. Add a line under the README Quick start: `accu-tracker ingest wayback --yes   # one-off backfill from Internet Archive captures of the register CSV, about 7.5 MB; stores bytes only, captures with an older header are listed as skipped until the header-mapping story lands`. Add a row to the first table of `docs/research/framework-findings.md` in the same 7-column format, after the last `st-*` row. Step `st-f073`. Record the actual framework touchpoints, or state that none was observed in the session. A candidate observation: the template's SOURCES.md and raw-snapshot rules do not say how to backfill from a web archive (a second source row for the same dataset, a capture-date `as_of`, a provenance sidecar). Flat prose, no em dashes.
6. Gates, each as its own command from the worktree: `conda run -n accu-tracker ruff check src tests notebooks`; `conda run -n accu-tracker ruff format --check src tests notebooks`; `conda run -n accu-tracker mypy src`; `conda run -n accu-tracker pytest -q`. The whole suite must stay green, and `tests/test_cli.py` and `tests/test_ingest.py` pass unchanged.

## Out of scope and risks

- Nothing touches `load_units.py`, `cea.py`, `schema.py`, or the st-ea98, st-db11 and st-b09e work.
- On the real run, 2024 captures with old headers will be skipped. This is expected and is st-b09e's trigger to widen `validate_register_bytes`.
- A later-appearing capture on a date that already has a snapshot is skipped, not swapped in, because raw snapshots are append-only.
