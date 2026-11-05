---
id: st-34ff
title: Define the CEA extent and trend file names once
type: chore
priority: P3
depends_on: [st-9358]
discovered_from: st-5986
touches: [src/accu_tracker/export.py, src/accu_tracker/preflip.py, tests/test_export.py]
exclusive: false
created: 2026-11-05
updated: 2026-11-05
---

## Description

Review of d9e7c6a..669c31f found the row-level CEA gate wired by hand. The extent value is defined at src/accu_tracker/s2_trend.py:76 (EXTENT_CEA) and at export.py:111 and preflip.py:38 (CEA_EXTENT). The trend file pair is repeated at export.py:493 and preflip.py:39. The predicate at export.py:426 and preflip.py:134 builds a skip message only to answer a yes or no question. TABLE_SOURCES['trend'] omits the conditional CEA source. cea.py already imports s2_trend, so importing EXTENT_CEA adds no new dependency. This waits for st-9358, which changes s2_trend.py. No behaviour change. fct_vegetation_summary has no extent column and is not exported today, so it stays out of scope.

## Acceptance Criteria

- [ ] EXTENT_CEA is defined once in s2_trend.py and imported by export.py and preflip.py
- [ ] CEA_TREND_FILES is defined once in export.py and used by export.py and preflip.py
- [ ] cea_redistributable(sources_md) returns a bool and cea_skip_reason is built on it
- [ ] The predicates in export.py and preflip.py call cea_redistributable
- [ ] A comment at TABLE_SOURCES['trend'] names the conditional CEA source
- [ ] Existing export and preflip tests pass without edits to their assertions

## Implementation Plan

# st-34ff plan: define CEA extent and trend file names once

Verified in worktree `/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-34ff` (HEAD 52cd753, st-9358 already merged). Line numbers drifted slightly from the story:

- `EXTENT_CEA = "cea"` is at `src/accu_tracker/s2_trend.py:78`.
- `CEA_EXTENT = "cea"` is at `src/accu_tracker/export.py:111` and `src/accu_tracker/preflip.py:38`.
- `CEA_TREND_FILES = ("trend.parquet", "trend-by-project.json")` is at `preflip.py:39`. The same pair is spelled as a literal tuple at `export.py:~493`, in `record()`.
- `cea_skip_reason` is at `export.py:166` and builds its message through `check_redistributable`. The yes/no uses are `export.py:~425-426` (`skip_reason`, `withhold_cea`) and `preflip.py:134`.
- `TABLE_SOURCES["trend"]` is `(AREAS_SOURCE, DEA_S2_SOURCE)` at `export.py:~74`.
- `cea.py` already imports `accu_tracker.s2_trend`, and `export.py` imports `accu_tracker.cea`. So `export.py` importing `accu_tracker.s2_trend` adds no new import edge or cycle. `s2_trend.py` does not import export, preflip or cea (its docstring says so).
- `cea.py` needs no code change. It has no CEA extent literal and no CEA trend-file literal. It is listed in `touches` only as the reason the import is safe, so leave it untouched.
- Nothing outside `export.py` and `preflip.py` uses `CEA_EXTENT`. Tests use `s2_trend.EXTENT_CEA` and `export.cea_skip_reason`.
- `tests/test_preflip.py` defines its own `CEA_EXTENTS` tuple, which is unrelated.

No behaviour change. All existing assertions stay as they are. Only one new test block is added.

## Steps

1. Add the new predicate tests (TDD red) in `tests/test_export.py`.
   - Import `cea_redistributable` from `accu_tracker.export`, in the existing import block that already has `cea_skip_reason`.
   - Add a parametrized test, using the existing `write_sources(path, cea=...)` helper:
     - `cea="true"` gives `cea_redistributable(...) is True` and `cea_skip_reason(...) is None`.
     - `cea="false"` and `cea=None` (no row) each give `cea_redistributable(...) is False`. In each case `cea_skip_reason(...)` must be a `str` starting with `"cea.geojson skipped: "`.
     - Also assert `isinstance(result, bool)`.
   - This proves the new bool predicate exists and agrees with the reason builder in all three states: true, false, and missing row.
   - Add a second small test, `CEA_TREND_FILES == ("trend.parquet", "trend-by-project.json")`, importing it from `accu_tracker.export`. It proves the constant is exported from `export.py`.
   - Run `pytest -q tests/test_export.py -k "cea_redistributable or cea_trend_files"`. It fails on ImportError.

2. Edit `src/accu_tracker/s2_trend.py`. No change: `EXTENT_CEA` stays the single definition.

