---
id: st-7eb6
title: Mark the CEA source rows redistributable at Jarrod's decision of 2026-11-14
type: chore
priority: P1
depends_on: [st-2a4a]
discovered_from: st-cc44
touches: [data/SOURCES.md, README.md, site/README.md, dbt/models/staging/sources.yml, tests/test_cea.py]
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

## Implementation Notes

## Questions
