---
id: st-d0ab
title: read_cea accepts mixed PROJ_ID values in an exception zip
type: bug
priority: P2
depends_on: []
discovered_from: st-f45d
touches: [src/accu_tracker/cea.py, tests/test_cea.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

read_cea (src/accu_tracker/cea.py) accepts a zip when every PROJ_ID is in {project_id, CEA_EXCEPTIONS[pid].proj_id}. For ERF170453 a zip holding one feature with ERF170453 and another with ERF270453 is accepted, although the exception documents a zip whose PROJ_ID is ERF270453 throughout, so a mix is drift. Found while adding tests in tests/test_cea.py; pinned by test_read_cea_erf170453_mixed_proj_ids_are_an_error (xfail strict).

## Acceptance Criteria

- [ ] read_cea raises ValueError starting with the zip name when an exception zip has more than one distinct PROJ_ID value
- [ ] all-ERF170453 and all-ERF270453 zips for project ERF170453 are still accepted
- [ ] the xfail marker on test_read_cea_erf170453_mixed_proj_ids_are_an_error is removed

## Implementation Plan

Verified in /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-d0ab (HEAD e5c4d75): the bug is real and the pointers are accurate. In `src/accu_tracker/cea.py::read_cea` the PROJ_ID branch builds `allowed = {project_id, exception.proj_id}` and only checks `found.isin(allowed).all()`, so a zip mixing ERF170453 and ERF270453 passes. `tests/test_cea.py` has the xfail(strict=True) test `test_read_cea_erf170453_mixed_proj_ids_are_an_error` (around line 799), the helper `write_cea_zip` (line 571, `fields=` sets the full column set), and the existing `test_read_cea_erf170453_uniform_proj_ids_are_accepted` (parametrized over both ids). No prerequisite has changed.

1. tests/test_cea.py: delete the `@pytest.mark.xfail(strict=True, reason=...)` decorator on `test_read_cea_erf170453_mixed_proj_ids_are_an_error`. Run `pytest -q tests/test_cea.py -k mixed_proj_ids` and confirm it FAILS (red: DID NOT RAISE). This proves the bug and that the test pins it.
2. src/accu_tracker/cea.py `read_cea`: inside the `if core == {CEA_PROJECT_FIELD}:` branch, after the existing `isin(allowed)` check (which already rejects null/blank/foreign values, so `found` has no NA afterwards), add a check that `found.nunique() > 1` raises `ValueError(f"{zip_path.name}: PROJ_ID {sorted(set(found))} mixes values; an exception zip must use one PROJ_ID throughout")`. The message starts with the zip name. Normal projects (allowed set size 1) are unaffected. Update the `read_cea` docstring to say PROJ_ID must be a single value throughout. Optionally extend the CEA_EXCEPTIONS comment for ERF170453 to say the zip holds ERF270453 throughout so a mix is drift.
3. Run the tests: the mixed test now passes (green), `test_read_cea_erf170453_uniform_proj_ids_are_accepted` (both ids), `test_read_cea_erf170453_alternate_proj_id_is_accepted`, `test_read_cea_exception_projects_accept_the_normal_schema`, the blank PROJ_ID tests and the mismatch parametrized tests still pass.
4. Run the repo gate one command per line: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q` (all after `conda activate accu-tracker`). No network, no downloads, no installs. The real zip on luminosity (1 feature, PROJ_ID ERF270453) is unaffected, so no data check is needed.
5. Framework findings: this is not a framework touchpoint, so no entry in docs/research/framework-findings.md is needed unless the implementer finds one.

## Implementation Notes

- 2026-11-05T16:14:29.516Z: Real-data check 2026-11-06: the stored zip raw/cea/2024-04-05/ERF170453.zip on luminosity has 1 feature with PROJ_ID ERF270453, so the stricter rule leaves the real file accepted.

## Questions
