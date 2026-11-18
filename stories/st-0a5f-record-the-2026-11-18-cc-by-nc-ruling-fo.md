---
id: st-0a5f
title: Record the 2026-11-18 CC BY-NC ruling for the WA offsets row
type: chore
epic: st-94ef
priority: P1
depends_on: []
touches: [README.md, data/SOURCES.md, docs/plans/2026-11-15-offsets-register-design.md, docs/research/2026-11-15-wa-offsets-register-licence.md, docs/research/framework-findings.md, tests/test_offsets.py, tests/test_sources.py]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---
## Description

Record Jarrod's licence ruling of 2026-11-18 for the WA Offsets Register (epic, and `docs/plans/2026-11-18-offsets-page-design.md`, section "Licence decision"): the SLIP layer's "Creative Commons Non-Commercial (Any)" statement governs, read as CC BY-NC 4.0, and DWER was not asked.

Follow the CEA precedent of 2026-11-14 (story st-7eb6, commits 6ec0e73, 6604085, 17f6e3b): only the `redistribute_public` cell of the row changes; the Licence, Fetch date and Checksum cells stay as first recorded; the decision is cited in the Notes cell. `docs/decisions/` has no entries and is not used for this.

Where things are:

- `data/SOURCES.md` line 13, row "WA Offsets Register - Offsets (DWER-078)". Its Notes cell says "the licence statements conflict and which one governs is unsettled; redistribute_public is false pending Jarrod's decision; no dataset fetch has happened, so the Fetch date is when the terms were read". The first fetch happened on 2026-11-16 (st-7400), so the Notes must stop saying no fetch has happened while keeping that the Fetch date is when the terms were read.
- `src/accu_tracker/offsets.py:86-94` `OFFSETS_REDISTRIBUTE_PUBLIC = "false"` and `_notes()` (`:340`) are first-fetch defaults for a missing row. Leave them false: a fresh row with no decision still records false.
- `src/accu_tracker/fetchlog.py:42-70` keeps an existing row's licence and `redistribute_public` (`keep_existing_terms=True`), so the monthly `ingest offsets` keeps the new value.
- Tests that pin the old value: `tests/test_sources.py:151-166` (`test_repo_sources_has_the_wa_offsets_row`, asserts "false" at line 160); `tests/test_offsets.py:563-575` (`test_edited_terms_in_an_existing_row_are_kept`, string-replaces `"| EPSG:7844 | false |"` in the real file and asserts the text changed, so it fails once the row is true). `tests/test_offsets.py:536-560` must keep passing unchanged.
- Docs that say offsets stay false or unpublished: `README.md:87-88`, `README.md:203`, `README.md:228-230`; `docs/research/2026-11-15-wa-offsets-register-licence.md` (Summary bullet "stays false ... Only Jarrod changes that value", Unresolved section); `docs/plans/2026-11-15-offsets-register-design.md:18,63,140,146,162`. Rewrite the README lines to the new state. In the research note and the 2026-11-15 design keep the history: add a dated decision section or note pointing to the ruling instead of deleting the earlier reading.
- The export does not write offsets files yet (next story). The README may say so; it must not say offsets stay false.
- `docs/research/framework-findings.md` takes a row for this story (the SOURCES.md `redistribute_public` gate is a framework touchpoint, per CLAUDE.md).

## Acceptance Criteria

