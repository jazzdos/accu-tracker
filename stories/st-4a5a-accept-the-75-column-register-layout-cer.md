---
id: st-4a5a
title: Accept the 75-column register layout CER published in November 2026
type: bug
priority: P1
depends_on: []
touches: [dbt/models/staging/stg_register.sql, docs/research/framework-findings.md, src/accu_tracker/schema.py, tests/fixtures/register_header_layouts.txt, tests/test_dbt_layout_columns.py, tests/test_load.py, tests/test_schema.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
---

## Description

The 2026-12-02 monthly run on luminosity stopped at ingest register in all three attempts (exit 1): 'register header drifted: missing [], extra [Vegetation fuel type mapping file URL, Declaration statements], reordered=False'. Nothing after that step ran, so the newest register snapshot is 2026-10-20 and no offsets snapshot was taken. Cause: check_header accepts only the five layouts in REGISTER_LAYOUTS. The live file (Last-Modified 2026-11-23, 3,951,521 bytes, SHA-256 489cf3cc3d384bf0c3b958fa43c163f2011712b9d7f06ff9269e4247bc2d58b8, 3,111 rows, all 75 fields wide, cp1252) is the 73-column layout with two columns inserted: 'Vegetation fuel type mapping file URL' at position 21 after 'Carbon Estimation Area mapping file URL' (n/a in all 3,111 rows), and 'Declaration statements' at position 29 after 'Conditional upon the written consent of relevant interest holders' (one PDF URL, n/a in the other 3,110). Strict checking stays: an unknown column must still stop the run. Neither column becomes a tracked column.

## Acceptance Criteria

- [ ] check_header accepts the 75-column layout
- [ ] stored as a sixth entry in REGISTER_LAYOUTS with the capture named in its comment
- [ ] The earlier layouts still load
- [ ] and the two new columns load as null for them and are listed in absent_columns
- [ ] tests/fixtures/register_header_layouts.txt holds the real 75-column header as its sixth line and tests pin 56
- [ ] 58
- [ ] 65
- [ ] 71
- [ ] 73 and 75 columns
- [ ] stg_register carries both columns through clean_text and tracked_columns in dbt/dbt_project.yml is unchanged
- [ ] An unknown extra column is still rejected by name

## Implementation Plan

Add the two columns to the canonical layout in src/accu_tracker/schema.py, keep the strict header check, and carry the columns through staging.

1. Tests first: add the real 75-column header as the sixth line of tests/fixtures/register_header_layouts.txt; tests/test_schema.py pins six layouts and rejects an unknown extra column on the newest layout; tests/test_load.py pins 75 headers, loads the sixth layout, and checks both columns are null and listed in absent_columns for the 73-column layout; a dbt test checks stg_register carries both columns through clean_text.
2. Watch them fail, then change schema.py (two entries in _BEFORE_ISSUANCE, _ABSENT_2026_09, layouts 2026-09 and 2026-11, comments) and dbt/models/staging/stg_register.sql.
3. tracked_columns in dbt/dbt_project.yml stays unchanged.
4. Check the real downloaded file with parse_header, check_header and check_complete, outside the repo.

## Implementation Notes

## Questions
