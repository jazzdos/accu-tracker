---
id: st-2a4a
title: Stop ingest cea resetting a CEA row that was set to true
type: bug
priority: P3
depends_on: []
discovered_from: st-5986
touches: [AGENTS.md, README.md, src/accu_tracker/cea.py, src/accu_tracker/fetchlog.py, tests/test_cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-14
parked_complexity: routine
---

## Description

ingest_cea always passes CEA_REDISTRIBUTE_PUBLIC false (src/accu_tracker/cea.py:63 and :208), and fetchlog.record_fetch rewrites a row whose redistribute_public differs. After the CEA row in data/SOURCES.md is set to true the next ingest cea silently resets it, which dirties the tracked file and withholds cea.geojson and every CEA trend row with no signal as to why. It fails closed. Fix by keeping an existing row's redistribute_public and licence once a row exists, so data/SOURCES.md is the only authority after the first fetch. Held while no publish is assumed; it must be done before any public flip.

## Acceptance Criteria

- [ ] ingest cea keeps the redistribute_public value of an existing row
- [ ] A test sets the CEA row to true then runs ingest cea and asserts the row is unchanged
- [ ] A first fetch with no row still records false

## Implementation Plan

## Findings from the worktree

- `src/accu_tracker/cea.py` builds the CEA `SourceRow` with `licence=CEA_LICENCE` and `redistribute_public=CEA_REDISTRIBUTE_PUBLIC` ("false") on every `record_fetch` call (line ~193-210).
- `src/accu_tracker/fetchlog.py::record_fetch` compares the existing row to the new one with `_same_metadata` (url, licence, crs, redistribute_public) and calls `upsert` when they differ. So a CEA row set to true differs from the hard-coded false and is rewritten. This is the bug.
- `record_fetch` is also used by `ingest.py` (register, boundaries) and `wayback.py`; those must keep their current behaviour, so the fix is opt-in per caller.
- Existing test `test_sources_row_is_added_once_with_the_spike_licence` in `tests/test_cea.py` already covers the first-fetch case (row added with false, rerun makes no write). `tests/test_cea.py` helpers available: `run`, `seed_register`, `RecordingFetch`, `bodies_for`, `SUBSET`, `CEA_SOURCE`, `CEA_LICENCE`, `CEA_URL_TEMPLATE`, `read_rows`, `paths` fixture. `sources.upsert` and `SourceRow` give a way to pre-seed a row.
- Do not edit `data/SOURCES.md` or anything under `stories/`.

## Steps

1. `src/accu_tracker/fetchlog.py`: add keyword-only parameter `keep_existing_terms: bool = False` to `record_fetch`. When True and a row for `row.source` already exists, build `effective = dataclasses.replace(row, licence=existing.licence, redistribute_public=existing.redistribute_public)` and use it for the `_same_metadata` comparison and for `upsert`. When there is no existing row, or the flag is False, behaviour is unchanged (first fetch records the caller's values). Update the docstring and module docstring: with the flag, `data/SOURCES.md` is the only authority for licence and redistribute_public after the first fetch; url and crs changes still rewrite the row (carrying the kept licence and redistribute_public).
2. `src/accu_tracker/cea.py`: pass `keep_existing_terms=True` in the `record_fetch` call in `ingest_cea`. Add a comment on `CEA_LICENCE` / `CEA_REDISTRIBUTE_PUBLIC` saying they are first-fetch values only. Keep the constants (the existing test imports them).
3. `tests/test_cea.py`: add tests (red first, then green):
   - `test_existing_true_row_survives_ingest_cea`: seed register; write a temp sources file containing a CEA_SOURCE row with `redistribute_public="true"` and a distinct licence string (e.g. "CC BY 4.0 confirmed by CER 2026-11-14"), `url=CEA_URL_TEMPLATE`, `crs="EPSG:7844"`, via `sources.upsert`; record `before = sources.read_bytes()`; run `ingest_cea` for SUBSET; assert `sources.read_bytes() == before` and the row still reads true with the custom licence. Proves AC1 and AC2.
   - `test_existing_true_row_keeps_terms_when_url_changes`: seed a true row with a stale `url`; run ingest; assert the row's url is now `CEA_URL_TEMPLATE` while `redistribute_public == "true"` and licence is the seeded one. Proves the narrowing only covers licence and redistribute_public.
   - Confirm `test_sources_row_is_added_once_with_the_spike_licence` still passes unchanged (AC3: first fetch with no row records false). Optionally add `assert row.redistribute_public == "false"` coverage via a dedicated small test `test_first_fetch_with_no_row_records_false` that starts from an empty sources file.
   - Run the new true-row test before the fix to see it fail, then after.
4. Docs: in `AGENTS.md` (Rules, the `accu-tracker ingest` sentence) add: "For the CEA dataset, once a row exists its `redistribute_public` and licence are kept as written; `data/SOURCES.md` is the only authority for them after the first fetch." In `README.md` after "Their licence is unconfirmed, so `redistribute_public` is false." add one sentence that this is the first-fetch value and ingest does not reset a row edited to true. Also add a short entry to `docs/research/framework-findings.md` only if the file already has a running list where a one-line note fits (project rule: framework touchpoints go there in the same task; this change has none, so skip if nothing relates).
5. Verify, one command per line, in env `accu-tracker`: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Also run `pytest -q tests/test_cea.py tests/test_fetchlog.py` first. No downloads, no installs.

## What each test proves

- true-row survival: ingest cea leaves a hand-edited true row (and file bytes) untouched, so no dirty tracked file and no silently withheld cea.geojson.
- url-change case: the fix is limited to licence and redistribute_public; other drift still updates.
- first-fetch-false: the safe default is still recorded when no row exists.
- existing `tests/test_fetchlog.py` cases: other datasets still rewrite on a changed redistribute_public (flag default off).

## Implementation Notes

- 2026-11-14T04:21:10.855Z: Unparked 2026-11-14: Jarrod approved publishing that day (decisions in the notes of st-cc44). This fix must land before the CEA rows in data/SOURCES.md are set to true.

## Questions

- 2026-11-05T14:28:53.910Z: Held under Jarrod's no publish assumption of 2026-11-05. This must be done before any public flip. Unpark it when publishing resumes?
