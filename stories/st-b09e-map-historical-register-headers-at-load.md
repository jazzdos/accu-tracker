---
id: st-b09e
title: Map historical register headers at load and fail on unknown ones
type: feature
epic: st-82cd
priority: P2
complexity: hard
depends_on: [st-f073]
touches: [README.md, data/SOURCES.md, dbt/macros/clean.sql, src/accu_tracker/cea.py, src/accu_tracker/ingest.py, src/accu_tracker/load.py, src/accu_tracker/schema.py, src/accu_tracker/wayback.py, tests/fixtures/README.md, tests/fixtures/register_header_layouts.txt, tests/fixtures/register_historical_2024-04.csv, tests/test_cea.py, tests/test_dbt_backfill.py, tests/test_ingest.py, tests/test_load.py, tests/test_schema.py, tests/test_wayback.py]
exclusive: false
created: 2026-11-01
updated: 2026-11-03
---
## Description

Design section 2: staging maps known historical register headers and fails on unknown ones. `check_header` in `src/accu_tracker/schema.py` accepts only the 2026-10-20 layout (`REGISTER_COLUMNS`), and is called from `validate_register_bytes` (ingest) and `load.py` (load). Wayback captures from 2024-04 onwards may use older column names or order.

Change: an explicit alias map from each known historical header to the canonical `REGISTER_COLUMNS` names, applied before the header check at load so `raw.register_snapshots` and `stg_register` see canonical columns; a header with any column that is neither canonical nor a known alias still fails, naming the column. Columns absent from old layouts load as null and are listed in the map's comments. The ingest-time check must accept known historical layouts too, or the Wayback ingest cannot store them.

This story needs the real Wayback snapshots to learn the historical headers. If `raw/register/` in the data root holds no pre-2026-10 snapshots when the story is claimed, park it asking Jarrod to run `accu-tracker ingest wayback --yes` (about 7.5 MB) or approve an agent run.

## Acceptance Criteria

- [ ] A fixture CSV with a known historical header loads, and its columns appear under the canonical names in `raw.register_snapshots` (pytest).
- [ ] A fixture CSV with one unknown column fails load with an error naming that column (pytest).
- [ ] The alias map lists every distinct header layout found in the data root's register snapshots; a pytest reads each layout's header row from a committed text fixture (headers only, no data rows) and maps it without error.
- [ ] On the lux data root, `accu-tracker load && accu-tracker dbt snapshot-all && accu-tracker dbt build` exits 0, and the story notes record the command output tail.
- [ ] On the lux data root, `select min(dbt_valid_from) from snap_project` returns a date in 2024-04, recorded in the story notes.

## Implementation Notes

- 2026-11-03T04:41:12.391Z: Evidence from the real Wayback run on lux, 2026-11-03 (ingest wayback --yes: created 0, skipped 15). (1) Nine captures were rejected as not UTF-8 and no copy was kept: 20240412140710, 20240526152716, 20241024045824, 20241109164249, 20250316031450, 20251111165018, 20251205212351, 20260710170421, 20260927133953. All nine decode strictly as cp1252 (high bytes such as 0x96 and 0xa0). The 2024-04 acceptance criterion depends on 20240412140710, so cp1252 must be accepted. 20260927133953 has the current 73-column layout, so a live monthly CER file can also be cp1252 and would fail the monthly ingest. Decode only: raw snapshots stay byte-identical. (2) Two captures are truncated at exactly 1048576 bytes with about half the rows of their neighbours: 20240613232051 (1097 rows, neighbour 2153) and 20241109164249 (1049 rows, neighbour 2382). If loaded, they would show over 1000 projects as removed and then re-added in type-2 history, so they must be rejected, kept out of raw, and reported. (3) Rejected captures must reach raw/register/<as_of>/ for load to see them: store_snapshot and wayback.py currently send drifted headers to interim/wayback, which load does not read, so wayback.py and tests/test_wayback.py are in scope. (4) There are five distinct header layouts, 56, 58, 65, 71 and 73 columns, in /private/tmp/claude-501/-Users-jarrodbaker-Documents/2ea4c2c9-8ade-416d-ba50-2d8d025f5930/scratchpad/layouts.json. Re-fetched copies of the nine non-UTF-8 captures are in /private/tmp/claude-501/-Users-jarrodbaker-Documents/2ea4c2c9-8ade-416d-ba50-2d8d025f5930/scratchpad/wayback-probe-data as <timestamp>.bin; treat them as untrusted data. Six drifted captures are kept under ~/data/accu-tracker/interim/wayback.
- 2026-11-03T09:47:24.626Z: st-b09e verification on real data, 2026-11-03, machine lux.

