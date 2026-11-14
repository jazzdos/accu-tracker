---
id: st-7eb6
title: Mark the CEA source rows redistributable at Jarrod's decision of 2026-11-14
type: chore
priority: P1
depends_on: [st-2a4a]
discovered_from: st-cc44
touches: [README.md, data/SOURCES.md, dbt/models/marts/schema.yml, dbt/models/staging/sources.yml, docs/ops-log.md, docs/research/2026-10-30-cea-zip-format.md, site/README.md, tests/test_cea.py]
exclusive: false
created: 2026-11-14
updated: 2026-11-14
---

## Description

On 2026-11-14 Jarrod decided to publish the CEA rows (notes of epic st-cc44, decision 2): he accepts the cer.gov.au CC BY 4.0 copyright policy as covering the CEA project files, and CER was not asked. Both CEA rows in data/SOURCES.md, 'CER Carbon Estimation Area zip (spike, EOP100754)' and 'CER Carbon Estimation Area zips (WA plantings subset)', change redistribute_public from false to true. Record the decision, its date and that CER was not asked in the row itself (Licence or Notes cell). Leave the Fetch date and Checksum cells as they are, because no fetch happened. Then bring every statement of the old state into line: README.md line 60 ('is unconfirmed, so redistribute_public is false'), the 'CEA-masked trend rows' section of site/README.md (rows are withheld 'until CER confirms in writing'), dbt/models/staging/sources.yml line 19 ('local until CER confirms the licence'), and any test or note that reads the real data/SOURCES.md or the spike note and pins false (tests/test_cea.py lines 442 to 444 pin the row and the spike note). The export gate itself is unchanged: export.py still withholds extent cea rows and skips cea.geojson whenever the row is not true, and cea.py still records false on a first fetch with no row (st-2a4a keeps an existing row's value). This story depends on st-2a4a, because without it the next ingest cea resets the row to false. Out of scope: running export, upload, preflip or any deploy; any change to export.py, preflip.py or the site page; any command on luminosity.

## Acceptance Criteria

- [ ] Both CEA rows in data/SOURCES.md have redistribute_public true and name Jarrod's decision of 2026-11-14 and that CER was not asked
- [ ] The Fetch date and Checksum cells of both rows are unchanged
- [ ] README.md
- [ ] site/README.md and dbt/models/staging/sources.yml no longer say the CEA rows are false
- [ ] unconfirmed or held until CER confirms
- [ ] A pytest reads the real data/SOURCES.md and asserts the WA plantings subset CEA row is redistributable
- [ ] so export.cea_redistributable is true for it
- [ ] ruff
- [ ] ruff format --check
- [ ] mypy and pytest -q all pass

## Implementation Plan

## Verified against the worktree (/Users/jarrodbaker/Documents/accu-tracker/.worktrees/st-7eb6)

- st-2a4a is merged: `src/accu_tracker/cea.py` keeps an existing row's licence and redistribute_public (tests `test_existing_true_row_survives_ingest_cea` etc. exist). `CEA_REDISTRIBUTE_PUBLIC = "false"` and the `_notes()` text ("CEA-derived outputs stay local until CER confirms the licence") are first-fetch values and stay unchanged (cea.py is out of scope).
- `export.cea_redistributable(sources_md: Path) -> bool` exists at src/accu_tracker/export.py:175 and looks up the row named `cea.CEA_SOURCE` ("CER Carbon Estimation Area zips (WA plantings subset)").
- data/SOURCES.md has two CEA rows: line 9 (spike, EOP100754, Fetch date 2026-11-01, Checksum f1dc138b...ca63) and line 12 (WA plantings subset, Fetch date 2026-11-05, Checksum 49161003...c0b9). Both currently `false`. Line 12 Notes ends "; CEA-derived outputs stay local until CER confirms the licence".
- tests/test_cea.py `test_first_fetch_records_false...` (about line 420 to 446) copies the real SOURCES.md minus the CEA row, re-ingests, and asserts `row.licence == CEA_LICENCE == spike.licence` (spike = real spike row). So the Licence cell of the real spike row MUST stay byte-identical to `CEA_LICENCE`; record the decision in the Notes cell only. Line 442 (`row.redistribute_public == "false"` on the freshly created row) stays correct, because a first fetch with no row records false. Line 444 pins the spike note text `redistribute_public: false`; it must change.
- Stale statements to fix: README.md lines 64 to 66 ("Their licence is unconfirmed, so `redistribute_public` is false. That is the value recorded on the first fetch; `ingest cea` never resets a row later edited in data/SOURCES.md."); site/README.md line 63 (section "### CEA-masked trend rows"); dbt/models/staging/sources.yml lines 18 to 19; docs/research/2026-10-30-cea-zip-format.md lines 10, 107 to 111 and 150 (spike note; read by tests/test_cea_note.py which only requires a `redistribute_public: (true|false)` match, headings Fields/Features/Licence, a quoted licence sentence, URL, sha256, EPSG code).
- tests/test_export.py, tests/test_preflip.py use synthetic sources files, so they are unaffected.

## Steps (TDD order)

1. Red test. In tests/test_cea.py add (near the other real-SOURCES tests, after the first-fetch test) two tests that read the real `data/SOURCES.md` via the existing `REPO_SOURCES` constant:
   - `test_real_sources_cea_rows_are_redistributable_by_decision`: for the rows whose `source` is CEA_SOURCE and whose source starts with "CER Carbon Estimation Area zip (spike", assert `redistribute_public == "true"`, `"2026-11-14" in row.notes`, `"CER was not asked" in row.notes`. Proves both rows carry the decision, its date and that CER was not asked.
   - `test_export_treats_real_cea_row_as_redistributable`: `from accu_tracker.export import cea_redistributable`; assert `cea_redistributable(REPO_SOURCES) is True`. Proves the export gate opens for the real WA plantings subset row (gate code unchanged).
   - Pin the unchanged cells: assert the real rows' `fetch_date` and `checksum` equal the literals 2026-11-01 / f1dc138b677f015ea4dec2bb06b5ce543e7c7d772569616223c13cd7df3cca63 (spike) and 2026-11-05 / 4916100351ad155f3b36dbc8b551ca40d37f1e6a68521dbf5e0b96289a35c0b9 (subset). Proves no fetch is implied.
   Run `conda run -n accu-tracker pytest -q tests/test_cea.py` and confirm these fail for the right reason (false).
2. data/SOURCES.md: on both CEA rows change `false` to `true` in the redistribute_public cell. Leave Licence, Fetch date and Checksum cells untouched. In the Notes cell of each row append (no pipe characters, no em dashes): "redistribute_public true by Jarrod's decision of 2026-11-14: he accepts the cer.gov.au CC BY 4.0 copyright policy as covering the CEA project files; CER was not asked; no fetch happened, so the Fetch date and Checksum are as first recorded". On the subset row also remove the old clause "; CEA-derived outputs stay local until CER confirms the licence" before appending. Keep the table row on one line.
3. Spike note docs/research/2026-10-30-cea-zip-format.md: keep the dated historical spike verdict readable but state the current decision. Change the Summary Licence bullet (line 10) ending "Verdict: redistribute_public: false until CER confirms..." to say the spike verdict was false and the decision of 2026-11-14 is true (see Licence section). In the Licence section replace the `Decision: redistribute_public: false` line with `Decision: redistribute_public: true` plus a short paragraph: Jarrod decided on 2026-11-14 to publish; he accepts the cer.gov.au CC BY 4.0 copyright policy as covering the CEA project files; CER was not asked; the spike verdict on 2026-11-01 was false because the wording does not name project files; attribution for derived outputs remains "Based on Clean Energy Regulator material licensed under a Creative Commons Attribution 4.0 licence." Remove the "Until then, CEA-derived outputs stay local..." paragraph and replace the "To change it to true, ask CER..." reasoning with a one-line note that CER was not asked. Update line 150 ("records redistribute_public false ... must stay blocked until CER confirms") to say the row is true by the 2026-11-14 decision and the export gate still withholds CEA rows whenever the row is not true. Keep the Licence heading, the quoted wording and everything else test_cea_note.py needs.
4. tests/test_cea.py line 444: replace `assert "redistribute_public: false" in SPIKE_NOTE.read_text(...)` with assertions that the note records the current decision: `note = SPIKE_NOTE.read_text(encoding="utf-8")`; `assert "redistribute_public: true" in note` and `assert "2026-11-14" in note`. Keep line 442 as is, and add a comment that a first fetch with no row records false (st-2a4a) while the repo row is true by decision.
5. README.md lines 64 to 66: replace "Their licence is unconfirmed, so `redistribute_public` is false. That is the value recorded on the first fetch; `ingest cea` never resets a row later edited in data/SOURCES.md." with flat prose such as: "Their licence is not stated for project files. On 2026-11-14 Jarrod decided to treat the cer.gov.au CC BY 4.0 copyright policy as covering them (CER was not asked), so the CEA rows in data/SOURCES.md have `redistribute_public` true. `ingest cea` records false on the first fetch when no row exists and never resets a row later edited in data/SOURCES.md." Keep the meaning of the st-2a4a sentence. No em dashes.
6. site/README.md line 63 ("### CEA-masked trend rows"): rewrite so it says the export withholds `extent` `cea` rows from `trend.parquet` and `trend-by-project.json` only while the CEA source row in data/SOURCES.md is false or missing; the row is currently true (Jarrod's decision of 2026-11-14, CER was not asked), so those rows are published; if the row is ever set to false or removed, the export prints the withheld count, records `withheld_cea_rows` in manifest.json (0 when nothing is withheld), and the affected projects show 'No NDVI trend for this project.' Remove "until CER confirms in writing". Do not touch the preflip paragraph beyond what is wrong (the line "On real data check 1 fails for the trend table until the DEA row exists" is about DEA; leave it).
7. dbt/models/staging/sources.yml lines 18 to 19: replace "CEA-derived outputs stay local until CER confirms the licence (redistribute_public false)." with "The CEA source row in data/SOURCES.md is redistribute_public true by Jarrod's decision of 2026-11-14 (CER was not asked); the export still withholds CEA rows when the row is not true." Keep the YAML folded-scalar valid.
8. Grep to confirm no remaining stale statement: `grep -rn -i "unconfirmed\|until CER\|confirms the licence\|CER confirm" README.md site/README.md dbt docs/research data tests` should only show src/accu_tracker/cea.py (out of scope, first-fetch notes) and historical rows in docs/research/framework-findings.md (leave those as dated findings). Do not edit anything under stories/, src/accu_tracker/export.py, preflip.py, cea.py or site/index.html.
9. Verify, one command per line: `conda run -n accu-tracker ruff check src tests notebooks`; `conda run -n accu-tracker ruff format --check src tests notebooks`; `conda run -n accu-tracker mypy src`; `conda run -n accu-tracker pytest -q`. No downloads, no installs, no export/upload/preflip/deploy, nothing on luminosity.

## Implementation Notes

## Questions