- [ ] `data/SOURCES.md` row "WA Offsets Register - Offsets (DWER-078)" has `redistribute_public` `true`, and `git diff --word-diff main -- data/SOURCES.md` changes only that row's `redistribute_public` and Notes cells.
- [ ] That row's Notes contain "2026-11-18", "CC BY-NC 4.0" and "DWER was not asked", and no longer contain "pending Jarrod's decision" or "no dataset fetch has happened".
- [ ] `tests/test_sources.py::test_repo_sources_has_the_wa_offsets_row` asserts `redistribute_public == "true"` and the three Notes phrases above.
- [ ] `tests/test_offsets.py::test_edited_terms_in_an_existing_row_are_kept` passes against the true row (it edits the real row's current value).
- [ ] A test runs the offsets ingest record step on a copy of the repo `data/SOURCES.md` and asserts the file is byte-identical afterwards (existing `test_committed_sources_row_is_left_untouched` passes unchanged).
- [ ] `src/accu_tracker/offsets.py` still has `OFFSETS_REDISTRIBUTE_PUBLIC = "false"` and `tests/test_offsets.py::test_first_fetch_writes_the_row` passes unchanged.
- [ ] `grep -n -E "stays .?redistribute_public.? false|nothing about offsets is published|pending Jarrod's decision" README.md data/SOURCES.md` prints nothing.
- [ ] `docs/research/2026-11-15-wa-offsets-register-licence.md` and `docs/plans/2026-11-15-offsets-register-design.md` each contain "2026-11-18" and "CC BY-NC 4.0".
- [ ] `docs/research/framework-findings.md` has a row naming this story's id.
- [ ] `ruff check`, `ruff format --check`, `mypy src` and `pytest -q` pass.

## Implementation Plan

## Verified facts (in worktree /Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-0a5f)

- `data/SOURCES.md` line 13 is the offsets row; `redistribute_public` is `false` and Notes carry the "unsettled ... pending Jarrod's decision; no dataset fetch has happened" wording. Only the CEA rows (2026-11-14 precedent) show the target style.
- `tests/test_offsets.py::test_committed_sources_row_is_left_untouched` (line ~543) already copies the repo `data/SOURCES.md`, runs the offsets ingest `run(...)` and asserts byte identity. It satisfies the byte-identical acceptance criterion unchanged; it must keep passing against the true row (fetchlog keeps existing terms). No new test is needed for that criterion.
- `src/accu_tracker/offsets.py` `OFFSETS_REDISTRIBUTE_PUBLIC = "false"` and `test_first_fetch_writes_the_row` stay untouched.
- `tests/test_export.py::test_export_carries_nothing_about_offsets_while_the_offsets_row_is_false` and `tests/test_offsets_gpkg.py` use synthetic rows, so they are unaffected. Export has no offsets tables yet.
- `docs/research/framework-findings.md` main table ends with the `st-0c64` row (line 133); rows are `| id | touchpoint | what happened | severity | classification | proposed change | where |`.

## Steps

1. RED: edit `tests/test_sources.py::test_repo_sources_has_the_wa_offsets_row` (line ~160) to assert `row.redistribute_public == "true"` and `"2026-11-18" in row.notes`, `"CC BY-NC 4.0" in row.notes`, `"DWER was not asked" in row.notes`, `"pending Jarrod's decision" not in row.notes`, `"no dataset fetch has happened" not in row.notes`. Keep all other asserts. Run it: fails on the old row. Proves the row records the ruling and the stale text is gone.
2. Edit `tests/test_offsets.py::test_edited_terms_in_an_existing_row_are_kept` (line ~563): the real row is now true, so the hand edit flips it to false. Replace the `"| EPSG:7844 | false |"` -> `"| EPSG:7844 | true |"` replacement with `"| EPSG:7844 | true | WA data catalogue record"` -> `"| EPSG:7844 | false | WA data catalogue record"` (unique to the offsets row; add `assert text.count("| EPSG:7844 | true | WA data catalogue record") == 1`). Keep the licence hand-edit, `assert edited != text` and the byte-equality assertion. Proves an existing row's hand-edited terms survive the monthly ingest.
3. GREEN: edit `data/SOURCES.md` line 13: change only the `redistribute_public` cell `false` -> `true` and the Notes cell. Notes new text: keep "WA data catalogue record https://catalogue.data.wa.gov.au/dataset/offsets-register-offsets; licence reading in docs/research/2026-11-15-wa-offsets-register-licence.md; " then replace the tail with: "redistribute_public true by Jarrod's decision of 2026-11-18: the SLIP map service layer's 'Creative Commons Non-Commercial (Any)' statement governs, read as CC BY-NC 4.0; DWER was not asked; the first fetch was on 2026-11-16 (st-7400), but the Fetch date is when the terms were read and the Checksum is as first recorded". Licence, Fetch date, Checksum, URL, CRS cells unchanged. Verify `git diff --word-diff main -- data/SOURCES.md` shows only those two cells.
4. README.md: rewrite lines ~87-89 (ingest paragraph) to say the offsets row has `redistribute_public` true by Jarrod's decision of 2026-11-18 (SLIP layer's Creative Commons Non-Commercial (Any) statement governs, read as CC BY-NC 4.0, DWER not asked), that an ingest never rewrites its licence or `redistribute_public`, and that a fresh row with no decision records false; drop "stays false". Keep the first-fetch sentence accurate (first fetch happened 2026-11-16). Rewrite line ~203 ("The offsets outputs are local only") and lines ~228-230: the GeoPackage is still only written locally and `accu-tracker upload`/`export` do not read or include offsets files yet (a later story, epic st-94ef, adds the export); remove "keeps redistribute_public false and nothing about offsets is published" and the claim that `tests/test_export.py` holds that line.
5. `docs/research/2026-11-15-wa-offsets-register-licence.md`: keep history, do not delete the earlier reading. Add a short dated section "## Decision of 2026-11-18" (after the Summary or at the end) stating: Jarrod ruled that the SLIP layer's "Creative Commons Non-Commercial (Any)" statement governs, read as CC BY-NC 4.0, DWER was not asked, and `redistribute_public` is true in `data/SOURCES.md` (CEA precedent of 2026-11-14); it supersedes the Summary bullet and the Unresolved items on which statement governs. Add one short inline pointer on the Summary bullet "stays false ... Only Jarrod changes that value" ("Superseded: see Decision of 2026-11-18") and one at the start of Unresolved. Must contain "2026-11-18" and "CC BY-NC 4.0".
6. `docs/plans/2026-11-15-offsets-register-design.md`: keep text, add dated notes: a one-line note under the stage statement (line ~11), the Licence section (line ~63), section 10 (line ~140) and Approvals (line ~146) each pointing to the 2026-11-18 ruling (CC BY-NC 4.0 reading, DWER not asked, row now true, see `docs/plans/2026-11-18-offsets-page-design.md` section "Licence decision") without deleting the earlier wording. File must contain "2026-11-18" and "CC BY-NC 4.0". Do not edit `docs/plans/2026-11-18-offsets-page-design.md`.
7. `docs/research/framework-findings.md`: append a table row after the `st-0c64` row with id `st-0a5f`: touchpoint = the `redistribute_public` column of `data/SOURCES.md` and the template rule that Licence-gated export is the default; what happened = for a layer with conflicting licence statements the repo kept false until Jarrod ruled on 2026-11-18 (CC BY-NC 4.0 reading, publisher not asked); changing the cell needed the Notes cell, tests that pin the value (`tests/test_sources.py`, `tests/test_offsets.py`) and README text to move together, and nothing in the framework says where a licence ruling is recorded or how to avoid pinning the gate value in tests; severity note; classification missing or unclear practice; proposed change = add a practice for recording a ruling on conflicting licences (cell, Notes citation, dated decision) and for testing that an ingest leaves a decided row byte-identical; where = `practices/geospatial-practices.md`, `template/data/SOURCES.md`.
8. Run gates one per line in the conda env `accu-tracker`: `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`. Then check `grep -n -E "stays .?redistribute_public.? false|nothing about offsets is published|pending Jarrod's decision" README.md data/SOURCES.md` prints nothing, and `grep -c` shows "2026-11-18" and "CC BY-NC 4.0" in both docs. No network, no installs.