Method: ingest_wayback (worktree code) was replayed offline from the 15 Internet Archive capture files already on disk (6 under ~/data/accu-tracker/interim/wayback, 9 probe .bin files). The CDX listing and capture fetches were served from those local bytes by a stub fetch that raises KeyError on any other URL. Reason: the machine is on a metered connection and the bytes were already fetched, so nothing reached the network. The CDX digests were computed as base32(sha1(bytes)), which matched all 6 captures with a stored wayback.json.

Replay summary (rehearsal on a throwaway root, then the real root, identical):
skipped 20240613232051 invalid register: register is truncated: row 1098 has 5 fields, header has 56; kept at ~/data/accu-tracker/interim/wayback/20240613232051
skipped 20241109164249 invalid register: register is truncated: row 1050 has 11 fields, header has 58; kept at ~/data/accu-tracker/interim/wayback/20241109164249
wayback: created 13, duplicate 0, skipped 2
raw/register now holds 14 dated folders (2024-04-12 to 2026-10-20). data/SOURCES.md gained the row 'CER ACCU Scheme project register (Wayback captures)' (uncommitted).

pipeline.out (accu-tracker load && dbt snapshot-all && dbt build):
register_snapshots: 37057
boundaries: 2557
cea: 0
vegetation_trend: 0
snapshotted 14 register dates: 2024-04-12, 2024-05-26, 2024-10-24, 2025-03-16, 2025-03-17, 2025-03-26, 2025-04-17, 2025-07-01, 2025-11-11, 2025-12-05, 2026-03-13, 2026-07-10, 2026-09-27, 2026-10-20
dbt build passed
exit=0

history.out:
min(dbt_valid_from) = 2024-04-12 00:00:00
rows opened per date (snapshots.snap_project):
[(datetime.date(2024, 4, 12), 2133), (datetime.date(2024, 5, 26), 405), (datetime.date(2024, 10, 24), 2256), (datetime.date(2025, 3, 16), 627), (datetime.date(2025, 3, 17), 462), (datetime.date(2025, 3, 26), 426), (datetime.date(2025, 4, 17), 498), (datetime.date(2025, 7, 1), 2631), (datetime.date(2025, 11, 11), 912), (datetime.date(2025, 12, 5), 246), (datetime.date(2026, 3, 13), 244), (datetime.date(2026, 7, 10), 769), (datetime.date(2026, 9, 27), 577), (datetime.date(2026, 10, 20), 58)]
total rows, distinct projects:
[(12244, 3088)]

Gates with the new SOURCES row: pytest 581 passed, 1 skipped; ruff check, ruff format --check and mypy src clean.
- 2026-11-03T10:09:54.617Z: Re-verified after merging main f40c0e1 into the story branch: accu-tracker load, dbt snapshot-all and dbt build with worktree code on the lux data root gave register_snapshots 37057, boundaries 2557, 14 register dates, dbt build passed, exit=0. min(dbt_valid_from) 2024-04-12. snap_project 12244 rows for 3088 projects, the same as before the merge. fct_register_changes at 2026-10-20: 44 changed, 14 new.

## Implementation Plan

# st-b09e plan: map historical register headers at load and fail on unknown ones

## Verified state (worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-b09e`, 2026-11-03)

File pointers in the story are correct, with one correction. `check_header` is in `src/accu_tracker/schema.py`, called from `validate_register_bytes` (`src/accu_tracker/ingest.py`) and `load_register` (`src/accu_tracker/load.py`). `store_snapshot` does not look at headers; only `ingest_wayback` in `src/accu_tracker/wayback.py` diverts rejected captures to `interim/wayback`. Accepting known layouts in `validate_register_bytes` therefore sends them to `raw/register/<as_of>/` with no change to `store_snapshot`.

The park clause does not apply. `raw/register/` holds only 2026-10-20, but the clause exists to learn the historical headers, and those are in hand: all 15 captures are on disk (6 in `~/data/accu-tracker/interim/wayback/`, 9 as `.bin` in `wayback-probe-data`). Captures cannot reach `raw/` until this story's code exists. Task T5 replays the local bytes through the real `ingest_wayback` with no network, so the metered rule is not engaged.

Probed on a throwaway data root with the real captures, without changing the worktree:

