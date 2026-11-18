---
id: st-7964
title: Make budget byte labels match their binary divisor (GiB printed as GB)
type: bug
priority: P3
depends_on: []
discovered_from: st-0c64
touches: [AGENTS.md, README.md, docs/ops-log.md, src/accu_tracker/budget.py, src/accu_tracker/cli.py, stories/st-7964-make-budget-byte-labels-match-their-bina.md, stories/st-ab3d-enable-the-offsets-steps-in-the-monthly.md, system/README.md, system/accu-tracker.service, tests/test_budget.py, tests/test_cli.py, tests/test_monthly.py, tests/test_offsets.py, tests/test_s2_trend.py, tests/test_system_units.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---

## Description

budget.format_bytes (src/accu_tracker/budget.py:105) divides by 1024 and labels the result KB, MB, GB or TB, and the cap is converted with cap_gb * 1024**3 (budget.py:181, the same conversion s2_trend.Metering.cap_bytes uses). Every estimate, measured figure and cap the CLI prints (budget.py:150, 229, 239; cli.py:616, 650; offsets.py:408) is therefore binary units under a decimal label. st-0c64's pre-run estimate printed as 806.6 GB was 866,058,240,000 B (866.06 decimal GB), so the run was sized and approved against a figure 7 percent low in decimal terms; st-7400's 3.9 MB was MiB. Found while writing the st-0c64 results note, which was docs only, so the code fix is out of scope there.

## Acceptance Criteria

- [ ] budget.format_bytes(866_058_240_000) returns a string whose unit label matches its divisor: either '806.6 GiB' (1024 divisor) or '866.1 GB' (1000 divisor)
- [ ] The --cap-gb option's help text and the cap conversion in budget.py use the same unit as the format_bytes label
- [ ] tests/test_budget.py pins the label and value for one input in each of the kilo
- [ ] mega and giga ranges

## Implementation Plan

Decision: keep the 1024 divisor and relabel to binary units (KiB, MiB, GiB, TiB). This matches the existing `cap_gb * 1024**3` conversion in budget.py (also used by s2_trend.Metering.cap_bytes via estimate), `budget.format_gib` (already prints 'GiB'), and the MemoryBudget conversion, so no numeric behaviour changes, only labels and help text. The `--cap-gb` flag name and `DEFAULT_CAP_GB` stay (renaming would break systemd/README usage and other tests); only their documented unit changes to GiB. Verified against the worktree: budget.py:105 format_bytes, :140-151 Estimate.summary prints 'cap {cap_gb:.1f} GB', :181 cap conversion, :15 docstring; cli.py:246-249 help text, :616-617 and :650-651 messages print '{args.cap_gb} GB'; offsets.py:408 uses format_bytes (label flows through automatically).

Steps (TDD):
1. tests/test_budget.py: update `test_window_and_estimate_bytes` format_bytes assertions (512 -> '512.0 B'; 12_500_000 -> '11.9 MiB'; 3*1024**3 -> '3.0 GiB'). Add a dedicated test `test_format_bytes_labels_match_binary_divisor` pinning one input per range: 2048 -> '2.0 KiB' (kilo); 5*1024**2 -> '5.0 MiB' (mega); 866_058_240_000 -> '806.6 GiB' (giga). Update `cap 1000.0 GB` to `cap 1000.0 GiB` (line ~114). Run: fails (red).
2. src/accu_tracker/budget.py: units tuple -> ('B','KiB','MiB','GiB','TiB'); one-line docstring on format_bytes (binary, divisor 1024); Estimate.summary prints `cap {cap_gb:.1f} GiB`; update module docstring line 15 and `estimate()` to state cap_gb is binary gibibytes (1024**3 bytes).
3. src/accu_tracker/cli.py: `--cap-gb` help 'download cap in GiB (binary, 1024**3 bytes; default ...)'; lines ~617 and ~651 print `{args.cap_gb} GiB`. Also `--memory-gb` help 'binary GB' -> 'GiB' and `_refusal_message` `{args.memory_gb} GB` -> `GiB` for consistency; update any test asserting that text.
4. Other tests asserting old labels: tests/test_cli.py:54 'cap 1000.0 GB' -> 'GiB'; tests/test_s2_trend.py:1904 'measured 1.0 GB reached the cap of 1.0 GB' -> 'GiB' twice; tests/test_offsets.py:619 `"KB" in text or "MB" in text` -> 'KiB'/'MiB'.
5. Docs: system/README.md:114 add GiB to the `--cap-gb` (default 1000, `cap_gb * 1024**3`) sentence; tests/test_system_readme.py phrases must still match. No framework-findings entry needed (internal labelling bug, no framework touchpoint).
6. Verify in order: `conda activate accu-tracker`; `ruff check src tests notebooks`; `ruff format --check src tests notebooks`; `mypy src`; `pytest -q`. No network, no installs.

What tests prove: format_bytes(866_058_240_000) == '806.6 GiB' (acceptance 1); kilo/mega/giga pins with matching labels (acceptance 3); summary and CLI messages and help print GiB so help text, the 1024**3 cap conversion and the label share one unit (acceptance 2).

## Implementation Notes

- 2026-11-18T08:10:40.479Z: 2026-11-18: planner (sonnet, routine) chose binary labels: keep the 1024 divisor and cap_gb * 1024**3, print B/KiB/MiB/GiB/TiB, keep the --cap-gb name with help text saying GiB. build-flow wws3gsynl (run wf_aaf07107-42c) launched in .worktrees/st-7964.
- 2026-11-18T09:58:45.878Z: 2026-11-18: build-flow wf_aaf07107-42c implemented and reviewed batch t1 clean (implementer's full pytest 1344 passed, 1 skipped); only the final verification agent failed on an API network error (ENOTFOUND). Resuming the run so verification reruns.
- 2026-11-18T10:28:22.406Z: 2026-11-18: build-flow wf_aaf07107-42c done after resume. Verification: ruff check clean, ruff format clean (97 files), mypy clean (21 files), pytest 1344 passed, 1 skipped, 0 failed. Committed c5eaead on story/st-7964. Remaining grep hit in src: metavar="GB" on --memory-gb (argparse placeholder, left as is). Running story done.

## Questions
