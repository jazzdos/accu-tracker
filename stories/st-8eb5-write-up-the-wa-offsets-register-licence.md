---
id: st-8eb5
title: Write up the WA offsets register licence terms and add the source row
type: chore
epic: st-64d0
priority: P2
depends_on: []
touches: [data/SOURCES.md, docs/research/2026-11-15-wa-offsets-register-licence.md, tests/test_sources.py]
exclusive: false
created: 2026-11-15
updated: 2026-11-15
---
## Description

The licence of the WA Offsets Register is stated three ways and none has been read in full: "Custom (Active Acceptance)" on the WA data catalogue record, "Creative Commons Non-Commercial (Any)" in the map service description, and not specified on the data.gov.au copy. The design (`docs/plans/2026-11-15-offsets-register-design.md`, section Licence) makes reading the terms the first task of the stage, before any fetch.

Read the terms at each place and write them up in `docs/research/`. Places: the WA data catalogue record for the Offsets layer DWER-078 (the Projects record is `https://catalogue.data.wa.gov.au/dataset/offsets-register-projects`; find the Offsets one from there or by search) and the full text of the custom licence it links; the layer description and copyright text at `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58?f=pjson`; the data.gov.au copy; the terms or copyright page of `https://offsetsregister.wa.gov.au`. These are web pages only. Jarrod approved these page reads when he approved this board on 2026-11-15. Do not download the dataset, a file geodatabase, a shapefile or any query result with features.

Then add the source row to `data/SOURCES.md` with `sources.upsert` or by hand in the existing table format (`src/accu_tracker/sources.py`). The row URL is the map service layer, because that is what the ingest will fetch; the catalogue page goes in Notes. The Checksum cell follows the precedent of the DEA row, which has no single file to hash. Do not set `redistribute_public` to true whatever the terms say: only Jarrod changes that value.

Standing rules: tests use no network and install nothing; docs are flat factual prose with no em dashes; quote licence wording briefly and attribute it.

## Acceptance Criteria

- [ ] A file matching `docs/research/*-wa-offsets-register-licence.md` exists with one section per place read (WA data catalogue record, SLIP map service layer 58, data.gov.au copy, register site terms page); each section gives the URL, the date read, the licence name as stated there, and either the operative wording quoted briefly or a statement that the page could not be read without a login
- [ ] The note has a table with one row for each of keeping a local copy, publishing derived tables, publishing the polygons, and commercial use, and one column per licence statement found; each cell reads `allowed`, `not allowed` or `not stated`, with the clause it rests on
- [ ] The note has a section named `Unresolved` that lists each point the terms do not settle, or says there are none
- [ ] `data/SOURCES.md` has exactly one row with Source `WA Offsets Register - Offsets (DWER-078)`, URL `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58`, CRS `EPSG:7844` and Checksum `n/a (paged service responses; per-fetch checksum in the manifest)`
- [ ] That row's Licence cell names every licence statement found and where it is stated, and its Notes give the catalogue page URL and the path of the research note
- [ ] That row's `redistribute_public` is `false`, and a new test in `tests/test_sources.py` asserts the row exists with that Source, URL, CRS and `redistribute_public` false
- [ ] No file under `tests/fixtures/` or `src/` changes

## Implementation Plan

**Verification of the story against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-8eb5, HEAD c8d2167).** All pointers hold. `docs/plans/2026-11-15-offsets-register-design.md` has the Licence section; `docs/research/` holds `2026-10-30-cea-zip-format.md`, `2026-11-15-wa-offsets-service-probe.md` and `framework-findings.md`; `data/SOURCES.md` has 6 rows, none for offsets; `src/accu_tracker/sources.py` has `SourceRow`, `read_rows` and `upsert` with the 8-column header; `tests/test_sources.py` already reads `REPO_SOURCES`. No code reads SOURCES.md rows for offsets (export.py's `TABLE_SOURCES` lists only register, areas, CEA and DEA), so the new row cannot change any export behaviour. The DEA row is the Checksum precedent (`n/a (streamed ...; no single downloaded file to hash)`). Nothing under `src/` or `tests/fixtures/` needs to change; no prerequisite is missing. Note: `SourceRow.to_line` replaces `|` with `/` and newlines with spaces, so cell text must contain no pipes.

**Steps**

1. Batch 1, task `read-terms`: read the four places (web pages only, no dataset or feature download) and write `docs/research/2026-11-15-wa-offsets-register-licence.md`. Sections: Summary; one section each for WA data catalogue record, SLIP map service layer 58, data.gov.au copy, register site terms page (URL, date read, licence name as stated, quoted operative wording or a statement that the page needs a login or could not be read); a permissions table (4 rows: keeping a local copy, publishing derived tables, publishing the polygons, commercial use; one column per licence statement found; each cell begins `allowed`, `not allowed` or `not stated`, followed by the clause it rests on); `Unresolved` section. Proves acceptance criteria 1 to 3 and the no-download rule.
2. Batch 2, task `sources-row` (depends on 1, because the Licence cell must match the note): TDD. First add `test_repo_sources_has_the_wa_offsets_row` to `tests/test_sources.py` and run it red. It asserts exactly one row with Source `WA Offsets Register - Offsets (DWER-078)`, URL `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Environment/MapServer/58`, CRS `EPSG:7844`, Checksum `n/a (paged service responses; per-fetch checksum in the manifest)`, `redistribute_public == "false"`, the Licence cell naming each licence statement found, and the Notes containing the catalogue page URL and the note path (with the note path existing in the repo). Then add the row by hand or with `sources.upsert`, run the test green, run the full gate. Proves acceptance criteria 4 to 7.
3. Final check: `git status` shows only `docs/research/2026-11-15-wa-offsets-register-licence.md`, `data/SOURCES.md` and `tests/test_sources.py` changed; nothing under `src/` or `tests/fixtures/`.

**Gate (one command per line):** `conda activate accu-tracker`, `ruff check src tests notebooks`, `ruff format --check src tests notebooks`, `mypy src`, `pytest -q`.