3. Edit `src/accu_tracker/export.py`.
   - Add `from accu_tracker.s2_trend import EXTENT_CEA` next to the existing `from accu_tracker.cea import CEA_SOURCE`, keeping imports sorted for ruff.
   - Delete `CEA_EXTENT = "cea"` at line 111. Replace its uses with `EXTENT_CEA`: the `_trend_filter` f-string and the `withheld_row` count query in `run_export`.
   - Add `CEA_TREND_FILES = ("trend.parquet", "trend-by-project.json")` beside `CEA_WITHHELD_REASON`. Add a short comment: the exported trend files that carry the `extent` column.
   - In `run_export.record()`, change `if logical in ("trend.parquet", "trend-by-project.json"):` to `if logical in CEA_TREND_FILES:`.
   - Above `"trend": (AREAS_SOURCE, DEA_S2_SOURCE),` in `TABLE_SOURCES`, add a comment: trend rows with extent `EXTENT_CEA` also derive from `CEA_SOURCE`. That source is conditional and is deliberately not listed here, so a false or missing CEA row withholds those rows instead of refusing the export (see `cea_redistributable` and `REQUIRED_TABLE_SOURCES`). Do NOT add `CEA_SOURCE` to the tuple, because that would change behaviour and break the withhold tests.
   - Add `cea_redistributable(sources_md: Path) -> bool` next to `check_redistributable`. Implement it without building a message. Add a private helper `_redistributable(row) -> bool` (`row.redistribute_public.strip().lower() == "true"`). Use that helper in `check_redistributable` in place of its inline comparison, and in `cea_redistributable`:
     ```python
     def cea_redistributable(sources_md: Path) -> bool:
         by_source = {row.source: row for row in sources.read_rows(sources_md)}
         row = by_source.get(CEA_SOURCE)
         return row is not None and _redistributable(row)
     ```
     This must be consistent with `check_redistributable` for `{"cea": TABLE_SOURCES["cea"]}`. `TABLE_SOURCES["cea"]` is `(CEA_SOURCE,)`.
   - Rebuild `cea_skip_reason` on it:
     ```python
     def cea_skip_reason(sources_md: Path) -> str | None:
         if cea_redistributable(sources_md):
             return None
         try:
             check_redistributable(sources_md, {"cea": TABLE_SOURCES["cea"]})
         except ExportRefused as exc:
             return f"cea.geojson skipped: {exc}"
         return None  # unreachable in practice; keeps the types honest
     ```
     The returned text must be identical to today's. `test_export.py:691` asserts it appears in stdout.
   - In `run_export`, change `skip_reason = cea_skip_reason(sources_md)` and `withhold_cea = skip_reason is not None` as follows:
     - `withhold_cea = not cea_redistributable(sources_md)`.
     - Keep the printed skip message the same: `skip_reason = cea_skip_reason(sources_md) if withhold_cea else None`, or compute it only where it is printed.
     - Do not change what is printed or in what order.
     - The later `if skip_reason:` and `if not skip_reason:` branches stay equivalent. They may be switched to `withhold_cea` if that is cleaner.

4. Edit `src/accu_tracker/preflip.py`.
   - Remove the local `CEA_EXTENT = "cea"` and `CEA_TREND_FILES = (...)`.
   - Import `from accu_tracker.s2_trend import EXTENT_CEA`. Extend the existing `accu_tracker.export` import with `CEA_TREND_FILES` and `cea_redistributable`, and drop `cea_skip_reason` if it is no longer used. Keep the list sorted for ruff isort.
   - Replace `CEA_EXTENT` with `EXTENT_CEA` in `_count_cea_rows` (the duckdb parameter and the JSON point compare) and in the `_check_cea_rows` message f-string.
   - In `check_sources`, change `if cea_skip_reason(sources_md) is not None:` to `if not cea_redistributable(sources_md):`.

5. Run the gate in order, one command per line (conda env `accu-tracker`):
   - `ruff check src tests notebooks`
   - `ruff format --check src tests notebooks`
   - `mypy src`
   - `pytest -q`
   Existing `tests/test_export.py`, `tests/test_preflip.py`, `tests/test_s2_trend.py` and `tests/test_cli.py` must pass with no edits to existing assertions. The only additions are the new tests from step 1.

6. Per CLAUDE.md, append a framework-findings row to `docs/research/framework-findings.md` only if a framework touchpoint occurred. A pure refactor has none, so add nothing unless one arises.

## What each test proves

- New `cea_redistributable` parametrized test: the bool predicate is correct for true, false and missing row, and `cea_skip_reason` is consistent with it. Message text prefix preserved.
- New `CEA_TREND_FILES` test: the shared constant exists in `export.py` with the two file names.
- Existing `test_trend_withholds_cea_rows_when_cea_not_redistributable` and `test_trend_keeps_cea_rows_when_cea_redistributable`: `run_export` behaviour is unchanged, including the printed skip message and the `withheld_cea_rows` manifest field.
- Existing preflip tests, including the CEA-row checks around `tests/test_preflip.py:204-230` and `:482`: `check_sources` behaviour is unchanged.

## Implementation Notes

## Questions