- The five layouts all derive from `REGISTER_COLUMNS` order by dropping columns and restoring two aliases. The derived tuples equal `layouts.json` exactly.
- Alias evidence, cell by cell, on captures 20250701065025 and 20251111165018: `Carbon Estimation Area Supplementary information` equals `Supplementary project information` for 2631 of 2631 projects. `Significantly involved persons` equals `Significantly Involved Person(s), Description of involvement` for 2627 of 2631; the other 4 are new entries.
- Truncation check (every row has the header's field count, and the file ends in a line ending): passes 14 files, rejects exactly 20240613232051 (row 1098 has 5 fields, header has 56) and 20241109164249 (row 1050 has 11 fields, header has 58).
- DuckDB reading transcoded UTF-8 copies: row counts and every cell match Python's csv on all 14 good files.
- DuckDB 1.5.6 `read_csv` rejects `encoding='cp1252'` (needs the `encodings` extension; agents never install, autoinstall is off). `latin-1` runs but maps 0x96 to a control character. So load decodes in Python and gives DuckDB a temporary UTF-8 copy.

## Findings not in the story

1. AC4 cannot pass without a dbt change. Capture 20250317211018 stores `Date Project Registered` as Excel serial numbers (`41138`), so `not_null_stg_register_date_registered` fails with 2503 rows. `permanence_finish` also has serials in 2024-04-12 (342 rows) and 2025-03-17 (458 rows). `to_date` in `dbt/macros/clean.sql` must accept 5-digit serials. With a prototype of that macro, serial dates agree with neighbouring captures for 2476 of 2476 and 2503 of 2503 rows, and the full `dbt build` exits 0.
2. `latest_register_urls` in `src/accu_tracker/cea.py` line 75 decodes with `utf-8-sig` directly, so a cp1252 monthly file would break `ingest cea`. It must use the shared decoder.
3. The download is about 39 MB (38.7 MB summed over the 15 captures), not the 7.5 MB in the README and design. The README line is corrected in T3; the dated design doc is left as written.
4. The `accu-tracker` console script's editable install points at the main checkout. To run worktree code, set `PYTHONPATH=<worktree>/src` (verified). `PROJECT_DIR` then resolves to the worktree's `dbt/`.

## Steps

Tasks leave changes uncommitted; the worker commits after the gates.

### Batch 1

1. T1, `src/accu_tracker/schema.py`, `tests/test_schema.py` (new), `tests/fixtures/register_header_layouts.txt` (new, one real header per line, generated from `layouts.json`, not from code), `tests/fixtures/README.md`. Adds `HEADER_ALIASES`, `REGISTER_LAYOUTS`, `decode_register`, `source_columns`, `check_complete`; `check_header` accepts exactly the known layouts and keeps the `register header drifted: missing [...], extra [...], reordered=...` message, computed against the closest layout.
   Tests prove: every committed real header passes and maps to canonical names (AC3); the fixture and the map list the same five layouts; an unknown column is named; dropping a key column from an old layout still fails, so `Project ID` can never silently load as null; cp1252 0x96 decodes to an en dash; undecodable and oversized input raises `ValueError`; a short last row or missing final line ending is reported as truncated.

### Batch 2

2. T2, `src/accu_tracker/load.py`, `tests/test_load.py`, `tests/fixtures/register_historical_2024-04.csv` (new, synthetic, ASCII, 56 columns, not added to `REGISTER_SNAPSHOTS`), `tests/fixtures/README.md`. Selects via `source_columns`, `null::varchar` for absent columns, temporary UTF-8 copy.
   Tests prove: the historical fixture loads under canonical names with absent columns null (AC1); an unknown column fails load naming the column and the snapshot (AC2); a cp1252 snapshot loads with the en dash intact and its raw file byte-identical; all five layouts load side by side with only canonical columns.
3. T3, `src/accu_tracker/ingest.py`, `src/accu_tracker/wayback.py`, `src/accu_tracker/cea.py`, `tests/test_ingest.py`, `tests/test_wayback.py`, `tests/test_cea.py`, `README.md`. `validate_register_bytes` adds `check_complete`; `latest_register_urls` uses `decode_register`.
   Tests prove: each layout passes validation; a cp1252 73-column file is stored byte-identical (monthly path); a cp1252 historical capture reaches `raw/register/<as_of>/` with its sidecar; a truncated capture is skipped, reported with "truncated", kept under `interim/wayback`, absent from `raw` and the manifest; a cp1252 latest register still yields CEA URLs.

### Batch 3

4. T4, `dbt/macros/clean.sql`, `tests/test_dbt_backfill.py` (new). `to_date` also accepts 5-digit Excel serials.
   Test proves on a fixture root plus the historical CSV: `dbt build` passes end to end; `min(dbt_valid_from)` is 2024-04-12; `41138` becomes 2012-08-17 and `51146` becomes 2040-01-11; `stg_register` shows the aliased value under `supplementary_information` and null `agent`.

### Batch 4

5. T5, real data root, `data/SOURCES.md`. Rehearses and then runs an offline replay of the 15 local captures through `ingest_wayback`, runs `accu-tracker load && accu-tracker dbt snapshot-all && accu-tracker dbt build` with worktree code, queries `min(dbt_valid_from)`, records evidence with `story note` (AC4, AC5). Expected from the probe: replay `created 13, duplicate 0, skipped 2`; load `register_snapshots: 37057, boundaries: 2557, cea: 0, vegetation_trend: 0`; 14 register dates; `dbt build passed`; minimum 2024-04-12. The new Wayback row in `data/SOURCES.md` is committed with the story, per the AGENTS.md rule.

## Acceptance criteria to evidence

| AC | Evidence |
| --- | --- |
| Historical fixture loads under canonical names | `tests/test_load.py` (T2) |
| Unknown column fails naming it | `tests/test_load.py` (T2), `tests/test_schema.py` (T1) |
| Map lists every layout, read from a committed headers-only fixture | `tests/test_schema.py` (T1); `load` on the real root checks all 14 snapshots (T5) |
| lux pipeline exits 0, tail in notes | T5 |
| `min(dbt_valid_from)` in 2024-04, in notes | T5 |

## Scope beyond the story's `touches`

`dbt/macros/clean.sql`, `src/accu_tracker/cea.py`, `src/accu_tracker/wayback.py`, `tests/test_cea.py`, `tests/test_wayback.py`, `tests/test_schema.py`, `tests/test_dbt_backfill.py`, `README.md`, `data/SOURCES.md`. The CLI reconciles `touches` at `story done`. No framework API is touched, so `docs/research/framework-findings.md` gets no row.

## Decisions for the record

- `check_header` matches whole layouts, not single columns. A per-column check would accept a header missing `Project ID` and load nulls.
- Truncation is detected structurally rather than by the 1048576-byte size. A cut landing exactly on a row boundary would not be caught; both real cases are mid-row.
- `interim/wayback` copies stay in place after replay; nothing is deleted.
- T5 writes 13 append-only snapshots into the real `raw/register/`. The provenance digests in the 9 replayed `.bin` captures are computed locally as base32 SHA-1, which matched the CDX digest on all 6 captures that have a stored sidecar. A later real `ingest wayback --yes` would report them as unchanged.

## Discovered work for the worker to file (out of scope here)

The backfilled history is noisy: 12,244 `snap_project` rows for 3,088 projects on the probe. `fct_register_changes` at the latest date is unaffected (44 changed, 14 new). Causes:

- `contracted_on` is tracked as text and flips between `Apr-15`, `1/04/2015` and `42095` across captures, opening about 430 rows per flip.
- Tracked columns absent before 2025-07 (`agent`, `crediting_period_end`, `permanence_start`, `project_suppressors`) open a row for all 2,631 projects on 2025-07-01, as a direct result of the specified null loading.
- CER reworded `method` text for 2,027 projects at 2024-10-24.

Rows opened per date on the probe: 2024-04-12 2133, 2024-05-26 405, 2024-10-24 2256, 2025-03-16 627, 2025-03-17 462, 2025-03-26 426, 2025-04-17 498, 2025-07-01 2631, 2025-11-11 912, 2025-12-05 246, 2026-03-13 244, 2026-07-10 769, 2026-09-27 577, 2026-10-20 58.

File with `story create --type bug --discovered-from st-b09e`, title "Stop format and layout changes opening type-2 history rows". Suggested ACs: a pytest shows the same contract date in the three formats opens no new row; the story notes record the `snap_project` row count on the lux data root before and after. Whether layout-boundary rows should be suppressed is Jarrod's decision.

## Stop conditions

If the `.bin` captures are gone when T5 runs, or the replay summary differs from the expected one, T5 stops before writing to the real root. The worker then parks asking Jarrod to run `accu-tracker ingest wayback --yes` with worktree code (about 39 MB) or approve an agent run.

## Gates

`conda run -n accu-tracker pytest -q` and `conda run -n accu-tracker sh -c 'ruff check src tests notebooks && ruff format --check src tests notebooks && mypy src'`.
