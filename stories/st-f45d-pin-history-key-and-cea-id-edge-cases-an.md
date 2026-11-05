---
id: st-f45d
title: Pin history key and CEA id edge cases and record the Option 2 history meaning
type: chore
priority: P2
depends_on: []
discovered_from: st-2b96
touches: [AGENTS.md, README.md, dbt/models/marts/dim_project.sql, dbt/models/marts/schema.yml, dbt/snapshots/snap_project.sql, docs/research/framework-findings.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, src/accu_tracker/s2_trend.py, stories/st-0ffb-name-key-treats-names-differing-only-in.md, stories/st-2a4a-stop-ingest-cea-resetting-a-cea-row-that.md, stories/st-34ff-define-the-cea-extent-and-trend-file-nam.md, stories/st-37fb-keep-warned-mass-change-detail-and-decid.md, stories/st-9358-stop-s2-run-when-measured-downloads-reac.md, stories/st-d0ab-read-cea-accepts-mixed-proj-id-values-in.md, stories/st-f45d-pin-history-key-and-cea-id-edge-cases-an.md, system/README.md, tests/test_cea.py, tests/test_cli.py, tests/test_dbt_format_noise.py, tests/test_s2_trend.py, tests/test_system_readme.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

Review of d9e7c6a..669c31f found three gaps. tests/test_dbt_format_noise.py:96 has no scenario for a compilation suffix that disappears in a later capture, a name that cleans to an empty key, or names that differ only in non-ASCII characters. tests/test_cea.py:770 has no case for a null, empty or whitespace PROJ_ID in a normal zip, or for mixed PROJ_ID values (own id plus ERF270453) in the ERF170453 exception zip, which isin(allowed) at src/accu_tracker/cea.py:276 accepts. The Option 2 meaning from st-2b96 (format-only changes in method, proponent, agent and method_type open no row, and a history row shows the last spelling of its run) is stated only at dbt/models/staging/stg_register_tracked.sql:25; dbt/models/marts/dim_project.sql:5, dbt/snapshots/snap_project.sql:12, dbt/models/marts/schema.yml:5 and the AGENTS.md Locked decisions do not say it. Tests pin actual behaviour: if a case exposes wrong behaviour mark it xfail(strict=True) and file a bug story rather than changing production code here.

## Acceptance Criteria

- [ ] tests/test_dbt_format_noise.py has a scenario where a compilation suffix disappears in a later capture and asserts the row count
- [ ] tests/test_dbt_format_noise.py has a scenario for a name that cleans to an empty key
- [ ] tests/test_dbt_format_noise.py has a scenario for names that differ only in non-ASCII characters
- [ ] tests/test_cea.py has parametrized cases for null and empty and whitespace PROJ_ID in a normal zip
- [ ] tests/test_cea.py has a case for mixed PROJ_ID values in the ERF170453 exception zip
- [ ] dim_project.sql and snap_project.sql comments and marts/schema.yml state that a history row shows the last spelling of its run
- [ ] AGENTS.md Locked decisions has a bullet stating that format-only changes in the four named columns open no row
- [ ] No file under src/ changes

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-f45d)

All pointers hold. tests/test_dbt_format_noise.py builds one module-scoped dbt root (`built`) from SCENARIOS (scenario -> header -> one cell per capture, 5 captures, `PROJECT_IDS` by enumerate order, `EXTRA_ROWS` = rows above one per project). tests/test_cea.py has `write_cea_zip(..., fields=...)` and `test_read_cea_erf170453_alternate_proj_id_is_accepted` at line 766. `read_cea` (src/accu_tracker/cea.py ~L262-280) strips PROJ_ID, then `found.isin(allowed).all()`, so null/empty/whitespace values are rejected today and a mixed own-id plus ERF270453 zip is accepted. The Option 2 comment exists only in dbt/models/staging/stg_register_tracked.sql. No src/ change is needed; none may be made.

Rule for every new test: pin real behaviour. If a case shows behaviour that is wrong, mark the test `@pytest.mark.xfail(strict=True, reason=...)` asserting the correct behaviour, and file a bug story with the `story` CLI (`story create`; check `story --help` for syntax). Never change src/ or dbt/macros or dbt models.

## Steps

