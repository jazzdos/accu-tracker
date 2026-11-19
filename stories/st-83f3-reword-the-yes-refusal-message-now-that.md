---
id: st-83f3
title: Reword the --yes refusal message now that no connection is metered
type: chore
priority: P3
depends_on: []
touches: [README.md, notebooks/02-report.ipynb, notebooks/make_notebooks.py, src/accu_tracker/abs_states.py, src/accu_tracker/cea.py, src/accu_tracker/cli.py, src/accu_tracker/ingest.py, src/accu_tracker/load.py, src/accu_tracker/offsets.py, src/accu_tracker/s2_trend.py, tests/test_abs_states.py, tests/test_cea.py, tests/test_cli.py, tests/test_cli_offsets.py, tests/test_cli_s2_offsets.py, tests/test_s2_trend.py, tests/test_wayback.py]
exclusive: false
created: 2026-11-19
updated: 2026-11-19
---

## Description

On 2026-11-19 Jarrod said lux is on the home network with no data limit and had the metered-connection rule removed from CLAUDE.md, AGENTS.md, README.md and infra/README.md. The CLI still prints METERED_MESSAGE (src/accu_tracker/cli.py:48), 'refusing to download on a metered connection without --yes', at six call sites, about ten tests assert the word 'metered' in stderr, and README.md still says 'the metered-connection message' in the monthly section. Reword the message and its name so nothing claims a metered connection. Keep the --yes gate itself and exit code 2: it still guards against an accidental multi-gigabyte Sentinel-2 run. Removing the gate was not asked for.

## Acceptance Criteria

- [ ] The refusal message and its constant name no longer mention a metered connection; the --yes gate and exit code 2 are unchanged on every command that had them
- [ ] grep -rni metered src tests README.md infra/README.md AGENTS.md CLAUDE.md returns nothing
- [ ] docs/plans and docs/handoffs are left as written
- [ ] since they are dated records
- [ ] pytest -q passes

## Implementation Plan

## Verified state (worktree st-83f3)
`grep -rni metered` over the AC scope (src tests README.md infra/README.md AGENTS.md CLAUDE.md) hits: `src/accu_tracker/cli.py` (docstring line 3, constant line 50, six call sites at lines 330, 349, 372, 395, 413, 509, 661), `src/accu_tracker/{ingest.py:10,266, abs_states.py:115, offsets.py:359, cea.py:174, load.py:19, s2_trend.py:804}`, `README.md:353` (the story says 314; the line has moved), and tests: `test_cli.py` (lines 24, 84, 218, 521), `test_cli_offsets.py` (docstring line 1, line 66), `test_cea.py:586`, `test_abs_states.py:70`, `test_s2_trend.py:1058`, `test_wayback.py:319`, `test_cli_s2_offsets.py` (import line 14, assertion line 104). `infra/README.md`, `AGENTS.md` and `CLAUDE.md` are already clean. Also in scope per the implementation note: `notebooks/make_notebooks.py:169` and generated `notebooks/02-report.ipynb:31`. No test asserts the ValueError text "downloading needs --yes on a metered connection (no fetch function)", so rewording it is safe. Regenerating the notebooks with `python notebooks/make_notebooks.py` is byte-identical on the current tree (checked in a scratch dir), so after the edit only 02-report.ipynb changes.

Chosen wording: constant `DOWNLOAD_GATE_MESSAGE = "refusing to download without --yes"`; README and docstrings say "the refusal message" / "the `--yes` gate". The gate logic and `return 2` stay untouched.

## Steps
1. Tests first (TDD, red): in `tests/test_cli.py`, `test_cea.py`, `test_abs_states.py`, `test_s2_trend.py`, `test_wayback.py`, `test_cli_offsets.py` replace `assert "metered" in capsys.readouterr().err` with `assert "refusing to download without --yes" in capsys.readouterr().err`. These prove each command still refuses with exit code 2 (the `code == 2` assertion next to each is untouched) and prints the new text. In `tests/test_cli_s2_offsets.py` change the import and the assertion from `METERED_MESSAGE` to `DOWNLOAD_GATE_MESSAGE` (proves the renamed constant exists and is what `s2 run --subject offsets --full` prints). Fix the `test_cli_offsets.py` docstring to "the download-gate guard". Add one new test in `tests/test_cli.py`, `test_download_gate_message_has_no_connection_wording`, asserting `DOWNLOAD_GATE_MESSAGE == "refusing to download without --yes"` and `"metered" not in DOWNLOAD_GATE_MESSAGE.lower()`. Run pytest: it fails on the import.
2. Source (green): in `src/accu_tracker/cli.py` rename `METERED_MESSAGE` to `DOWNLOAD_GATE_MESSAGE` with the new text, update all seven references, and reword the module docstring ("The metered-connection rule in AGENTS.md applies to" becomes "The `--yes` gate in AGENTS.md applies to"). Reword the ValueError strings in `ingest.py`, `abs_states.py`, `offsets.py` and `cea.py` to "downloading needs --yes (no fetch function)". Reword the comments in `ingest.py:10` (drop "(metered connection)"), `load.py:19` ("so nothing reaches the network"), and `s2_trend.py:804` ("so later units are not loaded, to avoid a multi-gigabyte fetch" or simply "so later units are not loaded").
3. Docs and notebook: `README.md` monthly section "refuses with the metered-connection message" becomes "refuses with the `--yes` refusal message". In `notebooks/make_notebooks.py:169` change "see the metered-connection rule in `AGENTS.md`" to "see the `--yes` rule in `AGENTS.md`" (AGENTS.md now says "`accu-tracker` commands that download need `--yes`"). Regenerate with `conda run -n accu-tracker python notebooks/make_notebooks.py` from the repo root and confirm `git diff --stat notebooks` shows only `make_notebooks.py` and `02-report.ipynb`.
4. Leave docs/plans, docs/handoffs, docs/research/framework-findings.md and stories/ as written (dated records).
5. Verify: `grep -rni metered src tests README.md infra/README.md AGENTS.md CLAUDE.md notebooks` returns nothing; `git diff --name-only` contains nothing under docs/ or stories/; run the AGENTS.md gate in order: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.

## Implementation Notes

- 2026-11-19T01:11:39.740Z: Scope also covers notebooks/make_notebooks.py:169 and the generated notebooks/02-report.ipynb:31, which say 'see the metered-connection rule in AGENTS.md'; that rule now reads 'accu-tracker commands that download need --yes'. Regenerate the notebook from make_notebooks.py rather than editing the .ipynb. README.md:314 ('the metered-connection message') changes with the message. docs/research/framework-findings.md rows are dated findings and stay as written.
- 2026-11-19T21:57:09.817Z: build-flow done: ruff, mypy clean; pytest 1609 passed, 1 skipped; grep metered over AC scope empty.

## Questions
