---
id: st-6dfd
title: Add the Research offset type token to offset_type_tokens()
type: bug
priority: P2
depends_on: []
discovered_from: st-7400
touches: [dbt/macros/offsets.sql, dbt/models/staging/schema.yml, tests/fixtures/offsets/README.md, tests/test_offsets_staging.py]
exclusive: false
created: 2026-11-16
updated: 2026-11-16
---

## Description

The first real WA offsets snapshot (as_of 2026-11-15, profiled in docs/research/2026-11-16-wa-offsets-first-snapshot.md) raised one dbt warning: warn_unknown_offset_type_token returned 2 rows, 2 offsets carrying the token Research, which is not in the macro offset_type_tokens() in dbt/macros/offsets.sql. The macro feeds dbt/models/staging/stg_offset_rows.sql and dbt/tests/warn_unknown_offset_type_token.sql. Out of scope for st-7400, which only profiled the snapshot. Add Research to the token list with whatever per-token handling the other tokens get, and keep the warning test for any further unknown token. Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; no change to data/SOURCES.md.

## Acceptance Criteria

- [ ] dbt/macros/offsets.sql offset_type_tokens() includes Research
- [ ] A test builds the offsets models on a row whose offset type includes Research and asserts warn_unknown_offset_type_token returns 0 rows for it
- [ ] while a row with a made-up token still makes it return 1 row
- [ ] pytest -q passes

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-6dfd)

- `dbt/macros/offsets.sql` `offset_type_tokens()` lists six tokens; comment says "The six offset type tokens". Not yet containing Research.
- `dbt/models/staging/stg_offset_rows.sql` loops over `offset_type_tokens()` and builds `is_<token lowercased, spaces to underscores>` automatically, so adding Research yields `is_research` there with no model edit.
- `dbt/models/staging/stg_offsets.sql` carries columns from the macro `offset_attribute_columns()` (same file), which hard-lists `is_land_acquisition ... is_other, is_fund_only`. This is the per-token handling the other tokens get: `is_research` must be added to that list or stg_offsets will lack the flag. It also feeds `dbt/tests/assert_offset_attributes_agree_across_polygon_rows.sql`.
- `dbt/models/staging/schema.yml` documents each `is_*` column of stg_offsets (around lines 205-216); needs an `is_research` entry.
- `dbt/tests/warn_unknown_offset_type_token.sql` reads the same macro, so it needs no change and keeps warning for any other unknown token.
- `tests/test_offsets_staging.py` already has `_tamper_and_build`, `_edit_rows`, `_set_cell`, `TOKEN_FAILURES_SQL`, `warned_tests`, `_add_mystery_token` and the test `test_unknown_type_token_warns_and_the_stored_failure_names_it` (made-up token gives 1 row). `FLAGS` (line ~233) lists the six flags and is used by `test_type_flags_for_a_two_token_offset`; leave it as is (it pins the existing six) or extend it, but do not break the 900002 assertion.
- `tests/fixtures/offsets/README.md` line 47 lists the six tokens in prose; update to seven. Do not edit fixture JSON or `make_offsets_fixture.py` (tests tamper curated parquet instead). No change to `data/SOURCES.md`.

## Steps

1. RED: in `tests/test_offsets_staging.py` add a helper `_add_research_and_mystery(frame)` that sets `o_type` for `o_id == "900001"` to `'Land acquisition,Research'` and for `o_id == "900002"` to `'Restoration,Mystery token'` (quoted like the source). Add test `test_research_token_is_known_and_a_made_up_token_still_warns`: build with `_tamper_and_build`, assert `"warn_unknown_offset_type_token" in warned_tests()`, query `TOKEN_FAILURES_SQL` and assert it equals exactly `[(NEW, "900002", "Restoration,Mystery token", "Mystery token")]` (so Research on 900001 produces no row and the made-up token produces exactly 1 row), and assert `select is_research from staging.stg_offsets where offset_id = 900001 and as_of = ?` is true and 900002 is false. Add a second test `test_research_alone_leaves_the_warning_test_empty`: set 900001 to `'Research'`, build, assert `"warn_unknown_offset_type_token" not in warned_tests()` and `select count(*) from dbt_test__audit.warn_unknown_offset_type_token` is 0 (if dbt does not create the stored-failures table when the test passes, drop the table query and rely on warned_tests plus the is_research flag; verify by running). Run `pytest -q tests/test_offsets_staging.py -k research` and confirm it fails because the token is unknown.
2. GREEN: in `dbt/macros/offsets.sql` append `'Research'` after `'Other'` in `offset_type_tokens()`; change the comment to "seven"; add `'is_research'` after `'is_other'` in `offset_attribute_columns()`.
3. In `dbt/models/staging/schema.yml` add after `is_other`: column `is_research` with description "True when offset_type lists Research. False when offset_type is null."
4. Update `tests/fixtures/offsets/README.md` line 47 token list to include Research. Update any other prose listing six tokens if grep finds one (`grep -rn "six" dbt tests docs --exclude-dir=plans`). Flat factual prose, no em dashes. Leave the historical research note `docs/research/2026-11-16-wa-offsets-first-snapshot.md` untouched.
5. Verify in order, one command per line: `conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. No installs, no network, no data downloads.

## What the tests prove

- Research-test: a row with Research gives no row in warn_unknown_offset_type_token and sets is_research true in stg_offsets (AC 1, 2).
- Combined assertion: a made-up token on a different offset in the same build still gives exactly 1 row (AC 3).
- Existing `test_clean_fixture_builds_without_warnings...` and `test_unknown_type_token_warns...` continue to guard the baseline and the single-token case.
- Full `pytest -q` passes (AC 4).

## Implementation Notes

- 2026-11-16T11:08:27.771Z: build-flow done: ruff check clean, ruff format clean (97 files), mypy clean (21 files), pytest 1337 passed, 1 skipped. Research is the seventh token in offset_type_tokens(), with is_research in offset_attribute_columns() and schema.yml; two new tests in tests/test_offsets_staging.py cover Research (no warning row) and a made-up token (one row).

## Questions
