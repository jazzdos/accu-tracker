---
id: st-b665
title: "Export: gate touches_cea in offset-overlap on the CEA source row"
type: bug
priority: P2
depends_on: []
touches: [README.md, docs/data-reference.md, docs/research/framework-findings.md, src/accu_tracker/export.py, tests/test_export.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---

## Description

Found while checking docs/data-reference.md on 2026-12-07. offset-overlap's touches_cea is computed from curated/cea.parquet whenever that file exists (src/accu_tracker/offsets.py:806-808), but TABLE_SOURCES['offset-overlap'] (src/accu_tracker/export.py:130) lists only the offsets, register and areas sources. A false or missing CEA row in data/SOURCES.md therefore would not withhold touches_cea, unlike the CEA-extent trend rows, which cea_redistributable withholds. No live exposure today: both CEA rows are true.

## Acceptance Criteria

- [ ] With the CEA row false or missing
- [ ] the export publishes offset-overlap without CEA-derived values (touches_cea null or the column withheld
- [ ] as the trend rows' precedent does) and the manifest says why
- [ ] With the CEA row true
- [ ] offset-overlap is unchanged
- [ ] tests/test_export.py covers both cases; docs/data-reference.md and README describe the rule

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-b665, HEAD 7676810)

- `OFFSET_OVERLAP_QUERY` (src/accu_tracker/export.py ~line 304) selects `touches_cea` from `marts.fct_offset_accu_overlap`; `_write_offsets` (line 840) does `overlap = _records(con, OFFSET_OVERLAP_QUERY)`, writes it, and `files["offset-overlap"].update(common)`. `_write_offsets` has one caller, `run_export` (line ~1063), where `withhold_cea = not cea_redistributable(sources_md)` already exists (line 950).
- `TABLE_SOURCES["offset-overlap"]` (line 131) stays unchanged. The CEA source is deliberately not listed, as for `trend` (comment at line 123), so a false or missing CEA row withholds the value instead of refusing the export. `tests/test_export.py::test_offsets_table_sources` pins the tuple, so it must not change.
- The page needs no change. `site/offsets.js:1028` formats `touches_cea` with `yesNo`, and null already renders "Not known" (tests/test_offsets_site.py lines 2113 and 2159 cover this). The column stays, so the file schema (`OFFSET_OVERLAP_FIELDS`) and page code are unchanged.
- The `offsets_warehouse` fixture has no curated CEA, so `touches_cea` is null in the fixture mart. The new tests must update `marts.fct_offset_accu_overlap` in a warehouse copy to hold true and false values. Otherwise the withheld case would be vacuous.

## Rule to implement

When the CEA source row in data/SOURCES.md is false or missing (`not cea_redistributable(sources_md)`) and the offsets files are written:
- Every `offset-overlap` row is written with `touches_cea` null. The column is kept and the row count is unchanged.
- The manifest `files["offset-overlap"]` entry gains `withheld_touches_cea_rows: N`, the number of non-null `touches_cea` values that were nulled.
- One stdout line is printed: `offset-overlap: N touches_cea value(s) withheld (the CEA source row is not redistributable)`. It uses the existing `CEA_WITHHELD_REASON`.

When the CEA row is true, the file bytes, the manifest entry (no new key) and stdout are exactly as today. Both live CEA rows are true, so published files do not change. Preflip is out of scope (the story does not ask for it).

## Steps

1. TDD, tests first, in `tests/test_export.py` (offsets section, near `test_offset_trend_and_overlap_records` at ~line 1299):
   - Helper `offsets_paths_with_touches_cea(offsets_paths, tmp_path)`. It copies the warehouse with `copy_warehouse`, sets `touches_cea` true on at least one row and false on at least one other in `marts.fct_offset_accu_overlap`, and returns Paths over the copy. It asserts at least one true and one false remain.
   - `test_offset_overlap_withholds_touches_cea_when_cea_not_redistributable` (parametrized cea in "false", None): run the export with offsets sources (`offsets_sources(tmp_path)` plus a CEA row upserted as "false", or none). It proves every exported row has `touches_cea` None, all other fields match the mart, the row count equals the mart count, the manifest entry has `withheld_touches_cea_rows` equal to the number of non-null mart values, and stdout holds the printed line. It also proves `OFFSET_OVERLAP_FIELDS` is still the key set, `skipped` has no offsets entry and the other offsets files are still written.
   - `test_offset_overlap_keeps_touches_cea_when_cea_redistributable`: the same warehouse with the CEA row "true". Rows equal the mart including true and false values, `withheld_touches_cea_rows` is not in the entry, the entry keys equal the other offsets entries' keys, and stdout has no `offset-overlap:` line.
   - Confirm both fail before the code change.
2. Implement in `src/accu_tracker/export.py`: add `withhold_cea: bool = False` to `_write_offsets` and pass `withhold_cea` from `run_export`. After `overlap = _records(...)`, if `withhold_cea`, count the non-null `touches_cea` values, set them all to None, and print the line. After `files["offset-overlap"].update(common)`, add `withheld_touches_cea_rows` only when `withhold_cea`. Update the module docstring paragraph on offsets files (rule, manifest key, printed line). Update the comment above `TABLE_SOURCES` to say `offset-overlap` is also gated this way. Do not change `TABLE_SOURCES`.
3. Docs (independent of step 2, same names):
   - `docs/data-reference.md`: in the `offset-overlap` section, change the Gate bullet and the `touches_cea` field row. In the licence table, change the CEA row's Behind cell, which currently says "which the export does not check against the CEA row". Rewrite the paragraph "Two fields are read from a source that the export does not list..." so only the `project-areas.geojson` Sentinel-2 fields remain unchecked.
   - `README.md` (export section near line 308): one sentence on the rule. Also add a clause to the long `accu-tracker export` line (~362) about `touches_cea` being null while the CEA row is not true.
   - `docs/research/framework-findings.md`: one row after the st-542c row, in the seven-column format.
4. Verify with targeted runs only: `export PATH=/opt/miniconda3/envs/accu-tracker/bin:$PATH`, then `pytest -q tests/test_export.py tests/test_export_offset_map.py tests/test_offsets_docs.py tests/test_preflip.py`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, and `mypy src`. The full suite is left to final verification.

## Implementation Notes

## Questions