1. tests/test_dbt_format_noise.py (task A). Add scenarios, appended at the END of SCENARIOS so existing PROJECT_IDS stay put:
   - `method-suffix-dropped`: METHOD cells `FARM_FORESTRY.format(" (Compilation No. 1)")` for captures 0-2 and `FARM_FORESTRY.format("")` from CHANGE_INDEX (use `_flip`). Per the keyed CTE a later capture with no suffix has no following suffix to borrow, so the key goes from `#1` to `#`, which I expect opens a row (2 rows, history `[(with suffix, FIRST, CHANGE), (without, CHANGE, None)]`). Assert `_row_count` and `_history` with whatever the run actually gives. If it gives 1 row, pin 1.
   - Name cleans to an empty key (proponent and agent, flip at=2, like NAME_NO_ROW): `("!!!", "???")` opens no row (both keys are the empty string, count 1); `("!!!", "Bilby Fixture Pty Ltd")` opens one row (count 2). Optionally `("!!!", "n/a")` if the loader turns "n/a" into null (see `null_to_name`): pin whatever count results.
   - Names that differ only in non-ASCII characters (proponent and agent, at=2): `("Bilby Ñ Fixture Pty Ltd", "Bilby Ö Fixture Pty Ltd")`. name_key replaces every non-[a-z0-9] run with a space, so both clean to one key and no row opens. Two different names are hidden, which is wrong: assert 2 rows and mark xfail(strict=True) if it gives 1, and file a bug story. Also add `("Cafe Fixture Pty Ltd", "Café Fixture Pty Ltd")` and pin the actual count (expected 2 rows, since `caf` differs from `cafe`).
   - Put each group in its own dict (like NAME_ONE_ROW_MORE) and generate scenarios with the same comprehension style. Extend EXTRA_ROWS by every new scenario that keeps a real extra row (the dropped suffix, plus each name scenario that gives 2 rows, times 2 columns). An xfail test still needs the count to be what production gives, so build EXTRA_ROWS from the actual behaviour and write the xfail asserts separately; an xfail case must therefore not be included in EXTRA_ROWS if it currently gives 1 row. `test_row_count_is_one_per_project_plus_the_real_changes` proves the totals.
   - Tests: one for the dropped suffix (row count plus history), parametrized tests for the empty-key and non-ASCII scenarios over `NAME_COLUMNS`.
2. tests/test_cea.py (task B), after `test_read_cea_erf170453_alternate_proj_id_is_accepted` (line ~776):
   - `test_read_cea_blank_proj_id_in_a_normal_zip_is_an_error`: parametrize `values` over `[None]`, `[""]`, `["   "]`, and `["ERF9", None]` / `["ERF9", ""]` (two geometries: SQUARE and a second box such as `box(119.01, -31.0, 119.012, -30.998)`); `write_cea_zip(tmp_path/"ERF9.zip", "ERF9", geoms, fields={"PROJ_ID": values})`; `pytest.raises(ValueError, match=zip_path.name)`. Shapefile null writing varies by driver; assert only the ValueError.
   - `test_read_cea_erf170453_mixed_proj_ids`: two geometries, `fields={"PROJ_ID": ["ERF170453", "ERF270453"]}`, project ERF170453. Today `isin(allowed)` accepts it. The exception documents a zip whose PROJ_ID holds ERF270453, so a mix is drift: assert `pytest.raises(ValueError, match=zip_path.name)` and mark `xfail(strict=True)` if it currently returns, then file a bug story (read_cea should require a single PROJ_ID value across the zip's features). Also add a passing case with `["ERF270453", "ERF270453"]` (two features, all alternate) accepted, and `["ERF170453", "ERF170453"]` accepted.
3. Documentation (task C), comments and yaml only:
   - dbt/models/marts/dim_project.sql header comment: add that for method, proponent, agent and method_type a format-only change opens no row and a history row shows the last spelling of its run, not the text at that capture (pointer to stg_register_tracked).
   - dbt/snapshots/snap_project.sql: extend the Jinja comment at line 12 with the same statement. Keep it a Jinja `{#- -#}` comment.
   - dbt/models/marts/schema.yml: extend the `dim_project` description with the same sentence; add `description:` to the method, proponent, agent and method_type columns only if it does not disturb existing `tests:`.
   - AGENTS.md "Locked decisions": add a bullet: format-only changes in method, proponent, agent and method_type open no history row (Option 2, st-2b96, decided 2026-11-05), a history row shows the last spelling of its run, compilation-number changes and source corrections still open rows.
4. Verify in order: `conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (plus `pytest -q tests/test_dbt_format_noise.py tests/test_cea.py` first). `git diff --stat` must show nothing under src/. No downloads or installs.

## What the tests prove
- Dropped suffix: the key rule for a vanished compilation suffix is pinned (row count and history).
- Empty key: names that clean to nothing compare equal to each other and different from a real name.
- Non-ASCII: names that differ only in non-ASCII characters are not merged (xfail strict while they are).
- Blank PROJ_ID: null, empty and whitespace values fail with the zip's name.
- Mixed PROJ_ID: the ERF170453 exception allows only the alternate id, not a mix (xfail strict while accepted).

## Implementation Notes

## Questions
