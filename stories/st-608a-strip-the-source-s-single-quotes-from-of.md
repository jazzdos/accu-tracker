---
id: st-608a
title: Strip the source's single quotes from offset bioregions and assessment criterion in staging
type: bug
epic: st-64d0
priority: P3
depends_on: []
discovered_from: st-0c64
touches: [dbt/macros/offsets.sql, dbt/models/staging/**, tests/**]
exclusive: false
created: 2026-11-18
updated: 2026-11-18
---

## Description

Found while gathering the st-0c64 results on luminosity (2026-11-18, read-only DuckDB queries on curated/accu.duckdb). The WA Offsets Register wraps some text fields in literal single quotes, and staging keeps them. In staging.stg_offsets, offset_bioregions and project_bioregions are quoted in all 557 rows (for example 'Jarrah Forest' and 'Avon Wheatbelt,Mallee' with the quote characters stored), and assessment_criterion in 340 of 557. The same values flow into marts.fct_offset_area, marts.fct_offset_vegetation_summary and the offsets GeoPackage. The macro offset_blank (dbt/macros/offsets.sql:5) is nullif(trim(col), ''), so a blank bioregion arrives as the two-character string '' and is stored as that, not NULL: 3 offsets in stg_offsets (21 rows in stg_offset_rows). dbt/models/staging/schema.yml says offset_bioregions is null when blank, which is not true today. The other text columns of stg_offsets hold no quotes. Grouping by bioregion needs the quotes stripped by hand until this is fixed. Out of scope for st-0c64, an operational run story that changes no code.

## Acceptance Criteria

- [ ] In staging.stg_offsets and stg_offset_rows
- [ ] offset_bioregions
- [ ] project_bioregions and assessment_criterion hold no leading or trailing single quote for any fixture row
- [ ] and a value that is only two quotes becomes NULL
- [ ] The offsets fixture in tests/fixtures/ carries at least one quoted bioregion
- [ ] one quoted assessment criterion and one two-quote blank
- [ ] and a test or dbt data test fails if staging keeps the quotes
- [ ] Values with an inner comma keep it (a two-bioregion value stays one string without the outer quotes); no change to how other columns are cleaned
- [ ] dbt build for tag offsets passes on the fixtures; the schema.yml descriptions match the behaviour

## Implementation Plan

## Implementation Notes

## Questions
